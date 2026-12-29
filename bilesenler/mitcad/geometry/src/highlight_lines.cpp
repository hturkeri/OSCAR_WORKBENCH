// SPDX-License-Identifier: MIT
// Highlight lines (highlight_lines.hpp): the zero lines of
// (B x N) . (A - Q) over each face, found on its triangles and brought onto
// the exact surface.
#include "mitcad/geometry/highlight_lines.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <map>
#include <optional>
#include <stdexcept>
#include <tuple>
#include <utility>

#include <TopLoc_Location.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_XY.hxx>

#include "meshed_faces.hpp"
#include "mitcad/geometry/cancel.hpp"
#include "mitcad/geometry/input_check.hpp"

namespace mitcad::geometry {
namespace {

// The triangles' largest turn of the normal, before they are halved.
constexpr double kAngle = 0.15;
// Halved until the distance to the light lines runs evenly within this
// share of the spacing, or there are this many triangles on a face.
constexpr double kEven = 0.05;
constexpr std::size_t kMostTriangles = 60000;
// Points of a line's pieces closer than this (mm) are one point.
constexpr double kSame = 1e-6;
// The normal runs along the light lines: no highlight told there.
constexpr double kAlong = 1e-9;

struct Node {
  gp_Pnt2d uv;
  gp_Pnt point;
  gp_Vec normal;
};

struct End {
  gp_Pnt2d uv;
  gp_Pnt point;
  gp_Vec normal;
};

using Piece = std::vector<End>;

class FaceLines {
public:
  FaceLines(const detail::MeshedFace& face, const LightRow& row, double deviation)
      : m_face(face), m_row(row), m_deviation(deviation), m_triangles(face.triangles) {
    gp_XY sum(0.0, 0.0);
    for (const gp_Pnt2d& uv : face.uv) {
      sum += uv.XY();
    }
    m_inner = sum / static_cast<double>(std::max<std::size_t>(face.uv.size(), 1));
    for (const gp_Pnt2d& uv : face.uv) {
      m_nodes.push_back(node(uv.XY()));
    }
    while (m_triangles.size() * 4 <= kMostTriangles && !even()) {
      halve();
    }
  }

  const std::vector<Node>& nodes() const { return m_nodes; }
  const std::vector<std::array<int, 3>>& triangles() const { return m_triangles; }

  // The pieces of line i's highlight, joined.
  std::vector<HighlightCurve> curves(int line) const {
    const gp_Pnt light = m_row.at(line);
    std::vector<double> value;
    value.reserve(m_nodes.size());
    for (const Node& n : m_nodes) {
      const double g = miss(n, light);
      value.push_back(std::abs(g) < kSame * 1e-3 ? 0.0 : g);
    }
    const auto zero = [&](int i) { return value[static_cast<std::size_t>(i)] == 0.0; };
    std::vector<Piece> pieces;
    // The sides the line runs along: drawn once, whichever way the value
    // goes beside them, on a face's border too.
    std::map<std::pair<int, int>, bool> sides;
    std::vector<std::array<gp_Pnt, 2>> drawn;
    for (const std::array<int, 3>& t : m_triangles) {
      std::vector<End> ends;
      bool lit = false;
      for (const int k : t) {
        lit = lit || gp_Vec(m_row.along).Crossed(at(k).normal).Magnitude() > kAlong;
      }
      if (!lit) {
        continue;
      }
      if (zero(t[0]) + zero(t[1]) + zero(t[2]) == 2) {
        const std::size_t k = !zero(t[0]) ? 1 : !zero(t[1]) ? 2 : 0;
        const std::pair<int, int> side = std::minmax(t[k], t[(k + 1) % 3]);
        auto found = sides.find(side);
        if (found == sides.end()) {
          const Node middle = node((at(side.first).uv.XY() + at(side.second).uv.XY()) * 0.5);
          const bool runs = std::abs(miss(middle, light)) < kSame * 1e-3 &&
                            at(side.first).point.Distance(at(side.second).point) > kSame;
          found = sides.emplace(side, runs).first;
          if (runs) {
            Piece piece{end(at(side.first))};
            between(end(at(side.first)), end(at(side.second)), light, 0, piece);
            piece.push_back(end(at(side.second)));
            // A closed surface's seam is a side twice.
            if (std::none_of(drawn.begin(), drawn.end(), [&](const std::array<gp_Pnt, 2>& other) {
                  return (other[0].Distance(piece.front().point) <= kSame && other[1].Distance(piece.back().point) <= kSame) ||
                         (other[1].Distance(piece.front().point) <= kSame && other[0].Distance(piece.back().point) <= kSame);
                })) {
              drawn.push_back({piece.front().point, piece.back().point});
              pieces.push_back(std::move(piece));
            }
          }
        }
        if (found->second) {
          continue;
        }
      }
      for (std::size_t k = 0; k < 3; ++k) {
        const int a = t[k];
        const int b = t[(k + 1) % 3];
        const bool over_a = value[static_cast<std::size_t>(a)] >= 0.0;
        const bool over_b = value[static_cast<std::size_t>(b)] >= 0.0;
        if (over_a != over_b) {
          // The same way round for both triangles beside the side, so that
          // both find the same point.
          ends.push_back(a < b ? crossing(a, b, light) : crossing(b, a, light));
        }
      }
      if (ends.size() != 2 || ends[0].point.Distance(ends[1].point) <= kSame) {
        continue;
      }
      Piece piece{ends[0]};
      between(ends[0], ends[1], light, 0, piece);
      piece.push_back(ends[1]);
      pieces.push_back(std::move(piece));
    }
    return joined(pieces, line);
  }

private:
  const Node& at(int i) const { return m_nodes[static_cast<std::size_t>(i)]; }

