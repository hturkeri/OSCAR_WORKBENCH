// SPDX-License-Identifier: MIT
#include "nearest_on_faces.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numeric>
#include <optional>
#include <utility>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Curve2d.hxx>
#include <BRepTools_WireExplorer.hxx>
#include <BRep_Tool.hxx>
#include <ElSLib.hxx>
#include <NCollection_IndexedMap.hxx>
#include <Standard_Failure.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Vertex.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Cone.hxx>
#include <gp_Vec.hxx>

#include "meshed_faces.hpp"

namespace mitcad::geometry::detail {
namespace {

constexpr double kInfinity = std::numeric_limits<double>::infinity();
constexpr double kPi = 3.14159265358979323846;
// Distances (mm) closer than this are the same.
constexpr double kSame = 1e-9;
constexpr double kMostLoose = 1e-3;
// A foot is square below the point where the way to it strays from the
// normal by less than this share of its length (or this length, mm).
constexpr double kSquareShare = 1e-6;
constexpr double kSquareLength = 1e-7;
// Exact searches started without a nearer point before the rest is given
// up (all of them lie equally near within their stray).
constexpr int kIdleSearches = 48;
// The reference's triangles: a share of the faces' extent, and an angle.
constexpr double kMeshShare = 1e-3;
constexpr double kMeshAngle = 0.25;

struct Box {
  std::array<double, 3> low{kInfinity, kInfinity, kInfinity};
  std::array<double, 3> high{-kInfinity, -kInfinity, -kInfinity};

  void add(const gp_Pnt& p, double around) {
    for (int k = 0; k < 3; ++k) {
      const auto i = static_cast<std::size_t>(k);
      low[i] = std::min(low[i], p.Coord(k + 1) - around);
      high[i] = std::max(high[i], p.Coord(k + 1) + around);
    }
  }
  void add(const Box& b) {
    for (std::size_t i = 0; i < 3; ++i) {
      low[i] = std::min(low[i], b.low[i]);
      high[i] = std::max(high[i], b.high[i]);
    }
  }
  double distance(const gp_Pnt& p) const {
    double sum = 0.0;
    for (int k = 0; k < 3; ++k) {
      const auto i = static_cast<std::size_t>(k);
      const double off = std::max({low[i] - p.Coord(k + 1), p.Coord(k + 1) - high[i], 0.0});
      sum += off * off;
    }
    return std::sqrt(sum);
  }
};

// A tree of boxes over items, halved at the middle of the longest side.
class BoxTree {
public:
  void build(std::vector<Box> boxes) {
    m_boxes = std::move(boxes);
    m_order.resize(m_boxes.size());
    std::iota(m_order.begin(), m_order.end(), std::size_t{0});
    m_nodes.clear();
    if (!m_boxes.empty()) {
      split(0, m_boxes.size());
    }
  }

  // Calls `visit(item)` for the items whose boxes are nearer than
  // `limit()`, nearer boxes first where the tree tells; `visit` returns
  // false to end the search.
  template <typename Limit, typename Visit>
  void search(const gp_Pnt& p, const Limit& limit, const Visit& visit) const {
    if (m_nodes.empty()) {
      return;
    }
    std::vector<std::pair<double, std::size_t>> stack{{m_nodes[0].box.distance(p), 0}};
    while (!stack.empty()) {
      const auto [near, at] = stack.back();
      stack.pop_back();
      if (near >= limit()) {
        continue;
      }
      const Node& node = m_nodes[at];
      if (node.left == 0) {
        for (std::size_t i = node.first; i < node.last; ++i) {
          if (m_boxes[m_order[i]].distance(p) < limit() && !visit(m_order[i])) {
            return;
          }
        }
        continue;
      }
      std::pair<double, std::size_t> a{m_nodes[node.left].box.distance(p), node.left};
      std::pair<double, std::size_t> b{m_nodes[node.right].box.distance(p), node.right};
      if (a.first < b.first) {
        std::swap(a, b);
      }
      stack.push_back(a); // the nearer one is taken next
      stack.push_back(b);
    }
  }

private:
  struct Node {
    Box box;
    std::size_t first = 0;
    std::size_t last = 0;
    std::size_t left = 0; // 0: a leaf
    std::size_t right = 0;
  };

