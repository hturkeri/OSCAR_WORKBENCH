// SPDX-License-Identifier: MIT
// Lofts between chains of a body's edges with Tangent and Smooth ends: two
// cylinders' rims (closed, the curvature known), two edges of a waved
// surface, a chain along two faces with its tangent edges kept and merged,
// a chain round a block's corner continuing its top, and three sections;
// measured along the edges by this test itself (border_measure.hpp). An
// edge between two faces needs the face named, and faces that meet at a
// crease across the chain are refused.

#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

#include <BRepCheck_Analyzer.hxx>
#include <GeomConvert.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <gp_Ax3.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>

#include "border_measure.hpp"
#include "check.hpp"
#include "mitcad/geometry/extrude.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/loft.hpp"
#include "mitcad/geometry/sketch_ref.hpp"
#include "mitcad/geometry/surface_edits.hpp"
#include "mitcad/geometry/surfaces.hpp"
#include "bundled_test.hpp"

namespace test {
namespace {

namespace g = mitcad::geometry;
using Curve = occ::handle<Geom_BSplineCurve>;
using Net = occ::handle<Geom_BSplineSurface>;
using Kind = g::LoftEnd::Kind;

g::LoftSection chain(std::vector<g::PathCurve> curves) {
  g::LoftSection section;
  section.kind = g::LoftSection::Kind::Chain;
  section.chain = std::move(curves);
  return section;
}

g::PathCurve arc(const std::string& name, double radius, double z, double first, double last) {
  g::PathCurve piece;
  piece.name = name;
  piece.curve.kind = g::ModelCurveKind::Conic;
  piece.curve.center = gp_Pnt(0, 0, z);
  piece.curve.normal = gp_Dir(0, 0, 1);
  piece.curve.x_axis = gp_Dir(1, 0, 0);
  piece.curve.major = piece.curve.minor = radius;
  piece.curve.first = first;
  piece.curve.last = last;
  piece.curve.closed = last - first > 6.28;
  return piece;
}

Curve v_part(const Net& net, double v, double u0, double u1) {
  const Curve curve = occ::down_cast<Geom_BSplineCurve>(net->VIso(v));
  curve->Segment(u0, u1);
  return curve;
}

// An end at free edges of the body: those of its opening `index` nearest
// to the points (all without points).
g::LoftEnd end_at(Kind kind, const g::ShapePtr& body, const std::vector<gp_Pnt>& at, int index = 0, double weight = 1.0) {
  g::LoftEnd end;
  end.kind = kind;
  end.weight = weight;
  end.body = body;
  g::OpeningEdges opening;
  opening.index = index;
  opening.at = at;
  end.openings = {opening};
  return end;
}

int opening_at(const g::Shape& body, double z) {
  const std::vector<g::OpenBoundary> open = g::open_boundaries(body);
  for (std::size_t i = 0; i < open.size(); ++i) {
    if (std::abs(open[i].points.front().Z() - z) < 1.0) {
      return static_cast<int>(i);
    }
  }
  return -1;
}

bool valid(const g::Shape& shape) { return BRepCheck_Analyzer(shape.occt()).IsValid(); }

void check_end(const char* what, const g::Shape& made, const g::Shape& beside, const TopoDS_Edge& edge, bool curved) {
  Measured result;
  measure(result, made.occt(), beside.occt(), edge);
  result.print(what);
  CHECK(result.gap <= 1.0e-3);
  CHECK(result.angle <= 0.05);
  if (curved) {
    CHECK(result.curvature <= 1.0);
  }
}

void test_two_rims() {
  const occ::handle<Geom_CylindricalSurface> small = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  const occ::handle<Geom_CylindricalSurface> large = new Geom_CylindricalSurface(gp_Ax3(), 30.0);
  const g::ShapePtr low = sheet_of({part_of(small, 0, 2 * kPi, -20, 0)}, {"F1:low"});
  const g::ShapePtr high = sheet_of({part_of(large, 0, 2 * kPi, 40, 60)}, {"F2:high"});
  for (const Kind kind : {Kind::Tangent, Kind::Smooth}) {
    g::LoftSpec spec;
    spec.feature = "F3";
    spec.solid = false;
    spec.sections = {chain({arc("a", 20, 0, 0, 2 * kPi)}), chain({arc("b", 30, 40, 0, 2 * kPi)})};
    spec.start = end_at(kind, low, {}, opening_at(*low, 0));
    spec.end = end_at(kind, high, {}, opening_at(*high, 40));
    const g::ShapePtr made = g::loft(spec);
    CHECK(valid(*made));
    CHECK(made->face_count() == 1);
    const bool curved = kind == Kind::Smooth;
    check_end(curved ? "rims low, smooth" : "rims low, tangent", *made, *low, edge_near(low->occt(), gp_Pnt(-20, 0, 0)),
              curved);
    check_end(curved ? "rims high, smooth" : "rims high, tangent", *made, *high,
              edge_near(high->occt(), gp_Pnt(-30, 0, 40)), curved);
    // Round all the way: every point of a height at one distance from the axis.
    double least = 1.0e9, most = 0.0;
    for (int i = 0; i < 24; ++i) {
      const occ::handle<Geom_Surface> s = BRep_Tool::Surface(made->face(0));
      double u0, u1, v0, v1;
      s->Bounds(u0, u1, v0, v1);
      const gp_Pnt p = s->Value(u0 + (u1 - u0) * i / 24.0, (v0 + v1) / 2);
      least = std::min(least, std::hypot(p.X(), p.Y()));
      most = std::max(most, std::hypot(p.X(), p.Y()));
    }
    CHECK_NEAR_TOL(least, most, 1.0e-6);
    // It joins both and the whole thickens.
    const g::ShapePtr joined = g::stitch({low.get(), made.get(), high.get()}, 1.0e-4);
    CHECK(joined->face_count() == 3);
    CHECK(valid(*g::thicken("F4", *joined, 1.0, false)));
  }
}

void test_rims_of_many_places_and_sizes() {
  // Every point of the last or first span round a rim is as near to one end
  // of its edge as to the other but for rounding errors, which differ with
  // the place and the size.
  constexpr int kPairs = 16;
  for (int i = 0; i < kPairs; ++i) {
    const double low_radius = 3.0 + std::fmod(17.39 * i + 20.59, 57.0);
    const double high_radius = 3.0 + std::fmod(23.17 * i + 9.46, 57.0);
    const gp_Pnt low_center(std::fmod(31.7 * i + 48.25, 80.0) - 40.0, std::fmod(19.3 * i + 0.27, 80.0) - 40.0, 0);
    const gp_Pnt high_center = low_center.Translated(
        gp_Vec(std::fmod(5.3 * i + 2.62, 18.0) - 9.0, std::fmod(7.9 * i + 1.17, 18.0) - 9.0, 41.1));
    const double whole = i % 2 == 0 ? 2 * kPi : 6.28318530717959;
    const occ::handle<Geom_CylindricalSurface> first =
        new Geom_CylindricalSurface(gp_Ax3(low_center, gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)), low_radius);
    const occ::handle<Geom_CylindricalSurface> second =
        new Geom_CylindricalSurface(gp_Ax3(high_center, gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)), high_radius);
    const g::ShapePtr low = sheet_of({part_of(first, 0, whole, -20, 0)}, {"F1:low"});
    const g::ShapePtr high = sheet_of({part_of(second, 0, whole, 0, 25)}, {"F2:high"});
    g::PathCurve a = arc("a", low_radius, 0, 0, 2 * kPi);
    g::PathCurve b = arc("b", high_radius, 0, 0, 2 * kPi);
    a.curve.center = low_center;
    b.curve.center = high_center;
    g::LoftSpec spec;
    spec.feature = "F3";
    spec.solid = false;
    spec.sections = {chain({a}), chain({b})};
    spec.start = end_at(Kind::Smooth, low, {}, opening_at(*low, 0));
    spec.end = end_at(Kind::Smooth, high, {}, opening_at(*high, 41.1));
    const g::ShapePtr made = g::loft(spec);
    CHECK(valid(*made));
    char what[96];
    std::snprintf(what, sizeof what, "rims %.4g and %.4g", low_radius, high_radius);
    check_end((std::string(what) + ", low").c_str(), *made, *low,
              edge_near(low->occt(), low_center.Translated(gp_Vec(-low_radius, 0, 0))), true);
    check_end((std::string(what) + ", high").c_str(), *made, *high,
              edge_near(high->occt(), high_center.Translated(gp_Vec(-high_radius, 0, 0))), true);
  }
}

