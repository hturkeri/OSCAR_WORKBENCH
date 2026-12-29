// SPDX-License-Identifier: MIT
#include "mitcad/geometry/face_blend.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <functional>
#include <limits>
#include <map>
#include <memory>
#include <set>
#include <stdexcept>
#include <utility>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAlgoAPI_Splitter.hxx>
#include <BRepBndLib.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepLib.hxx>
#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom2d_Line.hxx>
#include <GeomAPI_Interpolate.hxx>
#include <GeomAPI_ProjectPointOnCurve.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_Surface.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <NCollection_DataMap.hxx>
#include <NCollection_HArray1.hxx>
#include <NCollection_IndexedDataMap.hxx>
#include <NCollection_List.hxx>
#include <Precision.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Vertex.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Dir2d.hxx>

#include "face_select.hpp"
#include "history.hpp"
#include "self_crossing.hpp"
#include "smooth_fit.hpp"
#include "util.hpp"

namespace mitcad::geometry {
namespace {

constexpr double kGap = 1.0e-3;             // mm, a contact off its face
constexpr double kAngle = 0.05 * M_PI / 180; // rad, the blend against a face
constexpr double kRadius = 1.0e-3;          // the share a radius may be off
constexpr double kFit = 2.0e-6;             // mm, between the sections
constexpr double kOverhang = 3.0;           // radii between two ends
constexpr double kWide = 2.2;               // rad, wider arcs are of degree 4
constexpr double kFlat = 1.5e-3;            // rad, the least between the faces
constexpr double kSmooth = 0.01;             // degrees, faces that meet as one
constexpr double kTurn = 1.0e-3;            // the least a section goes ahead of its ball

using EdgeFaceMap = NCollection_IndexedDataMap<TopoDS_Shape, NCollection_List<TopoDS_Shape>, TopTools_ShapeMapHasher>;

std::string number(double value) {
  char text[32];
  std::snprintf(text, sizeof text, "%.5g", value);
  return text;
}

const char* which(int side) { return side == 0 ? "first" : "second"; }

double eased(double t) {
  t = std::clamp(t, 0.0, 1.0);
  return t * t * t * (10.0 + t * (6.0 * t - 15.0));
}

[[noreturn]] void refuse(const std::string& words, const std::string& detail, const std::vector<ErrorPlace>& places) {
  // Agents read the detail alone: it says the words too.
  throw std::invalid_argument(placed_error(words, words + " (" + detail + ")", places));
}

// The position, derivatives and unit normal of a face's surface at a point,
// the normal on the ball's side.
struct Touch {
  gp_Pnt p;
  gp_Vec du, dv;
  gp_Vec n;
  gp_Vec nu, nv; // the normal's derivatives
};

// A face the ball may roll on.
struct Support {
  int index = 0; // of the body
  TopoDS_Face face; // forward
  occ::handle<Geom_Surface> surface;
  double sign = 1.0; // the ball's side against the surface's own normal
  std::array<double, 4> range{};
  bool wraps_u = false; // closed, without a period
  bool wraps_v = false;
  std::shared_ptr<BRepTopAdaptor_FClass2d> classifier;
  std::vector<double> u_breaks; // where the surface's curvature jumps
  std::vector<double> v_breaks;

  std::array<double, 2> within(double u, double v) const {
    const auto wrap = [](double x, double low, double high) {
      const double period = high - low;
      return x < low ? x + period * std::ceil((low - x) / period) : x > high ? x - period * std::ceil((x - high) / period) : x;
    };
    return {wraps_u ? wrap(u, range[0], range[1]) : u, wraps_v ? wrap(v, range[2], range[3]) : v};
  }
  Touch at(double u, double v) const {
    const auto uv = within(u, v);
    Touch t;
    gp_Vec duu, dvv, duv;
    surface->D2(uv[0], uv[1], t.p, t.du, t.dv, duu, dvv, duv);
    gp_Vec cross = t.du.Crossed(t.dv);
    const double length = cross.Magnitude();
    if (!(length > 1.0e-14)) {
      return t;
    }
    cross /= length;
    const auto turned = [&](const gp_Vec& a, const gp_Vec& b, const gp_Vec& c, const gp_Vec& d) {
      const gp_Vec x = (a.Crossed(b) + c.Crossed(d)) / length;
      return (x - cross * x.Dot(cross)) * sign;
    };
    t.nu = turned(duu, t.dv, t.du, duv);
    t.nv = turned(duv, t.dv, t.du, dvv);
    t.n = cross * sign;
    return t;
  }
  // The largest curvature toward the ball's side.
  double hollow(double u, double v) const {
    const Touch t = at(u, v);
    const double e = t.du.Dot(t.du), f = t.du.Dot(t.dv), g = t.dv.Dot(t.dv);
    // The second form from the normal's derivatives.
    const double l = -t.nu.Dot(t.du), m = -0.5 * (t.nu.Dot(t.dv) + t.nv.Dot(t.du)), n = -t.nv.Dot(t.dv);
    const double det = e * g - f * f;
    if (!(det > 0.0)) {
      return 0.0;
    }
    const double mean = (e * n - 2.0 * f * m + g * l) / (2.0 * det);
    const double gauss = (l * n - m * m) / det;
    return mean + std::sqrt(std::max(0.0, mean * mean - gauss));
  }
  bool holds(double u, double v) const {
    const auto uv = within(u, v);
    const TopAbs_State state = classifier->Perform(gp_Pnt2d(uv[0], uv[1]), true);
    return state == TopAbs_IN || state == TopAbs_ON;
  }
  // The smooth patch of the surface the point lies in.
  int cell(double u, double v) const {
    const auto uv = within(u, v);
    const auto index = [](const std::vector<double>& breaks, double x) {
      return static_cast<int>(std::upper_bound(breaks.begin(), breaks.end(), x) - breaks.begin());
    };
    return index(u_breaks, uv[0]) * 4096 + index(v_breaks, uv[1]);
  }
};

struct Side {
  const Shape* body = nullptr;
  std::vector<Support> faces;
  double sign = 1.0; // against the oriented normals

  std::string name(int face) const {
    const NameList& names = body->face_names(faces[static_cast<std::size_t>(face)].index);
    return names.empty() ? std::string() : names.front();
  }
};

struct Contact {
  int face = 0;
  double u = 0.0;
  double v = 0.0;
  bool gone = false; // the ball has left the side's faces
};

// The ball at one place: its contacts and centre.
struct Section {
  double s = 0.0;
  std::array<Contact, 2> on;
  std::array<gp_Pnt, 2> p;
  std::array<gp_Vec, 2> n;
  gp_Pnt centre;
  double radius = 0.0;

  gp_Vec along() const {
    gp_Vec t = n[0].Crossed(n[1]);
    if (t.Magnitude() > 1.0e-12) {
      t.Normalize();
    }
    return t;
  }
  double angle() const { return n[0].Angle(n[1]); }
};

bool same_place(const Section& a, const Section& b, const std::array<Side, 2>& sides, bool cells) {
  for (std::size_t i = 0; i < 2; ++i) {
    if (a.on[i].face != b.on[i].face || a.on[i].gone != b.on[i].gone) {
      return false;
    }
    if (cells && !a.on[i].gone) {
      const Support& f = sides[i].faces[static_cast<std::size_t>(a.on[i].face)];
      if (f.cell(a.on[i].u, a.on[i].v) != f.cell(b.on[i].u, b.on[i].v)) {
        return false;
      }
    }
  }
  return true;
}

// Solves a 4 by 4 system in place; false where it is singular.
bool solve4(std::array<std::array<double, 5>, 4>& m) {
  for (std::size_t i = 0; i < 4; ++i) {
    std::size_t best = i;
    for (std::size_t k = i + 1; k < 4; ++k) {
      if (std::abs(m[k][i]) > std::abs(m[best][i])) {
        best = k;
      }
    }
    std::swap(m[i], m[best]);
    if (!(std::abs(m[i][i]) > 1.0e-13)) {
      return false;
    }
    for (std::size_t k = 0; k < 4; ++k) {
      if (k != i) {
        const double x = m[k][i] / m[i][i];
        for (std::size_t j = i; j < 5; ++j) {
          m[k][j] -= x * m[i][j];
        }
      }
    }
  }
  for (std::size_t i = 0; i < 4; ++i) {
    m[i][4] /= m[i][i];
  }
  return true;
}

class Roller {
public:
  Roller(std::array<Side, 2>& sides, double size) : m_sides(sides), m_size(size) {}

  // The ball of the radius in the plane through `o` square to `t`, near
  // the contacts of `from`, on the same faces. `sectional`: the arc of the
  // radius in the plane, tangent to both faces (a radius law), else the
  // ball itself.
  std::optional<Section> solve(const gp_Pnt& o, const gp_Dir& t, double radius, const Section& from,
                               bool sectional) const {
    Section out = from;
    out.radius = radius;
    const gp_Vec w(t);
    const gp_Vec e1(gp_Ax2(o, t).XDirection());
    const gp_Vec e2(gp_Ax2(o, t).YDirection());
    double last = std::numeric_limits<double>::infinity();
    for (int round = 0; round < 40; ++round) {
      std::array<Touch, 2> touch;
      std::array<gp_Vec, 2> normal;
      std::array<std::array<gp_Vec, 2>, 2> turn;
      for (std::size_t i = 0; i < 2; ++i) {
        const Contact& c = out.on[i];
        touch[i] = m_sides[i].faces[static_cast<std::size_t>(c.face)].at(c.u, c.v);
        normal[i] = touch[i].n;
        turn[i] = {touch[i].nu, touch[i].nv};
        if (normal[i].SquareMagnitude() < 0.5) {
          return std::nullopt;
        }
        if (sectional) {
          const gp_Vec flat = touch[i].n - w * touch[i].n.Dot(w);
          const double length = flat.Magnitude();
          if (length < 0.05) {
            return std::nullopt;
          }
          normal[i] = flat / length;
          for (gp_Vec& d : turn[i]) {
            const gp_Vec x = (d - w * d.Dot(w)) / length;
            d = x - normal[i] * x.Dot(normal[i]);
          }
        }
      }
      const gp_Pnt c0 = touch[0].p.Translated(normal[0] * radius);
      const gp_Pnt c1 = touch[1].p.Translated(normal[1] * radius);
      const gp_Vec apart(c1, c0);
      const double off = apart.Magnitude() + std::abs(gp_Vec(o, sectional ? touch[0].p : c0).Dot(w)) +
                         std::abs(gp_Vec(o, sectional ? touch[1].p : c1).Dot(w));
      const bool done = off < 1.0e-10 * std::max(1.0, m_size) || (round > 8 && off < 1.0e-8 * m_size && off >= last);
      last = off;
      out.p = {touch[0].p, touch[1].p};
      out.n = normal;
      out.centre = gp_Pnt((c0.XYZ() + c1.XYZ()) * 0.5);
      if (done) {
        return out;
      }
      std::array<std::array<double, 5>, 4> m{};
      const auto column = [&](std::size_t j, std::size_t side, const gp_Vec& dp, const gp_Vec& dn) {
        const gp_Vec dc = dp + dn * radius;
        const double sign = side == 0 ? 1.0 : -1.0;
        if (sectional) {
          m[0][j] = side == 0 ? dp.Dot(w) : 0.0;
          m[1][j] = side == 1 ? dp.Dot(w) : 0.0;
        } else {
          m[0][j] = side == 0 ? dc.Dot(w) : 0.0;
          m[1][j] = sign * dc.Dot(w);
        }
        m[2][j] = sign * dc.Dot(e1);
        m[3][j] = sign * dc.Dot(e2);
      };
      column(0, 0, touch[0].du, turn[0][0]);
      column(1, 0, touch[0].dv, turn[0][1]);
      column(2, 1, touch[1].du, turn[1][0]);
      column(3, 1, touch[1].dv, turn[1][1]);
      if (sectional) {
        m[0][4] = -gp_Vec(o, touch[0].p).Dot(w);
        m[1][4] = -gp_Vec(o, touch[1].p).Dot(w);
      } else {
        m[0][4] = -gp_Vec(o, c0).Dot(w);
        m[1][4] = -apart.Dot(w);
      }
      m[2][4] = -apart.Dot(e1);
      m[3][4] = -apart.Dot(e2);
      if (!solve4(m)) {
        return std::nullopt;
      }
      // Steps no longer than the ball.
      const double step = std::max((touch[0].du * m[0][4] + touch[0].dv * m[1][4]).Magnitude(),
                                   (touch[1].du * m[2][4] + touch[1].dv * m[3][4]).Magnitude());
      const double share = step > radius ? radius / step : 1.0;
      out.on[0].u += share * m[0][4];
      out.on[0].v += share * m[1][4];
      out.on[1].u += share * m[2][4];
      out.on[1].v += share * m[3][4];
      for (std::size_t i = 0; i < 2; ++i) {
        if (!std::isfinite(out.on[i].u) || !std::isfinite(out.on[i].v)) {
          return std::nullopt;
        }
      }
    }
    return std::nullopt;
  }

