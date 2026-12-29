// SPDX-License-Identifier: MIT
#pragma once

// How a surface meets the face beside a border, measured on the exact
// geometry by itself (not with the library's own measure): at many places
// along the shared edge, off the knots, the edge's distance from the
// surface, the angle between the normals and the normal curvatures across
// the edge. And the surfaces the continuity tests are made against.

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepLib.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GCE2d_MakeSegment.hxx>
#include <Geom2d_TrimmedCurve.hxx>
#include <GeomAPI_Interpolate.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_Surface.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <NCollection_HArray1.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Vertex.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Pnt.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>

#include "check.hpp"
#include "mitcad/geometry/path_sweep.hpp"
#include "mitcad/geometry/shape.hpp"

namespace test {

struct Measured {
  int stations = 0;
  double gap = 0.0;       // mm
  double angle = 0.0;     // degrees
  double curvature = 0.0; // the difference over what the limit allows
  double largest = 0.0;   // the largest normal curvature met, per mm

  void print(const char* what) const {
    std::printf("  %s: %d stations, gap %.3g mm, normals %.3g deg, curvature %.3g of the limit (up to %.3g /mm)\n", what,
                stations, gap, angle, curvature, largest);
  }
};

struct SurfacePoint {
  double gap = 1.0e9;
  gp_Vec normal;
  gp_Vec du, dv, duu, dvv, duv;

