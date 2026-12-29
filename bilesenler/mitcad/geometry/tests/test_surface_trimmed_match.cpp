// SPDX-License-Identifier: MIT
// Match and Fair Surface on trimmed faces, chosen edges, closed chains and
// parts of a chain, and G3 of Match and Blend Surface (mitcad#455).
//
// The borders are measured here by other means than the feature's own
// check: at places between and at no particular parameters of the edge, both
// surfaces are cut by the plane square to the edge, and the sections' slope,
// curvature and its change are taken from their slopes at places beside the
// edge.

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <ctime>
#include <functional>
#include <limits>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepLib.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GCE2d_MakeSegment.hxx>
#include <GeomAPI_PointsToBSplineSurface.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomAbs_Shape.hxx>
#include <Geom2d_BezierCurve.hxx>
#include <Geom2d_Circle.hxx>
#include <Geom2d_TrimmedCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_BezierSurface.hxx>
#include <Geom_ConicalSurface.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_Plane.hxx>
#include <Geom_SphericalSurface.hxx>
#include <Geom_ToroidalSurface.hxx>
#include <GeomConvert.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Ax22d.hxx>
#include <gp_Ax3.hxx>
#include <gp_Pnt.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>

#include "bundled_test.hpp"
#include "check.hpp"
#include "mitcad/geometry/edge_continuity.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/surface_fills.hpp"
#include "mitcad/geometry/surfaces.hpp"
#include "mitcad/geometry/user_error.hpp"