  // The same, the contacts passed on to the faces they lie on: one that
  // leaves its face goes on to the next of its side, or is gone.
  std::optional<Section> advance(const gp_Pnt& o, const gp_Dir& t, double radius, const Section& from,
                                 bool sectional) const {
    std::optional<Section> now = solve(o, t, radius, from, sectional);
    for (int pass = 0; now && pass < 4; ++pass) {
      bool moved = false;
      for (std::size_t i = 0; i < 2 && now; ++i) {
        Contact& c = now->on[i];
        if (c.gone || m_sides[i].faces[static_cast<std::size_t>(c.face)].holds(c.u, c.v)) {
          continue;
        }
        const std::optional<Contact> next = beside(i, c, now->p[i], now->n[i]);
        if (!next) {
          c.gone = true;
          continue;
        }
        Section guess = *now;
        guess.on[i] = *next;
        const std::optional<Section> onto = solve(o, t, radius, guess, sectional);
        if (!onto || !m_sides[i].faces[static_cast<std::size_t>(next->face)].holds(onto->on[i].u, onto->on[i].v)) {
          c.gone = true;
          continue;
        }
        now = onto;
        moved = true;
      }
      if (!moved) {
        break;
      }
    }
    return now;
  }

  // The contact on another face of the side at the point, or none.
  std::optional<Contact> beside(std::size_t side, const Contact& c, const gp_Pnt& p, const gp_Vec& n) const {
    std::optional<Contact> best;
    double nearest = 0.05 * m_size;
    for (int f = 0; f < static_cast<int>(m_sides[side].faces.size()); ++f) {
      if (f == c.face) {
        continue;
      }
      const Support& support = m_sides[side].faces[static_cast<std::size_t>(f)];
      GeomAPI_ProjectPointOnSurf foot(p, support.surface);
      for (int k = 1; k <= foot.NbPoints(); ++k) {
        double u = 0.0, v = 0.0;
        foot.Parameters(k, u, v);
        if (foot.Distance(k) < nearest && support.holds(u, v) && support.at(u, v).n.Dot(n) > 0.8) {
          nearest = foot.Distance(k);
          best = Contact{f, u, v, false};
        }
      }
    }
    return best;
  }

  const std::array<Side, 2>& sides() const { return m_sides; }
  double size() const { return m_size; }

private:
  std::array<Side, 2>& m_sides;
  double m_size;
};

// --- The path

// The path of the ball: a smooth curve by its length, in whose square
// planes the sections lie.
struct Spine {
  occ::handle<Geom_BSplineCurve> curve;
  double length = 0.0;
  bool closed = false;

  std::pair<gp_Pnt, gp_Dir> plane(double s) const {
    if (closed) {
      s -= length * std::floor(s / length);
    }
    gp_Pnt p;
    gp_Vec d;
    curve->D1(s, p, d);
    return {p, gp_Dir(d)};
  }
};

struct March {
  std::vector<Section> path;
  bool closed = false;
  double length = 0.0;
};

// Whether a contact left its side in the step from one section to the next
// though the side has other faces: a long step can pass over a tight arc
// between two of them, so it is taken again in shorter ones.
bool leaves_a_chain(const Section& from, const Section& to, const std::array<Side, 2>& sides) {
  for (std::size_t i = 0; i < 2; ++i) {
    if (!from.on[i].gone && to.on[i].gone && sides[i].faces.size() > 1) {
      return true;
    }
  }
  return false;
}
constexpr double kLeaving = 1.0e-3; // of the radius, the step that tells it left

double reach(const Section& a, const Section& b) { return a.centre.Distance(b.centre); }

// Rolls the constant ball from the seed one way (`way` 1 or -1), a little
// past where both contacts are gone.
std::vector<Section> roll(const Roller& roller, const Section& seed, double way, bool& closed) {
  std::vector<Section> path{seed};
  const double r = seed.radius;
  const double full = std::min(roller.size() / 60.0, std::max(0.4 * r, roller.size() / 1500.0));
  double step = 0.25 * full;
  gp_Vec along = seed.along() * way;
  double hanging = 0.0;
  bool away = false; // has been farther from the seed than a step
  int extra = 0;
  closed = false;
  while (path.size() < 20000) {
    throw_if_cancelled();
    const Section& last = path.back();
    gp_Vec t = last.along();
    if (t.Magnitude() < 0.5) {
      break;
    }
    if (t.Dot(along) < 0.0) {
      t.Reverse();
    }
    const std::optional<Section> next =
        roller.advance(last.centre.Translated(t * step), gp_Dir(t), r, last, false);
    const bool fine = next && next->along().Magnitude() > 0.5 &&
                      std::abs(next->along().Dot(t)) > std::cos(0.12) && reach(*next, last) < 1.5 * step &&
                      next->angle() > kFlat && next->angle() < M_PI - 0.01 &&
                      (step <= kLeaving * r || !leaves_a_chain(last, *next, roller.sides()));
    if (!fine) {
      step *= 0.5;
      if (step < 1.0e-4 * full) {
        break;
      }
      continue;
    }
    path.push_back(*next);
    along = t;
    // (A path much smaller than the ball is walked in small steps: it is
    // round as soon as it comes back, not after so many full steps.)
    away = away || reach(*next, seed) > 2.0 * step;
    if (next->on[0].gone || next->on[1].gone) {
      hanging += step;
      if (next->on[0].gone && next->on[1].gone) {
        if (++extra > 4) {
          break;
        }
      } else if (hanging > (kOverhang + 1.0) * r) {
        break;
      }
    } else if (away && path.size() > 8 && reach(*next, seed) < 1.01 * step && next->along().Dot(seed.along()) * way > 0.0) {
      // Round, and at the start again (the last step dropped).
      const gp_Vec back(next->centre, seed.centre);
      if (std::abs(back.Dot(t)) < 1.01 * step && (back - t * back.Dot(t)).Magnitude() < 0.1 * step + 1.0e-6) {
        closed = true;
        path.pop_back();
        while (path.size() > 8 && reach(path.back(), seed) < 0.3 * step) {
          path.pop_back();
        }
        break;
      }
    }
    step = std::min(full, step * 1.5);
  }
  return path;
}

March march(const Roller& roller, const Section& seed) {
  March out;
  out.path = roll(roller, seed, 1.0, out.closed);
  if (!out.closed) {
    bool closed = false;
    std::vector<Section> back = roll(roller, seed, -1.0, closed);
    if (!closed) {
      std::reverse(back.begin(), back.end());
      back.pop_back();
      back.insert(back.end(), out.path.begin(), out.path.end());
      out.path = std::move(back);
    }
  }
  for (std::size_t i = 0; i + 1 < out.path.size(); ++i) {
    out.length += reach(out.path[i], out.path[i + 1]);
  }
  return out;
}

occ::handle<Geom_BSplineCurve> through(const std::vector<gp_Pnt>& points, const std::vector<double>& at) {
  const int n = static_cast<int>(points.size());
  auto p = new NCollection_HArray1<gp_Pnt>(1, n);
  auto t = new NCollection_HArray1<double>(1, n);
  for (int i = 0; i < n; ++i) {
    p->SetValue(i + 1, points[static_cast<std::size_t>(i)]);
    t->SetValue(i + 1, at[static_cast<std::size_t>(i)]);
  }
  GeomAPI_Interpolate interpolate(p, t, false, 1.0e-12);
  interpolate.Perform();
  if (!interpolate.IsDone()) {
    throw std::runtime_error("the ball's path could not be made");
  }
  return interpolate.Curve();
}

Spine spine_of(const March& marched) {
  // Every few of the marched points, the closed path carried on over its
  // start.
  std::vector<gp_Pnt> centres;
  for (const Section& section : marched.path) {
    centres.push_back(section.centre);
  }
  if (centres.size() < 3) {
    throw std::invalid_argument("the ball's path along the faces is too short");
  }
  const std::size_t round = centres.size();
  constexpr std::size_t kOver = 6;
  std::vector<gp_Pnt> points = centres;
  std::size_t before = 0;
  if (marched.closed) {
    points.clear();
    before = kOver;
    for (std::size_t i = 0; i < round + 2 * kOver + 1; ++i) {
      points.push_back(centres[(i + round * kOver - kOver) % round]);
    }
  }
  std::vector<double> at{0.0};
  for (std::size_t i = 0; i + 1 < points.size(); ++i) {
    at.push_back(at.back() + std::max(1.0e-9, points[i].Distance(points[i + 1])));
  }
  occ::handle<Geom_BSplineCurve> curve;
  constexpr std::array<double, 4> nodes{-0.8611363115940526, -0.3399810435848563, 0.3399810435848563, 0.8611363115940526};
  constexpr std::array<double, 4> weights{0.3478548451374538, 0.6521451548625461, 0.6521451548625461, 0.3478548451374538};
  for (int pass = 0; pass < 4; ++pass) {
    curve = through(points, at);
    // By length.
    std::vector<double> exact{0.0};
    for (std::size_t i = 0; i + 1 < at.size(); ++i) {
      const double half = 0.5 * (at[i + 1] - at[i]);
      double length = 0.0;
      for (std::size_t k = 0; k < nodes.size(); ++k) {
        gp_Pnt p;
        gp_Vec d;
        curve->D1(at[i] + half * (1.0 + nodes[k]), p, d);
        length += weights[k] * half * d.Magnitude();
      }
      exact.push_back(exact.back() + length);
    }
    at = std::move(exact);
  }
  const double origin = at[before];
  for (double& t : at) {
    t -= origin;
  }
  Spine spine;
  spine.curve = through(points, at);
  spine.closed = marched.closed;
  spine.length = marched.closed ? at[before + round] : at.back();
  return spine;
}

// --- Along the path

// The law of the radius over the path's part the blend covers.
struct Law {
  std::vector<BlendRadius> at; // rising positions, at least one
  bool smooth = false;
  double from = 0.0; // where position 0 lies on the path
  double length = 1.0;
  bool reverse = false;

  double position(double s) const {
    const double x = (s - from) / length;
    return reverse ? 1.0 - x : x;
  }
  double operator()(double s) const {
    const double x = position(s);
    if (at.size() == 1) {
      return at.front().radius;
    }
    if (x <= at.front().position) {
      return beyond(x, at[0], at[1]);
    }
    for (std::size_t k = 0; k + 1 < at.size(); ++k) {
      if (x <= at[k + 1].position) {
        const double t = (x - at[k].position) / (at[k + 1].position - at[k].position);
        return at[k].radius + (at[k + 1].radius - at[k].radius) * (smooth ? eased(t) : t);
      }
    }
    return beyond(x, at.back(), at[at.size() - 2]);
  }
  // The radius past the law's outer positions: it holds on, and past the
  // path's own ends (a slanted end of the blend reaches a little over them)
  // an even law goes on as it came, without a corner there.
  double beyond(double x, const BlendRadius& end, const BlendRadius& inner) const {
    if (smooth || !at_end(end)) {
      return end.radius;
    }
    const double slope = (end.radius - inner.radius) / (end.position - inner.position);
    return std::clamp(end.radius + slope * (x - end.position), 0.5 * end.radius, 2.0 * end.radius);
  }
  static bool at_end(const BlendRadius& r) { return r.position < 1.0e-6 || r.position > 1.0 - 1.0e-6; }
  double mean() const {
    double sum = at.front().radius * at.front().position + at.back().radius * (1.0 - at.back().position);
    for (std::size_t k = 0; k + 1 < at.size(); ++k) {
      sum += 0.5 * (at[k].radius + at[k + 1].radius) * (at[k + 1].position - at[k].position);
    }
    return sum;
  }
  // Where the radius' slope jumps, on the path.
  std::vector<double> corners() const {
    std::vector<double> out;
    for (const BlendRadius& r : at) {
      if (at.size() > 1 && (smooth || !at_end(r))) {
        const double x = reverse ? 1.0 - r.position : r.position;
        out.push_back(from + length * x);
      }
    }
    std::sort(out.begin(), out.end());
    return out;
  }
};

// Where something changes along the path: the sections just before and
// just after.
struct Event {
  double s = 0.0;
  Section before;
  Section after;
};

// The sections along the path.
class Track {
public:
  Track(const Roller& roller, const Spine& spine, const Law& law, bool sectional)
      : m_roller(roller), m_spine(spine), m_law(law), m_sectional(sectional) {}

  std::optional<Section> advance(double s, const Section& from) const {
    const auto [o, t] = m_spine.plane(s);
    std::optional<Section> out = m_roller.advance(o, t, m_law(s), from, m_sectional);
    if (out) {
      out->s = s;
    }
    return out;
  }
  std::optional<Section> hold(double s, const Section& from) const {
    const auto [o, t] = m_spine.plane(s);
    std::optional<Section> out = m_roller.solve(o, t, m_law(s), from, m_sectional);
    if (out) {
      out->s = s;
    }
    return out;
  }

