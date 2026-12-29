// SPDX-License-Identifier: MIT
// Surface Deviation against distances known exactly: every sample, the
// refined extremes, the means over the area and the area past open borders.

#include <algorithm>
#include <chrono>
#include <cmath>

#include <BRepAlgoAPI_Cut.hxx>
#include <BRepAlgoAPI_Fuse.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepBuilderAPI_NurbsConvert.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepOffsetAPI_ThruSections.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCone.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakePrism.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRep_Builder.hxx>
#include <GeomAPI_ProjectPointOnCurve.hxx>
#include <GeomConvert.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_BezierCurve.hxx>
#include <Geom_OffsetSurface.hxx>
#include <Geom_Plane.hxx>
#include <Geom_RectangularTrimmedSurface.hxx>
#include <Geom_SphericalSurface.hxx>
#include <Geom_SurfaceOfRevolution.hxx>
#include <TopExp_Explorer.hxx>
#include <gp_Ax1.hxx>
#include <gp_Ax2.hxx>
#include <gp_Ax3.hxx>
#include <gp_Circ.hxx>
#include <gp_Pln.hxx>

#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/surface_deviation.hpp"
#include "sheet_checks.hpp"

#include "../src/nearest_on_faces.hpp"

#include "bundled_test.hpp"

