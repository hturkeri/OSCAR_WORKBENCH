// SPDX-License-Identifier: MIT
// Boundary Surface's networks whose outermost curves continue the faces
// beside them (G1, G2): an opening in a cylinder and one in a sphere (where
// every normal and curvature is known), an opening in a waved surface with
// inner curves that bulge away from it, a border along two faces, a closed
// border, zones of one sphere or cone, inner curves both ways and sketch
// curves; measured along the shared edges by this test itself
// (border_measure.hpp). A curve that leaves the tangent plane or has another
// curvature, faces that disagree at a corner and a continuity on an inner
// curve are refused.

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <ctime>
#include <string>
#include <utility>
#include <vector>

#include <BRepCheck_Analyzer.hxx>
#include <GeomAPI_PointsToBSplineSurface.hxx>
#include <GeomConvert.hxx>
#include <Geom_ConicalSurface.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_SphericalSurface.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <gp_Ax3.hxx>
#include <gp_Dir.hxx>
#include <gp_Pln.hxx>
#include <gp_Pnt.hxx>

#include "border_measure.hpp"
#include "check.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/surface_edits.hpp"
#include "mitcad/geometry/surface_fills.hpp"
#include "mitcad/geometry/surfaces.hpp"
#include "bundled_test.hpp"

namespace test {
namespace {

namespace g = mitcad::geometry;
using Curve = occ::handle<Geom_BSplineCurve>;
using Net = occ::handle<Geom_BSplineSurface>;

g::BoundaryCurve sketch(const std::string& name, const Curve& curve) {
  g::BoundaryCurve one;
  one.kind = g::BoundaryCurve::Kind::Curves;
  one.curves = {spline_piece(name, curve)};
  return one;
}

// The free edges of the body nearest to the points.
g::BoundaryCurve edges(const g::ShapePtr& body, const std::vector<gp_Pnt>& at, g::Continuity continuity) {
  g::BoundaryCurve one;
  one.kind = g::BoundaryCurve::Kind::Edges;
  one.edges.body = body.get();
  g::OpeningEdges opening;
  opening.index = 0;
  opening.at = at;
  one.edges.openings = {opening};
  one.continuity = continuity;
  return one;
}

Curve part(const Curve& curve, double from, double to) {
  const Curve piece = occ::down_cast<Geom_BSplineCurve>(curve->Copy());
  piece->Segment(from, to);
  return piece;
}

Curve u_line(const Net& net, double u, double v0, double v1) {
  return part(occ::down_cast<Geom_BSplineCurve>(net->UIso(u)), v0, v1);
}

Curve v_line(const Net& net, double v, double u0, double u1) {
  return part(occ::down_cast<Geom_BSplineCurve>(net->VIso(v)), u0, u1);
}

// The curve lifted by `height` in the middle, to nothing with its first
// four derivatives at both ends (so that the spline through it has its
// curvature there too).
Curve lifted(const Curve& curve, double height) {
  const double a = curve->FirstParameter();
  const double b = curve->LastParameter();
  return through([&](double t) {
    const double s = 4.0 * t * (1.0 - t);
    return curve->Value(a + (b - a) * t).Translated(gp_Vec(0, 0, height * s * s * s * s * s));
  });
}

bool valid(const g::Shape& shape) { return BRepCheck_Analyzer(shape.occt()).IsValid(); }

void check_border(const char* what, const g::Shape& made, const g::Shape& beside, const TopoDS_Edge& edge, bool curved,
                  double from = 0.0, double to = 1.0) {
  Measured result;
  measure(result, made.occt(), beside.occt(), edge, 97, from, to);
  result.print(what);
  CHECK(result.gap <= 1.0e-3);
  CHECK(result.angle <= 0.05);
  if (curved) {
    CHECK(result.curvature <= 1.0);
  }
}

// The opening [0, 40] x [0, 30] of the waved surface: the parts of it left,
// right, below and above (one body each) and the surface.
struct Opening {
  Net net = waved(-40, 80, -30, 60);
  g::ShapePtr left = sheet_of({part_of(net, -40, 0, 0, 30)}, {"F1:left"});
  g::ShapePtr right = sheet_of({part_of(net, 40, 80, 0, 30)}, {"F2:right"});
  g::ShapePtr below = sheet_of({part_of(net, 0, 40, -30, 0)}, {"F3:below"});
  g::ShapePtr above = sheet_of({part_of(net, 0, 40, 30, 60)}, {"F4:above"});

