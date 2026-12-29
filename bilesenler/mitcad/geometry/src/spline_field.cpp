// SPDX-License-Identifier: MIT
#include "spline_field.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <utility>

#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>

#include "util.hpp"

namespace mitcad::geometry::detail {
namespace {

std::size_t at(int i) { return static_cast<std::size_t>(i); }

// Gauss points and weights on [-1, 1] (Newton on the Legendre polynomial).
std::vector<std::pair<double, double>> gauss(int n) {
  std::vector<std::pair<double, double>> found;
  for (int i = 0; i < n; ++i) {
    double x = std::cos(3.14159265358979323846 * (i + 0.75) / (n + 0.5));
    double slope = 1.0;
    for (int step = 0; step < 50; ++step) {
      double p0 = 1.0;
      double p1 = x;
      for (int k = 2; k <= n; ++k) {
        const double p2 = ((2.0 * k - 1.0) * x * p1 - (k - 1.0) * p0) / k;
        p0 = p1;
        p1 = p2;
      }
      slope = n * (x * p1 - p0) / (x * x - 1.0);
      const double move = p1 / slope;
      x -= move;
      if (std::abs(move) < 1.0e-15) {
        break;
      }
    }
    found.emplace_back(x, 2.0 / ((1.0 - x * x) * slope * slope));
  }
  return found;
}

double dot(const double* a, const double* b, int n) {
  double s0 = 0.0, s1 = 0.0, s2 = 0.0, s3 = 0.0;
  int i = 0;
  for (; i + 4 <= n; i += 4) {
    s0 += a[i] * b[i];
    s1 += a[i + 1] * b[i + 1];
    s2 += a[i + 2] * b[i + 2];
    s3 += a[i + 3] * b[i + 3];
  }
  for (; i < n; ++i) {
    s0 += a[i] * b[i];
  }
  return (s0 + s1) + (s2 + s3);
}

// A symmetric positive definite matrix whose rows start at most `band`
// before the diagonal, factored in place.
class BandedMatrix {
public:
  BandedMatrix(int n, int band) : m_n(n), m_band(band), m_values(at(n) * at(band + 1), 0.0), m_from(at(n), 0) {}

  void add(int i, int j, double value) {
    if (j <= i) {
      entry(i, j) += value;
    }
  }

  double diagonal(int i) const { return entry(i, i); }

  void factor() {
    for (int i = 0; i < m_n; ++i) {
      int from = std::max(0, i - m_band);
      while (from < i && entry(i, from) == 0.0) {
        ++from;
      }
      m_from[at(i)] = from;
    }
    // A block of columns at a time, less what the blocks before it hold, so
    // that the parts in use stay in the processor's caches.
    constexpr int kBlock = 48;
    for (int first = 0; first < m_n; first += kBlock) {
      throw_if_cancelled();
      const int last = std::min(first + kBlock, m_n);
      const int rows = std::min(last + m_band, m_n);
      for (int k = std::max(0, first - m_band) / kBlock * kBlock; k < first; k += kBlock) {
        for (int i = first; i < std::min(k + kBlock + m_band, rows); ++i) {
          for (int j = first; j < std::min(last, i + 1); ++j) {
            const int from = std::max({k, m_from[at(i)], m_from[at(j)]});
            if (from < k + kBlock) {
              entry(i, j) -= dot(&entry(i, from), &entry(j, from), k + kBlock - from);
            }
          }
        }
      }
      for (int i = first; i < rows; ++i) {
        for (int j = std::max(first, m_from[at(i)]); j < std::min(last, i + 1); ++j) {
          const int from = std::max({first, m_from[at(i)], m_from[at(j)]});
          const double rest = from < j ? dot(&entry(i, from), &entry(j, from), j - from) : 0.0;
          const double value = entry(i, j) - rest;
          if (j < i) {
            entry(i, j) = value / entry(j, j);
          } else if (value > 0.0) {
            entry(i, i) = std::sqrt(value);
          } else {
            throw UnevenField();
          }
        }
      }
    }
  }