namespace test {
namespace {

using geo::SurfaceDeviation;
using geo::SurfaceDeviationOptions;

geo::Shape shape(const TopoDS_Shape& made) { return geo::Shape(made); }

geo::Shape ball(const gp_Pnt& center, double radius) {
  return shape(BRepPrimAPI_MakeSphere(gp_Ax2(center, gp_Dir(0, 0, 1)), radius).Shape());
}

// A flat sheet through `at` square to `normal`, `a` by `b` from there.
geo::ShapePtr flat(const gp_Pnt& at, const gp_Dir& normal, const gp_Dir& x, double a, double b) {
  return sheet(new Geom_Plane(gp_Ax3(at, normal, x)), 0.0, a, 0.0, b);
}

// The largest difference of the samples' values from `exact` (NaN: past).
template <class Exact> double worst(const SurfaceDeviation& found, const Exact& exact, int* misjudged = nullptr) {
  double off = 0.0;
  for (std::size_t i = 0; i < found.points.size(); ++i) {
    const double value = exact(found.points[i]);
    if (std::isnan(value) != (found.past[i] != 0)) {
      if (misjudged != nullptr) {
        ++*misjudged;
      }
      continue;
    }
    if (!std::isnan(value)) {
      off = std::max(off, std::abs(found.values[i] - value));
    }
  }
  return off;
}

void show(const char* what, const SurfaceDeviation& d, double off) {
  std::printf("  %s: %zu points, off by %.2g; largest %.9f smallest %.9f; mean %.8f rms %.8f; area %.6f past %.6f; "
              "resolved %.2g%s\n",
              what, d.points.size(), off, d.largest ? d.largest->value : NAN, d.smallest ? d.smallest->value : NAN,
              d.mean, d.rms, d.area, d.past_area, d.resolved, d.complete ? "" : " (points ran out)");
}

void test_balls_apart() {
  // A ball of radius 10 moved by 1: |q - c| - 10 at each point.
  const geo::Shape moved = ball(gp_Pnt(1, 0, 0), 10.0);
  const geo::Shape still = ball(gp_Pnt(0, 0, 0), 10.0);
  const SurfaceDeviation d = geo::surface_deviation(moved, {}, still, {}, gp_Trsf());
  const double off = worst(d, [](const gp_Pnt& q) { return q.Distance(gp_Pnt(0, 0, 0)) - 10.0; });
  show("balls 1 apart", d, off);
  CHECK(off < 1e-9);
  CHECK(d.complete && d.resolved <= 0.005);
  CHECK(d.largest && std::abs(d.largest->value - 1.0) < 1e-9 && d.largest->at.Distance(gp_Pnt(11, 0, 0)) < 1e-3);
  CHECK(d.smallest && std::abs(d.smallest->value + 1.0) < 1e-9 && d.smallest->at.Distance(gp_Pnt(-9, 0, 0)) < 1e-3);
  CHECK(d.largest && d.largest->nearest.Distance(gp_Pnt(10, 0, 0)) < 1e-3 && d.largest->face == 0);
  CHECK(std::abs(d.mean - 1.0 / 30.0) < 1e-4);
  CHECK(std::abs(d.rms - 1.0 / std::sqrt(3.0)) < 1e-4);
  CHECK_NEAR_TOL(d.area, 400.0 * kPi, 1e-3);
  CHECK(d.past_area == 0.0);
  // The same with the reference moved by its placement instead.
  gp_Trsf back;
  back.SetTranslation(gp_Vec(-1, 0, 0));
  const SurfaceDeviation placed = geo::surface_deviation(still, {}, still, {}, back);
  CHECK(placed.largest && std::abs(placed.largest->value - 1.0) < 1e-9);
  CHECK(std::abs(placed.mean - d.mean) < 1e-6);
  // A ball in the middle of a larger one: every point equally far, inside.
  const SurfaceDeviation inside = geo::surface_deviation(ball(gp_Pnt(0, 0, 0), 1.0), {}, still, {}, gp_Trsf());
  CHECK(inside.largest && inside.smallest && std::abs(inside.largest->value + 9.0) < 1e-6);
  CHECK(inside.smallest && std::abs(inside.smallest->value + 9.0) < 1e-6);
}

// The signed distance from a box's boundary.
double box_distance(const gp_Pnt& q, const gp_Pnt& low, const gp_Pnt& high) {
  double outside = 0.0;
  double inside = -1e300;
  for (int k = 1; k <= 3; ++k) {
    const double over = std::max(low.Coord(k) - q.Coord(k), q.Coord(k) - high.Coord(k));
    outside += over > 0.0 ? over * over : 0.0;
    inside = std::max(inside, over);
  }
  return outside > 0.0 ? std::sqrt(outside) : inside;
}

void test_edges_and_corners_of_a_box() {
  const geo::Shape box = shape(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(20, 30, 40)).Shape());
  // Balls round a corner, an edge and wholly outside near a corner: the
  // nearest points on faces, edges and corners, from both sides.
  for (const gp_Pnt& center : {gp_Pnt(20, 30, 40), gp_Pnt(20, 30, 20), gp_Pnt(26, 35, 47), gp_Pnt(10, 15, 20)}) {
    SurfaceDeviationOptions options;
    options.spacing = 1.5;
    options.accuracy = 0.05;
    const SurfaceDeviation d = geo::surface_deviation(ball(center, 5.0), {}, box, {}, gp_Trsf(), options);
    const double off = worst(d, [](const gp_Pnt& q) { return box_distance(q, gp_Pnt(0, 0, 0), gp_Pnt(20, 30, 40)); });
    show("ball by a box", d, off);
    CHECK(off < 1e-9);
    CHECK(d.past_area == 0.0);
  }
  // Round the corner: farthest out along (1, 1, 1), 5 mm; farthest in along
  // -(1, 1, 1), 5 / sqrt(3), a ridge of three faces.
  const SurfaceDeviation d = geo::surface_deviation(ball(gp_Pnt(20, 30, 40), 5.0), {}, box, {}, gp_Trsf());
  show("round a corner", d, 0.0);
  CHECK(d.largest && std::abs(d.largest->value - 5.0) < 1e-9);
  CHECK(d.smallest && std::abs(d.smallest->value + 5.0 / std::sqrt(3.0)) < 1e-6);
}

void test_a_hollow_edge_and_a_cone() {
  // Two boxes joined into an angle: over its hollow edge the nearest wall.
  const TopoDS_Shape angle = BRepAlgoAPI_Fuse(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(40, 30, 10)).Shape(),
                                              BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(10, 30, 40)).Shape())
                                 .Shape();
  const SurfaceDeviation d =
      geo::surface_deviation(ball(gp_Pnt(14, 15, 14), 3.5), {}, shape(angle), {}, gp_Trsf());
  double off = worst(d, [](const gp_Pnt& q) {
    return std::min(box_distance(q, gp_Pnt(0, 0, 0), gp_Pnt(40, 30, 10)),
                    box_distance(q, gp_Pnt(0, 0, 0), gp_Pnt(10, 30, 40)));
  });
  show("over a hollow edge", d, off);
  CHECK(off < 1e-9);
  // The far side of the ball, on the ridge between the walls: 4 + 3.5 / sqrt(2).
  CHECK(d.largest && std::abs(d.largest->value - (4.0 + 3.5 / std::sqrt(2.0))) < 1e-6);
  // Round a cone's apex (0, 0, 20), base radius 10.
  const geo::Shape cone = shape(BRepPrimAPI_MakeCone(10.0, 0.0, 20.0).Shape());
  const SurfaceDeviation c = geo::surface_deviation(ball(gp_Pnt(0, 0, 20), 3.0), {}, cone, {}, gp_Trsf());
  off = worst(c, [](const gp_Pnt& q) {
    const double r = std::hypot(q.X(), q.Y());
    const double h = q.Z() - 20.0;
    // Along the slant (0.5, -1) / sqrt(1.25) from the apex, and square to it.
    const double s = std::sqrt(1.25);
    const double along = (0.5 * r - h) / s;
    return along > 0.0 ? (r + 0.5 * h) / s : std::hypot(r, h);
  });
  show("round an apex", c, off);
  CHECK(off < 1e-7);
  // A free-form dome (a spline turned about z), its pole at (0, 0, 8): a
  // ball round the pole against the distance from the spline in its plane.
  // The turned surface's normals point down.
  NCollection_Array1<gp_Pnt> poles(1, 5);
  poles(1) = gp_Pnt(0, 0, 8), poles(2) = gp_Pnt(3, 0, 8), poles(3) = gp_Pnt(7, 0, 5), poles(4) = gp_Pnt(9, 0, 4);
  poles(5) = gp_Pnt(12, 0, 0);
  const occ::handle<Geom_BezierCurve> profile = new Geom_BezierCurve(poles);
  const occ::handle<Geom_Surface> dome = new Geom_SurfaceOfRevolution(profile, gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)));
  for (const occ::handle<Geom_Surface>& made :
       {dome, occ::handle<Geom_Surface>(GeomConvert::SurfaceToBSplineSurface(
                  new Geom_RectangularTrimmedSurface(dome, 0.0, 2.0 * kPi, 0.0, 1.0)))}) {
    SurfaceDeviationOptions options;
    options.accuracy = 0.05;
    const SurfaceDeviation top =
        geo::surface_deviation(ball(gp_Pnt(0.5, 0, 8), 2.0), {}, *sheet(made, 0.0, 2.0 * kPi, 0.0, 1.0), {}, gp_Trsf(), options);
    off = worst(top, [&profile](const gp_Pnt& q) {
      const gp_Pnt flat(std::hypot(q.X(), q.Y()), 0, q.Z());
      double best = 1e300;
      double side = -1.0;
      const GeomAPI_ProjectPointOnCurve foot(flat, profile);
      for (int i = 1; i <= foot.NbPoints(); ++i) {
        if (foot.Distance(i) < best) {
          best = foot.Distance(i);
          side = flat.Z() > foot.Point(i).Z() ? -1.0 : 1.0;
        }
      }
      return side * std::min(best, flat.Distance(gp_Pnt(0, 0, 8)));
    });
    show("round a dome's pole", top, off);
    CHECK(off < 1e-6);
  }
}

