// SPDX-License-Identifier: MIT
// Highlight lines and section curvature against exact answers.

#include <algorithm>
#include <cmath>
#include <map>
#include <set>

#include <BRepAlgoAPI_Cut.hxx>
#include <BRepAlgoAPI_Fuse.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakePrism.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepPrimAPI_MakeTorus.hxx>
#include <GC_MakeArcOfCircle.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <Geom_Plane.hxx>
#include <BRepAdaptor_Curve.hxx>
#include <NCollection_IndexedMap.hxx>
#include <gp_Circ.hxx>
#include <gp_Ax2.hxx>
#include <gp_Lin.hxx>

#include "mitcad/geometry/highlight_lines.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/section_curvature.hpp"
#include "sheet_checks.hpp"

#include "bundled_test.hpp"

namespace test {
namespace {

using geo::ContinuityClass;
using geo::CuttingPlane;
using geo::HighlightCurve;
using geo::HighlightLines;
using geo::LightRow;
using geo::CutCurve;

// Light lines along y, 5 apart along x, 50 above the origin.
LightRow row(int count = 5, double spacing = 5.0) {
  LightRow lights;
  lights.center = gp_Pnt(0, 0, 50);
  lights.count = count;
  lights.spacing = spacing;
  return lights;
}

// The largest distance of a normal line from its light line, and of a
// chord's middle from its curve's surface.
double farthest(const HighlightLines& found, const LightRow& lights) {
  double off = 0.0;
  for (const HighlightCurve& curve : found.curves) {
    const gp_Lin light(lights.at(curve.line), lights.along);
    for (std::size_t i = 0; i < curve.points.size(); ++i) {
      off = std::max(off, gp_Lin(curve.points[i], gp_Dir(curve.normals[i])).Distance(light));
    }
  }
  return off;
}

void test_highlights_of_a_cylinder() {
  const geo::Shape pin(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, -20, 0), gp_Dir(0, 1, 0)), 10.0, 40.0).Shape());
  const LightRow lights = row();
  const HighlightLines found = geo::highlight_lines(pin, {}, lights, 0.01);
  double off = 0.0;
  double length = 0.0;
  for (const HighlightCurve& curve : found.curves) {
    // A straight line at the angle whose tangent is x over the height,
    // above and below.
    const double angle = std::atan(5.0 * (curve.line - 2) / 50.0);
    const double side = curve.points.front().Z() > 0.0 ? 1.0 : -1.0;
    for (const gp_Pnt& p : curve.points) {
      off = std::max(off, p.Distance(gp_Pnt(side * 10.0 * std::sin(angle), p.Y(), side * 10.0 * std::cos(angle))));
    }
    length += curve.points.front().Distance(curve.points.back());
  }
  std::printf("  cylinder: %zu curves, %.2g off their lines, %.9f long, %zu triangles\n", found.curves.size(), off,
              length, found.triangles.size());
  CHECK(found.curves.size() == 10);
  CHECK(off < 1e-9);
  CHECK_NEAR(length, 400.0);
  CHECK(farthest(found, lights) < 1e-9);
}

