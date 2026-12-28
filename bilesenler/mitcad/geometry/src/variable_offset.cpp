// SPDX-License-Identifier: MIT
#include "mitcad/geometry/variable_offset.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <stdexcept>
#include <utility>
#include <vector>

#include <BRepAdaptor_Surface.hxx>
#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Tool.hxx>
#include <Geom2d_Curve.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <GeomLProp_SLProps.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_Surface.hxx>
#include <NCollection_Array1.hxx>
#include <ShapeUpgrade_ShapeDivideContinuity.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>

#include "face_select.hpp"
#include "history.hpp"
#include "surface_chains.hpp"
#include "surface_fit.hpp"
#include "util.hpp"

namespace mitcad::geometry {
namespace {

constexpr const char* kWhat = "variable offset";

double eased(double x, bool smooth) { return smooth ? x * x * (3.0 - 2.0 * x) : x; }

int only_face(const Shape& body, const std::string& face) {
  if (face.empty()) {
    if (body.face_count() != 1) {
      throw std::invalid_argument("variable offset: the body has " + std::to_string(body.face_count()) +
                                  " faces; choose one");
    }
    return 0;
  }
  const std::vector<int> found = detail::resolve_faces(body, {face}, "face");
  if (found.size() != 1) {
    const std::string pieces = " is in " + std::to_string(found.size()) + " pieces; choose one";
    throw std::invalid_argument(
        face_error(face, "variable offset: the face" + pieces, "variable offset: face " + face + pieces));
  }
  return found.front();
}

// How smooth the surface is across the places inside [first, last] of its
// parameter: its normal is one less.
std::vector<detail::SplineBreak> normal_breaks(const GeomAdaptor_Surface& surface, bool in_u, double first,
                                               double last) {
  const auto places = [&](GeomAbs_Shape order) {
    const int n = in_u ? surface.NbUIntervals(order) : surface.NbVIntervals(order);
    NCollection_Array1<double> at(1, n + 1);
    if (in_u) {
      surface.UIntervals(at, order);
    } else {
      surface.VIntervals(at, order);
    }
    std::vector<double> inside;
    const double margin = 1.0e-7 * (last - first);
    for (int i = 2; i <= n; ++i) {
      if (at(i) > first + margin && at(i) < last - margin) {
        inside.push_back(at(i));
      }
    }
    return inside;
  };
  if (!places(GeomAbs_C1).empty()) {
    throw std::invalid_argument("variable offset: the face has a crease; split it there first");
  }
  std::vector<detail::SplineBreak> breaks;
  const std::pair<GeomAbs_Shape, int> orders[] = {{GeomAbs_C2, 0}, {GeomAbs_C3, 1}, {GeomAbs_CN, 2}};
  for (const auto& [order, continuity] : orders) {
    for (const double at : places(order)) {
      if (std::none_of(breaks.begin(), breaks.end(),
                       [&](const detail::SplineBreak& b) { return std::abs(b.at - at) < 1.0e-7 * (last - first); })) {
        breaks.push_back({at, continuity});
      }
    }
  }
  return breaks;
}

// The normal of the surface; at a point its parameter lines run together
// in, the limit from inside the range.
class Normals {
public:
  Normals(const occ::handle<Geom_Surface>& surface, double u1, double u2, double v1, double v2)
      : m_surface(surface), m_u1(u1), m_u2(u2), m_v1(v1), m_v2(v2) {}

  gp_Vec at(double u, double v) const {
    gp_Vec n;
    if (plain(u, v, n)) {
      return n;
    }
    // Towards the middle of the range, where the error of the first two
    // steps cancels.
    const auto inside = [&](double x, double a, double b, double share) {
      return x + (0.5 * (a + b) - x) * share;
    };
    constexpr double kStep = 1.0e-4;
    // Straight in, so that the limit is along this parameter line.
    const bool at_u = std::min(u - m_u1, m_u2 - u) * (m_v2 - m_v1) < std::min(v - m_v1, m_v2 - v) * (m_u2 - m_u1);
    gp_Vec one, two;
    const bool found = at_u ? plain(inside(u, m_u1, m_u2, kStep), v, one) && plain(inside(u, m_u1, m_u2, 2 * kStep), v, two)
                            : plain(u, inside(v, m_v1, m_v2, kStep), one) && plain(u, inside(v, m_v1, m_v2, 2 * kStep), two);
    if (!found) {
      throw std::runtime_error("variable offset: the face has no normal at a point");
    }
    n = one * 2.0 - two;
    n.Normalize();
    return n;
  }

private:
  bool plain(double u, double v, gp_Vec& n) const {
    gp_Pnt p;
    gp_Vec du, dv;
    m_surface->D1(u, v, p, du, dv);
    n = du.Crossed(dv);
    // Against the lengths of one range either way, whatever the units.
    const double a = du.Magnitude() * (m_u2 - m_u1);
    const double b = dv.Magnitude() * (m_v2 - m_v1);
    const double size = std::max(a, b);
    if (!(n.Magnitude() * (m_u2 - m_u1) * (m_v2 - m_v1) > 1.0e-9 * size * size)) {
      return false;
    }
    n.Normalize();
    return true;
  }