  gp_Pnt at(double x, double y) const { return net->Value(x, y); }
};

void test_a_waved_opening_is_filled_continuously_on_four_sides() {
  const Opening o;
  for (const g::Continuity continuity : {g::Continuity::G0, g::Continuity::G1, g::Continuity::G2}) {
    const Curve u2 = lifted(v_line(o.net, 15, 0, 40), 2.0);
    // The crossing curves run through the lifted one where they meet it.
    const auto across = [&](double x) {
      const double lift = o.at(x, 15).Distance(u2->Value(x / 40.0));
      const Curve line = u_line(o.net, x, 0, 30);
      return lifted(line, lift);
    };
    const Curve v2 = across(12);
    const Curve v3 = across(27);
    const std::vector<g::BoundaryCurve> u{edges(o.below, {o.at(20, 0)}, continuity), sketch("c1", u2),
                                          edges(o.above, {o.at(20, 30)}, continuity)};
    const std::vector<g::BoundaryCurve> v{edges(o.left, {o.at(0, 15)}, continuity), sketch("c2", v2),
                                          sketch("c3", v3), edges(o.right, {o.at(40, 15)}, continuity)};
    const g::ShapePtr made = g::boundary_network("F9", u, v);
    CHECK(valid(*made));
    CHECK(made->find_faces("F9:boundary").size() == 1);
    if (continuity == g::Continuity::G0) {
      Measured plain;
      measure(plain, made->occt(), o.below->occt(), edge_near(o.below->occt(), o.at(20, 0)));
      plain.print("waved, no continuity");
      CHECK(plain.angle > 0.05); // what the continuity is there to change
      continue;
    }
    const bool curved = continuity == g::Continuity::G2;
    const std::string kind = curved ? " G2" : " G1";
    check_border(("waved below" + kind).c_str(), *made, *o.below, edge_near(o.below->occt(), o.at(20, 0)), curved);
    check_border(("waved above" + kind).c_str(), *made, *o.above, edge_near(o.above->occt(), o.at(20, 30)), curved);
    check_border(("waved left" + kind).c_str(), *made, *o.left, edge_near(o.left->occt(), o.at(0, 15)), curved);
    check_border(("waved right" + kind).c_str(), *made, *o.right, edge_near(o.right->occt(), o.at(40, 15)), curved);
    for (const Curve& curve : {u2, v2, v3}) {
      const double off = off_faces(made->occt(), curve);
      std::printf("  inner curve off the surface by %.3g mm\n", off);
      CHECK(off <= 1.0e-3);
    }
    // It joins its neighbours and thickens.
    const g::ShapePtr joined = g::stitch({made.get(), o.below.get(), o.above.get(), o.left.get(), o.right.get()}, 1.0e-3);
    CHECK(joined->face_count() == 5);
    const g::ShapePtr thick = g::thicken("F10", *made, 1.0, false);
    CHECK(valid(*thick));
  }
}

void test_an_opening_in_a_cylinder() {
  // The cylinder of radius 50 about the x axis, open between the angles 30
  // and 100 degrees; the crossing curves are its own circles, lifted off
  // it between the borders.
  const double r = 50.0;
  const occ::handle<Geom_CylindricalSurface> cylinder =
      new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0)), r);
  const double a = 30.0 * kPi / 180.0;
  const double b = 100.0 * kPi / 180.0;
  const g::ShapePtr low = sheet_of({part_of(cylinder, 0.0, a, 0, 60)}, {"F1:low"});
  const g::ShapePtr high = sheet_of({part_of(cylinder, b, 2.8, 0, 60)}, {"F2:high"});
  const auto at = [&](double x, double angle, double radius) {
    return gp_Pnt(x, radius * std::cos(angle), radius * std::sin(angle));
  };
  const auto arc = [&](double x, double height) {
    return through([&, x, height](double t) {
      const double s = 4.0 * t * (1.0 - t);
      return at(x, a + (b - a) * t, r + height * s * s * s * s);
    });
  };
  const std::vector<Curve> arcs{arc(0, 0), arc(20, 3), arc(45, -1), arc(60, 2)};
  for (const g::Continuity continuity : {g::Continuity::G1, g::Continuity::G2}) {
    std::vector<g::BoundaryCurve> v;
    for (const Curve& curve : arcs) {
      v.push_back(sketch("c" + std::to_string(v.size() + 1), curve));
    }
    const g::ShapePtr made = g::boundary_network(
        "F9", {edges(low, {at(30, a, r)}, continuity), edges(high, {at(30, b, r)}, continuity)}, v);
    CHECK(valid(*made));
    const bool curved = continuity == g::Continuity::G2;
    check_border(curved ? "cylinder low G2" : "cylinder low G1", *made, *low, edge_near(low->occt(), at(30, a, r)), curved);
    check_border(curved ? "cylinder high G2" : "cylinder high G1", *made, *high, edge_near(high->occt(), at(30, b, r)),
                 curved);
    if (curved) {
      // Against the radius itself.
      double worst = 0.0;
      for (int i = 0; i < 50; ++i) {
        const SurfacePoint p = on_faces(made->occt(), at(0.37 + 59.0 * i / 50.0, a, r));
        const gp_Vec round(0, -std::sin(a), std::cos(a));
        worst = std::max(worst, std::abs(std::abs(p.bending(round)) * r - 1.0));
      }
      std::printf("  curvature times radius off 1 by %.3g\n", worst);
      CHECK(worst <= 0.01);
    }
    for (const Curve& curve : arcs) {
      CHECK(off_faces(made->occt(), curve) <= 1.0e-3);
    }
  }
  // Straight curves tangent to the cylinder there: tangent, not curved.
  const auto bent = [&](double x) {
    // A cubic that leaves both borders along the tangent with no curvature
    // of the circle's.
    return through([&, x](double t) {
      const gp_Pnt p = at(x, a, r), q = at(x, b, r);
      const gp_Vec tp(0, -std::sin(a), std::cos(a)), tq(0, -std::sin(b), std::cos(b));
      const double h = 40.0;
      const double t2 = t * t, t3 = t2 * t;
      gp_Vec sum = gp_Vec(p.XYZ()) * (1 - 3 * t2 + 2 * t3) + gp_Vec(q.XYZ()) * (3 * t2 - 2 * t3);
      sum += tp * (h * (t - 2 * t2 + t3)) + tq * (h * (t3 - t2));
      return gp_Pnt(sum.XYZ());
    });
  };
  std::vector<g::BoundaryCurve> v{sketch("c1", bent(0)), sketch("c2", bent(60))};
  const g::ShapePtr tangent = g::boundary_network(
      "F9", {edges(low, {at(30, a, r)}, g::Continuity::G1), edges(high, {at(30, b, r)}, g::Continuity::G1)}, v);
  check_border("cylinder, cubics G1", *tangent, *low, edge_near(low->occt(), at(30, a, r)), false);
  CHECK(throws_with(
      [&] {
        g::boundary_network(
            "F9", {edges(low, {at(30, a, r)}, g::Continuity::G2), edges(high, {at(30, b, r)}, g::Continuity::G1)}, v);
      },
      "another curvature than the face beside it"));
}

