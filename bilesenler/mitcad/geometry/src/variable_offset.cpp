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
#include <BRepAlgoAPI_Splitter.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Geom2dAdaptor_Curve.hxx>
#include <Geom2d_Curve.hxx>
#include <GeomAPI.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <GeomLProp_SLProps.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_Plane.hxx>
#include <Geom_Surface.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_List.hxx>
#include <Precision.hxx>
#include <ShapeUpgrade_ShapeDivideContinuity.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_Vertex.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Pln.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>
#include <gp_Vec2d.hxx>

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

// Places to look at one way: some in every span between the surface's
// knots, and no fewer than an even row.
std::vector<double> looks_along(const GeomAdaptor_Surface& surface, bool in_u, double first, double last) {
  const int spans = in_u ? surface.NbUIntervals(GeomAbs_CN) : surface.NbVIntervals(GeomAbs_CN);
  NCollection_Array1<double> at(1, spans + 1);
  if (in_u) {
    surface.UIntervals(at, GeomAbs_CN);
  } else {
    surface.VIntervals(at, GeomAbs_CN);
  }
  constexpr int kEven = 64;
  const int each = std::clamp(600 / spans, 2, 6);
  std::vector<double> places;
  for (int i = 0; i <= kEven; ++i) {
    places.push_back(first + (last - first) * i / kEven);
  }
  for (int span = 1; span <= spans; ++span) {
    const double a = std::max(at(span), first);
    const double b = std::min(at(span + 1), last);
    for (int i = 0; b > a && i < each; ++i) {
      places.push_back(a + (b - a) * (i + 0.5) / each);
    }
    if (a > first) {
      places.push_back(a);
    }
  }
  std::sort(places.begin(), places.end());
  places.erase(std::unique(places.begin(), places.end(),
                           [&](double a, double b) { return b - a < 1.0e-9 * (last - first); }),
               places.end());
  return places;
}

std::vector<double> joined(std::vector<double> one, const std::vector<double>& two) {
  one.insert(one.end(), two.begin(), two.end());
  std::sort(one.begin(), one.end());
  one.erase(std::unique(one.begin(), one.end()), one.end());
  return one;
}

std::string number(double value) {
  char text[32];
  std::snprintf(text, sizeof text, "%.5g", value);
  return text;
}

// The box of the face's trims in its parameters: the curves' own extent,
// not that of their control points.
void trim_box(const TopoDS_Face& face, double& u1, double& u2, double& v1, double& v2) {
  double low[2] = {1.0e300, 1.0e300};
  double high[2] = {-1.0e300, -1.0e300};
  const TopoDS_Face forward = TopoDS::Face(face.Oriented(TopAbs_FORWARD));
  for (TopExp_Explorer it(forward, TopAbs_EDGE); it.More(); it.Next()) {
    double first = 0.0, last = 0.0;
    const occ::handle<Geom2d_Curve> on = BRep_Tool::CurveOnSurface(TopoDS::Edge(it.Current()), forward, first, last);
    if (on.IsNull()) {
      continue;
    }
    const auto include = [&](double t) {
      const gp_Pnt2d p = on->Value(t);
      for (const int way : {0, 1}) {
        low[way] = std::min(low[way], p.Coord(way + 1));
        high[way] = std::max(high[way], p.Coord(way + 1));
      }
    };
    const auto slope = [&](double t, int way) {
      gp_Pnt2d p;
      gp_Vec2d d;
      on->D1(t, p, d);
      return d.Coord(way);
    };
    const Geom2dAdaptor_Curve curve(on, first, last);
    include(first);
    include(last);
    if (curve.GetType() == GeomAbs_Line) {
      continue;
    }
    const int spans = curve.NbIntervals(GeomAbs_CN);
    NCollection_Array1<double> at(1, spans + 1);
    curve.Intervals(at, GeomAbs_CN);
    constexpr int kLooks = 32;
    for (int span = 1; span <= spans; ++span) {
      for (int i = 0; i < kLooks; ++i) {
        const double a = at(span) + (at(span + 1) - at(span)) * i / kLooks;
        const double b = at(span) + (at(span + 1) - at(span)) * (i + 1) / kLooks;
        include(a);
        for (const int way : {1, 2}) {
          const double before = slope(a, way);
          if (before * slope(b, way) >= 0.0) {
            continue;
          }
          double from = a, to = b;
          for (int k = 0; k < 60; ++k) {
            const double middle = 0.5 * (from + to);
            (slope(middle, way) * before > 0.0 ? from : to) = middle;
          }
          include(0.5 * (from + to));
        }
      }
    }
  }
  if (!(high[0] > low[0]) || !(high[1] > low[1])) {
    BRepTools::UVBounds(face, u1, u2, v1, v2);
    return;
  }
  u1 = low[0], u2 = high[0], v1 = low[1], v2 = high[1];
}

