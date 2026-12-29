// SPDX-License-Identifier: MIT
// Ruled Surface with laws: the strip's lines measured against the chain,
// the face beside it and the law.

#include <optional>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <GCPnts_AbscissaPoint.hxx>
#include <GeomAPI_ProjectPointOnCurve.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomLProp_SLProps.hxx>
#include <Geom_BezierCurve.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_Plane.hxx>
#include <NCollection_Array1.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Ax3.hxx>
#include <gp_Circ.hxx>

#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/surface_offsets.hpp"
#include "sheet_checks.hpp"

#include "bundled_test.hpp"

namespace test {
namespace {

using geo::Law;
using geo::RuledMode;

geo::RuledSpec spec_at(const std::vector<gp_Pnt>& at, RuledMode mode) {
  geo::RuledSpec spec;
  spec.feature = "F5";
  spec.mode = mode;
  spec.openings.push_back({0, {}, at});
  return spec;
}

// The edges of the body in the order and direction of a chain, by hand.
struct Along {
  std::vector<TopoDS_Edge> edges;
  std::vector<bool> forward;
  std::vector<TopoDS_Face> faces;
  std::vector<double> lengths;
  double length = 0.0;

  void add(const geo::Shape& body, const gp_Pnt& from, const gp_Pnt& to) {
    for (TopExp_Explorer f(body.occt(), TopAbs_FACE); f.More(); f.Next()) {
      for (TopExp_Explorer e(f.Current(), TopAbs_EDGE); e.More(); e.Next()) {
        const BRepAdaptor_Curve curve(TopoDS::Edge(e.Current()));
        const gp_Pnt a = curve.Value(curve.FirstParameter());
        const gp_Pnt b = curve.Value(curve.LastParameter());
        const bool ahead = a.Distance(from) < 1e-6 && b.Distance(to) < 1e-6;
        if (ahead || (b.Distance(from) < 1e-6 && a.Distance(to) < 1e-6)) {
          edges.push_back(TopoDS::Edge(e.Current()));
          forward.push_back(ahead);
          faces.push_back(TopoDS::Face(f.Current()));
          lengths.push_back(GCPnts_AbscissaPoint::Length(curve, 1.0e-10));
          length += lengths.back();
          return;
        }
      }
    }
    CHECK(!"the edge");
  }
};

struct Off {
  double gap = 0.0;    // of the strip's near border from the chain
  double width = 0.0;  // of the far border, measured square to the chain, from the law
  double angle = 0.0;  // degrees, from the law's angle
  double range = 0.0;  // how much the width changes over the strip
  int lines = 0;
  int measured = 0; // of them, those with a plane square to the chain