void test_an_opening_in_a_sphere() {
  // The sphere's own meridians and parallels, rational, round an opening:
  // all four borders curved as the sphere.
  const double r = 40.0;
  const occ::handle<Geom_SphericalSurface> sphere = new Geom_SphericalSurface(gp_Ax3(), r);
  const Net net = GeomConvert::SurfaceToBSplineSurface(
      BRep_Tool::Surface(part_of(sphere, 0.0, 1.2, -0.3, 0.9)));
  const auto at = [&](double u, double v) {
    return gp_Pnt(r * std::cos(v) * std::cos(u), r * std::cos(v) * std::sin(u), r * std::sin(v));
  };
  const g::ShapePtr left = sheet_of({part_of(sphere, -0.8, 0.2, 0.0, 0.6)}, {"F1:left"});
  const g::ShapePtr right = sheet_of({part_of(sphere, 1.0, 1.9, 0.0, 0.6)}, {"F2:right"});
  const g::ShapePtr below = sheet_of({part_of(sphere, 0.2, 1.0, -0.8, 0.0)}, {"F3:below"});
  const g::ShapePtr above = sheet_of({part_of(sphere, 0.2, 1.0, 0.6, 1.2)}, {"F4:above"});
  const g::Continuity g2 = g::Continuity::G2;
  const g::ShapePtr made =
      g::boundary_network("F9", {edges(below, {at(0.6, 0.0)}, g2), edges(above, {at(0.6, 0.6)}, g2)},
                          {edges(left, {at(0.2, 0.3)}, g2), edges(right, {at(1.0, 0.3)}, g2)});
  CHECK(valid(*made));
  check_border("sphere below", *made, *below, edge_near(below->occt(), at(0.6, 0.0)), true);
  check_border("sphere above", *made, *above, edge_near(above->occt(), at(0.6, 0.6)), true);
  check_border("sphere left", *made, *left, edge_near(left->occt(), at(0.2, 0.3)), true);
  check_border("sphere right", *made, *right, edge_near(right->occt(), at(1.0, 0.3)), true);
  double worst = 0.0;
  for (int i = 1; i < 10; ++i) {
    const double x = 0.2 + 0.08 * i;
    worst = std::max(worst, on_faces(made->occt(), at(x, 0.3)).gap);
  }
  std::printf("  the middle off the sphere by %.3g mm\n", worst);
  CHECK(worst < 0.5);
}

void test_a_border_along_two_faces() {
  // The face below is two, joined at x = 17.
  const Opening o;
  const g::ShapePtr first = sheet_of({part_of(o.net, -40, 17, -30, 0)}, {"F5:a"});
  const g::ShapePtr second = sheet_of({part_of(o.net, 17, 80, -30, 0)}, {"F6:b"});
  const g::ShapePtr below = g::stitch({first.get(), second.get()}, 1.0e-4);
  CHECK(below->face_count() == 2);
  const g::Continuity g2 = g::Continuity::G2;
  // The chain runs on past the outer crossing curves.
  const g::ShapePtr made = g::boundary_network(
      "F9", {edges(below, {o.at(-11, 0), o.at(48, 0)}, g2), sketch("c1", v_line(o.net, 30, -40, 80))},
      {sketch("c2", u_line(o.net, 0, 0, 30)), sketch("c3", lifted(u_line(o.net, 22, 0, 30), 0.0)),
       sketch("c4", u_line(o.net, 40, 0, 30))});
  CHECK(valid(*made));
  check_border("two faces, first", *made, *below, edge_near(below->occt(), o.at(-11, 0)), true, 40.0 / 57.0, 1.0);
  check_border("two faces, second", *made, *below, edge_near(below->occt(), o.at(48, 0)), true, 0.0, 23.0 / 63.0);
}

