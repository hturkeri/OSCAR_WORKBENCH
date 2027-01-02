// SPDX-License-Identifier: MIT
// Section curvature (section_curvature.hpp): planes cut through faces, the
// cut curves' points and curvatures on the exact surfaces.
#include "mitcad/geometry/section_curvature.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <memory>
#include <optional>
#include <stdexcept>
#include <utility>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Section.hxx>
#include <BRepBuilderAPI_Copy.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Extrema_ExtPC.hxx>
#include <Geom2d_Curve.hxx>
#include <NCollection_IndexedDataMap.hxx>
#include <NCollection_IndexedMap.hxx>
#include <NCollection_List.hxx>
#include <ShapeAnalysis_Surface.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Pln.hxx>
#include <gp_Pnt2d.hxx>

#include "meshed_faces.hpp"
#include "mitcad/geometry/cancel.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "surface_contact.hpp"

namespace mitcad::geometry {
namespace {

constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
constexpr double kPi = 3.14159265358979323846;
// The plane lies in the surface's tangent plane: no direction told.
constexpr double kGrazing = 1e-7;
// A curvature under this share of 1 / the faces' extent is straight.
constexpr double kStraight = 1e-4;
// A stretch that bends one way and stands off its chord by less than this
// (mm) is a ripple of the surface's fit, not a bend.
constexpr double kRipple = 1e-4;
constexpr int kFirstPoints = 24;

struct CutPoint {
  double t = 0.0;
  gp_Pnt point;
  gp_Vec tangent; // unit, as the parameter runs
  gp_Vec normal;  // unit, in the plane, out of the material
  double curvature = kNaN;
  bool on_face = false; // told by a face, not by the curve alone
};

// One edge of a cut on one face.
class CutEdge {
public:
  CutEdge(const TopoDS_Edge& edge, const TopoDS_Face& face, const CuttingPlane& plane)
      : m_edge(TopoDS::Edge(edge.Oriented(TopAbs_FORWARD))), m_curve(m_edge), m_plane(plane) {
    m_first = m_curve.FirstParameter();
    m_last = m_curve.LastParameter();
    if (face.IsNull()) {
      return;
    }
    m_surface = std::make_unique<BRepAdaptor_Surface>(face, false);
    TopLoc_Location location;
    const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(face, location);
    const bool turned = (face.Orientation() == TopAbs_REVERSED) != location.Transformation().IsNegative();
    m_sign = turned ? -1.0 : 1.0;
    double first = 0.0;
    double last = 0.0;
    m_on = BRep_Tool::CurveOnSurface(m_edge, face, first, last);
    if (m_on.IsNull()) {
      m_place = location;
      m_find = new ShapeAnalysis_Surface(surface);
    }
  }

  // Whether the plane cuts the face there, not only touches it.
  bool crosses() const {
    CutPoint out = at(0.5 * (m_first + m_last));
    return m_surface && out.on_face;
  }

  double first() const { return m_first; }
  double last() const { return m_last; }
  TopoDS_Vertex vertex(bool end) const {
    TopoDS_Vertex a;
    TopoDS_Vertex b;
    TopExp::Vertices(m_edge, a, b);
    return end ? b : a;
  }