void test_two_edges_of_waved_surfaces() {
  const Net net = waved(-40, 80, -30, 60);
  const g::ShapePtr below = sheet_of({part_of(net, 0, 40, -30, 0)}, {"F1:below"});
  const g::ShapePtr above = sheet_of({part_of(net, 5, 50, 30, 60)}, {"F2:above"});
  const gp_Pnt a = net->Value(20, 0);
  const gp_Pnt b = net->Value(27.5, 30);
  for (const Kind kind : {Kind::Tangent, Kind::Smooth}) {
    for (const double weight : {1.0, 0.6}) {
      g::LoftSpec spec;
      spec.feature = "F3";
      spec.solid = false;
      // The second chain runs the other way: matched by their ends.
      const Curve back = v_part(net, 30, 5, 50);
      back->Reverse();
      spec.sections = {chain({spline_piece("a", v_part(net, 0, 0, 40))}), chain({spline_piece("b", back)})};
      spec.start = end_at(kind, below, {a}, 0, weight);
      spec.end = end_at(kind, above, {b}, 0, weight);
      const g::ShapePtr made = g::loft(spec);
      CHECK(valid(*made));
      const bool curved = kind == Kind::Smooth;
      check_end(curved ? "waved start, smooth" : "waved start, tangent", *made, *below, edge_near(below->occt(), a), curved);
      check_end(curved ? "waved end, smooth" : "waved end, tangent", *made, *above, edge_near(above->occt(), b), curved);
    }
    // One end only, the other free.
    g::LoftSpec spec;
    spec.feature = "F3";
    spec.solid = false;
    spec.sections = {chain({spline_piece("a", v_part(net, 0, 0, 40))}), chain({spline_piece("b", v_part(net, 30, 5, 50))})};
    spec.end = end_at(kind, above, {b});
    const g::ShapePtr made = g::loft(spec);
    check_end("waved end only", *made, *above, edge_near(above->occt(), b), kind == Kind::Smooth);
  }
}