  // Walks the whole path from a section of the constant ball at `s0`.
  void walk(const Section& start, double s0, int steps) {
    // The start's radius reached little by little.
    Section now = start;
    const double wanted = m_law(s0);
    const auto [o, t] = m_spine.plane(s0);
    constexpr int kParts = 12;
    for (int k = 0; k <= kParts; ++k) {
      const double r = start.radius + (wanted - start.radius) * k / kParts;
      std::optional<Section> next = m_roller.advance(o, t, r, now, m_sectional);
      if (!next) {
        refuse("no ball of the radius asked for touches both faces in the middle of the blend",
               "radius " + number(r) + " mm", {point_place(now.p[0]), point_place(now.p[1])});
      }
      now = *next;
    }
    now.s = s0;
    m_nodes = {now};
    const double h = m_spine.length / steps;
    const auto go = [&](double end, double way) {
      std::vector<Section> path;
      Section last = now;
      double step = h;
      while (way * (end - last.s) > 1.0e-9 * m_spine.length) {
        throw_if_cancelled();
        const double to = way > 0.0 ? std::min(end, last.s + step) : std::max(end, last.s - step);
        const std::optional<Section> next = advance(to, last);
        const bool fine = next && next->p[0].Distance(last.p[0]) < 3.0 * step + 0.5 * m_law(to) &&
                          next->p[1].Distance(last.p[1]) < 3.0 * step + 0.5 * m_law(to) && next->angle() > 0.5 * kFlat &&
                          next->angle() < M_PI - 0.005 &&
                          (step <= kLeaving * m_law(to) || !leaves_a_chain(last, *next, m_roller.sides()));
        if (!fine) {
          step *= 0.5;
          if (step < 1.0e-5 * h) {
            (way > 0.0 ? m_stopped_after : m_stopped_before) = last;
            break;
          }
          continue;
        }
        path.push_back(*next);
        if (next->on[0].gone && next->on[1].gone && !m_spine.closed) {
          break;
        }
        last = *next;
        step = std::min(h, 2.0 * step);
      }
      return path;
    };
    if (m_spine.closed) {
      // (Started at 0.)
      const std::vector<Section> ahead = go(m_spine.length, 1.0);
      m_nodes.insert(m_nodes.end(), ahead.begin(), ahead.end());
      return;
    }
    std::vector<Section> back = go(0.0, -1.0);
    const std::vector<Section> ahead = go(m_spine.length, 1.0);
    std::reverse(back.begin(), back.end());
    back.push_back(now);
    back.insert(back.end(), ahead.begin(), ahead.end());
    m_nodes = std::move(back);
  }

  const std::vector<Section>& nodes() const { return m_nodes; }
  const std::optional<Section>& stopped_before() const { return m_stopped_before; }
  const std::optional<Section>& stopped_after() const { return m_stopped_after; }

  // The changes of face, of smooth patch and the leaving of the faces.
  // False where there are too many (a contact that runs along a line of
  // its face where the patches meet).
  bool find_events(bool cells) {
    m_events.clear();
    const std::array<Side, 2>& sides = m_roller.sides();
    // From inside the path outward, so that a contact once gone stays so.
    std::size_t middle = 0;
    while (middle + 1 < m_nodes.size() && (m_nodes[middle].on[0].gone || m_nodes[middle].on[1].gone)) {
      ++middle;
    }
    const auto between = [&](const Section& from, const Section& to, bool forward) {
      Section low = from;
      for (int guard = 0; guard < 12 && !same_place(low, to, sides, cells); ++guard) {
        Section high = to;
        for (int k = 0; k < 60 && std::abs(high.s - low.s) > 1.0e-10 * m_spine.length; ++k) {
          const std::optional<Section> mid = advance(0.5 * (low.s + high.s), low);
          if (!mid) {
            break;
          }
          if (same_place(*mid, low, sides, cells)) {
            low = *mid;
          } else {
            high = *mid;
          }
        }
        Event event;
        event.s = 0.5 * (low.s + high.s);
        event.before = forward ? low : high;
        event.after = forward ? high : low;
        for (std::size_t i = 0; i < 2; ++i) {
          if (low.on[i].gone != high.on[i].gone) {
            if (const std::optional<double> exact = at_border(low, i)) {
              event.s = *exact;
            }
          }
        }
        m_events.push_back(event);
        low = high;
      }
    };
    for (std::size_t i = middle; i + 1 < m_nodes.size(); ++i) {
      between(m_nodes[i], m_nodes[i + 1], true);
      if (m_events.size() > 400) {
        return false;
      }
    }
    for (std::size_t i = middle; i > 0; --i) {
      between(m_nodes[i], m_nodes[i - 1], false);
      if (m_events.size() > 400) {
        return false;
      }
    }
    std::sort(m_events.begin(), m_events.end(), [](const Event& a, const Event& b) { return a.s < b.s; });
    return true;
  }
  const std::vector<Event>& events() const { return m_events; }

  // The section at a place, both contacts on the faces given.
  Section at(double s, const std::array<int, 2>& faces) const {
    const Section* nearest = nullptr;
    const auto look = [&](const Section& node) {
      if (node.on[0].face == faces[0] && node.on[1].face == faces[1] &&
          (nearest == nullptr || std::abs(node.s - s) < std::abs(nearest->s - s))) {
        nearest = &node;
      }
    };
    const auto from = std::lower_bound(m_nodes.begin(), m_nodes.end(), s,
                                       [](const Section& node, double at_s) { return node.s < at_s; });
    const auto i = from - m_nodes.begin();
    for (std::ptrdiff_t k = std::max<std::ptrdiff_t>(0, i - 3);
         k < std::min<std::ptrdiff_t>(static_cast<std::ptrdiff_t>(m_nodes.size()), i + 3); ++k) {
      look(m_nodes[static_cast<std::size_t>(k)]);
    }
    for (const Event& event : m_events) {
      look(event.before);
      look(event.after);
    }
    if (nearest == nullptr) {
      throw std::runtime_error("the ball's sections were lost along its path");
    }
    if (const std::optional<Section> found = hold(s, *nearest)) {
      return *found;
    }
    // In steps.
    Section now = *nearest;
    const double start = now.s;
    for (int k = 1; k <= 16; ++k) {
      const std::optional<Section> next = hold(start + (s - start) * k / 16, now);
      if (!next) {
        refuse("the ball cannot go on along the faces here; its radius does not fit between them",
               "the section at " + number(s) + " mm along the path has no solution",
               {point_place(now.p[0]), point_place(now.p[1])});
      }
      now = *next;
    }
    return now;
  }

  bool sectional() const { return m_sectional; }

private:
  // Where the contact crosses the border of its face, from a section close
  // before it.
  std::optional<double> at_border(const Section& near, std::size_t side) const {
    const Support& support = m_roller.sides()[side].faces[static_cast<std::size_t>(near.on[side].face)];
    std::optional<double> best;
    double least = 1.0e-3;
    for (TopExp_Explorer it(support.face, TopAbs_EDGE); it.More(); it.Next()) {
      const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
      if (BRep_Tool::Degenerated(edge)) {
        continue;
      }
      const BRepAdaptor_Curve curve(edge);
      double t = 0.0;
      double off = std::numeric_limits<double>::infinity();
      constexpr int kSteps = 64;
      for (int i = 0; i <= kSteps; ++i) {
        const double x = curve.FirstParameter() + (curve.LastParameter() - curve.FirstParameter()) * i / kSteps;
        const double d = curve.Value(x).Distance(near.p[side]);
        if (d < off) {
          off = d;
          t = x;
        }
      }
      // The place on the edge nearest, then the crossing.
      double s = near.s;
      Section here = near;
      for (int round = 0; round < 30; ++round) {
        const std::optional<Section> now = hold(s, here);
        const double h = 1.0e-5 * m_spine.length;
        const std::optional<Section> ahead = hold(s + h, here);
        const std::optional<Section> behind = hold(s - h, here);
        if (!now || !ahead || !behind) {
          break;
        }
        here = *now;
        const gp_Vec ds = gp_Vec(behind->p[side], ahead->p[side]) / (2.0 * h);
        gp_Pnt q;
        gp_Vec dt;
        curve.D1(t, q, dt);
        const gp_Vec gap(here.p[side], q);
        const double a = ds.Dot(ds), b = -ds.Dot(dt), c = dt.Dot(dt);
        const double det = a * c - b * b;
        if (!(det > 1.0e-12 * a * c)) {
          break;
        }
        const double x = gap.Dot(ds), y = -gap.Dot(dt);
        const double step_s = (x * c - y * b) / det;
        const double step_t = (a * y - b * x) / det;
        s += std::clamp(step_s, -0.01 * m_spine.length, 0.01 * m_spine.length);
        t = std::clamp(t + step_t, curve.FirstParameter(), curve.LastParameter());
        if (std::abs(step_s) < 1.0e-11 * m_spine.length) {
          break;
        }
      }
      gp_Pnt q = curve.Value(t);
      const double gap = q.Distance(here.p[side]);
      if (gap < least && std::abs(s - near.s) < 1.0e-3 * m_spine.length) {
        least = std::max(gap, 1.0e-9);
        best = s;
      }
    }
    return best;
  }