  CutPoint at(double t) const {
    CutPoint out;
    out.t = t;
    gp_Vec d1;
    gp_Vec d2;
    m_curve.D2(t, out.point, d1, d2);
    if (m_surface && on_surface(t, d1, out)) {
      out.on_face = true;
      return out;
    }
    // The curve itself: a border the plane runs along.
    const double speed = d1.Magnitude();
    if (speed > 1e-12) {
      out.tangent = d1 / speed;
      const gp_Vec bend = (d2 - out.tangent * d2.Dot(out.tangent)) / (speed * speed);
      out.curvature = bend.Magnitude();
      out.normal = out.curvature > 1e-12 ? bend / -out.curvature
                                         : out.tangent.Crossed(gp_Vec(m_plane.normal));
    }
    return out;
  }

private:
  bool on_surface(double t, const gp_Vec& d1, CutPoint& out) const {
    gp_Pnt2d uv;
    if (!m_on.IsNull()) {
      uv = m_on->Value(t);
    } else {
      uv = m_find->ValueOfUV(out.point.Transformed(m_place.Transformation().Inverted()), 1e-7);
    }
    const gp_Vec n(m_plane.normal);
    const gp_Pnt start = out.point;
    // Onto the surface and the plane both, square to the curve.
    for (int round = 0; round < 12; ++round) {
      gp_Pnt q;
      gp_Vec du;
      gp_Vec dv;
      m_surface->D1(uv.X(), uv.Y(), q, du, dv);
      const double off = gp_Vec(m_plane.origin, q).Dot(n);
      const double along = gp_Vec(start, q).Dot(d1);
      const double a = du.Dot(n);
      const double b = dv.Dot(n);
      const double c = du.Dot(d1);
      const double d = dv.Dot(d1);
      const double det = a * d - b * c;
      if (!(std::abs(det) > 1e-14 * du.Magnitude() * dv.Magnitude() * d1.Magnitude())) {
        break;
      }
      const double su = (off * d - b * along) / det;
      const double sv = (a * along - off * c) / det;
      uv.SetCoord(uv.X() - su, uv.Y() - sv);
      if ((du * su + dv * sv).Magnitude() < 1e-13 * (1.0 + q.XYZ().Modulus())) {
        break;
      }
    }
    const detail::SurfacePoint point(*m_surface, uv.X(), uv.Y(), 2);
    if (!point.regular() || point.point().Distance(start) > 1e-2) {
      return false;
    }
    const gp_Vec outward = point.normal() * m_sign;
    gp_Vec tangent = n.Crossed(outward);
    const double sine = tangent.Magnitude();
    if (!(sine > kGrazing)) {
      return false;
    }
    tangent /= sine;
    if (tangent.Dot(d1) < 0.0) {
      tangent.Reverse();
    }
    out.point = point.point();
    out.tangent = tangent;
    out.normal = (outward - n * outward.Dot(n)) / sine;
    out.curvature = -m_sign * point.curvature(tangent, tangent) / sine;
    out.curvature = std::isfinite(out.curvature) ? out.curvature : kNaN;
    return true;
  }

  TopoDS_Edge m_edge;
  BRepAdaptor_Curve m_curve;
  CuttingPlane m_plane;
  std::unique_ptr<BRepAdaptor_Surface> m_surface;
  occ::handle<Geom2d_Curve> m_on;
  occ::handle<ShapeAnalysis_Surface> m_find;
  TopLoc_Location m_place;
  double m_sign = 1.0;
  double m_first = 0.0;
  double m_last = 0.0;
};

// The faces beside a cut edge that runs along an edge between them (the
// plane holds that edge): the material lies where they say, not the cut.
class FacesBeside {
public:
  explicit FacesBeside(const TopoDS_Shape& cut) { TopExp::MapShapesAndAncestors(cut, TopAbs_EDGE, TopAbs_FACE, m_faces); }

  // The cut edge on the first of them the plane cuts and not only touches;
  // null where there is none.
  std::unique_ptr<CutEdge> on(const TopoDS_Edge& edge, const CuttingPlane& plane) const {
    const BRepAdaptor_Curve curve(edge);
    const double first = curve.FirstParameter();
    const double last = curve.LastParameter();
    const std::array<gp_Pnt, 3> places{curve.Value(first + 0.25 * (last - first)), curve.Value(0.5 * (first + last)),
                                       curve.Value(first + 0.75 * (last - first))};
    for (int i = 1; i <= m_faces.Extent(); ++i) {
      const TopoDS_Edge& beside = TopoDS::Edge(m_faces.FindKey(i));
      if (BRep_Tool::Degenerated(beside) || !BRep_Tool::IsGeometric(beside)) {
        continue;
      }
      const BRepAdaptor_Curve along(beside);
      if (!std::all_of(places.begin(), places.end(), [&](const gp_Pnt& p) { return holds(along, p); })) {
        continue;
      }
      for (const TopoDS_Shape& face : m_faces(i)) {
        auto made = std::make_unique<CutEdge>(edge, TopoDS::Face(face), plane);
        if (made->crosses()) {
          return made;
        }
      }
    }
    return nullptr;
  }

private:
  static bool holds(const BRepAdaptor_Curve& curve, const gp_Pnt& p) {
    constexpr double kNear = 1e-5;
    const Extrema_ExtPC near(p, curve);
    if (near.IsDone()) {
      for (int i = 1; i <= near.NbExt(); ++i) {
        if (near.SquareDistance(i) < kNear * kNear) {
          return true;
        }
      }
    }
    return false;
  }