namespace test {
namespace {

namespace g = mitcad::geometry;
using g::Continuity;

constexpr double kDegree = kPi / 180.0;

// ---- Bodies ---------------------------------------------------------------

using Curve2d = occ::handle<Geom2d_Curve>;

Curve2d line2d(double u1, double v1, double u2, double v2) {
  return GCE2d_MakeSegment(gp_Pnt2d(u1, v1), gp_Pnt2d(u2, v2)).Value();
}

Curve2d circle2d(double u, double v, double r) {
  return new Geom2d_Circle(gp_Ax22d(gp_Pnt2d(u, v), gp_Dir2d(1, 0), gp_Dir2d(0, 1)), r);
}

TopoDS_Wire wire_on(const occ::handle<Geom_Surface>& surface, const std::vector<Curve2d>& curves) {
  BRepBuilderAPI_MakeWire wire;
  for (const Curve2d& curve : curves) {
    const TopoDS_Edge edge = BRepBuilderAPI_MakeEdge(curve, surface).Edge();
    BRepLib::BuildCurve3d(edge, 1.0e-6);
    BRepLib::SameParameter(edge, 1.0e-7);
    wire.Add(edge);
  }
  return wire.Wire();
}

// A surface body of one face of the surface within the loops of curves in
// its parameters (the first the outer one).
g::ShapePtr sheet(const std::string& name, const occ::handle<Geom_Surface>& surface,
                  const std::vector<std::vector<Curve2d>>& loops, bool reversed = false) {
  BRepBuilderAPI_MakeFace made(surface, wire_on(surface, loops.front()), true);
  for (std::size_t k = 1; k < loops.size(); ++k) {
    made.Add(TopoDS::Wire(wire_on(surface, loops[k]).Reversed()));
  }
  TopoDS_Face face = made.Face();
  if (!BRepCheck_Analyzer(face).IsValid()) {
    throw std::runtime_error("the test's own face is not valid: " + name);
  }
  if (reversed) {
    face.Reverse();
  }
  return std::make_shared<g::Shape>(face, std::vector<g::Shape::NamedFace>{{face, {name}}});
}

// The whole of a surface's box.
g::ShapePtr patch(const std::string& name, const occ::handle<Geom_Surface>& surface, double u1, double u2, double v1,
                  double v2) {
  const TopoDS_Face face = BRepBuilderAPI_MakeFace(surface, u1, u2, v1, v2, 1.0e-7).Face();
  return std::make_shared<g::Shape>(face, std::vector<g::Shape::NamedFace>{{face, {name}}});
}

std::vector<Curve2d> box2d(double u1, double u2, double v1, double v2) {
  return {line2d(u1, v1, u2, v1), line2d(u2, v1, u2, v2), line2d(u2, v2, u1, v2), line2d(u1, v2, u1, v1)};
}

// One smooth patch, z = f(x, y), of degree 6 x 6 over a box (the parameters
// from 0 to 1): analytic everywhere.
occ::handle<Geom_Surface> graph(double x1, double x2, double y1, double y2,
                                const std::function<double(double, double)>& f) {
  constexpr int kDegrees = 6;
  // Interpolated at equal places: the poles solve a small system each way.
  const auto solve = [](std::array<std::array<double, kDegrees + 1>, kDegrees + 1> values) {
    std::array<std::array<double, kDegrees + 1>, kDegrees + 1> a{};
    for (int i = 0; i <= kDegrees; ++i) {
      const double t = static_cast<double>(i) / kDegrees;
      double binomial = 1.0;
      for (int k = 0; k <= kDegrees; ++k) {
        a[static_cast<std::size_t>(i)][static_cast<std::size_t>(k)] =
            binomial * std::pow(t, k) * std::pow(1.0 - t, kDegrees - k);
        binomial = binomial * (kDegrees - k) / (k + 1);
      }
    }
    for (std::size_t c = 0; c <= kDegrees; ++c) { // Gauss, pivoted
      std::size_t best = c;
      for (std::size_t r = c + 1; r <= kDegrees; ++r) {
        best = std::abs(a[r][c]) > std::abs(a[best][c]) ? r : best;
      }
      std::swap(a[c], a[best]);
      std::swap(values[c], values[best]);
      for (std::size_t r = 0; r <= kDegrees; ++r) {
        if (r == c) {
          continue;
        }
        const double share = a[r][c] / a[c][c];
        for (std::size_t k = 0; k <= kDegrees; ++k) {
          a[r][k] -= share * a[c][k];
          values[r][k] -= share * values[c][k];
        }
      }
    }
    for (std::size_t c = 0; c <= kDegrees; ++c) {
      for (std::size_t k = 0; k <= kDegrees; ++k) {
        values[c][k] /= a[c][c];
      }
    }
    return values;
  };
  std::array<std::array<double, kDegrees + 1>, kDegrees + 1> z{};
  for (std::size_t i = 0; i <= kDegrees; ++i) {
    for (std::size_t j = 0; j <= kDegrees; ++j) {
      z[i][j] = f(x1 + (x2 - x1) * static_cast<double>(i) / kDegrees, y1 + (y2 - y1) * static_cast<double>(j) / kDegrees);
    }
  }
  const auto transposed = [](const std::array<std::array<double, kDegrees + 1>, kDegrees + 1>& m) {
    auto t = m;
    for (std::size_t i = 0; i <= kDegrees; ++i) {
      for (std::size_t j = 0; j <= kDegrees; ++j) {
        t[i][j] = m[j][i];
      }
    }
    return t;
  };
  z = transposed(solve(transposed(solve(z))));
  NCollection_Array2<gp_Pnt> poles(1, kDegrees + 1, 1, kDegrees + 1);
  for (int i = 0; i <= kDegrees; ++i) {
    for (int j = 0; j <= kDegrees; ++j) {
      poles(i + 1, j + 1) = gp_Pnt(x1 + (x2 - x1) * i / kDegrees, y1 + (y2 - y1) * j / kDegrees,
                                   z[static_cast<std::size_t>(i)][static_cast<std::size_t>(j)]);
    }
  }
  return new Geom_BezierSurface(poles);
}

double waves(double x, double y) { return 5.0 * std::sin(x / 17.0) * std::cos(y / 14.0) + 0.006 * x * x; }

// The body's free edge nearest the point.
int free_edge(const g::Shape& body, const gp_Pnt& near) {
  const TopoDS_Shape vertex = BRepBuilderAPI_MakeVertex(near).Shape();
  int best = -1;
  double least = std::numeric_limits<double>::infinity();
  for (const g::OpenBoundaryEdges& opening : g::open_boundary_edges(body)) {
    for (const int e : opening.edges) {
      const double off = BRepExtrema_DistShapeShape(vertex, body.edge(e)).Value();
      if (off < least) {
        least = off;
        best = e;
      }
    }
  }
  return best;
}

// The free edges of the body nearest the points, as a definition names
// them: the opening and a point on each.
std::vector<g::OpeningEdges> free_edges(const g::Shape& body, const std::vector<gp_Pnt>& near) {
  const std::vector<g::OpenBoundaryEdges> openings = g::open_boundary_edges(body);
  std::vector<g::OpeningEdges> chosen;
  for (const gp_Pnt& point : near) {
    const int edge = free_edge(body, point);
    for (std::size_t i = 0; i < openings.size(); ++i) {
      if (std::find(openings[i].edges.begin(), openings[i].edges.end(), edge) == openings[i].edges.end()) {
        continue;
      }
      const auto same = std::find_if(chosen.begin(), chosen.end(),
                                     [&](const g::OpeningEdges& o) { return o.index == static_cast<int>(i); });
      if (same == chosen.end()) {
        chosen.push_back({static_cast<int>(i), {}, {point}});
      } else {
        same->at.push_back(point);
      }
    }
  }
  return chosen;
}

g::EdgeChain chain(const g::ShapePtr& body, const std::vector<gp_Pnt>& near) {
  g::EdgeChain made;
  made.body = body.get();
  made.openings = free_edges(*body, near);
  return made;
}

g::MatchEdges moved(const g::ShapePtr& body, const std::vector<gp_Pnt>& near) {
  g::MatchEdges made;
  made.openings = free_edges(*body, near);
  return made;
}

double extent(const g::Shape& a, const g::Shape& b) {
  Bnd_Box box;
  BRepBndLib::Add(a.occt(), box, false);
  BRepBndLib::Add(b.occt(), box, false);
  return std::sqrt(box.SquareExtent());
}

// ---- Measuring ------------------------------------------------------------

struct Measured {
  double gap = 0.0;
  double angle = 0.0;     // degrees
  double curvature = 0.0; // the difference as a share of what is allowed
  double rate = 0.0;
  double back = 1.0;      // the least cosine between the ways on
};

// A surface's section by the plane through `origin` along `t` and `n`: the
// slope against t at the place x along it.
class Section {
public:
  Section(const BRepAdaptor_Surface& surface, const gp_Pnt& origin) : m_surface(surface), m_origin(origin) {
    const GeomAPI_ProjectPointOnSurf on(origin, BRep_Tool::Surface(surface.Face()));
    if (on.NbPoints() == 0) {
      throw std::runtime_error("the point does not project on the surface");
    }
    on.LowerDistanceParameters(m_u, m_v);
    m_off = on.LowerDistance();
  }
  double off() const { return m_off; }
  gp_Vec normal() const {
    gp_Pnt p;
    gp_Vec du, dv;
    m_surface.D1(m_u, m_v, p, du, dv);
    return du.Crossed(dv).Normalized();
  }
  double slope(const gp_Vec& t, const gp_Vec& n, double x) const {
    const gp_Vec b = n.Crossed(t);
    double u = m_u;
    double v = m_v;
    gp_Pnt p;
    gp_Vec du, dv;
    for (int i = 0; i < 25; ++i) {
      m_surface.D1(u, v, p, du, dv);
      const gp_Vec off(m_origin, p);
      const double ex = off.Dot(t) - x;
      const double eb = off.Dot(b);
      const double a11 = du.Dot(t), a12 = dv.Dot(t), a21 = du.Dot(b), a22 = dv.Dot(b);
      const double det = a11 * a22 - a12 * a21;
      u -= (ex * a22 - eb * a12) / det;
      v -= (a11 * eb - a21 * ex) / det;
      if (std::abs(ex) + std::abs(eb) < 1.0e-13) {
        break;
      }
    }
    m_surface.D1(u, v, p, du, dv);
    const gp_Vec m = du.Crossed(dv);
    return -m.Dot(t) / m.Dot(n);
  }

private:
  const BRepAdaptor_Surface& m_surface;
  gp_Pnt m_origin;
  double m_u = 0.0;
  double m_v = 0.0;
  double m_off = 0.0;
};

// The first and second derivative at 0 of a function from its values at 0,
// h, ... 7h (one side, seventh and sixth order).
std::pair<double, double> derivatives(const std::function<double(double)>& f, double h) {
  constexpr std::array<double, 8> kFirst{-1089.0, 2940.0, -4410.0, 4900.0, -3675.0, 1764.0, -490.0, 60.0};
  constexpr std::array<double, 8> kSecond{938.0, -4014.0, 7911.0, -9490.0, 7380.0, -3618.0, 1019.0, -126.0};
  double first = 0.0;
  double second = 0.0;
  for (std::size_t i = 0; i < kFirst.size(); ++i) {
    const double value = f(static_cast<double>(i) * h);
    first += kFirst[i] * value;
    second += kSecond[i] * value;
  }
  return {first / (420.0 * h), second / (180.0 * h * h)};
}

// The body's edge `e` against the edges `border` of `other`, at places from
// `from` to `to` of its parameters.
Measured across(const g::Shape& body, int e, const g::Shape& other, const std::vector<int>& border,
                double from = 0.0, double to = 1.0) {
  const BRepAdaptor_Curve edge(body.edge(e));
  const BRepAdaptor_Surface ours(body.face(body.edge_faces(e)[0]), false);
  const double size = extent(body, other);
  Measured worst;
  constexpr int kStations = 173;
  for (int i = 0; i <= kStations; ++i) {
    const double share = from + (to - from) * i / kStations;
    gp_Pnt p;
    gp_Vec along;
    edge.D1(edge.FirstParameter() + (edge.LastParameter() - edge.FirstParameter()) * share, p, along);
    const TopoDS_Shape vertex = BRepBuilderAPI_MakeVertex(p).Shape();
    double gap = std::numeric_limits<double>::infinity();
    int beside = -1;
    for (const int b : border) {
      const double off = BRepExtrema_DistShapeShape(vertex, other.edge(b)).Value();
      if (off < gap) {
        gap = off;
        beside = other.edge_faces(b)[0];
      }
    }
    worst.gap = std::max(worst.gap, gap);
    const BRepAdaptor_Surface theirs(other.face(beside), false);
    const Section a(ours, p);
    const Section b(theirs, p);
    const gp_Vec n = b.normal();
    worst.angle = std::max(worst.angle, std::asin(std::min(1.0, a.normal().Crossed(n).Magnitude())) / kDegree);
    along -= n * along.Dot(n);
    const gp_Vec t = along.Normalized().Crossed(n);
    // From our side and from the other (both the same way along t).
    const double h = 1.0e-4 * size;
    const auto [k1, r1] = derivatives([&](double x) { return a.slope(t, n, x); }, h);
    const auto [k2, r2] = derivatives([&](double x) { return b.slope(t, n, x); }, h);
    worst.curvature = std::max(worst.curvature, std::abs(k1 - k2) /
                                                    std::max(0.01 * std::max(std::abs(k1), std::abs(k2)), 1.0e-4 / size));
    worst.rate = std::max(worst.rate, std::abs(r1 - r2) / std::max(0.05 * std::max(std::abs(r1), std::abs(r2)),
                                                                   1.0e-3 / (size * size)));
  }
  return worst;
}

// Checks a border against the acceptance table and prints what it measured.
void check_border(const char* what, const Measured& m, Continuity continuity) {
  std::printf("%-44s gap %.1e mm  angle %.1e deg  curvature %.3f  rate %.3f (shares of the allowed)\n", what, m.gap,
              m.angle, m.curvature, m.rate);
  bool good = m.gap <= 1.0e-3;
  good = good && (continuity < Continuity::G1 || m.angle <= 0.05);
  good = good && (continuity < Continuity::G2 || m.curvature <= 1.0);
  good = good && (continuity < Continuity::G3 || m.rate <= 1.0);
  if (!good) {
    std::fprintf(stderr, "%s: the border misses its continuity\n", what);
    ++failures;
  }
}

// The farthest points of the first body's edge from the second's nearest
// free edge (an edge that stays).
double moved_by(const g::Shape& before, int e, const g::Shape& after) {
  const BRepAdaptor_Curve edge(before.edge(e));
  double worst = 0.0;
  const gp_Pnt middle = edge.Value(0.5 * (edge.FirstParameter() + edge.LastParameter()));
  const int same = free_edge(after, middle);
  for (int i = 0; i <= 57; ++i) {
    const gp_Pnt p = edge.Value(edge.FirstParameter() + (edge.LastParameter() - edge.FirstParameter()) * i / 57.0);
    worst = std::max(worst,
                     BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(p).Shape(), after.edge(same)).Value());
  }
  return worst;
}

const char* named(Continuity c) {
  constexpr std::array<const char*, 4> kNames{"G0", "G1", "G2", "G3"};
  return kNames[static_cast<std::size_t>(c)];
}

constexpr std::array<Continuity, 4> kEvery{Continuity::G0, Continuity::G1, Continuity::G2, Continuity::G3};

// Valid, sews to the target and takes a wall.
void check_usable(const g::Shape& made, const g::Shape& target, double wall) {
  CHECK(BRepCheck_Analyzer(made.occt()).IsValid());
  const g::ShapePtr sewn = g::stitch({&made, &target}, 2.0e-3);
  CHECK(sewn->face_count() == made.face_count() + target.face_count());
  std::size_t free = 0;
  for (const g::OpenBoundaryEdges& opening : g::open_boundary_edges(*sewn)) {
    free += opening.edges.size();
  }
  std::size_t apart = 0;
  for (const g::Shape* body : {&made, &target}) {
    for (const g::OpenBoundaryEdges& opening : g::open_boundary_edges(*body)) {
      apart += opening.edges.size();
    }
  }
  CHECK(free < apart); // sewn along the border
  if (wall > 0.0) {
    CHECK(BRepCheck_Analyzer(g::thicken("F9", made, wall, false)->occt()).IsValid());
  }
}

// ---- Match ----------------------------------------------------------------

// A flat face with a round hole, its slanted trim matched to a cylinder.
void test_a_flat_face_with_a_hole_meets_a_cylinder() {
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const g::ShapePtr face =
      sheet("F1:flat", plane,
            {{line2d(0, 0, 38, 0), line2d(38, 0, 42, 30), line2d(42, 30, 0, 30), line2d(0, 30, 0, 0)},
             {circle2d(18, 15, 5)}});
  // Radius 30 about a line along y below, from its top on: 1.5 over the
  // face and 3 away from it.
  const occ::handle<Geom_Surface> round =
      new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(44, 0, -28.5), gp_Dir(0, 1, 0), gp_Dir(0, 0, 1)), 30.0);
  const g::ShapePtr target = patch("F2:round", round, 0.05, 0.6, 0.0, 30.0);
  const double x = 44 + 30 * std::sin(0.05);
  const double z = -28.5 + 30 * std::cos(0.05);
  for (const Continuity c : kEvery) {
    const g::ShapePtr made = g::match_surface(*face, "", chain(target, {gp_Pnt(x, 15, z)}), c);
    CHECK(made->find_faces("F1:flat").size() == 1);
    const int border = free_edge(*made, gp_Pnt(x, 15, z));
    const Measured m = across(*made, border, *target, {free_edge(*target, gp_Pnt(x, 15, z))});
    check_border((std::string("flat face with a hole to a cylinder ") + named(c)).c_str(), m, c);
    // The side across stays; the hole's rim is still one closed edge.
    CHECK(moved_by(*face, free_edge(*face, gp_Pnt(0, 15, 0)), *made) <= 1.0e-3);
    CHECK(g::open_boundaries(*made).size() == 2);
    check_usable(*made, *target, 0.5);
  }
}