void test_highlights_of_a_ball_and_a_torus() {
  const geo::Shape ball(BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, 0), 10.0).Shape());
  const LightRow lights = row(7, 9.0);
  const HighlightLines round = geo::highlight_lines(ball, {}, lights, 0.01);
  // Each a great circle in the plane of the centre and the light line.
  double off = 0.0;
  std::set<int> closed;
  for (const HighlightCurve& curve : round.curves) {
    const gp_Vec square = gp_Vec(gp_Pnt(0, 0, 0), lights.at(curve.line)).Crossed(gp_Vec(lights.along)).Normalized();
    double length = 0.0;
    for (std::size_t i = 0; i < curve.points.size(); ++i) {
      off = std::max(off, std::abs(gp_Vec(curve.points[i].XYZ()).Dot(square)));
      length += i > 0 ? curve.points[i].Distance(curve.points[i - 1]) : 0.0;
    }
    if (curve.closed) {
      closed.insert(curve.line);
      CHECK(std::abs(length - 20.0 * kPi) < 0.2);
    }
  }
  std::printf("  ball: %zu curves, %zu closed, %.2g off their great circles\n", round.curves.size(), closed.size(), off);
  CHECK(round.curves.size() == 7 && closed.size() == 7);
  CHECK(off < 1e-9);
  const geo::Shape ring(BRepPrimAPI_MakeTorus(gp_Ax2(gp_Pnt(3, 2, 1), gp_Dir(1, 2, 3)), 20.0, 5.0).Shape());
  const HighlightLines over = geo::highlight_lines(ring, {}, lights, 0.01);
  std::printf("  torus: %zu curves, %.2g from the light lines\n", over.curves.size(), farthest(over, lights));
  CHECK(over.curves.size() >= 7 && farthest(over, lights) < 1e-8);
  CHECK(std::all_of(over.curves.begin(), over.curves.end(), [](const HighlightCurve& c) { return c.closed; }));
}

void test_highlights_of_flat_and_freeform_faces() {
  // A flat top has its highlights straight below the lights.
  const geo::Shape box(BRepPrimAPI_MakeBox(gp_Pnt(-12, -10, 0), gp_Pnt(12, 10, 5)).Shape());
  const LightRow lights = row();
  int top = 0;
  for (const HighlightCurve& curve : geo::highlight_lines(box, {}, lights, 0.01).curves) {
    if (curve.points.front().Z() > 4.9) {
      ++top;
      for (const gp_Pnt& p : curve.points) {
        CHECK(std::abs(p.X() - 5.0 * (curve.line - 2)) < 1e-9);
      }
    }
  }
  CHECK(top == 5);
  LightRow above = row(9, 6.0);
  above.center = gp_Pnt(30, 20, 80);
  for (const geo::ShapePtr& body : {sheet(freeform(), 0.0, 3.0, 0.0, 2.0), trimmed_freeform()}) {
    const HighlightLines found = geo::highlight_lines(*body, {}, above, 0.005);
    // The points on the surface, and the chords near it.
    double stray = 0.0;
    double chord = 0.0;
    GeomAPI_ProjectPointOnSurf onto;
    onto.Init(freeform(), 0.0, 3.0, 0.0, 2.0, 1e-10);
    for (const HighlightCurve& curve : found.curves) {
      for (std::size_t i = 0; i < curve.points.size(); i += 5) {
        onto.Perform(curve.points[i]);
        stray = std::max(stray, onto.LowerDistance());
        if (i > 0) {
          onto.Perform(gp_Pnt((curve.points[i].XYZ() + curve.points[i - 1].XYZ()) * 0.5));
          chord = std::max(chord, onto.LowerDistance());
        }
      }
    }
    std::printf("  free form: %zu curves, %.2g from the light lines, %.2g off the surface, chords %.2g; %zu triangles\n",
                found.curves.size(), farthest(found, above), stray, chord, found.triangles.size());
    CHECK(!found.curves.empty() && farthest(found, above) < 1e-8);
    CHECK(stray < 1e-7 && chord <= 0.0051);
  }
  LightRow none = row(0);
  CHECK(refused([&] { geo::highlight_lines(box, {}, none, 0.01); }, "need a light line"));
}

std::vector<CutCurve> cut(const geo::Shape& body, const gp_Pnt& at, const gp_Dir& normal, double deviation = 0.001) {
  return geo::section_curvature(body, {}, {CuttingPlane{at, normal}}, deviation);
}

// The smallest and the largest curvature among the points.
std::pair<double, double> range(const CutCurve& curve) {
  const auto [low, high] = std::minmax_element(curve.curvatures.begin(), curve.curvatures.end());
  return {*low, *high};
}