// The pieces of a face between its creases, each once differentiable.
std::vector<TopoDS_Face> smooth_pieces(const TopoDS_Face& face) {
  ShapeUpgrade_ShapeDivideContinuity divide(face);
  divide.SetTolerance(1.0e-7);
  divide.SetBoundaryCriterion(GeomAbs_C1);
  divide.SetPCurveCriterion(GeomAbs_C1);
  divide.SetSurfaceCriterion(GeomAbs_C1);
  divide.Perform();
  std::vector<TopoDS_Face> pieces;
  for (TopExp_Explorer f(divide.Result(), TopAbs_FACE); f.More(); f.Next()) {
    pieces.push_back(TopoDS::Face(f.Current()));
  }
  if (pieces.empty()) {
    pieces.push_back(face);
  }
  return pieces;
}

// The face's trims drawn flat, its parameters the plane's X and Y: edges
// where it closes on itself lie apart there.
TopoDS_Face unrolled(const TopoDS_Face& face, double tolerance) {
  const TopoDS_Face source = TopoDS::Face(face.Oriented(TopAbs_FORWARD));
  const occ::handle<Geom_Plane> plane = new Geom_Plane(gp_Pln());
  BRep_Builder builder;
  TopoDS_Face result;
  builder.MakeFace(result, plane, Precision::Confusion());
  for (TopoDS_Iterator w(source); w.More(); w.Next()) {
    if (w.Value().ShapeType() != TopAbs_WIRE) {
      continue;
    }
    TopoDS_Wire wire;
    builder.MakeWire(wire);
    std::vector<std::pair<TopoDS_Vertex, TopoDS_Vertex>> vertices;
    const auto vertex_for = [&](const TopoDS_Vertex& old, const gp_Pnt2d& uv) {
      const gp_Pnt at(uv.X(), uv.Y(), 0.0);
      for (const auto& [from, to] : vertices) {
        const double off = BRep_Tool::Pnt(to).Distance(at);
        if (from.IsSame(old) && off < tolerance) {
          builder.UpdateVertex(to, std::max(BRep_Tool::Tolerance(to), off + Precision::Confusion()));
          return to;
        }
      }
      TopoDS_Vertex made;
      builder.MakeVertex(made, at, Precision::Confusion());
      vertices.emplace_back(old, made);
      return made;
    };
    for (TopoDS_Iterator e(w.Value().Oriented(TopAbs_FORWARD)); e.More(); e.Next()) {
      const TopoDS_Edge used = TopoDS::Edge(e.Value());
      double first = 0.0, last = 0.0;
      const occ::handle<Geom2d_Curve> on = BRep_Tool::CurveOnSurface(used, source, first, last);
      if (on.IsNull()) {
        throw std::runtime_error("variable offset: an edge has no curve on its face");
      }
      TopoDS_Edge edge;
      builder.MakeEdge(edge, GeomAPI::To3d(on, plane->Pln()), Precision::Confusion());
      TopoDS_Vertex start, end;
      TopExp::Vertices(TopoDS::Edge(used.Oriented(TopAbs_FORWARD)), start, end);
      if (start.IsNull() || end.IsNull()) {
        throw std::runtime_error("variable offset: an edge of the face has no end");
      }
      builder.Add(edge, vertex_for(start, on->Value(first)).Oriented(TopAbs_FORWARD));
      builder.Add(edge, vertex_for(end, on->Value(last)).Oriented(TopAbs_REVERSED));
      builder.Range(edge, first, last);
      builder.Add(wire, edge.Oriented(used.Orientation()));
    }
    wire.Closed(true);
    builder.Add(result, wire.Oriented(w.Value().Orientation()));
  }
  return result;
}