void test_a_border_along_a_trim() {
  // The face below is trimmed along a line slanting across its parameters.
  const Opening o;
  const g::ShapePtr below =
      sheet_of({trimmed(o.net, {gp_Pnt2d(-30, -25), gp_Pnt2d(55, -25), gp_Pnt2d(50, 6), gp_Pnt2d(-10, -6)})}, {"F5:cut"});
  const auto cut = [](double x) { return -6.0 + (x + 10.0) * 0.2; };
  const auto across = [&](double x) { return u_line(o.net, x, cut(x), 30); };
  const g::Continuity g2 = g::Continuity::G2;
  const g::ShapePtr made =
      g::boundary_network("F9", {edges(below, {o.at(20, cut(20))}, g2), edges(o.above, {o.at(20, 30)}, g2)},
                          {sketch("c1", across(0)), sketch("c2", across(18)), sketch("c3", across(40))});
  CHECK(valid(*made));
  check_border("trimmed below", *made, *below, edge_near(below->occt(), o.at(20, cut(20))), true, 10.5 / 60.0, 49.5 / 60.0);
  check_border("trimmed above", *made, *o.above, edge_near(o.above->occt(), o.at(20, 30)), true);
  CHECK(g::stitch({made.get(), below.get(), o.above.get()}, 1.0e-3)->face_count() == 3);
}

// Waves as high as an eighth of their length, twisted and bent sideways:
// the curvature across the borders changes its sign along them, and beside
// a corner of two G2 borders nothing is symmetric.
Net steeply_waved() {
  constexpr int kPoints = 13;
  NCollection_Array2<gp_Pnt> points(1, kPoints, 1, kPoints);
  for (int i = 0; i < kPoints; ++i) {
    for (int j = 0; j < kPoints; ++j) {
      const double x = -50.0 + 100.0 * i / (kPoints - 1);
      const double y = -50.0 + 100.0 * j / (kPoints - 1);
      points(i + 1, j + 1) = gp_Pnt(x + 0.0008 * y * y, y - 0.001 * x * x,
                                    6.0 * std::sin(x / 14.0) * std::cos(y / 17.0) + 0.004 * x * y + 0.003 * y * y);
    }
  }
  GeomAPI_PointsToBSplineSurface through_points;
  through_points.Interpolate(points);
  return through_points.Surface();
}

void test_corners_of_continuous_borders_on_steep_waves() {
  const Net net = steeply_waved();
  double a = 0, b = 0, c = 0, d = 0;
  net->Bounds(a, b, c, d);
  const auto u_at = [&](double t) { return a + (b - a) * t; };
  const auto v_at = [&](double t) { return c + (d - c) * t; };
  const double u0 = u_at(0.27), u1 = u_at(0.71), v0 = v_at(0.31), v1 = v_at(0.76);
  const std::vector<g::ShapePtr> beside{sheet_of({part_of(net, u0, u1, v_at(0.03), v0)}, {"F1:below"}),
                                        sheet_of({part_of(net, u0, u1, v1, v_at(0.98))}, {"F2:above"}),
                                        sheet_of({part_of(net, u_at(0.02), u0, v0, v1)}, {"F3:left"}),
                                        sheet_of({part_of(net, u1, u_at(0.97), v0, v1)}, {"F4:right"})};
  const std::vector<gp_Pnt> at{net->Value((u0 + u1) / 2, v0), net->Value((u0 + u1) / 2, v1),
                               net->Value(u0, (v0 + v1) / 2), net->Value(u1, (v0 + v1) / 2)};
  const g::Continuity g0 = g::Continuity::G0, g1 = g::Continuity::G1, g2 = g::Continuity::G2;
  const char* const names[] = {"below", "above", "left", "right"};
  for (const std::vector<g::Continuity>& wanted : std::vector<std::vector<g::Continuity>>{{g2, g2, g2, g2},
                                                                                          {g2, g0, g2, g0},
                                                                                          {g0, g2, g0, g2},
                                                                                          {g2, g2, g1, g1},
                                                                                          {g1, g1, g2, g2},
                                                                                          {g2, g1, g0, g2}}) {
    std::vector<g::BoundaryCurve> curves;
    std::string kind;
    for (std::size_t i = 0; i < 4; ++i) {
      curves.push_back(edges(beside[i], {at[i]}, wanted[i]));
      kind += wanted[i] == g0 ? " G0" : wanted[i] == g1 ? " G1" : " G2";
    }
    const g::ShapePtr made = g::boundary_network("F9", {curves[0], curves[1]}, {curves[2], curves[3]});
    CHECK(valid(*made));
    for (std::size_t i = 0; i < 4; ++i) {
      if (wanted[i] != g0) {
        check_border((std::string("steep") + kind + ", " + names[i]).c_str(), *made, *beside[i],
                     edge_near(beside[i]->occt(), at[i]), wanted[i] == g2);
      }
    }
  }
}

// The whole opening of the body at the height z.
g::BoundaryCurve rim_at(const g::ShapePtr& body, double z, g::Continuity continuity) {
  g::BoundaryCurve one = edges(body, {}, continuity);
  const std::vector<g::OpenBoundary> open = g::open_boundaries(*body);
  for (std::size_t i = 0; i < open.size(); ++i) {
    if (std::abs(open[i].points.front().Z() - z) < 1.0) {
      one.edges.openings.front().index = static_cast<int>(i);
    }
  }
  return one;
}

