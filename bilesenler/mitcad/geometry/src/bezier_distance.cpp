// SPDX-License-Identifier: MIT
#include "bezier_distance.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>

namespace mitcad::geometry::detail {
namespace {

// Distances (mm) closer than this are not told apart.
constexpr double kSame = 1e-8;
// Rounding in the polynomial, of the squared size it is made from.
constexpr double kRounding = 4e-15;
// Halvings after which a part is a point.
constexpr int kDeepest = 72;

double choose(int n, int k) {
  double out = 1.0;
  for (int i = 1; i <= k; ++i) {
    out = out * (n - k + i) / i;
  }
  return out;
}

// The largest degree of a net: twice OpenCASCADE's largest.
constexpr std::size_t kMostOrder = 52;
using Row = std::array<double, kMostOrder>;

// One degree up, in place: `row` holds the Bernstein polynomials of degree
// `degree` - 1 at t.
void raise(Row& row, int degree, double t) {
  const auto n = static_cast<std::size_t>(degree);
  row[n] = t * row[n - 1];
  for (std::size_t k = n - 1; k > 0; --k) {
    row[k] = (1.0 - t) * row[k] + t * row[k - 1];
  }
  row[0] *= 1.0 - t;
}

void values(int n, double t, Row& row) {
  row[0] = 1.0;
  for (int k = 1; k <= n; ++k) {
    raise(row, k, t);
  }
}

// The Bernstein polynomials of degree n at t with their first two
// derivatives.
struct Basis {
  Row value;
  Row first;
  Row second;

  Basis(int n, double t) {
    first[0] = second[0] = 0.0;
    value[0] = 1.0;
    // From the differences of the degrees below.
    const auto apart = [](const Row& from, int degree, double times, Row& out) {
      for (int i = 0; i <= degree + 1; ++i) {
        const auto k = static_cast<std::size_t>(i);
        out[k] = times * ((i > 0 ? from[k - 1] : 0.0) - (i <= degree ? from[k] : 0.0));
      }
    };
    for (int k = 1; k <= n; ++k) {
      if (k == n - 1) {
        Row once;
        apart(value, n - 2, n - 1, once);
        apart(once, n - 1, n, second);
      }
      if (k == n) {
        apart(value, n - 1, n, first);
      }
      raise(value, k, t);
    }
    if (n == 1) {
      second[1] = 0.0;
    }
  }
};

} // namespace

BezierPatch::BezierPatch(int degree_u, int degree_v, const std::vector<gp_Pnt>& poles,
                         const std::vector<double>& weights)
    : u_degree(degree_u), v_degree(degree_v) {
  constexpr double kInfinity = std::numeric_limits<double>::infinity();
  low = {kInfinity, kInfinity, kInfinity};
  high = {-kInfinity, -kInfinity, -kInfinity};
  for (const gp_Pnt& p : poles) {
    for (int k = 0; k < 3; ++k) {
      const auto i = static_cast<std::size_t>(k);
      low[i] = std::min(low[i], p.Coord(k + 1));
      high[i] = std::max(high[i], p.Coord(k + 1));
    }
  }
  m_origin = gp_XYZ(0.5 * (low[0] + high[0]), 0.5 * (low[1] + high[1]), 0.5 * (low[2] + high[2]));
  // The weights to about 1, so that the polynomial keeps to lengths.
  const double heaviest = *std::max_element(weights.begin(), weights.end());
  std::vector<gp_XYZ> x;
  std::vector<double> w;
  for (std::size_t i = 0; i < poles.size(); ++i) {
    const double weight = weights[i] / heaviest;
    m_rational = m_rational || std::abs(weight - 1.0) > 1e-14;
    const gp_XYZ off = poles[i].XYZ() - m_origin;
    m_size2 = std::max(m_size2, off.SquareModulus());
    x.push_back(off * weight);
    w.push_back(weight);
  }
  const int nu = 2 * u_degree;
  const int nv = 2 * v_degree;
  const auto count = static_cast<std::size_t>((nu + 1) * (nv + 1));
  m_square.assign(count, 0.0);
  m_mixed.assign(count, gp_XYZ(0.0, 0.0, 0.0));
  m_weight.assign(count, 0.0);
  for (int i = 0; i <= u_degree; ++i) {
    for (int k = 0; k <= u_degree; ++k) {
      const double cu = choose(u_degree, i) * choose(u_degree, k) / choose(nu, i + k);
      for (int j = 0; j <= v_degree; ++j) {
        for (int l = 0; l <= v_degree; ++l) {
          const double c = cu * choose(v_degree, j) * choose(v_degree, l) / choose(nv, j + l);
          const auto a = static_cast<std::size_t>(i * (v_degree + 1) + j);
          const auto b = static_cast<std::size_t>(k * (v_degree + 1) + l);
          const auto at = static_cast<std::size_t>((i + k) * (nv + 1) + j + l);
          m_square[at] += c * x[a].Dot(x[b]);
          m_mixed[at] += x[a] * (c * w[b]);
          m_weight[at] += c * w[a] * w[b];
        }
      }
    }
  }
}

class PatchSearch {
public:
  PatchSearch(const BezierPatch& patch, const gp_Pnt& p, PatchFeet& feet)
      : m_patch(patch), m_feet(feet), m_nu(2 * patch.u_degree), m_nv(2 * patch.v_degree),
        m_count(static_cast<std::size_t>((m_nu + 1) * (m_nv + 1))), m_nets(patch.m_rational ? 2 : 1) {
    const gp_XYZ q = p.XYZ() - patch.m_origin;
    const double q2 = q.SquareModulus();
    m_noise = kRounding * (q2 + patch.m_size2);
    m_net.resize(m_count);
    std::vector<double> whole(m_count * m_nets);
    for (std::size_t i = 0; i < m_count; ++i) {
      whole[i] = patch.m_square[i] - 2.0 * q.Dot(patch.m_mixed[i]) + q2 * patch.m_weight[i];
      if (m_nets == 2) {
        whole[m_count + i] = patch.m_weight[i];
      }
    }
    part(whole.data(), {0.0, 1.0, 0.0, 1.0}, 0);
  }

private:
  using Window = std::array<double, 4>;

