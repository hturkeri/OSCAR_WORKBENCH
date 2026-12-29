// SPDX-License-Identifier: MIT
// Variable Offset: the new face's points measured along the normals of the
// old one against the distances asked for.

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepLib.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepTools.hxx>
#include <Geom2dAPI_Interpolate.hxx>
#include <Geom2d_BSplineCurve.hxx>
#include <Geom2d_Circle.hxx>
#include <Geom2d_Ellipse.hxx>
#include <GeomAPI.hxx>
#include <GeomAPI_IntCS.hxx>
#include <GeomAPI_ProjectPointOnCurve.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomLProp_SLProps.hxx>
#include <Geom_ConicalSurface.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_Line.hxx>
#include <Geom_Plane.hxx>
#include <Geom_SphericalSurface.hxx>
#include <Geom_SurfaceOfLinearExtrusion.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_HArray1.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Ax2.hxx>
#include <gp_Ax2d.hxx>
#include <gp_Ax3.hxx>
#include <gp_Circ.hxx>
#include <gp_Pln.hxx>

#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/variable_offset.hpp"
#include "sheet_checks.hpp"

#include "bundled_test.hpp"

namespace test {
namespace {

using geo::Law;
using geo::OffsetDistances;

OffsetDistances corners(double a, double b, double c, double d, bool smooth = false) {
  OffsetDistances out;
  out.corners = {a, b, c, d};
  out.smooth = smooth;
  return out;
}

OffsetDistances law(Law law, bool along_v) {
  OffsetDistances out;
  out.law = std::move(law);
  out.along_v = along_v;
  return out;
}

double smoothed(double x) { return x * x * (3 - 2 * x); }

struct Off {
  double distance = 0.0; // the farthest a normal's hit is from the distance asked
  double back = 0.0;     // the farthest a corner or an edge's point of the trims is off
  int points = 0;
  void print(const char* what) const {
    std::printf("  %s: %d normals, distance %.2e mm, trims %.2e mm\n", what, points, distance, back);
  }
};

// From points inside the old face along its normal: where the line meets
// the new faces' surfaces, against `wanted` by the shares of the range of
// the face's parameters. And the old edges' points moved the same way
// against the new edges.
Off measure(const TopoDS_Face& was, const geo::Shape& is, const std::function<double(double, double)>& wanted,
            double u1, double u2, double v1, double v2) {
  Off off;
  const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(was);
  const double turn = was.Orientation() == TopAbs_REVERSED ? -1.0 : 1.0;
  const auto normal_at = [&](double u, double v, gp_Pnt& p) {
    GeomLProp_SLProps props(surface, u, v, 1, 1e-9);
    p = props.Value();
    return gp_Vec(props.Normal()) * turn;
  };
  std::vector<occ::handle<Geom_Surface>> made;
  for (int f = 0; f < is.face_count(); ++f) {
    made.push_back(BRep_Tool::Surface(is.face(f)));
  }
  for (int i = 0; i <= 23; ++i) {
    for (int j = 0; j <= 23; ++j) {
      const double x = (i + 0.37) / 24.0, y = (j + 0.61) / 24.0;
      gp_Pnt p;
      const gp_Vec n = normal_at(u1 + (u2 - u1) * x, v1 + (v2 - v1) * y, p);
      double best = 1e9;
      for (const occ::handle<Geom_Surface>& target : made) {
        GeomAPI_IntCS hits(new Geom_Line(p, gp_Dir(n)), target);
        for (int k = 1; k <= hits.NbPoints(); ++k) {
          best = std::min(best, std::abs(gp_Vec(p, hits.Point(k)).Dot(n) - wanted(x, y)));
        }
      }
      off.distance = std::max(off.distance, best);
      ++off.points;
    }
  }
  for (TopExp_Explorer it(was, TopAbs_EDGE); it.More(); it.Next()) {
    const TopoDS_Edge edge = TopoDS::Edge(it.Current());
    if (BRep_Tool::Degenerated(edge)) {
      continue;
    }
    double first = 0, last = 0;
    const occ::handle<Geom2d_Curve> on = BRep_Tool::CurveOnSurface(edge, was, first, last);
    for (int i = 0; i <= 20; ++i) {
      const gp_Pnt2d uv = on->Value(first + (last - first) * i / 20.0);
      gp_Pnt p;
      const gp_Vec n = normal_at(uv.X(), uv.Y(), p);
      const gp_Pnt moved = p.Translated(n * wanted((uv.X() - u1) / (u2 - u1), (uv.Y() - v1) / (v2 - v1)));
      double best = 1e9;
      for (TopExp_Explorer other(is.occt(), TopAbs_EDGE); other.More(); other.Next()) {
        if (BRep_Tool::Degenerated(TopoDS::Edge(other.Current()))) {
          continue;
        }
        double a = 0, b = 0;
        const occ::handle<Geom_Curve> line = BRep_Tool::Curve(TopoDS::Edge(other.Current()), a, b);
        best = std::min({best, line->Value(a).Distance(moved), line->Value(b).Distance(moved)});
        GeomAPI_ProjectPointOnCurve foot(moved, line, a, b);
        if (foot.NbPoints() > 0) {
          best = std::min(best, foot.LowerDistance());
        }
      }
      off.back = std::max(off.back, best);
    }
  }
  return off;
}

void test_a_plane_with_four_distances() {
  const geo::ShapePtr flat = sheet(new Geom_Plane(gp_Ax3()), 0.0, 40.0, 0.0, 30.0);
  const geo::ShapePtr made = geo::variable_offset("F5", *flat, "", corners(1, 4, 2, 10));
  check_usable(made, "a saddle");
  CHECK(!made->find_faces("F5:offset(F2:side(c1))").empty());
  const auto wanted = [](double x, double y) { return (1 + 3 * x) * (1 - y) + (2 + 8 * x) * y; };
  const Off off = measure(flat->face(0), *made, wanted, 0, 40, 0, 30);
  off.print("plane");
  CHECK(off.distance < 1e-6 && off.back < 1e-6);
  // The surface itself is bilinear.
  const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(made->face(0));
  CHECK(surface->Value(20, 15).Distance(gp_Pnt(20, 15, 4.25)) < 1e-9);
  // Level at the sides, on a reversed face: the other way.
  const geo::ShapePtr under = sheet({TopoDS::Face(flat->face(0).Reversed())});
  const geo::ShapePtr smooth = geo::variable_offset("F5", *under, "", corners(1, 4, 2, 10, true));
  check_usable(smooth, "a smooth saddle");
  const Off level = measure(under->face(0), *smooth,
                            [&](double x, double y) { return wanted(smoothed(x), smoothed(y)); }, 0, 40, 0, 30);
  level.print("reversed plane, smooth");
  CHECK(level.distance < 1e-5 && level.back < 1e-5);
  CHECK(BRep_Tool::Surface(smooth->face(0))->Value(20, 15).Z() < -4.0);
}

void test_analytic_faces() {
  // A cylinder offset by a law along its axis is a cone.
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  const geo::ShapePtr tube = sheet(cylinder, 0.0, 2 * kPi, 0.0, 30.0);
  const geo::ShapePtr cone = geo::variable_offset("F5", *tube, "F2:side(c1)", law({{{0, 1}, {1, 7}}, false}, true));
  check_usable(cone, "a cone");
  CHECK(cone->face_count() == 1 && free_edges(*cone) == 2);
  double worst = 0.0;
  const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(cone->face(0));
  for (int i = 0; i <= 200; ++i) {
    for (int j = 0; j <= 10; ++j) {
      const gp_Pnt p = surface->Value(2 * kPi * i / 200.0, 3.0 * j);
      worst = std::max(worst, std::abs(std::hypot(p.X(), p.Y()) - (21.0 + p.Z() / 5.0)));
    }
  }
  std::printf("  a cone from a cylinder: %.2e mm off\n", worst);
  CHECK(worst < 1e-5);
  // Round the seam: equal ends, wavy between.
  const geo::ShapePtr wavy =
      geo::variable_offset("F5", *tube, "", law({{{0, 2}, {0.5, 6}, {1, 2}}, true}, false));
  check_usable(wavy, "a wavy tube");
  const Off round = measure(tube->face(0), *wavy,
                            [](double x, double) { return 2 + 4 * smoothed(x < 0.5 ? 2 * x : 2 - 2 * x); }, 0, 2 * kPi, 0, 30);
  round.print("wavy tube");
  CHECK(round.distance < 1e-5 && round.back < 1e-5);
  // A whole sphere, its poles kept points.
  const geo::ShapePtr ball = sheet(new Geom_SphericalSurface(gp_Ax3(), 15.0), 0, 2 * kPi, -kPi / 2, kPi / 2);
  const geo::ShapePtr egg = geo::variable_offset("F5", *ball, "", law({{{0, 1}, {1, 5}}, true}, true));
  CHECK(valid(*egg) && free_edges(*egg) == 0);
  const Off over = measure(ball->face(0), *egg, [](double, double y) { return 1 + 4 * smoothed(y); }, 0, 2 * kPi,
                           -kPi / 2, kPi / 2);
  over.print("sphere");
  CHECK(over.distance < 1e-5);
}

void test_a_freeform_and_a_trimmed_face() {
  const geo::ShapePtr wave = sheet(freeform(), 0, 3, 0, 2);
  const auto wanted = [](double x, double y) { return (1 + 2 * x) * (1 - y) + (4 - 5 * x) * y; };
  const geo::ShapePtr made = geo::variable_offset("F5", *wave, "", corners(1, 3, 4, -1));
  check_usable(made, "a freeform offset");
  const Off off = measure(wave->face(0), *made, wanted, 0, 3, 0, 2);
  off.print("freeform");
  CHECK(off.distance < 1e-4 && off.back < 1e-4);
  // Trims with a hole: the box round them gives the shares.
  const geo::ShapePtr cut = trimmed_freeform();
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  BRepTools::UVBounds(cut->face(0), u1, u2, v1, v2);
  CHECK_NEAR_TOL(u1, 0.2, 1e-6);
  CHECK_NEAR_TOL(v2, 1.85, 1e-6);
  const geo::ShapePtr holed = geo::variable_offset("F5", *cut, "", corners(1, 3, 4, -1));
  check_usable(holed, "a trimmed offset");
  CHECK(holed->face_count() == 1 && free_edges(*holed) == 5);
  const Off trimmed = measure(cut->face(0), *holed, wanted, u1, u2, v1, v2);
  trimmed.print("trimmed freeform");
  CHECK(trimmed.distance < 1e-4 && trimmed.back < 1e-4);
  // A law that bends on it: two pieces, joined.
  const geo::ShapePtr bent = geo::variable_offset("F5", *cut, "", law({{{0, 1}, {0.45, 4}, {1, 2}}, false}, false));
  check_usable(bent, "a bent trimmed offset", 0.3);
  CHECK(bent->face_count() == 2);
  const Off pieces = measure(cut->face(0), *bent,
                             [](double x, double) { return x < 0.45 ? 1 + 3 * x / 0.45 : 4 - 2 * (x - 0.45) / 0.55; },
                             u1, u2, v1, v2);
  pieces.print("trimmed, bent law");
  CHECK(pieces.distance < 1e-4 && pieces.back < 1e-4);
}

void test_offsets_are_refused_in_words() {
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  const geo::ShapePtr tube = sheet(cylinder, 0.0, 2 * kPi, 0.0, 30.0);
  CHECK(refused([&] { geo::variable_offset("F5", *tube, "", corners(1, 2, 1, 2)); }, "closes on itself"));
  CHECK(refused([&] { geo::variable_offset("F5", *tube, "", corners(-5, -5, -21, -21)); }, "radius of 20 mm"));
  CHECK(valid(*geo::variable_offset("F5", *tube, "", corners(-5, -5, -19, -19))));
  CHECK(valid(*geo::variable_offset("F5", *tube, "", corners(5, 5, 100, 100))));
  const geo::ShapePtr ball = sheet(new Geom_SphericalSurface(gp_Ax3(), 15.0), 0, 1.5, 0.2, kPi / 2);
  CHECK(refused([&] { geo::variable_offset("F5", *ball, "", corners(1, 1, 1, 2)); }, "single point"));
  CHECK(refused([&] { geo::variable_offset("F5", *ball, "", law({{{0, 1}}, false}, true)); }, "two positions"));
  const geo::ShapePtr two = sheet({TopoDS::Face(tube->face(0)), TopoDS::Face(ball->face(0))});
  CHECK(refused([&] { geo::variable_offset("F5", *two, "", corners(1, 1, 1, 1)); }, "choose one"));
}

// A face trimmed by one closed curve, and by a circle inside it.
geo::ShapePtr trimmed_by(const occ::handle<Geom_Surface>& surface, const occ::handle<Geom2d_Curve>& outside,
                         const occ::handle<Geom2d_Curve>& hole) {
  const auto wire = [&](const occ::handle<Geom2d_Curve>& curve) {
    const TopoDS_Wire made = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(curve, surface).Edge()).Wire();
    BRepLib::BuildCurves3d(made);
    return made;
  };
  BRepBuilderAPI_MakeFace face(surface, wire(outside), true);
  if (!hole.IsNull()) {
    face.Add(TopoDS::Wire(wire(hole).Reversed()));
  }
  BRepLib::SameParameter(face.Face(), 1e-6, true);
  return sheet({face.Face()});
}

// A closed spline whose control points stand well off it.
occ::handle<Geom2d_BSplineCurve> oval(double cx, double cy, double rx, double ry) {
  constexpr int kPoles = 5;
  NCollection_Array1<gp_Pnt2d> poles(1, kPoles);
  NCollection_Array1<double> knots(1, kPoles + 1);
  NCollection_Array1<int> multiplicities(1, kPoles + 1);
  for (int i = 0; i < kPoles; ++i) {
    const double a = 2 * kPi * i / kPoles + 0.3;
    poles(i + 1) = gp_Pnt2d(cx + rx * std::cos(a), cy + ry * std::sin(a));
  }
  for (int i = 0; i <= kPoles; ++i) {
    knots(i + 1) = i;
    multiplicities(i + 1) = 1;
  }
  return new Geom2d_BSplineCurve(poles, knots, multiplicities, 3, true);
}

void test_the_range_is_the_trim_curves_own() {
  const occ::handle<Geom2d_BSplineCurve> trim = oval(50.0, 30.0, 60.0, 40.0);
  double u1 = 1e9, u2 = -1e9, v1 = 1e9, v2 = -1e9;
  for (int i = 0; i <= 200000; ++i) {
    const gp_Pnt2d p = trim->Value(5.0 * i / 200000);
    u1 = std::min(u1, p.X()), u2 = std::max(u2, p.X()), v1 = std::min(v1, p.Y()), v2 = std::max(v2, p.Y());
  }
  const geo::ShapePtr leaf = trimmed_by(new Geom_Plane(gp_Ax3()), trim, nullptr);
  double a = 0, b = 0, c = 0, d = 0;
  BRepTools::UVBounds(leaf->face(0), a, b, c, d);
  std::printf("  spline trim: u %.5f to %.5f, a looser box %.5f to %.5f\n", u1, u2, a, b);
  CHECK(b - a > 1.01 * (u2 - u1)); // the control points'
  const auto wanted = [](double x, double y) { return (1 + 4 * x) * (1 - y) + (3 - 2 * x) * y; };
  const geo::ShapePtr made = geo::variable_offset("F5", *leaf, "", corners(1, 5, 3, 1));
  check_usable(made, "an offset inside a spline");
  const Off off = measure(leaf->face(0), *made, wanted, u1, u2, v1, v2);
  off.print("spline trim");
  CHECK(off.distance < 1e-4 && off.back < 1e-4);
}

void test_laws_that_bend_across_curved_trims() {
  const auto roof = [](double x) { return x < 0.5 ? 1 + 4 * x : 5 - 4 * x; };
  const Law bent{{{0, 1}, {0.5, 3}, {1, 1}}, false};
  const auto circle = [](double u, double v, double r) -> occ::handle<Geom2d_Curve> {
    return new Geom2d_Circle(gp_Ax2d(gp_Pnt2d(u, v), gp_Dir2d(1, 0)), r);
  };
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  // The bend runs over both curves, either way.
  for (const bool along_v : {false, true}) {
    const geo::ShapePtr leaf = trimmed_by(freeform(), circle(1.5, 1.0, 0.9), circle(1.5, 1.0, 0.3));
    const geo::ShapePtr made = geo::variable_offset("F5", *leaf, "", law(bent, along_v));
    check_usable(made, "a bend across a freeform ring", 0.0);
    CHECK(made->face_count() == 2 && geo::open_boundary_edges(*made).size() == 2);
    const Off off = measure(leaf->face(0), *made, [&](double x, double y) { return roof(along_v ? y : x); }, 0.6, 2.4,
                            0.1, 1.9);
    off.print("freeform ring, bent law");
    CHECK(off.distance < 1e-4 && off.back < 1e-4);
    // All round a tube with a hole, and with one that cuts its seam.
    BRepBuilderAPI_MakeFace holed(sheet(cylinder, 0.0, 2 * kPi, 0.0, 40.0)->face(0));
    const TopoDS_Wire hole =
        BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(new Geom2d_Ellipse(gp_Ax2d(gp_Pnt2d(kPi, 20), gp_Dir2d(0, 1)), 7.0, 0.35), cylinder).Edge()).Wire();
    BRepLib::BuildCurves3d(hole);
    holed.Add(TopoDS::Wire(hole.Reversed()));
    BRepLib::SameParameter(holed.Face(), 1e-6, true);
    const geo::ShapePtr tube = sheet({holed.Face()});
    const geo::ShapePtr sleeve = geo::variable_offset("F5", *tube, "", law(bent, along_v));
    check_usable(sleeve, "a bend across a hole in a tube", 0.0);
    CHECK(geo::open_boundary_edges(*sleeve).size() == 3);
    const Off round = measure(tube->face(0), *sleeve, [&](double x, double y) { return roof(along_v ? y : x); }, 0,
                              2 * kPi, 0, 40);
    std::printf("  tube with a hole: %d faces, distance %.2e mm, trims %.2e mm\n", sleeve->face_count(),
                round.distance, round.back);
    CHECK(round.back < 1e-4);
    const TopoDS_Shape drilled =
        BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(20.0, 40.0).Shape(),
                        BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-30, 0, 20), gp_Dir(1, 0, 0)), 7.0, 60.0).Shape())
            .Shape();
    int rounds = 0;
    for (TopExp_Explorer f(drilled, TopAbs_FACE); f.More(); f.Next()) {
      const BRepAdaptor_Surface side(TopoDS::Face(f.Current()));
      if (side.GetType() != GeomAbs_Cylinder || std::abs(side.Cylinder().Radius() - 20.0) > 1e-9) {
        continue;
      }
      ++rounds;
      const geo::ShapePtr cut = sheet({TopoDS::Face(f.Current())});
      const geo::ShapePtr over = geo::variable_offset("F5", *cut, "", law(bent, along_v));
      check_usable(over, "a bend across a hole over the seam", 0.0);
      CHECK(geo::open_boundary_edges(*over).size() == 4);
      const Off off = measure(cut->face(0), *over, [&](double x, double y) { return roof(along_v ? y : x); }, 0,
                              2 * kPi, 0, 40);
      std::printf("  tube drilled over its seam: %d faces, trims %.2e mm\n", over->face_count(), off.back);
      CHECK(off.back < 1e-4);
    }
    CHECK(rounds == 1);
  }
}