  Node node(const gp_XY& uv) const {
    Node n;
    n.uv = gp_Pnt2d(uv);
    n.point = m_face.surface->Value(uv.X(), uv.Y());
    n.normal = m_face.normal(uv.X(), uv.Y());
    if (n.normal.Magnitude() < 0.5) {
      // A pole: read beside it.
      const gp_XY beside = uv + (m_inner - uv) * 1e-5;
      n.normal = m_face.normal(beside.X(), beside.Y());
    }
    return n;
  }

  // (B x N) . (A - Q): zero where the normal line meets the light line.
  double miss(const Node& n, const gp_Pnt& light) const {
    return gp_Vec(m_row.along).Crossed(n.normal).Dot(gp_Vec(n.point, light));
  }

  bool even() const {
    const gp_Pnt lights[] = {m_row.at(0), m_row.at(m_row.count - 1)};
    for (const std::array<int, 3>& t : m_triangles) {
      for (std::size_t k = 0; k < 3; ++k) {
        const Node& a = at(t[k]);
        const Node& b = at(t[(k + 1) % 3]);
        const Node m = node((a.uv.XY() + b.uv.XY()) * 0.5);
        for (const gp_Pnt& light : lights) {
          if (std::abs(miss(m, light) - 0.5 * (miss(a, light) + miss(b, light))) > kEven * m_row.spacing) {
            return false;
          }
        }
      }
    }
    return true;
  }

  void halve() {
    std::map<std::pair<int, int>, int> middles;
    const auto middle = [&](int a, int b) {
      const std::pair<int, int> key = std::minmax(a, b);
      const auto found = middles.find(key);
      if (found != middles.end()) {
        return found->second;
      }
      m_nodes.push_back(node((at(a).uv.XY() + at(b).uv.XY()) * 0.5));
      const int made = static_cast<int>(m_nodes.size()) - 1;
      middles.emplace(key, made);
      return made;
    };
    std::vector<std::array<int, 3>> next;
    next.reserve(m_triangles.size() * 4);
    for (const std::array<int, 3>& t : m_triangles) {
      const int ab = middle(t[0], t[1]);
      const int bc = middle(t[1], t[2]);
      const int ca = middle(t[2], t[0]);
      next.push_back({t[0], ab, ca});
      next.push_back({ab, t[1], bc});
      next.push_back({ca, bc, t[2]});
      next.push_back({ab, bc, ca});
    }
    m_triangles = std::move(next);
  }

  End end(const Node& n) const { return {n.uv, n.point, n.normal}; }