void test_closed_borders_wherever_their_seams_lie() {
  // Rims whose edges end a rounding error before or after the full turn, as
  // a file gives them back, with crossing curves that begin at the edges'
  // seam and off it, on one axis and on two.
  struct Pair {
    double low, high, aside, turned;
  };
  for (const double whole : {2 * kPi, 6.28318530717959}) {
    for (const Pair& pair :
         {Pair{20, 30, 0, 0}, Pair{20, 30, 0, 0.4}, Pair{20, 30, 5, kPi / 4}, Pair{40, 25, 0, 1.9}}) {
      const gp_Vec aside(pair.aside, 0, 0);
      const occ::handle<Geom_CylindricalSurface> first = new Geom_CylindricalSurface(gp_Ax3(), pair.low);
      const occ::handle<Geom_CylindricalSurface> second =
          new Geom_CylindricalSurface(gp_Ax3().Translated(aside), pair.high);
      const g::ShapePtr low = sheet_of({part_of(first, 0, whole, -20, 0)}, {"F1:low"});
      const g::ShapePtr high = sheet_of({part_of(second, 0, whole, 40, 60)}, {"F2:high"});
      std::vector<g::BoundaryCurve> v;
      for (int k = 0; k < 4; ++k) {
        const double angle = pair.turned + kPi / 2 * k;
        const gp_Vec out(std::cos(angle), std::sin(angle), 0);
        NCollection_Array1<gp_Pnt> poles(1, 6);
        for (int i = 0; i < 6; ++i) {
          poles(i + 1) = gp_Pnt(0, 0, 8.0 * i).Translated(i < 3 ? out * pair.low : out * pair.high + aside);
        }
        NCollection_Array1<double> knots(1, 2);
        knots(1) = 0.0;
        knots(2) = 1.0;
        NCollection_Array1<int> mults(1, 2);
        mults.Init(6);
        v.push_back(sketch("c" + std::to_string(k + 1), new Geom_BSplineCurve(poles, knots, mults, 5)));
      }
      const g::Continuity g2 = g::Continuity::G2;
      const g::ShapePtr made = g::boundary_network("F9", {rim_at(low, 0, g2), rim_at(high, 40, g2)}, v);
      CHECK(valid(*made));
      char what[128];
      std::snprintf(what, sizeof what, "rims %g and %g, %g aside, turned %.2f", pair.low, pair.high, pair.aside,
                    pair.turned);
      check_border((std::string(what) + ", low").c_str(), *made, *low, edge_near(low->occt(), gp_Pnt(-pair.low, 0, 0)),
                   true);
      check_border((std::string(what) + ", high").c_str(), *made, *high,
                   edge_near(high->occt(), gp_Pnt(pair.aside - pair.high, 0, 40)), true);
      // The seam between the borders.
      const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(made->face(0));
      double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
      surface->Bounds(u0, u1, v0, v1);
      double crease = 0.0;
      for (int side = 0; side < 2; ++side) {
        for (int i = 1; i < 40; ++i) {
          gp_Pnt p;
          gp_Vec du, dv, eu, ev;
          const double x = i / 40.0;
          if (side == 0) {
            surface->D1(u0 + 1.0e-9 * (u1 - u0), v0 + (v1 - v0) * x, p, du, dv);
            surface->D1(u1 - 1.0e-9 * (u1 - u0), v0 + (v1 - v0) * x, p, eu, ev);
          } else {
            surface->D1(u0 + (u1 - u0) * x, v0 + 1.0e-9 * (v1 - v0), p, du, dv);
            surface->D1(u0 + (u1 - u0) * x, v1 - 1.0e-9 * (v1 - v0), p, eu, ev);
          }
          if (surface->Value(u0, (v0 + v1) / 2).Distance(surface->Value(u1, (v0 + v1) / 2)) < 1.0e-3 ? side == 0
                                                                                                     : side == 1) {
            crease = std::max(crease, du.Crossed(dv).Angle(eu.Crossed(ev)) * 180.0 / kPi);
          }
        }
      }
      std::printf("  across its seam: %.3g deg\n", crease);
      CHECK(crease <= 0.05);
    }
  }
}

void test_a_closed_border() {
  // Two cylinders on one axis, 40 apart, of radii 20 and 30: a network of
  // their rims and four curves between them, tangent and curved as the
  // cylinders (straight along the axis).
  const occ::handle<Geom_CylindricalSurface> small = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  const occ::handle<Geom_CylindricalSurface> large = new Geom_CylindricalSurface(gp_Ax3(), 30.0);
  const g::ShapePtr low = sheet_of({part_of(small, 0, 2 * kPi, -20, 0)}, {"F1:low"});
  const g::ShapePtr high = sheet_of({part_of(large, 0, 2 * kPi, 40, 60)}, {"F2:high"});
  std::vector<g::BoundaryCurve> v;
  for (int k = 0; k < 4; ++k) {
    const double angle = kPi / 2 * k;
    // One quintic that begins and ends along the axis without curvature.
    NCollection_Array1<gp_Pnt> poles(1, 6);
    for (int i = 0; i < 6; ++i) {
      const double radius = i < 3 ? 20.0 : 30.0;
      poles(i + 1) = gp_Pnt(radius * std::cos(angle), radius * std::sin(angle), 8.0 * i);
    }
    NCollection_Array1<double> knots(1, 2);
    knots(1) = 0.0;
    knots(2) = 1.0;
    NCollection_Array1<int> mults(1, 2);
    mults.Init(6);
    v.push_back(sketch("c" + std::to_string(k + 1), new Geom_BSplineCurve(poles, knots, mults, 5)));
  }
  const g::Continuity g2 = g::Continuity::G2;
  const g::ShapePtr made = g::boundary_network("F9", {rim_at(low, 0, g2), rim_at(high, 40, g2)}, v);
  CHECK(valid(*made));
  check_border("closed low", *made, *low, edge_near(low->occt(), gp_Pnt(-20, 0, 0)), true);
  check_border("closed high", *made, *high, edge_near(high->occt(), gp_Pnt(-30, 0, 40)), true);
}