void show(const char* what, const std::vector<CutCurve>& curves) {
  for (const CutCurve& c : curves) {
    const auto [low, high] = range(c);
    std::printf("  %s: %s, %zu points, %.6f long, curvature %.9f to %.9f, largest %.9f, %zu inflections, joints", what,
                c.closed ? "closed" : "open", c.points.size(), c.length, low, high, c.largest, c.inflections.size());
    for (const geo::CutJoint& j : c.joints) {
      std::printf(" G%d", static_cast<int>(j.reached) - 1);
    }
    std::puts("");
  }
}

void test_cuts_of_round_bodies() {
  // A ball of radius 10, 6 above its centre: a circle of radius 8.
  const std::vector<CutCurve> ball =
      cut(geo::Shape(BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, 0), 10.0).Shape()), gp_Pnt(0, 0, 6), gp_Dir(0, 0, 1));
  show("ball", ball);
  CHECK(ball.size() == 1 && ball[0].closed && ball[0].inflections.empty());
  CHECK(std::abs(range(ball[0]).first - 0.125) < 1e-9 && std::abs(range(ball[0]).second - 0.125) < 1e-9);
  CHECK(std::abs(ball[0].length - 16.0 * kPi) < 0.02);
  // A cylinder of radius 10 cut at 45 degrees: an ellipse of half axes
  // 10 sqrt(2) and 10, curvatures 0.1 sqrt(2) and 0.05.
  const std::vector<CutCurve> oval =
      cut(geo::Shape(BRepPrimAPI_MakeCylinder(10.0, 60.0).Shape()), gp_Pnt(0, 0, 30), gp_Dir(0, 1, 1));
  show("cylinder", oval);
  CHECK(oval.size() == 1 && oval[0].closed && oval[0].inflections.empty());
  CHECK(std::abs(oval[0].largest - std::sqrt(2.0) / 10.0) < 1e-9);
  CHECK(std::abs(range(oval[0]).first - 0.05) < 1e-6);
  CHECK(std::all_of(oval[0].joints.begin(), oval[0].joints.end(),
                    [](const geo::CutJoint& j) { return j.reached == ContinuityClass::G2; }));
  // A torus: 3 above its middle two circles, the inner one hollow.
  const geo::Shape torus(BRepPrimAPI_MakeTorus(20.0, 5.0).Shape());
  std::vector<CutCurve> rings = cut(torus, gp_Pnt(0, 0, 3), gp_Dir(0, 0, 1));
  show("torus", rings);
  CHECK(rings.size() == 2);
  std::sort(rings.begin(), rings.end(), [](const auto& a, const auto& b) { return a.length < b.length; });
  CHECK(rings.size() == 2 && std::abs(rings[0].largest + 1.0 / 16.0) < 1e-9 &&
        std::abs(rings[1].largest - 1.0 / 24.0) < 1e-9);
  // Beside its axis, x = 17.5: one waisted oval with four inflections, each
  // point's curvature against that of (hypot(17.5, y) - 20)^2 + z^2 = 25.
  const std::vector<CutCurve> waisted = cut(torus, gp_Pnt(17.5, 0, 0), gp_Dir(1, 0, 0));
  show("torus, waisted", waisted);
  const auto exact = [](double y, double z) {
    const double rho = std::hypot(17.5, y);
    const double fy = 2.0 * (rho - 20.0) * y / rho;
    const double fz = 2.0 * z;
    const double fyy = 2.0 * (1.0 - 20.0 * 17.5 * 17.5 / (rho * rho * rho));
    return (fyy * fz * fz + 2.0 * fy * fy) / std::pow(fy * fy + fz * fz, 1.5);
  };
  CHECK(waisted.size() == 1 && waisted[0].closed && waisted[0].inflections.size() == 4);
  double off = 0.0;
  for (const CutCurve& c : waisted) {
    for (std::size_t i = 0; i < c.points.size(); ++i) {
      off = std::max(off, std::abs(c.curvatures[i] - exact(c.points[i].Y(), c.points[i].Z())));
    }
    for (const gp_Pnt& p : c.inflections) {
      CHECK(std::abs(exact(p.Y(), p.Z())) < 1e-8);
    }
  }
  std::printf("  waisted: curvatures off by %.2g\n", off);
  CHECK(off < 1e-8);
}