void test_open_borders() {
  // 60 by 40 over 40 by 40, 2 above it: a third is past the border.
  const geo::ShapePtr wide = flat(gp_Pnt(0, 0, 2), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 60, 40);
  const geo::ShapePtr narrow = flat(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 40, 40);
  const SurfaceDeviation d = geo::surface_deviation(*wide, {}, *narrow, {}, gp_Trsf());
  int misjudged = 0;
  const double off = worst(d, [](const gp_Pnt& q) { return q.X() > 40.0 + 1e-6 ? NAN : 2.0; }, &misjudged);
  show("past a border", d, off);
  CHECK(off < 1e-9 && misjudged == 0);
  CHECK(std::abs(d.area - 1600.0) < 8.0 && std::abs(d.area + d.past_area - 2400.0) < 1e-6);
  CHECK_NEAR(d.mean, 2.0);
  CHECK(d.largest && std::abs(d.largest->value - 2.0) < 1e-9);
  // Wholly beside it: no deviation at all.
  gp_Trsf away;
  away.SetTranslation(gp_Vec(200, 0, 0));
  const SurfaceDeviation none = geo::surface_deviation(*wide, {}, *narrow, {}, away);
  CHECK(!none.largest && !none.smallest && none.area == 0.0);
  CHECK_NEAR(none.past_area, 2400.0);
  // One face of a box alone: its edges are open borders then.
  const geo::Shape box = shape(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, -10), gp_Pnt(40, 40, 0)).Shape());
  int top = -1;
  for (int f = 0; f < box.face_count(); ++f) {
    const occ::handle<Geom_Plane> plane = occ::down_cast<Geom_Plane>(BRep_Tool::Surface(box.face(f)));
    if (std::abs(plane->Location().Z()) < 1e-9 && plane->Axis().Direction().IsParallel(gp_Dir(0, 0, 1), 1e-9)) {
      top = f;
    }
  }
  CHECK(top >= 0);
  const SurfaceDeviation one = geo::surface_deviation(*wide, {}, box, {top}, gp_Trsf());
  CHECK(one.past_area > 790.0 && one.past_area < 810.0);
  const SurfaceDeviation whole = geo::surface_deviation(*wide, {}, box, {}, gp_Trsf());
  CHECK(whole.past_area == 0.0);
  CHECK(whole.largest && std::abs(whole.largest->value - std::hypot(20.0, 2.0)) < 1e-9);
}