  const Roller& m_roller;
  const Spine& m_spine;
  const Law& m_law;
  bool m_sectional = false;
  std::vector<Section> m_nodes;
  std::vector<Event> m_events;
  std::optional<Section> m_stopped_before;
  std::optional<Section> m_stopped_after;
};

// --- The seed

struct Cloud {
  struct Point {
    int face = 0;
    double u = 0.0, v = 0.0;
    gp_Pnt p;
    gp_Vec n;
  };
  std::vector<Point> points;
};

Cloud cloud_of(const Side& side, int most) {
  Cloud cloud;
  const int steps = std::clamp(static_cast<int>(std::sqrt(most / static_cast<double>(side.faces.size()))), 8, 48);
  for (int f = 0; f < static_cast<int>(side.faces.size()); ++f) {
    const Support& support = side.faces[static_cast<std::size_t>(f)];
    for (int i = 0; i < steps; ++i) {
      for (int j = 0; j < steps; ++j) {
        Cloud::Point point;
        point.face = f;
        point.u = support.range[0] + (support.range[1] - support.range[0]) * (i + 0.5) / steps;
        point.v = support.range[2] + (support.range[3] - support.range[2]) * (j + 0.5) / steps;
        if (!support.holds(point.u, point.v)) {
          continue;
        }
        const Touch t = support.at(point.u, point.v);
        if (t.n.SquareMagnitude() < 0.5) {
          continue;
        }
        point.p = t.p;
        point.n = t.n;
        cloud.points.push_back(point);
      }
    }
  }
  return cloud;
}

// The points of a side nearest to where balls that touch the other side at
// the cloud's points have their centres.
Cloud opposite(const Side& side, const Cloud& other, double radius) {
  Cloud cloud;
  constexpr std::size_t kMost = 2000; // projections
  const std::size_t stride = 1 + other.points.size() * side.faces.size() / kMost;
  for (std::size_t k = 0; k < other.points.size(); k += stride) {
    const gp_Pnt centre = other.points[k].p.Translated(other.points[k].n * radius);
    Cloud::Point best;
    double nearest = std::numeric_limits<double>::infinity();
    for (int f = 0; f < static_cast<int>(side.faces.size()); ++f) {
      const Support& support = side.faces[static_cast<std::size_t>(f)];
      GeomAPI_ProjectPointOnSurf foot(centre, support.surface);
      for (int i = 1; i <= foot.NbPoints(); ++i) {
        double u = 0.0, v = 0.0;
        foot.Parameters(i, u, v);
        if (foot.Distance(i) < nearest && support.holds(u, v)) {
          const Touch t = support.at(u, v);
          if (t.n.SquareMagnitude() > 0.5) {
            nearest = foot.Distance(i);
            best = {f, u, v, t.p, t.n};
          }
        }
      }
    }
    if (std::isfinite(nearest)) {
      cloud.points.push_back(best);
    }
  }
  return cloud;
}

Cloud joined(Cloud one, const Cloud& other) {
  one.points.insert(one.points.end(), other.points.begin(), other.points.end());
  return one;
}

// 1 where most of the other faces lie on the front of a side's faces.
double facing(const Cloud& side, const Cloud& other) {
  int front = 0;
  int back = 0;
  for (const Cloud::Point& q : other.points) {
    const Cloud::Point* nearest = nullptr;
    double least = std::numeric_limits<double>::infinity();
    for (const Cloud::Point& p : side.points) {
      const double d = p.p.SquareDistance(q.p);
      if (d < least) {
        least = d;
        nearest = &p;
      }
    }
    if (nearest != nullptr) {
      const double height = gp_Vec(nearest->p, q.p).Dot(nearest->n);
      ++(height > 0.0 ? front : back);
    }
  }
  return front >= back ? 1.0 : -1.0;
}

struct Seeds {
  std::vector<Section> found;
  double nearest = 0.0; // the faces' distance, between points of them
  bool flat = false;    // the faces run on into each other without an angle
};

Seeds seeds_of(const Roller& roller, const std::array<Cloud, 2>& clouds, double radius) {
  struct Pair {
    double off = 0.0;
    std::size_t a = 0, b = 0;
  };
  Seeds seeds;
  std::vector<Pair> pairs;
  seeds.nearest = std::numeric_limits<double>::infinity();
  for (std::size_t a = 0; a < clouds[0].points.size(); ++a) {
    const gp_Pnt c = clouds[0].points[a].p.Translated(clouds[0].points[a].n * radius);
    Pair best{std::numeric_limits<double>::infinity(), a, 0};
    for (std::size_t b = 0; b < clouds[1].points.size(); ++b) {
      const Cloud::Point& q = clouds[1].points[b];
      const double d = c.SquareDistance(q.p.Translated(q.n * radius));
      if (d < best.off) {
        best.off = d;
        best.b = b;
      }
      seeds.nearest = std::min(seeds.nearest, clouds[0].points[a].p.SquareDistance(q.p));
    }
    pairs.push_back(best);
  }
  seeds.nearest = std::sqrt(seeds.nearest);
  std::sort(pairs.begin(), pairs.end(), [](const Pair& x, const Pair& y) { return x.off < y.off; });
  int tried = 0;
  int flat = 0;
  for (const Pair& pair : pairs) {
    if (++tried > 400 || seeds.found.size() >= 60) {
      break;
    }
    const Cloud::Point& a = clouds[0].points[pair.a];
    const Cloud::Point& b = clouds[1].points[pair.b];
    Section guess;
    guess.on[0] = {a.face, a.u, a.v, false};
    guess.on[1] = {b.face, b.u, b.v, false};
    guess.n = {a.n, b.n};
    if (guess.along().Magnitude() < 0.5 || a.n.Crossed(b.n).Magnitude() < kFlat) {
      flat += a.n.Dot(b.n) > 0.0 ? 1 : 0;
      continue;
    }
    const gp_Pnt middle((a.p.Translated(a.n * radius).XYZ() + b.p.Translated(b.n * radius).XYZ()) * 0.5);
    const std::optional<Section> ball = roller.advance(middle, gp_Dir(guess.along()), radius, guess, false);
    if (!ball || ball->on[0].gone || ball->on[1].gone || ball->along().Magnitude() < 0.5 || ball->angle() < kFlat ||
        ball->angle() > M_PI - 0.01) {
      continue;
    }
    seeds.found.push_back(*ball);
  }
  seeds.flat = 2 * flat > tried;
  return seeds;
}

// --- The surface

// The poles of a section, each times its weight, then the weight: an arc
// (or a conic) from the first contact to the second.
void section_poles(const Section& section, int degree, const std::optional<double>& rho, double* out) {
  const gp_XYZ c = section.centre.XYZ();
  const double r = section.radius;
  gp_XYZ d1 = section.p[0].XYZ() - c;
  gp_XYZ d2 = section.p[1].XYZ() - c;
  d1.Normalize();
  d2.Normalize();
  gp_XYZ e = d1 + d2;
  e.Normalize();
  gp_XYZ f = d1 - e * d1.Dot(e);
  if (f.Modulus() > 1.0e-14) {
    f.Normalize();
  }
  const double angle = 2.0 * std::atan2(d1.Dot(f), d1.Dot(e));
  const auto put = [&](int k, const gp_XYZ& weighted, double weight) {
    out[4 * k] = weighted.X();
    out[4 * k + 1] = weighted.Y();
    out[4 * k + 2] = weighted.Z();
    out[4 * k + 3] = weight;
  };
  if (rho) {
    const double w = *rho / (1.0 - *rho);
    const gp_XYZ apex = c + e * (r / std::cos(angle / 2.0));
    put(0, section.p[0].XYZ(), 1.0);
    put(1, apex * w, w);
    put(2, section.p[1].XYZ(), 1.0);
    return;
  }
  if (degree == 2) {
    const double w = std::cos(angle / 2.0);
    put(0, section.p[0].XYZ(), 1.0);
    put(1, c * w + e * r, w);
    put(2, section.p[1].XYZ(), 1.0);
    return;
  }
  // The square of a parabola in the complex plane over its own size: an
  // arc of any angle below a full turn, its weights far from zero.
  const double q = angle / 4.0;
  const double m = 2.0 - std::cos(q);
  const std::array<double, 5> x{std::cos(2 * q), std::cos(q) * m, (2.0 + 4.0 * m * m) / 6.0, std::cos(q) * m, std::cos(2 * q)};
  const std::array<double, 5> y{std::sin(2 * q), std::sin(q) * m, 0.0, -std::sin(q) * m, -std::sin(2 * q)};
  const std::array<double, 5> w{1.0, m * std::cos(q), (2.0 * std::cos(2 * q) + 4.0 * m * m) / 6.0, m * std::cos(q), 1.0};
  for (int k = 0; k < 5; ++k) {
    const auto i = static_cast<std::size_t>(k);
    put(k, c * w[i] + (e * x[i] + f * y[i]) * r, w[i]);
  }
  put(0, section.p[0].XYZ(), 1.0);
  put(4, section.p[1].XYZ(), 1.0);
}

gp_Pnt section_point(const double* poles, int degree, double t) {
  static constexpr std::array<std::array<double, 5>, 2> binomials{{{1, 2, 1, 0, 0}, {1, 4, 6, 4, 1}}};
  const auto& c = binomials[degree == 2 ? 0 : 1];
  gp_XYZ sum(0, 0, 0);
  double weight = 0.0;
  for (int k = 0; k <= degree; ++k) {
    const double b = c[static_cast<std::size_t>(k)] * std::pow(t, k) * std::pow(1.0 - t, degree - k);
    sum += gp_XYZ(poles[4 * k], poles[4 * k + 1], poles[4 * k + 2]) * b;
    weight += poles[4 * k + 3] * b;
  }
  return gp_Pnt(sum / weight);
}

// One face of the blend: the ball on one face of each side.
struct Patch {
  double from = 0.0;
  double to = 0.0;
  std::array<int, 2> faces{};
  occ::handle<Geom_BSplineSurface> surface; // s along, 0 to 1 across
  TopoDS_Face face;
};

void fit_patch(Patch& patch, const Track& track, int degree, const std::optional<double>& rho,
               const std::vector<double>& soft_corners) {
  const int width = 4 * (degree + 1);
  std::vector<detail::FitBreak> breaks;
  for (const double s : soft_corners) {
    breaks.push_back({s, 2});
  }
  const detail::FittedValues fitted = detail::fit_values(
      [&](double s, double* out) { section_poles(track.at(s, patch.faces), degree, rho, out); }, width,
      [&](const double* a, const double* b) {
        double worst = 0.0;
        for (const double t : {0.0, 0.3, 0.5, 0.7, 1.0}) {
          worst = std::max(worst, section_point(a, degree, t).Distance(section_point(b, degree, t)));
        }
        return worst;
      },
      detail::FitKnots(5, patch.from, patch.to, breaks, 2), {kFit, 400});
  const int n = fitted.knots.poles();
  NCollection_Array2<gp_Pnt> poles(1, n, 1, degree + 1);
  NCollection_Array2<double> weights(1, n, 1, degree + 1);
  for (int i = 0; i < n; ++i) {
    for (int k = 0; k <= degree; ++k) {
      const double* at = fitted.values.data() + static_cast<std::ptrdiff_t>(i * width + 4 * k);
      const double w = at[3];
      if (!(w > 1.0e-6)) {
        throw std::runtime_error("the blend's sections could not be joined");
      }
      poles.SetValue(i + 1, k + 1, gp_Pnt(at[0] / w, at[1] / w, at[2] / w));
      weights.SetValue(i + 1, k + 1, w);
    }
  }
  NCollection_Array1<double> uk(1, fitted.knots.spans() + 1);
  NCollection_Array1<int> um(1, fitted.knots.spans() + 1);
  for (int i = 0; i <= fitted.knots.spans(); ++i) {
    uk.SetValue(i + 1, fitted.knots.knots()[static_cast<std::size_t>(i)]);
    um.SetValue(i + 1, fitted.knots.multiplicities()[static_cast<std::size_t>(i)]);
  }
  NCollection_Array1<double> vk(1, 2);
  NCollection_Array1<int> vm(1, 2);
  vk.SetValue(1, 0.0);
  vk.SetValue(2, 1.0);
  vm.SetValue(1, degree + 1);
  vm.SetValue(2, degree + 1);
  patch.surface = new Geom_BSplineSurface(poles, weights, uk, vk, um, vm, 5, degree);
}

// --- Its borders

// Where a blend begins or ends: on each side the place on the path.
struct Ending {
  std::array<double, 2> s{};
  bool slanted() const { return s[0] != s[1]; }
  double at(double v) const { return s[0] + (s[1] - s[0]) * v; }
};

// The corners of a patch's part between the endings, in (s, v) against the
// clock, each with the border that leaves it.
enum class Border { First, Second, From, To, Start, Finish };
struct Corner {
  double s = 0.0;
  double v = 0.0;
  Border border = Border::First;
};

std::vector<Corner> clipped(const Patch& patch, const Ending& start, const Ending& finish) {
  std::vector<Corner> polygon{{patch.from, 0.0, Border::First},
                              {patch.to, 0.0, Border::To},
                              {patch.to, 1.0, Border::Second},
                              {patch.from, 1.0, Border::From}};
  const auto clip = [&](const Ending& line, double way, Border name) {
    if (!line.slanted()) {
      return;
    }
    const auto off = [&](const Corner& c) { return way * (c.s - line.at(c.v)); };
    const double least = 1.0e-9 * std::max(1.0, std::abs(patch.to));
    std::vector<Corner> out;
    for (std::size_t i = 0; i < polygon.size(); ++i) {
      const Corner& a = polygon[i];
      const Corner& b = polygon[(i + 1) % polygon.size()];
      const double fa = off(a);
      const double fb = off(b);
      const bool a_in = fa >= -least;
      const bool b_in = fb >= -least;
      if (a_in) {
        out.push_back(a);
      }
      if (a_in != b_in) {
        const double t = fa / (fa - fb);
        Corner c{a.s + (b.s - a.s) * t, a.v + (b.v - a.v) * t, a_in ? name : a.border};
        if (a_in && std::abs(t) < 1.0e-12) {
          out.back().border = name;
        } else {
          out.push_back(c);
        }
      }
    }
    polygon = std::move(out);
  };
  clip(start, 1.0, Border::Start);
  clip(finish, -1.0, Border::Finish);
  // Corners that fell together.
  std::vector<Corner> kept;
  for (std::size_t i = 0; i < polygon.size(); ++i) {
    const Corner& a = polygon[i];
    const Corner& b = polygon[(i + 1) % polygon.size()];
    if (std::abs(a.s - b.s) > 1.0e-7 || std::abs(a.v - b.v) > 1.0e-7) {
      kept.push_back(a);
    }
  }
  return kept;
}

// The vertices of the result, found by their places.
class Corners {
public:
  void take(const TopoDS_Vertex& vertex) {
    if (std::none_of(m_vertices.begin(), m_vertices.end(), [&](const TopoDS_Vertex& v) { return v.IsSame(vertex); })) {
      m_vertices.push_back(TopoDS::Vertex(vertex.Oriented(TopAbs_FORWARD)));
    }
  }
  TopoDS_Vertex at(const gp_Pnt& p) {
    const TopoDS_Vertex* best = nullptr;
    double least = 2.0e-4;
    for (const TopoDS_Vertex& v : m_vertices) {
      const double d = BRep_Tool::Pnt(v).Distance(p);
      if (d < least) {
        least = d;
        best = &v;
      }
    }
    BRep_Builder builder;
    if (best != nullptr) {
      builder.UpdateVertex(*best, least + Precision::Confusion());
      return *best;
    }
    TopoDS_Vertex made;
    builder.MakeVertex(made, p, Precision::Confusion());
    m_vertices.push_back(made);
    return made;
  }

private:
  std::vector<TopoDS_Vertex> m_vertices;
};

TopoDS_Edge edge_between(const occ::handle<Geom_Curve>& curve, double first, double last, Corners& corners) {
  BRep_Builder builder;
  TopoDS_Edge edge;
  builder.MakeEdge(edge, curve, Precision::Confusion());
  builder.Range(edge, first, last);
  builder.Add(edge, corners.at(curve->Value(first)).Oriented(TopAbs_FORWARD));
  builder.Add(edge, corners.at(curve->Value(last)).Oriented(TopAbs_REVERSED));
  return edge;
}

void lay_on(const TopoDS_Edge& edge, const occ::handle<Geom2d_Curve>& on, const occ::handle<Geom_BSplineSurface>& surface) {
  double first = 0.0, last = 0.0;
  const occ::handle<Geom_Curve> curve = BRep_Tool::Curve(edge, first, last);
  double off = 0.0;
  // (Often enough to see the ripples of a curve fitted span by span: what is
  // missed between two places would lie outside the edge's tolerance.)
  const occ::handle<Geom_BSplineCurve> spline = occ::down_cast<Geom_BSplineCurve>(curve);
  const int steps = std::clamp(spline.IsNull() ? 60 : 12 * (spline->NbKnots() - 1), 240, 6000);
  for (int i = 0; i <= steps; ++i) {
    const double t = first + (last - first) * i / steps;
    const gp_Pnt2d uv = on->Value(t);
    off = std::max(off, curve->Value(t).Distance(surface->Value(uv.X(), uv.Y())));
  }
  if (off > 5.0 * kGap) {
    throw std::runtime_error("an edge of the blend came off it by " + number(off) + " mm");
  }
  BRep_Builder builder;
  builder.UpdateEdge(edge, on, surface, TopLoc_Location(), std::max(BRep_Tool::Tolerance(edge), off * 1.1 + 1.0e-7));
  for (TopExp_Explorer it(edge, TopAbs_VERTEX); it.More(); it.Next()) {
    builder.UpdateVertex(TopoDS::Vertex(it.Current()), BRep_Tool::Tolerance(edge) * 1.01);
  }
}

// The faces of a body after the cut along the contacts, those beyond them
// gone.
struct Cut {
  struct Piece {
    TopoDS_Face face;
    NameList names;
  };
  std::vector<Piece> pieces;
  std::vector<Shape::NamedOpenEdge> open_edges;
};

// A contact's edges on one side: per patch the parts of it after the cut.
struct ContactEdges {
  std::vector<TopoDS_Edge> whole;              // per patch, null for none
  std::vector<std::vector<TopoDS_Edge>> parts; // per patch, by s
};

class Blender {
public:
  Blender(const std::string& feature, const FaceBlend& asked) : m_feature(feature), m_asked(asked) {}