  // Where the line crosses between two nodes on either side of it: halving
  // and the secant in turn (Illinois), on the exact surface.
  End crossing(int a, int b, const gp_Pnt& light) const {
    const gp_XY from = at(a).uv.XY();
    const gp_XY to = at(b).uv.XY();
    double low = 0.0;
    double high = 1.0;
    double at_low = miss(at(a), light);
    double at_high = miss(at(b), light);
    if (std::abs(at_low) < kSame * 1e-3) {
      return end(at(a));
    }
    if (std::abs(at_high) < kSame * 1e-3) {
      return end(at(b));
    }
    Node found = at(a);
    int kept = 0;
    for (int round = 0; round < 100; ++round) {
      const double t = (low * at_high - high * at_low) / (at_high - at_low);
      found = node(from + (to - from) * t);
      const double here = miss(found, light);
      if (std::abs(here) < 1e-12 || high - low < 1e-15) {
        break;
      }
      if ((here > 0.0) == (at_high > 0.0)) {
        high = t;
        at_high = here;
        at_low *= kept == 1 ? 0.5 : 1.0;
        kept = 1;
      } else {
        low = t;
        at_low = here;
        at_high *= kept == 2 ? 0.5 : 1.0;
        kept = 2;
      }
    }
    return end(found);
  }

  // The point of the line beside the middle of two of its points; none
  // where the way to it does not end near them.
  std::optional<Node> beside(const End& a, const End& b, const gp_Pnt& light) const {
    const gp_XY start = (a.uv.XY() + b.uv.XY()) * 0.5;
    const gp_XY along = b.uv.XY() - a.uv.XY();
    const double reach = along.Modulus();
    if (!(reach > 0.0)) {
      return std::nullopt;
    }
    // Square to the chord in the parameters.
    const gp_XY across(-along.Y() / reach, along.X() / reach);
    const auto value = [&](double s) { return miss(node(start + across * s), light); };
    double s0 = 0.0;
    double g0 = value(s0);
    double s1 = 0.01 * reach;
    double g1 = value(s1);
    for (int round = 0; round < 40 && std::abs(g0) > 1e-12; ++round) {
      if (g1 == g0) {
        return std::nullopt;
      }
      const double next = s0 - g0 * (s1 - s0) / (g1 - g0);
      if (!(std::abs(next) < 0.5 * reach)) {
        return std::nullopt;
      }
      s1 = s0;
      g1 = g0;
      s0 = next;
      g0 = value(s0);
      if (std::abs(s1 - s0) < 1e-15 * (1.0 + reach)) {
        break;
      }
    }
    return node(start + across * s0);
  }

  void between(const End& a, const End& b, const gp_Pnt& light, int depth, Piece& out) const {
    if (depth >= 8) {
      return;
    }
    const std::optional<Node> middle = beside(a, b, light);
    if (!middle || std::abs(miss(*middle, light)) > 1e-9) {
      return;
    }
    const gp_Pnt chord((a.point.XYZ() + b.point.XYZ()) * 0.5);
    if (middle->point.Distance(chord) <= m_deviation) {
      return;
    }
    const End m = end(*middle);
    between(a, m, light, depth + 1, out);
    out.push_back(m);
    between(m, b, light, depth + 1, out);
  }