// The opening nearest to p, whole.
g::BoundaryCurve rim_near(const g::ShapePtr& body, const gp_Pnt& p, g::Continuity continuity) {
  g::BoundaryCurve one = edges(body, {}, continuity);
  double least = 1.0e30;
  const std::vector<g::OpenBoundary> open = g::open_boundaries(*body);
  for (std::size_t i = 0; i < open.size(); ++i) {
    for (const gp_Pnt& q : open[i].points) {
      if (q.Distance(p) < least) {
        least = q.Distance(p);
        one.edges.openings.front().index = static_cast<int>(i);
      }
    }
  }
  return one;
}

// Two zones of one sphere or one cone, their seams turned against each
// other, joined by a network of their rims and two to four of the
// surface's own meridians (tester's findings: every one between the
// sphere's zones was refused, and most curved ones between the cone's).
void test_closed_borders_between_zones_of_one_surface() {
  const gp_Ax3 axes(gp_Pnt(3, -2, 7), gp_Dir(0.3, -0.2, 1), gp_Dir(1, 0.5, 0));
  for (const bool cone : {false, true}) {
    const auto surface = [cone](const gp_Ax3& at) {
      return cone ? occ::handle<Geom_Surface>(new Geom_ConicalSurface(at, 0.3, 20))
                  : occ::handle<Geom_Surface>(new Geom_SphericalSurface(at, 40));
    };
    const double v0 = cone ? 0 : -0.4, v1 = cone ? 30 : 0.5;
    const occ::handle<Geom_Surface> first = surface(axes);
    const g::ShapePtr low = sheet_of({part_of(first, 0, 2 * kPi, cone ? -20 : -0.9, v0)}, {"F1:low"});
    for (const double turned : {0.0, 0.9, 2.0, kPi}) {
      gp_Ax3 other = axes;
      other.Rotate(axes.Axis(), turned);
      const occ::handle<Geom_Surface> second = surface(other);
      const g::ShapePtr high = sheet_of({part_of(second, 0, 2 * kPi, v1, cone ? 45 : 1.0)}, {"F2:high"});
      for (const std::vector<double>& angles :
           std::vector<std::vector<double>>{{0.3, 1.5, 3.1, 4.9}, {0.0, 3.1}, {1.5, 3.1, 4.9}}) {
        for (const g::Continuity continuity : {g::Continuity::G1, g::Continuity::G2}) {
          std::vector<g::BoundaryCurve> v;
          for (const double angle : angles) {
            v.push_back(sketch("c" + std::to_string(v.size() + 1),
                               GeomConvert::CurveToBSplineCurve(new Geom_TrimmedCurve(first->UIso(angle), v0, v1))));
          }
          // (The middles of the rims' edges, by which edge_near finds them.)
          const gp_Pnt below = first->Value(kPi, v0), above = second->Value(kPi, v1);
          const g::ShapePtr made =
              g::boundary_network("F9", {rim_near(low, below, continuity), rim_near(high, above, continuity)}, v);
          CHECK(valid(*made));
          const bool curved = continuity == g::Continuity::G2;
          char what[128];
          std::snprintf(what, sizeof what, "zones of a %s turned %.2f, %zu crossing, %s", cone ? "cone" : "sphere",
                        turned, angles.size(), curved ? "G2" : "G1");
          check_border((std::string(what) + ", low").c_str(), *made, *low, edge_near(low->occt(), below), curved);
          check_border((std::string(what) + ", high").c_str(), *made, *high, edge_near(high->occt(), above), curved);
          if (cone) {
            // The cone between them is the surface.
            for (int i = 0; i < 12; ++i) {
              CHECK(on_faces(made->occt(), first->Value(0.5 * i, 11.0)).gap <= 1.0e-3);
            }
          }
        }
      }
    }
  }
}