  FaceBlendResult run() {
    check();
    gather();
    const double mean = m_law.mean();
    choose_sides();
    m_roller = std::make_unique<Roller>(m_sides, m_size);
    path(mean);
    sections(mean);
    endings();
    surfaces();
    check_fit();
    verify();
    check_turn();
    if (m_trim_refusal) {
      // (Only now: what the blend without trimming is refused for says more.)
      std::rethrow_exception(m_trim_refusal);
    }
    return assemble();
  }

private:
  void check() {
    if (m_asked.radii.empty()) {
      throw std::invalid_argument("the blend has no radius");
    }
    double before = -1.0;
    for (const BlendRadius& r : m_asked.radii) {
      if (!(r.radius > 0.0) || !std::isfinite(r.radius)) {
        throw std::invalid_argument("a radius of the blend must be greater than zero, got " + number(r.radius));
      }
      if (m_asked.radii.size() > 1 && (!(r.position >= 0.0 && r.position <= 1.0) || !(r.position > before + 1.0e-9))) {
        throw std::invalid_argument("the positions of the radii must rise from 0 to 1");
      }
      before = r.position;
    }
    if (m_asked.rho && !(*m_asked.rho > 0.0 && *m_asked.rho < 1.0)) {
      throw std::invalid_argument("rho must lie between 0 and 1, both left out; got " + number(*m_asked.rho));
    }
    if (m_asked.stitch && !m_asked.trim) {
      throw std::invalid_argument("the faces must be trimmed to be stitched to the blend");
    }
    m_law.at = m_asked.radii;
    if (m_law.at.size() == 1) {
      m_law.at.front().position = 0.0;
    }
    m_law.smooth = m_asked.smooth;
    m_law.reverse = m_asked.reverse;
  }

  void gather() {
    m_bodies = {detail::working_copy(*m_asked.first.body),
                m_asked.second.body == m_asked.first.body ? nullptr : detail::working_copy(*m_asked.second.body)};
    m_one_body = m_bodies[1] == nullptr;
    if (m_one_body) {
      m_bodies[1] = m_bodies[0];
    }
    std::array<std::set<int>, 2> taken;
    m_size = std::numeric_limits<double>::infinity();
    for (std::size_t i = 0; i < 2; ++i) {
      Bnd_Box box;
      const BlendFaces& asked = i == 0 ? m_asked.first : m_asked.second;
      Side& side = m_sides[i];
      side.body = m_bodies[i].get();
      detail::require_surfaces(side.body->occt(), "face blend");
      if (m_asked.trim && TopExp_Explorer(side.body->occt(), TopAbs_SOLID).More()) {
        throw std::invalid_argument("only surface bodies are trimmed to a face blend; this one is a solid. Make the "
                                    "blend without trimming, or unstitch the solid's faces first");
      }
      if (asked.faces.empty()) {
        throw std::invalid_argument(std::string("no face is selected on the ") + which(static_cast<int>(i)) + " side");
      }
      for (const std::string& reference : asked.faces) {
        const std::vector<int> found = detail::resolve_faces(*side.body, {reference}, "face");
        for (const int f : found) {
          if (!taken[i].insert(f).second) {
            continue;
          }
          side.faces.push_back(support(*side.body, f));
          BRepBndLib::Add(side.body->face(f), box);
        }
      }
      // The ball's path is as long as the smaller side: a small wall on a
      // large plate is measured by the wall.
      m_size = std::min(m_size, box.IsVoid() ? 0.0 : std::sqrt(box.SquareExtent()));
    }
    if (m_one_body) {
      for (const int f : taken[0]) {
        if (taken[1].count(f) != 0) {
          const std::string name = side_name(*m_bodies[0], f);
          const std::string words = "a face is selected on both sides of the blend";
          throw std::invalid_argument(placed_error(words, words + " (face " + name + " is on both sides)", {face_place(name)}));
        }
      }
    }
    if (!(m_size > 0.0) || !std::isfinite(m_size)) {
      throw std::invalid_argument("the faces have no size");
    }
    m_size += 2.0 * m_law.mean();
  }

  static std::string side_name(const Shape& body, int f) {
    return body.face_names(f).empty() ? std::string() : body.face_names(f).front();
  }

  static Support support(const Shape& body, int f) {
    Support out;
    out.index = f;
    out.face = TopoDS::Face(body.face(f).Oriented(TopAbs_FORWARD));
    TopLoc_Location location;
    out.surface = BRep_Tool::Surface(out.face, location);
    if (out.surface.IsNull()) {
      throw std::invalid_argument("a face has no surface");
    }
    if (!location.IsIdentity()) {
      out.surface = occ::down_cast<Geom_Surface>(out.surface->Transformed(location.Transformation()));
    }
    out.sign = body.face(f).Orientation() == TopAbs_REVERSED ? -1.0 : 1.0;
    BRepTools::UVBounds(out.face, out.range[0], out.range[1], out.range[2], out.range[3]);
    double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
    out.surface->Bounds(u0, u1, v0, v1);
    out.wraps_u = !out.surface->IsUPeriodic() && out.surface->IsUClosed() && std::abs(out.range[1] - out.range[0] - u1 + u0) < 1.0e-6 * (u1 - u0);
    out.wraps_v = !out.surface->IsVPeriodic() && out.surface->IsVClosed() && std::abs(out.range[3] - out.range[2] - v1 + v0) < 1.0e-6 * (v1 - v0);
    out.classifier = std::make_shared<BRepTopAdaptor_FClass2d>(out.face, 1.0e-9);
    const GeomAdaptor_Surface adaptor(out.surface, out.range[0], out.range[1], out.range[2], out.range[3]);
    const auto inner = [](int n, const std::function<void(NCollection_Array1<double>&)>& fill) {
      NCollection_Array1<double> at(1, n + 1);
      fill(at);
      std::vector<double> breaks;
      for (int i = 2; i <= n; ++i) {
        breaks.push_back(at.Value(i));
      }
      return breaks;
    };
    out.u_breaks = inner(adaptor.NbUIntervals(GeomAbs_C2), [&](NCollection_Array1<double>& t) { adaptor.UIntervals(t, GeomAbs_C2); });
    out.v_breaks = inner(adaptor.NbVIntervals(GeomAbs_C2), [&](NCollection_Array1<double>& t) { adaptor.VIntervals(t, GeomAbs_C2); });
    return out;
  }

  void choose_sides() {
    // (The clouds' normals are the oriented ones until here.)
    const std::array<Cloud, 2> clouds{cloud_of(m_sides[0], 2000), cloud_of(m_sides[1], 2000)};
    for (std::size_t i = 0; i < 2; ++i) {
      const BlendBallSide asked = i == 0 ? m_asked.first.side : m_asked.second.side;
      if (clouds[i].points.empty()) {
        throw std::invalid_argument("a face of the blend is too narrow to find a place on it");
      }
      Side& side = m_sides[i];
      side.sign = asked == BlendBallSide::Front  ? 1.0
                  : asked == BlendBallSide::Back ? -1.0
                                                 : facing(clouds[i], clouds[1 - i]);
    }
    for (std::size_t i = 0; i < 2; ++i) {
      for (Support& support : m_sides[i].faces) {
        support.sign *= m_sides[i].sign;
      }
    }
    if (m_asked.trim && m_one_body && m_sides[0].sign != m_sides[1].sign) {
      refuse_trim([] {
        throw std::invalid_argument("the ball rolls on the front of one face and on the back of the other, which one "
                                    "body cannot be trimmed and joined to; turn the side of one of them");
      });
    }
  }

  // Keeps the first refusal of the trimming until the blend itself is made.
  void refuse_trim(const std::function<void()>& refusal) {
    if (m_trim_refusal) {
      return;
    }
    try {
      refusal();
    } catch (const std::invalid_argument&) {
      m_trim_refusal = std::current_exception();
    }
  }

  std::vector<ErrorPlace> face_places() const {
    std::vector<ErrorPlace> places;
    for (const Side& side : m_sides) {
      for (int f = 0; f < static_cast<int>(side.faces.size()); ++f) {
        places.push_back(face_place(side.name(f)));
      }
    }
    return places;
  }

  // The path of the ball of the mean radius.
  void path(double radius) {
    m_clouds = {cloud_of(m_sides[0], 4000), cloud_of(m_sides[1], 4000)};
    Seeds seeds = seeds_of(*m_roller, m_clouds, radius);
    if (seeds.found.empty()) {
      // The points of a large face can all miss the place beside a small one.
      m_clouds = {joined(m_clouds[0], opposite(m_sides[0], m_clouds[1], radius)),
                  joined(m_clouds[1], opposite(m_sides[1], m_clouds[0], radius))};
      seeds = seeds_of(*m_roller, m_clouds, radius);
    }
    if (seeds.found.empty()) {
      const std::string detail = "no ball of radius " + number(radius) + " mm; the faces are about " +
                                 number(seeds.nearest) + " mm apart at their nearest";
      if (seeds.nearest > 2.0 * radius * (1.0 - 1.0e-6)) {
        refuse("the ball is too small to reach from one face to the other: they are as far apart as its diameter or "
               "farther; enlarge the radius",
               detail, face_places());
      }
      if (seeds.flat) {
        refuse("the faces run on into each other almost without an angle, so there is no corner between them to blend",
               "they meet at less than " + number(kFlat * 180.0 / M_PI) + " degrees", face_places());
      }
      refuse("no ball of this radius touches both faces from these sides; it is too large for them, or a side needs "
             "turning",
             detail, face_places());
    }
    std::vector<March> found;
    for (const Section& seed : seeds.found) {
      const bool known = std::any_of(found.begin(), found.end(), [&](const March& m) {
        double least = std::numeric_limits<double>::infinity();
        double step = 0.0;
        for (std::size_t i = 0; i < m.path.size(); ++i) {
          least = std::min(least, reach(m.path[i], seed));
          if (i > 0) {
            step = std::max(step, reach(m.path[i], m.path[i - 1]));
          }
        }
        return least < step + 0.05 * radius;
      });
      if (known) {
        continue;
      }
      found.push_back(march(*m_roller, seed));
      if (found.size() >= 8) {
        break;
      }
    }
    const auto longest =
        std::max_element(found.begin(), found.end(), [](const March& a, const March& b) { return a.length < b.length; });
    if (found.size() > 1) {
      m_infos.push_back("The ball can roll along the faces in " + std::to_string(found.size()) +
                        " separate places; the longest is blended");
    }
    m_march = *longest;
    m_spine = spine_of(m_march);
  }

  // Node counts of a walk: steps no longer than the marched ones.
  int steps() const { return std::clamp(static_cast<int>(m_march.path.size()), 24, 4000); }

  void walk(const Law& law, bool sectional) {
    m_track = std::make_unique<Track>(*m_roller, m_spine, law, sectional);
    // The marched section nearest the middle that touches both.
    std::size_t start = 0;
    double s0 = 0.0;
    if (!m_spine.closed) {
      double s = 0.0;
      double best = std::numeric_limits<double>::infinity();
      for (std::size_t i = 0; i < m_march.path.size(); ++i) {
        if (i > 0) {
          s += reach(m_march.path[i - 1], m_march.path[i]);
        }
        const Section& section = m_march.path[i];
        const double off = std::abs(s - 0.5 * m_march.length);
        if (!section.on[0].gone && !section.on[1].gone && off < best) {
          best = off;
          start = i;
          s0 = std::min(s, m_spine.length);
        }
      }
    }
    m_track->walk(m_march.path[start], s0, steps());
    if (!m_track->find_events(true) && !m_track->find_events(false)) {
      throw std::runtime_error("the ball passes between the faces too often");
    }
  }

  // The first and the last place where the contact of a side is on its
  // faces; none where the walk ended before it left.
  std::optional<double> leaves(std::size_t side, bool at_start) const {
    for (const Event& event : m_track->events()) {
      if (at_start && event.before.on[side].gone && !event.after.on[side].gone) {
        return event.s;
      }
      if (!at_start && !event.before.on[side].gone && event.after.on[side].gone) {
        return event.s;
      }
    }
    return std::nullopt;
  }

  void sections(double mean) {
    if (m_law.at.size() == 1) {
      walk(m_law, false);
      return;
    }
    // The part of the path the mean ball blends is what the positions
    // count over.
    m_mean_law = Law{};
    m_mean_law.at = {{0.0, mean}};
    walk(m_mean_law, false);
    if (m_spine.closed) {
      m_law.from = 0.0;
      m_law.length = m_spine.length;
      if (std::abs(m_law(0.0) - m_law(m_spine.length)) > 1.0e-6 * mean) {
        throw std::invalid_argument("the blend closes on itself, so its radius must be the same at both ends of the law");
      }
    } else {
      const auto outer = [&](bool at_start) {
        const std::optional<double> a = leaves(0, at_start);
        const std::optional<double> b = leaves(1, at_start);
        const double end = at_start ? m_track->nodes().front().s : m_track->nodes().back().s;
        if (a && b) {
          if (std::abs(*a - *b) <= kOverhang * mean) {
            return at_start ? std::min(*a, *b) : std::max(*a, *b);
          }
          return at_start ? std::max(*a, *b) : std::min(*a, *b);
        }
        return a ? *a : b ? *b : end;
      };
      m_law.from = outer(true);
      m_law.length = outer(false) - m_law.from;
      if (!(m_law.length > 0.0)) {
        throw std::invalid_argument("the ball's path along the faces is too short");
      }
    }
    walk(m_law, true);
  }