  NCollection_IndexedDataMap<TopoDS_Shape, NCollection_List<TopoDS_Shape>, TopTools_ShapeMapHasher> m_faces;
};

// The length of the curve between two of its points, from its directions
// there: exact on a line and an arc.
double arc_length(const CutPoint& a, const CutPoint& b) {
  const double chord = a.point.Distance(b.point);
  if (a.tangent.Magnitude() < 0.5 || b.tangent.Magnitude() < 0.5) {
    return chord;
  }
  const double half = 0.5 * a.tangent.Angle(b.tangent);
  return half > 1e-9 && half < 1.0 ? chord * half / std::sin(half) : chord;
}

// The edge's points: denser where the chord strays or the curvature does
// not run evenly.
std::vector<CutPoint> sampled(const CutEdge& edge, double deviation, double straight) {
  std::vector<CutPoint> out{edge.at(edge.first())};
  const auto split = [&](const auto& self, const CutPoint& a, const CutPoint& b, int depth) -> void {
    if (depth < 9) {
      const CutPoint m = edge.at(0.5 * (a.t + b.t));
      const double stray = m.point.Distance(gp_Pnt((a.point.XYZ() + b.point.XYZ()) * 0.5));
      const double uneven = std::abs(m.curvature - 0.5 * (a.curvature + b.curvature));
      const double size = std::max({std::abs(a.curvature), std::abs(b.curvature), std::abs(m.curvature), straight});
      if (stray > deviation || uneven > 0.02 * size) {
        self(self, a, m, depth + 1);
        self(self, m, b, depth + 1);
        return;
      }
    }
    out.push_back(b);
  };
  for (int i = 0; i < kFirstPoints; ++i) {
    const CutPoint a = out.back();
    split(split, a, edge.at(edge.first() + (edge.last() - edge.first()) * (i + 1) / kFirstPoints), 0);
  }
  return out;
}

struct Link {
  std::size_t edge = 0;
  bool back = false;
};

// A run of cut edges with its points in order.
class Chain {
public:
  Chain(const std::vector<std::unique_ptr<CutEdge>>& edges, std::vector<Link> links, bool closed, double extent)
      : m_edges(edges), m_links(std::move(links)), m_closed(closed), m_flat(1.0 / extent),
        m_straight(kStraight / extent) {}

  CutCurve curve(double deviation, const ContinuityTolerances& tolerances) const {
    CutCurve out;
    out.closed = m_closed;
    std::vector<std::vector<CutPoint>> runs;
    for (const Link& link : m_links) {
      runs.push_back(sampled(*m_edges[link.edge], deviation, m_straight));
      if (link.back) {
        std::reverse(runs.back().begin(), runs.back().end());
        for (CutPoint& p : runs.back()) {
          p.tangent.Reverse();
        }
      }
    }
    std::vector<ContinuityClass> before(runs.size(), ContinuityClass::None); // the joint before each run
    for (std::size_t r = 0; r < runs.size(); ++r) {
      if (r == 0 && !m_closed) {
        continue;
      }
      const CutPoint& a = runs[(r + runs.size() - 1) % runs.size()].back();
      const CutPoint& b = runs[r].front();
      out.joints.push_back(joint(a, b, tolerances));
      before[r] = out.joints.back().reached;
    }
    if (m_closed && out.joints.size() > 1) {
      // The joint where the curve starts comes last: in order along it.
      std::rotate(out.joints.begin(), out.joints.begin() + 1, out.joints.end());
    }
    for (std::size_t r = 0; r < runs.size(); ++r) {
      for (std::size_t i = 0; i < runs[r].size(); ++i) {
        const CutPoint& p = runs[r][i];
        if (i > 0) {
          const CutPoint& before_it = runs[r][i - 1];
          const CutPoint middle = m_edges[m_links[r].edge]->at(0.5 * (before_it.t + p.t));
          out.length += m_links[r].back ? arc_length(p, middle) + arc_length(middle, before_it)
                                        : arc_length(before_it, middle) + arc_length(middle, p);
        }
        // A joint's two points both stay where the curvature jumps there.
        out.points.push_back(p.point);
        out.normals.push_back(p.normal);
        out.curvatures.push_back(p.curvature);
      }
    }
    largest(runs, out);
    inflections(runs, before, out);
    return out;
  }