// A small and a large flat face to a sphere: the sizes of a watch and of a
// car body.
void test_small_and_large_faces_match_alike() {
  for (const double k : {0.05, 40.0}) {
    const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
    const g::ShapePtr face =
        sheet("F1:flat", plane, {box2d(0, 40 * k, 0, 30 * k), {circle2d(18 * k, 15 * k, 5 * k)}});
    const occ::handle<Geom_Surface> round =
        new Geom_SphericalSurface(gp_Ax3(gp_Pnt(42 * k, 15 * k, 61 * k), gp_Dir(1, 0, 0), gp_Dir(0, 0, -1)), 60.0 * k);
    const g::ShapePtr target = patch("F2:ball", round, -0.25, 0.25, 0.02, 0.4);
    const gp_Pnt rim = round->Value(0.0, 0.02);
    for (const Continuity c : {Continuity::G2, Continuity::G3}) {
      const g::ShapePtr made = g::match_surface(*face, "", chain(target, {rim}), c, moved(face, {gp_Pnt(40 * k, 15 * k, 0)}));
      check_border((std::string(k < 1 ? "a 2 mm face to a sphere " : "a 1.6 m face to a sphere ") + named(c)).c_str(),
                   across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}), c);
      CHECK(moved_by(*face, free_edge(*face, gp_Pnt(0, 15 * k, 0)), *made) <= 1.0e-3);
      CHECK(BRepCheck_Analyzer(made->occt()).IsValid());
    }
  }
}

// The rim of a hole matched to rims of round bodies: closed chains.
void test_a_holes_rim_meets_round_rims() {
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const g::ShapePtr face = sheet("F1:flat", plane, {box2d(-30, 30, -30, 30), {circle2d(0, 0, 10)}});
  struct Case {
    const char* name;
    occ::handle<Geom_Surface> surface;
    double v1, v2, v; // the part of it and its lower rim
  };
  // A dome, a funnel and a bell with a rim of radius 9 to 10 near the hole,
  // rising from it no steeper than 45 degrees.
  const std::vector<Case> cases{
      {"sphere", new Geom_SphericalSurface(gp_Ax3(gp_Pnt(0, 0, -11.0), gp_Dir(0, 0, 1)), 15.0), 0.9, 1.3, 0.9},
      {"cone", new Geom_ConicalSurface(gp_Ax3(gp_Pnt(0, 0, 1.0), gp_Dir(0, 0, 1)), -40 * kDegree, 9.5), 0, 8, 0},
      {"torus", new Geom_ToroidalSurface(gp_Ax3(gp_Pnt(0, 0, 9.0), gp_Dir(0, 0, 1)), 13.0, 8.0), -2.05, -1.8 + 0.0,
       -1.8}};
  for (const Case& one : cases) {
    const g::ShapePtr target = patch(std::string("F2:") + one.name, one.surface, 0, 2 * kPi, one.v1, one.v2);
    const gp_Pnt rim = one.surface->Value(1.0, one.v);
    const std::array<bool, 2> ways = {false, true};
    for (const Continuity c : kEvery) {
      for (const bool chosen : ways) {
        if (chosen && c != Continuity::G2) {
          continue;
        }
        const g::ShapePtr made = g::match_surface(*face, "", chain(target, {rim}), c,
                                                  chosen ? moved(face, {gp_Pnt(10, 0, 0)}) : g::MatchEdges());
        const Measured m = across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)});
        check_border((std::string("a hole's rim to a ") + one.name + " " + named(c)).c_str(), m, c);
        for (const gp_Pnt& side : {gp_Pnt(30, 0, 0), gp_Pnt(-30, 0, 0), gp_Pnt(0, 30, 0), gp_Pnt(0, -30, 0)}) {
          CHECK(moved_by(*face, free_edge(*face, side), *made) <= 1.0e-3);
        }
        check_usable(*made, *target, 0.3);
      }
    }
  }
}

// The end of a tube (a face that meets itself) to another round body.
void test_a_tubes_end_meets_a_torus() {
  const occ::handle<Geom_Surface> tube = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10.0);
  const g::ShapePtr face = patch("F1:tube", tube, 0, 2 * kPi, 0, 20);
  // A collar bending outwards above it, its seam turned by a third.
  const occ::handle<Geom_Surface> ring = new Geom_ToroidalSurface(
      gp_Ax3(gp_Pnt(0, 0, 22.0), gp_Dir(0, 0, 1), gp_Dir(std::cos(2.0), std::sin(2.0), 0)), 22.0, 11.5);
  const g::ShapePtr target = patch("F2:ring", ring, 0, 2 * kPi, kPi - 1.0, kPi - 0.05);
  const gp_Pnt rim = ring->Value(0.7, kPi - 0.05);
  for (const Continuity c : kEvery) {
    const g::ShapePtr made = g::match_surface(*face, "", chain(target, {rim}), c);
    const Measured m = across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)});
    check_border((std::string("a tube's end to a torus ") + named(c)).c_str(), m, c);
    CHECK(moved_by(*face, free_edge(*face, gp_Pnt(10, 0, 0)), *made) <= 1.0e-3);
    CHECK(g::open_boundaries(*made).size() == 2);
    check_usable(*made, *target, 0.3);
  }
}

// Two doubly curved faces, the border of two edges with a corner between
// them, the face with a hole and a rounded trim opposite.
void test_a_free_form_face_meets_another_along_two_edges() {
  const occ::handle<Geom_Surface> low = graph(-5, 65, -5, 45, waves);
  const occ::handle<Geom_Surface> high = graph(-5, 95, -5, 45, [](double x, double y) {
    return waves(x, y) + 0.8 + 0.01 * (x - 50) + 0.002 * (y - 20) * (y - 20) * 0.5;
  });
  const auto u = [](double x) { return (x + 5) / 70; };
  const auto w = [](double x) { return (x + 5) / 100; };
  const auto v = [](double y) { return (y + 5) / 50; };
  NCollection_Array1<gp_Pnt2d> bow(1, 4);
  bow(1) = gp_Pnt2d(u(0), v(40));
  bow(2) = gp_Pnt2d(u(5), v(28));
  bow(3) = gp_Pnt2d(u(5), v(12));
  bow(4) = gp_Pnt2d(u(0), v(0));
  const g::ShapePtr face =
      sheet("F1:low", low,
            {{line2d(u(0), v(0), u(46), v(0)), line2d(u(46), v(0), u(50), v(20)), line2d(u(50), v(20), u(48), v(40)),
              line2d(u(48), v(40), u(0), v(40)), new Geom2d_BezierCurve(bow)},
             {circle2d(u(24), v(18), 0.09)}});
  const g::ShapePtr target =
      sheet("F2:high", high,
            {{line2d(w(47), v(0), w(85), v(0)), line2d(w(85), v(0), w(85), v(40)), line2d(w(85), v(40), w(49), v(40)),
              line2d(w(49), v(40), w(51), v(20)), line2d(w(51), v(20), w(47), v(0))}});
  const gp_Pnt one = high->Value(w(49), v(10));
  const gp_Pnt two = high->Value(w(50), v(30));
  for (const Continuity c : kEvery) {
    const g::ShapePtr made =
        g::match_surface(*face, "F1:low", chain(target, {one, two}), c,
                         moved(face, {low->Value(u(48), v(10)), low->Value(u(49), v(30))}));
    const std::vector<int> border{free_edge(*target, one), free_edge(*target, two)};
    for (const gp_Pnt& place : {one, two}) {
      const Measured m = across(*made, free_edge(*made, place), *target, border);
      check_border((std::string("two free-form edges ") + named(c)).c_str(), m, c);
    }
    CHECK(moved_by(*face, free_edge(*face, low->Value(u(3.75), v(20))), *made) <= 1.0e-3);
    CHECK(made->edge_count() == face->edge_count());
    check_usable(*made, *target, 0.4);
  }
  // A part of the chain, from the other side (the face turned over).
  const g::ShapePtr turned =
      std::make_shared<g::Shape>(face->occt().Reversed(), std::vector<g::Shape::NamedFace>{{face->face(0).Reversed(), {"F1:low"}}});
  g::MatchEdges part = moved(turned, {low->Value(u(48), v(10)), low->Value(u(49), v(30))});
  part.range = std::array<double, 2>{0.6, 0.9};
  const g::ShapePtr made = g::match_surface(*turned, "", chain(target, {one, two}), Continuity::G1, part);
  CHECK(BRepCheck_Analyzer(made->occt()).IsValid());
  // The chain runs with y seen from above, so against it for the face
  // turned over: the shares count from y = 40.
  const std::vector<int> border{free_edge(*target, one), free_edge(*target, two)};
  const Measured there = across(*made, free_edge(*made, high->Value(w(49), v(8))), *target, border, 0.25, 0.75);
  check_border("a part of two free-form edges G1", there, Continuity::G1);
}

