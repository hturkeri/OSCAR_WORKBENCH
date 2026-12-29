// SPDX-License-Identifier: MIT
// Section Surface: its sections measured in the planes square to the
// spine, its guides against the surface, its borders against the faces it
// leaves.

#include <array>
#include <functional>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Section.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <GeomAPI_Interpolate.hxx>
#include <GeomAPI_ProjectPointOnCurve.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomLProp_SLProps.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_Plane.hxx>
#include <NCollection_HArray1.hxx>
#include <TopExp_Explorer.hxx>
#include <gp_Ax3.hxx>
#include <gp_Pln.hxx>

#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/section_surface.hpp"
#include "sheet_checks.hpp"

#include "bundled_test.hpp"

namespace test {
namespace {

using geo::BoundaryCurve;
using geo::SectionShape;

geo::ModelCurve line(const gp_Pnt& a, const gp_Pnt& b) {
  geo::ModelCurve curve;
  curve.start = a;
  curve.end = b;
  return curve;
}

// An arc about a vertical axis through `c`, from the angle `a` to `b`.
geo::ModelCurve arc(const gp_Pnt& c, double r, double a, double b) {
  geo::ModelCurve curve;
  curve.kind = geo::ModelCurveKind::Conic;
  curve.center = c;
  curve.normal = gp_Dir(0, 0, a < b ? 1 : -1);
  curve.x_axis = gp_Dir(1, 0, 0);
  curve.major = curve.minor = r;
  curve.first = a < b ? a : -a;
  curve.last = a < b ? b : -b;
  curve.closed = std::abs(std::abs(b - a) - 2 * kPi) < 1e-12;
  curve.start = gp_Pnt(c.X() + r * std::cos(a), c.Y() + r * std::sin(a), c.Z());
  curve.end = gp_Pnt(c.X() + r * std::cos(b), c.Y() + r * std::sin(b), c.Z());
  return curve;
}

geo::ModelCurve spline(const std::vector<gp_Pnt>& through) {
  auto points = new NCollection_HArray1<gp_Pnt>(1, static_cast<int>(through.size()));
  for (std::size_t i = 0; i < through.size(); ++i) {
    points->SetValue(static_cast<int>(i) + 1, through[i]);
  }
  GeomAPI_Interpolate fit(points, false, 1e-9);
  fit.Perform();
  const occ::handle<Geom_BSplineCurve> made = fit.Curve();
  geo::ModelCurve curve;
  curve.kind = geo::ModelCurveKind::BSpline;
  curve.degree = made->Degree();
  for (int i = 1; i <= made->NbPoles(); ++i) {
    curve.poles.push_back(made->Pole(i));
  }
  for (int i = 1; i <= made->NbKnots(); ++i) {
    for (int k = 0; k < made->Multiplicity(i); ++k) {
      curve.knots.push_back(made->Knot(i));
    }
  }
  return curve;
}

BoundaryCurve chain(const std::vector<geo::ModelCurve>& curves) {
  BoundaryCurve out;
  for (std::size_t i = 0; i < curves.size(); ++i) {
    out.curves.push_back({"c" + std::to_string(i + 1), curves[i]});
  }
  return out;
}

BoundaryCurve edge_at(const geo::Shape& body, const std::vector<gp_Pnt>& at) {
  BoundaryCurve out;
  out.kind = BoundaryCurve::Kind::Edges;
  out.edges.body = &body;
  out.edges.openings.push_back({0, {}, at});
  return out;
}

geo::SectionSpec spec(SectionShape shape, BoundaryCurve spine, BoundaryCurve start, BoundaryCurve end) {
  geo::SectionSpec out;
  out.feature = "F5";
  out.shape = shape;
  out.spine = std::move(spine);
  out.start = std::move(start);
  out.end = std::move(end);
  return out;
}

double distance(const geo::Shape& body, const gp_Pnt& p) {
  return BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(p).Vertex(), body.occt()).Value();
}

// The points of every face over its parameters.
void each_point(const geo::Shape& body, int steps, const std::function<void(const gp_Pnt&)>& visit) {
  for (int f = 0; f < body.face_count(); ++f) {
    const BRepAdaptor_Surface s(body.face(f));
    for (int i = 0; i <= steps; ++i) {
      for (int j = 0; j <= steps; ++j) {
        visit(s.Value(s.FirstUParameter() + (s.LastUParameter() - s.FirstUParameter()) * i / steps,
                      s.FirstVParameter() + (s.LastVParameter() - s.FirstVParameter()) * j / steps));
      }
    }
  }
}

double off_torus(const gp_Pnt& p, double big, double small) {
  return std::abs(std::hypot(std::hypot(p.X(), p.Y()) - big, p.Z()) - small);
}

// The body cut by a plane: points of the cut.
std::vector<gp_Pnt> cut(const geo::Shape& body, const gp_Pln& plane) {
  BRepAlgoAPI_Section section(body.occt(), plane, false);
  section.Approximation(false);
  section.Build();
  std::vector<gp_Pnt> points;
  for (TopExp_Explorer e(section.Shape(), TopAbs_EDGE); e.More(); e.Next()) {
    const BRepAdaptor_Curve curve(TopoDS::Edge(e.Current()));
    for (int i = 0; i <= 40; ++i) {
      points.push_back(curve.Value(curve.FirstParameter() + (curve.LastParameter() - curve.FirstParameter()) * i / 40));
    }
  }
  return points;
}

void test_arcs_round_a_circle_are_a_torus() {
  const double angles[] = {-0.4, 0.9, 2.2}; // on the tube of 8 round the circle of 40
  const auto guide = [&](int k, double a, double b) {
    return chain({arc(gp_Pnt(0, 0, 8 * std::sin(angles[k])), 40 + 8 * std::cos(angles[k]), a, b)});
  };
  // The guides run on past the spine; one runs the other way.
  geo::SectionSpec three =
      spec(SectionShape::Arc, chain({arc(gp_Pnt(), 40, 0.2, 2.0)}), guide(0, 0.0, 2.5), guide(2, 2.4, 0.1));
  three.middle = guide(1, 0.2, 2.0);
  const geo::ShapePtr torus = geo::section_surface(three);
  check_usable(torus, "arcs through three circles");
  CHECK(torus->face_names(0).front() == "F5:section" && torus->face_count() == 1 && free_edges(*torus) == 4);
  double worst = 0.0;
  each_point(*torus, 60, [&](const gp_Pnt& p) { worst = std::max(worst, off_torus(p, 40, 8)); });
  std::printf("  torus of three guides: %.2e mm off\n", worst);
  CHECK(worst < 1e-5);
  CHECK_NEAR_TOL(area(torus->occt()), 1.8 * 8 * (40 * 2.6 + 8 * (std::sin(2.2) - std::sin(-0.4))), 1e-6);
  // The same with the radius; the other side with flip.
  geo::SectionSpec radius = spec(SectionShape::Arc, three.spine, three.start, three.end);
  radius.radius = 8.0;
  double sides[2] = {0.0, 0.0};
  for (const bool flip : {false, true}) {
    radius.flip = flip;
    const geo::ShapePtr made = geo::section_surface(radius);
    CHECK(valid(*made));
    each_point(*made, 40, [&](const gp_Pnt& p) { sides[flip] = std::max(sides[flip], off_torus(p, 40, 8)); });
  }
  std::printf("  torus of a radius: %.2e mm off, flipped %.3g\n", std::min(sides[0], sides[1]), std::max(sides[0], sides[1]));
  CHECK(std::min(sides[0], sides[1]) < 1e-5 && std::max(sides[0], sides[1]) > 1.0);
  // All round.
  geo::SectionSpec whole = spec(SectionShape::Arc, chain({arc(gp_Pnt(), 40, 0.0, 2 * kPi)}), guide(0, 0, 2 * kPi),
                                guide(2, 0, 2 * kPi));
  whole.middle = guide(1, 0, 2 * kPi);
  const geo::ShapePtr ring = geo::section_surface(whole);
  check_usable(ring, "a whole ring");
  CHECK(ring->face_count() == 1 && free_edges(*ring) == 2);
  worst = 0.0;
  each_point(*ring, 60, [&](const gp_Pnt& p) { worst = std::max(worst, off_torus(p, 40, 8)); });
  CHECK(worst < 1e-5);
}

void test_conics_along_a_line() {
  const auto along = [](double y, double z) { return chain({line(gp_Pnt(-5, y, z), gp_Pnt(60, y, z))}); };
  const BoundaryCurve spine = chain({line(gp_Pnt(0, 0, 0), gp_Pnt(50, 0, 0))});
  geo::SectionSpec conic = spec(SectionShape::Conic, spine, along(-10, 0), along(10, 0));
  conic.apex = along(0, 10);
  // Rho of root 2 less 1 with a right angle at the apex: a circle.
  conic.rho = std::sqrt(2.0) - 1.0;
  const geo::ShapePtr round = geo::section_surface(conic);
  check_usable(round, "a circular conic");
  double worst = 0.0;
  each_point(*round, 50, [&](const gp_Pnt& p) {
    worst = std::max(worst, std::abs(std::hypot(p.Y(), p.Z() + 10) - std::sqrt(200.0)));
  });
  std::printf("  circular conic: %.2e mm off\n", worst);
  CHECK(worst < 1e-5);
  // A half: the parabola z = 5 - y^2 / 20.
  conic.rho = 0.5;
  worst = 0.0;
  each_point(*geo::section_surface(conic), 50, [&](const gp_Pnt& p) {
    worst = std::max(worst, std::abs(p.Z() - (5 - p.Y() * p.Y() / 20)));
  });
  CHECK(worst < 1e-6);
  // The same parabola by a point off its middle, and by its shoulder.
  conic.rho.reset();
  conic.shoulder = along(4, 5 - 16.0 / 20);
  worst = 0.0;
  each_point(*geo::section_surface(conic), 50, [&](const gp_Pnt& p) {
    worst = std::max(worst, std::abs(p.Z() - (5 - p.Y() * p.Y() / 20)));
  });
  std::printf("  parabola by its shoulder: %.2e mm off\n", worst);
  CHECK(worst < 1e-6);
  conic.apex.reset();
  conic.shoulder = along(0, 5);
  conic.rho = 0.5;
  worst = 0.0;
  each_point(*geo::section_surface(conic), 50, [&](const gp_Pnt& p) {
    worst = std::max(worst, std::abs(p.Z() - (5 - p.Y() * p.Y() / 20)));
  });
  CHECK(worst < 1e-6);
  // A sharp hyperbola still meets its accuracy.
  conic.shoulder.reset();
  conic.apex = along(0, 10);
  conic.rho = 0.95;
  const geo::ShapePtr sharp = geo::section_surface(conic);
  CHECK(valid(*sharp));
  CHECK(distance(*sharp, gp_Pnt(20, 0, 9.5)) < 1e-5);
}

void test_lines_make_a_cone() {
  geo::SectionSpec cone = spec(SectionShape::Line, chain({arc(gp_Pnt(), 30, 0.0, 2.5)}),
                               chain({arc(gp_Pnt(0, 0, 0), 30, 0.0, 2.5)}), chain({arc(gp_Pnt(0, 0, 20), 18, 0.0, 2.5)}));
  const geo::ShapePtr made = geo::section_surface(cone);
  check_usable(made, "a cone");
  double worst = 0.0;
  each_point(*made, 50, [&](const gp_Pnt& p) {
    worst = std::max(worst, std::abs(std::hypot(p.X(), p.Y()) - (30 - 0.6 * p.Z())));
  });
  std::printf("  cone of lines: %.2e mm off\n", worst);
  CHECK(worst < 1e-5);
}

// A freeform spine and guides: the sections cut from the body by planes.
void test_sections_along_a_freeform_spine() {
  const auto path = [](double y, double z, double wave) {
    std::vector<gp_Pnt> points;
    for (int i = 0; i <= 8; ++i) {
      const double x = -6 + 12.0 * i;
      points.emplace_back(x, y + 0.002 * x * x + wave * std::sin(i * 0.9), z + 4 * std::sin(x / 30) + wave * std::cos(i * 0.7));
    }
    return spline(points);
  };
  std::vector<gp_Pnt> points;
  for (int i = 0; i <= 6; ++i) {
    const double x = 12.0 * i;
    points.emplace_back(x, 0.002 * x * x, 4 * std::sin(x / 30));
  }
  const BoundaryCurve spine = chain({spline(points)});
  geo::SectionSpec arcs = spec(SectionShape::Arc, spine, chain({path(-10, 0, 0.5)}), chain({path(11, 1, 0.8)}));
  arcs.radius = 15.0;
  const auto make = [](const geo::ModelCurve& c) {
    NCollection_Array1<gp_Pnt> poles(1, static_cast<int>(c.poles.size()));
    for (std::size_t i = 0; i < c.poles.size(); ++i) {
      poles(static_cast<int>(i) + 1) = c.poles[i];
    }
    std::vector<double> knots;
    std::vector<int> times;
    for (const double k : c.knots) {
      if (!knots.empty() && knots.back() == k) {
        ++times.back();
      } else {
        knots.push_back(k);
        times.push_back(1);
      }
    }
    NCollection_Array1<double> at(1, static_cast<int>(knots.size()));
    NCollection_Array1<int> of(1, static_cast<int>(knots.size()));
    for (std::size_t i = 0; i < knots.size(); ++i) {
      at(static_cast<int>(i) + 1) = knots[i];
      of(static_cast<int>(i) + 1) = times[i];
    }
    return occ::handle<Geom_BSplineCurve>(new Geom_BSplineCurve(poles, at, of, c.degree));
  };
  const occ::handle<Geom_BSplineCurve> run = make(spine.curves.front().curve);
  const auto guides_on = [&](const geo::Shape& body, const std::vector<BoundaryCurve>& guides) {
    double worst = 0.0;
    for (const BoundaryCurve& guide : guides) {
      const occ::handle<Geom_BSplineCurve> c = make(guide.curves.front().curve);
      for (int i = 0; i <= 200; ++i) {
        const gp_Pnt p = c->Value(c->FirstParameter() + (c->LastParameter() - c->FirstParameter()) * i / 200.0);
        // Only between the spine's end planes.
        gp_Pnt a, b;
        gp_Vec ta, tb;
        run->D1(run->FirstParameter(), a, ta);
        run->D1(run->LastParameter(), b, tb);
        if (gp_Vec(a, p).Dot(ta) > 0 && gp_Vec(b, p).Dot(tb) < 0) {
          worst = std::max(worst, distance(body, p));
        }
      }
    }
    return worst;
  };
  const geo::ShapePtr made = geo::section_surface(arcs);
  check_usable(made, "arcs along a freeform spine");
  double radius = 0.0;
  int measured = 0;
  for (int i = 1; i < 12; ++i) {
    gp_Pnt p;
    gp_Vec t;
    run->D1(run->FirstParameter() + (run->LastParameter() - run->FirstParameter()) * (i + 0.3) / 12.7, p, t);
    const std::vector<gp_Pnt> section = cut(*made, gp_Pln(p, gp_Dir(t)));
    if (section.size() < 20) {
      continue;
    }
    // The circle through three of its points holds the others.
    const gp_Pnt a = section[2], b = section[section.size() / 2], c = section[section.size() - 3];
    const gp_Vec ab(a, b), ac(a, c), n = ab.Crossed(ac);
    const gp_Vec to = (n.Crossed(ab) * ac.SquareMagnitude() + ac.Crossed(n) * ab.SquareMagnitude()) / (2 * n.SquareMagnitude());
    const gp_Pnt centre = a.Translated(to);
    for (const gp_Pnt& q : section) {
      radius = std::max(radius, std::abs(q.Distance(centre) - 15.0));
      ++measured;
    }
  }
  const double on = guides_on(*made, {arcs.start, arcs.end});
  std::printf("  freeform arcs of 15 mm: %d points cut, %.2e mm off the radius, guides %.2e mm off\n", measured, radius, on);
  CHECK(measured > 400 && radius < 1e-3 && on < 1e-4);
  // Conics with an apex and a shoulder guide.
  geo::SectionSpec conics = spec(SectionShape::Conic, spine, arcs.start, arcs.end);
  conics.apex = chain({path(0, 14, 0.4)});
  conics.shoulder = chain({path(1, 6, 0.6)});
  const geo::ShapePtr shaped = geo::section_surface(conics);
  check_usable(shaped, "conics along a freeform spine");
  const double through = guides_on(*shaped, {conics.start, conics.end, *conics.shoulder});
  std::printf("  freeform conics: guides %.2e mm off\n", through);
  CHECK(through < 1e-4);
}

void test_a_spine_of_several_curves() {
  // A line, a quarter circle and a line, the guides beside it.
  const auto beside = [](double off, double z) {
    return chain({line(gp_Pnt(0, off, z), gp_Pnt(30, off, z)), arc(gp_Pnt(30, 25, z), 25 - off, -kPi / 2, 0),
                  line(gp_Pnt(55 - off, 25, z), gp_Pnt(55 - off, 50, z))});
  };
  geo::SectionSpec tube = spec(SectionShape::Arc, beside(0, 0), beside(-6, 0), beside(6, 0));
  tube.middle = beside(0, 6);
  const geo::ShapePtr made = geo::section_surface(tube);
  check_usable(made, "half a pipe round a bend");
  CHECK(made->face_count() == 3 && free_edges(*made) == 8);
  CHECK_NEAR_TOL(area(made->occt()), kPi * 6 * (30 + 25 + 25 * kPi / 2), 1e-6);
  double worst = 0.0;
  each_point(*made, 30, [&](const gp_Pnt& p) {
    const double r = p.X() < 30                ? std::hypot(p.Y(), p.Z())
                     : p.Y() > 25              ? std::hypot(p.X() - 55, p.Z())
                                               : off_torus(gp_Pnt(p.X() - 30, p.Y() - 25, p.Z()), 25, 0);
    worst = std::max(worst, std::abs(r - 6));
  });
  std::printf("  half a pipe round a bend: %.2e mm off\n", worst);
  CHECK(worst < 1e-5);
  // A guide with a corner splits the surface.
  geo::SectionSpec kinked = spec(SectionShape::Line, chain({line(gp_Pnt(), gp_Pnt(40, 0, 0))}),
                                 chain({line(gp_Pnt(0, -5, 0), gp_Pnt(18, -9, 0)), line(gp_Pnt(18, -9, 0), gp_Pnt(40, -5, 0))}),
                                 chain({line(gp_Pnt(0, 5, 0), gp_Pnt(40, 5, 4))}));
  const geo::ShapePtr split = geo::section_surface(kinked);
  check_usable(split, "a kinked band");
  std::printf("  kinked band: %d faces, %d free edges, start %.2e mm off\n", split->face_count(), free_edges(*split), distance(*split, gp_Pnt(18, -9, 0)));
  CHECK(split->face_count() == 2 && free_edges(*split) == 6);
}

void test_cubics_leave_faces_tangent() {
  // Two level plates 6 apart in height, 20 apart: z = 6 (3 v^2 - 2 v^3).
  const geo::ShapePtr low = sheet(new Geom_Plane(gp_Ax3()), 0, 50, -20, 0);
  const geo::ShapePtr high = sheet(new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 6), gp_Dir(0, 0, 1))), 0, 50, 20, 40);
  geo::SectionSpec step = spec(SectionShape::Cubic, chain({line(gp_Pnt(0, 0, 0), gp_Pnt(50, 0, 0))}),
                               edge_at(*low, {gp_Pnt(25, 0, 0)}), edge_at(*high, {gp_Pnt(25, 20, 6)}));
  const geo::ShapePtr s = geo::section_surface(step);
  check_usable(s, "a step");
  const double c = std::hypot(20.0, 6.0) / 3;
  double worst = 0.0;
  const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(s->face(0));
  for (int j = 0; j <= 50; ++j) {
    const double v = j / 50.0;
    const double y = 3 * (1 - v) * (1 - v) * v * c + 3 * (1 - v) * v * v * (20 - c) + 20 * v * v * v;
    worst = std::max(worst, surface->Value(13.0, v).Distance(gp_Pnt(13, y, 6 * (3 * v * v - 2 * v * v * v))));
  }
  std::printf("  step: %.2e mm off\n", worst);
  CHECK(worst < 1e-6);
  // Two freeform sheets, a spine between them.
  const geo::ShapePtr one = sheet(freeform(), 0, 3, 0, 0.8);
  const geo::ShapePtr two = sheet(freeform(), 0, 3, 1.4, 2.0);
  const occ::handle<Geom_BSplineSurface> wave = freeform();
  std::vector<gp_Pnt> points;
  for (int i = 0; i <= 5; ++i) {
    points.push_back(wave->Value(0.15 + 2.7 * i / 5, 1.1));
  }
  geo::SectionSpec bridge = spec(SectionShape::Cubic, chain({spline(points)}), edge_at(*one, {wave->Value(1.5, 0.8)}),
                                 edge_at(*two, {wave->Value(1.5, 1.4)}));
  const geo::ShapePtr made = geo::section_surface(bridge);
  check_usable(made, "a bridge between freeform sheets");
  const BRepAdaptor_Surface bridging(made->face(0));
  double angle = 0.0, gap = 0.0;
  for (const double v : {0.0, 1.0}) {
    const occ::handle<Geom_Surface> face = wave;
    for (int i = 0; i <= 300; ++i) {
      gp_Pnt p;
      gp_Vec du, dv;
      bridging.D1(bridging.FirstUParameter() + (bridging.LastUParameter() - bridging.FirstUParameter()) * i / 300.0, v, p, du, dv);
      GeomAPI_ProjectPointOnSurf foot(p, face, 1e-10);
      double a = 0, b = 0;
      foot.LowerDistanceParameters(a, b);
      gp_Pnt q;
      face->D0(a, v == 0.0 ? 0.8 : 1.4, q);
      GeomAPI_ProjectPointOnCurve border(p, wave->VIso(v == 0.0 ? 0.8 : 1.4));
      gap = std::max(gap, border.LowerDistance());
      GeomLProp_SLProps props(face, a, b, 1, 1e-9);
      const double turn = gp_Vec(props.Normal()).Angle(du.Crossed(dv)) * 180 / kPi;
      angle = std::max(angle, std::min(turn, 180 - turn));
    }
  }
  std::printf("  freeform bridge: border %.2e mm, normals %.2e deg\n", gap, angle);
  CHECK(gap < 1e-4 && angle < 0.01);
}