  // At three right sides together: the matrix, too large for the
  // processor's caches, is gone through once for all.
  void solve(std::array<std::vector<double>, 3>& sides) const {
    for (int i = 0; i < m_n; ++i) {
      const int from = m_from[at(i)];
      for (std::vector<double>& x : sides) {
        const double rest = from < i ? dot(&entry(i, from), &x[at(from)], i - from) : 0.0;
        x[at(i)] = (x[at(i)] - rest) / entry(i, i);
      }
    }
    for (int i = m_n - 1; i >= 0; --i) {
      const int from = m_from[at(i)];
      const double* row = &entry(i, from);
      for (std::vector<double>& x : sides) {
        const double value = x[at(i)] / entry(i, i);
        x[at(i)] = value;
        double* before = &x[at(from)];
        for (int j = 0; j < i - from; ++j) {
          before[j] -= row[j] * value;
        }
      }
    }
  }

private:
  double& entry(int i, int j) { return m_values[at(i) * at(m_band + 1) + at(j - i + m_band)]; }
  const double& entry(int i, int j) const { return m_values[at(i) * at(m_band + 1) + at(j - i + m_band)]; }

  int m_n;
  int m_band;
  std::vector<double> m_values;
  std::vector<int> m_from;
};

// How a field's unknowns are numbered: the functions of one way run
// fastest; a periodic slow way is folded so that its two ends lie side by
// side.
struct Numbering {
  bool u_fast = false;
  int fast = 0;
  int slow = 0;
  bool folded = false;
  int band = 0;

  Numbering(const SplineSpace& u, const SplineSpace& v) {
    u_fast = u.periodic() != v.periodic() ? u.periodic() : u.count() < v.count();
    const SplineSpace& quick = u_fast ? u : v;
    const SplineSpace& other = u_fast ? v : u;
    fast = quick.count();
    slow = other.count();
    folded = other.periodic();
    const int reach = std::min(folded ? 2 * other.degree() + 1 : other.degree(), slow - 1);
    band = std::min(reach * fast + fast - 1, fast * slow - 1);
  }

  int operator()(int iu, int iv) const {
    const int f = u_fast ? iu : iv;
    int s = u_fast ? iv : iu;
    if (folded) {
      s = 2 * s < slow ? 2 * s : 2 * (slow - 1 - s) + 1;
    }
    return s * fast + f;
  }
};

double choose(int n, int k) {
  double value = 1.0;
  for (int i = 1; i <= k; ++i) {
    value = value * (n - k + i) / i;
  }
  return value;
}

// A square matrix factored for solving at several right sides (row
// pivots).
class SquareMatrix {
public:
  explicit SquareMatrix(int n) : m_n(n), m_a(at(n) * at(n), 0.0), m_row(at(n)) {}
  double& operator()(int i, int j) { return m_a[at(i) * at(m_n) + at(j)]; }

  void factor() {
    SquareMatrix& a = *this;
    for (int i = 0; i < m_n; ++i) {
      m_row[at(i)] = i;
    }
    for (int k = 0; k < m_n; ++k) {
      int best = k;
      for (int i = k + 1; i < m_n; ++i) {
        if (std::abs(a(i, k)) > std::abs(a(best, k))) {
          best = i;
        }
      }
      if (!(std::abs(a(best, k)) > 1.0e-14)) {
        throw std::runtime_error("the surface's points do not determine it");
      }
      if (best != k) {
        for (int j = 0; j < m_n; ++j) {
          std::swap(a(k, j), a(best, j));
        }
        std::swap(m_row[at(k)], m_row[at(best)]);
      }
      for (int i = k + 1; i < m_n; ++i) {
        if (a(i, k) == 0.0) {
          continue;
        }
        const double share = a(i, k) / a(k, k);
        a(i, k) = share;
        for (int j = k + 1; j < m_n; ++j) {
          a(i, j) -= share * a(k, j);
        }
      }
    }
  }

