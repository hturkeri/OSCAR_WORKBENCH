// SPDX-License-Identifier: MIT
#include "mitcad/geometry/surface_poles.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <limits>
#include <map>
#include <memory>
#include <optional>
#include <stdexcept>
#include <utility>

#include <Adaptor3d_CurveOnSurface.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepLib.hxx>
#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Geom2dAPI_Interpolate.hxx>
#include <Geom2dAdaptor_Curve.hxx>
#include <Geom2d_BSplineCurve.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom2d_Line.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <GeomLib.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_HArray1.hxx>
#include <Precision.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Vertex.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Dir2d.hxx>
#include <gp_Vec2d.hxx>

#include "face_select.hpp"
#include "history.hpp"
#include "surface_net.hpp"
#include "util.hpp"

namespace mitcad::geometry {
namespace {

using detail::FaceNet;

// An edge that moves less than this keeps its curve.
constexpr double kStays = 1.0e-7;
// An edge joined to another face may leave it by this at most.
constexpr double kJoined = 1.0e-3;

std::string number(double value) {
  char text[32];
  std::snprintf(text, sizeof text, "%.3g", value);
  return text;
}

// Puts the operation's name before the words of a refusal.
template <class Work>
auto named(const char* operation, Work&& work) {
  return detail::run(operation, [&] {
    try {
      return work();
    } catch (const std::invalid_argument& refusal) {
      throw std::invalid_argument(std::string(operation) + ": " + refusal.what());
    }
  });
}

int one_face(const Shape& body, const std::string& face) {
  detail::require_surfaces(body.occt(), "surface control points");
  if (face.empty()) {
    if (body.face_count() != 1) {
      throw std::invalid_argument("the body has " + std::to_string(body.face_count()) + " faces; name one");
    }
    return 0;
  }
  const std::vector<int> found = detail::resolve_faces(body, {face}, "face");
  if (found.size() != 1) {
    const std::string pieces = " is in " + std::to_string(found.size()) + " pieces";
    throw std::invalid_argument(face_error(face, "the face" + pieces, "face " + face + pieces));
  }
  return found.front();
}

void require_sheet(const Shape& body) {
  if (TopExp_Explorer(body.occt(), TopAbs_SOLID).More()) {
    throw std::invalid_argument("the body is a solid; only surface bodies are changed");
  }
}

// --- The face on its new surface

// Where a point of the face's parameters lies on the old and on the new
// surface.
struct Placement {
  const FaceNet& face;
  const Geom_BSplineSurface& surface;
  const detail::ParameterMap& map;