// A part of an edge; the rest returns to where it was.
void test_a_part_of_an_edge_is_matched() {
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const g::ShapePtr face = sheet("F1:flat", plane, {box2d(0, 40, 0, 60)});
  const occ::handle<Geom_Surface> round =
      new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(41, 0, 41), gp_Dir(0, 1, 0), gp_Dir(0, 0, -1)), 40.0);
  const g::ShapePtr target = patch("F2:round", round, -0.6, 0.0, 15.0, 45.0);
  const gp_Pnt rim(41, 30, 1);
  g::MatchEdges part = moved(face, {gp_Pnt(40, 30, 0)});
  part.range = std::array<double, 2>{0.25, 0.75};
  part.target_range = std::array<double, 2>{0.0, 1.0};
  for (const Continuity c : kEvery) {
    const g::ShapePtr made = g::match_surface(*face, "", chain(target, {rim}), c, part);
    const int border = free_edge(*made, rim);
    const Measured m = across(*made, border, *target, {free_edge(*target, rim)}, 0.2503, 0.7497);
    check_border((std::string("half of an edge ") + named(c)).c_str(), m, c);
    CHECK(moved_by(*face, free_edge(*face, gp_Pnt(0, 30, 0)), *made) <= 1.0e-3);
    // Back at its ends.
    const BRepAdaptor_Curve edge(made->edge(border));
    for (const gp_Pnt& corner : {gp_Pnt(40, 0, 0), gp_Pnt(40, 60, 0)}) {
      CHECK(std::min(edge.Value(edge.FirstParameter()).Distance(corner),
                     edge.Value(edge.LastParameter()).Distance(corner)) <= 1.0e-3);
    }
    CHECK(BRepCheck_Analyzer(made->occt()).IsValid());
  }
  part.range = std::array<double, 2>{0.7, 0.3};
  CHECK(throws_with([&] { g::match_surface(*face, "", chain(target, {rim}), Continuity::G1, part); },
                    "from a smaller to a larger share"));
}

// A face of a body of two: the edge between them stays, and the body stays
// whole.
void test_an_edge_shared_with_the_body_stays() {
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const occ::handle<Geom_Surface> wall = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0)));
  const g::ShapePtr flat = sheet("F1:flat", plane, {box2d(0, 40, 0, 30), {circle2d(15, 15, 4)}});
  const g::ShapePtr upright = patch("F1:wall", wall, 0, 30, 0, 20);
  const g::ShapePtr body = g::stitch({flat.get(), upright.get()}, 0.0);
  CHECK(body->face_count() == 2);
  const occ::handle<Geom_Surface> round =
      new Geom_SphericalSurface(gp_Ax3(gp_Pnt(42, 15, 61), gp_Dir(1, 0, 0), gp_Dir(0, 0, -1)), 60.0);
  const g::ShapePtr target = patch("F2:ball", round, -0.25, 0.25, 0.02, 0.4);
  const gp_Pnt rim = round->Value(0.0, 0.02);
  const g::ShapePtr made =
      g::match_surface(*body, "F1:flat", chain(target, {rim}), Continuity::G2, moved(body, {gp_Pnt(40, 15, 0)}));
  CHECK(made->face_count() == 2);
  CHECK(BRepCheck_Analyzer(made->occt()).IsValid());
  int shared = 0;
  for (int e = 0; e < made->edge_count(); ++e) {
    shared += made->edge_faces(e)[1] >= 0 ? 1 : 0;
  }
  CHECK(shared == 1);
  check_border("a face of two to a sphere G2",
               across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}), Continuity::G2);
  // The shared edge itself cannot move.
  g::MatchEdges joined;
  for (int e = 0; e < body->edge_count(); ++e) {
    if (body->edge_faces(e)[1] >= 0) {
      joined.edges = {body->edge_name(e)};
    }
  }
  CHECK(throws_with([&] { g::match_surface(*body, "F1:flat", chain(target, {rim}), Continuity::G0, joined); },
                    "joins another face of the body"));
}

void test_matches_that_cannot_be_are_refused() {
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const g::ShapePtr face = sheet("F1:flat", plane, {box2d(0, 40, 0, 30), {circle2d(20, 15, 5)}});
  const occ::handle<Geom_Surface> tube = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(20, 15, 1), gp_Dir(0, 0, 1)), 5.0);
  const g::ShapePtr target = patch("F2:tube", tube, 0, 2 * kPi, 0, 10);
  const gp_Pnt rim(25, 15, 1);
  // A closed chain with an open one, chosen edges apart, an edge of another
  // chain, a range of a closed chain.
  CHECK(throws_with([&] { g::match_surface(*face, "", chain(target, {rim}), Continuity::G0, moved(face, {gp_Pnt(40, 15, 0)})); },
                    "the face's edges are an open chain"));
  CHECK(throws_with([&] { g::match_surface(*face, "", chain(target, {rim}), Continuity::G0,
                                           moved(face, {gp_Pnt(40, 15, 0), gp_Pnt(0, 15, 0)})); },
                    "do not join into one chain"));
  CHECK(throws_with([&] { g::match_surface(*face, "", chain(target, {rim}), Continuity::G0,
                                           moved(face, {gp_Pnt(40, 15, 0), gp_Pnt(25, 15, 0)})); },
                    "not one chain"));
  g::MatchEdges part = moved(face, {gp_Pnt(25, 15, 0)});
  part.range = std::array<double, 2>{0.0, 0.5};
  CHECK(throws_with([&] { g::match_surface(*face, "", chain(target, {rim}), Continuity::G0, part); },
                    "a closed chain has no ends"));
  // Straight into a tube: the flat face turns up at a right angle, G1; a
  // cube's corner in the target has no tangent face to meet.
  const g::ShapePtr up = g::match_surface(*face, "", chain(target, {rim}), Continuity::G1);
  check_border("a hole's rim into a tube G1", across(*up, free_edge(*up, rim), *target, {free_edge(*target, rim)}),
               Continuity::G1);
  const occ::handle<Geom_Surface> front = new Geom_Plane(gp_Ax3(gp_Pnt(42, 0, 1), gp_Dir(0.5, 0, 1), gp_Dir(1, 0, -0.5)));
  const occ::handle<Geom_Surface> beside =
      new Geom_Plane(gp_Ax3(gp_Pnt(42, 15, 1), gp_Dir(-0.5, 0, 1), gp_Dir(1, 0, 0.5)));
  const g::ShapePtr a = patch("F3:a", front, 0, 10, 0, 15);
  const g::ShapePtr b = patch("F3:b", beside, 0, 10, 0, 15);
  const g::ShapePtr bent = g::stitch({a.get(), b.get()}, 0.0);
  try {
    g::match_surface(*face, "", chain(bent, {gp_Pnt(42, 7, 1), gp_Pnt(42, 22, 1)}), Continuity::G1);
    CHECK(!"a border whose faces turn at a corner was matched");
  } catch (const std::exception& error) {
    std::printf("%s\n", error.what()); // In words, the values in the detail.
    CHECK(std::string(error.what()).find("no smooth surface meets these edges tangent (G1)") != std::string::npos);
    CHECK(std::string(error.what()).find("worst gap") != std::string::npos);
  }
  // G3 where a face is only passed through or filled.
  g::PatchLoop loop;
  loop.continuity = Continuity::G3;
  const g::ShapePtr holed = sheet("F4:flat", plane, {box2d(0, 40, 0, 30), {circle2d(20, 15, 5)}});
  loop.opening = 0;
  CHECK(throws_with([&] { g::patch_loop("F5", *holed, loop); }, "G3"));
  g::BoundaryCurve ring;
  ring.kind = g::BoundaryCurve::Kind::Edges;
  ring.edges = chain(target, {rim});
  ring.continuity = Continuity::G3;
  CHECK(throws_with([&] { g::boundary_fill("F5", {ring}); }, "G3"));
}