  void solve(std::vector<gp_XYZ>& x) {
    SquareMatrix& a = *this;
    std::vector<gp_XYZ> y(at(m_n));
    for (int i = 0; i < m_n; ++i) {
      gp_XYZ value = x[at(m_row[at(i)])];
      for (int j = 0; j < i; ++j) {
        if (a(i, j) != 0.0) {
          value -= y[at(j)] * a(i, j);
        }
      }
      y[at(i)] = value;
    }
    for (int i = m_n - 1; i >= 0; --i) {
      gp_XYZ value = y[at(i)];
      for (int j = i + 1; j < m_n; ++j) {
        if (a(i, j) != 0.0) {
          value -= y[at(j)] * a(i, j);
        }
      }
      y[at(i)] = value / a(i, i);
    }
    x = std::move(y);
  }

private:
  int m_n;
  std::vector<double> m_a;
  std::vector<int> m_row;
};

} // namespace

SplineSpace::SplineSpace(double first, double last, int degree, std::vector<SplineBreak> breaks, bool periodic)
    : m_degree(degree), m_periodic(periodic), m_first(first), m_last(last), m_breaks(std::move(breaks)) {
  if (degree < 1 || degree > kMostDegree || !(last > first)) {
    throw std::invalid_argument("a spline's degree or range is not usable");
  }
  std::sort(m_breaks.begin(), m_breaks.end(), [](const SplineBreak& a, const SplineBreak& b) { return a.at < b.at; });
  std::vector<double> inside;
  for (const SplineBreak& knot : m_breaks) {
    for (int k = 0; k < std::clamp(degree - knot.continuity, 1, degree); ++k) {
      inside.push_back(knot.at);
    }
  }
  if (!periodic) {
    m_flat.assign(at(degree + 1), first);
    m_flat.insert(m_flat.end(), inside.begin(), inside.end());
    m_flat.insert(m_flat.end(), at(degree + 1), last);
    m_count = static_cast<int>(m_flat.size()) - degree - 1;
    return;
  }
  std::vector<double> once{first};
  once.insert(once.end(), inside.begin(), inside.end());
  m_count = static_cast<int>(once.size());
  if (m_count <= 2 * degree) {
    throw std::invalid_argument("a periodic spline has too few knots");
  }
  const double period = last - first;
  for (int k = -degree; k <= m_count + degree; ++k) {
    const int turns = k < 0 ? -1 : k / m_count;
    m_flat.push_back(once[at(k - turns * m_count)] + turns * period);
  }
}

int SplineSpace::span(double x) const {
  // The last span that starts at or before x, among those of some length.
  const auto low = m_flat.begin() + m_degree;
  const auto high = m_flat.end() - m_degree - 1;
  if (x >= *high) {
    int k = static_cast<int>(high - m_flat.begin()) - 1;
    while (m_flat[at(k)] >= m_flat[at(k + 1)]) {
      --k;
    }
    return k;
  }
  if (x <= *low) {
    int k = m_degree;
    while (m_flat[at(k)] >= m_flat[at(k + 1)]) {
      ++k;
    }
    return k;
  }
  return static_cast<int>(std::upper_bound(low, high, x) - m_flat.begin()) - 1;
}

int SplineSpace::on_span(int k, double x, int order, Values& values) const {
  const int p = m_degree;
  // The triangle of functions and knot differences (de Boor, Cox), then the
  // derivatives from its lower degrees.
  double table[kMostDegree + 1][kMostDegree + 1];
  double left[kMostDegree + 1];
  double right[kMostDegree + 1];
  table[0][0] = 1.0;
  for (int j = 1; j <= p; ++j) {
    left[j] = x - m_flat[at(k + 1 - j)];
    right[j] = m_flat[at(k + j)] - x;
    double saved = 0.0;
    for (int r = 0; r < j; ++r) {
      table[j][r] = right[r + 1] + left[j - r];
      const double part = table[r][j - 1] / table[j][r];
      table[r][j] = saved + right[r + 1] * part;
      saved = left[j - r] * part;
    }
    table[j][j] = saved;
  }
  values.assign(at(order + 1), std::vector<double>(at(p + 1), 0.0));
  for (int j = 0; j <= p; ++j) {
    values[0][at(j)] = table[j][p];
  }
  for (int r = 0; r <= p; ++r) {
    double a[2][kMostDegree + 1] = {};
    int now = 1;
    int before = 0;
    a[0][0] = 1.0;
    for (int d = 1; d <= std::min(order, p); ++d) {
      double sum = 0.0;
      const int rk = r - d;
      const int pk = p - d;
      if (r >= d) {
        a[now][0] = a[before][0] / table[pk + 1][rk];
        sum = a[now][0] * table[rk][pk];
      }
      const int j1 = rk >= -1 ? 1 : -rk;
      const int j2 = r - 1 <= pk ? d - 1 : p - r;
      for (int j = j1; j <= j2; ++j) {
        a[now][j] = (a[before][j] - a[before][j - 1]) / table[pk + 1][rk + j];
        sum += a[now][j] * table[rk + j][pk];
      }
      if (r <= pk) {
        a[now][d] = -a[before][d - 1] / table[pk + 1][r];
        sum += a[now][d] * table[r][pk];
      }
      values[at(d)][at(r)] = sum;
      std::swap(now, before);
    }
  }
  double factor = p;
  for (int d = 1; d <= std::min(order, p); ++d) {
    for (double& value : values[at(d)]) {
      value *= factor;
    }
    factor *= p - d;
  }
  return k - p;
}

std::vector<double> SplineSpace::products(int order) const {
  std::vector<double> result(at(m_count) * at(m_count), 0.0);
  const std::vector<std::pair<double, double>> points = gauss(m_degree + 1);
  Values values;
  for (std::size_t s = at(m_degree); s + at(m_degree) + 1 < m_flat.size(); ++s) {
    const double a = m_flat[s];
    const double b = m_flat[s + 1];
    if (!(b > a)) {
      continue;
    }
    for (const auto& [x, w] : points) {
      const int place = evaluate(0.5 * (a + b) + 0.5 * (b - a) * x, order, values);
      const std::vector<double>& row = values[at(order)];
      for (int i = 0; i <= m_degree; ++i) {
        for (int j = 0; j <= m_degree; ++j) {
          result[at(index(place + i)) * at(m_count) + at(index(place + j))] +=
              0.5 * (b - a) * w * row[at(i)] * row[at(j)];
        }
      }
    }
  }
  return result;
}

std::vector<double> SplineSpace::jumps(int order, int bending, double reach) const {
  std::vector<double> result(at(m_count) * at(m_count), 0.0);
  Values before;
  Values after;
  for (const SplineBreak& knot : m_breaks) {
    if (order >= bending || order <= knot.continuity || !(knot.at > m_first && knot.at < m_last)) {
      continue;
    }
    const auto next = std::upper_bound(m_flat.begin(), m_flat.end(), knot.at);
    const auto here = std::lower_bound(m_flat.begin(), m_flat.end(), knot.at);
    const int from = on_span(static_cast<int>(here - m_flat.begin()) - 1, knot.at, order, before);
    const int to = on_span(static_cast<int>(next - m_flat.begin()) - 1, knot.at, order, after);
    std::vector<double> jump(at(to - from + m_degree + 1), 0.0);
    for (int i = 0; i <= m_degree; ++i) {
      jump[at(i)] -= before[at(order)][at(i)];
      jump[at(to - from + i)] += after[at(order)][at(i)];
    }
    const double share = std::pow(reach, 2 * (order - bending) + 1);
    for (std::size_t i = 0; i < jump.size(); ++i) {
      for (std::size_t j = 0; j < jump.size(); ++j) {
        result[at(index(from + static_cast<int>(i))) * at(m_count) + at(index(from + static_cast<int>(j)))] +=
            share * jump[i] * jump[j];
      }
    }
  }
  return result;
}

std::vector<double> SplineSpace::places() const {
  std::vector<double> result;
  for (int i = 0; i < m_count; ++i) {
    double sum = 0.0;
    for (int k = 1; k <= m_degree; ++k) {
      sum += m_flat[at(i + k)];
    }
    result.push_back(std::clamp(sum / m_degree, m_first, m_last));
  }
  return result;
}

SplineField::SplineField(SplineSpace u, SplineSpace v)
    : m_u(std::move(u)), m_v(std::move(v)), m_c(at(m_u.count()) * at(m_v.count()), {0.0, 0.0, 0.0}) {}

void SplineField::keep_still(const std::array<int, 4>& functions) { m_still = functions; }

bool SplineField::moves_at(double u, double v) const {
  return !((m_still[0] > 0 && u <= m_u.first()) || (m_still[1] > 0 && u >= m_u.last()) ||
           (m_still[2] > 0 && v <= m_v.first()) || (m_still[3] > 0 && v >= m_v.last()));
}

gp_Vec SplineField::along(double u, double v, const gp_Vec2d& d, int order) const {
  if (!moves_at(u, v)) {
    return {};
  }
  SplineSpace::Values bu;
  SplineSpace::Values bv;
  const int pu = m_u.evaluate(u, order, bu);
  const int pv = m_v.evaluate(v, order, bv);
  std::array<double, 3> sum{};
  for (int i = 0; i <= m_u.degree(); ++i) {
    for (int j = 0; j <= m_v.degree(); ++j) {
      double share = 0.0;
      for (int k = 0; k <= order; ++k) {
        share += choose(order, k) * std::pow(d.X(), k) * std::pow(d.Y(), order - k) * bu[at(k)][at(i)] *
                 bv[at(order - k)][at(j)];
      }
      const std::array<double, 3>& c = m_c[at(m_u.index(pu + i)) * at(m_v.count()) + at(m_v.index(pv + j))];
      for (std::size_t x = 0; x < 3; ++x) {
        sum[x] += share * c[x];
      }
    }
  }
  return gp_Vec(sum[0], sum[1], sum[2]);
}

double SplineField::cost() const {
  const Numbering number(m_u, m_v);
  return 0.5 * static_cast<double>(number.fast) * number.slow * static_cast<double>(number.band) * number.band;
}

double SplineField::solve(int bending, double scale_u, double scale_v, const std::vector<Condition>& conditions,
                          double hold, double smooth, bool exact) {
  // A condition counts this much more than the bending of the functions it
  // is about: enough that the forces that make up what is still missed are
  // found in a few steps, and not so much that the bending is lost in
  // rounding.
  constexpr int kStarts = 10;
  constexpr int kRounds = 100;
  constexpr double kWork = 2.0e9; // multiplications for the steps, at most about
  constexpr double kReach = 0.1; // the length a bend at a knot is spread over, scaled
  const Numbering number(m_u, m_v);
  const int n = number.fast * number.slow;
  BandedMatrix matrix(n, number.band);
  const int most_rounds = std::max(100, static_cast<int>(std::min(kWork / (4.0 * n * number.band), 1.0e6)));
  const int nu = m_u.count();
  const int nv = m_v.count();
  // Which functions of a way meet each other.
  const auto near = [](const SplineSpace& space) {
    std::vector<std::vector<int>> found(at(space.count()));
    for (int i = 0; i < space.count(); ++i) {
      for (int k = -space.degree(); k <= space.degree(); ++k) {
        int j = i + k;
        if (space.periodic()) {
          j = (j + space.count()) % space.count();
        }
        if (j >= 0 && j < space.count()) {
          found[at(i)].push_back(j);
        }
      }
    }
    return found;
  };
  const std::vector<std::vector<int>> near_u = near(m_u);
  const std::vector<std::vector<int>> near_v = near(m_v);
  const auto add_products = [&](const std::vector<double>& gu, const std::vector<double>& gv, double share) {
    for (int i = 0; i < nu; ++i) {
      for (const int i2 : near_u[at(i)]) {
        const double a = share * gu[at(i) * at(nu) + at(i2)];
        for (int j = 0; j < nv; ++j) {
          const int row = number(i, j);
          for (const int j2 : near_v[at(j)]) {
            matrix.add(row, number(i2, j2), a * gv[at(j) * at(nv) + at(j2)]);
          }
        }
      }
    }
  };
  // The parameters times the scales have derivatives of order k smaller by
  // the scale's power k and lengths larger by the scale.
  const auto add_energy = [&](int order, double weight) {
    for (int k = 0; k <= order; ++k) {
      add_products(m_u.products(k), m_v.products(order - k),
                   weight * choose(order, k) * std::pow(scale_u, 1 - 2 * k) * std::pow(scale_v, 1 - 2 * (order - k)));
    }
  };
  add_energy(bending, 1.0);
  if (smooth > 0.0) {
    const int higher = std::min({m_u.degree(), m_v.degree(), 6});
    if (higher > bending) {
      add_energy(higher, std::pow(smooth, 2 * (higher - bending)));
    }
  }
  // Bends at knots are not seen by the integrals.
  for (int k = 1; k < bending; ++k) {
    add_products(m_u.jumps(k, bending, kReach / scale_u), m_v.products(0),
                 std::pow(scale_u, 1 - 2 * bending) * scale_v);
    add_products(m_u.products(0), m_v.jumps(k, bending, kReach / scale_v),
                 std::pow(scale_v, 1 - 2 * bending) * scale_u);
  }
  // A little of the field itself, so that what no condition holds stays 0.
  add_energy(0, 1.0e-7);
  // Nothing at a still end: so stiff that nothing moves it.
  const auto still = [&](int iu, int iv) {
    return iu < m_still[0] || iu >= nu - m_still[1] || iv < m_still[2] || iv >= nv - m_still[3];
  };
  for (int i = 0; i < nu; ++i) {
    for (int j = 0; j < nv; ++j) {
      if (still(i, j)) {
        const int k = number(i, j);
        matrix.add(k, k, 1.0e12 * matrix.diagonal(k));
      }
    }
  }
  struct Row {
    std::vector<int> index;
    std::vector<double> share;
  };
  std::vector<Row> rows;
  rows.reserve(conditions.size());
  std::vector<double> roots;
  std::vector<double> stiffness(at(n));
  for (int i = 0; i < n; ++i) {
    stiffness[at(i)] = matrix.diagonal(i);
  }
  for (const Condition& condition : conditions) {
    SplineSpace::Values bu;
    SplineSpace::Values bv;
    const int pu = m_u.evaluate(condition.u, condition.order, bu);
    const int pv = m_v.evaluate(condition.v, condition.order, bv);
    Row row;
    for (int i = 0; i <= m_u.degree(); ++i) {
      for (int j = 0; j <= m_v.degree(); ++j) {
        double share = 0.0;
        for (int k = 0; k <= condition.order; ++k) {
          share += choose(condition.order, k) * std::pow(condition.d.X(), k) *
                   std::pow(condition.d.Y(), condition.order - k) * bu[at(k)][at(i)] *
                   bv[at(condition.order - k)][at(j)];
        }
        row.index.push_back(number(m_u.index(pu + i), m_v.index(pv + j)));
        row.share.push_back(share);
      }
    }
    double firm = 0.0;
    for (std::size_t a = 0; a < row.index.size(); ++a) {
      const double square = row.share[a] * row.share[a];
      firm += square / stiffness[at(row.index[a])];
    }
    // The root of the condition's hold: what it pushes back with against
    // the bending alone of the functions there, however fine they are.
    roots.push_back(std::sqrt(hold * condition.weight / std::max(firm, 1.0e-300)));
    for (std::size_t a = 0; a < row.index.size(); ++a) {
      const double part = roots.back() * roots.back() * row.share[a];
      if (part == 0.0) {
        continue;
      }
      for (std::size_t b = 0; b < row.index.size(); ++b) {
        matrix.add(row.index[a], row.index[b], part * row.share[b]);
      }
    }
    rows.push_back(std::move(row));
  }
  matrix.factor();
  double missed = 0.0;
  std::vector<double> squares(conditions.size(), 0.0);
  using Sides = std::array<std::vector<double>, 3>; // of x, y and z
  const auto dot = [](const std::vector<double>& a, const std::vector<double>& b) {
    return std::inner_product(a.begin(), a.end(), b.begin(), 0.0);
  };
  // The field for these right sides of the conditions, and what each
  // condition gets of it.
  Sides solution;
  const auto answered = [&](const Sides& right, Sides& got) {
    for (std::size_t x = 0; x < 3; ++x) {
      solution[x].assign(at(n), 0.0);
      for (std::size_t r = 0; r < rows.size(); ++r) {
        const double push = right[x][r] * roots[r];
        for (std::size_t a = 0; a < rows[r].index.size(); ++a) {
          solution[x][at(rows[r].index[a])] += push * rows[r].share[a];
        }
      }
    }
    matrix.solve(solution);
    for (std::size_t x = 0; x < 3; ++x) {
      got[x].resize(rows.size());
      for (std::size_t r = 0; r < rows.size(); ++r) {
        double value = 0.0;
        for (std::size_t a = 0; a < rows[r].index.size(); ++a) {
          value += solution[x][at(rows[r].index[a])] * rows[r].share[a];
        }
        got[x][r] = value * roots[r];
      }
    }
  };
  // The multipliers of the conditions (each times the root of its weight)
  // by conjugate residuals, started afresh from what is truly missed every
  // few steps; the best are kept, also where the conditions cannot all be
  // met. x, y and z do not touch each other and only step together.
  Sides asked;
  Sides multipliers;
  Sides left;
  for (std::size_t x = 0; x < 3; ++x) {
    for (std::size_t r = 0; r < rows.size(); ++r) {
      asked[x].push_back(conditions[r].value.Coord(static_cast<int>(x) + 1));
      multipliers[x].push_back(asked[x][r] * roots[r]);
    }
    left[x].resize(rows.size());
  }
  Sides best = multipliers;
  Sides got, way, way_got, left_got;
  std::array<double, 3> least;
  least.fill(std::numeric_limits<double>::infinity());
  std::array<double, 3> bend{};
  std::array<bool, 3> going{true, true, true};
  const auto any = [](const std::array<bool, 3>& of) { return of[0] || of[1] || of[2]; };
  int rounds = 0;
  for (int start = 0; start <= kStarts; ++start) {
    throw_if_cancelled();
    answered(multipliers, got);
    for (std::size_t x = 0; x < 3; ++x) {
      if (!going[x]) {
        continue;
      }
      double worst = 0.0;
      double sum = 0.0;
      for (std::size_t r = 0; r < rows.size(); ++r) {
        left[x][r] = asked[x][r] * roots[r] - got[x][r];
        sum += left[x][r] * left[x][r];
        worst = std::max(worst, std::abs(left[x][r]) / (roots[r] * conditions[r].enough));
      }
      const bool better = sum < 0.9 * least[x];
      if (sum < least[x]) {
        least[x] = sum;
        best[x] = multipliers[x];
      }
      going[x] = better && !(worst < 1.0) && start < kStarts && exact && rounds < most_rounds;
    }
    if (!any(going)) {
      break;
    }
    way = left;
    answered(way, way_got);
    left_got = way_got;
    for (std::size_t x = 0; x < 3; ++x) {
      bend[x] = dot(left[x], left_got[x]);
    }
    std::array<bool, 3> stepping = going;
    for (int round = 0; round < kRounds; ++round) {
      std::array<double, 3> size{};
      for (std::size_t x = 0; x < 3; ++x) {
        size[x] = stepping[x] ? dot(way_got[x], way_got[x]) : 0.0;
        stepping[x] = stepping[x] && bend[x] > 0.0 && size[x] > 0.0;
      }
      if (!any(stepping)) {
        break;
      }
      ++rounds;
      for (std::size_t x = 0; x < 3; ++x) {
        const double step = stepping[x] ? bend[x] / size[x] : 0.0;
        for (std::size_t r = 0; stepping[x] && r < rows.size(); ++r) {
          multipliers[x][r] += step * way[x][r];
          left[x][r] -= step * way_got[x][r];
        }
      }
      answered(left, left_got);
      for (std::size_t x = 0; x < 3; ++x) {
        if (!stepping[x]) {
          continue;
        }
        const double next = dot(left[x], left_got[x]);
        const double turn = next / bend[x];
        bend[x] = next;
        for (std::size_t r = 0; r < rows.size(); ++r) {
          way[x][r] = left[x][r] + turn * way[x][r];
          way_got[x][r] = left_got[x][r] + turn * way_got[x][r];
        }
      }
    }
  }
  answered(best, got);
  for (std::size_t x = 0; x < 3; ++x) {
    for (std::size_t r = 0; r < rows.size(); ++r) {
      const double off = asked[x][r] - got[x][r] / roots[r];
      squares[r] += off * off;
    }
    for (int i = 0; i < nu; ++i) {
      for (int j = 0; j < nv; ++j) {
        m_c[at(i) * at(nv) + at(j)][x] = still(i, j) ? 0.0 : solution[x][at(number(i, j))];
      }
    }
  }
  for (std::size_t r = 0; r < squares.size(); ++r) {
    missed = std::max(missed, std::sqrt(squares[r]) / conditions[r].enough);
  }
  return missed;
}

occ::handle<Geom_BSplineSurface> interpolated_surface(const SplineSpace& u, const SplineSpace& v,
                                                      const std::function<gp_Pnt(double, double)>& value) {
  if (u.periodic() || v.periodic()) {
    throw std::invalid_argument("a surface's spline ranges are clamped");
  }
  const auto factored = [](const SplineSpace& space, const std::vector<double>& places) {
    SquareMatrix matrix(space.count());
    SplineSpace::Values values;
    for (int i = 0; i < space.count(); ++i) {
      const int place = space.evaluate(places[at(i)], 0, values);
      for (int k = 0; k <= space.degree(); ++k) {
        matrix(i, place + k) = values[0][at(k)];
      }
    }
    matrix.factor();
    return matrix;
  };
  const std::vector<double> at_u = u.places();
  const std::vector<double> at_v = v.places();
  SquareMatrix mu = factored(u, at_u);
  SquareMatrix mv = factored(v, at_v);
  // Along v at each place of u, then along u for each pole of v.
  std::vector<std::vector<gp_XYZ>> net(at(u.count()), std::vector<gp_XYZ>(at(v.count())));
  for (int i = 0; i < u.count(); ++i) {
    throw_if_cancelled();
    for (int j = 0; j < v.count(); ++j) {
      net[at(i)][at(j)] = value(at_u[at(i)], at_v[at(j)]).XYZ();
    }
    mv.solve(net[at(i)]);
  }
  NCollection_Array2<gp_Pnt> poles(1, u.count(), 1, v.count());
  std::vector<gp_XYZ> column(at(u.count()));
  for (int j = 0; j < v.count(); ++j) {
    for (int i = 0; i < u.count(); ++i) {
      column[at(i)] = net[at(i)][at(j)];
    }
    mu.solve(column);
    for (int i = 0; i < u.count(); ++i) {
      poles(i + 1, j + 1) = gp_Pnt(column[at(i)]);
    }
  }
  const auto knots = [](const SplineSpace& space) {
    const int n = static_cast<int>(space.breaks().size()) + 2;
    std::pair<NCollection_Array1<double>, NCollection_Array1<int>> result{NCollection_Array1<double>(1, n),
                                                                          NCollection_Array1<int>(1, n)};
    result.first(1) = space.first();
    result.first(n) = space.last();
    result.second(1) = space.degree() + 1;
    result.second(n) = space.degree() + 1;
    for (int k = 0; k < n - 2; ++k) {
      const SplineBreak& knot = space.breaks()[at(k)];
      result.first(k + 2) = knot.at;
      result.second(k + 2) = std::clamp(space.degree() - knot.continuity, 1, space.degree());
    }
    return result;
  };
  const auto ku = knots(u);
  const auto kv = knots(v);
  return new Geom_BSplineSurface(poles, ku.first, kv.first, ku.second, kv.second, u.degree(), v.degree());
}

} // namespace mitcad::geometry::detail