void test_a_chain_along_two_faces_and_three_sections() {
  const Net net = waved(-40, 80, -30, 60);
  const g::ShapePtr first = sheet_of({part_of(net, 0, 17, -30, 0)}, {"F1:a"});
  const g::ShapePtr second = sheet_of({part_of(net, 17, 40, -30, 0)}, {"F2:b"});
  const g::ShapePtr below = g::stitch({first.get(), second.get()}, 1.0e-4);
  const gp_Pnt p = net->Value(8.5, 0);
  const gp_Pnt q = net->Value(28.5, 0);
  for (const bool merge : {false, true}) {
    g::LoftSpec spec;
    spec.feature = "F3";
    spec.solid = false;
    spec.merge_tangent = merge;
    const auto raised = [&](double y, double z) {
      return through([&, y, z](double t) { return gp_Pnt(40 * t, y + 2 * std::sin(4 * t), z + 3 * t); }, 40);
    };
    spec.sections = {chain({spline_piece("a", v_part(net, 0, 0, 17)), spline_piece("b", v_part(net, 0, 17, 40))}),
                     chain({spline_piece("c", raised(20, 12))}), chain({spline_piece("d", raised(45, 5))})};
    spec.start = end_at(Kind::Smooth, below, {p, q});
    const g::ShapePtr made = g::loft(spec);
    CHECK(valid(*made));
    CHECK(made->face_count() == (merge ? 1 : 2));
    check_end(merge ? "two faces merged, first" : "two faces, first", *made, *below, edge_near(below->occt(), p), true);
    check_end(merge ? "two faces merged, second" : "two faces, second", *made, *below, edge_near(below->occt(), q), true);
    CHECK(off_faces(made->occt(), raised(20, 12)) <= 1.0e-3);
  }
}