// ---- Faces of splines, whole sides, joined bodies --------------------------

using Place = std::function<gp_Pnt(double, double)>;

// The bicubic (C2) spline through n x m places of the function over 0..1.
occ::handle<Geom_BSplineSurface> spline(const Place& f, int n, int m) {
  NCollection_Array2<gp_Pnt> points(1, n, 1, m);
  for (int i = 1; i <= n; ++i) {
    for (int j = 1; j <= m; ++j) {
      points(i, j) = f((i - 1.0) / (n - 1), (j - 1.0) / (m - 1));
    }
  }
  return GeomAPI_PointsToBSplineSurface(points, 3, 3, GeomAbs_C2, 1.0e-6).Surface();
}

g::ShapePtr whole(const std::string& name, const occ::handle<Geom_Surface>& surface) {
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  surface->Bounds(u1, u2, v1, v2);
  return patch(name, surface, u1, u2, v1, v2);
}

g::ShapePtr upright_cylinder() {
  return patch("F2:round", new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, -25), gp_Dir(0, 1, 0), gp_Dir(0, 0, 1)), 25.0),
               -1.2, 0.0, 0.0, 30.0);
}

gp_Pnt wavy(double u, double v) {
  return gp_Pnt(6 + 40 * u + 2 * v, 30 * v + 3 * u, 5 + 3 * std::sin(4 * u + 2 * v));
}

// Bends the other way along its border: the curvature across passes 0.
gp_Pnt turning(double u, double v) {
  return gp_Pnt(-40 + 40 * u + 3 * std::sin(3 * v), 30 * v, 4 * std::sin(2 * u + 1) + 3 * std::cos(3 * v) + 2 * u * v);
}

int joined(const g::Shape& body) {
  int count = 0;
  for (int e = 0; e < body.edge_count(); ++e) {
    count += body.edge_faces(e)[1] >= 0 ? 1 : 0;
  }
  return count;
}

// A whole side of an untrimmed face is measured like any other match.
void test_a_whole_side_meets_what_was_asked() {
  const Place ripple = [](double u, double v) {
    return gp_Pnt(-40 + 40 * u, 30 * v, 1.5 * std::sin(18 * v) * u + 3 * u * u);
  };
  const Place flat = [](double u, double v) { return gp_Pnt(5 + 40 * u, 30 * v, 2); };
  struct Case {
    const char* name;
    g::ShapePtr face;
    g::ShapePtr target;
    gp_Pnt rim;
    Continuity most;
  };
  const std::vector<Case> cases{
      {"flat to a cylinder", whole("F1:flat", spline(flat, 4, 4)), upright_cylinder(), gp_Pnt(0, 15, 0), Continuity::G2},
      {"free-form to free-form", whole("F1:free", spline(wavy, 9, 9)), whole("F2:free", spline(turning, 9, 9)),
       turning(1, 0.5), Continuity::G2},
      {"flat to ripples", whole("F1:flat", spline(flat, 5, 5)), whole("F2:ripples", spline(ripple, 7, 41)),
       ripple(1, 0.5), Continuity::G1}};
  for (const Case& one : cases) {
    for (const Continuity c : {Continuity::G0, Continuity::G1, Continuity::G2}) {
      if (c > one.most) {
        continue;
      }
      const g::ShapePtr made = g::match_surface(*one.face, "", chain(one.target, {one.rim}), c);
      check_border((std::string("whole side, ") + one.name + " " + named(c)).c_str(),
                   across(*made, free_edge(*made, one.rim), *one.target, {free_edge(*one.target, one.rim)}), c);
      check_usable(*made, *one.target, 0.0);
      CHECK(made->notes().empty());
    }
  }
  // What cannot be met: refused, but kept with a warning in words for a
  // design built before it was measured.
  const Case& ripples = cases.back();
  const g::EdgeChain rim = chain(ripples.target, {ripples.rim});
  CHECK(throws_with([&] { g::match_surface(*ripples.face, "", rim, Continuity::G2); }, "match surface: "));
  g::MatchEdges before;
  before.keep_unmet = true;
  const g::ShapePtr kept = g::match_surface(*ripples.face, "", rim, Continuity::G2, before);
  CHECK(BRepCheck_Analyzer(kept->occt()).IsValid());
  CHECK(kept->notes().size() == 1);
  if (kept->notes().size() == 1) {
    std::printf("%s\n", kept->notes().front().c_str());
    CHECK(kept->notes().front().find("the target") != std::string::npos);
    CHECK(kept->notes().front().find("F1") == std::string::npos);
  }
}

// A match never takes the faces of a body apart without a word.
void test_a_joined_body_stays_joined() {
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 3), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const g::ShapePtr face = patch("F1:face", plane, 6, 26, 0, 30);
  const g::ShapePtr behind = patch("F1:behind", plane, 26, 46, 0, 30);
  const g::ShapePtr beside = patch("F1:beside", plane, 6, 26, 30, 50);
  const g::ShapePtr target = upright_cylinder();
  const gp_Pnt rim(0, 15, 0);
  const g::ShapePtr two = g::stitch({face.get(), behind.get()}, 1.0e-3);
  const g::ShapePtr corner = g::stitch({face.get(), beside.get()}, 1.0e-3);
  CHECK(joined(*two) == 1 && joined(*corner) == 1);
  for (const Continuity c : {Continuity::G0, Continuity::G1, Continuity::G2}) {
    const g::ShapePtr made = g::match_surface(*two, "F1:face", chain(target, {rim}), c);
    CHECK(joined(*made) == 1);
    check_border((std::string("a face joined behind ") + named(c)).c_str(),
                 across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}), c);
    // The edge beside the side starts where the side has to leave.
    CHECK(throws_with([&] { g::match_surface(*corner, "F1:face", chain(target, {rim}), c); }, "keep its other edges"));
  }
  // The side nearest the target is the one that joins the faces.
  CHECK(throws_with([&] { g::match_surface(*two, "F1:behind", chain(target, {rim}), Continuity::G1); },
                    "joins another face of the body"));
  g::MatchEdges before;
  before.keep_unmet = true;
  const g::ShapePtr apart = g::match_surface(*corner, "F1:face", chain(target, {rim}), Continuity::G1, before);
  CHECK(apart->face_count() == 2);
  CHECK(apart->notes().size() == 1 && apart->notes().front().find("came apart") != std::string::npos);
}

// The same smooth face with other knots gives the same smooth match: no
// refusal for its knots, no swinging inside.
void test_a_faces_knots_hardly_matter() {
  const g::ShapePtr target = upright_cylinder();
  const gp_Pnt rim(0, 15, 0);
  struct Case {
    std::string name;
    occ::handle<Geom_BSplineSurface> surface;
    Continuity most;
  };
  std::vector<Case> cases;
  for (const int n : {4, 5, 6, 8, 12, 20}) {
    cases.push_back({"cubic of " + std::to_string(n), spline(wavy, n, n), Continuity::G3});
  }
  // A quadratic with C1 knots.
  NCollection_Array2<gp_Pnt> poles(1, 7, 1, 7);
  for (int i = 1; i <= 7; ++i) {
    for (int j = 1; j <= 7; ++j) {
      poles(i, j) = wavy((i - 1) / 6.0, (j - 1) / 6.0);
    }
  }
  NCollection_Array1<double> knots(1, 6);
  NCollection_Array1<int> times(1, 6);
  for (int k = 1; k <= 6; ++k) {
    knots(k) = (k - 1) / 5.0;
    times(k) = k == 1 || k == 6 ? 3 : 1;
  }
  cases.push_back({"C1 quadratic", new Geom_BSplineSurface(poles, knots, knots, times, times, 2, 2), Continuity::G2});
  for (const Case& one : cases) {
    const g::ShapePtr face = whole("F1:free", one.surface);
    for (const Continuity c : {Continuity::G1, Continuity::G2, Continuity::G3}) {
      if (c > one.most) {
        continue;
      }
      const g::ShapePtr made =
          g::match_surface(*face, "", chain(target, {rim}), c, moved(face, {one.surface->Value(0.0, 0.5)}));
      check_border((one.name + " to a cylinder " + named(c)).c_str(),
                   across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}), c);
      const BRepAdaptor_Surface surface(made->face(0));
      double border = 0.0;
      double inside = 0.0;
      for (int i = 0; i <= 40; ++i) {
        for (int j = 0; j <= 40; ++j) {
          const double off =
              surface.Value(i / 40.0, j / 40.0).Distance(one.surface->Value(i / 40.0, j / 40.0));
          (i == 0 ? border : inside) = std::max(i == 0 ? border : inside, off);
        }
      }
      std::printf("  border moved %.2f mm, inside at most %.2f mm\n", border, inside);
      CHECK(inside <= 1.3 * border);
    }
  }
}