  occ::handle<Geom_Surface> m_surface;
  double m_u1, m_u2, m_v1, m_v2;
};

std::string number(double value) {
  char text[32];
  std::snprintf(text, sizeof text, "%.5g", value);
  return text;
}

// The pieces of the face between its creases, each once differentiable.
std::vector<TopoDS_Face> smooth_pieces(const TopoDS_Face& face, bool creased) {
  std::vector<TopoDS_Face> pieces;
  if (creased) {
    ShapeUpgrade_ShapeDivideContinuity divide(face);
    divide.SetTolerance(1.0e-7);
    divide.SetBoundaryCriterion(GeomAbs_C1);
    divide.SetPCurveCriterion(GeomAbs_C1);
    divide.SetSurfaceCriterion(GeomAbs_C1);
    divide.Perform();
    for (TopExp_Explorer f(divide.Result(), TopAbs_FACE); f.More(); f.Next()) {
      pieces.push_back(TopoDS::Face(f.Current()));
    }
  }
  if (pieces.empty()) {
    pieces.push_back(face);
  }
  return pieces;
}

} // namespace

double OffsetDistances::at(double u, double v) const {
  if (law) {
    return law->value(along_v ? v : u);
  }
  const double x = eased(std::clamp(u, 0.0, 1.0), smooth);
  const double y = eased(std::clamp(v, 0.0, 1.0), smooth);
  const std::array<double, 4>& c = *corners;
  return (c[0] * (1.0 - x) + c[1] * x) * (1.0 - y) + (c[2] * (1.0 - x) + c[3] * x) * y;
}

ShapePtr variable_offset(const std::string& feature, const Shape& body, const std::string& face,
                         const OffsetDistances& distances) {
  if (distances.corners.has_value() == distances.law.has_value()) {
    throw std::invalid_argument("variable offset: give the distances at the four corners or a law along U or V");
  }
  if (distances.law) {
    distances.law->check("variable offset: the distance");
  } else {
    for (const double value : *distances.corners) {
      detail::require_finite("the offset distance", value);
    }
  }
  detail::require_surfaces(body.occt(), kWhat);
  return detail::run(kWhat, [&] {
    const ShapePtr copy = detail::working_copy(body);
    const int f = only_face(*copy, face);
    const TopoDS_Face source = copy->face(f);
    const std::string name = detail::primary_name(body, f);
    const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(source);
    if (surface.IsNull()) {
      throw std::invalid_argument("variable offset: the face has no surface");
    }
    double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
    BRepTools::UVBounds(source, u1, u2, v1, v2);
    {
      double a = 0, b = 0, c = 0, d = 0;
      surface->Bounds(a, b, c, d);
      if (!surface->IsUPeriodic()) {
        u1 = std::max(u1, a), u2 = std::min(u2, b);
      }
      if (!surface->IsVPeriodic()) {
        v1 = std::max(v1, c), v2 = std::min(v2, d);
      }
    }
    if (!(u2 > u1) || !(v2 > v1)) {
      throw std::invalid_argument("variable offset: the face has no extent");
    }
    const auto distance = [&](double u, double v) {
      return distances.at((u - u1) / (u2 - u1), (v - v1) / (v2 - v1));
    };
    const std::vector<ErrorPlace> here = name.empty() ? std::vector<ErrorPlace>() : std::vector<ErrorPlace>{face_place(name)};

    // Where the face closes on itself, and where a side is one point.
    const TopoDS_Face forward = TopoDS::Face(source.Oriented(TopAbs_FORWARD));
    for (TopExp_Explorer it(forward, TopAbs_EDGE); it.More(); it.Next()) {
      const TopoDS_Edge edge = TopoDS::Edge(it.Current());
      const bool seam = BRep_Tool::IsClosed(edge, forward);
      if (!seam && !BRep_Tool::Degenerated(edge)) {
        continue;
      }
      double first = 0.0, last = 0.0;
      const occ::handle<Geom2d_Curve> one = BRep_Tool::CurveOnSurface(edge, forward, first, last);
      const occ::handle<Geom2d_Curve> two =
          seam ? BRep_Tool::CurveOnSurface(TopoDS::Edge(edge.Reversed()), forward, first, last) : one;
      const gp_Pnt2d start = one->Value(first);
      const double at_start = distance(start.X(), start.Y());
      for (int i = 0; i <= 16; ++i) {
        const double t = first + (last - first) * i / 16.0;
        const gp_Pnt2d a = one->Value(t);
        const gp_Pnt2d b = two->Value(t);
        const double here_by = distance(a.X(), a.Y());
        if (seam && std::abs(here_by - distance(b.X(), b.Y())) > 1.0e-7) {
          throw std::invalid_argument(
              placed_error("variable offset: the face closes on itself, so the distances must be the same where "
                           "its two ends meet",
                           "variable offset: the distances differ along the seam of face " + name, here));
        }
        if (!seam && std::abs(here_by - at_start) > 1.0e-7) {
          throw std::invalid_argument(
              placed_error("variable offset: a side of the face is a single point, so the distance must be the same "
                           "all along that side",
                           "variable offset: the distances differ along a collapsed side of face " + name, here));
        }
      }
    }

    const double turn = source.Orientation() == TopAbs_REVERSED ? -1.0 : 1.0;
    const GeomAdaptor_Surface adaptor(surface, u1, u2, v1, v2);
    detail::FitSpec fit;
    fit.u1 = u1, fit.u2 = u2, fit.v1 = v1, fit.v2 = v2;
    fit.u_breaks = normal_breaks(adaptor, true, u1, u2);
    fit.v_breaks = normal_breaks(adaptor, false, v1, v2);

    // As large as a radius of curvature on that side, the offset would
    // turn over there: looked for inside the trims and on them.
    const Normals normals(surface, u1, u2, v1, v2);
    struct Tightest {
      double share = 0.0;
      double radius = 0.0;
      double distance = 0.0;
      gp_Pnt at;
    } tightest;
    const auto look = [&](double u, double v) {
      GeomLProp_SLProps props(surface, u, v, 2, 1.0e-9);
      if (!props.IsNormalDefined() || !props.IsCurvatureDefined()) {
        return;
      }
      const double by = turn * distance(u, v);
      for (const double k : {props.MaxCurvature(), props.MinCurvature()}) {
        // The surface's own normal is du x dv, as GeomLProp's.
        if (by * k > tightest.share) {
          tightest = {by * k, std::abs(1.0 / k), std::abs(by), props.Value()};
        }
      }
    };
    BRepTopAdaptor_FClass2d inside(forward, 1.0e-9);
    constexpr int kLooks = 64;
    for (int i = 0; i <= kLooks; ++i) {
      for (int j = 0; j <= kLooks; ++j) {
        const gp_Pnt2d uv(u1 + (u2 - u1) * i / kLooks, v1 + (v2 - v1) * j / kLooks);
        if (inside.Perform(uv) != TopAbs_OUT) {
          look(uv.X(), uv.Y());
        }
      }
    }
    for (TopExp_Explorer it(forward, TopAbs_EDGE); it.More(); it.Next()) {
      double first = 0.0, last = 0.0;
      const occ::handle<Geom2d_Curve> on =
          BRep_Tool::CurveOnSurface(TopoDS::Edge(it.Current()), forward, first, last);
      for (int i = 0; !on.IsNull() && i <= kLooks; ++i) {
        const gp_Pnt2d uv = on->Value(first + (last - first) * i / kLooks);
        look(uv.X(), uv.Y());
      }
    }
    if (tightest.share > 1.0 - 1.0e-3) {
      const std::string text = "variable offset: the distance of " + number(tightest.distance) +
                               " mm is not less than the radius of " + number(tightest.radius) +
                               " mm the face is curved with there, so the offset would fold over itself";
      std::vector<ErrorPlace> places = here;
      places.push_back(point_place(tightest.at));
      throw std::invalid_argument(placed_error(text, text + ", on face " + name, places));
    }

    // The law's own places.
    bool creased = false;
    if (distances.law) {
      const double first = distances.along_v ? v1 : u1;
      const double size = distances.along_v ? v2 - v1 : u2 - u1;
      std::vector<detail::SplineBreak>& breaks = distances.along_v ? fit.v_breaks : fit.u_breaks;
      for (const LawPoint& point : distances.law->points) {
        if (point.at < 1.0e-7 || point.at > 1.0 - 1.0e-7) {
          continue;
        }
        const double bend = std::abs(distances.law->slope_after(point.at) - distances.law->slope_before(point.at));
        const bool crease = !distances.law->smooth && bend > 1.0e-7;
        const detail::SplineBreak made{first + size * point.at, crease ? 0 : 1};
        creased = creased || crease;
        const auto there = std::find_if(breaks.begin(), breaks.end(), [&](const detail::SplineBreak& b) {
          return std::abs(b.at - made.at) < 1.0e-7 * size;
        });
        if (there != breaks.end()) {
          there->continuity = std::min(there->continuity, made.continuity);
        } else {
          breaks.push_back(made);
        }
      }
    }
    for (std::vector<detail::SplineBreak>* breaks : {&fit.u_breaks, &fit.v_breaks}) {
      std::sort(breaks->begin(), breaks->end(),
                [](const detail::SplineBreak& a, const detail::SplineBreak& b) { return a.at < b.at; });
      creased = creased || std::any_of(breaks->begin(), breaks->end(),
                                       [](const detail::SplineBreak& b) { return b.continuity == 0; });
    }
    const detail::FittedSurface fitted = detail::fitted_surface(
        fit,
        [&](double u, double v) {
          return surface->Value(u, v).Translated(normals.at(u, v) * (turn * distance(u, v)));
        },
        kWhat);
    const TopoDS_Face moved = detail::retrimmed(source, fitted.surface, kWhat);
    std::vector<std::pair<TopoDS_Shape, std::string>> faces;
    for (const TopoDS_Face& piece : smooth_pieces(moved, creased)) {
      faces.emplace_back(piece, face_name(feature, "offset", name));
    }
    return detail::sewn_faces(faces, 1, kWhat);
  });
}

} // namespace mitcad::geometry