void test_a_roof_over_a_hole_is_thickened() {
  // The ridge runs into a round hole.
  BRepBuilderAPI_MakeFace plate(gp_Pln(), 0, 60, 0, 40);
  const TopoDS_Edge round = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(30, 20, 0), gp_Dir(0, 0, 1)), 8.0)).Edge();
  plate.Add(TopoDS::Wire(BRepBuilderAPI_MakeWire(round).Wire().Reversed()));
  const geo::ShapePtr flat = sheet({plate.Face()});
  const geo::ShapePtr roof =
      geo::variable_offset("F5", *flat, "", law(Law{{{0.0, 1.0}, {0.5, 5.0}, {1.0, 1.0}}, false}, false));
  for (const double wall : {0.5, 2.0}) {
    const geo::ShapePtr solid = geo::thicken("F9", *roof, wall, false);
    const double skin = std::abs(wall) * area(roof->occt());
    std::printf("  roof over a hole, wall %.1f: volume %.3f of %.3f\n", wall, volume(solid->occt()), skin);
    CHECK(valid(*solid) && std::abs(std::abs(volume(solid->occt())) - skin) < 0.02 * skin);
  }
}

void test_a_distance_close_to_the_radius_is_told_as_that() {
  const geo::ShapePtr tube = sheet(new Geom_CylindricalSurface(gp_Ax3(), 20.0), 0.2, 2.2, 0.0, 40.0);
  const auto inside = [&](double by) { return geo::variable_offset("F5", *tube, "", corners(-by, -by, -by, -by)); };
  CHECK(refused([&] { inside(19.99); }, "19.99 mm comes too close to the radius of 20 mm"));
  CHECK(refused([&] { inside(20.0); }, "20 mm is not less than the radius of 20 mm"));
}