  // The curvature of the normal section along `w` (a tangent direction).
  double bending(const gp_Vec& w) const {
    const double e = du.Dot(du), f = du.Dot(dv), g = dv.Dot(dv);
    const double det = e * g - f * f;
    const double a = (w.Dot(du) * g - w.Dot(dv) * f) / det;
    const double b = (w.Dot(dv) * e - w.Dot(du) * f) / det;
    const gp_Vec second = duu * (a * a) + duv * (2 * a * b) + dvv * (b * b);
    return second.Dot(normal) / (du * a + dv * b).SquareMagnitude();
  }
};

// The nearest point of the shape's faces to p, its natural bounds kept to.
inline SurfacePoint on_faces(const TopoDS_Shape& shape, const gp_Pnt& p) {
  SurfacePoint best;
  for (TopExp_Explorer it(shape, TopAbs_FACE); it.More(); it.Next()) {
    const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(TopoDS::Face(it.Current()));
    double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
    surface->Bounds(u0, u1, v0, v1);
    const auto keep = [&](double u, double v) {
      SurfacePoint here;
      gp_Pnt q;
      surface->D2(u, v, q, here.du, here.dv, here.duu, here.dvv, here.duv);
      here.gap = q.Distance(p);
      here.normal = here.du.Crossed(here.dv);
      if (here.normal.Magnitude() > 1.0e-14 && here.gap < best.gap) {
        here.normal.Normalize();
        best = here;
      }
    };
    // Least squares from the nearest of a grid, held inside the bounds: a
    // point on a border has its foot on the bound itself.
    const auto finite = [](double x, double other) { return std::abs(x) > 1.0e50 ? other : x; };
    u0 = finite(u0, -500.0), u1 = finite(u1, 500.0), v0 = finite(v0, -500.0), v1 = finite(v1, 500.0);
    double u = u0, v = v0, least = 1.0e300;
    constexpr int kGrid = 60;
    for (int i = 0; i <= kGrid; ++i) {
      for (int j = 0; j <= kGrid; ++j) {
        const double a = u0 + (u1 - u0) * i / kGrid;
        const double b = v0 + (v1 - v0) * j / kGrid;
        const double d = surface->Value(a, b).SquareDistance(p);
        if (d < least) {
          least = d;
          u = a;
          v = b;
        }
      }
    }
    for (int k = 0; k < 50; ++k) {
      gp_Pnt q;
      gp_Vec du, dv;
      surface->D1(u, v, q, du, dv);
      const gp_Vec off(q, p);
      const double e = du.Dot(du), f = du.Dot(dv), g = dv.Dot(dv);
      const double det = e * g - f * f;
      if (!(det > 0.0)) {
        break;
      }
      const double a = (off.Dot(du) * g - off.Dot(dv) * f) / det;
      const double b = (off.Dot(dv) * e - off.Dot(du) * f) / det;
      // A closed surface goes on past its seam.
      const double nu = surface->IsUPeriodic() ? u + a : std::clamp(u + a, u0, u1);
      const double nv = surface->IsVPeriodic() ? v + b : std::clamp(v + b, v0, v1);
      const bool still = std::abs(nu - u) + std::abs(nv - v) < 1.0e-13 * (u1 - u0 + v1 - v0);
      u = nu;
      v = nv;
      if (still) {
        break;
      }
    }
    keep(u, v);
  }
  return best;
}

inline double diagonal(const TopoDS_Shape& shape) {
  Bnd_Box box;
  BRepBndLib::Add(shape, box);
  return std::sqrt(box.SquareExtent());
}

// `made` against `beside` (the neighbour's faces) at `count` places along
// `edge`, from near one end to near the other, at uneven steps.
inline void measure(Measured& result, const TopoDS_Shape& made, const TopoDS_Shape& beside, const TopoDS_Edge& edge,
                    int count = 97, double from = 0.0, double to = 1.0) {
  const BRepAdaptor_Curve curve(edge);
  const double a = curve.FirstParameter();
  const double b = curve.LastParameter();
  const double size = diagonal(made);
  for (int i = 0; i < count; ++i) {
    const double x = (i + 0.137 + 0.31 * std::sin(1.7 * i)) / count;
    const double t = a + (b - a) * (from + (to - from) * std::clamp(x, 0.0005, 0.9995));
    gp_Pnt p;
    gp_Vec along;
    curve.D1(t, p, along);
    const SurfacePoint here = on_faces(made, p);
    SurfacePoint there = on_faces(beside, p);
    ++result.stations;
    result.gap = std::max({result.gap, here.gap, there.gap});
    if (here.normal.Dot(there.normal) < 0.0) {
      there.normal.Reverse();
    }
    result.angle = std::max(result.angle, std::atan2(here.normal.Crossed(there.normal).Magnitude(),
                                                     here.normal.Dot(there.normal)) *
                                              180.0 / kPi);
    const double k = here.bending(along.Crossed(here.normal));
    const double l = there.bending(along.Crossed(there.normal));
    const double larger = std::max(std::abs(k), std::abs(l));
    result.largest = std::max(result.largest, larger);
    result.curvature = std::max(result.curvature, std::abs(k - l) / std::max(0.01 * larger, 1.0e-4 / size));
  }
}

// The largest distance of the curve from the shape's faces.
inline double off_faces(const TopoDS_Shape& made, const occ::handle<Geom_BSplineCurve>& curve, int count = 61) {
  double worst = 0.0;
  for (int i = 0; i <= count; ++i) {
    const double t = curve->FirstParameter() + (curve->LastParameter() - curve->FirstParameter()) * i / count;
    worst = std::max(worst, on_faces(made, curve->Value(t)).gap);
  }
  return worst;
}

// A gently waved surface z(x, y) of one bicubic net, x and y its
// parameters (a net uniform in x and y reproduces them): curved both ways
// and twisted, smooth everywhere.
inline occ::handle<Geom_BSplineSurface> waved(double x0, double x1, double y0, double y1) {
  constexpr int kSpans = 8;
  const int n = kSpans + 3;
  NCollection_Array1<double> uk(1, kSpans + 1), vk(1, kSpans + 1);
  NCollection_Array1<int> m(1, kSpans + 1);
  for (int i = 1; i <= kSpans + 1; ++i) {
    uk(i) = x0 + (x1 - x0) * (i - 1) / kSpans;
    vk(i) = y0 + (y1 - y0) * (i - 1) / kSpans;
    m(i) = i == 1 || i == kSpans + 1 ? 4 : 1;
  }
  const auto greville = [&](const NCollection_Array1<double>& k, int i) {
    const auto at = [&](int j) { return k(std::clamp(j - 2, 1, kSpans + 1)); };
    return (at(i + 1) + at(i + 2) + at(i + 3) - 0.0) / 3.0;
  };
  NCollection_Array2<gp_Pnt> poles(1, n, 1, n);
  for (int i = 1; i <= n; ++i) {
    for (int j = 1; j <= n; ++j) {
      const double x = greville(uk, i - 1);
      const double y = greville(vk, j - 1);
      poles(i, j) = gp_Pnt(x, y, 9.0 * std::sin(x / 26.0 + 0.4) * std::cos(y / 31.0) + 0.004 * x * y);
    }
  }
  return new Geom_BSplineSurface(poles, uk, vk, m, m, 3, 3);
}

// A surface body of the faces, named in order.
inline mitcad::geometry::ShapePtr sheet_of(const std::vector<TopoDS_Face>& faces, const std::vector<std::string>& names) {
  TopoDS_Shell shell;
  BRep_Builder builder;
  builder.MakeShell(shell);
  std::vector<mitcad::geometry::Shape::NamedFace> named;
  for (std::size_t i = 0; i < faces.size(); ++i) {
    builder.Add(shell, faces[i]);
    named.push_back({faces[i], {names[i]}});
  }
  return std::make_shared<mitcad::geometry::Shape>(shell, named);
}

// The part of the surface in the parameter range.
inline TopoDS_Face part_of(const occ::handle<Geom_Surface>& surface, double u0, double u1, double v0, double v1) {
  return BRepBuilderAPI_MakeFace(surface, u0, u1, v0, v1, 1.0e-7).Face();
}

// A part of the surface trimmed along slanting lines of its parameters,
// corner to corner: its edges are no parameter lines, their curves in space
// approximated as a trim's are.
inline TopoDS_Face trimmed(const occ::handle<Geom_Surface>& surface, const std::vector<gp_Pnt2d>& corners) {
  BRepBuilderAPI_MakeWire wire;
  std::vector<TopoDS_Vertex> vertices;
  for (const gp_Pnt2d& corner : corners) {
    vertices.push_back(BRepBuilderAPI_MakeVertex(surface->Value(corner.X(), corner.Y())).Vertex());
  }
  for (std::size_t i = 0; i < corners.size(); ++i) {
    const std::size_t j = (i + 1) % corners.size();
    const occ::handle<Geom2d_TrimmedCurve> line = GCE2d_MakeSegment(corners[i], corners[j]).Value();
    wire.Add(BRepBuilderAPI_MakeEdge(line, surface, vertices[i], vertices[j]).Edge());
  }
  TopoDS_Face face = BRepBuilderAPI_MakeFace(surface, wire.Wire()).Face();
  BRepLib::BuildCurves3d(face, 1.0e-6);
  return face;
}

// The edge of the shape whose middle is nearest to p.
inline TopoDS_Edge edge_near(const TopoDS_Shape& shape, const gp_Pnt& p) {
  TopoDS_Edge best;
  double least = 1.0e300;
  for (TopExp_Explorer it(shape, TopAbs_EDGE); it.More(); it.Next()) {
    const TopoDS_Edge edge = TopoDS::Edge(it.Current());
    if (BRep_Tool::Degenerated(edge)) {
      continue;
    }
    const BRepAdaptor_Curve curve(edge);
    const double d = curve.Value((curve.FirstParameter() + curve.LastParameter()) / 2).Distance(p);
    if (d < least) {
      least = d;
      best = edge;
    }
  }
  return best;
}

inline mitcad::geometry::PathCurve spline_piece(const std::string& name, const occ::handle<Geom_BSplineCurve>& curve) {
  mitcad::geometry::PathCurve piece;
  piece.name = name;
  piece.curve.kind = mitcad::geometry::ModelCurveKind::BSpline;
  piece.curve.degree = curve->Degree();
  for (int i = 1; i <= curve->NbPoles(); ++i) {
    piece.curve.poles.push_back(curve->Pole(i));
    if (curve->IsRational()) {
      piece.curve.weights.push_back(curve->Weight(i));
    }
  }
  for (int i = 1; i <= curve->NbKnots(); ++i) {
    piece.curve.knots.insert(piece.curve.knots.end(), static_cast<std::size_t>(curve->Multiplicity(i)), curve->Knot(i));
  }
  piece.curve.start = curve->StartPoint();
  piece.curve.end = curve->EndPoint();
  return piece;
}

// A curve through many points of a function on [0, 1], with its end slopes.
inline occ::handle<Geom_BSplineCurve> through(const std::function<gp_Pnt(double)>& f, int count = 120) {
  auto points = new NCollection_HArray1<gp_Pnt>(1, count + 1);
  auto params = new NCollection_HArray1<double>(1, count + 1);
  for (int i = 0; i <= count; ++i) {
    const double t = static_cast<double>(i) / count;
    points->SetValue(i + 1, f(t));
    params->SetValue(i + 1, t);
  }
  GeomAPI_Interpolate make(points, params, false, 1.0e-9);
  const double h = 1.0e-4;
  const auto slope = [&](double t, double step) {
    return (gp_Vec(f(t), f(t + step)) * 4.0 - gp_Vec(f(t), f(t + 2 * step))) / (2 * step);
  };
  make.Load(slope(0.0, h), slope(1.0, -h), false);
  make.Perform();
  return make.Curve();
}

} // namespace test