// G3 between plain shapes, open and closed, and where the target's
// curvature passes through 0.
void test_plain_shapes_meet_g3() {
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 3), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const occ::handle<Geom_Surface> ball =
      new Geom_SphericalSurface(gp_Ax3(gp_Pnt(-30, 15, -10), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0)), 30.0);
  const g::ShapePtr flat = patch("F1:flat", plane, 6, 46, 0, 30);
  const g::ShapePtr free = whole("F1:free", spline(wavy, 9, 9));
  const g::ShapePtr zone = patch("F2:zone", ball, -0.4, 0.4, 0.3, 1.2);
  const g::ShapePtr turned = whole("F2:free", spline(turning, 9, 9));
  struct Case {
    const char* name;
    g::ShapePtr face;
    g::ShapePtr target;
    gp_Pnt rim;
    Continuity most;
  };
  for (const Case& one : std::vector<Case>{{"a plane to a sphere patch", flat, zone, ball->Value(0.0, 1.2), Continuity::G3},
                                           {"a free-form face to a sphere patch", free, zone, ball->Value(0.0, 1.2),
                                            Continuity::G3},
                                           {"a plane to a face that turns", flat, turned, turning(1, 0.5),
                                            Continuity::G2}}) {
    for (const Continuity c : {Continuity::G2, Continuity::G3}) {
      if (c > one.most) {
        continue;
      }
      const g::ShapePtr made = g::match_surface(*one.face, "", chain(one.target, {one.rim}), c);
      check_border((std::string(one.name) + " " + named(c)).c_str(),
                   across(*made, free_edge(*made, one.rim), *one.target, {free_edge(*one.target, one.rim)}), c);
      CHECK(made->infos().empty());
    }
  }
}

// The panel says from which end a part counts: 0 is where the edges start
// that have the face on their left, seen from its front.
void test_a_part_counts_from_the_end_it_says() {
  const occ::handle<Geom_Surface> up = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 3), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const g::ShapePtr face = patch("F1:flat", up, 6, 46, 0, 30);
  const g::ShapePtr target = upright_cylinder();
  // Seen from above, the side at x = 6 runs from y = 30 to y = 0.
  g::MatchEdges first = moved(face, {gp_Pnt(6, 15, 3)});
  first.range = std::array<double, 2>{0.0, 0.3};
  const g::ShapePtr made = g::match_surface(*face, "", chain(target, {gp_Pnt(0, 15, 0)}), Continuity::G1, first);
  const auto off = [&](const gp_Pnt& p) {
    return BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(p).Vertex(), made->occt()).Value();
  };
  CHECK(off(gp_Pnt(0, 30, 0)) < 1.0e-3 && off(gp_Pnt(0, 22, 0)) < 1.0e-3);
  CHECK(off(gp_Pnt(0, 1, 0)) > 1.0 && off(gp_Pnt(6, 0, 3)) < 1.0e-3);
}

// A cubic target's own curvature rate steps where its edge crosses its knots
// at a slant, and no smooth face can meet that: G2 there, and told.
void test_a_target_whose_rate_steps_is_told() {
  const Place slanted = [](double u, double v) {
    return gp_Pnt(48 + 30 * u + 2 * std::sin(2 * v), 3 + 27 * v, 4 + 2 * std::cos(3 * v) + 5 * u * u);
  };
  NCollection_Array2<gp_Pnt> points(1, 9, 1, 9);
  for (int i = 1; i <= 9; ++i) {
    for (int j = 1; j <= 9; ++j) {
      points(i, j) = slanted((i - 1) / 8.0, (j - 1) / 8.0);
    }
  }
  GeomAPI_PointsToBSplineSurface through;
  through.Interpolate(points);
  const g::ShapePtr target = whole("F2:free", through.Surface());
  const g::ShapePtr face = whole("F1:free", spline(wavy, 9, 9));
  const gp_Pnt rim = slanted(0, 0.5);
  const g::ShapePtr made =
      g::match_surface(*face, "", chain(target, {rim}), Continuity::G3, moved(face, {wavy(1, 0.5)}));
  check_border("a free-form face to a target whose rate steps, asked G3",
               across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}), Continuity::G2);
  CHECK(made->infos().size() == 1 && made->infos().front().find("jumps") != std::string::npos);
}

// A target of degree 5 along its edge, C4 everywhere, whose rate across waves
// along it (6 c(y), a wave each `period`): nothing jumps, so a match either
// meets the rate all along or is refused, and tells of no jumps.
void test_a_waving_rate_is_met_or_refused() {
  constexpr double kLong = 200.0;
  constexpr double kDeep = 40.0;
  for (const double period : {10.0, 6.0, 4.0}) {
    constexpr int kDegree5 = 5;
    const int n = std::min(400, static_cast<int>(12.0 * kLong / period) + 6);
    const int spans = n - kDegree5;
    NCollection_Array1<double> knots(1, spans + 1);
    NCollection_Array1<int> counts(1, spans + 1);
    std::vector<double> flat;
    for (int i = 0; i <= spans; ++i) {
      knots(i + 1) = static_cast<double>(i) / spans;
      counts(i + 1) = i == 0 || i == spans ? kDegree5 + 1 : 1;
      flat.insert(flat.end(), static_cast<std::size_t>(counts(i + 1)), knots(i + 1));
    }
    NCollection_Array2<gp_Pnt> poles(1, 4, 1, n);
    for (int j = 0; j < n; ++j) {
      double y = 0.0;
      for (int k = 1; k <= kDegree5; ++k) {
        y += kLong * flat[static_cast<std::size_t>(j + k)] / kDegree5;
      }
      // z = a x^2 + c(y) x^3 as a Bezier curve over x from -kDeep to 0.
      const double a = 0.002;
      const double c = 2.0e-5 * std::cos(2.0 * kPi * y / period);
      const double z = a * kDeep * kDeep - c * kDeep * kDeep * kDeep;
      const double slope = -2.0 * a * kDeep + 3.0 * c * kDeep * kDeep;
      poles(1, j + 1) = gp_Pnt(-kDeep, y, z);
      poles(2, j + 1) = gp_Pnt(-2.0 * kDeep / 3.0, y, z + slope * kDeep / 3.0);
      poles(3, j + 1) = gp_Pnt(-kDeep / 3.0, y, 0.0);
      poles(4, j + 1) = gp_Pnt(0.0, y, 0.0);
    }
    NCollection_Array1<double> ends(1, 2);
    ends(1) = 0.0;
    ends(2) = 1.0;
    NCollection_Array1<int> four(1, 2);
    four.Init(4);
    const g::ShapePtr target = whole("F2:waves", new Geom_BSplineSurface(poles, ends, knots, four, counts, 3, kDegree5));
    const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 2), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
    const g::ShapePtr flat_face = patch("F1:flat", plane, 5, 85, 0, kLong);
    const gp_Pnt rim(0, 0.4871 * kLong, 0);
    g::ShapePtr made;
    try {
      made = g::match_surface(*flat_face, "", chain(target, {rim}), Continuity::G3);
    } catch (const std::exception& e) {
      std::printf("a rate that waves each %.0f mm: %.120s\n", period, e.what());
      CHECK(period < 10.0 && std::string(e.what()).find("G3") != std::string::npos);
      continue;
    }
    check_border("a plane to a face whose rate waves G3",
                 across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}, 0.002, 0.998), Continuity::G3);
    CHECK(made->infos().empty());
  }
}

// A strip far longer than its edge moves only near it.
void test_a_long_strip_moves_near_its_edge() {
  const occ::handle<Geom_Surface> round =
      new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, -25), gp_Dir(0, 1, 0), gp_Dir(0, 0, 1)), 25.0);
  const g::ShapePtr target = patch("F2:round", round, -1.0, 0.0, 0.0, 30.0);
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 3), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const gp_Pnt rim(0, 15, 0);
  for (const double length : {400.0, 1200.0}) {
    const g::ShapePtr strip = patch("F1:strip", plane, 6, 6 + length, 0, 30);
    for (const Continuity c : {Continuity::G2, Continuity::G3}) {
      const g::ShapePtr made = g::match_surface(*strip, "", chain(target, {rim}), c);
      check_border((std::to_string(static_cast<int>(length)) + " mm strip to a cylinder " + named(c)).c_str(),
                   across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}), c);
      const gp_Pnt end(6 + length, 15, 3);
      CHECK(BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(end).Shape(), made->occt()).Value() < 1.0e-3);
      check_usable(*made, *target, 0.0);
    }
  }
}

