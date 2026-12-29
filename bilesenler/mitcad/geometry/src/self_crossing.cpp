// SPDX-License-Identifier: MIT
#include "self_crossing.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <utility>
#include <vector>

#include <BRepBndLib.hxx>
#include <Bnd_Box.hxx>
#include <gp_Vec.hxx>

#include "meshed_faces.hpp"
#include "mitcad/geometry/cancel.hpp"

namespace mitcad::geometry::detail {
namespace {

// The triangles: a share of the shape's extent, and an angle.
constexpr double kMeshShare = 1.0e-3;
constexpr double kMeshFinest = 1.0e-5;
constexpr double kMeshAngle = 0.5;
constexpr std::size_t kMostTriangles = 600000;
// Crossings of triangles followed to the surfaces before the search ends.
constexpr int kMostFollowed = 20000;
constexpr double kSame = 1.0e-6; // mm, two surfaces' points that are one

struct Box {
  std::array<double, 3> low{};
  std::array<double, 3> high{};

  bool meets(const Box& b) const {
    for (std::size_t i = 0; i < 3; ++i) {
      if (low[i] > b.high[i] || b.low[i] > high[i]) {
        return false;
      }
    }
    return true;
  }
  void add(const Box& b) {
    for (std::size_t i = 0; i < 3; ++i) {
      low[i] = std::min(low[i], b.low[i]);
      high[i] = std::max(high[i], b.high[i]);
    }
  }
  double middle(std::size_t i) const { return low[i] + high[i]; }
};

struct Triangle {
  std::size_t mesh = 0;
  std::array<int, 3> corners{};
  Box box;
};

// The triangles halved again and again across their box' longest side.
class Tree {
public:
  explicit Tree(const std::vector<Triangle>& triangles) : m_triangles(triangles), m_order(triangles.size()) {
    std::iota(m_order.begin(), m_order.end(), std::size_t{0});
    if (!triangles.empty()) {
      split(0, triangles.size());
    }
  }

  // Calls `visit(other)` for the later triangles whose boxes meet this one's;
  // it returns false to end the search.
  template <class Visit>
  bool meeting(std::size_t one, const Visit& visit) const {
    const Box& box = m_triangles[one].box;
    std::vector<std::size_t> open{0};
    while (!open.empty()) {
      const Node& node = m_nodes[open.back()];
      open.pop_back();
      if (!node.box.meets(box)) {
        continue;
      }
      if (node.left != 0) {
        open.push_back(node.left);
        open.push_back(node.right);
        continue;
      }
      for (std::size_t i = node.first; i < node.last; ++i) {
        const std::size_t other = m_order[i];
        if (other > one && m_triangles[other].box.meets(box) && !visit(other)) {
          return false;
        }
      }
    }
    return true;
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
    Box box = m_triangles[m_order[first]].box;
    for (std::size_t i = first + 1; i < last; ++i) {
      box.add(m_triangles[m_order[i]].box);
    }
    m_nodes[at] = {box, first, last, 0, 0};
    if (last - first > 6) {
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
                         return m_triangles[a].box.middle(axis) < m_triangles[b].box.middle(axis);
                       });
      const std::size_t left = split(first, middle);
      const std::size_t right = split(middle, last);
      m_nodes[at].left = left;
      m_nodes[at].right = right;
    }
    return at;
  }

  const std::vector<Triangle>& m_triangles;
  std::vector<std::size_t> m_order;
  std::vector<Node> m_nodes;
};

using Corners = std::array<gp_Pnt, 3>;

// Where a segment passes through a triangle: the shares of its corners.
std::optional<std::array<double, 3>> pierced(const gp_Pnt& a, const gp_Pnt& b, const Corners& t) {
  const gp_Vec way(a, b);
  const gp_Vec e1(t[0], t[1]);
  const gp_Vec e2(t[0], t[2]);
  const gp_Vec p = way.Crossed(e2);
  const double det = e1.Dot(p);
  if (!(std::abs(det) > 1.0e-12 * way.Magnitude() * e1.Magnitude() * e2.Magnitude())) {
    return std::nullopt;
  }
  const gp_Vec s(t[0], a);
  const double u = s.Dot(p) / det;
  const gp_Vec q = s.Crossed(e1);
  const double v = way.Dot(q) / det;
  const double along = e2.Dot(q) / det;
  if (u < 0.0 || v < 0.0 || u + v > 1.0 || along < 0.0 || along > 1.0) {
    return std::nullopt;
  }
  return std::array<double, 3>{1.0 - u - v, u, v};
}