void test_a_ridge_across_a_sheet() {
  // A sheet 4 above two pins of radius 1 along (cos 30, sin 30), 12 apart:
  // between them the distance has a crease, sqrt(6^2 + 4^2) - 1.
  const gp_Dir along(std::cos(kPi / 6), std::sin(kPi / 6), 0);
  const gp_Vec across(-std::sin(kPi / 6), std::cos(kPi / 6), 0);
  const auto pin = [&](double at) {
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(across.XYZ() * at - along.XYZ() * 60.0), along), 1.0, 120.0).Shape();
  };
  const geo::Shape pins = shape(BRepAlgoAPI_Fuse(pin(6.0), pin(-6.0)).Shape());
  const geo::ShapePtr over = flat(gp_Pnt(-10, -5, 4), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 18, 9);
  const SurfaceDeviation d = geo::surface_deviation(*over, {}, pins, {}, gp_Trsf());
  const auto exact = [&](const gp_Pnt& q) {
    const double y = gp_Vec(q.XYZ()).Dot(across);
    return std::hypot(std::min(std::abs(y - 6.0), std::abs(y + 6.0)), 4.0) - 1.0;
  };
  const double off = worst(d, exact);
  show("across a ridge", d, off);
  CHECK(off < 1e-9);
  CHECK(d.largest && std::abs(d.largest->value - (std::hypot(6.0, 4.0) - 1.0)) < 1e-6);
  CHECK(d.smallest && std::abs(d.smallest->value - 3.0) < 1e-6);
}