// An opening filled through one inner curve each way, all on the surface
// around it. Where the curves cross at parameters that differ by a rounding
// error the borders rippled (tester's finding: curvatures up to 64 times
// the limit apart at a tangent border, curved borders refused, 33 s for the
// largest), so the surface's curvature must be right at tangent borders too.
void test_inner_curves_both_ways_wherever_they_lie() {
  double longest = 0.0;
  for (const int points : {7, 9, 17}) {
    NCollection_Array2<gp_Pnt> grid(1, points, 1, points);
    for (int i = 0; i < points; ++i) {
      for (int j = 0; j < points; ++j) {
        const double u = i / (points - 1.0), v = j / (points - 1.0);
        const double x = 90 * u - 45, y = 80 * v - 40;
        grid(i + 1, j + 1) =
            gp_Pnt(x + 6 * v * v, y - 5 * u * v, 0.006 * x * x - 0.008 * y * y + 6 * std::sin(3 * u + 2 * v));
      }
    }
    GeomAPI_PointsToBSplineSurface through_points;
    through_points.Interpolate(grid);
    const Net net = through_points.Surface();
    const std::vector<g::ShapePtr> beside{sheet_of({part_of(net, 0.3, 0.75, 0.04, 0.25)}, {"F1:below"}),
                                          sheet_of({part_of(net, 0.3, 0.75, 0.7, 0.97)}, {"F2:above"}),
                                          sheet_of({part_of(net, 0.05, 0.3, 0.25, 0.7)}, {"F3:left"}),
                                          sheet_of({part_of(net, 0.75, 0.95, 0.25, 0.7)}, {"F4:right"})};
    const std::vector<gp_Pnt> at{net->Value(0.5, 0.25), net->Value(0.5, 0.7), net->Value(0.3, 0.5),
                                 net->Value(0.75, 0.5)};
    for (const auto& [u, v] : std::vector<std::pair<double, double>>{{0.6, 0.4}, {0.5, 0.5}, {0.525, 0.475}, {0.4, 0.6}}) {
      for (const g::Continuity continuity : {g::Continuity::G1, g::Continuity::G2}) {
        const std::clock_t start = std::clock();
        const g::ShapePtr made = g::boundary_network(
            "F9",
            {edges(beside[0], {at[0]}, continuity), sketch("c1", v_line(net, v, 0.3, 0.75)),
             edges(beside[1], {at[1]}, continuity)},
            {edges(beside[2], {at[2]}, continuity), sketch("c2", u_line(net, u, 0.25, 0.7)),
             edges(beside[3], {at[3]}, continuity)});
        longest = std::max(longest, static_cast<double>(std::clock() - start) / CLOCKS_PER_SEC);
        CHECK(valid(*made));
        for (std::size_t i = 0; i < 4; ++i) {
          char what[128];
          std::snprintf(what, sizeof what, "%d points, inner curves at %g and %g, %s, side %zu", points, u, v,
                        continuity == g::Continuity::G2 ? "G2" : "G1", i + 1);
          check_border(what, *made, *beside[i], edge_near(beside[i]->occt(), at[i]), true);
        }
        CHECK(off_faces(made->occt(), v_line(net, v, 0.3, 0.75)) <= 1.0e-3);
        CHECK(off_faces(made->occt(), u_line(net, u, 0.25, 0.7)) <= 1.0e-3);
      }
    }
  }
  std::printf("  the longest of 24 networks took %.2f s\n", longest);
  CHECK(longest < 10.0);
}

void test_sketch_curves_tangent_to_their_plane() {
  // A bent curve on the plane z = 0 and curves that leave it in the plane
  // and rise.
  const auto base = [](double t) { return gp_Pnt(50.0 * t, 6.0 * std::sin(3.0 * t), 0.0); };
  g::BoundaryCurve border = sketch("c1", through(base));
  border.plane = gp_Pln(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1));
  border.continuity = g::Continuity::G1;
  const auto top = [&](double t) { return base(t).Translated(gp_Vec(4.0 * t, 40.0, 14.0 + 5.0 * t)); };
  const auto rising = [&](double x) {
    return through([&, x](double t) {
      const gp_Vec d(base(x), top(x));
      return base(x).Translated(gp_Vec(d.X() * t, d.Y() * t, d.Z() * t * t * t));
    });
  };
  const std::vector<g::BoundaryCurve> v{sketch("c3", rising(0)), sketch("c4", rising(0.45)), sketch("c5", rising(1))};
  const g::ShapePtr made = g::boundary_network("F9", {border, sketch("c2", through(top))}, v);
  CHECK(valid(*made));
  double worst = 0.0;
  for (int i = 0; i <= 80; ++i) {
    const SurfacePoint p = on_faces(made->occt(), base(i / 80.0));
    worst = std::max(worst, std::acos(std::min(1.0, std::abs(p.normal.Z()))) * 180.0 / kPi);
  }
  std::printf("  sketch plane: normals within %.3g deg\n", worst);
  CHECK(worst <= 0.05);
  border.continuity = g::Continuity::G2;
  CHECK(throws_with([&] { g::boundary_network("F9", {border, sketch("c2", through(top))}, v); },
                    "only beside a body's edges"));
}