void test_a_trimmed_face() {
  // From an edge along which a waved face is trimmed, slanting across its
  // parameters, to a waved face's own side.
  const Net net = waved(-40, 80, -30, 60);
  const g::ShapePtr below =
      sheet_of({trimmed(net, {gp_Pnt2d(-30, -25), gp_Pnt2d(55, -25), gp_Pnt2d(50, 6), gp_Pnt2d(-10, -6)})}, {"F1:cut"});
  const g::ShapePtr above = sheet_of({part_of(net, -10, 50, 30, 60)}, {"F2:above"});
  const gp_Pnt a = net->Value(20, 0);
  const gp_Pnt b = net->Value(20, 30);
  for (const Kind kind : {Kind::Tangent, Kind::Smooth}) {
    g::LoftSpec spec;
    spec.feature = "F3";
    spec.solid = false;
    const TopoDS_Edge cut = edge_near(below->occt(), a);
    double first = 0, last = 0;
    const occ::handle<Geom_Curve> along = BRep_Tool::Curve(cut, first, last);
    spec.sections = {chain({spline_piece("a", GeomConvert::CurveToBSplineCurve(new Geom_TrimmedCurve(along, first, last)))}),
                     chain({spline_piece("b", v_part(net, 30, -10, 50))})};
    spec.start = end_at(kind, below, {a});
    spec.end = end_at(kind, above, {b});
    const g::ShapePtr made = g::loft(spec);
    CHECK(valid(*made));
    const bool curved = kind == Kind::Smooth;
    check_end(curved ? "trimmed start, smooth" : "trimmed start, tangent", *made, *below, cut, curved);
    check_end(curved ? "trimmed end, smooth" : "trimmed end, tangent", *made, *above, edge_near(above->occt(), b), curved);
  }
}

void test_a_blocks_corner() {
  // Two edges of a block's top, round a corner: its top continued outward.
  g::Region region = g::rectangle_region(0, 0, 40, 30);
  region.name = "r{c1}";
  for (std::size_t i = 0; i < 4; ++i) {
    region.loops[0].segments[i].name = "c" + std::to_string(i + 1);
  }
  g::ExtrudeSpec extrusion;
  extrusion.feature = "F1";
  extrusion.regions = {region};
  extrusion.start = 0;
  extrusion.end = 10;
  const g::ShapePtr block = g::extrude(extrusion);
  const std::string top = g::face_name("F1", "end", "r{c1}");
  g::LoftSpec spec;
  spec.feature = "F2";
  spec.solid = false;
  std::vector<std::string> names;
  std::vector<g::PathCurve> pieces;
  for (int i = 0; i < 2; ++i) {
    const std::string name = g::make_edge_name(g::face_name("F1", "side", "c" + std::to_string(i + 1)), top);
    names.push_back(name);
    const std::vector<g::ModelCurve> curves = g::curves_of(*block, name);
    CHECK(curves.size() == 1);
    pieces.push_back({name, curves.front()});
  }
  const auto line = [](const std::string& name, gp_Pnt a, gp_Pnt b) {
    g::PathCurve piece;
    piece.name = name;
    piece.curve.kind = g::ModelCurveKind::Line;
    piece.curve.start = a;
    piece.curve.end = b;
    return piece;
  };
  spec.sections = {chain(pieces), chain({line("c1", gp_Pnt(0, -25, -8), gp_Pnt(65, -25, -8)),
                                         line("c2", gp_Pnt(65, -25, -8), gp_Pnt(65, 30, -8))})};
  spec.start.kind = Kind::Smooth;
  spec.start.body = block;
  spec.start.edges = names;
  // Each edge lies between the top and a side.
  CHECK(throws_with([&] { g::loft(spec); }, "lies between two faces"));
  spec.start.face = top;
  const g::ShapePtr made = g::loft(spec);
  CHECK(valid(*made));
  CHECK(made->face_count() == 2);
  for (const std::string& name : names) {
    const TopoDS_Edge at = TopoDS::Edge(block->edge(block->find_edges(name).front()));
    Measured result;
    const TopoDS_Face face = block->face(block->find_faces(top).front());
    measure(result, made->occt(), face, at);
    result.print("block's top");
    CHECK(result.gap <= 1.0e-3);
    CHECK(result.angle <= 0.05);
    CHECK(result.curvature <= 1.0);
  }
}