void test_freeform_faces() {
  const occ::handle<Geom_BSplineSurface> surface = freeform();
  const geo::ShapePtr below = sheet(surface, 0.0, 3.0, 0.0, 2.0);
  const geo::ShapePtr above = sheet(new Geom_OffsetSurface(surface, 1.5), 0.0, 3.0, 0.0, 2.0);
  const SurfaceDeviation d = geo::surface_deviation(*above, {}, *below, {}, gp_Trsf());
  const double off = worst(d, [](const gp_Pnt&) { return 1.5; });
  show("an offset face", d, off);
  CHECK(off < 1e-7 && d.past_area == 0.0);
  CHECK_NEAR(d.mean, 1.5);
  const SurfaceDeviation back = geo::surface_deviation(*below, {}, *above, {}, gp_Trsf());
  show("back from it", back, worst(back, [](const gp_Pnt&) { return -1.5; }));
  CHECK(back.largest && std::abs(back.largest->value + 1.5) < 1e-7);
  // To the same surface trimmed with a hole: what lies over the hole and
  // beside the sides is past the border, the rest 1.5 away. The covered
  // area is that of the trimmed face's own offset.
  const geo::ShapePtr trimmed = trimmed_freeform();
  SurfaceDeviationOptions options;
  options.spacing = 1.0;
  const SurfaceDeviation holed = geo::surface_deviation(*above, {}, *trimmed, {}, gp_Trsf(), options);
  double covered = 0.0;
  for (std::size_t i = 0; i < holed.points.size(); ++i) {
    covered = std::max(covered, holed.past[i] ? 0.0 : std::abs(holed.values[i] - 1.5));
  }
  show("over a trimmed face", holed, covered);
  CHECK(covered < 1e-7);
  const double part = area(trimmed->occt()) / area(below->occt());
  std::printf("  covered %.4f of the area, %.4f of the surface under it\n",
              holed.area / (holed.area + holed.past_area), part);
  CHECK(std::abs(holed.area / (holed.area + holed.past_area) - part) < 0.01);
}

void test_many_faces() {
  // A plate with 225 studs: a sheet above it, with the time it takes.
  TopoDS_Compound studs;
  BRep_Builder builder;
  builder.MakeCompound(studs);
  builder.Add(studs, BRepPrimAPI_MakeBox(gp_Pnt(0, 0, -5), gp_Pnt(150, 150, -1)).Shape());
  for (int i = 0; i < 15; ++i) {
    for (int j = 0; j < 15; ++j) {
      builder.Add(studs, BRepPrimAPI_MakeSphere(gp_Pnt(5 + 10 * i, 5 + 10 * j, 0), 3.0).Shape());
    }
  }
  const geo::Shape plate = shape(studs);
  const geo::ShapePtr over = flat(gp_Pnt(3, 4, 5), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 140, 140);
  SurfaceDeviationOptions options;
  options.accuracy = 0.05;
  const auto start = std::chrono::steady_clock::now();
  const SurfaceDeviation d = geo::surface_deviation(*over, {}, plate, {}, gp_Trsf(), options);
  const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  const auto exact = [](const gp_Pnt& q) {
    const double x = std::abs(std::fmod(q.X(), 10.0) - 5.0);
    const double y = std::abs(std::fmod(q.Y(), 10.0) - 5.0);
    return std::min(std::sqrt(x * x + y * y + 25.0) - 3.0, q.Z() + 1.0);
  };
  const double off = worst(d, exact);
  show("over 225 balls", d, off);
  std::printf("  %d faces, %.2f s, %.1f us a point\n", plate.face_count(), seconds,
              1e6 * seconds / static_cast<double>(d.points.size()));
  CHECK(off < 1e-9);
  CHECK(d.smallest && std::abs(d.smallest->value - 2.0) < 1e-9);
  CHECK(d.largest && std::abs(d.largest->value - (std::sqrt(75.0) - 3.0)) < 1e-6);
}