void test_what_cannot_be_met_is_refused() {
  const Opening o;
  const g::Continuity g1 = g::Continuity::G1;
  const g::BoundaryCurve below = edges(o.below, {o.at(20, 0)}, g1);
  const g::BoundaryCurve top = sketch("c1", v_line(o.net, 30, 0, 40));
  const auto tilted = [&](double x, double slope) {
    const Curve line = u_line(o.net, x, 0, 30);
    return sketch("c" + std::to_string(static_cast<int>(x) + 10), through([&, line, slope](double t) {
                    return line->Value(30.0 * t).Translated(gp_Vec(0, 0, slope * 30.0 * t * (1 - t) * (1 - t)));
                  }));
  };
  // A crossing curve five degrees out of the tangent plane.
  CHECK(throws_with([&] { g::boundary_network("F9", {below, top}, {tilted(0, 0), tilted(20, 0.09), tilted(40, 0)}); },
                    "out of the tangent plane of the face beside it"));
  try {
    g::boundary_network("F9", {below, top}, {tilted(0, 0), tilted(20, 0.09), tilted(40, 0)});
  } catch (const std::exception& error) {
    // Agents read which curve and by how much.
    CHECK(std::string(error.what()).find("crossing curve 2 (c30) leaves curve one way 1") != std::string::npos);
  }
  // Back over the face: the network on the face's own side.
  CHECK(throws_with(
      [&] {
        g::boundary_network("F9", {below, sketch("c1", v_line(o.net, -20, 0, 40))},
                            {sketch("c2", u_line(o.net, 0, -20, 0)), sketch("c3", u_line(o.net, 40, -20, 0))});
      },
      "back over the face beside it"));
  // Only the outermost curves.
  g::BoundaryCurve inner = sketch("c5", v_line(o.net, 15, 0, 40));
  inner.continuity = g1;
  CHECK(throws_with(
      [&] { g::boundary_network("F9", {below, inner, top}, {tilted(0, 0), tilted(40, 0)}); },
      "only the first and the last curve of each way"));
  CHECK(throws_with([&] { g::boundary_network("F9", {below, top}, {}); }, "only with crossing curves"));
  // Two faces that share the tangent plane at the corner but twist apart:
  // a plane on the left, a saddle below.
  const Curve left_edge = through([](double t) { return gp_Pnt(0, 30 * t, 0); }, 4);
  const Net plane = [] {
    NCollection_Array2<gp_Pnt> p(1, 2, 1, 2);
    p(1, 1) = gp_Pnt(-20, 0, 0);
    p(2, 1) = gp_Pnt(0, 0, 0);
    p(1, 2) = gp_Pnt(-20, 30, 0);
    p(2, 2) = gp_Pnt(0, 30, 0);
    NCollection_Array1<double> k(1, 2);
    k(1) = 0;
    k(2) = 1;
    NCollection_Array1<int> m(1, 2);
    m(1) = m(2) = 2;
    return Net(new Geom_BSplineSurface(p, k, k, m, m, 1, 1));
  }();
  const Net saddle = [] {
    NCollection_Array2<gp_Pnt> p(1, 2, 1, 2);
    p(1, 1) = gp_Pnt(0, -20, 0);
    p(2, 1) = gp_Pnt(40, -20, -8);
    p(1, 2) = gp_Pnt(0, 0, 0);
    p(2, 2) = gp_Pnt(40, 0, 0);
    NCollection_Array1<double> k(1, 2);
    k(1) = 0;
    k(2) = 1;
    NCollection_Array1<int> m(1, 2);
    m(1) = m(2) = 2;
    return Net(new Geom_BSplineSurface(p, k, k, m, m, 1, 1));
  }();
  const g::ShapePtr left = sheet_of({part_of(plane, 0, 1, 0, 1)}, {"F1:left"});
  const g::ShapePtr low = sheet_of({part_of(saddle, 0, 1, 0, 1)}, {"F2:low"});
  const Curve far = through([](double t) { return gp_Pnt(40, 30 * t, 12 * t); }, 4);
  const Curve up = through([](double t) { return gp_Pnt(40 * t, 30, 12 * t * t); }, 40);
  CHECK(throws_with(
      [&] {
        g::boundary_network("F9", {edges(low, {gp_Pnt(20, 0, 0)}, g1), sketch("c1", up)},
                            {edges(left, {gp_Pnt(0, 15, 0)}, g1), sketch("c2", far)});
      },
      "meet at a corner where the two faces bend differently"));
  // A face that is not beside a free edge (which has no name of its own).
  const g::ShapePtr further = sheet_of({part_of(o.net, 40, 80, -30, 0)}, {"F5:further"});
  const g::ShapePtr pair = g::stitch({o.below.get(), further.get()}, 1.0e-4);
  g::BoundaryCurve elsewhere = edges(pair, {o.at(20, 0)}, g1);
  elsewhere.edges.face = "F5:further";
  std::string said;
  try {
    g::boundary_network("F9", {elsewhere, top}, {tilted(0, 0), tilted(40, 0)});
  } catch (const std::exception& error) {
    said = error.what();
  }
  std::printf("  refused: %s\n", said.c_str());
  CHECK(said.find("is not beside the free edge near (") != std::string::npos);
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(network_borders) {
  mitcad::geometry::enable_input_checks(true);
  test::guarded("test_a_waved_opening_is_filled_continuously_on_four_sides",
                test::test_a_waved_opening_is_filled_continuously_on_four_sides);
  test::guarded("test_an_opening_in_a_cylinder", test::test_an_opening_in_a_cylinder);
  test::guarded("test_an_opening_in_a_sphere", test::test_an_opening_in_a_sphere);
  test::guarded("test_a_border_along_two_faces", test::test_a_border_along_two_faces);
  test::guarded("test_a_border_along_a_trim", test::test_a_border_along_a_trim);
  test::guarded("test_corners_of_continuous_borders_on_steep_waves",
                test::test_corners_of_continuous_borders_on_steep_waves);
  test::guarded("test_closed_borders_wherever_their_seams_lie", test::test_closed_borders_wherever_their_seams_lie);
  test::guarded("test_a_closed_border", test::test_a_closed_border);
  test::guarded("test_closed_borders_between_zones_of_one_surface",
                test::test_closed_borders_between_zones_of_one_surface);
  test::guarded("test_inner_curves_both_ways_wherever_they_lie", test::test_inner_curves_both_ways_wherever_they_lie);
  test::guarded("test_sketch_curves_tangent_to_their_plane", test::test_sketch_curves_tangent_to_their_plane);
  test::guarded("test_what_cannot_be_met_is_refused", test::test_what_cannot_be_met_is_refused);
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_network_borders: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