void test_a_crease_across_the_chain_is_refused() {
  // Two planes that meet at a crease running into the (straight) chain.
  const auto plate = [](gp_Pnt a, gp_Pnt b, gp_Pnt c, gp_Pnt d) {
    NCollection_Array2<gp_Pnt> p(1, 2, 1, 2);
    p(1, 1) = a;
    p(2, 1) = b;
    p(1, 2) = c;
    p(2, 2) = d;
    NCollection_Array1<double> k(1, 2);
    k(1) = 0;
    k(2) = 1;
    NCollection_Array1<int> m(1, 2);
    m(1) = m(2) = 2;
    return BRepBuilderAPI_MakeFace(new Geom_BSplineSurface(p, k, k, m, m, 1, 1), 1.0e-7).Face();
  };
  const g::ShapePtr one =
      sheet_of({plate(gp_Pnt(0, -20, 0), gp_Pnt(20, -20, 0), gp_Pnt(0, 0, 0), gp_Pnt(20, 0, 0))}, {"F1:a"});
  const g::ShapePtr two =
      sheet_of({plate(gp_Pnt(20, -20, 0), gp_Pnt(40, -20, 12), gp_Pnt(20, 0, 0), gp_Pnt(40, 0, 0))}, {"F2:b"});
  const g::ShapePtr both = g::stitch({one.get(), two.get()}, 1.0e-4);
  // The second is twisted: beside the crease it is flat, further on tilted;
  // with a tilt from the start they crease.
  const g::ShapePtr tilted =
      sheet_of({plate(gp_Pnt(20, -20, 8), gp_Pnt(40, -20, 8), gp_Pnt(20, 0, 0), gp_Pnt(40, 0, 0))}, {"F2:b"});
  std::vector<TopoDS_Face> faces{one->face(0), tilted->face(0)};
  const g::ShapePtr creased = g::stitch({one.get(), tilted.get()}, 1.0e-4);
  g::LoftSpec spec;
  spec.feature = "F3";
  spec.solid = false;
  spec.merge_tangent = true;
  const auto line = [](const std::string& name, gp_Pnt a, gp_Pnt b) {
    g::PathCurve piece;
    piece.name = name;
    piece.curve.kind = g::ModelCurveKind::Line;
    piece.curve.start = a;
    piece.curve.end = b;
    return piece;
  };
  spec.sections = {chain({line("a", gp_Pnt(0, 0, 0), gp_Pnt(20, 0, 0)), line("b", gp_Pnt(20, 0, 0), gp_Pnt(40, 0, 0))}),
                   chain({line("c", gp_Pnt(0, 30, 10), gp_Pnt(40, 30, 10))})};
  spec.start = end_at(Kind::Tangent, both, {gp_Pnt(10, 0, 0), gp_Pnt(30, 0, 0)});
  const g::ShapePtr made = g::loft(spec);
  check_end("a twisted plate beside", *made, *both, edge_near(both->occt(), gp_Pnt(30, 0, 0)), false);
  const std::vector<g::OpenBoundary> open = g::open_boundaries(*creased);
  CHECK(!open.empty());
  spec.start = end_at(Kind::Tangent, creased, {gp_Pnt(10, 0, 0), gp_Pnt(30, 0, 0)});
  bool refused = false;
  try {
    g::loft(spec);
  } catch (const std::exception& error) {
    refused = true;
    std::printf("  refused: %s\n", error.what());
    CHECK(std::string(error.what()).find("beside") != std::string::npos);
  }
  CHECK(refused);
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(loft_chain_ends) {
  mitcad::geometry::enable_input_checks(true);
  test::guarded("test_two_rims", test::test_two_rims);
  test::guarded("test_rims_of_many_places_and_sizes", test::test_rims_of_many_places_and_sizes);
  test::guarded("test_two_edges_of_waved_surfaces", test::test_two_edges_of_waved_surfaces);
  test::guarded("test_a_chain_along_two_faces_and_three_sections",
                test::test_a_chain_along_two_faces_and_three_sections);
  test::guarded("test_a_trimmed_face", test::test_a_trimmed_face);
  test::guarded("test_a_blocks_corner", test::test_a_blocks_corner);
  test::guarded("test_a_crease_across_the_chain_is_refused", test::test_a_crease_across_the_chain_is_refused);
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_loft_chain_ends: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