void test_near_the_axis_of_a_spline_taper() {
  // A taper of radius 20 to 10, 40 high, as spline faces: near its axis the
  // whole wall lies about equally far, the end below nearer.
  const geo::Shape taper = shape(BRepBuilderAPI_NurbsConvert(BRepPrimAPI_MakeCone(20.0, 10.0, 40.0).Shape(), true).Shape());
  const auto exact = [](const gp_Pnt& q) {
    const double r = std::hypot(q.X(), q.Y());
    return -std::min({q.Z(), 40.0 - q.Z(), (20.0 - 0.25 * q.Z() - r) / std::hypot(1.0, 0.25)});
  };
  struct Part {
    const char* what;
    TopoDS_Shape made;
    double least;
  };
  const auto pin = [](double radius) {
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 12), gp_Dir(0, 0, 1)), radius, 18.0).Shape();
  };
  // Deepest where the end and the wall are equally far: z s = 20 - z / 4 - r.
  const double s = std::hypot(1.0, 0.25);
  const auto least = [s](double r) { return -(20.0 - r) / (s + 0.25); };
  for (const Part& part :
       {Part{"a pin of 0.5", pin(0.25), least(0.25)}, Part{"a pin of 1", pin(0.5), least(0.5)},
        Part{"a box on the axis", BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 5), 10.0, 10.0, 20.0).Shape(), least(0.0)}}) {
    const SurfaceDeviation d = geo::surface_deviation(shape(part.made), {}, taper, {}, gp_Trsf());
    const double off = worst(d, exact);
    show(part.what, d, off);
    CHECK(off < 1e-9);
    CHECK(d.smallest && std::abs(d.smallest->value - part.least) < 1e-6);
  }
  // On the axis and beside it, against every end and wall.
  const geo::detail::NearestOnFaces nearest(taper, {}, TopLoc_Location());
  double off = 0.0;
  for (int i = 0; i <= 400; ++i) {
    const double z = 0.1 * i;
    for (const double x : {0.0, 1e-9, 1e-5, 1e-3, 0.02}) {
      const gp_Pnt q(x, -0.5 * x, z);
      off = std::max(off, std::abs(nearest.to(q).distance - exact(q)));
    }
  }
  std::printf("  on the axis: off by %.2g\n", off);
  CHECK(off < 1e-7);
}

void test_flush_ends_of_round_bodies() {
  // A cylinder round another, their ends flush: no point is inside, however
  // close to the inner one's rim.
  for (const double radius : {100.0, 10.0}) {
    for (const double share : {1.005, 1.01, 1.05}) {
      const geo::Shape inner = shape(BRepPrimAPI_MakeCylinder(radius, 50.0).Shape());
      const geo::Shape outer = shape(BRepPrimAPI_MakeCylinder(share * radius, 50.0).Shape());
      const SurfaceDeviation d = geo::surface_deviation(outer, {}, inner, {}, gp_Trsf());
      const double off = worst(d, [radius](const gp_Pnt& q) { return std::max(0.0, std::hypot(q.X(), q.Y()) - radius); });
      show("flush ends", d, off);
      CHECK(off < 1e-9);
      CHECK(d.smallest && std::abs(d.smallest->value) < 1e-9);
      CHECK(share > 1.02 || d.complete);
      const geo::detail::NearestOnFaces nearest(inner, {}, TopLoc_Location());
      for (int i = 0; i < 720; ++i) {
        const double a = 2.0 * kPi * (i + 0.3) / 720.0;
        for (const double beside : {-1e-3, -1e-6, 1e-6, 1e-3}) {
          const double r = radius + beside;
          const double value = nearest.to(gp_Pnt(r * std::cos(a), r * std::sin(a), 50.0)).distance;
          CHECK(std::abs(value - std::max(0.0, beside)) < 1e-9);
        }
      }
    }
  }
}