  gp_Pnt before(const gp_Pnt2d& uv) const { return face.source->Value(uv.X(), uv.Y()); }
  gp_Pnt after(const gp_Pnt2d& uv) const {
    const gp_Pnt2d at = map(uv);
    return surface.Value(at.X(), at.Y());
  }
};

// The curve in the face's parameters as one in the new surface's, at the
// same parameters.
occ::handle<Geom2d_Curve> mapped(const occ::handle<Geom2d_Curve>& curve, double first, double last,
                                 const detail::ParameterMap& map, const Geom_BSplineSurface& surface) {
  if (map.identity()) {
    return curve;
  }
  // Between the corners of the curve and the knots of the net, where the
  // map bends, the curve is smooth.
  const auto period = [](const std::vector<double>& knots, bool closed) {
    return closed ? knots.back() - knots.front() : 0.0;
  };
  const std::vector<double> breaks = detail::breaks_along(
      curve, first, last, map.u_angular ? map.u_knots : std::vector<double>(), period(map.u_knots, map.u_periodic),
      map.v_angular ? map.v_knots : std::vector<double>(), period(map.v_knots, map.v_periodic));
  std::vector<gp_Pnt2d> poles;
  std::vector<double> knots;
  std::vector<int> mults;
  for (std::size_t k = 0; k + 1 < breaks.size(); ++k) {
    const double a = breaks[k];
    const double b = breaks[k + 1];
    // The course at an end, from inside the piece.
    const auto slope = [&](double t, double step) {
      const gp_Pnt2d p0 = map(curve->Value(t));
      const gp_Pnt2d p1 = map(curve->Value(t + step));
      const gp_Pnt2d p2 = map(curve->Value(t + 2.0 * step));
      return (gp_Vec2d(p0, p1) * 4.0 - gp_Vec2d(p0, p2)) / (2.0 * step);
    };
    const gp_Vec2d start = slope(a, 1.0e-5 * (b - a));
    const gp_Vec2d finish = slope(b, -1.0e-5 * (b - a));
    occ::handle<Geom2d_BSplineCurve> piece;
    // As many points as bring the edge within 5e-8 mm.
    for (int spans = 8; spans <= 512; spans *= 2) {
      auto points = new NCollection_HArray1<gp_Pnt2d>(1, spans + 1);
      auto parameters = new NCollection_HArray1<double>(1, spans + 1);
      for (int i = 0; i <= spans; ++i) {
        const double t = i == spans ? b : a + (b - a) * i / spans;
        points->SetValue(i + 1, map(curve->Value(t)));
        parameters->SetValue(i + 1, t);
      }
      Geom2dAPI_Interpolate interpolate(points, parameters, false, 1.0e-30);
      if (start.Magnitude() > 1.0e-12 && finish.Magnitude() > 1.0e-12) {
        interpolate.Load(start, finish, false);
      }
      interpolate.Perform();
      if (!interpolate.IsDone()) {
        break;
      }
      piece = interpolate.Curve();
      double off = 0.0;
      for (int i = 0; i < spans; ++i) {
        const double t = a + (b - a) * (i + 0.5) / spans;
        const gp_Pnt2d is = piece->Value(t);
        const gp_Pnt2d to = map(curve->Value(t));
        off = std::max(off, surface.Value(is.X(), is.Y()).Distance(surface.Value(to.X(), to.Y())));
      }
      if (off <= 5.0e-8) {
        break;
      }
    }
    if (piece.IsNull() || piece->Degree() != 3) {
      throw std::runtime_error("an edge could not be carried onto the new surface");
    }
    // The pieces one after the other: they meet in a point, their curves
    // meet at the same parameter.
    for (int i = k == 0 ? 1 : 2; i <= piece->NbPoles(); ++i) {
      poles.push_back(piece->Pole(i));
    }
    for (int i = k == 0 ? 1 : 2; i <= piece->NbKnots(); ++i) {
      knots.push_back(i == 1 ? a : i == piece->NbKnots() ? b : piece->Knot(i));
      const bool end = i == piece->NbKnots() && k + 2 < breaks.size();
      mults.push_back(end ? 3 : piece->Multiplicity(i));
    }
  }
  NCollection_Array1<gp_Pnt2d> all_poles(1, static_cast<int>(poles.size()));
  std::copy(poles.begin(), poles.end(), all_poles.begin());
  NCollection_Array1<double> all_knots(1, static_cast<int>(knots.size()));
  std::copy(knots.begin(), knots.end(), all_knots.begin());
  NCollection_Array1<int> all_mults(1, static_cast<int>(mults.size()));
  std::copy(mults.begin(), mults.end(), all_mults.begin());
  return new Geom2d_BSplineCurve(all_poles, all_knots, all_mults, 3);
}

// A curve along one of the surface's parameter lines: which parameter it
// keeps, its value, and the other from start to end; none for others.
struct IsoLine {
  bool keeps_u = false;
  double value = 0.0;
  double from = 0.0;
  double to = 0.0;
};

std::optional<IsoLine> iso_line(const Geom2d_Curve& curve, double first, double last,
                                const detail::ParameterMap& map, double u_size, double v_size) {
  const gp_Pnt2d a = curve.Value(first);
  const gp_Pnt2d b = curve.Value(last);
  bool keeps_u = true;
  bool keeps_v = true;
  double previous = 0.0;
  bool even = true;
  constexpr int kSteps = 16;
  for (int i = 0; i <= kSteps; ++i) {
    const gp_Pnt2d p = curve.Value(first + (last - first) * i / kSteps);
    keeps_u = keeps_u && std::abs(p.X() - a.X()) <= 1.0e-10 * u_size;
    keeps_v = keeps_v && std::abs(p.Y() - a.Y()) <= 1.0e-10 * v_size;
    // Never back on itself.
    const double along = (p.X() - a.X()) * (b.X() - a.X()) + (p.Y() - a.Y()) * (b.Y() - a.Y());
    even = even && along >= previous;
    previous = along;
  }
  if (keeps_u == keeps_v || !even) {
    return std::nullopt;
  }
  const gp_Pnt2d ma = map(a);
  const gp_Pnt2d mb = map(b);
  return keeps_u ? IsoLine{true, ma.X(), ma.Y(), mb.Y()} : IsoLine{false, ma.Y(), ma.X(), mb.X()};
}

// The tolerance for an edge measured to have this gap: a narrow peak
// between the places looked at may be higher.
double covering(double gap) { return gap * 1.05 + std::min(gap, 1.0e-6); }

// The largest gap between an edge's curve and its curve on the surface.
double curve_gap(const Geom_Curve& curve, const occ::handle<Geom2d_Curve>& on, const Geom_BSplineSurface& surface,
                 double first, double last) {
  const auto period = [](double low, double high, bool closed) { return closed ? high - low : 0.0; };
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  surface.Bounds(u1, u2, v1, v2);
  std::vector<double> breaks = detail::breaks_along(
      on, first, last, std::vector<double>(surface.UKnots().begin(), surface.UKnots().end()),
      period(u1, u2, surface.IsUPeriodic()), std::vector<double>(surface.VKnots().begin(), surface.VKnots().end()),
      period(v1, v2, surface.IsVPeriodic()));
  const auto add = [&](const NCollection_Array1<double>& knots) {
    for (const double knot : knots) {
      if (knot > first && knot < last) {
        breaks.push_back(knot);
      }
    }
  };
  if (const auto spline = occ::down_cast<Geom2d_BSplineCurve>(on)) {
    add(spline->Knots());
  }
  if (const auto* spline = dynamic_cast<const Geom_BSplineCurve*>(&curve)) {
    add(spline->Knots()); // the gap peaks between the fitted curve's own
  }
  std::sort(breaks.begin(), breaks.end());
  return detail::largest_along(breaks, 2000, [&](double t) {
    const gp_Pnt2d uv = on->Value(t);
    return curve.Value(t).Distance(surface.Value(uv.X(), uv.Y()));
  });
}

// Throws in words where the moves leave nothing of the face, fold it onto
// itself or turn it over flat.
void refuse_flattened(const TopoDS_Face& old, const FaceNet& face, const Geom_BSplineSurface& surface,
                      const detail::ParameterMap& map) {
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  BRepTools::UVBounds(old, u1, u2, v1, v2);
  const std::vector<double> us = detail::stations_inside(detail::joint_knots(face, surface, true, u1, u2), 3, 24);
  const std::vector<double> vs = detail::stations_inside(detail::joint_knots(face, surface, false, v1, v2), 3, 24);
  std::optional<BRepTopAdaptor_FClass2d> inside;
  if (!face.natural) {
    inside.emplace(old, 1.0e-9);
  }
  // The normal with the area as its length.
  const auto after = [&](double u, double v) {
    const gp_Pnt2d at = map(gp_Pnt2d(u, v));
    gp_Pnt p;
    gp_Vec du, dv;
    surface.D1(at.X(), at.Y(), p, du, dv);
    return du.Crossed(dv);
  };
  const auto before = [&](double u, double v) {
    gp_Pnt p;
    gp_Vec du, dv;
    face.source->D1(u, v, p, du, dv);
    return du.Crossed(dv);
  };
  const std::size_t nv = vs.size();
  std::vector<bool> over(us.size() * nv, true);
  std::vector<gp_Vec> normals(us.size() * nv);
  // Against the old normal, as a share of its area: below zero the face
  // shows its other side.
  std::vector<double> shares(us.size() * nv, 1.0);
  double area = 0.0;
  double was_area = 0.0;
  double least = 1.0;
  double most = -1.0;
  bool any = false;
  for (std::size_t i = 0; i < us.size(); ++i) {
    throw_if_cancelled();
    for (std::size_t j = 0; j < nv; ++j) {
      const std::size_t k = i * nv + j;
      over[k] = !inside || inside->Perform(gp_Pnt2d(us[i], vs[j])) != TopAbs_OUT;
      if (!over[k]) {
        continue;
      }
      any = true;
      normals[k] = after(us[i], vs[j]);
      const gp_Vec was = before(us[i], vs[j]);
      const double width = (i > 0 ? us[i] - us[i - 1] : us[1] - us[0]) * (j > 0 ? vs[j] - vs[j - 1] : vs[1] - vs[0]);
      const double size = normals[k].Magnitude();
      area += size * width;
      was_area += was.Magnitude() * width;
      if (was.Magnitude() > 0.0) {
        shares[k] = normals[k].Dot(was) / was.SquareMagnitude();
      }
      if (size > 0.0 && was.Magnitude() > 0.0) {
        const double turn = normals[k].Dot(was) / (size * was.Magnitude());
        least = std::min(least, turn);
        most = std::max(most, turn);
      }
    }
  }
  if (!any) {
    return; // narrower than the stations lie apart
  }
  if (area <= 1.0e-7 * was_area) {
    throw std::invalid_argument("the moves leave the face no area: its control points lie on one line or point");
  }
  if (most < -0.999) {
    throw std::invalid_argument("the moves turn the whole face over onto its other side; move the control points "
                                "less far");
  }
  // From one place to the next the normal may turn, but through no fold,
  // where the surface runs back on itself.
  const auto folded = [&](const auto& normal, gp_Pnt2d a, gp_Pnt2d b) {
    gp_Vec na = normal(a.X(), a.Y());
    gp_Vec nb = normal(b.X(), b.Y());
    for (int round = 0; round < 40; ++round) {
      const gp_Pnt2d m(a.X() + 0.49 * (b.X() - a.X()), a.Y() + 0.49 * (b.Y() - a.Y()));
      const gp_Vec nm = normal(m.X(), m.Y());
      const double sm = nm.Magnitude();
      if (sm <= 0.0) {
        return true;
      }
      if (na.Dot(nm) < -0.5 * na.Magnitude() * sm) {
        b = m;
        nb = nm;
      } else if (nm.Dot(nb) < -0.5 * nb.Magnitude() * sm) {
        a = m;
        na = nm;
      } else {
        return false;
      }
    }
    return true;
  };
  const auto refuse = [&](const gp_Pnt2d& uv) {
    const gp_Pnt2d at = map(uv);
    throw std::invalid_argument(placed_error("the moves fold the face back onto itself; move the control points "
                                             "less far",
                                             "the moves fold the face back onto itself",
                                             {point_place(surface.Value(at.X(), at.Y()))}));
  };
  // A curved face does not turn back at once but round an edge as good as
  // sharp: from `a` to `b`, one of them showing the other side, the place
  // where it turns is looked at. Whether it is rounder than `sharpest`.
  double sharpest = 0.0;
  {
    gp_Pnt corners[2];
    for (const int way : {1, 2, 3}) {
      double low = 1.0e300;
      double high = -1.0e300;
      for (const gp_Pnt& pole : surface.Poles()) {
        low = std::min(low, pole.Coord(way));
        high = std::max(high, pole.Coord(way));
      }
      corners[0].SetCoord(way, low);
      corners[1].SetCoord(way, high);
    }
    sharpest = 1.0e-3 * corners[0].Distance(corners[1]);
  }
  const auto turned_sharply = [&](gp_Pnt2d a, gp_Pnt2d b) {
    const gp_Pnt2d start = a;
    const gp_Vec2d way(a, b);
    const auto along = [&](double t) { return start.Translated(way * t); };
    const auto side = [&](double t) {
      const gp_Pnt2d uv = along(t);
      return after(uv.X(), uv.Y()).Dot(before(uv.X(), uv.Y())) < 0.0;
    };
    double from = 0.0;
    double to = 1.0;
    const bool first = side(from);
    for (int round = 0; round < 50; ++round) {
      const double middle = 0.5 * (from + to);
      (side(middle) == first ? from : to) = middle;
    }
    // The least stretch round the place over which a surface turns by a
    // tenth of a radian: its radius there.
    const auto radius = [&](const auto& normal, const auto& point) {
      for (double half = 1.0e-9; half < 1.0; half *= 2.0) {
        const gp_Pnt2d p = along(std::max(0.0, from - half));
        const gp_Pnt2d q = along(std::min(1.0, to + half));
        const gp_Vec np = normal(p.X(), p.Y());
        const gp_Vec nq = normal(q.X(), q.Y());
        if (np.Magnitude() <= 0.0 || nq.Magnitude() <= 0.0) {
          continue;
        }
        const double angle = np.Angle(nq);
        if (angle > 0.1) {
          return point(p).Distance(point(q)) / angle;
        }
      }
      return std::numeric_limits<double>::infinity();
    };
    const auto now = [&](const gp_Pnt2d& uv) {
      const gp_Pnt2d at = map(uv);
      return surface.Value(at.X(), at.Y());
    };
    const auto was = [&](const gp_Pnt2d& uv) { return face.source->Value(uv.X(), uv.Y()); };
    return radius(after, now) < sharpest && !(radius(before, was) < sharpest);
  };
  std::vector<std::pair<double, std::size_t>> lows;
  for (std::size_t i = 0; i < us.size(); ++i) {
    for (std::size_t j = 0; j < nv; ++j) {
      const std::size_t k = i * nv + j;
      if (!over[k]) {
        continue;
      }
      bool lowest = shares[k] > 0.0 && shares[k] < 0.5;
      for (const auto& [ni, nj] : {std::pair(i + 1, j), std::pair(i, j + 1), std::pair(i - 1, j), std::pair(i, j - 1)}) {
        if (ni >= us.size() || nj >= nv || !over[ni * nv + nj]) {
          continue; // one before the first is past the last
        }
        const double beside = shares[ni * nv + nj];
        lowest = lowest && shares[k] <= beside;
        if (shares[k] * beside < 0.0 && turned_sharply({us[i], vs[j]}, {us[ni], vs[nj]})) {
          refuse({us[i], vs[j]});
        }
      }
      if (lowest) {
        lows.emplace_back(shares[k], k);
      }
    }
  }
  // Between the places looked at: from those that come nearest to it.
  std::sort(lows.begin(), lows.end());
  lows.resize(std::min<std::size_t>(lows.size(), 16));
  for (const auto& [share, k] : lows) {
    const gp_Pnt2d start(us[k / nv], vs[k % nv]);
    gp_Pnt2d best = start;
    double least_share = share;
    double step_u = (us.back() - us.front()) / static_cast<double>(us.size());
    double step_v = (vs.back() - vs.front()) / static_cast<double>(nv);
    for (int round = 0; round < 24 && least_share >= 0.0; ++round) {
      bool moved = false;
      for (const auto& [du, dv] : {std::pair{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
        const gp_Pnt2d there(std::clamp(best.X() + du * step_u, u1, u2), std::clamp(best.Y() + dv * step_v, v1, v2));
        const gp_Vec was = before(there.X(), there.Y());
        if (was.Magnitude() <= 0.0 || (inside && inside->Perform(there) == TopAbs_OUT)) {
          continue;
        }
        const double here = after(there.X(), there.Y()).Dot(was) / was.SquareMagnitude();
        if (here < least_share) {
          least_share = here;
          best = there;
          moved = true;
        }
      }
      if (!moved) {
        step_u *= 0.5;
        step_v *= 0.5;
      }
    }
    if (!(least_share < 0.0)) {
      continue;
    }
    if (turned_sharply(start, best)) {
      refuse(best);
    }
    // The edge it turns round is sharper on one side than on another.
    const double wide_u = (us.back() - us.front()) / static_cast<double>(us.size());
    const double wide_v = (vs.back() - vs.front()) / static_cast<double>(nv);
    for (const auto& [du, dv] : {std::pair{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
      const gp_Pnt2d there(std::clamp(best.X() + du * wide_u, u1, u2), std::clamp(best.Y() + dv * wide_v, v1, v2));
      if (after(there.X(), there.Y()).Dot(before(there.X(), there.Y())) > 0.0 && turned_sharply(there, best)) {
        refuse(best);
      }
    }
  }
  for (std::size_t i = 0; i < us.size(); ++i) {
    for (std::size_t j = 0; j < nv; ++j) {
      const std::size_t k = i * nv + j;
      for (const auto& [ni, nj] : {std::pair(i + 1, j), std::pair(i, j + 1)}) {
        if (ni >= us.size() || nj >= nv || !over[k] || !over[ni * nv + nj]) {
          continue;
        }
        const gp_Vec& a = normals[k];
        const gp_Vec& b = normals[ni * nv + nj];
        if (a.Dot(b) >= -0.5 * a.Magnitude() * b.Magnitude()) {
          continue;
        }
        const gp_Pnt2d from(us[i], vs[j]);
        const gp_Pnt2d to(us[ni], vs[nj]);
        if (folded(after, from, to) && !folded(before, from, to)) {
          refuse(from);
        }
      }
    }
  }
}

// The face `f` of `body` (a working copy, changed in place) on the surface
// of `next`: the same edges in the face's parameters. An edge that stays
// where it was is the same edge on the new surface, so the faces beside it
// stay joined; one that moves is made anew, refused where another face
// holds it.
ShapePtr on_surface(const Shape& body, int f, const FaceNet& face, const occ::handle<Geom_BSplineSurface>& surface,
                    const detail::ParameterMap& map) {
  // Forward: an edge's two curves along a seam are told apart by its
  // orientation on the forward face.
  const TopoDS_Face old = TopoDS::Face(body.face(f).Oriented(TopAbs_FORWARD));
  refuse_flattened(old, face, *surface, map);
  const Placement at{face, *surface, map};
  const double u_size = face.u2 - face.u1;
  const double v_size = face.v2 - face.v1;
  const TopLoc_Location here;
  BRep_Builder builder;
  const detail::EdgeFaces beside(body);

  // What each edge does, and where its ends go.
  struct Moved {
    TopoDS_Edge edge; // forward
    double by = 0.0;
    bool stays = false;
    TopoDS_Edge made;
  };
  std::map<int, Moved> edges;
  struct End {
    gp_Pnt to;
    double was = 0.0; // the face's distance from it before
    bool held = false; // by an edge that stays, or another face
    TopoDS_Vertex made;
  };
  std::map<int, End> ends;
  std::map<int, bool> foreign; // vertices of other faces too
  for (int g = 0; g < body.face_count(); ++g) {
    if (g == f) {
      continue;
    }
    for (TopExp_Explorer it(body.face(g), TopAbs_VERTEX); it.More(); it.Next()) {
      foreign[body.vertex_index(it.Current())] = true;
    }
  }
  for (TopExp_Explorer it(old, TopAbs_EDGE); it.More(); it.Next()) {
    const TopoDS_Edge edge = TopoDS::Edge(it.Current().Oriented(TopAbs_FORWARD));
    const int e = body.edge_index(edge);
    if (edges.count(e) != 0) {
      continue;
    }
    Moved moved;
    moved.edge = edge;
    double first = 0.0;
    double last = 0.0;
    const occ::handle<Geom2d_Curve> pcurve = BRep_Tool::CurveOnSurface(edge, old, first, last);
    const std::vector<double> breaks = detail::breaks_along(pcurve, first, last, face, *surface);
    moved.by = detail::largest_along(breaks, 240, [&](double t) {
      const gp_Pnt2d uv = pcurve->Value(t);
      return at.before(uv).Distance(at.after(uv));
    });
    const std::vector<int> faces = beside.at(e);
    const bool joined = std::any_of(faces.begin(), faces.end(), [f](int g) { return g != f; });
    if (joined && moved.by > kStays) {
      // Held against the edge's own curve and the faces beside it, which
      // stay: what features before this one left open counts too.
      double from = 0.0;
      double to = 0.0;
      const occ::handle<Geom_Curve> curve = BRep_Tool::Curve(edge, from, to);
      struct Beside {
        occ::handle<Geom2d_Curve> on;
        occ::handle<Geom_Surface> surface;
      };
      std::vector<Beside> others;
      for (const int g : faces) {
        if (g == f) {
          continue;
        }
        const TopoDS_Face other = TopoDS::Face(body.face(g).Oriented(TopAbs_FORWARD));
        double a = 0.0;
        double b = 0.0;
        const occ::handle<Geom2d_Curve> on = BRep_Tool::CurveOnSurface(edge, other, a, b);
        if (!on.IsNull()) {
          others.push_back({on, BRep_Tool::Surface(other)});
        }
      }
      const auto off = [&](double t, const gp_Pnt& p) {
        double most = curve.IsNull() ? 0.0 : curve->Value(t).Distance(p);
        for (const Beside& other : others) {
          const gp_Pnt2d uv = other.on->Value(t);
          most = std::max(most, other.surface->Value(uv.X(), uv.Y()).Distance(p));
        }
        return most;
      };
      const double was =
          detail::largest_along(breaks, 240, [&](double t) { return off(t, at.before(pcurve->Value(t))); });
      const double is =
          detail::largest_along(breaks, 240, [&](double t) { return off(t, at.after(pcurve->Value(t))); });
      if (is > kJoined && is > was + kStays) {
        const std::string name = body.edge_name(e);
        throw std::invalid_argument(placed_error(
            "the face would come off a face joined to it, by " + number(is) +
                " mm; keep that side (G0), or unstitch the faces first",
            "edge " + name + " would lie " + number(is) + " mm off (at most " + number(kJoined) +
                " mm) while another face holds it",
            {edge_place(name)}));
      }
    }
    moved.stays = joined || moved.by <= kStays;
    TopoDS_Vertex start;
    TopoDS_Vertex finish;
    TopExp::Vertices(edge, start, finish);
    for (const auto& [vertex, t] : {std::pair(start, first), std::pair(finish, last)}) {
      if (vertex.IsNull()) {
        continue;
      }
      const int v = body.vertex_index(vertex);
      const gp_Pnt2d uv = pcurve->Value(t);
      End& end = ends[v];
      end.to = at.after(uv);
      end.was = std::max(end.was, at.before(uv).Distance(BRep_Tool::Pnt(vertex)));
      end.held = end.held || moved.stays || foreign.count(v) != 0;
    }
    edges.emplace(e, moved);
  }
  for (auto& [v, end] : ends) {
    const TopoDS_Vertex vertex = TopoDS::Vertex(body.vertex(v).Oriented(TopAbs_FORWARD));
    if (end.held) {
      // From the corner itself, which stays.
      const double off = BRep_Tool::Pnt(vertex).Distance(end.to);
      if (off > kJoined && off > end.was + kStays) {
        const std::string name = body.vertex_name(v);
        throw std::invalid_argument(placed_error(
            "the face would come off a face that meets it at a corner, by " + number(off) + " mm",
            "vertex " + name + " would lie " + number(off) + " mm off while another face holds it",
            {vertex_place(name)}));
      }
      builder.UpdateVertex(vertex, BRep_Tool::Pnt(vertex).Distance(end.to) * 1.01 + Precision::Confusion());
      end.made = vertex;
    } else {
      builder.MakeVertex(end.made, end.to, Precision::Confusion());
    }
  }

  TopoDS_Face fresh;
  builder.MakeFace(fresh, surface, here, Precision::Confusion());
  for (auto& [e, moved] : edges) {
    const TopoDS_Edge& edge = moved.edge;
    double first = 0.0;
    double last = 0.0;
    const occ::handle<Geom2d_Curve> one = BRep_Tool::CurveOnSurface(edge, old, first, last);
    const bool seam = BRep_Tool::IsClosed(edge, old);
    occ::handle<Geom2d_Curve> two;
    if (seam) {
      two = BRep_Tool::CurveOnSurface(TopoDS::Edge(edge.Reversed()), old, first, last);
    }
    const auto on_face = [&](const TopoDS_Edge& to, const occ::handle<Geom2d_Curve>& a,
                             const occ::handle<Geom2d_Curve>& b, double tolerance) {
      if (seam) {
        builder.UpdateEdge(to, a, b, surface, here, tolerance);
      } else {
        builder.UpdateEdge(to, a, surface, here, tolerance);
      }
    };
    if (moved.stays) {
      const occ::handle<Geom2d_Curve> a = mapped(one, first, last, map, *surface);
      const occ::handle<Geom2d_Curve> b = seam ? mapped(two, first, last, map, *surface) : a;
      double tolerance = BRep_Tool::Tolerance(edge);
      if (!BRep_Tool::Degenerated(edge)) {
        double from = 0.0;
        double to = 0.0;
        const occ::handle<Geom_Curve> curve = BRep_Tool::Curve(edge, from, to);
        if (!curve.IsNull()) {
          double gap = curve_gap(*curve, a, *surface, first, last);
          if (seam) {
            gap = std::max(gap, curve_gap(*curve, b, *surface, first, last));
          }
          tolerance = std::max(tolerance, covering(gap));
        }
      }
      on_face(edge, a, b, tolerance);
      moved.made = edge;
      continue;
    }
    TopoDS_Edge made;
    if (BRep_Tool::Degenerated(edge)) {
      builder.MakeEdge(made);
      const occ::handle<Geom2d_Curve> a = mapped(one, first, last, map, *surface);
      on_face(made, a, a, Precision::Confusion());
      builder.Degenerated(made, true);
    } else {
      occ::handle<Geom_Curve> curve;
      occ::handle<Geom2d_Curve> a;
      occ::handle<Geom2d_Curve> b;
      const std::optional<IsoLine> line = iso_line(*one, first, last, map, u_size, v_size);
      const std::optional<IsoLine> other =
          seam ? iso_line(*two, first, last, map, u_size, v_size) : std::optional<IsoLine>();
      if (line && (!seam || other)) {
        // The surface's own curve, its parameter the edge's.
        const double sense = line->to > line->from ? 1.0 : -1.0;
        const double low = std::min(line->from, line->to);
        const double high = std::max(line->from, line->to);
        occ::handle<Geom_BSplineCurve> iso = occ::down_cast<Geom_BSplineCurve>(
            line->keeps_u ? surface->UIso(line->value) : surface->VIso(line->value));
        iso = occ::down_cast<Geom_BSplineCurve>(iso->Copy());
        iso->Segment(low, high);
        first = sense > 0.0 ? low : -high;
        last = sense > 0.0 ? high : -low;
        if (sense < 0.0) {
          iso->Reverse();
        }
        NCollection_Array1<double> knots = iso->Knots();
        const double k1 = knots.First();
        const double k2 = knots.Last();
        for (double& k : knots) {
          k = first + (k - k1) / (k2 - k1) * (last - first);
        }
        iso->SetKnots(knots);
        curve = iso;
        const auto straight = [&](const IsoLine& l) -> occ::handle<Geom2d_Curve> {
          return l.keeps_u ? new Geom2d_Line(gp_Pnt2d(l.value, 0.0), gp_Dir2d(0.0, sense))
                           : new Geom2d_Line(gp_Pnt2d(0.0, l.value), gp_Dir2d(sense, 0.0));
        };
        a = straight(*line);
        b = seam ? straight(*other) : a;
      } else {
        a = mapped(one, first, last, map, *surface);
        b = seam ? mapped(two, first, last, map, *surface) : a;
        const occ::handle<Geom2dAdaptor_Curve> on = new Geom2dAdaptor_Curve(a, first, last);
        const occ::handle<GeomAdaptor_Surface> base = new GeomAdaptor_Surface(surface);
        Adaptor3d_CurveOnSurface lying(on, base);
        double most = 0.0;
        double mean = 0.0;
        GeomLib::BuildCurve3d(1.0e-6, lying, first, last, curve, most, mean, GeomAbs_C1, 14, 200);
        if (curve.IsNull()) {
          throw std::runtime_error("an edge of the face could not be made on the new surface");
        }
      }
      double gap = curve_gap(*curve, a, *surface, first, last);
      if (seam) {
        gap = std::max(gap, curve_gap(*curve, b, *surface, first, last));
      }
      const double tolerance = std::max(Precision::Confusion(), covering(gap));
      builder.MakeEdge(made, curve, tolerance);
      on_face(made, a, b, tolerance);
    }
    builder.Range(made, first, last);
    TopoDS_Vertex start;
    TopoDS_Vertex finish;
    TopExp::Vertices(edge, start, finish);
    for (const auto& [vertex, orientation] :
         {std::pair(start, TopAbs_FORWARD), std::pair(finish, TopAbs_REVERSED)}) {
      if (!vertex.IsNull()) {
        const TopoDS_Vertex& end = ends.at(body.vertex_index(vertex)).made;
        builder.UpdateVertex(end, BRep_Tool::Tolerance(made) * 1.01);
        builder.Add(made, end.Oriented(orientation));
      }
    }
    moved.made = made;
  }
  for (const auto& [e, moved] : edges) {
    TopoDS_Vertex start;
    TopoDS_Vertex finish;
    TopExp::Vertices(moved.made, start, finish);
    for (const TopoDS_Vertex& vertex : {start, finish}) {
      if (!vertex.IsNull() && moved.stays) {
        builder.UpdateVertex(vertex, BRep_Tool::Tolerance(moved.made));
      }
    }
  }
  for (TopoDS_Iterator wires(old); wires.More(); wires.Next()) {
    if (wires.Value().ShapeType() != TopAbs_WIRE) {
      continue;
    }
    const TopoDS_Shape& wire = wires.Value();
    TopoDS_Wire made;
    builder.MakeWire(made);
    for (TopoDS_Iterator it(wire.Oriented(TopAbs_FORWARD)); it.More(); it.Next()) {
      builder.Add(made, edges.at(body.edge_index(it.Value())).made.Oriented(it.Value().Orientation()));
    }
    made.Closed(wire.Closed());
    builder.Add(fresh, made.Oriented(wire.Orientation()));
  }
  fresh.Orientation(body.face(f).Orientation());

  // The body with the face in its place.
  const std::function<TopoDS_Shape(const TopoDS_Shape&)> rebuilt = [&](const TopoDS_Shape& shape) -> TopoDS_Shape {
    if (shape.ShapeType() == TopAbs_FACE) {
      return shape.IsSame(old) ? fresh.Oriented(shape.Orientation()) : shape;
    }
    if (!TopExp_Explorer(shape, TopAbs_FACE).More()) {
      return shape;
    }
    TopoDS_Shape made;
    if (shape.ShapeType() == TopAbs_SHELL) {
      TopoDS_Shell shell;
      builder.MakeShell(shell);
      made = shell;
    } else if (shape.ShapeType() == TopAbs_COMPOUND) {
      TopoDS_Compound compound;
      builder.MakeCompound(compound);
      made = compound;
    } else {
      throw std::invalid_argument("the body is not made of surfaces alone");
    }
    for (TopoDS_Iterator it(shape); it.More(); it.Next()) {
      builder.Add(made, rebuilt(it.Value()));
    }
    made.Closed(shape.Closed());
    return made;
  };
  TopoDS_Shape result = rebuilt(body.occt());
  if (result.ShapeType() == TopAbs_FACE) {
    TopoDS_Shell shell;
    builder.MakeShell(shell);
    builder.Add(shell, result);
    result = shell;
  }
  BRepTools::RemoveUnusedPCurves(result);
  for (auto& [e, moved] : edges) {
    for (const int g : beside.at(e)) {
      if (g != f) {
        BRepLib::EncodeRegularity(moved.made, fresh, body.face(g));
      } else if (BRep_Tool::IsClosed(moved.made, fresh)) {
        BRepLib::EncodeRegularity(moved.made, fresh, fresh);
      }
    }
  }
  if (!BRepCheck_Analyzer(result).IsValid()) {
    throw std::invalid_argument("the result is not a valid surface: its border or its trims cross themselves");
  }
  std::vector<Shape::NamedFace> names;
  for (int g = 0; g < body.face_count(); ++g) {
    names.push_back({g == f ? TopoDS_Shape(fresh) : TopoDS_Shape(body.face(g)), body.face_names(g)});
  }
  auto shape = std::make_shared<Shape>(result, names);
  if (body.has_open_edge_names()) {
    std::vector<Shape::NamedOpenEdge> open = body.named_open_edges();
    for (Shape::NamedOpenEdge& named_edge : open) {
      const auto found = edges.find(body.edge_index(named_edge.edge));
      if (found != edges.end()) {
        named_edge.edge = found->second.made;
      }
    }
    shape->set_open_edge_names(open);
  }
  return shape;
}

// --- The moves

struct Net {
  FaceNet face;
  bool exact = true; // the net before the moves is the face's surface
  int nu = 0;
  int nv = 0;
  std::vector<bool> locked;
  std::vector<gp_Pnt> before;
  std::vector<gp_Pnt> after;
};

std::size_t slot(const Net& net, int u, int v) {
  return static_cast<std::size_t>(u) * static_cast<std::size_t>(net.nv) + static_cast<std::size_t>(v);
}

void apply_moves(Net& net, const SurfaceEdit& edit) {
  const std::array<bool, 4> points = detail::collapsed_sides(*net.face.net);
  // The points that are one with (u, v): a side collapsed to a point.
  const auto with = [&](std::vector<bool>& set, int u, int v) {
    set[slot(net, u, v)] = true;
    for (int side = 0; side < 4; ++side) {
      if (!points[static_cast<std::size_t>(side)]) {
        continue;
      }
      const bool on = side == kUStart ? u == 0 : side == kUEnd ? u == net.nu - 1 : side == kVStart ? v == 0
                                                                                                  : v == net.nv - 1;
      if (!on) {
        continue;
      }
      for (int k = 0; k < (side < 2 ? net.nv : net.nu); ++k) {
        set[side < 2 ? slot(net, u, k) : slot(net, k, v)] = true;
      }
    }
  };
  for (std::size_t m = 0; m < edit.moves.size(); ++m) {
    const PoleMove& move = edit.moves[m];
    const std::string which = "move " + std::to_string(m + 1);
    if ((move.u < 0 && move.v < 0) || move.u >= net.nu || move.v >= net.nv) {
      throw std::invalid_argument(placed_error(
          "a move takes a control point the face does not have",
          which + " takes u " + std::to_string(move.u) + ", v " + std::to_string(move.v) + " of a net of " +
              std::to_string(net.nu) + " by " + std::to_string(net.nv) + " (counted from 0)"));
    }
    if (!std::isfinite(move.offset.Magnitude()) || !(move.radius >= 0.0) || !std::isfinite(move.radius)) {
      throw std::invalid_argument("a move's offset and radius must be finite, the radius 0 or more");
    }
    std::vector<bool> taken(net.before.size(), false);
    for (int u = move.u < 0 ? 0 : move.u; u < (move.u < 0 ? net.nu : move.u + 1); ++u) {
      for (int v = move.v < 0 ? 0 : move.v; v < (move.v < 0 ? net.nv : move.v + 1); ++v) {
        with(taken, u, v);
      }
    }
    std::vector<gp_Pnt> centers;
    for (std::size_t k = 0; k < taken.size(); ++k) {
      if (!taken[k]) {
        continue;
      }
      if (net.locked[k]) {
        throw std::invalid_argument(placed_error(
            "a move takes a control point of a locked border or trimmed edge; unlock it, move another point, or "
            "rebuild the face with more patches first",
            which + " takes the control point u " + std::to_string(k / static_cast<std::size_t>(net.nv)) + ", v " +
                std::to_string(k % static_cast<std::size_t>(net.nv)) + ", which is locked",
            {point_place(net.before[k])}));
      }
      centers.push_back(net.before[k]);
    }
    for (std::size_t k = 0; k < taken.size(); ++k) {
      double share = taken[k] ? 1.0 : 0.0;
      if (!taken[k] && !net.locked[k] && move.radius > 0.0) {
        double nearest = std::numeric_limits<double>::infinity();
        for (const gp_Pnt& center : centers) {
          nearest = std::min(nearest, center.Distance(net.before[k]));
        }
        const double t = nearest / move.radius;
        if (t < 1.0) {
          share = move.linear ? 1.0 - t : 1.0 - t * t * (3.0 - 2.0 * t);
        }
      }
      if (share > 0.0) {
        net.after[k].Translate(move.offset * share);
      }
    }
  }
}

Net net_of(const Shape& body, int f, const SurfaceEdit& edit) {
  Net net;
  net.face = detail::face_net(body.face(f));
  const std::vector<detail::FaceEdge> edges = detail::face_edges(body.face(f), net.face);
  const std::array<bool, 4> collapsed = detail::collapsed_sides(*net.face.net);
  const auto check_sides = [&] {
    for (std::size_t side = 0; side < 4; ++side) {
      const bool closed = side < 2 ? net.face.net->IsUPeriodic() : net.face.net->IsVPeriodic();
      if (edit.locks[side] != BorderHold::Free && closed) {
        throw std::invalid_argument(std::string("the face closes on itself in ") + (side < 2 ? "U" : "V") +
                                    ", so it has no border to lock there");
      }
      if (edit.locks[side] != BorderHold::Free && !collapsed[side] &&
          std::none_of(edges.begin(), edges.end(),
                       [side](const detail::FaceEdge& edge) { return edge.side == static_cast<int>(side); })) {
        constexpr std::array<const char*, 4> kNames{"U start", "U end", "V start", "V end"};
        throw std::invalid_argument(std::string("the face is trimmed inside its surface and has no edge at the ") +
                                    kNames[side] + " side, so a lock there holds nothing of it; lock its trimmed "
                                                   "edges instead");
      }
    }
  };
  check_sides();
  if (edit.rebuild) {
    BorderHolds holds = edit.locks;
    for (BorderHold& hold : holds) {
      hold = std::max(hold, BorderHold::G0);
    }
    for (std::size_t side = 0; side < 4; ++side) {
      if (side < 2 ? net.face.net->IsUPeriodic() : net.face.net->IsVPeriodic()) {
        holds[side] = BorderHold::Free;
      }
    }
    detail::Refit refitted = detail::refit(body.face(f), net.face, *edit.rebuild, holds,
                                           edit.lock_trims ? BorderHold::G2 : BorderHold::G0);
    net.face = std::move(refitted.face);
    net.exact = refitted.exact;
  }
  const Geom_BSplineSurface& surface = *net.face.net;
  net.nu = surface.NbUPoles();
  net.nv = surface.NbVPoles();
  if (!edit.moves.empty() && (edit.u_count != net.nu || edit.v_count != net.nv)) {
    throw std::invalid_argument("the face has a net of " + std::to_string(net.nu) + " by " + std::to_string(net.nv) +
                                " control points now, and the moves were made on one of " +
                                std::to_string(edit.u_count) + " by " + std::to_string(edit.v_count) +
                                "; edit the feature and move the points again");
  }
  const std::array<int, 4> now{surface.UDegree(), surface.VDegree(), surface.NbUKnots() - 1, surface.NbVKnots() - 1};
  const std::array<int, 4> then{edit.u_degree, edit.v_degree, edit.u_spans, edit.v_spans};
  for (std::size_t k = 0; k < now.size() && !edit.moves.empty(); ++k) {
    if (then[k] > 0 && then[k] != now[k]) {
      const bool degree = k < 2;
      const std::size_t u = degree ? 0 : 2;
      const std::string what = degree ? "degree " : "patches ";
      const auto pair = [&](const std::array<int, 4>& of) {
        return (of[u] > 0 ? std::to_string(of[u]) : "any") + " by " + (of[u + 1] > 0 ? std::to_string(of[u + 1]) : "any");
      };
      throw std::invalid_argument("the face's net has as many control points as before but " + what + pair(now) +
                                  " now, and the moves were made on " + what + pair(then) +
                                  ", so they would move other places of the face; edit the feature and move the points "
                                  "again");
    }
  }
  const std::vector<bool> trims =
      edit.lock_trims ? detail::shaping_trims(net.face, edges) : std::vector<bool>();
  for (int u = 0; u < net.nu; ++u) {
    for (int v = 0; v < net.nv; ++v) {
      const std::array<int, 4> row{u, net.nu - 1 - u, v, net.nv - 1 - v};
      bool locked = false;
      for (std::size_t side = 0; side < 4; ++side) {
        locked = locked || row[side] < static_cast<int>(edit.locks[side]);
      }
      net.locked.push_back(locked || (!trims.empty() && trims[slot(net, u, v)]));
      net.before.push_back(surface.Pole(u + 1, v + 1));
    }
  }
  net.after = net.before;
  apply_moves(net, edit);
  return net;
}

} // namespace

SurfacePoles surface_poles(const Shape& body, const std::string& face, const SurfaceEdit& edit) {
  return named("surface control points", [&] {
    const int f = one_face(body, face);
    const Net net = net_of(body, f, edit);
    const Geom_BSplineSurface& surface = *net.face.net;
    SurfacePoles out;
    out.u_degree = surface.UDegree();
    out.v_degree = surface.VDegree();
    out.u_count = net.nu;
    out.v_count = net.nv;
    out.u_closed = surface.IsUPeriodic();
    out.v_closed = surface.IsVPeriodic();
    out.rational = surface.IsURational() || surface.IsVRational();
    out.trimmed = !net.face.natural;
    out.u_knots.assign(surface.UKnots().begin(), surface.UKnots().end());
    out.v_knots.assign(surface.VKnots().begin(), surface.VKnots().end());
    out.u_multiplicities.assign(surface.UMultiplicities().begin(), surface.UMultiplicities().end());
    out.v_multiplicities.assign(surface.VMultiplicities().begin(), surface.VMultiplicities().end());
    out.poles = net.before;
    out.moved = net.after;
    out.locked = net.locked;
    for (int u = 1; u <= net.nu; ++u) {
      for (int v = 1; v <= net.nv; ++v) {
        out.weights.push_back(surface.Weight(u, v));
      }
    }
    out.deviation = net.exact ? net.face.conversion : detail::largest_deviation(body.face(f), net.face);
    return out;
  });
}

ShapePtr edit_surface(const Shape& body, const std::string& face, const SurfaceEdit& edit) {
  return named("edit surface", [&] {
    require_sheet(body);
    const int f = one_face(body, face);
    const Net net = net_of(body, f, edit);
    const occ::handle<Geom_BSplineSurface> surface =
        occ::down_cast<Geom_BSplineSurface>(net.face.net->Copy());
    for (int u = 0; u < net.nu; ++u) {
      for (int v = 0; v < net.nv; ++v) {
        const gp_Pnt& to = net.after[slot(net, u, v)];
        if (to.Distance(net.before[slot(net, u, v)]) > 0.0) {
          surface->SetPole(u + 1, v + 1, to);
        }
      }
    }
    const ShapePtr copy = detail::working_copy(body);
    ShapePtr result = on_surface(*copy, f, net.face, surface, net.face.map);
    if (!net.exact) {
      result->add_info("The rebuilt net lies within " +
                       number(detail::largest_deviation(body.face(f), net.face)) +
                       " mm of the face before the moves");
    } else if (net.face.conversion > 0.0) {
      result->add_info("The face had to be turned into control points before the moves, within " +
                       number(net.face.conversion) + " mm");
    }
    return result;
  });
}

RebuiltSurface rebuild_surface(const Shape& body, const std::string& face, const NetFit& fit, BorderHold borders,
                               std::optional<double> tolerance) {
  if (tolerance) {
    detail::require_positive("the tolerance of the rebuilt face", *tolerance);
  }
  return named("rebuild surface", [&] {
    require_sheet(body);
    const int f = one_face(body, face);
    const FaceNet net = detail::face_net(body.face(f));
    BorderHolds holds{borders, borders, borders, borders};
    for (std::size_t side = 0; side < 4; ++side) {
      if (side < 2 ? net.net->IsUPeriodic() : net.net->IsVPeriodic()) {
        holds[side] = BorderHold::Free;
      }
    }
    const detail::Refit refitted = detail::refit(body.face(f), net, fit, holds, borders);
    RebuiltSurface out;
    out.exact = refitted.exact;
    out.deviation = refitted.exact ? net.conversion : detail::largest_deviation(body.face(f), refitted.face);
    out.u_count = refitted.face.net->NbUPoles();
    out.v_count = refitted.face.net->NbVPoles();
    if (tolerance && out.exact && out.deviation > *tolerance) {
      throw std::invalid_argument("the face's surface can only be turned into control points within " +
                                  number(out.deviation) + " mm, more than the tolerance of " + number(*tolerance) + " mm");
    }
    if (tolerance && out.deviation > *tolerance) {
      throw std::invalid_argument("the rebuilt face would lie up to " + number(out.deviation) +
                                  " mm from the face, more than the tolerance of " + number(*tolerance) +
                                  " mm; use more patches or a higher degree");
    }
    const ShapePtr copy = detail::working_copy(body);
    out.body = on_surface(*copy, f, refitted.face, refitted.face.net, refitted.face.map);
    return out;
  });
}

} // namespace mitcad::geometry