gp_Pnt2d mixed(const MeshedFace& mesh, const std::array<int, 3>& corners, const std::array<double, 3>& shares) {
  gp_XY sum(0.0, 0.0);
  for (std::size_t k = 0; k < 3; ++k) {
    sum += mesh.uv[static_cast<std::size_t>(corners[k])].XY() * shares[k];
  }
  return gp_Pnt2d(sum);
}

// The parameters nearest to p in a small triangle.
gp_Pnt2d near_in(const MeshedFace& mesh, const std::array<int, 3>& corners, const Corners& t, const gp_Pnt& p) {
  const gp_Vec e1(t[0], t[1]), e2(t[0], t[2]), d(t[0], p);
  const double a = e1.Dot(e1), b = e1.Dot(e2), c = e2.Dot(e2);
  const double det = a * c - b * b;
  if (!(det > 1.0e-14 * a * c)) {
    return mixed(mesh, corners, {1.0, 0.0, 0.0});
  }
  const double x = (d.Dot(e1) * c - d.Dot(e2) * b) / det;
  const double y = (d.Dot(e2) * a - d.Dot(e1) * b) / det;
  return mixed(mesh, corners, {1.0 - x - y, x, y});
}

// The two parameters moved by the shortest steps until the surfaces' points
// are one; false where they do not come together.
bool brought_together(const MeshedFace& one, const MeshedFace& other, gp_Pnt2d& a, gp_Pnt2d& b, gp_Pnt& at) {
  for (int round = 0; round < 12; ++round) {
    gp_Pnt p, q;
    std::array<gp_Vec, 4> d;
    one.surface->D1(a.X(), a.Y(), p, d[0], d[1]);
    other.surface->D1(b.X(), b.Y(), q, d[2], d[3]);
    const gp_Vec gap(p, q);
    if (gap.Magnitude() < kSame) {
      at = p;
      return true;
    }
    // Along the unit directions of each surface: gap = J x, x shortest.
    std::array<double, 4> size{};
    gp_Mat m(0, 0, 0, 0, 0, 0, 0, 0, 0);
    for (std::size_t k = 0; k < 4; ++k) {
      size[k] = d[k].Magnitude();
      if (!(size[k] > 1.0e-12)) {
        return false;
      }
      d[k] /= size[k];
      if (k > 1) {
        d[k].Reverse();
      }
      for (int r = 1; r <= 3; ++r) {
        for (int c = 1; c <= 3; ++c) {
          m(r, c) += d[k].Coord(r) * d[k].Coord(c);
        }
      }
    }
    if (std::abs(m.Determinant()) < 1.0e-9) {
      return false; // tangent: they touch at most
    }
    const gp_Vec y(gap.XYZ().Multiplied(m.Inverted()));
    a.SetCoord(a.X() + y.Dot(d[0]) / size[0], a.Y() + y.Dot(d[1]) / size[1]);
    b.SetCoord(b.X() + y.Dot(d[2]) / size[2], b.Y() + y.Dot(d[3]) / size[3]);
    if (!std::isfinite(a.X() + a.Y() + b.X() + b.Y())) {
      return false;
    }
  }
  return false;
}

} // namespace