void test_section_surfaces_are_refused_in_words() {
  const auto along = [](double y, double z, double from = -5, double to = 60) {
    return chain({line(gp_Pnt(from, y, z), gp_Pnt(to, y, z))});
  };
  const BoundaryCurve spine = chain({line(gp_Pnt(0, 0, 0), gp_Pnt(50, 0, 0))});
  geo::SectionSpec s = spec(SectionShape::Line, spine, along(-10, 0), along(10, 0, -5, 40));
  CHECK(refused([&] { geo::section_surface(s); }, "the end guide ends before the spine does"));
  s.end = along(10, 0, 5, 60);
  CHECK(refused([&] { geo::section_surface(s); }, "at its start"));
  s.end = chain({line(gp_Pnt(-5, 10, 0), gp_Pnt(60, -30, 0))});
  s.start = chain({line(gp_Pnt(-5, -10, 0), gp_Pnt(60, 30, 0))});
  CHECK(refused([&] { geo::section_surface(s); }, "meet"));
  s.start = along(-10, 0);
  s.end = along(10, 0);
  s.shape = SectionShape::Arc;
  CHECK(refused([&] { geo::section_surface(s); }, "one of them"));
  s.radius = 9.0;
  CHECK(refused([&] { geo::section_surface(s); }, "it must be 10 mm or more"));
  s.radius.reset();
  s.middle = along(25, 0);
  CHECK(refused([&] { geo::section_surface(s); }, "in one line"));
  s.shape = SectionShape::Conic;
  s.apex = along(3, 0);
  s.rho = 0.4;
  CHECK(refused([&] { geo::section_surface(s); }, "no apex to bend to"));
  s.apex = along(0, 10);
  s.rho = 1.0;
  CHECK(refused([&] { geo::section_surface(s); }, "between 0 and 1"));
  s.rho.reset();
  s.shoulder = along(0, 12);
  CHECK(refused([&] { geo::section_surface(s); }, "outside the triangle"));
  s.shape = SectionShape::Cubic;
  CHECK(refused([&] { geo::section_surface(s); }, "edges of a body"));
  // The real reason, where the sections change too sharply.
  geo::SectionSpec sharp = spec(SectionShape::Arc, spine, along(-100, 0), chain({line(gp_Pnt(0, -80, 0), gp_Pnt(50, 100, 0))}));
  sharp.radius = 100.0;
  CHECK(refused([&] { geo::section_surface(sharp); }, "reaches the arcs' diameter"));
  geo::SectionSpec pointed = spec(SectionShape::Conic, spine, along(-10, 0), along(10, 0));
  pointed.apex = along(0, 10);
  pointed.rho = 0.99999;
  CHECK(refused([&] { geo::section_surface(pointed); }, "too near 1"));
  const BoundaryCurve turning = chain({spline({gp_Pnt(-5, 10, 0), gp_Pnt(15, 10, 0), gp_Pnt(28, 12, 0), gp_Pnt(24, 15, 0),
                                               gp_Pnt(35, 17, 0), gp_Pnt(60, 17, 0)})});
  CHECK(refused([&] { geo::section_surface(spec(SectionShape::Line, spine, along(-10, 0), turning)); },
                "turns back against the spine"));
  s.shape = SectionShape::Line;
  s.spine = chain({line(gp_Pnt(0, 0, 0), gp_Pnt(25, 0, 0)), line(gp_Pnt(25, 0, 0), gp_Pnt(50, 5, 0))});
  CHECK(refused([&] { geo::section_surface(s); }, "has a corner"));
  // Past the middle of the spine's bend.
  geo::SectionSpec bend = spec(SectionShape::Line, chain({arc(gp_Pnt(), 10, 0.0, 1.0)}),
                               chain({arc(gp_Pnt(), 14, 0.0, 1.0)}),
                               chain({line(gp_Pnt(-3, -3, 0), gp_Pnt(-3, 3, 0))}));
  bool failed = false;
  try {
    geo::section_surface(bend);
  } catch (const std::exception& error) {
    failed = std::string(error.what()).find("cross") != std::string::npos;
    std::printf("  past the bend's middle: %.140s\n", error.what());
  }
  CHECK(failed);
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(section_surface) {
  mitcad::geometry::enable_input_checks(true);
#define RUN(name) test::guarded(#name, test::name)
  RUN(test_arcs_round_a_circle_are_a_torus);
  RUN(test_conics_along_a_line);
  RUN(test_lines_make_a_cone);
  RUN(test_sections_along_a_freeform_spine);
  RUN(test_a_spine_of_several_curves);
  RUN(test_cubics_leave_faces_tangent);
  RUN(test_section_surfaces_are_refused_in_words);
#undef RUN
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_section_surface: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