  std::size_t split(std::size_t first, std::size_t last) {
    const std::size_t at = m_nodes.size();
    m_nodes.emplace_back();
    Box box;
    for (std::size_t i = first; i < last; ++i) {
      box.add(m_boxes[m_order[i]]);
    }
    m_nodes[at].box = box;
    m_nodes[at].first = first;
    m_nodes[at].last = last;
    if (last - first > 4) {
      std::size_t axis = 0;
      for (std::size_t k = 1; k < 3; ++k) {
        if (box.high[k] - box.low[k] > box.high[axis] - box.low[axis]) {
          axis = k;
        }
      }
      const std::size_t middle = (first + last) / 2;
      const auto begin = m_order.begin();
      std::nth_element(begin + static_cast<std::ptrdiff_t>(first), begin + static_cast<std::ptrdiff_t>(middle),
                       begin + static_cast<std::ptrdiff_t>(last), [&](std::size_t a, std::size_t b) {
                         return m_boxes[a].low[axis] + m_boxes[a].high[axis] <
                                m_boxes[b].low[axis] + m_boxes[b].high[axis];
                       });
      const std::size_t left = split(first, middle);
      const std::size_t right = split(middle, last);
      m_nodes[at].left = left;
      m_nodes[at].right = right;
    }
    return at;
  }

  std::vector<Box> m_boxes;
  std::vector<std::size_t> m_order;
  std::vector<Node> m_nodes;
};

// The shares of a triangle's corners in its point nearest to p.
std::array<double, 3> nearest_in_triangle(const gp_Pnt& p, const gp_Pnt& a, const gp_Pnt& b, const gp_Pnt& c) {
  const gp_Vec ab(a, b);
  const gp_Vec ac(a, c);
  const gp_Vec ap(a, p);
  const double d1 = ab.Dot(ap);
  const double d2 = ac.Dot(ap);
  if (d1 <= 0.0 && d2 <= 0.0) {
    return {1.0, 0.0, 0.0};
  }
  const gp_Vec bp(b, p);
  const double d3 = ab.Dot(bp);
  const double d4 = ac.Dot(bp);
  if (d3 >= 0.0 && d4 <= d3) {
    return {0.0, 1.0, 0.0};
  }
  const double vc = d1 * d4 - d3 * d2;
  if (vc <= 0.0 && d1 >= 0.0 && d3 <= 0.0) {
    const double v = d1 / (d1 - d3);
    return {1.0 - v, v, 0.0};
  }
  const gp_Vec cp(c, p);
  const double d5 = ab.Dot(cp);
  const double d6 = ac.Dot(cp);
  if (d6 >= 0.0 && d5 <= d6) {
    return {0.0, 0.0, 1.0};
  }
  const double vb = d5 * d2 - d1 * d6;
  if (vb <= 0.0 && d2 >= 0.0 && d6 <= 0.0) {
    const double w = d2 / (d2 - d6);
    return {1.0 - w, 0.0, w};
  }
  const double va = d3 * d6 - d5 * d4;
  if (va <= 0.0 && d4 - d3 >= 0.0 && d5 - d6 >= 0.0) {
    const double w = (d4 - d3) / ((d4 - d3) + (d5 - d6));
    return {0.0, 1.0 - w, w};
  }
  const double sum = va + vb + vc;
  if (!(sum > 0.0)) {
    return {1.0, 0.0, 0.0};
  }
  return {va / sum, vb / sum, vc / sum};
}

gp_Pnt weighted(const std::array<double, 3>& w, const gp_Pnt& a, const gp_Pnt& b, const gp_Pnt& c) {
  return gp_Pnt(a.XYZ() * w[0] + b.XYZ() * w[1] + c.XYZ() * w[2]);
}

struct Triangle {
  std::size_t face = 0;
  std::array<int, 3> corners{};
  double stray = 0.0;
};

struct Chord {
  std::size_t edge = 0;
  double first = 0.0;
  double last = 0.0;
  gp_Pnt a;
  gp_Pnt b;
  double stray = 0.0;
};

// An edge beside one face: where the edge runs on it.
struct EdgeSide {
  std::size_t face = 0;
  BRepAdaptor_Curve2d curve;
};

struct FaceEdge {
  TopoDS_Edge edge;
  std::unique_ptr<BRepAdaptor_Curve> curve;
  double first = 0.0;
  double last = 0.0;
  std::vector<EdgeSide> sides;
  // The corners at its two ends.
  std::array<int, 2> corners{-1, -1};
  bool open() const { return sides.size() < 2; }
};

struct Corner {
  gp_Vec normal{0.0, 0.0, 0.0}; // the faces' normals, weighted by their angles
  std::vector<gp_Vec> normals;  // one by one
  bool open = false;            // at the end of an open edge
};

struct FaceFoot {
  std::size_t face = 0;
  gp_Pnt2d uv;
  gp_Pnt point;
  double distance = kInfinity;
  bool square = false;
};

// The nearest point of the cone's half the point lies beside (a point past
// the apex lies beside it too, not only beside the other half).
void cone_parameters(const gp_Cone& cone, const gp_Pnt& p, double& u, double& v) {
  ElSLib::Parameters(cone, p, u, v);
  const gp_Vec way(cone.Location(), p);
  const double x = way.Dot(gp_Vec(cone.Position().XDirection()));
  const double y = way.Dot(gp_Vec(cone.Position().YDirection()));
  const double z = way.Dot(gp_Vec(cone.Axis().Direction()));
  const double lean = std::sin(cone.SemiAngle());
  const double along = (std::hypot(x, y) - cone.RefRadius()) * lean + z * std::cos(cone.SemiAngle());
  if (cone.RefRadius() + along * lean >= 0.0) {
    u = std::atan2(y, x);
    u += u < 0.0 ? 2.0 * kPi : 0.0;
    v = along;
  }
}

bool square_to(const gp_Vec& way, const gp_Vec& normal) {
  const double along = way.Dot(normal);
  const double off = (way - normal * along).Magnitude();
  return off <= std::max(kSquareLength, kSquareShare * way.Magnitude());
}

} // namespace

struct NearestOnFaces::Data {
  std::vector<MeshedFace> faces;
  std::vector<Triangle> triangles;
  BoxTree triangle_tree;
  std::vector<FaceEdge> edges;
  std::vector<Chord> chords;
  BoxTree chord_tree;
  std::vector<Corner> corners;
  // Apexes and poles, which no edge with a length ends at: the corner and
  // where it is; and the faces that have one.
  std::vector<std::pair<int, gp_Pnt>> apexes;
  std::vector<bool> polar;
  // How far the edges' curves run beside the faces at most: an edge and a
  // face's point are told apart by more than this.
  double loose = kSame;