CrossingSearch find_crossing(const Shape& shape, const std::vector<int>& faces, double least, double fine,
                             const std::function<double(const OnFace&, const OnFace&)>& apart) {
  CrossingSearch out;
  // (A rough box does: the tight one of a plate with a thousand holes takes
  // longer than the search.)
  Bnd_Box box;
  if (faces.empty()) {
    BRepBndLib::Add(shape.occt(), box, false);
  }
  for (const int f : faces) {
    BRepBndLib::Add(shape.face(f), box, false);
  }
  const double extent = box.IsVoid() ? 0.0 : std::sqrt(box.SquareExtent());
  const double deflection = std::clamp(fine, kMeshFinest * extent, kMeshShare * extent);
  std::vector<MeshedFace> meshes;
  try {
    meshes = meshed_faces(shape, faces, TopLoc_Location(), std::max(1.0e-5, deflection), kMeshAngle);
  } catch (const Cancelled&) {
    throw;
  } catch (const std::runtime_error&) {
    // A face that cannot be cut into triangles is no fault of the shape.
    out.finished = false;
    return out;
  }
  std::vector<Triangle> triangles;
  for (std::size_t m = 0; m < meshes.size(); ++m) {
    for (const std::array<int, 3>& corners : meshes[m].triangles) {
      Triangle t;
      t.mesh = m;
      t.corners = corners;
      for (std::size_t i = 0; i < 3; ++i) {
        const int c = static_cast<int>(i) + 1;
        const std::array<double, 3> x{meshes[m].points[static_cast<std::size_t>(corners[0])].Coord(c),
                                      meshes[m].points[static_cast<std::size_t>(corners[1])].Coord(c),
                                      meshes[m].points[static_cast<std::size_t>(corners[2])].Coord(c)};
        t.box.low[i] = std::min({x[0], x[1], x[2]});
        t.box.high[i] = std::max({x[0], x[1], x[2]});
      }
      triangles.push_back(t);
    }
  }
  if (triangles.size() > kMostTriangles) {
    out.finished = false;
    return out;
  }
  const auto corners_of = [&](const Triangle& t) {
    const std::vector<gp_Pnt>& p = meshes[t.mesh].points;
    return Corners{p[static_cast<std::size_t>(t.corners[0])], p[static_cast<std::size_t>(t.corners[1])],
                   p[static_cast<std::size_t>(t.corners[2])]};
  };
  const Tree tree(triangles);
  int followed = 0;
  for (std::size_t one = 0; one < triangles.size() && !out.found && out.finished; ++one) {
    if (one % 1024 == 0) {
      throw_if_cancelled();
    }
    const Triangle& a = triangles[one];
    const Corners ca = corners_of(a);
    tree.meeting(one, [&](std::size_t other) {
      const Triangle& b = triangles[other];
      const Corners cb = corners_of(b);
      for (int k = 0; k < 6; ++k) {
        const bool of_a = k < 3;
        const Corners& from = of_a ? ca : cb;
        const Corners& into = of_a ? cb : ca;
        const auto i = static_cast<std::size_t>(k % 3);
        const std::optional<std::array<double, 3>> hit = pierced(from[i], from[(i + 1) % 3], into);
        if (!hit) {
          continue;
        }
        gp_XYZ sum(0.0, 0.0, 0.0);
        for (std::size_t c = 0; c < 3; ++c) {
          sum += into[c].XYZ() * (*hit)[c];
        }
        const gp_Pnt at(sum);
        const MeshedFace& ma = meshes[a.mesh];
        const MeshedFace& mb = meshes[b.mesh];
        gp_Pnt2d ua = of_a ? near_in(ma, a.corners, ca, at) : mixed(ma, a.corners, *hit);
        gp_Pnt2d ub = of_a ? mixed(mb, b.corners, *hit) : near_in(mb, b.corners, cb, at);
        if (!(apart({ma.index, ua}, {mb.index, ub}) > least)) {
          return true;
        }
        if (++followed > kMostFollowed) {
          out.finished = false;
          return false;
        }
        gp_Pnt met;
        if (brought_together(ma, mb, ua, ub, met) && ma.holds(ua) && mb.holds(ub) &&
            apart({ma.index, ua}, {mb.index, ub}) > least) {
          out.found = Crossing{met, {ma.index, ua}, {mb.index, ub}};
          return false;
        }
        return true;
      }
      return true;
    });
  }
  return out;
}

} // namespace mitcad::geometry::detail