  void print(const char* what) const {
    std::printf("  %s: %d of %d lines, near border %.2e mm, width %.2e mm, angle %.2e deg\n", what, measured, lines, gap, width,
                angle);
  }
};

// Every strip's straight lines: where each starts on the chain; and of its
// far end, in the plane square to the chain through it: how far it lies
// from the chain and at what angle from the face's normal (`angle`, by the
// share of the chain; none: not measured). Ends past an edge's end lie in
// no such plane and are left out, and those within `zone` mm of one.
Off measure(const geo::Shape& strips, const char* role, const Along& chain,
            const std::function<double(double)>& width, const std::function<double(double)>& angle = nullptr,
            double zone = 0.0) {
  Off off;
  double least = 1e9, most = 0.0;
  for (int f = 0; f < strips.face_count(); ++f) {
    if (strips.face_names(f).empty() || strips.face_names(f).front().rfind(std::string("F5:") + role + "(", 0) != 0) {
      continue;
    }
    const BRepAdaptor_Surface surface(strips.face(f));
    const double u1 = surface.FirstUParameter(), u2 = surface.LastUParameter();
    for (int i = 0; i <= 97; ++i) {
      const double u = u1 + (u2 - u1) * i / 97.0;
      const gp_Pnt near = surface.Value(u, surface.FirstVParameter());
      const gp_Pnt far = surface.Value(u, surface.LastVParameter());
      // The edge the line leaves.
      double gap = 1e9, start = 0.0, before = 0.0;
      std::size_t link = 0;
      for (std::size_t k = 0; k < chain.edges.size(); ++k) {
        double first = 0, last = 0;
        const occ::handle<Geom_Curve> line = BRep_Tool::Curve(chain.edges[k], first, last);
        const gp_Pnt middle = surface.Value(0.5 * (u1 + u2), surface.FirstVParameter());
        double here = std::min(line->Value(first).Distance(middle), line->Value(last).Distance(middle));
        GeomAPI_ProjectPointOnCurve project(middle, line, first, last);
        here = project.NbPoints() > 0 ? std::min(here, project.LowerDistance()) : here;
        if (here < gap) {
          gap = here, link = k, start = before;
        }
        before += chain.lengths[k];
      }
      const BRepAdaptor_Curve curve(chain.edges[link]);
      double first = 0, last = 0;
      const occ::handle<Geom_Curve> line = BRep_Tool::Curve(chain.edges[link], first, last);
      gap = std::min(line->Value(first).Distance(near), line->Value(last).Distance(near));
      GeomAPI_ProjectPointOnCurve leaves(near, line, first, last);
      off.gap = std::max(off.gap, leaves.NbPoints() > 0 ? std::min(gap, leaves.LowerDistance()) : gap);
      ++off.lines;
      // The plane square to it that holds the far end, nearest the line.
      double t = 0.0, away = 1e9;
      const GeomAPI_ProjectPointOnCurve square(far, line, first, last);
      for (int k = 1; k <= square.NbPoints(); ++k) {
        if (square.Point(k).Distance(near) < away) {
          away = square.Point(k).Distance(near);
          t = square.Parameter(k);
        }
      }
      if (away > 1e8) {
        continue;
      }
      const double from = GCPnts_AbscissaPoint::Length(curve, first, t, 1.0e-10);
      if (std::min(from, chain.lengths[link] - from) < zone) {
        continue;
      }
      const double share = (start + (chain.forward[link] ? from : chain.lengths[link] - from)) / chain.length;
      const gp_Pnt p = line->Value(t);
      const occ::handle<Geom_Surface> face = BRep_Tool::Surface(chain.faces[link]);
      GeomAPI_ProjectPointOnSurf foot(p, face, 1.0e-10);
      double a = 0, b = 0;
      foot.LowerDistanceParameters(a, b);
      GeomLProp_SLProps props(face, a, b, 1, 1e-9);
      gp_Vec normal(props.Normal());
      if (chain.faces[link].Orientation() == TopAbs_REVERSED) {
        normal.Reverse();
      }
      const gp_Vec wide(p, far);
      off.width = std::max(off.width, std::abs(wide.Magnitude() - width(share)));
      least = std::min(least, wide.Magnitude());
      most = std::max(most, wide.Magnitude());
      if (angle) {
        off.angle = std::max(off.angle, std::abs(wide.Angle(normal) * 180.0 / kPi - angle(share)));
      }
      ++off.measured;
    }
  }
  off.range = most - least;
  return off;
}

double smoothed(double x) { return x * x * (3 - 2 * x); }

void test_a_law_in_proportion_off_a_plane_is_a_trapezium() {
  const geo::ShapePtr flat = sheet(new Geom_Plane(gp_Ax3()), 0.0, 60.0, 0.0, 20.0);
  geo::RuledSpec spec = spec_at({gp_Pnt(30, 0, 0)}, RuledMode::Normal);
  spec.distance_law = Law{{{0.0, 5.0}, {1.0, 15.0}}, false};
  const geo::ShapePtr strip = geo::ruled_surface(*flat, spec);
  check_usable(strip, "a trapezium");
  CHECK(strip->face_count() == 1 && free_edges(*strip) == 4);
  CHECK_NEAR(area(strip->occt()), 600.0);
  // With the face on its left, the chain runs along +x.
  Along chain;
  chain.add(*flat, gp_Pnt(0, 0, 0), gp_Pnt(60, 0, 0));
  const Off off = measure(*strip, "ruled", chain, [](double s) { return 5 + 10 * s; }, [](double) { return 0.0; });
  off.print("trapezium");
  CHECK(off.gap < 1e-5 && off.width < 1e-5 && off.angle < 1e-4 && off.lines == 98);
  // The other way round.
  spec.reverse_laws = true;
  const Off back = measure(*geo::ruled_surface(*flat, spec), "ruled", chain, [](double s) { return 15 - 10 * s; });
  CHECK(back.width < 1e-5);
  // A reversed face: its normal turns, and with it its left.
  const geo::ShapePtr under = sheet({TopoDS::Face(flat->face(0).Reversed())});
  spec.reverse_laws = false;
  const Off below = measure(*geo::ruled_surface(*under, spec), "ruled", chain, [](double s) { return 15 - 10 * s; });
  CHECK(below.width < 1e-5);
}

void test_laws_round_a_cylinder() {
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  const geo::ShapePtr part = sheet(cylinder, 0.0, 2.0, 0.0, 30.0);
  const gp_Pnt a(20, 0, 30), b(20 * std::cos(2.0), 20 * std::sin(2.0), 30);
  geo::RuledSpec spec = spec_at({gp_Pnt(20 * std::cos(1.0), 20 * std::sin(1.0), 30)}, RuledMode::Angle);
  spec.distance_law = Law{{{0.0, 8.0}, {0.4, 12.0}, {1.0, 4.0}}, true};
  spec.angle_law = Law{{{0.0, 0.0}, {1.0, kPi / 2}}, false};
  const geo::ShapePtr strip = geo::ruled_surface(*part, spec);
  check_usable(strip, "a strip turned from the normal to the face's own direction");
  Along chain;
  // The upper edge with the face on the left runs against the cylinder's u.
  chain.add(*part, b, a);
  const Off off = measure(
      *strip, "ruled", chain,
      [](double s) { return s < 0.4 ? 8 + 4 * smoothed(s / 0.4) : 12 - 8 * smoothed((s - 0.4) / 0.6); },
      [](double s) { return 90.0 * s; });
  off.print("cylinder");
  CHECK(off.gap < 1e-5 && off.width < 1e-5 && off.angle < 1e-3 && off.range > 7.9);
  // Tangent: on the cylinder itself.
  spec.mode = RuledMode::Tangent;
  spec.angle_law.reset();
  spec.angle = 0.0;
  const geo::ShapePtr on = geo::ruled_surface(*part, spec);
  const BRepAdaptor_Surface surface(on->face(0));
  double worst = 0.0;
  for (int i = 0; i <= 200; ++i) {
    const double u = surface.FirstUParameter() + (surface.LastUParameter() - surface.FirstUParameter()) * i / 200.0;
    const gp_Pnt p = surface.Value(u, 0.7);
    worst = std::max(worst, std::abs(std::hypot(p.X(), p.Y()) - 20.0));
    CHECK(p.Z() > 30.0);
  }
  std::printf("  tangent strip: %.2e mm off the cylinder\n", worst);
  CHECK(worst < 1e-5);
}

void test_a_closed_chain_needs_equal_ends() {
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  const geo::ShapePtr tube = sheet(cylinder, 0.0, 2 * kPi, 0.0, 30.0);
  geo::RuledSpec spec = spec_at({}, RuledMode::Normal);
  spec.openings.front().at.clear();
  spec.distance_law = Law{{{0.0, 5.0}, {0.5, 9.0}, {1.0, 5.0}}, true};
  const geo::ShapePtr flange = geo::ruled_surface(*tube, spec);
  check_usable(flange, "a wavy flange");
  CHECK(flange->face_count() == 1 && free_edges(*flange) == 2);
  spec.distance_law->points.back().value = 6.0;
  CHECK(refused([&] { geo::ruled_surface(*tube, spec); }, "the chain is closed"));
}

void test_the_law_runs_on_over_the_joints_of_a_chain() {
  // Three sides of a plate, the strips in its plane, mitred.
  const geo::ShapePtr flat = sheet(new Geom_Plane(gp_Ax3()), 0.0, 60.0, 0.0, 30.0);
  geo::RuledSpec spec = spec_at({gp_Pnt(30, 0, 0), gp_Pnt(60, 15, 0), gp_Pnt(30, 30, 0)}, RuledMode::Tangent);
  spec.distance_law = Law{{{0.0, 3.0}, {1.0, 9.0}}, false};
  Along chain;
  chain.add(*flat, gp_Pnt(0, 0, 0), gp_Pnt(60, 0, 0));
  chain.add(*flat, gp_Pnt(60, 0, 0), gp_Pnt(60, 30, 0));
  chain.add(*flat, gp_Pnt(60, 30, 0), gp_Pnt(0, 30, 0));
  const geo::ShapePtr frame = geo::ruled_surface(*flat, spec);
  check_usable(frame, "a frame with mitred corners");
  CHECK(frame->face_count() == 3 && free_edges(*frame) == 8);
  const auto law = [](double s) { return 3 + 6 * s; };
  const Off off = measure(*frame, "ruled", chain, law, [](double) { return 90.0; });
  off.print("mitred frame");
  CHECK(off.gap < 1e-5 && off.width < 1e-5 && off.angle < 1e-3 && off.lines == 3 * 98);
  // Round corners: a quarter disk of the law's width at each corner.
  spec.corners = geo::RuledCorners::Round;
  const geo::ShapePtr round = geo::ruled_surface(*flat, spec);
  check_usable(round, "a frame with round corners");
  CHECK(round->face_count() == 5 && free_edges(*round) == 10);
  const double w1 = law(60.0 / 150.0), w2 = law(90.0 / 150.0);
  const double exact = 60 * (3 + w1) / 2 + 30 * (w1 + w2) / 2 + 60 * (w2 + 9) / 2 + kPi / 4 * (w1 * w1 + w2 * w2);
  CHECK_NEAR_TOL(area(round->occt()), exact, 1e-6);
  // Closed all round.
  spec.openings.front().at.clear();
  spec.corners = geo::RuledCorners::Mitre;
  spec.distance_law = Law{{{0.0, 4.0}, {0.5, 8.0}, {1.0, 4.0}}, true};
  const geo::ShapePtr all = geo::ruled_surface(*flat, spec);
  check_usable(all, "a closed frame");
  CHECK(all->face_count() == 4 && free_edges(*all) == 8);
}

void test_a_freeform_chain_on_both_sides() {
  const geo::ShapePtr wave = sheet(freeform(), 0.0, 3.0, 0.0, 2.0);
  const occ::handle<Geom_BSplineSurface> s = freeform();
  geo::RuledSpec spec = spec_at({s->Value(1.4, 0.0), s->Value(3.0, 1.0)}, RuledMode::Angle);
  spec.distance_law = Law{{{0.0, 4.0}, {0.3, 9.0}, {1.0, 6.0}}, false};
  spec.angle_law = Law{{{0.0, 0.2}, {1.0, 0.9}}, true};
  spec.both_sides = true;
  const geo::ShapePtr strips = geo::ruled_surface(*wave, spec);
  check_usable(strips, "strips on both sides of a freeform chain", 0.0);
  // Two edges, the first in two pieces where the law bends, twice.
  CHECK(strips->face_count() == 6);
  Along chain;
  chain.add(*wave, s->Value(0, 0), s->Value(3, 0));
  chain.add(*wave, s->Value(3, 0), s->Value(3, 2));
  const auto width = [](double x) { return x < 0.3 ? 4 + 5 * x / 0.3 : 9 - 3 * (x - 0.3) / 0.7; };
  const auto angle = [](double x) { return (0.2 + 0.7 * smoothed(x)) * 180.0 / kPi; };
  // At the corner the borders of the side it closes pass each other in
  // space: there the strips leave the laws within twice their width.
  const double at_corner = 2.05 * width(chain.lengths[0] / chain.length);
  const Off one = measure(*strips, "ruled", chain, width, angle, at_corner);
  one.print("freeform, one side");
  const Off other = measure(*strips, "opposite", chain, width, nullptr, at_corner);
  other.print("freeform, the other");
  CHECK(one.lines == 3 * 98 && other.lines == 3 * 98 && one.measured > 100 && other.measured > 100);
  CHECK(one.angle < 1e-2);
  CHECK(one.gap < 1e-4 && one.width < 1e-4 && other.gap < 1e-4 && other.width < 1e-4);
  // One edge alone.
  spec.openings.front().at.pop_back();
  spec.both_sides = false;
  Along lone;
  lone.add(*wave, s->Value(0, 0), s->Value(3, 0));
  const geo::ShapePtr single = geo::ruled_surface(*wave, spec);
  check_usable(single, "a freeform strip");
  const Off off = measure(*single, "ruled", lone, width, angle);
  off.print("freeform edge");
  CHECK(off.gap < 1e-4 && off.width < 1e-4 && off.angle < 1e-2);
}

void test_an_edge_between_two_faces() {
  const TopoDS_Shape box = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape();
  std::vector<geo::Shape::NamedFace> names;
  int i = 0;
  std::string top;
  for (TopExp_Explorer f(box, TopAbs_FACE); f.More(); f.Next(), ++i) {
    names.push_back({f.Current(), {"F2:side(c" + std::to_string(i + 1) + ")"}});
  }
  const geo::Shape body(box, names);
  std::string edge;
  for (int e = 0; e < body.edge_count(); ++e) {
    const BRepAdaptor_Curve curve(body.edge(e));
    if (curve.Value(0.5 * (curve.FirstParameter() + curve.LastParameter())).Distance(gp_Pnt(20, 0, 20)) < 1e-6) {
      edge = body.edge_name(e);
    }
  }
  geo::RuledSpec spec;
  spec.feature = "F5";
  spec.edges = {edge};
  spec.mode = RuledMode::Normal;
  spec.distance_law = Law{{{0.0, 5.0}, {1.0, 10.0}}, false};
  CHECK(refused([&] { geo::ruled_surface(body, spec); }, "lies between two faces"));
  spec.face = edge.substr(2, edge.find('|') - 2);
  const geo::ShapePtr strip = geo::ruled_surface(body, spec);
  check_usable(strip, "a strip off a solid's edge");
  CHECK_NEAR(area(strip->occt()), 40 * 7.5);
  CHECK(strip->face_names(0).front() == "F5:ruled(" + edge + ")");
}

void test_the_width_square_to_the_edge_holds_up_to_a_corner() {
  // A steep law round one corner of a square plate, outwards; the strip on
  // the other side is cut off by its neighbour.
  const geo::ShapePtr flat = sheet(new Geom_Plane(gp_Ax3()), 0.0, 100.0, 0.0, 100.0);
  geo::RuledSpec spec = spec_at({gp_Pnt(50, 0, 0), gp_Pnt(100, 50, 0)}, RuledMode::Tangent);
  spec.distance_law = Law{{{0.0, 5.0}, {1.0, 40.0}}, false};
  spec.both_sides = true;
  Along chain;
  chain.add(*flat, gp_Pnt(0, 0, 0), gp_Pnt(100, 0, 0));
  chain.add(*flat, gp_Pnt(100, 0, 0), gp_Pnt(100, 100, 0));
  const geo::ShapePtr strips = geo::ruled_surface(*flat, spec);
  check_usable(strips, "steep mitred strips", 0.0);
  const auto law = [](double s) { return 5 + 35 * s; };
  for (const char* role : {"ruled", "opposite"}) {
    const Off off = measure(*strips, role, chain, law, [](double) { return 90.0; });
    off.print(role);
    CHECK(off.measured > 150 && off.width < 1e-5 && off.angle < 1e-4);
  }
}

// A plate with two corners of 45 degrees `length` mm apart on its lower
// right, and strips off the three edges there.
geo::ShapePtr short_edge(double length, bool both_sides) {
  const double c = std::sqrt(0.5) * length;
  const gp_Pnt at[] = {{0, 0, 0}, {60, 0, 0}, {60 + c, c, 0}, {60 + c, c + 60, 0}, {0, c + 60, 0}};
  BRepBuilderAPI_MakeWire wire;
  for (int i = 0; i < 5; ++i) {
    wire.Add(BRepBuilderAPI_MakeEdge(at[i], at[(i + 1) % 5]).Edge());
  }
  const geo::ShapePtr plate = sheet({BRepBuilderAPI_MakeFace(gp_Pln(), wire.Wire()).Face()});
  geo::RuledSpec spec = spec_at({gp_Pnt(30, 0, 0), gp_Pnt(60 + c / 2, c / 2, 0), gp_Pnt(60 + c, c + 30, 0)}, RuledMode::Angle);
  spec.distance_law = Law{{{0.0, 5.0}, {1.0, 5.5}}, false};
  spec.angle_law = Law{{{0.0, 1.0}, {1.0, 1.2}}, false};
  spec.both_sides = both_sides;
  spec.flip = !both_sides;
  return geo::ruled_surface(*plate, spec);
}

void test_strips_on_a_short_edge_meet_at_both_corners() {
  // The strips inside the corners: what one corner leaves to the place
  // between two borders once was felt at the other (0.0076 mm open at 4 mm).
  for (const double length : {4.0, 5.0, 7.0, 9.0, 9.9, 20.0}) {
    for (const bool both : {false, true}) {
      const geo::ShapePtr strips = short_edge(length, both);
      CHECK(valid(*strips) && strips->face_count() == (both ? 6 : 3));
      std::printf("  short edge of %.1f mm, %s: %d free edges\n", length, both ? "both sides" : "inside", free_edges(*strips));
      CHECK(free_edges(*strips) == (both ? 10 : 8));
      CHECK(geo::open_boundary_edges(*strips).size() == 1);
    }
  }
}

// The three edges of a plate as in a box's top, at an angle of 1 rad.
geo::RuledSpec framed(double w1, double w2, bool both_sides) {
  geo::RuledSpec spec = spec_at({gp_Pnt(30, 0, 0), gp_Pnt(60, 15, 0), gp_Pnt(30, 30, 0)}, RuledMode::Angle);
  spec.distance_law = Law{{{0.0, w1}, {1.0, w2}}, false};
  spec.angle = 1.0;
  spec.both_sides = both_sides;
  return spec;
}

void test_mitred_strips_are_thickened_exactly_or_refused() {
  const geo::ShapePtr flat = sheet(new Geom_Plane(gp_Ax3()), 0.0, 60.0, 0.0, 30.0);
  for (const bool both : {false, true}) {
    const geo::ShapePtr strips = geo::ruled_surface(*flat, framed(5.0, 5.0, both));
    for (const double wall : {0.05, 0.3, 1.0}) {
      const geo::ShapePtr solid = geo::thicken("F9", *strips, wall, false);
      double loose = 0.0; // the kernel can call a solid valid whose edges are mm off
      for (TopExp_Explorer e(solid->occt(), TopAbs_EDGE); e.More(); e.Next()) {
        loose = std::max(loose, BRep_Tool::Tolerance(TopoDS::Edge(e.Current())));
      }
      const double skin = wall * area(strips->occt());
      std::printf("  %s, wall %.2f: volume %.3f of %.3f, edges within %.1e mm\n", both ? "both sides" : "one side", wall,
                  volume(solid->occt()), skin, loose);
      CHECK(valid(*solid) && loose < 1e-5);
      CHECK(std::abs(std::abs(volume(solid->occt())) - skin) < 0.01 * skin);
    }
  }
  // With an angle that changes, the two sides cannot run into each other
  // smoothly and keep it; one side alone can be thickened.
  geo::RuledSpec spec = framed(5.0, 5.0, true);
  spec.angle_law = Law{{{0.0, kPi / 18}, {1.0, 8 * kPi / 18}}, false};
  const geo::ShapePtr both = geo::ruled_surface(*flat, spec);
  CHECK(valid(*both));
  CHECK(refused([&] { geo::thicken("F9", *both, 0.3, false); }, "thicken them as surfaces of their own"));
  spec.both_sides = false;
  check_usable(geo::ruled_surface(*flat, spec), "one side with a changing angle", 0.3);
}

// A closed curve with a corner at the origin, about 90 degrees, on z = 0.
geo::ShapePtr drop() {
  NCollection_Array1<gp_Pnt> poles(1, 4);
  poles(1) = gp_Pnt(0, 0, 0), poles(2) = gp_Pnt(80, -80, 0), poles(3) = gp_Pnt(80, 80, 0), poles(4) = gp_Pnt(0, 0, 0);
  const TopoDS_Edge edge = BRepBuilderAPI_MakeEdge(new Geom_BezierCurve(poles)).Edge();
  return sheet({BRepBuilderAPI_MakeFace(gp_Pln(), BRepBuilderAPI_MakeWire(edge).Wire()).Face()});
}

void test_one_closed_edge_with_a_corner() {
  const geo::ShapePtr leaf = drop();
  geo::RuledSpec spec = spec_at({}, RuledMode::Tangent);
  spec.openings.front().at.clear();
  spec.distance_law = Law{{{0.0, 5.0}, {0.5, 8.0}, {1.0, 5.0}}, true};
  const geo::ShapePtr ring = geo::ruled_surface(*leaf, spec);
  check_usable(ring, "a mitred ring round a drop");
  std::printf("  drop: %d faces, %d free edges\n", ring->face_count(), free_edges(*ring));
  CHECK(geo::open_boundary_edges(*ring).size() == 2);
  spec.corners = geo::RuledCorners::Round;
  const geo::ShapePtr round = geo::ruled_surface(*leaf, spec);
  check_usable(round, "a round-cornered ring round a drop");
  CHECK(geo::open_boundary_edges(*round).size() == 2);
  // Without a law, as before laws.
  spec.distance_law.reset();
  spec.distance = 5.0;
  CHECK(geo::open_boundary_edges(*geo::ruled_surface(*leaf, spec)).size() == 1);
}

void test_a_closed_chain_reversed_starts_where_it_did() {
  // The peak of the law, at a tenth of the way round from the start.
  const geo::ShapePtr flat = sheet(new Geom_Plane(gp_Ax3()), 0.0, 60.0, 0.0, 30.0);
  geo::RuledSpec spec = spec_at({}, RuledMode::Normal);
  spec.openings.front().at.clear();
  spec.distance_law = Law{{{0.0, 3.0}, {0.1, 12.0}, {0.2, 3.0}, {1.0, 3.0}}, false};
  const auto peak = [&] {
    gp_Pnt top(0, 0, 0);
    const geo::ShapePtr strip = geo::ruled_surface(*flat, spec);
    for (TopExp_Explorer v(strip->occt(), TopAbs_VERTEX); v.More(); v.Next()) {
      const gp_Pnt p = BRep_Tool::Pnt(TopoDS::Vertex(v.Current()));
      top = std::abs(p.Z()) > std::abs(top.Z()) ? p : top;
    }
    // Round the plate from its corner at the origin.
    return top.Y() < 1e-6 ? top.X() : top.X() > 60 - 1e-6 ? 60 + top.Y() : top.Y() > 30 - 1e-6 ? 150 - top.X() : 180 - top.Y();
  };
  const double one = peak();
  spec.reverse_laws = true;
  const double other = peak();
  const double start = std::fmod(one - 18.0 + 180.0, 180.0);
  std::printf("  peak at %.4f, reversed %.4f, start %.4f\n", one, other, start);
  CHECK_NEAR(std::fmod(other + 18.0 - start + 180.0, 180.0), 0.0);
}

void test_directions_that_change_sides_are_told() {
  // The edge along an arc; the direction lies in the face's plane there.
  const geo::ShapePtr part = sheet(new Geom_CylindricalSurface(gp_Ax3(), 20.0), 0.0, 2.4, 0.0, 30.0);
  geo::RuledSpec spec = spec_at({gp_Pnt(20 * std::cos(1.2), 20 * std::sin(1.2), 0)}, RuledMode::Angle);
  spec.distance_law = Law{{{0.0, 5.0}, {1.0, 6.0}}, false};
  spec.angle = 0.3;
  spec.direction = gp_Dir(0, 0, 1);
  CHECK(refused([&] { geo::ruled_surface(*part, spec); }, "lies in the face's own plane"));
  spec.direction = gp_Dir(-std::sin(1.234), std::cos(1.234), 0.0);
  CHECK(refused([&] { geo::ruled_surface(*part, spec); }, "runs along an edge"));
  spec.mode = RuledMode::Direction;
  spec.angle = 0.0;
  CHECK(refused([&] { geo::ruled_surface(*part, spec); }, "runs along an edge"));
}

void test_laws_are_refused_in_words() {
  const geo::ShapePtr flat = sheet(new Geom_Plane(gp_Ax3()), 0.0, 60.0, 0.0, 20.0);
  geo::RuledSpec spec = spec_at({gp_Pnt(30, 0, 0)}, RuledMode::Normal);
  spec.distance_law = Law{{{0.0, 5.0}, {1.0, 0.0}}, false};
  CHECK(refused([&] { geo::ruled_surface(*flat, spec); }, "greater than zero"));
  spec.distance_law = Law{{{0.0, 5.0}}, false};
  CHECK(refused([&] { geo::ruled_surface(*flat, spec); }, "two positions"));
  spec.distance_law = Law{{{0.5, 5.0}, {0.2, 6.0}}, false};
  CHECK(refused([&] { geo::ruled_surface(*flat, spec); }, "must increase"));
  spec.distance_law = Law{{{0.0, 5.0}, {1.0, 6.0}}, false};
  spec.angle_law = Law{{{0.0, 0.0}, {1.0, 1.0}}, false};
  CHECK(refused([&] { geo::ruled_surface(*flat, spec); }, "angle mode"));
  // Into a round hole, past its middle.
  const TopoDS_Edge circle = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(), 10.0)).Edge();
  BRepBuilderAPI_MakeFace plate(gp_Pln(), -30, 30, -30, 30);
  plate.Add(TopoDS::Wire(BRepBuilderAPI_MakeWire(circle).Wire().Reversed()));
  const geo::ShapePtr holed = sheet({plate.Face()});
  geo::RuledSpec inward = spec_at({gp_Pnt(10, 0, 0)}, RuledMode::Tangent);
  for (int index = 0; index < 2; ++index) {
    inward.openings = {{index, {}, {gp_Pnt(10, 0, 0)}}};
    inward.distance_law = Law{{{0.0, 5.0}, {0.5, 9.0}, {1.0, 5.0}}, true};
    const geo::ShapePtr ring = geo::ruled_surface(*holed, inward);
    if (ring->face_names(0).empty() || free_edges(*ring) != 2) {
      continue; // the outer boundary
    }
    check_usable(ring, "a ring into a hole");
    inward.distance_law->points[1].value = 11.0;
    CHECK(refused([&] { geo::ruled_surface(*holed, inward); }, "fold over itself"));
    return;
  }
  CHECK(!"the hole");
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(law_extension) {
  mitcad::geometry::enable_input_checks(true);
#define RUN(name) test::guarded(#name, test::name)
  RUN(test_a_law_in_proportion_off_a_plane_is_a_trapezium);
  RUN(test_laws_round_a_cylinder);
  RUN(test_a_closed_chain_needs_equal_ends);
  RUN(test_the_law_runs_on_over_the_joints_of_a_chain);
  RUN(test_a_freeform_chain_on_both_sides);
  RUN(test_an_edge_between_two_faces);
  RUN(test_the_width_square_to_the_edge_holds_up_to_a_corner);
  RUN(test_strips_on_a_short_edge_meet_at_both_corners);
  RUN(test_mitred_strips_are_thickened_exactly_or_refused);
  RUN(test_one_closed_edge_with_a_corner);
  RUN(test_a_closed_chain_reversed_starts_where_it_did);
  RUN(test_directions_that_change_sides_are_told);
  RUN(test_laws_are_refused_in_words);
#undef RUN
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_law_extension: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