// The hole's rim of trimmed faces of many control points: a sphere's zone met
// in little time.
void test_large_nets_are_matched() {
  const occ::handle<Geom_Surface> ball = new Geom_SphericalSurface(gp_Ax3(gp_Pnt(1, 0, -20), gp_Dir(0, 0, 1)), 25.0);
  const g::ShapePtr target = patch("F2:zone", ball, 0, 2 * kPi, 0.9, 1.3);
  const gp_Pnt rim = ball->Value(1.0, 0.9);
  const auto bent = [](double u, double v) {
    const double x = 80 * u - 40;
    const double y = 80 * v - 40;
    return gp_Pnt(x, y, 1.5 * std::sin(x / 9.0) * std::cos(y / 11.0));
  };
  struct Case {
    int net;
    Continuity continuity;
  };
  for (const Case& one : {Case{9, Continuity::G3}, Case{12, Continuity::G3}, Case{20, Continuity::G3},
                          Case{40, Continuity::G3}, Case{80, Continuity::G2}}) {
    const occ::handle<Geom_Surface> net = spline(bent, one.net, one.net);
    const g::ShapePtr face = sheet("F1:net", net, {box2d(0, 1, 0, 1), {circle2d(0.5, 0.5, 0.25)}});
    const std::clock_t start = std::clock();
    const g::ShapePtr made =
        g::match_surface(*face, "", chain(target, {rim}), one.continuity, moved(face, {net->Value(0.75, 0.5)}));
    const double took = static_cast<double>(std::clock() - start) / CLOCKS_PER_SEC;
    std::printf("net of %d: %.1f s\n", one.net, took);
    CHECK(took < 60.0); // 200 before for the net of 20
    check_border(("a net of " + std::to_string(one.net) + " to a sphere " + named(one.continuity)).c_str(),
                 across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}),
                 std::min(one.continuity, Continuity::G2));
    if (one.continuity != Continuity::G3) {
      continue;
    }
    // The sections above reach over the net's knots just inside the border,
    // where the rate may jump: here by the derivatives at the border.
    const g::ShapePtr both = g::stitch({made.get(), target.get()}, 0.001);
    g::ContinuityTolerances tolerances;
    tolerances.rate = 0.05;
    int borders = 0;
    for (int e = 0; e < both->edge_count(); ++e) {
      const auto beside = both->edge_faces(e);
      if (beside[0] >= 0 && beside[1] >= 0 && beside[0] != beside[1]) {
        const g::EdgeContinuity found = g::edge_continuity(*both, {e}, 501, tolerances).front();
        std::printf("  curvature rate %.3f of the larger (0.05 allowed)\n", found.rate_share);
        CHECK(found.rate_share <= 0.05);
        ++borders;
      }
    }
    CHECK(borders == 1);
  }
}

// A hole's rim onto a sphere's circle that lies off its middle, G3.
void test_a_rim_off_its_middle_meets_g3() {
  const occ::handle<Geom_Surface> plane = new Geom_Plane(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)));
  const occ::handle<Geom_Surface> ball = new Geom_SphericalSurface(gp_Ax3(gp_Pnt(1, 0, -20), gp_Dir(0, 0, 1)), 25.0);
  const g::ShapePtr face = sheet("F1:flat", plane, {box2d(-40, 40, -40, 40), {circle2d(0, 0, 20)}});
  const g::ShapePtr target = patch("F2:zone", ball, 0, 2 * kPi, 0.9, 1.3);
  const gp_Pnt rim = ball->Value(1.0, 0.9);
  const g::ShapePtr made = g::match_surface(*face, "", chain(target, {rim}), Continuity::G3);
  check_border("a rim off its middle to a sphere G3",
               across(*made, free_edge(*made, rim), *target, {free_edge(*target, rim)}), Continuity::G3);
  check_usable(*made, *target, 0.0);
}

// ---- Blend ----------------------------------------------------------------

void test_blends_are_g3() {
  const occ::handle<Geom_Surface> round =
      new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0), gp_Dir(0, 0, 1)), 20.0);
  const occ::handle<Geom_Surface> ball =
      new Geom_SphericalSurface(gp_Ax3(gp_Pnt(45, 15, 5), gp_Dir(1, 0, 0), gp_Dir(0, 0, 1)), 25.0);
  const occ::handle<Geom_Surface> ring =
      new Geom_ToroidalSurface(gp_Ax3(gp_Pnt(45, 15, 0), gp_Dir(0, 1, 0), gp_Dir(0, 0, 1)), 18.0, 9.0);
  const occ::handle<Geom_Surface> wavy = graph(30, 70, -5, 40, [](double x, double y) { return 12.0 + 0.5 * waves(x, y); });
  struct Case {
    const char* name;
    g::ShapePtr to;
    gp_Pnt rim;
  };
  const std::vector<Case> cases{
      {"sphere", patch("F2:ball", ball, -0.5, 0.5, -0.2, 0.6), ball->Value(0.0, -0.2)},
      {"torus", patch("F2:ring", ring, -0.3, 0.4, -0.7, 0.7), ring->Value(-0.3, 0.0)},
      {"free-form", patch("F2:wavy", wavy, 0.1, 0.9, 0.2, 0.8), wavy->Value(0.1, 0.5)}};
  const g::ShapePtr from = patch("F1:round", round, -0.8, 0.5, 0.0, 30.0);
  const gp_Pnt edge = round->Value(0.5, 15.0);
  for (const Case& one : cases) {
    g::BlendEnd a;
    a.chain = chain(from, {edge});
    a.continuity = Continuity::G3;
    g::BlendEnd b;
    b.chain = chain(one.to, {one.rim});
    for (const Continuity c : {Continuity::G3, Continuity::G1}) {
      b.continuity = c;
      const g::ShapePtr blend = g::blend_surface("F3", a, b);
      CHECK(blend->find_faces("F3:blend").size() == 1);
      CHECK(BRepCheck_Analyzer(blend->occt()).IsValid());
      check_border((std::string("blend from a cylinder G3 (to a ") + one.name + ")").c_str(),
                   across(*blend, free_edge(*blend, edge), *from, {free_edge(*from, edge)}), Continuity::G3);
      check_border((std::string("blend to a ") + one.name + " " + named(c)).c_str(),
                   across(*blend, free_edge(*blend, one.rim), *one.to, {free_edge(*one.to, one.rim)}), c);
      check_usable(*blend, *from, 0.3);
    }
  }
  // Round and closed: a cone's rim to a sphere's.
  const occ::handle<Geom_Surface> cone =
      new Geom_ConicalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 15 * kDegree, 12.0);
  const occ::handle<Geom_Surface> dome = new Geom_SphericalSurface(gp_Ax3(gp_Pnt(0, 0, 25), gp_Dir(0, 0, 1)), 14.0);
  const g::ShapePtr low = patch("F1:cone", cone, 0, 2 * kPi, 0, 10);
  const g::ShapePtr high = patch("F2:dome", dome, 0, 2 * kPi, 0.2, 1.2);
  g::BlendEnd a;
  a.chain = chain(low, {cone->Value(0.4, 10)});
  a.continuity = Continuity::G3;
  g::BlendEnd b;
  b.chain = chain(high, {dome->Value(0.4, 0.2)});
  b.continuity = Continuity::G3;
  const g::ShapePtr blend = g::blend_surface("F3", a, b);
  check_border("round blend from a cone G3",
               across(*blend, free_edge(*blend, cone->Value(0.4, 10)), *low, {free_edge(*low, cone->Value(0.4, 10))}),
               Continuity::G3);
  check_border("round blend to a sphere G3",
               across(*blend, free_edge(*blend, dome->Value(0.4, 0.2)), *high,
                      {free_edge(*high, dome->Value(0.4, 0.2))}),
               Continuity::G3);
  // The analysis tells G3 from G2 across the sewn edges, when asked.
  const g::ShapePtr sewn = g::stitch({low.get(), blend.get(), high.get()}, 1.0e-3);
  g::ContinuityTolerances tolerances;
  tolerances.rate = 0.05;
  int g3 = 0;
  int g2 = 0;
  for (const bool asked : {true, false}) {
    for (const g::EdgeContinuity& e : g::edge_continuity(*sewn, {}, 37, asked ? tolerances : g::ContinuityTolerances())) {
      if (e.sides == g::EdgeSides::Shared) {
        (e.reached == g::ContinuityClass::G3 ? g3 : g2) += asked || e.reached == g::ContinuityClass::G2 ? 1 : 100;
      }
    }
  }
  CHECK(g3 == 2);
  CHECK(g2 == 2);
  b.continuity = Continuity::G2;
  a.continuity = Continuity::G2;
  const g::ShapePtr plain = g::blend_surface("F3", a, b);
  const g::ShapePtr joined = g::stitch({low.get(), plain.get(), high.get()}, 1.0e-3);
  for (const g::EdgeContinuity& e : g::edge_continuity(*joined, {}, 37, tolerances)) {
    if (e.sides == g::EdgeSides::Shared) {
      CHECK(e.reached == g::ContinuityClass::G2);
      CHECK(e.rate_measured && e.rate_share > 0.05);
    }
  }
}

// ---- Fair -----------------------------------------------------------------