void test_a_narrow_bend_is_not_folded() {
  // A long panel with a bead 60 wide, its knots close together there only.
  std::vector<double> xs;
  for (int x = 0; x <= 5000; x += 100) {
    xs.push_back(x);
  }
  for (int x = 2440; x <= 2640; ++x) {
    if (x % 100 != 0) {
      xs.push_back(x);
    }
  }
  std::sort(xs.begin(), xs.end());
  const int count = static_cast<int>(xs.size());
  const occ::handle<NCollection_HArray1<gp_Pnt2d>> points = new NCollection_HArray1<gp_Pnt2d>(1, count);
  const occ::handle<NCollection_HArray1<double>> at = new NCollection_HArray1<double>(1, count);
  for (int i = 1; i <= count; ++i) {
    const double x = xs[static_cast<std::size_t>(i) - 1];
    const double q = (x - 2539.0) / 30.0;
    points->SetValue(i, gp_Pnt2d(x, std::abs(q) < 1 ? 20 * std::pow(1 - q * q, 3) : 0.0));
    at->SetValue(i, x);
  }
  Geom2dAPI_Interpolate through(points, at, false, 1e-9);
  through.Perform();
  const occ::handle<Geom_Surface> panel = new Geom_SurfaceOfLinearExtrusion(
      GeomAPI::To3d(through.Curve(), gp_Pln(gp_Ax3(gp_Pnt(), gp_Dir(0, -1, 0), gp_Dir(1, 0, 0)))), gp_Dir(0, 1, 0));
  const geo::ShapePtr part = sheet(panel, 0.0, 5000.0, 0.0, 1000.0);
  GeomLProp_SLProps top(panel, 2539.0, 500.0, 2, 1e-9);
  CHECK(top.IsCurvatureDefined()); // works them out
  const double radius = 1.0 / std::max(std::abs(top.MaxCurvature()), std::abs(top.MinCurvature()));
  std::printf("  bead: radius %.4f mm at its top\n", radius);
  CHECK(radius > 7.0 && radius < 8.0);
  // Down into the bend; up, the flanks' feet are less tight.
  for (const double share : {1.05, 2.0, 3.0}) {
    const double by = share * radius;
    CHECK(refused([&] { geo::variable_offset("F5", *part, "", corners(-by, -by, -by, -by)); }, "fold over itself"));
  }
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(variable_offset) {
  mitcad::geometry::enable_input_checks(true);
#define RUN(name) test::guarded(#name, test::name)
  RUN(test_a_plane_with_four_distances);
  RUN(test_analytic_faces);
  RUN(test_a_freeform_and_a_trimmed_face);
  RUN(test_the_range_is_the_trim_curves_own);
  RUN(test_laws_that_bend_across_curved_trims);
  RUN(test_a_roof_over_a_hole_is_thickened);
  RUN(test_a_distance_close_to_the_radius_is_told_as_that);
  RUN(test_a_narrow_bend_is_not_folded);
  RUN(test_offsets_are_refused_in_words);
#undef RUN
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_variable_offset: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