  void endings() {
    if (m_spine.closed) {
      if (m_track->stopped_after()) {
        stuck(*m_track->stopped_after());
      }
      m_start.s = {0.0, 0.0};
      m_finish.s = {m_spine.length, m_spine.length};
      return;
    }
    for (const bool at_start : {true, false}) {
      std::array<std::optional<double>, 2> at{leaves(0, at_start), leaves(1, at_start)};
      Ending& end = at_start ? m_start : m_finish;
      const std::optional<Section>& stopped = at_start ? m_track->stopped_before() : m_track->stopped_after();
      if (!at[0] && !at[1]) {
        stuck(stopped ? *stopped : (at_start ? m_track->nodes().front() : m_track->nodes().back()));
      }
      const Section& near = at_start ? m_track->nodes().front() : m_track->nodes().back();
      const double r = near.radius;
      if (at[0] && at[1] && std::abs(*at[0] - *at[1]) <= kOverhang * r) {
        end.s = {*at[0], *at[1]};
        if (std::abs(end.s[0] - end.s[1]) < 1.0e-6) {
          end.s = {0.5 * (end.s[0] + end.s[1]), 0.5 * (end.s[0] + end.s[1])};
        }
        continue;
      }
      // Square where the first one leaves.
      const int leaver = !at[1] ? 0 : !at[0] ? 1 : (at_start ? *at[0] > *at[1] : *at[0] < *at[1]) ? 0 : 1;
      const double s = *at[static_cast<std::size_t>(leaver)];
      if (m_asked.trim) {
        const Section here = section_near(s);
        refuse_trim([&] {
          refuse(std::string("the ball runs off the ") + which(leaver) + " side's faces while it still rolls on the " +
                     which(1 - leaver) +
                     " side's, more than three radii before those end, so the blend cannot trim both; "
                     "extend the shorter faces, or make the blend without trimming",
                 "the " + std::string(which(leaver)) + " contact leaves at " + number(s) + " mm of the path of " +
                     number(m_spine.length) + " mm",
                 {point_place(here.p[static_cast<std::size_t>(leaver)])});
        });
      }
      m_infos.push_back(std::string("The blend ends square where the ball runs off the ") + which(leaver) +
                        " side's faces, before the " + which(1 - leaver) + " side's end");
      end.s = {s, s};
    }
    if (!(m_finish.s[0] > m_start.s[0]) || !(m_finish.s[1] > m_start.s[1])) {
      throw std::invalid_argument("the ball touches both faces over too short a way to blend them");
    }
  }

  [[noreturn]] void stuck(const Section& at) const {
    refuse("the ball cannot go on along the faces: it no longer fits between them before they end; use another radius",
           "the ball stops with its contacts " + number(at.p[0].Distance(at.p[1])) + " mm apart",
           {point_place(at.p[0]), point_place(at.p[1])});
  }

  Section section_near(double s) const {
    const Section* best = &m_track->nodes().front();
    for (const Section& node : m_track->nodes()) {
      if (std::abs(node.s - s) < std::abs(best->s - s)) {
        best = &node;
      }
    }
    return *best;
  }

  void surfaces() {
    const double from = std::min(m_start.s[0], m_start.s[1]);
    const double to = std::max(m_finish.s[0], m_finish.s[1]);
    std::vector<double> cuts{from};
    const double least = 1.0e-6 * (to - from);
    std::vector<double> inner;
    for (const Event& event : m_track->events()) {
      const bool leaving = event.before.on[0].gone != event.after.on[0].gone || event.before.on[1].gone != event.after.on[1].gone;
      if (leaving) {
        if (event.s > from - least && event.s < to + least) {
          check_leaving(event);
        }
        continue;
      }
      if (event.s > from + least && event.s < to - least) {
        inner.push_back(event.s);
        check_joint(event);
      }
    }
    std::vector<double> soft;
    if (m_law.at.size() > 1) {
      for (const double s : m_law.corners()) {
        if (s > from + least && s < to - least) {
          (m_law.smooth ? soft : inner).push_back(s);
        }
      }
    }
    std::sort(inner.begin(), inner.end());
    for (const double s : inner) {
      if (s > cuts.back() + least) {
        cuts.push_back(s);
      }
    }
    cuts.push_back(to);
    double widest = 0.0;
    for (const Section& node : m_track->nodes()) {
      if (node.s >= from - least && node.s <= to + least) {
        widest = std::max(widest, node.angle());
      }
    }
    if (m_asked.rho && widest > 170.0 * M_PI / 180.0) {
      throw std::invalid_argument("the faces turn too far round the ball for a conic section; leave rho out");
    }
    m_degree = !m_asked.rho && widest > kWide ? 4 : 2;
    for (std::size_t k = 0; k + 1 < cuts.size(); ++k) {
      Patch patch;
      patch.from = cuts[k];
      patch.to = cuts[k + 1];
      patch.faces = faces_at(0.5 * (cuts[k] + cuts[k + 1]));
      std::vector<double> within;
      for (const double s : soft) {
        if (s > patch.from + least && s < patch.to - least) {
          within.push_back(s);
        }
      }
      fit_patch(patch, *m_track, m_degree, m_asked.rho, within);
      m_patches.push_back(patch);
    }
  }

  std::array<int, 2> faces_at(double s) const {
    // The state after the last event before s.
    const Section* state = &m_track->nodes().front();
    for (const Event& event : m_track->events()) {
      if (event.s <= s) {
        state = &event.after;
      }
    }
    return {state->on[0].face, state->on[1].face};
  }

  // The ball cannot pass from one face of a side to the next at a section:
  // a hollow between them that it skips, or a corner.
  [[noreturn]] void refuse_corner(std::size_t side, const Section& at, double angle) const {
    for (const Cloud::Point& q : m_clouds[side].points) {
      if (q.p.Distance(at.p[side]) < 3.0 * at.radius) {
        const double hollow = m_sides[side].faces[static_cast<std::size_t>(q.face)].hollow(q.u, q.v);
        // (One of the same radius fills the hollow: it cannot roll in it.)
        if (hollow * at.radius > (angle < kSmooth ? 1.0 - 1.0e-3 : 1.0 + 1.0e-6)) {
          refuse_hollow(side, hollow, at.radius, q.p);
        }
      }
    }
    if (angle < kSmooth) {
      refuse(std::string("the ball cannot roll on from one face of the ") + which(static_cast<int>(side)) +
                 " side to the next, though they meet smoothly; use a slightly smaller radius",
             "the ball's radius is " + number(at.radius) + " mm", {point_place(at.p[side])});
    }
    refuse(std::string("the ball passes over an edge where two faces of the ") + which(static_cast<int>(side)) +
               " side meet at an angle; blend up to it, or round it first",
           "the faces meet at " + number(angle) + " degrees", {point_place(at.p[side])});
  }

  // A contact that leaves its faces does so at their border, not at a
  // corner to the next of them.
  void check_leaving(const Event& event) const {
    for (std::size_t i = 0; i < 2; ++i) {
      if (event.before.on[i].gone == event.after.on[i].gone) {
        continue;
      }
      const Section& on = event.before.on[i].gone ? event.after : event.before;
      const int face = on.on[i].face;
      const gp_Vec n = m_sides[i].faces[static_cast<std::size_t>(face)].at(on.on[i].u, on.on[i].v).n;
      for (int f = 0; f < static_cast<int>(m_sides[i].faces.size()); ++f) {
        if (f == face) {
          continue;
        }
        const Support& other = m_sides[i].faces[static_cast<std::size_t>(f)];
        GeomAPI_ProjectPointOnSurf foot(on.p[i], other.surface);
        for (int k = 1; k <= foot.NbPoints(); ++k) {
          double u = 0.0, v = 0.0;
          foot.Parameters(k, u, v);
          if (foot.Distance(k) < 1.0e-4 * m_size && near_face(other, foot.Point(k), u, v)) {
            refuse_corner(i, on, other.at(u, v).n.Angle(n) * 180.0 / M_PI);
          }
        }
      }
    }
  }
  // Whether the point of the face's surface lies on the face or at its
  // border.
  bool near_face(const Support& face, const gp_Pnt& p, double u, double v) const {
    if (face.holds(u, v)) {
      return true;
    }
    for (TopExp_Explorer it(face.face, TopAbs_EDGE); it.More(); it.Next()) {
      if (BRep_Tool::Degenerated(TopoDS::Edge(it.Current()))) {
        continue;
      }
      double first = 0.0, last = 0.0;
      const occ::handle<Geom_Curve> curve = BRep_Tool::Curve(TopoDS::Edge(it.Current()), first, last);
      GeomAPI_ProjectPointOnCurve foot(p, curve, first, last);
      if (foot.NbPoints() > 0 && foot.LowerDistance() < 1.0e-4 * m_size) {
        return true;
      }
    }
    return false;
  }

  // Two faces of one side meet smoothly under the ball.
  void check_joint(const Event& event) const {
    for (std::size_t i = 0; i < 2; ++i) {
      if (event.before.on[i].face == event.after.on[i].face) {
        continue;
      }
      const Section a = m_track->at(event.s, {event.before.on[0].face, event.before.on[1].face});
      const Section b = m_track->at(event.s, {event.after.on[0].face, event.after.on[1].face});
      const auto normal = [&](const Section& s) {
        return m_sides[i].faces[static_cast<std::size_t>(s.on[i].face)].at(s.on[i].u, s.on[i].v).n;
      };
      const double angle = normal(a).Angle(normal(b)) * 180.0 / M_PI;
      const double gap = a.p[i].Distance(b.p[i]);
      if (angle > 0.2 || gap > kGap) {
        refuse_corner(i, a, angle);
      }
    }
  }

  [[noreturn]] static void refuse_hollow(std::size_t side, double hollow, double radius, const gp_Pnt& at) {
    refuse(std::string("the ball does not fit into the hollow of the ") + which(static_cast<int>(side)) +
               " side's faces, which are as round as it or rounder; use a smaller radius",
           "the faces' radius there is " + number(1.0 / hollow) + " mm, the ball's " + number(radius) + " mm",
           {point_place(at)});
  }

  // The ball fits into the hollows and does not cut into the faces.
  void check_fit() const {
    const double from = std::min(m_start.s[0], m_start.s[1]);
    const double to = std::max(m_finish.s[0], m_finish.s[1]);
    for (const Section& node : m_track->nodes()) {
      if (node.s < from || node.s > to) {
        continue;
      }
      for (std::size_t i = 0; i < 2; ++i) {
        if (node.on[i].gone) {
          continue;
        }
        const double hollow =
            m_sides[i].faces[static_cast<std::size_t>(node.on[i].face)].hollow(node.on[i].u, node.on[i].v);
        if (hollow * node.radius > 1.0 + 1.0e-6) {
          refuse_hollow(i, hollow, node.radius, node.p[i]);
        }
      }
      for (std::size_t i = 0; i < 2; ++i) {
        for (const Cloud::Point& q : m_clouds[i].points) {
          const double depth = node.radius - q.p.Distance(node.centre);
          // (Of a radius law the sections' balls touch the faces about.)
          if (depth > (m_track->sectional() ? 0.05 : 1.0e-3) * node.radius + kGap) {
            refuse(std::string("the ball cuts into the ") + which(static_cast<int>(i)) +
                       " side's faces beside its contact; use a smaller radius",
                   "a point of the faces lies " + number(depth) + " mm inside the ball", {point_place(q.p)});
          }
        }
      }
    }
  }

  // The sheet passes through itself where a section does not go ahead with
  // the ball: where the ball's path curves more tightly than the section
  // reaches toward the inside of the curve. Looked for on the finished
  // surfaces, and where two far parts of the sheet cross each other.
  void check_turn() const {
    for (const Patch& patch : m_patches) {
      const auto ahead = [&](double s, double v) {
        if (s < std::max(patch.from, m_start.at(v)) || s > std::min(patch.to, m_finish.at(v)) || v < 0.0 || v > 1.0) {
          return std::numeric_limits<double>::infinity();
        }
        gp_Pnt p;
        gp_Vec ds, dv;
        patch.surface->D1(s, v, p, ds, dv);
        return ds.Dot(gp_Vec(m_spine.plane(s).second));
      };
      const int along = std::clamp(4 * patch.surface->NbUKnots(), 120, 2000);
      constexpr int kAcross = 24;
      double least = std::numeric_limits<double>::infinity();
      double s = patch.from, v = 0.0;
      const auto lower = [&](double at_s, double at_v) {
        const double here = ahead(at_s, at_v);
        if (here < least) {
          least = here;
          s = at_s;
          v = at_v;
          return true;
        }
        return false;
      };
      for (int i = 0; i <= along; ++i) {
        for (int j = 0; j <= kAcross; ++j) {
          lower(patch.from + (patch.to - patch.from) * i / along, static_cast<double>(j) / kAcross);
        }
      }
      double step_s = (patch.to - patch.from) / along;
      double step_v = 1.0 / kAcross;
      for (int halving = 0; halving < 16 && least > kTurn;) {
        const double s0 = s, v0 = v;
        bool found = false;
        for (const int i : {-1, 0, 1}) {
          for (const int j : {-1, 0, 1}) {
            found = lower(s0 + i * step_s, v0 + j * step_v) || found;
          }
        }
        if (!found) {
          step_s *= 0.5;
          step_v *= 0.5;
          ++halving;
        }
      }
      if (least < kTurn) {
        const double r = m_law(s);
        gp_Pnt p;
        gp_Vec d1, d2;
        m_spine.curve->D2(std::clamp(s, 0.0, m_spine.length), p, d1, d2);
        const double bend = d1.Crossed(d2).Magnitude() / std::pow(d1.Magnitude(), 3);
        refuse("the ball's path turns more tightly than the ball is round, so the blend would pass through itself; use "
               "another radius",
               "the path's radius there is " + number(1.0 / std::max(bend, 1.0e-12)) + " mm, the ball's " + number(r) + " mm",
               {point_place(patch.surface->Value(s, v))});
      }
    }
  }