// The bending over the face: the mean of the curvatures' squares at places
// over it.
double bending(const g::Shape& body, double u1, double u2, double v1, double v2) {
  const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(body.face(0));
  double sum = 0.0;
  for (int i = 0; i <= 40; ++i) {
    for (int j = 0; j <= 40; ++j) {
      gp_Pnt p;
      gp_Vec du, dv, duu, dvv, duv;
      surface->D2(u1 + (u2 - u1) * i / 40, v1 + (v2 - v1) * j / 40, p, du, dv, duu, dvv, duv);
      const gp_Vec n = du.Crossed(dv).Normalized();
      const double e = du.Dot(du), f = du.Dot(dv), gg = dv.Dot(dv);
      const double l = duu.Dot(n), m = duv.Dot(n), k = dvv.Dot(n);
      const double det = e * gg - f * f;
      const double mean = 0.5 * (e * k - 2 * f * m + gg * l) / det;
      sum += 4 * mean * mean - 2 * (l * k - m * m) / det;
    }
  }
  return sum / (41.0 * 41.0);
}

void test_a_trimmed_face_is_faired() {
  // A wavy net of 16 x 16 poles with bumps of 0.3 mm, trimmed by a slanted
  // side and a hole.
  NCollection_Array2<gp_Pnt> poles(1, 16, 1, 16);
  for (int i = 1; i <= 16; ++i) {
    for (int j = 1; j <= 16; ++j) {
      const double x = 4.0 * (i - 1);
      const double y = 3.0 * (j - 1);
      poles(i, j) = gp_Pnt(x, y, waves(x, y) + 0.3 * std::sin(2.1 * i + 0.3 * j) * std::cos(1.7 * j));
    }
  }
  NCollection_Array1<double> knots(1, 14);
  NCollection_Array1<int> mults(1, 14);
  for (int k = 1; k <= 14; ++k) {
    knots(k) = (k - 1) / 13.0;
    mults(k) = k == 1 || k == 14 ? 4 : 1;
  }
  const occ::handle<Geom_Surface> bumps = new Geom_BSplineSurface(poles, knots, knots, mults, mults, 3, 3);
  const g::ShapePtr face = sheet("F1:bumps", bumps,
                                 {{line2d(0.03, 0.02, 0.9, 0.02), line2d(0.9, 0.02, 0.97, 0.96),
                                   line2d(0.97, 0.96, 0.03, 0.96), line2d(0.03, 0.96, 0.03, 0.02)},
                                  {circle2d(0.3, 0.3, 0.08)}});
  g::Fairing fairing;
  fairing.tolerance = 0.5;
  fairing.iterations = 40;
  for (const bool keep : {true, false}) {
    fairing.keep_edges = keep;
    const g::ShapePtr made = g::fair_surface(*face, {}, fairing);
    CHECK(made->find_faces("F1:bumps").size() == 1);
    CHECK(BRepCheck_Analyzer(made->occt()).IsValid());
    CHECK(BRepCheck_Analyzer(g::thicken("F9", *made, 0.4, false)->occt()).IsValid());
    double off = 0.0;
    double turn = 0.0;
    for (int e = 0; e < face->edge_count(); ++e) {
      off = std::max(off, moved_by(*face, e, *made));
      const BRepAdaptor_Curve edge(face->edge(e));
      const BRepAdaptor_Surface before(face->face(0), false);
      const BRepAdaptor_Surface after(made->face(0), false);
      for (int i = 0; i <= 71; ++i) {
        const gp_Pnt p = edge.Value(edge.FirstParameter() + (edge.LastParameter() - edge.FirstParameter()) * i / 71);
        turn = std::max(turn, Section(before, p).normal().Crossed(Section(after, p).normal()).Magnitude() / kDegree);
      }
    }
    const double was = bending(*face, 0.5, 0.85, 0.3, 0.8);
    const double now = bending(*made, 0.5, 0.85, 0.3, 0.8);
    std::printf("faired trimmed face: edges moved %.1e mm, turned %.1e deg, bending %.3e to %.3e 1/mm^2\n", off, turn,
                was, now);
    CHECK(off <= 1.0e-3);
    CHECK(turn <= 0.05);
    CHECK(now < 0.6 * was);
  }
  // A flat trimmed B-spline face has nothing to smooth: it stays.
  NCollection_Array2<gp_Pnt> even(1, 5, 1, 5);
  for (int i = 1; i <= 5; ++i) {
    for (int j = 1; j <= 5; ++j) {
      even(i, j) = gp_Pnt(10.0 * (i - 1), 10.0 * (j - 1), 0.0);
    }
  }
  const occ::handle<Geom_Surface> flat = new Geom_BezierSurface(even);
  const occ::handle<Geom_Surface> net = GeomConvert::SurfaceToBSplineSurface(flat);
  const g::ShapePtr level = sheet("F1:level", net, {box2d(0.1, 0.9, 0.1, 0.9), {circle2d(0.5, 0.5, 0.2)}});
  const g::ShapePtr same = g::fair_surface(*level, {}, fairing);
  Bnd_Box box;
  BRepBndLib::AddOptimal(same->occt(), box, false, false);
  double x1 = 0, y1 = 0, z1 = 0, x2 = 0, y2 = 0, z2 = 0;
  box.Get(x1, y1, z1, x2, y2, z2);
  CHECK(std::max(std::abs(z1), std::abs(z2)) < 1.0e-6);
  // Trims so close that every point holds an edge.
  std::vector<std::vector<Curve2d>> loops{box2d(0.02, 0.98, 0.02, 0.98)};
  for (int i = 0; i < 24; ++i) {
    for (int j = 0; j < 24; ++j) {
      loops.push_back({circle2d(0.04 + 0.04 * i, 0.04 + 0.04 * j, 0.012)});
    }
  }
  const g::ShapePtr sieve = sheet("F1:sieve", net, loops);
  CHECK(throws_with([&] { g::fair_surface(*sieve, {}, fairing); }, "leave no control points free"));
}

// Many steps on a face whose edges only stay in place do not bend it more.
void test_an_untrimmed_face_is_faired_no_worse() {
  const g::ShapePtr face = whole("F1:bumps", spline([](double u, double v) {
                                   return gp_Pnt(100 * u, 80 * v,
                                                 10 * std::sin(2 * u + v) + 0.3 * std::sin(37 * u) * std::cos(31 * v));
                                 }, 24, 24));
  const double was = bending(*face, 0.02, 0.98, 0.02, 0.98);
  for (const bool keep : {true, false}) {
    double few = 0.0;
    for (const int iterations : {10, 300, 2000000000}) {
      g::Fairing fairing;
      fairing.tolerance = 5.0;
      fairing.iterations = iterations;
      fairing.keep_edges = keep;
      const double now = bending(*g::fair_surface(*face, {}, fairing), 0.02, 0.98, 0.02, 0.98);
      std::printf("faired untrimmed face, %d steps%s: bending %.3e to %.3e 1/mm^2\n", iterations,
                  keep ? "" : ", edges free to turn", was, now);
      CHECK(now < 0.6 * was);
      few = iterations == 10 ? now : few;
      CHECK(now <= 1.05 * few);
    }
  }
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(surface_trimmed_match) {
  mitcad::geometry::enable_input_checks(true);
  test::guarded("flat_face_with_a_hole", test::test_a_flat_face_with_a_hole_meets_a_cylinder);
  test::guarded("sizes", test::test_small_and_large_faces_match_alike);
  test::guarded("holes_rim", test::test_a_holes_rim_meets_round_rims);
  test::guarded("tubes_end", test::test_a_tubes_end_meets_a_torus);
  test::guarded("free_form", test::test_a_free_form_face_meets_another_along_two_edges);
  test::guarded("part_of_an_edge", test::test_a_part_of_an_edge_is_matched);
  test::guarded("shared_edge", test::test_an_edge_shared_with_the_body_stays);
  test::guarded("refused", test::test_matches_that_cannot_be_are_refused);
  test::guarded("blends", test::test_blends_are_g3);
  test::guarded("faired", test::test_a_trimmed_face_is_faired);
  test::guarded("faired_whole", test::test_an_untrimmed_face_is_faired_no_worse);
  test::guarded("whole_side", test::test_a_whole_side_meets_what_was_asked);
  test::guarded("joined_body", test::test_a_joined_body_stays_joined);
  test::guarded("knots", test::test_a_faces_knots_hardly_matter);
  test::guarded("rim_off_middle", test::test_a_rim_off_its_middle_meets_g3);
  test::guarded("plain_shapes", test::test_plain_shapes_meet_g3);
  test::guarded("part_ends", test::test_a_part_counts_from_the_end_it_says);
  test::guarded("rate_steps", test::test_a_target_whose_rate_steps_is_told);
  test::guarded("waving_rate", test::test_a_waving_rate_is_met_or_refused);
  test::guarded("long_strips", test::test_a_long_strip_moves_near_its_edge);
  test::guarded("large_nets", test::test_large_nets_are_matched);
  // No operation changed its inputs.
  CHECK(mitcad::geometry::input_changes().empty());
  if (test::failures == 0) {
    std::puts("test_surface_trimmed_match: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