// The face on a surface with creases along its parameter lines: cut there
// first, flat, so that every piece lies on a smooth part of the surface and
// none of its edges runs over a crease.
std::vector<TopoDS_Face> cut_pieces(const TopoDS_Face& face, const occ::handle<Geom_BSplineSurface>& surface,
                                    std::vector<double> us, std::vector<double> vs) {
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  surface->Bounds(u1, u2, v1, v2);
  const double size_u = u2 - u1;
  const double size_v = v2 - v1;
  const TopoDS_Face flat = unrolled(face, 1.0e-3 * std::min(size_u, size_v));
  NCollection_List<TopoDS_Shape> whole, lines;
  whole.Append(flat);
  for (const double u : us) {
    lines.Append(BRepBuilderAPI_MakeEdge(gp_Pnt(u, v1 - 0.1 * size_v, 0), gp_Pnt(u, v2 + 0.1 * size_v, 0)).Edge());
  }
  for (const double v : vs) {
    lines.Append(BRepBuilderAPI_MakeEdge(gp_Pnt(u1 - 0.1 * size_u, v, 0), gp_Pnt(u2 + 0.1 * size_u, v, 0)).Edge());
  }
  BRepAlgoAPI_Splitter split;
  split.SetArguments(whole);
  split.SetTools(lines);
  split.Build();
  if (!split.IsDone() || split.HasErrors()) {
    throw std::runtime_error("variable offset: the face could not be cut where the distance bends");
  }
  us.insert(us.begin(), u1), us.push_back(u2);
  vs.insert(vs.begin(), v1), vs.push_back(v2);
  const auto cell = [](const std::vector<double>& at, double x) {
    std::size_t k = 0;
    while (k + 2 < at.size() && x > at[k + 1]) {
      ++k;
    }
    return k;
  };
  std::vector<TopoDS_Face> pieces;
  for (TopExp_Explorer f(split.Shape(), TopAbs_FACE); f.More(); f.Next()) {
    TopoDS_Face piece = TopoDS::Face(f.Current());
    double a = 0, b = 0, c = 0, d = 0;
    trim_box(piece, a, b, c, d);
    const std::size_t i = cell(us, 0.5 * (a + b));
    const std::size_t j = cell(vs, 0.5 * (c + d));
    const occ::handle<Geom_BSplineSurface> part = occ::down_cast<Geom_BSplineSurface>(surface->Copy());
    part->Segment(us[i], us[i + 1], vs[j], vs[j + 1], Precision::PConfusion(), Precision::PConfusion());
    // The cutter may turn a piece's plane-side round; the trims keep it.
    piece.Orientation(TopAbs_FORWARD);
    TopoDS_Face made = detail::retrimmed(piece, part, kWhat);
    made.Orientation(face.Orientation());
    pieces.push_back(made);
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
    trim_box(source, u1, u2, v1, v2);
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
    // turn over there: looked for inside the trims and on them, at places
    // in every span between the surface's knots and round the worst.
    const Normals normals(surface, u1, u2, v1, v2);
    struct Tightest {
      double share = 0.0;
      double radius = 0.0;
      double distance = 0.0;
      gp_Pnt at;
    } tightest;
    BRepTopAdaptor_FClass2d inside(forward, 1.0e-9);
    const auto measured = [&](double u, double v) {
      Tightest here_is;
      GeomLProp_SLProps props(surface, u, v, 2, 1.0e-9);
      if (!props.IsNormalDefined() || !props.IsCurvatureDefined()) {
        return here_is;
      }
      const double by = turn * distance(u, v);
      for (const double k : {props.MaxCurvature(), props.MinCurvature()}) {
        // The surface's own normal is du x dv, as GeomLProp's.
        if (by * k > here_is.share) {
          here_is = {by * k, std::abs(1.0 / k), std::abs(by), props.Value()};
        }
      }
      return here_is;
    };
    const std::vector<double> us = looks_along(adaptor, true, u1, u2);
    const std::vector<double> vs = looks_along(adaptor, false, v1, v2);
    std::vector<double> shares(us.size() * vs.size(), 0.0);
    for (std::size_t i = 0; i < us.size(); ++i) {
      throw_if_cancelled();
      for (std::size_t j = 0; j < vs.size(); ++j) {
        shares[i * vs.size() + j] = measured(us[i], vs[j]).share;
      }
    }
    // The places tighter than those beside them, the tightest first.
    std::vector<std::pair<double, std::size_t>> peaks;
    for (std::size_t i = 0; i < us.size(); ++i) {
      for (std::size_t j = 0; j < vs.size(); ++j) {
        const std::size_t k = i * vs.size() + j;
        const double share = shares[k];
        if (share > 0.3 && (i == 0 || share >= shares[k - vs.size()]) &&
            (i + 1 == us.size() || share >= shares[k + vs.size()]) && (j == 0 || share >= shares[k - 1]) &&
            (j + 1 == vs.size() || share >= shares[k + 1])) {
          peaks.emplace_back(share, k);
        }
      }
    }
    std::sort(peaks.rbegin(), peaks.rend());
    const auto within = [&](double u, double v) { return inside.Perform(gp_Pnt2d(u, v)) != TopAbs_OUT; };
    int followed = 0;
    for (const auto& [share, k] : peaks) {
      const std::size_t i = k / vs.size();
      const std::size_t j = k % vs.size();
      double u = us[i];
      double v = vs[j];
      if (!within(u, v)) {
        continue;
      }
      Tightest best = measured(u, v);
      double step_u = i > 0 ? us[i] - us[i - 1] : us[i + 1] - us[i];
      double step_v = j > 0 ? vs[j] - vs[j - 1] : vs[j + 1] - vs[j];
      for (int round = 0; round < 24; ++round) {
        bool moved = false;
        for (const auto& [du, dv] : {std::pair{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
          const double x = std::clamp(u + du * step_u, u1, u2);
          const double y = std::clamp(v + dv * step_v, v1, v2);
          const Tightest there = measured(x, y);
          if (there.share > best.share && within(x, y)) {
            best = there, u = x, v = y, moved = true;
          }
        }
        if (!moved) {
          step_u *= 0.5, step_v *= 0.5;
        }
      }
      if (best.share > tightest.share) {
        tightest = best;
      }
      if (++followed == 24) {
        break;
      }
    }
    // Every place inside, where the peaks lie outside the trims.
    for (std::size_t k = 0; k < shares.size(); ++k) {
      if (shares[k] > tightest.share && within(us[k / vs.size()], vs[k % vs.size()])) {
        tightest = measured(us[k / vs.size()], vs[k % vs.size()]);
      }
    }
    for (TopExp_Explorer it(forward, TopAbs_EDGE); it.More(); it.Next()) {
      double first = 0.0, last = 0.0;
      const occ::handle<Geom2d_Curve> on =
          BRep_Tool::CurveOnSurface(TopoDS::Edge(it.Current()), forward, first, last);
      constexpr int kLooks = 256;
      for (int i = 0; !on.IsNull() && i <= kLooks; ++i) {
        const gp_Pnt2d uv = on->Value(first + (last - first) * i / kLooks);
        const Tightest there = measured(uv.X(), uv.Y());
        if (there.share > tightest.share) {
          tightest = there;
        }
      }
    }
    if (tightest.share > 1.0 - 1.0e-3) {
      const bool over = tightest.share >= 1.0;
      const std::string text =
          "variable offset: the distance of " + number(tightest.distance) +
          (over ? " mm is not less than the radius of " : " mm comes too close to the radius of ") +
          number(tightest.radius) + " mm the face is curved with there, so the offset would " +
          (over ? "fold over itself" : "shrink to almost nothing");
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
    // The result itself: its normal is on the source's side everywhere.
    const GeomAdaptor_Surface result(fitted.surface);
    for (const double u : joined(us, looks_along(result, true, u1, u2))) {
      throw_if_cancelled();
      for (const double v : joined(vs, looks_along(result, false, v1, v2))) {
        gp_Pnt p, q;
        gp_Vec du, dv, eu, ev;
        surface->D1(u, v, p, du, dv);
        fitted.surface->D1(u, v, q, eu, ev);
        const gp_Vec before = du.Crossed(dv);
        if (eu.Crossed(ev).Dot(before) < -1.0e-6 * before.SquareMagnitude() && within(u, v)) {
          const std::string text = "variable offset: the offset would fold over itself: the face is curved too tightly "
                                   "for the distance there";
          std::vector<ErrorPlace> places = here;
          places.push_back(point_place(p));
          throw std::invalid_argument(placed_error(text, text + ", on face " + name, places));
        }
      }
    }
    std::vector<std::pair<TopoDS_Shape, std::string>> faces;
    std::vector<TopoDS_Face> pieces;
    if (!creased) {
      pieces.push_back(detail::retrimmed(source, fitted.surface, kWhat));
    } else {
      // A face with a side in one point, or round to itself between
      // parameter lines, is cut on the surface; any other flat.
      bool seam = false;
      bool collapsed = false;
      bool plain = true;
      for (TopExp_Explorer it(forward, TopAbs_EDGE); it.More(); it.Next()) {
        const TopoDS_Edge edge = TopoDS::Edge(it.Current());
        seam = seam || BRep_Tool::IsClosed(edge, forward);
        collapsed = collapsed || BRep_Tool::Degenerated(edge);
        double first = 0.0, last = 0.0;
        const occ::handle<Geom2d_Curve> on = BRep_Tool::CurveOnSurface(edge, forward, first, last);
        const Geom2dAdaptor_Curve curve(on, first, last);
        const gp_Vec2d way(on->Value(first), on->Value(last));
        plain = plain && curve.GetType() == GeomAbs_Line &&
                std::min(std::abs(way.X()) / (u2 - u1), std::abs(way.Y()) / (v2 - v1)) < 1.0e-9;
      }
      if (collapsed || (seam && plain)) {
        pieces = smooth_pieces(detail::retrimmed(source, fitted.surface, kWhat));
      } else {
        const auto creases = [](const std::vector<detail::SplineBreak>& breaks) {
          std::vector<double> at;
          for (const detail::SplineBreak& b : breaks) {
            if (b.continuity == 0) {
              at.push_back(b.at);
            }
          }
          return at;
        };
        std::vector<double> cu = creases(fit.u_breaks);
        std::vector<double> cv = creases(fit.v_breaks);
        // No piece may close on itself.
        if (seam && cu.empty() && surface->IsUClosed()) {
          cu.push_back(0.5 * (u1 + u2));
        }
        if (seam && cv.empty() && surface->IsVClosed()) {
          cv.push_back(0.5 * (v1 + v2));
        }
        pieces = cut_pieces(source, fitted.surface, cu, cv);
      }
    }
    for (const TopoDS_Face& piece : pieces) {
      faces.emplace_back(piece, face_name(feature, "offset", name));
    }
    return detail::sewn_faces(faces, 1, kWhat);
  });
}

} // namespace mitcad::geometry