  // The pieces joined where their ends lie on one another, across a closed
  // surface's seam too.
  std::vector<HighlightCurve> joined(const std::vector<Piece>& pieces, int line) const {
    using Cell = std::tuple<long long, long long, long long>;
    std::map<Cell, std::vector<int>> cells;
    std::vector<gp_Pnt> joints;
    std::vector<std::vector<std::pair<int, bool>>> at_joint; // piece, its end
    const auto joint = [&](const gp_Pnt& p) {
      const auto cell = [](double x) { return static_cast<long long>(std::floor(x / (10.0 * kSame))); };
      const long long x = cell(p.X());
      const long long y = cell(p.Y());
      const long long z = cell(p.Z());
      for (long long i = x - 1; i <= x + 1; ++i) {
        for (long long j = y - 1; j <= y + 1; ++j) {
          for (long long k = z - 1; k <= z + 1; ++k) {
            const auto found = cells.find({i, j, k});
            if (found == cells.end()) {
              continue;
            }
            for (const int n : found->second) {
              if (joints[static_cast<std::size_t>(n)].Distance(p) <= kSame) {
                return n;
              }
            }
          }
        }
      }
      joints.push_back(p);
      at_joint.emplace_back();
      const int made = static_cast<int>(joints.size()) - 1;
      cells[{x, y, z}].push_back(made);
      return made;
    };
    std::vector<std::array<int, 2>> ends;
    for (std::size_t i = 0; i < pieces.size(); ++i) {
      ends.push_back({joint(pieces[i].front().point), joint(pieces[i].back().point)});
      at_joint[static_cast<std::size_t>(ends[i][0])].emplace_back(static_cast<int>(i), false);
      at_joint[static_cast<std::size_t>(ends[i][1])].emplace_back(static_cast<int>(i), true);
    }
    std::vector<bool> used(pieces.size(), false);
    std::vector<HighlightCurve> out;
    const auto walk = [&](std::size_t first, bool backwards) {
      HighlightCurve curve;
      curve.line = line;
      const auto add = [&curve](const End& e) {
        curve.points.push_back(e.point);
        curve.normals.push_back(e.normal);
      };
      add(backwards ? pieces[first].back() : pieces[first].front());
      const int start = ends[first][backwards ? 1 : 0];
      std::size_t piece = first;
      bool back = backwards;
      while (true) {
        used[piece] = true;
        const Piece& p = pieces[piece];
        for (std::size_t k = 1; k < p.size(); ++k) {
          add(back ? p[p.size() - 1 - k] : p[k]);
        }
        const int reached = ends[piece][back ? 0 : 1];
        if (reached == start) {
          curve.closed = true;
          break;
        }
        // On where exactly one other piece goes on.
        const auto& there = at_joint[static_cast<std::size_t>(reached)];
        if (there.size() != 2) {
          break;
        }
        const auto& next = there[0].first == static_cast<int>(piece) ? there[1] : there[0];
        if (used[static_cast<std::size_t>(next.first)]) {
          break;
        }
        piece = static_cast<std::size_t>(next.first);
        back = next.second;
      }
      out.push_back(std::move(curve));
    };
    for (std::size_t i = 0; i < pieces.size(); ++i) {
      for (const bool backwards : {false, true}) {
        if (!used[i] && at_joint[static_cast<std::size_t>(ends[i][backwards ? 1 : 0])].size() != 2) {
          walk(i, backwards);
        }
      }
    }
    for (std::size_t i = 0; i < pieces.size(); ++i) {
      if (!used[i]) {
        walk(i, false);
      }
    }
    return out;
  }

  const detail::MeshedFace& m_face;
  const LightRow& m_row;
  double m_deviation;
  gp_XY m_inner;
  std::vector<Node> m_nodes;
  std::vector<std::array<int, 3>> m_triangles;
};

} // namespace

HighlightLines highlight_lines(const Shape& body, const std::vector<int>& faces, const LightRow& row,
                               double deviation) {
  const CheckedOperation check("highlight lines");
  if (!(deviation > 0.0) || !std::isfinite(deviation)) {
    throw std::invalid_argument("the deviation of highlight lines must be greater than zero");
  }
  if (row.count < 1 || !(row.spacing > 0.0) || !std::isfinite(row.spacing)) {
    throw std::invalid_argument("highlight lines need a light line and a spacing greater than zero");
  }
  if (std::abs(row.along.Dot(row.across)) > 1e-9) {
    throw std::invalid_argument("the light lines must be spaced square to their direction");
  }
  HighlightLines out;
  const std::vector<detail::MeshedFace> meshed =
      detail::meshed_faces(body, faces, TopLoc_Location(), deviation, kAngle);
  for (std::size_t f = 0; f < meshed.size(); ++f) {
    throw_if_cancelled();
    const FaceLines lines(meshed[f], row, deviation);
    const auto first = static_cast<std::uint32_t>(out.vertices.size());
    for (const Node& n : lines.nodes()) {
      out.vertices.push_back(n.point);
      out.normals.push_back(n.normal);
    }
    for (const std::array<int, 3>& t : lines.triangles()) {
      out.triangles.push_back({first + static_cast<std::uint32_t>(t[0]), first + static_cast<std::uint32_t>(t[1]),
                               first + static_cast<std::uint32_t>(t[2])});
    }
    out.face_triangles.push_back(static_cast<std::uint32_t>(lines.triangles().size()));
    for (int i = 0; i < row.count; ++i) {
      throw_if_cancelled();
      for (HighlightCurve& curve : lines.curves(i)) {
        curve.face = f;
        out.curves.push_back(std::move(curve));
      }
    }
  }
  return out;
}

} // namespace mitcad::geometry