  double length() const {
    double sum = 0.0;
    for (const Link& link : m_links) {
      const CutEdge& e = *m_edges[link.edge];
      gp_Pnt last = e.at(e.first()).point;
      for (int i = 1; i <= 64; ++i) {
        const gp_Pnt p = e.at(e.first() + (e.last() - e.first()) * i / 64).point;
        sum += p.Distance(last);
        last = p;
      }
    }
    return sum;
  }

private:
  CutJoint joint(const CutPoint& a, const CutPoint& b, const ContinuityTolerances& tolerances) const {
    CutJoint out;
    out.at = b.point;
    out.gap = a.point.Distance(b.point);
    out.angle = a.tangent.Magnitude() > 0.5 && b.tangent.Magnitude() > 0.5 ? a.tangent.Angle(b.tangent) : kPi;
    // Beside each other the normals agree or the material changes sides.
    const double turned = a.normal.Dot(b.normal) < 0.0 ? -1.0 : 1.0;
    out.curvature = std::abs(a.curvature - turned * b.curvature);
    out.share = out.curvature / std::max({std::abs(a.curvature), std::abs(b.curvature), m_flat});
    if (out.angle > tolerances.angle || !std::isfinite(out.curvature)) {
      out.reached = ContinuityClass::G0;
      out.curvature = std::isfinite(out.curvature) ? out.curvature : 0.0;
      out.share = std::isfinite(out.share) ? out.share : 0.0;
    } else {
      out.reached = out.share > tolerances.curvature ? ContinuityClass::G1 : ContinuityClass::G2;
    }
    return out;
  }

  void largest(const std::vector<std::vector<CutPoint>>& runs, CutCurve& out) const {
    struct Seed {
      std::size_t run;
      std::size_t i;
      double size;
    };
    std::vector<Seed> seeds;
    for (std::size_t r = 0; r < runs.size(); ++r) {
      for (std::size_t i = 0; i < runs[r].size(); ++i) {
        const double size = std::abs(runs[r][i].curvature);
        if (std::isfinite(size) && !(i > 0 && std::abs(runs[r][i - 1].curvature) > size) &&
            !(i + 1 < runs[r].size() && std::abs(runs[r][i + 1].curvature) > size)) {
          seeds.push_back({r, i, size});
        }
      }
    }
    std::stable_sort(seeds.begin(), seeds.end(), [](const Seed& a, const Seed& b) { return a.size > b.size; });
    const auto take = [&out](const CutPoint& p) {
      if (std::isfinite(p.curvature) && (!out.measured || std::abs(p.curvature) > std::abs(out.largest))) {
        out.measured = true;
        out.largest = p.curvature;
        out.largest_at = p.point;
      }
    };
    for (std::size_t n = 0; n < std::min<std::size_t>(seeds.size(), 6); ++n) {
      const std::vector<CutPoint>& run = runs[seeds[n].run];
      const CutEdge& edge = *m_edges[m_links[seeds[n].run].edge];
      const std::size_t i = seeds[n].i;
      take(run[i]);
      double low = run[i > 0 ? i - 1 : i].t;
      double high = run[i + 1 < run.size() ? i + 1 : i].t;
      const auto size = [&edge](double t) {
        const double k = std::abs(edge.at(t).curvature);
        return std::isfinite(k) ? k : -1.0;
      };
      constexpr double kGolden = 0.6180339887498949;
      double a = high - kGolden * (high - low);
      double b = low + kGolden * (high - low);
      double at_a = size(a);
      double at_b = size(b);
      for (int round = 0; round < 40; ++round) {
        if (at_a > at_b) {
          high = b;
          b = a;
          at_b = at_a;
          a = high - kGolden * (high - low);
          at_a = size(a);
        } else {
          low = a;
          a = b;
          at_a = at_b;
          b = low + kGolden * (high - low);
          at_b = size(b);
        }
      }
      take(edge.at(0.5 * (low + high)));
    }
  }

  void inflections(const std::vector<std::vector<CutPoint>>& runs, const std::vector<ContinuityClass>& before,
                   CutCurve& out) const {
    struct Mark {
      std::size_t run;
      std::size_t i;
    };
    const std::vector<std::vector<int>> bends = bends_of(runs, before);
    std::optional<Mark> last; // the last point that bends, on this side of any corner
    const auto pass = [&](std::size_t r, bool count) {
      if (before[r] == ContinuityClass::G0 || before[r] == ContinuityClass::None) {
        last.reset();
      }
      for (std::size_t i = 0; i < runs[r].size(); ++i) {
        const int now = bends[r][i];
        if (now == 0) {
          continue;
        }
        if (last && count && bends[last->run][last->i] != now) {
          out.inflections.push_back(turning(runs, last->run, last->i, r, i));
        }
        last = Mark{r, i};
      }
    };
    if (m_closed) {
      // Once round first, so that the start is judged by what lies before it.
      for (std::size_t r = 0; r < runs.size(); ++r) {
        pass(r, false);
      }
    }
    for (std::size_t r = 0; r < runs.size(); ++r) {
      pass(r, true);
    }
  }