  std::size_t at(int i, int j) const { return static_cast<std::size_t>(i * (m_nv + 1) + j); }
  double weight(const double* f, std::size_t i) const { return m_nets == 2 ? f[m_count + i] : 1.0; }

  // The range of the net's differences and what it tells.
  struct Shape {
    bool sloped = false; // no level place
    bool convex = false;
    double bend_u = 0.0;
    double bend_v = 0.0;
  };

  // Of F - g C.
  Shape shape(const double* f, double g) const {
    constexpr double kInfinity = std::numeric_limits<double>::infinity();
    const auto h = [&](int i, int j) { return f[at(i, j)] - g * weight(f, at(i, j)); };
    double u_low = kInfinity;
    double u_high = -kInfinity;
    double v_low = kInfinity;
    double v_high = -kInfinity;
    double uu_low = kInfinity;
    double vv_low = kInfinity;
    double uv = 0.0;
    Shape out;
    for (int i = 0; i <= m_nu; ++i) {
      for (int j = 0; j <= m_nv; ++j) {
        const double here = h(i, j);
        if (i < m_nu) {
          const double d = h(i + 1, j) - here;
          u_low = std::min(u_low, d);
          u_high = std::max(u_high, d);
          if (i + 1 < m_nu) {
            const double b = m_nu * (m_nu - 1) * (h(i + 2, j) - h(i + 1, j) - d);
            uu_low = std::min(uu_low, b);
            out.bend_u = std::max(out.bend_u, std::abs(b));
          }
        }
        if (j < m_nv) {
          const double d = h(i, j + 1) - here;
          v_low = std::min(v_low, d);
          v_high = std::max(v_high, d);
          if (j + 1 < m_nv) {
            const double b = m_nv * (m_nv - 1) * (h(i, j + 2) - h(i, j + 1) - d);
            vv_low = std::min(vv_low, b);
            out.bend_v = std::max(out.bend_v, std::abs(b));
          }
          if (i < m_nu) {
            uv = std::max(uv, std::abs(m_nu * m_nv * (h(i + 1, j + 1) - h(i + 1, j) - d)));
          }
        }
      }
    }
    out.sloped = u_low > m_noise || u_high < -m_noise || (m_nv > 0 && (v_low > m_noise || v_high < -m_noise));
    const double rounding = 8.0 * m_nu * m_nu * m_noise;
    out.convex = m_nv > 0 ? uu_low > rounding && vv_low > 0.0 && uu_low * vv_low > uv * uv : uu_low > rounding;
    if (uv > std::max(out.bend_u, out.bend_v)) {
      // A twisted part is halved either way in turn.
      out.bend_u = out.bend_v = uv;
    }
    return out;
  }