void test_a_creased_spline_face() {
  // One spline face with a crease in its middle, a roof over y = 0: the
  // nearest point of what lies over the ridge is on it, on no edge.
  NCollection_Array2<gp_Pnt> poles(1, 2, 1, 3);
  for (int i = 1; i <= 2; ++i) {
    const double x = 40.0 * (i - 1);
    poles(i, 1) = gp_Pnt(x, -10, 0), poles(i, 2) = gp_Pnt(x, 0, 5), poles(i, 3) = gp_Pnt(x, 10, 0);
  }
  NCollection_Array1<double> u(1, 2);
  NCollection_Array1<int> mu(1, 2);
  NCollection_Array1<double> v(1, 3);
  NCollection_Array1<int> mv(1, 3);
  u(1) = 0.0, u(2) = 1.0, mu(1) = mu(2) = 2;
  v(1) = 0.0, v(2) = 0.5, v(3) = 1.0, mv(1) = 2, mv(2) = 1, mv(3) = 2;
  const geo::ShapePtr roof = sheet(new Geom_BSplineSurface(poles, u, v, mu, mv, 1, 1), 0.0, 1.0, 0.0, 1.0);
  const geo::detail::NearestOnFaces nearest(*roof, {}, TopLoc_Location());
  double off = 0.0;
  for (int i = 1; i < 20; ++i) {
    const geo::detail::Nearest over = nearest.to(gp_Pnt(2.0 * i, 0.1, 9.0));
    off = std::max(off, std::abs(std::abs(over.distance) - std::hypot(0.1, 4.0)));
    // Beside it, square to one side.
    const geo::detail::Nearest side = nearest.to(gp_Pnt(2.0 * i, 6.0, 7.0));
    off = std::max(off, std::abs(std::abs(side.distance) - 5.0 / std::hypot(1.0, 0.5)));
  }
  std::printf("  over a crease: off by %.2g\n", off);
  CHECK(off < 1e-7);
}

void test_round_the_centres_of_spline_walls() {
  // A wavy tube, its spline wall with creases across it: all round, the
  // wall lies about equally far and slopes nowhere to a level place.
  BRepOffsetAPI_ThruSections loft(true, false);
  for (int k = 0; k < 5; ++k) {
    BRepBuilderAPI_MakeWire wire;
    const gp_Ax2 at(gp_Pnt(2.0 * std::sin(k + 1.0), 0.7 * k, 12.0 * k), gp_Dir(0.1 * k, 0, 1));
    wire.Add(BRepBuilderAPI_MakeEdge(gp_Circ(at, 14.0 + 4.0 * std::sin(1.7 * k + 1.0))).Edge());
    loft.AddWire(wire.Wire());
  }
  loft.Build();
  // A spline cylinder with a corner cut away: seen from its axis it is
  // equally far all round, also where it is no longer there.
  const TopoDS_Shape cut = BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(20.0, 40.0).Shape(),
                                           BRepPrimAPI_MakeBox(gp_Pnt(3, -30, 10), 30.0, 60.0, 40.0).Shape())
                               .Shape();
  const TopoDS_Shape spline = BRepBuilderAPI_NurbsConvert(cut, true).Shape();
  const auto start = std::chrono::steady_clock::now();
  SurfaceDeviationOptions options;
  options.accuracy = 0.05;
  options.spacing = 2.5;
  double off = 0.0;
  const auto told = [&off](const gp_Pnt& p, double value, const TopoDS_Shape& faces) {
    const BRepExtrema_DistShapeShape exact(BRepBuilderAPI_MakeVertex(p).Vertex(), faces);
    CHECK(exact.IsDone());
    off = std::max(off, std::abs(std::abs(value) - exact.Value()));
  };
  const auto skin = [](const TopoDS_Shape& solid) {
    TopoDS_Compound out;
    BRep_Builder().MakeCompound(out);
    for (TopExp_Explorer face(solid, TopAbs_FACE); face.More(); face.Next()) {
      BRep_Builder().Add(out, face.Current());
    }
    return out;
  };
  const SurfaceDeviation d =
      geo::surface_deviation(ball(gp_Pnt(12, 10, 14), 18.0), {}, shape(loft.Shape()), {}, gp_Trsf(), options);
  const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  for (std::size_t i = 0; i < d.points.size(); i += 97) {
    told(d.points[i], d.values[i], skin(loft.Shape()));
  }
  show("a wavy tube", d, off);
  std::printf("  %.1f s\n", seconds);
  CHECK(d.complete);
  CHECK(off < 1e-6);
  const geo::Shape cylinder = shape(spline);
  const geo::detail::NearestOnFaces nearest(cylinder, {}, TopLoc_Location());
  off = 0.0;
  for (int i = 0; i <= 40; ++i) {
    for (const double x : {0.0, 1e-7, 1e-3, -2.0}) {
      const gp_Pnt p(x, 0, i);
      told(p, nearest.to(p).distance, skin(cut));
    }
  }
  std::printf("  on a cut cylinder's axis: off by %.2g\n", off);
  CHECK(off < 1e-6);
  // Far over the time it takes: endless before the sides were searched as
  // curves.
  CHECK(std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count() < 120.0);
}