  // Which way the curve bends at each point: 1 bulging, -1 hollow, 0
  // straight or in a ripple (kRipple).
  std::vector<std::vector<int>> bends_of(const std::vector<std::vector<CutPoint>>& runs,
                                         const std::vector<ContinuityClass>& before) const {
    // A stretch that bends one way: the angle it turns by and its length.
    struct Stretch {
      int way = 0;
      double turn = 0.0;
      double length = 0.0;
    };
    const auto corner = [&before](std::size_t r) {
      return before[r] == ContinuityClass::G0 || before[r] == ContinuityClass::None;
    };
    std::vector<Stretch> stretches;
    std::vector<std::vector<std::size_t>> of(runs.size());
    for (std::size_t r = 0; r < runs.size(); ++r) {
      const std::vector<CutPoint>& run = runs[r];
      for (std::size_t i = 0; i < run.size(); ++i) {
        const double k = run[i].curvature;
        const int way = !(std::abs(k) > m_straight) ? 0 : k > 0.0 ? 1 : -1;
        if (stretches.empty() || stretches.back().way != way || (i == 0 && corner(r))) {
          stretches.push_back({way, 0.0, 0.0});
        }
        const double length = 0.5 * ((i > 0 ? run[i].point.Distance(run[i - 1].point) : 0.0) +
                                     (i + 1 < run.size() ? run[i].point.Distance(run[i + 1].point) : 0.0));
        stretches.back().length += length;
        stretches.back().turn += way == 0 ? 0.0 : std::abs(k) * length;
        of[r].push_back(stretches.size() - 1);
      }
    }
    if (m_closed && stretches.size() > 1 && !corner(0) && stretches.front().way == stretches.back().way) {
      // One stretch over the start.
      stretches.front().length += stretches.back().length;
      stretches.front().turn += stretches.back().turn;
      stretches.back() = stretches.front();
    }
    std::vector<std::vector<int>> out(runs.size());
    for (std::size_t r = 0; r < runs.size(); ++r) {
      for (const std::size_t s : of[r]) {
        // An arc of this angle and length stands off its chord by an eighth.
        out[r].push_back(0.125 * stretches[s].turn * stretches[s].length < kRipple ? 0 : stretches[s].way);
      }
    }
    return out;
  }

  // Where the curvature passes zero between two points that bend either way.
  gp_Pnt turning(const std::vector<std::vector<CutPoint>>& runs, std::size_t r0, std::size_t i0, std::size_t r1,
                 std::size_t i1) const {
    const CutPoint& a = runs[r0][i0];
    const CutPoint& b = runs[r1][i1];
    if (r0 != r1 || i1 < i0) {
      // Over a joint: at it, where the bends lie beside it.
      return runs[r1].front().point;
    }
    if (i1 > i0 + 2) {
      return runs[r0][(i0 + i1) / 2].point; // the middle of a straight stretch
    }
    const CutEdge& edge = *m_edges[m_links[r0].edge];
    double low = a.t;
    double high = b.t;
    for (int round = 0; round < 60; ++round) {
      const double middle = 0.5 * (low + high);
      if ((edge.at(middle).curvature > 0.0) == (a.curvature > 0.0)) {
        low = middle;
      } else {
        high = middle;
      }
    }
    return edge.at(0.5 * (low + high)).point;
  }