  // The lowest place of the convex F - g C over the part, and whether the
  // slope is level there.
  bool lowest(const double* f, double g, double& s, double& t) {
    for (std::size_t i = 0; i < m_count; ++i) {
      m_net[i] = f[i] - g * weight(f, i);
    }
    bool level = false;
    double now = value(m_net.data(), s, t);
    for (int round = 0; round < 60; ++round) {
      const Basis bu(m_nu, s);
      const Basis bv(m_nv, t);
      double gs = 0.0;
      double gt = 0.0;
      double ss = 0.0;
      double tt = 0.0;
      double st = 0.0;
      for (int i = 0; i <= m_nu; ++i) {
        double r0 = 0.0;
        double r1 = 0.0;
        double r2 = 0.0;
        for (int j = 0; j <= m_nv; ++j) {
          const double n = m_net[at(i, j)];
          const auto k = static_cast<std::size_t>(j);
          r0 += n * bv.value[k];
          r1 += n * bv.first[k];
          r2 += n * bv.second[k];
        }
        const auto k = static_cast<std::size_t>(i);
        gs += r0 * bu.first[k];
        gt += r1 * bu.value[k];
        ss += r0 * bu.second[k];
        st += r1 * bu.first[k];
        tt += r2 * bu.value[k];
      }
      // Held at a side the slope presses against.
      const bool hold_s = (s <= 0.0 && gs > 0.0) || (s >= 1.0 && gs < 0.0);
      const bool hold_t = m_nv == 0 || (t <= 0.0 && gt > 0.0) || (t >= 1.0 && gt < 0.0);
      const double flat_s = 1e-7 * (std::abs(ss) + std::abs(st));
      const double flat_t = 1e-7 * (std::abs(tt) + std::abs(st));
      level = (!hold_s || std::abs(gs) <= flat_s) && (m_nv == 0 || !hold_t || std::abs(gt) <= flat_t);
      double ds = 0.0;
      double dt = 0.0;
      if (!hold_s && !hold_t) {
        const double det = ss * tt - st * st;
        ds = (st * gt - tt * gs) / det;
        dt = (st * gs - ss * gt) / det;
      } else if (!hold_s) {
        ds = -gs / ss;
      } else if (!hold_t) {
        dt = -gt / tt;
      }
      // Near enough: the caller follows it to the end on the exact surface.
      if (std::abs(ds) + std::abs(dt) < 1e-9) {
        break;
      }
      double share = 1.0;
      bool moved = false;
      for (int half = 0; half < 20; ++half, share *= 0.5) {
        const double next_s = std::clamp(s + share * ds, 0.0, 1.0);
        const double next_t = std::clamp(t + share * dt, 0.0, 1.0);
        const double then = value(m_net.data(), next_s, next_t);
        if (then < now) {
          moved = std::abs(next_s - s) + std::abs(next_t - t) > 1e-10;
          s = next_s;
          t = next_t;
          now = then;
          break;
        }
      }
      if (!moved) {
        break;
      }
    }
    return level;
  }

  double value(const double* net, double s, double t) const {
    Row bu;
    Row bv;
    values(m_nu, s, bu);
    values(m_nv, t, bv);
    double out = 0.0;
    for (int i = 0; i <= m_nu; ++i) {
      double row = 0.0;
      for (int j = 0; j <= m_nv; ++j) {
        row += net[at(i, j)] * bv[static_cast<std::size_t>(j)];
      }
      out += row * bu[static_cast<std::size_t>(i)];
    }
    return out;
  }

  void take(const Window& w, double s, double t, bool level) {
    const double u = w[0] + (w[1] - w[0]) * s;
    const double v = w[2] + (w[3] - w[2]) * t;
    m_feet.take(m_patch.u[0] + (m_patch.u[1] - m_patch.u[0]) * u, m_patch.v[0] + (m_patch.v[1] - m_patch.v[0]) * v,
                level);
  }

  // The least of the net's coefficients of F - g C.
  double least(const double* f, double g) const {
    double out = std::numeric_limits<double>::infinity();
    for (std::size_t i = 0; i < m_count; ++i) {
      out = std::min(out, f[i] - g * weight(f, i));
    }
    return out;
  }