  // The same of the finished sheet as a whole.
  void check_crossing() const {
    BRep_Builder builder;
    TopoDS_Compound sheet;
    builder.MakeCompound(sheet);
    std::vector<Shape::NamedFace> names;
    for (const Patch& patch : m_patches) {
      builder.Add(sheet, patch.face);
      names.push_back({patch.face, {m_feature + ":blend"}});
    }
    const Shape blend(sheet, names);
    double widest = 0.0;
    double narrowest = std::numeric_limits<double>::infinity();
    for (const BlendRadius& r : m_law.at) {
      widest = std::max(widest, r.radius);
      narrowest = std::min(narrowest, r.radius);
    }
    // (The sheet goes ahead with the ball everywhere, check_turn: places that
    // meet again lie a good part of the ball or of its path apart.)
    const double least = std::min(0.1 * narrowest, 0.02 * m_spine.length);
    const detail::CrossingSearch search =
        detail::find_crossing(blend, {}, least, 0.02 * narrowest, [&](const detail::OnFace& a, const detail::OnFace& b) {
          double way = std::abs(a.uv.X() - b.uv.X());
          if (m_spine.closed) {
            way = std::min(way, m_spine.length - way);
          }
          return std::max(way, widest * std::abs(a.uv.Y() - b.uv.Y()));
        });
    if (search.found) {
      refuse("two parts of the blend pass through each other; use another radius",
             "they lie " + number(std::abs(search.found->one.uv.X() - search.found->other.uv.X())) +
                 " mm apart along the ball's path",
             {point_place(search.found->at)});
    }
  }

  // The finished surfaces against the faces and the law, off the fit's own
  // places.
  void verify() const {
    double gap = 0.0;
    double angle = 0.0;
    double radius = 0.0;
    for (const Patch& patch : m_patches) {
      const int count = std::clamp(3 * patch.surface->NbUKnots(), 40, 400);
      for (int k = 0; k < count; ++k) {
        const double s = patch.from + (patch.to - patch.from) * (k + 0.5) / count;
        const Section exact = m_track->at(s, patch.faces);
        for (std::size_t i = 0; i < 2; ++i) {
          gp_Pnt p;
          gp_Vec du, dv;
          patch.surface->D1(s, i == 0 ? 0.0 : 1.0, p, du, dv);
          const Support& face = m_sides[i].faces[static_cast<std::size_t>(patch.faces[i])];
          // The foot of the blend's own point.
          double u = exact.on[i].u, v = exact.on[i].v;
          Touch t = face.at(u, v);
          for (int round = 0; round < 4; ++round) {
            const gp_Vec off(t.p, p);
            const double e = t.du.Dot(t.du), f = t.du.Dot(t.dv), g = t.dv.Dot(t.dv);
            const double det = e * g - f * f;
            if (!(det > 0.0)) {
              break;
            }
            u += (off.Dot(t.du) * g - off.Dot(t.dv) * f) / det;
            v += (off.Dot(t.dv) * e - off.Dot(t.du) * f) / det;
            t = face.at(u, v);
          }
          gap = std::max(gap, p.Distance(t.p));
          const gp_Vec n = du.Crossed(dv);
          angle = std::max(angle, std::atan2(n.Crossed(t.n).Magnitude(), std::abs(n.Dot(t.n))));
        }
        if (!m_asked.rho) {
          for (const double v : {0.25, 0.5, 0.75}) {
            const double r = patch.surface->Value(s, v).Distance(exact.centre);
            radius = std::max(radius, std::abs(r - exact.radius) / exact.radius);
          }
        }
      }
    }
    if (gap > kGap || angle > kAngle || radius > kRadius) {
      refuse("the blend could not be made close enough to the faces; use another radius",
             "off the faces by up to " + number(gap) + " mm and " + number(angle * 180.0 / M_PI) +
                 " degrees, off its radius by " + number(100.0 * radius) + " %",
             face_places());
    }
  }

  // --- The result

  FaceBlendResult assemble() {
    std::vector<std::vector<Corner>> outlines;
    for (const Patch& patch : m_patches) {
      outlines.push_back(clipped(patch, m_start, m_finish));
    }
    // The contacts' edges, cut where they cross from face to face.
    Corners corners;
    std::array<ContactEdges, 2> contacts;
    for (std::size_t k = 0; k < m_patches.size(); ++k) {
      for (std::size_t i = 0; i < 2; ++i) {
        TopoDS_Edge edge;
        const std::vector<Corner>& outline = outlines[k];
        for (std::size_t c = 0; c < outline.size(); ++c) {
          if (outline[c].border == (i == 0 ? Border::First : Border::Second)) {
            const double a = outline[c].s;
            const double b = outline[(c + 1) % outline.size()].s;
            edge = edge_between(m_patches[k].surface->VIso(i == 0 ? 0.0 : 1.0), std::min(a, b), std::max(a, b), corners);
          }
        }
        contacts[i].whole.push_back(edge);
        contacts[i].parts.push_back(edge.IsNull() ? std::vector<TopoDS_Edge>() : std::vector<TopoDS_Edge>{edge});
      }
    }
    std::array<Cut, 2> cuts;
    if (m_asked.trim) {
      if (m_one_body) {
        cuts[0] = cut(0, contacts, {true, true});
      } else {
        cuts[0] = cut(0, contacts, {true, false});
        cuts[1] = cut(1, contacts, {false, true});
      }
    }
    // The blend's faces on the cut's edges.
    Corners ends;
    for (const ContactEdges& side : contacts) {
      for (const std::vector<TopoDS_Edge>& parts : side.parts) {
        for (const TopoDS_Edge& edge : parts) {
          for (TopExp_Explorer it(edge, TopAbs_VERTEX); it.More(); it.Next()) {
            ends.take(TopoDS::Vertex(it.Current()));
          }
        }
      }
    }
    blend_faces(outlines, contacts, ends);
    check_crossing();

    FaceBlendResult result;
    std::vector<Cut::Piece> blend;
    for (const Patch& patch : m_patches) {
      blend.push_back({patch.face, {m_feature + ":blend"}});
    }
    if (m_asked.stitch) {
      std::vector<Cut::Piece> all = cuts[0].pieces;
      all.insert(all.end(), blend.begin(), blend.end());
      std::vector<Cut::Piece> other = cuts[1].pieces;
      if (!m_one_body && m_sides[0].sign != m_sides[1].sign) {
        // The second body turned over: the fronts of one shell face one way.
        for (Cut::Piece& piece : other) {
          piece.face.Reverse();
        }
      }
      all.insert(all.end(), other.begin(), other.end());
      std::vector<Shape::NamedOpenEdge> open = cuts[0].open_edges;
      open.insert(open.end(), cuts[1].open_edges.begin(), cuts[1].open_edges.end());
      result.first = body_of(all, "the faces and the blend", open);
    } else {
      result.blend = body_of(blend, "the blend");
      if (m_asked.trim) {
        result.first = body_of(cuts[0].pieces, "the trimmed first body", cuts[0].open_edges);
        if (!m_one_body) {
          result.second = body_of(cuts[1].pieces, "the trimmed second body", cuts[1].open_edges);
        }
      }
    }
    const ShapePtr& told = result.blend ? result.blend : result.first;
    for (const std::string& info : m_infos) {
      told->add_info(info);
    }
    return result;
  }

  // The body cut along the contacts that lie on it.
  Cut cut(std::size_t body_side, std::array<ContactEdges, 2>& contacts, const std::array<bool, 2>& on) const {
    const Shape& body = *m_bodies[body_side];
    BRepAlgoAPI_Splitter splitter;
    NCollection_List<TopoDS_Shape> arguments;
    NCollection_List<TopoDS_Shape> tools;
    arguments.Append(body.occt());
    BRep_Builder builder;
    for (std::size_t i = 0; i < 2; ++i) {
      for (const TopoDS_Edge& edge : contacts[i].whole) {
        if (on[i] && !edge.IsNull()) {
          builder.UpdateEdge(edge, 1.0e-5);
          for (TopExp_Explorer it(edge, TopAbs_VERTEX); it.More(); it.Next()) {
            builder.UpdateVertex(TopoDS::Vertex(it.Current()), 1.5e-5);
          }
          tools.Append(edge);
        }
      }
    }
    splitter.SetArguments(arguments);
    splitter.SetTools(tools);
    splitter.SetNonDestructive(true);
    detail::build(splitter);
    if (!splitter.IsDone() || splitter.HasErrors()) {
      throw std::runtime_error("the faces could not be cut along the blend");
    }
    // The faces the blend was asked for on; the others are not cut by it.
    std::set<int> picked_faces;
    for (std::size_t i = 0; i < 2; ++i) {
      for (const Support& support : m_sides[i].faces) {
        if (on[i]) {
          picked_faces.insert(support.index);
        }
      }
    }
    std::vector<Cut::Piece> pieces;
    std::vector<bool> picked;
    for (int f = 0; f < body.face_count(); ++f) {
      const TopoDS_Face& face = body.face(f);
      const bool is_picked = picked_faces.count(f) != 0;
      const NCollection_List<TopoDS_Shape>& images = splitter.Modified(face);
      if (images.IsEmpty()) {
        if (!splitter.IsDeleted(face)) {
          pieces.push_back({face, body.face_names(f)});
          picked.push_back(is_picked);
        }
        continue;
      }
      for (NCollection_List<TopoDS_Shape>::Iterator it(images); it.More(); it.Next()) {
        pieces.push_back({TopoDS::Face(it.Value().Oriented(face.Orientation())), body.face_names(f)});
        picked.push_back(is_picked);
      }
    }
    // The contacts' parts, and which pieces lie under the blend.
    EdgeFaceMap beside;
    for (std::size_t k = 0; k < pieces.size(); ++k) {
      for (TopExp_Explorer it(pieces[k].face, TopAbs_EDGE); it.More(); it.Next()) {
        int slot = beside.FindIndex(it.Current());
        if (slot == 0) {
          slot = beside.Add(it.Current(), NCollection_List<TopoDS_Shape>());
        }
        beside.ChangeFromIndex(slot).Append(pieces[k].face);
      }
    }
    const auto piece_of = [&](const TopoDS_Shape& face) {
      for (std::size_t k = 0; k < pieces.size(); ++k) {
        if (pieces[k].face.IsSame(face)) {
          return static_cast<int>(k);
        }
      }
      return -1;
    };
    std::vector<int> state(pieces.size(), 0); // 1 stays, 2 goes
    ShapeMap contact_parts;
    std::vector<int> goes;
    for (std::size_t i = 0; i < 2; ++i) {
      if (!on[i]) {
        continue;
      }
      for (std::size_t p = 0; p < contacts[i].whole.size(); ++p) {
        const TopoDS_Edge& whole = contacts[i].whole[p];
        if (whole.IsNull()) {
          continue;
        }
        std::vector<TopoDS_Edge> parts;
        const NCollection_List<TopoDS_Shape>& images = splitter.Modified(whole);
        for (NCollection_List<TopoDS_Shape>::Iterator it(images); it.More(); it.Next()) {
          parts.push_back(TopoDS::Edge(it.Value().Oriented(TopAbs_FORWARD)));
        }
        if (parts.empty()) {
          parts.push_back(TopoDS::Edge(whole.Oriented(TopAbs_FORWARD)));
        }
        const auto first_of = [](const TopoDS_Edge& e) {
          double a = 0.0, b = 0.0;
          BRep_Tool::Range(e, a, b);
          return a;
        };
        std::sort(parts.begin(), parts.end(), [&](const TopoDS_Edge& a, const TopoDS_Edge& b) { return first_of(a) < first_of(b); });
        contacts[i].parts[p] = parts;
        for (const TopoDS_Edge& part : parts) {
          contact_parts.Add(part);
          if (BRep_Tool::Tolerance(part) > 5.0 * kGap) {
            // (The cut lays a border across the seam of a freeform face that
            // closes on itself far off it at times, and the check of the
            // result takes everything within that tolerance for good.)
            refuse_cut(i, m_patches[p].surface->Value(0.5 * (m_patches[p].from + m_patches[p].to), i == 0 ? 0.0 : 1.0));
          }
          const int slot = beside.FindIndex(part);
          if (slot == 0) {
            refuse_cut(i, m_patches[p].surface->Value(0.5 * (m_patches[p].from + m_patches[p].to), i == 0 ? 0.0 : 1.0));
          }
          double a = 0.0, b = 0.0;
          BRep_Tool::Range(part, a, b);
          const double s = 0.5 * (a + b);
          gp_Pnt at;
          gp_Vec along, across;
          m_patches[p].surface->D1(s, i == 0 ? 0.0 : 1.0, at, along, across);
          if (i == 1) {
            across.Reverse(); // from this contact toward the other
          }
          double c0 = 0.0, c1 = 0.0;
          if (BRep_Tool::Curve(part, c0, c1)->Value(s).Distance(at) > 5.0 * kGap) {
            // (The cut took the face's own edge for the contact.)
            refuse(std::string("the blend's border runs along the ") + which(static_cast<int>(i)) +
                       " side's own border, so there is nothing to trim there; use a slightly different radius, or make "
                       "the blend without trimming",
                   "the contact lies on an edge of the faces", {point_place(at)});
          }
          for (NCollection_List<TopoDS_Shape>::Iterator it(beside.FindFromIndex(slot)); it.More(); it.Next()) {
            const int k = piece_of(it.Value());
            const TopoDS_Face forward = TopoDS::Face(pieces[static_cast<std::size_t>(k)].face.Oriented(TopAbs_FORWARD));
            for (TopExp_Explorer e(forward, TopAbs_EDGE); e.More(); e.Next()) {
              if (!e.Current().IsSame(part)) {
                continue;
              }
              double c = 0.0, d = 0.0;
              const occ::handle<Geom2d_Curve> on_face = BRep_Tool::CurveOnSurface(TopoDS::Edge(e.Current()), forward, c, d);
              if (on_face.IsNull()) {
                continue;
              }
              const gp_Pnt2d uv = on_face->Value(s);
              TopLoc_Location location;
              const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(forward);
              gp_Pnt q;
              gp_Vec du, dv;
              surface->D1(uv.X(), uv.Y(), q, du, dv);
              gp_Vec run = along;
              if (e.Current().Orientation() == TopAbs_REVERSED) {
                run.Reverse();
              }
              const bool under = du.Crossed(dv).Crossed(run).Dot(across) > 0.0;
              int& now = state[static_cast<std::size_t>(k)];
              const int says = under ? 2 : 1;
              if (now != 0 && now != says) {
                not_cut(i, at);
              }
              now = says;
              if (under) {
                goes.push_back(k);
              }
            }
          }
        }
      }
    }
    const auto neighbours = [&](int k, const std::function<void(int)>& visit) {
      for (TopExp_Explorer it(pieces[static_cast<std::size_t>(k)].face, TopAbs_EDGE); it.More(); it.Next()) {
        if (contact_parts.Contains(it.Current())) {
          continue;
        }
        for (NCollection_List<TopoDS_Shape>::Iterator other(beside.FindFromKey(it.Current())); other.More(); other.Next()) {
          visit(piece_of(other.Value()));
        }
      }
    };
    // What hangs on the pieces under the blend goes with them, as far as the
    // selected faces reach: the contacts must cut those in two.
    while (!goes.empty()) {
      const int k = goes.back();
      goes.pop_back();
      neighbours(k, [&](int n) {
        int& now = state[static_cast<std::size_t>(n)];
        if (!picked[static_cast<std::size_t>(n)]) {
          return;
        }
        if (now == 1) {
          not_cut(body_side, m_track->nodes()[m_track->nodes().size() / 2].p[body_side]);
        }
        if (now == 0) {
          now = 2;
          goes.push_back(n);
        }
      });
    }
    // Other faces of the body go where they hang on nothing else than what
    // goes. One that also hangs on what stays (a wall across the contact's
    // end) stays whole, joined to that.
    std::vector<bool> seen(pieces.size(), false);
    for (std::size_t first = 0; first < pieces.size(); ++first) {
      if (picked[first] || seen[first]) {
        continue;
      }
      std::vector<int> group;
      std::vector<int> open{static_cast<int>(first)};
      seen[first] = true;
      bool on_going = false;
      bool on_staying = false;
      while (!open.empty()) {
        const int k = open.back();
        open.pop_back();
        group.push_back(k);
        neighbours(k, [&](int n) {
          const auto at = static_cast<std::size_t>(n);
          if (picked[at]) {
            (state[at] == 2 ? on_going : on_staying) = true;
          } else if (!seen[at]) {
            seen[at] = true;
            open.push_back(n);
          }
        });
      }
      if (on_going && !on_staying) {
        for (const int k : group) {
          state[static_cast<std::size_t>(k)] = 2;
        }
      }
    }
    Cut out;
    for (const Shape::NamedOpenEdge& named : body.named_open_edges()) {
      const NCollection_List<TopoDS_Shape>& images = splitter.Modified(named.edge);
      if (images.IsEmpty()) {
        out.open_edges.push_back(named);
      }
      for (NCollection_List<TopoDS_Shape>::Iterator it(images); it.More(); it.Next()) {
        out.open_edges.push_back({it.Value(), named.names});
      }
    }
    for (std::size_t k = 0; k < pieces.size(); ++k) {
      if (state[k] != 2) {
        out.pieces.push_back(pieces[k]);
      }
    }
    if (out.pieces.empty()) {
      throw std::invalid_argument(std::string("nothing of the ") + which(static_cast<int>(body_side)) +
                                  " body is left beside the blend");
    }
    return out;
  }