void test_cuts_over_several_faces() {
  // A box 40 by 30 by 20 with its upright edges rounded by 3, cut level:
  // lines and quarter circles, tangent only.
  const TopoDS_Shape box = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape();
  BRepFilletAPI_MakeFillet round(box);
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> edges;
  TopExp::MapShapes(box, TopAbs_EDGE, edges);
  for (int i = 1; i <= edges.Extent(); ++i) {
    const BRepAdaptor_Curve curve(TopoDS::Edge(edges(i)));
    if (curve.GetType() == GeomAbs_Line && curve.Line().Direction().IsParallel(gp_Dir(0, 0, 1), 1e-9)) {
      round.Add(3.0, TopoDS::Edge(edges(i)));
    }
  }
  const geo::Shape rounded(round.Shape());
  const std::vector<CutCurve> level = cut(rounded, gp_Pnt(0, 0, 10), gp_Dir(0, 0, 1));
  show("rounded box", level);
  CHECK(level.size() == 1 && level[0].closed && level[0].joints.size() == 8 && level[0].inflections.empty());
  CHECK(level.size() == 1 && std::all_of(level[0].joints.begin(), level[0].joints.end(), [](const auto& j) {
          return j.reached == ContinuityClass::G1 && std::abs(j.curvature - 1.0 / 3.0) < 1e-9;
        }));
  CHECK(level.size() == 1 && std::abs(level[0].largest - 1.0 / 3.0) < 1e-9);
  CHECK(level.size() == 1 && std::abs(level[0].length - (68.0 + 48.0 + 6.0 * kPi)) < 0.02);
  // Upright: four corners. Along its top: the same border as the level cut.
  const std::vector<CutCurve> upright = cut(rounded, gp_Pnt(20, 0, 0), gp_Dir(1, 0, 0));
  show("rounded box, upright", upright);
  CHECK(upright.size() == 1 && upright[0].closed && upright[0].joints.size() == 4 && upright[0].largest == 0.0);
  CHECK(upright.size() == 1 && std::all_of(upright[0].joints.begin(), upright[0].joints.end(), [](const auto& j) {
          return j.reached == ContinuityClass::G0 && std::abs(j.angle - kPi / 2.0) < 1e-9;
        }));
  const std::vector<CutCurve> top = cut(rounded, gp_Pnt(0, 0, 20), gp_Dir(0, 0, 1));
  show("rounded box, along its top", top);
  CHECK(top.size() == 1 && top[0].closed && std::abs(top[0].largest - 1.0 / 3.0) < 1e-9);
  // Several planes at once, one past the body; a hole's curve is hollow.
  const geo::Shape holed(
      BRepAlgoAPI_Cut(box, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20, 15, -1), gp_Dir(0, 0, 1)), 4.0, 30.0).Shape())
          .Shape());
  std::vector<CuttingPlane> planes;
  for (int i = 0; i < 4; ++i) {
    planes.push_back({gp_Pnt(0, 0, 5.0 + 7.0 * i), gp_Dir(0, 0, 1)});
  }
  const std::vector<CutCurve> many = geo::section_curvature(holed, {}, planes, 0.001);
  int hollow = 0;
  for (const CutCurve& c : many) {
    CHECK(c.plane < 3);
    hollow += std::abs(c.largest + 0.25) < 1e-9 ? 1 : 0;
  }
  CHECK(many.size() == 6 && hollow == 3);
}