  void part(const double* f, const Window& window, int depth) {
    const double r = m_feet.limit();
    if (!(r > 0.0)) {
      return;
    }
    // Not nearer by more than kSame, rounding aside.
    const double slack = 2.0 * r * kSame - m_noise;
    if (r < std::numeric_limits<double>::infinity() && least(f, r * r) >= -slack) {
      return;
    }
    // Between the least the squared distance can be here and the largest
    // that matters.
    double from = std::numeric_limits<double>::infinity();
    double to = 0.0;
    for (std::size_t i = 0; i < m_count; ++i) {
      const double d = f[i] / weight(f, i);
      from = std::min(from, d);
      to = std::max(to, d);
    }
    from = std::max(from, 0.0);
    to = std::min(to, r * r);
    const Shape upper = shape(f, to);
    const Shape lower = m_nets == 2 ? shape(f, from) : upper;
    if (upper.sloped && lower.sloped && same_slope(f, from, to)) {
      if (m_nv == 0) {
        // One of the curve's ends is its nearest place.
        take(window, f[0] / weight(f, 0) <= f[m_count - 1] / weight(f, m_count - 1) ? 0.0 : 1.0, 0.0, false);
        return;
      }
      return;
    }
    if (upper.convex && lower.convex) {
      double s = 0.5;
      double t = m_nv > 0 ? 0.5 : 0.0;
      double g = to;
      bool level = false;
      for (int round = 0; round < 30; ++round) {
        level = lowest(f, g, s, t);
        if (m_nets == 1) {
          break;
        }
        const double next = value(f, s, t) / value(f + m_count, s, t);
        if (std::abs(next - g) <= 1e-11 * (g + next)) {
          break;
        }
        g = next;
      }
      if (level || m_nv == 0) {
        take(window, s, t, level);
      }
      return;
    }
    // Everywhere as far (round a centre): any place tells it, and where the
    // face ends inside the part, its edge does.
    if (std::sqrt(to) - std::sqrt(from) <= kSame) {
      take(window, 0.5, m_nv > 0 ? 0.5 : 0.0, true);
      return;
    }
    if (depth >= kDeepest) {
      take(window, 0.5, m_nv > 0 ? 0.5 : 0.0, true);
      return;
    }
    const bool along_u =
        m_nv == 0 || (upper.bend_u == upper.bend_v ? depth % 2 == 0 : upper.bend_u > upper.bend_v);
    std::vector<double> halves(2 * m_count * m_nets);
    double* left = halves.data();
    double* right = halves.data() + m_count * m_nets;
    halve(f, along_u, left, right);
    Window a = window;
    Window b = window;
    if (along_u) {
      a[1] = b[0] = 0.5 * (window[0] + window[1]);
    } else {
      a[3] = b[2] = 0.5 * (window[2] + window[3]);
    }
    if (least(left, r * r) <= least(right, r * r)) {
      part(left, a, depth + 1);
      part(right, b, depth + 1);
    } else {
      part(right, b, depth + 1);
      part(left, a, depth + 1);
    }
  }

  // For a rational patch the slope must keep one sign over the whole range
  // of distances: the same one at both its ends.
  bool same_slope(const double* f, double from, double to) const {
    if (m_nets == 1) {
      return true;
    }
    const auto signs = [&](double g, int du, int dv) {
      bool up = true;
      bool down = true;
      for (int i = 0; i + du <= m_nu; ++i) {
        for (int j = 0; j + dv <= m_nv; ++j) {
          const std::size_t a = at(i, j);
          const std::size_t b = at(i + du, j + dv);
          const double d = f[b] - f[a] - g * (weight(f, b) - weight(f, a));
          up = up && d > m_noise;
          down = down && d < -m_noise;
        }
      }
      return up ? 1 : down ? -1 : 0;
    };
    const int u = signs(from, 1, 0);
    if (u != 0 && u == signs(to, 1, 0)) {
      return true;
    }
    const int v = m_nv > 0 ? signs(from, 0, 1) : 0;
    return v != 0 && v == signs(to, 0, 1);
  }

  void halve(const double* f, bool along_u, double* left, double* right) const {
    const int n = along_u ? m_nu : m_nv;
    const int lines = along_u ? m_nv : m_nu;
    std::copy(f, f + m_count * m_nets, right);
    for (std::size_t net = 0; net < m_nets; ++net) {
      double* l = left + net * m_count;
      double* r = right + net * m_count;
      for (int line = 0; line <= lines; ++line) {
        const auto index = [&](int k) { return along_u ? at(k, line) : at(line, k); };
        for (int k = 0; k <= n; ++k) {
          l[index(k)] = r[index(0)];
          for (int i = 0; i < n - k; ++i) {
            r[index(i)] = 0.5 * (r[index(i)] + r[index(i + 1)]);
          }
        }
      }
    }
  }

  const BezierPatch& m_patch;
  PatchFeet& m_feet;
  int m_nu;
  int m_nv;
  std::size_t m_count;
  std::size_t m_nets;
  double m_noise = 0.0;
  std::vector<double> m_net;
};

namespace {

// The feet on a side of a patch as feet of the patch.
class SideFeet final : public PatchFeet {
public:
  SideFeet(const BezierPatch::Side& side, PatchFeet& feet) : m_side(side), m_feet(feet) {}
  double limit() const override { return m_feet.limit(); }
  void take(double t, double, bool) override {
    m_side.along_u ? m_feet.take(t, m_side.at, false) : m_feet.take(m_side.at, t, false);
  }

private:
  const BezierPatch::Side& m_side;
  PatchFeet& m_feet;
};

} // namespace

void search_patch(const BezierPatch& patch, const gp_Pnt& p, PatchFeet& feet) {
  for (const BezierPatch::Side& side : patch.creases) {
    SideFeet on_side(side, feet);
    PatchSearch(side.curve, p, on_side);
  }
  PatchSearch(patch, p, feet);
}

} // namespace mitcad::geometry::detail