void test_two_thousand_faces() {
  // Prisms of 2000 sides round one another: the flat sides alike, 1 mm
  // apart; each point against every side.
  constexpr int kSides = 2000;
  const auto prism = [](double r) {
    BRepBuilderAPI_MakePolygon wire;
    for (int i = 0; i < kSides; ++i) {
      wire.Add(gp_Pnt(r * std::cos(2 * kPi * i / kSides), r * std::sin(2 * kPi * i / kSides), 0));
    }
    wire.Close();
    return shape(BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire(), true).Face(), gp_Vec(0, 0, 50)).Shape());
  };
  const auto start = std::chrono::steady_clock::now();
  const SurfaceDeviation d = geo::surface_deviation(prism(101.0), {}, prism(100.0), {}, gp_Trsf());
  const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  const double inner = 100.0 * std::cos(kPi / kSides);
  show("2002 faces round 2002", d, 0.0);
  std::printf("  %.1f s\n", seconds);
  double off = 0.0;
  for (std::size_t i = 0; i < d.points.size(); i += 97) {
    const gp_Pnt& q = d.points[i];
    const double turn = std::atan2(q.Y(), q.X()) / (2 * kPi / kSides);
    const double beside = (turn - std::floor(turn) - 0.5) * 2 * kPi / kSides;
    const double r = std::hypot(q.X(), q.Y());
    // Over the side it lies before: across it, and past its ends.
    const double across = r * std::cos(beside) - inner;
    const double along = std::max(0.0, std::abs(r * std::sin(beside)) - 100.0 * std::sin(kPi / kSides));
    const double exact = across > 0.0 ? std::hypot(across, along) : std::max(across, -std::min(q.Z(), 50.0 - q.Z()));
    off = std::max(off, std::abs(d.values[i] - exact));
  }
  CHECK(off < 1e-9);
  // A generous bound: it takes a few seconds, and took over six minutes.
  CHECK(seconds < 60.0);
}

void test_refusals_and_limits() {
  const geo::Shape one = ball(gp_Pnt(0, 0, 0), 10.0);
  SurfaceDeviationOptions options;
  options.accuracy = 0.0;
  CHECK(refused([&] { geo::surface_deviation(one, {}, one, {}, gp_Trsf(), options); }, "greater than zero"));
  options.accuracy = 1e-7;
  options.max_points = 40000;
  const geo::Shape other = ball(gp_Pnt(1, 0, 0), 10.0);
  const SurfaceDeviation d = geo::surface_deviation(other, {}, one, {}, gp_Trsf(), options);
  show("points ran out", d, 0.0);
  CHECK(!d.complete && d.points.size() <= 40000 && d.resolved > 1e-7);
  CHECK(d.largest && std::abs(d.largest->value - 1.0) < 1e-9);
  CHECK(refused([&] { geo::surface_deviation(one, {7}, one, {}, gp_Trsf()); }, "is not on the body"));
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(surface_deviation) {
  mitcad::geometry::enable_input_checks(true);
#define RUN(name) test::guarded(#name, test::name)
  RUN(test_balls_apart);
  RUN(test_edges_and_corners_of_a_box);
  RUN(test_a_hollow_edge_and_a_cone);
  RUN(test_open_borders);
  RUN(test_a_ridge_across_a_sheet);
  RUN(test_freeform_faces);
  RUN(test_near_the_axis_of_a_spline_taper);
  RUN(test_flush_ends_of_round_bodies);
  RUN(test_a_creased_spline_face);
  RUN(test_many_faces);
  RUN(test_round_the_centres_of_spline_walls);
  RUN(test_two_thousand_faces);
  RUN(test_refusals_and_limits);
#undef RUN
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_surface_deviation: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