void test_highlights_on_a_border() {
  // A flat face 20 wide, the outer light lines exactly over its borders:
  // drawn on both, once, whichever way the face runs.
  for (const bool turned : {false, true}) {
    const geo::ShapePtr flat = sheet(new Geom_Plane(gp_Ax3(gp_Pnt(-10, -20, 0), gp_Dir(0, 0, turned ? -1 : 1),
                                                           turned ? gp_Dir(0, 1, 0) : gp_Dir(1, 0, 0))),
                                     0.0, turned ? 40.0 : 20.0, 0.0, turned ? 20.0 : 40.0);
    const HighlightLines found = geo::highlight_lines(*flat, {}, row(5, 5.0), 0.01);
    std::map<int, double> length;
    for (const HighlightCurve& curve : found.curves) {
      for (std::size_t i = 1; i < curve.points.size(); ++i) {
        length[curve.line] += curve.points[i].Distance(curve.points[i - 1]);
        CHECK(std::abs(curve.points[i].X() - (5.0 * curve.line - 10.0)) < 1e-6);
      }
    }
    CHECK(found.curves.size() == 5);
    for (int line = 0; line < 5; ++line) {
      CHECK_NEAR_TOL(length[line], 40.0, 1e-6);
    }
  }
}

void test_cuts_along_the_edges_of_bores() {
  // The plane holds the edge between a bore's two halves, or a counterbore's
  // shoulder: the walls beside tell the side, hollow, and the lengths are
  // the circles' own.
  const auto ring = [](double inner, double low, double high) {
    return BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, low), gp_Dir(0, 0, 1)), 30.0, high - low).Shape(),
                           BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, low - 1), gp_Dir(0, 0, 1)), inner, high - low + 2)
                               .Shape())
        .Shape();
  };
  const geo::Shape split(BRepAlgoAPI_Fuse(ring(10.0, 0.0, 10.0), ring(10.0, 10.0, 20.0)).Shape());
  const geo::Shape stepped(BRepAlgoAPI_Fuse(ring(8.0, 0.0, 10.0), ring(15.0, 10.0, 20.0)).Shape());
  const auto check = [](const geo::Shape& body, const std::vector<double>& bores) {
    const std::vector<CutCurve> cut =
        geo::section_curvature(body, {}, {CuttingPlane{gp_Pnt(0, 0, 10), gp_Dir(0, 0, 1)}}, 0.05);
    CHECK(cut.size() == bores.size() + 1);
    for (const CutCurve& curve : cut) {
      CHECK(curve.closed && curve.measured && curve.largest != 0.0);
      const double radius = std::hypot(curve.points.front().X(), curve.points.front().Y());
      const bool bore = radius < 29.0;
      std::printf("  radius %.6f: curvature %.9f, length %.9f\n", radius, curve.largest, curve.length);
      CHECK_NEAR_TOL(curve.largest, (bore ? -1.0 : 1.0) / radius, 1e-9);
      CHECK_NEAR_TOL(curve.length, 2.0 * kPi * radius, 1e-8);
      // Out of the material: towards the axis in a bore.
      for (std::size_t i = 0; i < curve.points.size(); ++i) {
        CHECK(curve.normals[i].Dot(gp_Vec(gp_Pnt(0, 0, 10), curve.points[i])) * (bore ? -1.0 : 1.0) > 0.0);
      }
    }
  };
  check(split, {10.0});
  check(stepped, {8.0, 15.0});
}