  [[noreturn]] static void refuse_cut(std::size_t side, const gp_Pnt& at) {
    refuse(std::string("the ") + which(static_cast<int>(side)) +
               " side's faces could not be cut along the blend; make the blend without trimming",
           "the blend's border could not be laid on the faces closely enough", {point_place(at)});
  }

  [[noreturn]] void not_cut(std::size_t side, const gp_Pnt& at) const {
    refuse(std::string("the blend's border does not cut the ") + which(static_cast<int>(side)) +
               " side's faces in two, so they cannot be trimmed to it; make the blend without trimming",
           "the faces on both sides of the contact hang together past its ends", {point_place(at)});
  }

  void blend_faces(const std::vector<std::vector<Corner>>& outlines, const std::array<ContactEdges, 2>& contacts,
                   Corners& ends) {
    BRep_Builder builder;
    const TopLoc_Location here;
    const auto line = [](double u, double v, double du, double dv) -> occ::handle<Geom2d_Curve> {
      return new Geom2d_Line(gp_Pnt2d(u, v), gp_Dir2d(du, dv));
    };
    std::map<std::size_t, TopoDS_Edge> arcs; // at the start of patch k
    const std::size_t count = m_patches.size();
    for (std::size_t k = 0; k < count; ++k) {
      Patch& patch = m_patches[k];
      TopoDS_Face face;
      builder.MakeFace(face, patch.surface, here, Precision::Confusion());
      TopoDS_Wire wire;
      builder.MakeWire(wire);
      const bool seam = m_spine.closed && count == 1;
      TopoDS_Edge seam_edge;
      const std::vector<Corner>& outline = outlines[k];
      for (std::size_t c = 0; c < outline.size(); ++c) {
        const Corner& a = outline[c];
        const Corner& b = outline[(c + 1) % outline.size()];
        switch (a.border) {
        case Border::First:
        case Border::Second: {
          const std::size_t i = a.border == Border::First ? 0 : 1;
          std::vector<TopoDS_Edge> parts = contacts[i].parts[k];
          double covered = 0.0;
          for (const TopoDS_Edge& part : parts) {
            double s0 = 0.0, s1 = 0.0;
            BRep_Tool::Range(part, s0, s1);
            covered += s1 - s0;
            lay_on(part, line(0.0, i == 0 ? 0.0 : 1.0, 1.0, 0.0), patch.surface);
          }
          if (std::abs(covered - std::abs(b.s - a.s)) > 1.0e-3 * std::abs(b.s - a.s) + 1.0e-3) {
            throw std::runtime_error("the faces could not be cut along the whole blend");
          }
          if (i == 1) {
            std::reverse(parts.begin(), parts.end());
          }
          for (const TopoDS_Edge& part : parts) {
            builder.Add(wire, part.Oriented(i == 0 ? TopAbs_FORWARD : TopAbs_REVERSED));
          }
          break;
        }
        case Border::From:
        case Border::To: {
          const bool to = a.border == Border::To;
          const std::size_t slot = to ? (m_spine.closed ? (k + 1) % count : k + 1) : k;
          const double s = to ? patch.to : patch.from;
          TopoDS_Edge& arc = arcs[slot];
          if (arc.IsNull()) {
            arc = edge_between(patch.surface->UIso(s), std::min(a.v, b.v), std::max(a.v, b.v), ends);
          }
          if (seam) {
            seam_edge = arc;
          } else {
            lay_on(arc, line(s, 0.0, 0.0, 1.0), patch.surface);
          }
          builder.Add(wire, arc.Oriented(to ? TopAbs_FORWARD : TopAbs_REVERSED));
          break;
        }
        case Border::Start:
        case Border::Finish: {
          const Corner& low = a.v < b.v ? a : b;
          const Corner& high = a.v < b.v ? b : a;
          const gp_Vec2d way(high.s - low.s, high.v - low.v);
          const double length = way.Magnitude();
          const auto place = [&](double t) {
            return patch.surface->Value(low.s + way.X() * t / length, low.v + way.Y() * t / length);
          };
          const detail::FittedCurve fitted = detail::fit_curve(place, 0.0, length, {}, {1.0e-6, 200});
          const TopoDS_Edge edge = edge_between(fitted.curve, 0.0, length, ends);
          lay_on(edge, line(low.s, low.v, way.X(), way.Y()), patch.surface);
          builder.Add(wire, edge.Oriented(a.border == Border::Finish ? TopAbs_FORWARD : TopAbs_REVERSED));
          break;
        }
        }
      }
      if (!seam_edge.IsNull()) {
        // Forward along the end, backward along the start.
        const occ::handle<Geom2d_Curve> last = line(patch.to, 0.0, 0.0, 1.0);
        const occ::handle<Geom2d_Curve> first = line(patch.from, 0.0, 0.0, 1.0);
        builder.UpdateEdge(seam_edge, last, first, patch.surface, here, Precision::Confusion());
        builder.Continuity(seam_edge, face, face, GeomAbs_G1);
      }
      wire.Closed(true);
      builder.Add(face, wire);
      // Its front looks at the ball where the ball rolls on the fronts.
      const Section middle = m_track->at(0.5 * (patch.from + patch.to), patch.faces);
      gp_Pnt p;
      gp_Vec du, dv;
      patch.surface->D1(middle.s, 0.5, p, du, dv);
      if (du.Crossed(dv).Dot(gp_Vec(p, middle.centre)) * m_sides[0].sign < 0.0) {
        face.Reverse();
      }
      patch.face = face;
    }
  }

  ShapePtr body_of(const std::vector<Cut::Piece>& pieces, const std::string& what,
                   const std::vector<Shape::NamedOpenEdge>& open_edges = {}) const {
    // The pieces that hang together make a shell each.
    BRep_Builder builder;
    std::vector<int> group(pieces.size(), -1);
    // (Edges by their place too: opposite edges of an extrusion are one shape
    // at two places.)
    NCollection_DataMap<TopoDS_Shape, std::vector<std::size_t>, TopTools_ShapeMapHasher> holders;
    for (std::size_t k = 0; k < pieces.size(); ++k) {
      for (TopExp_Explorer it(pieces[k].face, TopAbs_EDGE); it.More(); it.Next()) {
        if (!holders.IsBound(it.Current())) {
          holders.Bind(it.Current(), {});
        }
        holders.ChangeFind(it.Current()).push_back(k);
      }
    }
    std::vector<TopoDS_Shell> shells;
    for (std::size_t k = 0; k < pieces.size(); ++k) {
      if (group[k] >= 0) {
        continue;
      }
      TopoDS_Shell shell;
      builder.MakeShell(shell);
      std::vector<std::size_t> open{k};
      group[k] = static_cast<int>(shells.size());
      while (!open.empty()) {
        const std::size_t now = open.back();
        open.pop_back();
        builder.Add(shell, pieces[now].face);
        for (TopExp_Explorer it(pieces[now].face, TopAbs_EDGE); it.More(); it.Next()) {
          for (const std::size_t next : holders.Find(it.Current())) {
            if (group[next] < 0) {
              group[next] = group[k];
              open.push_back(next);
            }
          }
        }
      }
      shell.Closed(BRep_Tool::IsClosed(shell));
      shells.push_back(shell);
    }
    TopoDS_Shape result;
    if (shells.size() == 1) {
      result = shells.front();
    } else {
      TopoDS_Compound compound;
      builder.MakeCompound(compound);
      for (const TopoDS_Shell& shell : shells) {
        builder.Add(compound, shell);
      }
      result = compound;
    }
    BRepLib::EncodeRegularity(result, 1.0e-3);
    if (!BRepCheck_Analyzer(result).IsValid()) {
      const std::optional<detail::CheckFinding> finding = detail::check_finding(result);
      throw std::runtime_error(placed_error(what + " did not come out as valid surfaces; use another radius",
                                            what + " did not come out as valid surfaces; use another radius" + (finding ? finding->text : std::string()), {}));
    }
    detail::FaceNamer namer(result);
    for (const Cut::Piece& piece : pieces) {
      for (const std::string& name : piece.names) {
        namer.add(piece.face, name);
      }
    }
    namer.finish();
    const ShapePtr shape = namer.shape();
    std::vector<Shape::NamedOpenEdge> kept;
    for (const Shape::NamedOpenEdge& named : open_edges) {
      if (shape->edge_index(named.edge) >= 0) {
        kept.push_back(named);
      }
    }
    if (!kept.empty()) {
      shape->set_open_edge_names(kept);
    }
    return shape;
  }

  std::string m_feature;
  const FaceBlend& m_asked;
  std::array<ShapePtr, 2> m_bodies;
  bool m_one_body = false;
  std::array<Side, 2> m_sides;
  std::array<Cloud, 2> m_clouds;
  double m_size = 0.0;
  Law m_law;
  Law m_mean_law;
  std::unique_ptr<Roller> m_roller;
  March m_march;
  Spine m_spine;
  std::unique_ptr<Track> m_track;
  Ending m_start;
  Ending m_finish;
  int m_degree = 2;
  std::vector<Patch> m_patches;
  std::vector<std::string> m_infos;
  std::exception_ptr m_trim_refusal;
};

} // namespace

FaceBlendResult face_blend(const std::string& feature, const FaceBlend& blend) {
  return detail::run("face blend", [&] {
    try {
      return Blender(feature, blend).run();
    } catch (const std::invalid_argument& refusal) {
      throw std::invalid_argument(std::string("face blend: ") + refusal.what());
    }
  });
}

} // namespace mitcad::geometry