  void take_triangles();
  void take_edges(double deflection);
  void take_corners(const NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>& vertices);
  void take_chords(std::size_t edge, double deflection);

  FaceFoot on_face(const gp_Pnt& p, std::size_t face, const gp_Pnt2d& start) const;
  // Followed from the start by Newton's steps, wherever that ends.
  FaceFoot followed(const gp_Pnt& p, std::size_t face, const gp_Pnt2d& start) const;
  // Whether the face's surface tells its nearest point by itself.
  bool plain(std::size_t face) const { return faces[face].surface->GetType() <= GeomAbs_Torus; }
  double on_edge(const gp_Pnt& p, const Chord& chord, double start) const;
  gp_Vec face_normal(const FaceFoot& foot) const;
  // The sum of the normals beside an edge at its parameter, and each.
  gp_Vec edge_normal(const FaceEdge& edge, double t, std::vector<gp_Vec>& each) const;
};

void NearestOnFaces::Data::take_triangles() {
  std::vector<Box> boxes;
  for (std::size_t f = 0; f < faces.size(); ++f) {
    const MeshedFace& face = faces[f];
    for (const std::array<int, 3>& t : face.triangles) {
      std::array<gp_Pnt, 3> p;
      std::array<gp_Pnt2d, 3> uv;
      for (std::size_t k = 0; k < 3; ++k) {
        p[k] = face.points[static_cast<std::size_t>(t[k])];
        uv[k] = face.uv[static_cast<std::size_t>(t[k])];
      }
      // How far the surface strays from the triangle, read at the middle
      // and halfway along the sides, with a margin.
      constexpr double kThird = 1.0 / 3.0;
      double stray = 0.0;
      for (const std::array<double, 3>& w :
           {std::array<double, 3>{kThird, kThird, kThird}, std::array<double, 3>{0.5, 0.5, 0.0},
            std::array<double, 3>{0.0, 0.5, 0.5}, std::array<double, 3>{0.5, 0.0, 0.5}}) {
        const gp_XY at = uv[0].XY() * w[0] + uv[1].XY() * w[1] + uv[2].XY() * w[2];
        stray = std::max(stray, face.surface->Value(at.X(), at.Y()).Distance(weighted(w, p[0], p[1], p[2])));
      }
      Triangle triangle;
      triangle.face = f;
      triangle.corners = t;
      triangle.stray = 1.5 * stray + 1e-7;
      Box box;
      for (const gp_Pnt& corner : p) {
        box.add(corner, triangle.stray);
      }
      triangles.push_back(triangle);
      boxes.push_back(box);
    }
  }
  triangle_tree.build(std::move(boxes));
}

void NearestOnFaces::Data::take_chords(std::size_t index, double deflection) {
  const FaceEdge& edge = edges[index];
  const auto add = [&](const auto& self, double t0, const gp_Pnt& p0, double t1, const gp_Pnt& p1, int depth) -> void {
    const double middle = 0.5 * (t0 + t1);
    const gp_Pnt pm = edge.curve->Value(middle);
    double stray = pm.Distance(gp_Pnt((p0.XYZ() + p1.XYZ()) * 0.5));
    for (const double w : {0.25, 0.75}) {
      stray = std::max(stray, edge.curve->Value(t0 + w * (t1 - t0))
                                  .Distance(gp_Pnt(p0.XYZ() * (1.0 - w) + p1.XYZ() * w)));
    }
    if (stray > deflection && depth < 12) {
      self(self, t0, p0, middle, pm, depth + 1);
      self(self, middle, pm, t1, p1, depth + 1);
      return;
    }
    Chord chord;
    chord.edge = index;
    chord.first = t0;
    chord.last = t1;
    chord.a = p0;
    chord.b = p1;
    chord.stray = 1.5 * stray + 1e-7;
    chords.push_back(chord);
  };
  constexpr int kPieces = 8;
  for (int i = 0; i < kPieces; ++i) {
    const double t0 = edge.first + (edge.last - edge.first) * i / kPieces;
    const double t1 = edge.first + (edge.last - edge.first) * (i + 1) / kPieces;
    add(add, t0, edge.curve->Value(t0), t1, edge.curve->Value(t1), 0);
  }
}

void NearestOnFaces::Data::take_edges(double deflection) {
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> map;
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> vertices;
  polar.assign(faces.size(), false);
  for (std::size_t f = 0; f < faces.size(); ++f) {
    for (TopExp_Explorer it(faces[f].face, TopAbs_EDGE); it.More(); it.Next()) {
      const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
      if (BRep_Tool::Degenerated(edge)) {
        polar[f] = true;
        const TopoDS_Vertex apex = TopExp::FirstVertex(edge);
        if (!apex.IsNull()) {
          apexes.emplace_back(vertices.Add(apex) - 1, BRep_Tool::Pnt(apex));
        }
        continue;
      }
      if (edge.Orientation() == TopAbs_INTERNAL || edge.Orientation() == TopAbs_EXTERNAL) {
        continue;
      }
      const int known = map.FindIndex(edge);
      const std::size_t index = static_cast<std::size_t>(known > 0 ? known : map.Add(edge)) - 1;
      if (known == 0) {
        FaceEdge made;
        made.edge = TopoDS::Edge(edge.Oriented(TopAbs_FORWARD));
        made.curve = std::make_unique<BRepAdaptor_Curve>(made.edge);
        made.first = made.curve->FirstParameter();
        made.last = made.curve->LastParameter();
        TopoDS_Vertex a;
        TopoDS_Vertex b;
        TopExp::Vertices(made.edge, a, b);
        if (!a.IsNull()) {
          made.corners[0] = vertices.Add(a) - 1;
        }
        if (!b.IsNull()) {
          made.corners[1] = vertices.Add(b) - 1;
        }
        edges.push_back(std::move(made));
      }
      // A seam comes twice, once each way: its two sides.
      EdgeSide side;
      side.face = f;
      side.curve.Initialize(edge, faces[f].face);
      edges[index].sides.push_back(side);
    }
  }
  for (std::size_t e = 0; e < edges.size(); ++e) {
    take_chords(e, deflection);
    for (const EdgeSide& side : edges[e].sides) {
      constexpr int kPlaces = 11;
      for (int i = 0; i <= kPlaces; ++i) {
        const double t = edges[e].first + (edges[e].last - edges[e].first) * i / kPlaces;
        const gp_Pnt2d uv = side.curve.Value(t);
        loose = std::max(loose, 1.5 * faces[side.face].surface->Value(uv.X(), uv.Y()).Distance(edges[e].curve->Value(t)));
      }
    }
  }
  loose = std::min(loose, kMostLoose);
  std::vector<Box> boxes;
  for (const Chord& chord : chords) {
    Box box;
    box.add(chord.a, chord.stray);
    box.add(chord.b, chord.stray);
    boxes.push_back(box);
  }
  chord_tree.build(std::move(boxes));
  take_corners(vertices);
}

void NearestOnFaces::Data::take_corners(
    const NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>& vertices) {
  corners.resize(static_cast<std::size_t>(vertices.Extent()));
  const auto take = [this](int corner, const gp_Vec& normal, double weight) {
    if (corner < 0 || normal.Magnitude() < 0.5 || !(weight > 0.0)) {
      return;
    }
    Corner& at = corners[static_cast<std::size_t>(corner)];
    at.normal += normal * weight;
    at.normals.push_back(normal);
  };
  for (const FaceEdge& edge : edges) {
    for (const int corner : edge.corners) {
      if (corner >= 0 && edge.open()) {
        corners[static_cast<std::size_t>(corner)].open = true;
      }
    }
  }
  for (const MeshedFace& face : faces) {
    // In the surface's own sense the material lies to the left of the
    // boundary as it runs.
    const TopoDS_Face forward = TopoDS::Face(face.face.Oriented(TopAbs_FORWARD));
    for (TopExp_Explorer wires(forward, TopAbs_WIRE); wires.More(); wires.Next()) {
      struct Pass {
        TopoDS_Edge edge;
        TopoDS_Vertex start;
      };
      std::vector<Pass> passes;
      for (BRepTools_WireExplorer it(TopoDS::Wire(wires.Current()), forward); it.More(); it.Next()) {
        passes.push_back({it.Current(), it.CurrentVertex()});
      }
      for (std::size_t i = 0; i < passes.size(); ++i) {
        const TopoDS_Edge& out = passes[i].edge;
        const int corner = vertices.FindIndex(passes[i].start) - 1;
        if (corner < 0) {
          continue;
        }
        const BRepAdaptor_Curve2d on(out, forward);
        if (BRep_Tool::Degenerated(out)) {
          // An apex or a pole: the normals all round it, read beside it.
          gp_XY inner(0.0, 0.0);
          for (const gp_Pnt2d& uv : face.uv) {
            inner += uv.XY();
          }
          inner /= static_cast<double>(std::max<std::size_t>(face.uv.size(), 1));
          constexpr int kAround = 32;
          for (int k = 0; k < kAround; ++k) {
            const double t = on.FirstParameter() + (on.LastParameter() - on.FirstParameter()) * (k + 0.5) / kAround;
            const gp_XY at = on.Value(t).XY();
            // Towards the face, across the degenerate edge only.
            gp_Pnt2d p;
            gp_Vec2d along;
            on.D1(t, p, along);
            gp_XY in = inner - at;
            if (along.Magnitude() > 0.0) {
              const gp_XY d = along.XY() / along.Magnitude();
              in -= d * in.Dot(d);
            }
            const gp_XY beside = at + in * 1e-4;
            take(corner, face.normal(beside.X(), beside.Y()), 1.0 / kAround);
          }
          continue;
        }
        const TopoDS_Edge& in = passes[(i + passes.size() - 1) % passes.size()].edge;
        if (BRep_Tool::Degenerated(in)) {
          continue;
        }
        const BRepAdaptor_Curve leaving(out);
        const BRepAdaptor_Curve arriving(in);
        const bool out_back = out.Orientation() == TopAbs_REVERSED;
        const bool in_back = in.Orientation() == TopAbs_REVERSED;
        gp_Pnt p;
        gp_Vec away;
        gp_Vec to;
        leaving.D1(out_back ? leaving.LastParameter() : leaving.FirstParameter(), p, away);
        arriving.D1(in_back ? arriving.FirstParameter() : arriving.LastParameter(), p, to);
        if (out_back) {
          away.Reverse();
        }
        if (!in_back) {
          to.Reverse(); // back along the arriving edge
        }
        const gp_Pnt2d uv = on.Value(out_back ? on.LastParameter() : on.FirstParameter());
        const gp_Vec normal = face.normal(uv.X(), uv.Y());
        const gp_Vec own = normal * face.sign;
        double angle = std::atan2(away.Crossed(to).Dot(own), away.Dot(to));
        if (angle <= 1e-9) {
          angle += 2.0 * kPi;
        }
        take(corner, normal, angle);
      }
    }
  }
}

FaceFoot NearestOnFaces::Data::followed(const gp_Pnt& p, std::size_t index, const gp_Pnt2d& start) const {
  const BRepAdaptor_Surface& s = *faces[index].surface;
  // In the surface's range; brought back by whole periods where it closes
  // (a step beside a pole may run round many times).
  const auto held = [&s](double u, double v) {
    u = s.IsUPeriodic() ? u - s.UPeriod() * std::floor((u - s.FirstUParameter()) / s.UPeriod())
                        : std::clamp(u, s.FirstUParameter(), s.LastUParameter());
    v = s.IsVPeriodic() ? v - s.VPeriod() * std::floor((v - s.FirstVParameter()) / s.VPeriod())
                        : std::clamp(v, s.FirstVParameter(), s.LastVParameter());
    return gp_Pnt2d(u, v);
  };
  FaceFoot foot;
  foot.face = index;
  gp_Pnt2d uv = held(start.X(), start.Y());
  for (int round = 0; round < 30; ++round) {
    gp_Pnt q;
    gp_Vec du;
    gp_Vec dv;
    gp_Vec duu;
    gp_Vec dvv;
    gp_Vec duv;
    s.D2(uv.X(), uv.Y(), q, du, dv, duu, dvv, duv);
    const gp_Vec way(p, q);
    const double now = way.Magnitude();
    foot.uv = uv;
    foot.point = q;
    foot.distance = now;
    const double gu = way.Dot(du);
    const double gv = way.Dot(dv);
    const double e = du.SquareMagnitude();
    const double g = dv.SquareMagnitude();
    // The slope along the surface in length: nothing left to gain.
    if (std::abs(gu) <= 1e-12 * std::sqrt(e) * (1.0 + now) && std::abs(gv) <= 1e-12 * std::sqrt(g) * (1.0 + now)) {
      break;
    }
    double a = e + way.Dot(duu);
    double b = du.Dot(dv) + way.Dot(duv);
    double c = g + way.Dot(dvv);
    double det = a * c - b * b;
    if (!(a > 0.0 && c > 0.0 && det > 1e-9 * a * c)) {
      a = e;
      b = du.Dot(dv);
      c = g;
      det = a * c - b * b;
      if (!(det > 1e-14 * a * c)) {
        break; // a pole: the start is as good as any here
      }
    }
    const double su = (b * gv - c * gu) / det;
    const double sv = (b * gu - a * gv) / det;
    // Halved until it comes nearer.
    double share = 1.0;
    bool nearer = false;
    for (int half = 0; half < 24; ++half, share *= 0.5) {
      const gp_Pnt2d next = held(uv.X() + share * su, uv.Y() + share * sv);
      const gp_Pnt there = s.Value(next.X(), next.Y());
      const double then = there.Distance(p);
      if (then < now) {
        nearer = now - then > 1e-15 * (1.0 + now);
        uv = next;
        foot.uv = next;
        foot.point = there;
        foot.distance = then;
        break;
      }
    }
    if (!nearer) {
      break;
    }
  }
  const gp_Vec normal = faces[index].normal(foot.uv.X(), foot.uv.Y());
  foot.square = normal.Magnitude() > 0.5 && square_to(gp_Vec(foot.point, p), normal);
  return foot;
}

FaceFoot NearestOnFaces::Data::on_face(const gp_Pnt& p, std::size_t index, const gp_Pnt2d& start) const {
  const MeshedFace& face = faces[index];
  const BRepAdaptor_Surface& s = *face.surface;
  FaceFoot foot;
  if (plain(index)) {
    double u = 0.0;
    double v = 0.0;
    switch (s.GetType()) {
    case GeomAbs_Plane:
      ElSLib::Parameters(s.Plane(), p, u, v);
      break;
    case GeomAbs_Cylinder:
      ElSLib::Parameters(s.Cylinder(), p, u, v);
      break;
    case GeomAbs_Cone:
      cone_parameters(s.Cone(), p, u, v);
      break;
    case GeomAbs_Sphere:
      ElSLib::Parameters(s.Sphere(), p, u, v);
      break;
    default:
      ElSLib::Parameters(s.Torus(), p, u, v);
      break;
    }
    foot.face = index;
    foot.uv = gp_Pnt2d(u, v);
    foot.point = s.Value(u, v);
    foot.distance = foot.point.Distance(p);
    const gp_Vec normal = face.normal(u, v);
    foot.square = normal.Magnitude() < 0.5 || square_to(gp_Vec(foot.point, p), normal);
  } else {
    foot = followed(p, index, start);
    if (!foot.square && polar[index]) {
      // Beside a pole the way round it may be long in the parameters: begun
      // again from the nearest place on the lines through where it ended.
      constexpr int kRound = 24;
      gp_Pnt2d again = foot.uv;
      double near = foot.distance;
      for (int k = 0; k < kRound; ++k) {
        const double share = (k + 0.5) / kRound;
        for (const gp_Pnt2d& at :
             {gp_Pnt2d(s.FirstUParameter() + share * (s.LastUParameter() - s.FirstUParameter()), foot.uv.Y()),
              gp_Pnt2d(foot.uv.X(), s.FirstVParameter() + share * (s.LastVParameter() - s.FirstVParameter()))}) {
          const double there = s.Value(at.X(), at.Y()).Distance(p);
          if (there < near) {
            near = there;
            again = at;
          }
        }
      }
      const FaceFoot second = followed(p, index, again);
      if (second.distance < foot.distance) {
        foot = second;
      }
    }
  }
  if (face.holds(foot.uv)) {
    return foot;
  }
  // Outside the trims: the edges tell. The start bounds the distance where
  // it is in the face itself (a triangle beside a hollow border reaches a
  // little past it).
  foot.uv = start;
  foot.point = s.Value(start.X(), start.Y());
  foot.distance = face.holds(start) ? foot.point.Distance(p) : kInfinity;
  foot.square = false;
  return foot;
}

double NearestOnFaces::Data::on_edge(const gp_Pnt& p, const Chord& chord, double start) const {
  const FaceEdge& edge = edges[chord.edge];
  double t = start;
  double now = edge.curve->Value(t).Distance(p);
  for (int round = 0; round < 40; ++round) {
    gp_Pnt q;
    gp_Vec d1;
    gp_Vec d2;
    edge.curve->D2(t, q, d1, d2);
    const gp_Vec way(p, q);
    const double slope = way.Dot(d1);
    const double speed = d1.SquareMagnitude();
    if (!(speed > 0.0) || std::abs(slope) <= 1e-13 * std::sqrt(speed) * (1.0 + now)) {
      break;
    }
    double bend = speed + way.Dot(d2);
    if (!(bend > 1e-6 * speed)) {
      bend = speed;
    }
    double step = -slope / bend;
    bool nearer = false;
    for (int half = 0; half < 40; ++half, step *= 0.5) {
      const double next = std::clamp(t + step, edge.first, edge.last);
      const double then = edge.curve->Value(next).Distance(p);
      if (then < now) {
        nearer = now - then > 1e-15 * (1.0 + now);
        t = next;
        now = then;
        break;
      }
    }
    if (!nearer) {
      break;
    }
  }
  return t;
}

gp_Vec NearestOnFaces::Data::face_normal(const FaceFoot& foot) const {
  const MeshedFace& face = faces[foot.face];
  const gp_Vec normal = face.normal(foot.uv.X(), foot.uv.Y());
  if (normal.Magnitude() > 0.5) {
    return normal;
  }
  // A pole: read beside it, towards the middle of the face's parameters.
  gp_XY inner(0.0, 0.0);
  for (const gp_Pnt2d& uv : face.uv) {
    inner += uv.XY();
  }
  inner /= static_cast<double>(std::max<std::size_t>(face.uv.size(), 1));
  const gp_XY beside = foot.uv.XY() + (inner - foot.uv.XY()) * 1e-4;
  return face.normal(beside.X(), beside.Y());
}

gp_Vec NearestOnFaces::Data::edge_normal(const FaceEdge& edge, double t, std::vector<gp_Vec>& each) const {
  gp_Vec sum(0.0, 0.0, 0.0);
  for (const EdgeSide& side : edge.sides) {
    const gp_Pnt2d uv = side.curve.Value(t);
    const gp_Vec normal = faces[side.face].normal(uv.X(), uv.Y());
    if (normal.Magnitude() > 0.5) {
      sum += normal;
      each.push_back(normal);
    }
  }
  return sum;
}

NearestOnFaces::NearestOnFaces(const Shape& shape, const std::vector<int>& faces, const TopLoc_Location& placement)
    : m_data(std::make_unique<Data>()) {
  const double extent = std::max(faces_extent(shape, faces), 1e-3);
  m_data->faces = meshed_faces(shape, faces, placement, kMeshShare * extent, kMeshAngle);
  m_data->take_triangles();
  m_data->take_edges(kMeshShare * extent);
}

NearestOnFaces::~NearestOnFaces() = default;

Nearest NearestOnFaces::to(const gp_Pnt& p) const {
  const Data& data = *m_data;
  FaceFoot best;
  int idle = 0;
  std::vector<std::size_t> told; // plain faces, told by one search
  data.triangle_tree.search(
      p, [&best] { return best.distance; },
      [&](std::size_t item) {
        const Triangle& t = data.triangles[item];
        const MeshedFace& face = data.faces[t.face];
        const gp_Pnt& a = face.points[static_cast<std::size_t>(t.corners[0])];
        const gp_Pnt& b = face.points[static_cast<std::size_t>(t.corners[1])];
        const gp_Pnt& c = face.points[static_cast<std::size_t>(t.corners[2])];
        const std::array<double, 3> w = nearest_in_triangle(p, a, b, c);
        if (weighted(w, a, b, c).Distance(p) - t.stray >= best.distance) {
          return true;
        }
        if (std::find(told.begin(), told.end(), t.face) != told.end()) {
          return true;
        }
        const gp_XY uv = face.uv[static_cast<std::size_t>(t.corners[0])].XY() * w[0] +
                         face.uv[static_cast<std::size_t>(t.corners[1])].XY() * w[1] +
                         face.uv[static_cast<std::size_t>(t.corners[2])].XY() * w[2];
        const FaceFoot foot = data.on_face(p, t.face, gp_Pnt2d(uv));
        if (foot.square && data.plain(t.face)) {
          told.push_back(t.face);
        }
        if (foot.distance < best.distance - kSame || (foot.square && !best.square && foot.distance <= best.distance)) {
          best = foot;
          idle = 0;
          return true;
        }
        return ++idle < kIdleSearches;
      });
  // An edge is the nearest where it is nearer, or as near as a face's
  // point that is not square below p.
  std::size_t edge = data.edges.size();
  double at = 0.0;
  double near = best.square ? best.distance - data.loose : best.distance + data.loose;
  idle = 0;
  data.chord_tree.search(
      p, [&near] { return near; },
      [&](std::size_t item) {
        const Chord& chord = data.chords[item];
        const gp_Vec along(chord.a, chord.b);
        const double length2 = along.SquareMagnitude();
        const double share = length2 > 0.0 ? std::clamp(gp_Vec(chord.a, p).Dot(along) / length2, 0.0, 1.0) : 0.0;
        if (chord.a.Translated(along * share).Distance(p) - chord.stray >= near) {
          return true;
        }
        const double t = data.on_edge(p, chord, chord.first + share * (chord.last - chord.first));
        const double distance = data.edges[chord.edge].curve->Value(t).Distance(p);
        if (distance < near) {
          near = distance;
          edge = chord.edge;
          at = t;
          idle = 0;
          return true;
        }
        return ++idle < kIdleSearches;
      });
  int corner = -1;
  gp_Pnt apex;
  for (const auto& [index, place] : data.apexes) {
    if (place.Distance(p) < near) {
      near = place.Distance(p);
      corner = index;
      apex = place;
    }
  }
  Nearest found;
  if (corner < 0 && edge == data.edges.size()) {
    found.point = best.point;
    const double side = gp_Vec(best.point, p).Dot(data.face_normal(best));
    found.distance = side < 0.0 ? -best.distance : best.distance;
    return found;
  }
  std::vector<gp_Vec> normals;
  gp_Vec normal;
  bool open = false;
  if (corner >= 0) {
    found.point = apex;
  } else {
    const FaceEdge& on = data.edges[edge];
    found.point = on.curve->Value(at);
    open = on.open();
    if (found.point.Distance(on.curve->Value(on.first)) <= 1e-7) {
      corner = on.corners[0];
    } else if (found.point.Distance(on.curve->Value(on.last)) <= 1e-7) {
      corner = on.corners[1];
    }
    if (corner < 0 || data.corners[static_cast<std::size_t>(corner)].normals.empty()) {
      corner = -1;
      normal = data.edge_normal(on, at, normals);
    }
  }
  if (corner >= 0) {
    const Corner& c = data.corners[static_cast<std::size_t>(corner)];
    normal = c.normal;
    normals = c.normals;
    open = c.open;
  }
  const gp_Vec way(found.point, p);
  const double distance = way.Magnitude();
  found.distance = way.Dot(normal) < 0.0 ? -distance : distance;
  found.past = open && distance > kSquareLength &&
               std::none_of(normals.begin(), normals.end(), [&way](const gp_Vec& n) { return square_to(way, n); });
  return found;
}

} // namespace mitcad::geometry::detail