  const std::vector<std::unique_ptr<CutEdge>>& m_edges;
  std::vector<Link> m_links;
  bool m_closed;
  double m_flat;
  double m_straight;
};

// The cut's edges in runs: joined where exactly two meet.
std::vector<std::pair<std::vector<Link>, bool>> runs_of(const std::vector<std::unique_ptr<CutEdge>>& edges) {
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> vertices;
  std::vector<std::array<int, 2>> ends;
  std::vector<std::vector<std::pair<std::size_t, bool>>> at;
  for (std::size_t e = 0; e < edges.size(); ++e) {
    std::array<int, 2> pair{-1, -1};
    for (const bool end : {false, true}) {
      const TopoDS_Vertex v = edges[e]->vertex(end);
      if (v.IsNull()) {
        continue;
      }
      const int index = vertices.Add(v) - 1;
      pair[end ? 1 : 0] = index;
      at.resize(static_cast<std::size_t>(vertices.Extent()));
      at[static_cast<std::size_t>(index)].emplace_back(e, end);
    }
    ends.push_back(pair);
  }
  std::vector<bool> used(edges.size(), false);
  std::vector<std::pair<std::vector<Link>, bool>> out;
  const auto walk = [&](std::size_t first, bool back) {
    std::vector<Link> links;
    bool closed = false;
    std::size_t edge = first;
    const int start = ends[first][back ? 1 : 0];
    while (true) {
      used[edge] = true;
      links.push_back({edge, back});
      const int reached = ends[edge][back ? 0 : 1];
      if (reached < 0) {
        break;
      }
      const auto& there = at[static_cast<std::size_t>(reached)];
      if (reached == start) {
        closed = there.size() == 2;
        break;
      }
      if (there.size() != 2) {
        break;
      }
      const auto& next = there[0].first == edge ? there[1] : there[0];
      if (used[next.first]) {
        break;
      }
      edge = next.first;
      back = next.second;
    }
    out.emplace_back(std::move(links), closed);
  };
  const auto stops = [&](int vertex) { return vertex < 0 || at[static_cast<std::size_t>(vertex)].size() != 2; };
  for (std::size_t e = 0; e < edges.size(); ++e) {
    for (const bool back : {false, true}) {
      if (!used[e] && stops(ends[e][back ? 1 : 0])) {
        walk(e, back);
      }
    }
  }
  for (std::size_t e = 0; e < edges.size(); ++e) {
    if (!used[e]) {
      walk(e, false);
    }
  }
  return out;
}

} // namespace

std::vector<CutCurve> section_curvature(const Shape& body, const std::vector<int>& faces,
                                            const std::vector<CuttingPlane>& planes, double deviation,
                                            const ContinuityTolerances& tolerances) {
  const CheckedOperation check("section curvature");
  if (!(deviation > 0.0) || !std::isfinite(deviation)) {
    throw std::invalid_argument("the deviation of section curves must be greater than zero");
  }
  // The faces alone, copied: a cut may write into what it cuts.
  TopoDS_Compound picked;
  BRep_Builder builder;
  builder.MakeCompound(picked);
  const auto add = [&](int f) {
    TopLoc_Location location;
    if (BRep_Tool::Surface(body.face(f), location).IsNull()) {
      throw std::invalid_argument("the faces of a mesh body have no surfaces to cut");
    }
    builder.Add(picked, body.face(f));
  };
  if (faces.empty()) {
    for (int f = 0; f < body.face_count(); ++f) {
      add(f);
    }
  }
  for (const int f : faces) {
    if (f < 0 || f >= body.face_count()) {
      throw std::invalid_argument("a face asked about is not on the body");
    }
    add(f);
  }
  const TopoDS_Shape cut = BRepBuilderAPI_Copy(picked, true, false).Shape();
  const double extent = std::max(detail::faces_extent(body, faces), 1e-6);
  const FacesBeside beside(cut);
  std::vector<CutCurve> out;
  for (std::size_t p = 0; p < planes.size(); ++p) {
    throw_if_cancelled();
    BRepAlgoAPI_Section section(cut, gp_Pln(planes[p].origin, planes[p].normal), false);
    section.Approximation(true);
    section.ComputePCurveOn1(true);
    section.ComputePCurveOn2(false);
    section.Build();
    if (!section.IsDone()) {
      throw std::runtime_error("a plane could not be cut through the faces");
    }
    std::vector<std::unique_ptr<CutEdge>> edges;
    NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> seen;
    for (TopExp_Explorer it(section.Shape(), TopAbs_EDGE); it.More(); it.Next()) {
      const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
      if (seen.Contains(edge) || BRep_Tool::Degenerated(edge)) {
        continue;
      }
      seen.Add(edge);
      TopoDS_Shape face;
      if (!section.HasAncestorFaceOn1(edge, face)) {
        face = TopoDS_Face();
      }
      auto made = std::make_unique<CutEdge>(edge, face.IsNull() ? TopoDS_Face() : TopoDS::Face(face), planes[p]);
      if (!made->crosses()) {
        if (std::unique_ptr<CutEdge> other = beside.on(edge, planes[p])) {
          made = std::move(other);
        }
      }
      edges.push_back(std::move(made));
    }
    for (auto& [links, closed] : runs_of(edges)) {
      const Chain chain(edges, std::move(links), closed, extent);
      if (chain.length() <= 1e-6) {
        continue;
      }
      CutCurve curve = chain.curve(deviation, tolerances);
      curve.plane = p;
      out.push_back(std::move(curve));
    }
  }
  return out;
}

} // namespace mitcad::geometry