void test_a_wave_and_a_freeform_sheet() {
  // Two arcs that meet tangent at the origin bent opposite ways, centres
  // (-10, 0, 0) and (6, 0, 0), swept along y as one stitched sheet.
  const occ::handle<Geom_Curve> first =
      GC_MakeArcOfCircle(gp_Circ(gp_Ax2(gp_Pnt(-10, 0, 0), gp_Dir(0, -1, 0), gp_Dir(1, 0, 0)), 10.0), 0.0, 1.0, true).Value();
  const occ::handle<Geom_Curve> second =
      GC_MakeArcOfCircle(gp_Circ(gp_Ax2(gp_Pnt(6, 0, 0), gp_Dir(0, -1, 0), gp_Dir(-1, 0, 0)), 6.0), 0.0, 1.0, true).Value();
  const auto strip = [](const occ::handle<Geom_Curve>& arc) {
    return TopoDS::Face(BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeEdge(arc).Edge(), gp_Vec(0, 30, 0)).Shape());
  };
  const geo::ShapePtr a = sheet({strip(first)});
  const geo::ShapePtr b = sheet({strip(second)});
  const geo::ShapePtr wave = geo::stitch({a.get(), b.get()}, 0.0);
  const std::vector<CutCurve> bent = cut(*wave, gp_Pnt(0, 10, 0), gp_Dir(0, 1, 0));
  show("wave", bent);
  CHECK(bent.size() == 1 && !bent[0].closed && bent[0].joints.size() == 1);
  CHECK(bent.size() == 1 && !bent[0].joints.empty() && bent[0].joints[0].reached == ContinuityClass::G1);
  CHECK(bent.size() == 1 && bent[0].inflections.size() == 1 &&
        bent[0].inflections[0].Distance(gp_Pnt(0, 10, 0)) < 1e-6);
  CHECK(bent.size() == 1 && std::abs(std::abs(bent[0].largest) - 1.0 / 6.0) < 1e-9);
  // Free form: the points in the plane and on the surface, the curvature
  // against that of the circle through three neighbours.
  const geo::ShapePtr sheets = trimmed_freeform();
  const gp_Dir normal(1, 0.4, 0.1);
  const std::vector<CutCurve> free = cut(*sheets, gp_Pnt(30, 20, 0), normal, 1e-5);
  show("free form", free);
  CHECK(free.size() == 2); // either side of the hole
  double off_plane = 0.0;
  double off_surface = 0.0;
  double off_curvature = 0.0;
  GeomAPI_ProjectPointOnSurf onto;
  onto.Init(freeform(), 0.0, 3.0, 0.0, 2.0, 1e-10);
  for (const CutCurve& c : free) {
    for (std::size_t i = 0; i < c.points.size(); ++i) {
      off_plane = std::max(off_plane, std::abs(gp_Vec(gp_Pnt(30, 20, 0), c.points[i]).Dot(gp_Vec(normal))));
      onto.Perform(c.points[i]);
      off_surface = std::max(off_surface, onto.LowerDistance());
      if (i > 0 && i + 1 < c.points.size()) {
        const gp_Vec p(c.points[i - 1], c.points[i]);
        const gp_Vec q(c.points[i], c.points[i + 1]);
        const gp_Vec r(c.points[i - 1], c.points[i + 1]);
        const double three = 2.0 * p.Crossed(q).Magnitude() / (p.Magnitude() * q.Magnitude() * r.Magnitude());
        off_curvature = std::max(off_curvature, std::abs(three - std::abs(c.curvatures[i])));
      }
    }
  }
  std::printf("  free form: off the plane %.2g, off the surface %.2g, curvature off three points' circle %.2g\n",
              off_plane, off_surface, off_curvature);
  CHECK(off_plane < 1e-9 && off_surface < 1e-7 && off_curvature < 2e-3);
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(surface_lines) {
  mitcad::geometry::enable_input_checks(true);
#define RUN(name) test::guarded(#name, test::name)
  RUN(test_highlights_of_a_cylinder);
  RUN(test_highlights_of_a_ball_and_a_torus);
  RUN(test_highlights_of_flat_and_freeform_faces);
  RUN(test_cuts_of_round_bodies);
  RUN(test_cuts_over_several_faces);
  RUN(test_highlights_on_a_border);
  RUN(test_cuts_along_the_edges_of_bores);
  RUN(test_a_wave_and_a_freeform_sheet);
#undef RUN
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_surface_lines: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
