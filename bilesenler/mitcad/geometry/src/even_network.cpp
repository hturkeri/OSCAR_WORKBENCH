// SPDX-License-Identifier: MIT
#include "even_network.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <utility>

#include <Bnd_Box.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

namespace mitcad::geometry::detail {
namespace {

using Curve = occ::handle<Geom_BSplineCurve>;

// A point or a number with its first two derivatives.
using Jet = std::array<gp_Vec, 3>;
using Values = std::array<double, 3>;

constexpr int kDegree = 5;
// More spans than this and the curves are not smooth ones.
constexpr std::size_t kMostSpans = 160;

// A cubic spline with continuous second derivatives through `values` at the
// ascending `knots`, or a line or a parabola through two or three. Closed:
// the last knot is the first again, its value more by `values`' difference.
class Smooth {
public:
  Smooth(std::vector<double> knots, std::vector<double> values, bool closed)
      : m_knots(std::move(knots)), m_values(std::move(values)), m_bend(m_knots.size(), 0.0) {
    const std::size_t n = m_knots.size();
    if (closed) {
      const std::size_t m = n - 1;
      std::vector<std::vector<double>> a(m, std::vector<double>(m, 0.0));
      std::vector<double> b(m, 0.0);
      for (std::size_t i = 0; i < m; ++i) {
        const std::size_t before = (i + m - 1) % m;
        const double h0 = span(before);
        const double h1 = span(i);
        a[i][before] += h0 / 6.0;
        a[i][i] += (h0 + h1) / 3.0;
        a[i][(i + 1) % m] += h1 / 6.0;
        b[i] = slope(i) - slope(before);
      }
      solve(a, b);
      std::copy(b.begin(), b.end(), m_bend.begin());
      m_bend.back() = m_bend.front();
    } else if (n == 3) {
      std::fill(m_bend.begin(), m_bend.end(), 2.0 * (slope(1) - slope(0)) / (m_knots[2] - m_knots[0]));
    } else if (n > 3) {
      std::vector<std::vector<double>> a(n, std::vector<double>(n, 0.0));
      std::vector<double> b(n, 0.0);
      for (std::size_t i = 1; i + 1 < n; ++i) {
        a[i][i - 1] = span(i - 1) / 6.0;
        a[i][i] = (span(i - 1) + span(i)) / 3.0;
        a[i][i + 1] = span(i) / 6.0;
        b[i] = slope(i) - slope(i - 1);
      }
      // No knot at the second value from either end.
      a[0][0] = span(1);
      a[0][1] = -span(0) - span(1);
      a[0][2] = span(0);
      a[n - 1][n - 1] = span(n - 3);
      a[n - 1][n - 2] = -span(n - 3) - span(n - 2);
      a[n - 1][n - 3] = span(n - 2);
      solve(a, b);
      m_bend = b;
    }
  }

  Values operator()(double t) const {
    std::size_t i = 0;
    while (i + 2 < m_knots.size() && t >= m_knots[i + 1]) {
      ++i;
    }
    const double h = span(i);
    const double x = t - m_knots[i];
    const double rate = (m_bend[i + 1] - m_bend[i]) / h;
    const double start = slope(i) - h * (2.0 * m_bend[i] + m_bend[i + 1]) / 6.0;
    return {m_values[i] + x * (start + x * (m_bend[i] / 2.0 + x * rate / 6.0)),
            start + x * (m_bend[i] + x * rate / 2.0), m_bend[i] + x * rate};
  }

private:
  double span(std::size_t i) const { return m_knots[i + 1] - m_knots[i]; }
  double slope(std::size_t i) const { return (m_values[i + 1] - m_values[i]) / span(i); }

  static void solve(std::vector<std::vector<double>>& a, std::vector<double>& b) {
    const std::size_t n = b.size();
    for (std::size_t k = 0; k < n; ++k) {
      std::size_t pivot = k;
      for (std::size_t i = k + 1; i < n; ++i) {
        if (std::abs(a[i][k]) > std::abs(a[pivot][k])) {
          pivot = i;
        }
      }
      std::swap(a[k], a[pivot]);
      std::swap(b[k], b[pivot]);
      for (std::size_t i = k + 1; i < n; ++i) {
        const double factor = a[i][k] / a[k][k];
        for (std::size_t j = k; j < n && factor != 0.0; ++j) {
          a[i][j] -= factor * a[k][j];
        }
        b[i] -= factor * b[k];
      }
    }
    for (std::size_t k = n; k-- > 0;) {
      for (std::size_t j = k + 1; j < n; ++j) {
        b[k] -= a[k][j] * b[j];
      }
      b[k] /= a[k][k];
    }
  }

  std::vector<double> m_knots;
  std::vector<double> m_values;
  std::vector<double> m_bend;
};

// A curve over its shares, 0 to 1, of its own parameter or of its length;
// a closed one from the share `begin` on.
class Course {
public:
  Course(Curve curve, bool by_length, bool closed)
      : m_curve(std::move(curve)), m_by_length(by_length), m_closed(closed) {
    if (!m_by_length) {
      m_params = {m_curve->FirstParameter(), m_curve->LastParameter()};
      m_lengths = {0.0, 1.0};
      return;
    }
    m_params.push_back(m_curve->FirstParameter());
    m_lengths.push_back(0.0);
    constexpr int kParts = 16;
    for (int k = 1; k < m_curve->NbKnots(); ++k) {
      const double a = m_curve->Knot(k);
      const double b = m_curve->Knot(k + 1);
      for (int i = 0; i < kParts; ++i) {
        const double from = a + (b - a) * i / kParts;
        const double to = a + (b - a) * (i + 1) / kParts;
        m_lengths.push_back(m_lengths.back() + length(from, to));
        m_params.push_back(to);
      }
    }
  }

  double total() const { return m_lengths.back(); }
  void begin_at(double share) { m_begin = share; }

  double share(double t) const {
    if (!m_by_length) {
      return (t - m_params.front()) / (m_params.back() - m_params.front());
    }
    const std::size_t i = place(m_params, t);
    return (m_lengths[i] + length(m_params[i], t)) / total();
  }

  Jet at(double share) const {
    share += m_begin;
    if (m_closed) {
      share -= std::floor(share);
    }
    share = std::clamp(share, 0.0, 1.0);
    gp_Pnt p;
    Jet jet;
    if (!m_by_length) {
      const double scale = m_params.back() - m_params.front();
      m_curve->D2(m_params.front() + share * scale, p, jet[1], jet[2]);
      jet[0] = gp_Vec(gp_Pnt(), p);
      jet[1] *= scale;
      jet[2] *= scale * scale;
      return jet;
    }
    const double s = share * total();
    const std::size_t i = place(m_lengths, s);
    const double low = m_params[i];
    const double high = m_params[i + 1];
    double t = low + (high - low) * (s - m_lengths[i]) / (m_lengths[i + 1] - m_lengths[i]);
    gp_Vec d1;
    gp_Vec d2;
    for (int step = 0; step < 6; ++step) {
      m_curve->D1(t, p, d1);
      const double next = std::clamp(t - (m_lengths[i] + length(low, t) - s) / d1.Magnitude(), low, high);
      const bool done = std::abs(next - t) <= 1.0e-14 * (m_params.back() - m_params.front());
      t = next;
      if (done) {
        break;
      }
    }
    m_curve->D2(t, p, d1, d2);
    const double square = d1.SquareMagnitude();
    jet[0] = gp_Vec(gp_Pnt(), p);
    jet[1] = d1 * (total() / std::sqrt(square));
    jet[2] = (d2 - d1 * (d2.Dot(d1) / square)) * (total() * total() / square);
    return jet;
  }

  // Whether the curve has no corner and no step in its curvature at its
  // knots, nor at the seam of a closed one, and runs on everywhere.
  bool runs_smoothly(double size) const {
    for (const double t : m_params) {
      gp_Pnt p;
      gp_Vec d1;
      m_curve->D1(t, p, d1);
      if (!(d1.Magnitude() * (m_params.back() - m_params.front()) > 1.0e-3 * std::max(total(), 1.0e-3))) {
        return false;
      }
    }
    const auto side = [&](int knot, int span) {
      gp_Pnt p;
      gp_Vec d1;
      gp_Vec d2;
      m_curve->LocalD2(m_curve->Knot(knot), span, span + 1, p, d1, d2);
      const double square = d1.SquareMagnitude();
      return std::array<gp_Vec, 2>{d1 / std::sqrt(square), (d2 - d1 * (d2.Dot(d1) / square)) / square};
    };
    const auto alike = [&](const std::array<gp_Vec, 2>& a, const std::array<gp_Vec, 2>& b) {
      const double bend = std::max(a[1].Magnitude(), b[1].Magnitude());
      return (a[0] - b[0]).Magnitude() <= 1.0e-6 && (a[1] - b[1]).Magnitude() <= 1.0e-4 * bend + 1.0e-6 / size;
    };
    const int n = m_curve->NbKnots();
    for (int k = 2; k < n; ++k) {
      if (!alike(side(k, k - 1), side(k, k))) {
        return false;
      }
    }
    return !m_closed || alike(side(n, n - 1), side(1, 1));
  }

private:
  static std::size_t place(const std::vector<double>& list, double value) {
    const auto after = std::upper_bound(list.begin(), list.end(), value);
    const std::size_t i = after == list.begin() ? 0 : static_cast<std::size_t>(after - list.begin()) - 1;
    return std::min(i, list.size() - 2);
  }

  // By Gauss' rule of eight points, within one span.
  double length(double from, double to) const {
    static constexpr std::array<double, 4> kAt{0.1834346424956498, 0.5255324099163290, 0.7966664774136267,
                                               0.9602898564975363};
    static constexpr std::array<double, 4> kWeight{0.3626837833783620, 0.3137066458778873, 0.2223810344533745,
                                                   0.1012285362903763};
    double sum = 0.0;
    const double half = (to - from) / 2.0;
    for (std::size_t i = 0; i < 4; ++i) {
      for (const double sign : {-1.0, 1.0}) {
        gp_Pnt p;
        gp_Vec d1;
        m_curve->D1(from + half * (1.0 + sign * kAt[i]), p, d1);
        sum += kWeight[i] * d1.Magnitude();
      }
    }
    return sum * half;
  }

  Curve m_curve;
  bool m_by_length;
  bool m_closed;
  double m_begin = 0.0;
  std::vector<double> m_params;
  std::vector<double> m_lengths;
};

// Whether its own parameter runs along the curve with continuous second
// derivatives: a polynomial spline without multiple knots.
bool own_course(const Geom_BSplineCurve& curve, bool closed) {
  if (curve.IsRational() || closed || curve.Degree() < 2) {
    return !curve.IsRational() && !closed && curve.NbKnots() == 2;
  }
  for (int k = 2; k < curve.NbKnots(); ++k) {
    if (curve.Multiplicity(k) > curve.Degree() - 2) {
      return false;
    }
  }
  return true;
}

// The curves of one way over common parameters, 0 to 1.
struct Way {
  std::vector<Course> courses;
  std::vector<Smooth> laws; // of each curve: its shares over the common parameter
  std::vector<double> at;   // the crossings, and 1 again on closed curves
  std::vector<double> knots;
  bool closed = false;

  Jet value(std::size_t i, double t) const {
    const Values law = laws[i](t);
    Jet jet = courses[i].at(law[0]);
    jet[2] = jet[2] * (law[1] * law[1]) + jet[1] * law[2];
    jet[1] *= law[1];
    return jet;
  }
};

// The quintic through both jets a span apart, at the share x of it.
gp_Vec between(const Jet& a, const Jet& b, double h, double x) {
  const double y = 1.0 - x;
  const std::array<gp_Vec, 6> pole{a[0],
                                   a[0] + a[1] * (h / 5.0),
                                   a[0] + a[1] * (0.4 * h) + a[2] * (h * h / 20.0),
                                   b[0] - b[1] * (0.4 * h) + b[2] * (h * h / 20.0),
                                   b[0] - b[1] * (h / 5.0),
                                   b[0]};
  static constexpr std::array<double, 6> kChoose{1, 5, 10, 10, 5, 1};
  gp_Vec sum;
  for (std::size_t i = 0; i < 6; ++i) {
    sum += pole[i] * (kChoose[i] * std::pow(x, static_cast<double>(i)) * std::pow(y, 5.0 - static_cast<double>(i)));
  }
  return sum;
}

// The poles of the quintic spline that has these values and derivatives at
// its knots (three of each inner one).
template <typename Item>
std::vector<Item> poles_of(const std::vector<double>& knots, const std::vector<std::array<Item, 3>>& jets) {
  std::vector<Item> poles;
  for (std::size_t i = 0; i < knots.size(); ++i) {
    const double back = i > 0 ? knots[i - 1] - knots[i] : 0.0;
    const double on = i + 1 < knots.size() ? knots[i + 1] - knots[i] : 0.0;
    const auto add = [&](double x, double y) {
      poles.push_back(jets[i][0] + jets[i][1] * ((x + y) / kDegree) + jets[i][2] * (x * y / (kDegree * (kDegree - 1))));
    };
    if (i + 1 == knots.size()) {
      add(back, back);
      add(back, 0.0);
      add(0.0, 0.0);
    } else {
      if (i == 0) {
        add(0.0, 0.0);
        add(0.0, on);
      } else {
        add(back, back);
        add(back, on);
      }
      add(on, on);
    }
  }
  return poles;
}

std::optional<Way> way_of(const std::vector<Curve>& curves, const std::vector<std::vector<double>>& at,
                          const std::vector<std::size_t>& order, double size, double tolerance) {
  Way way;
  way.closed = curves.front()->IsClosed();
  bool own = true;
  for (const Curve& curve : curves) {
    if (curve->IsClosed() != way.closed || curve->IsPeriodic()) {
      return std::nullopt;
    }
    own = own && own_course(*curve, way.closed);
  }
  std::vector<std::vector<double>> shares;
  for (std::size_t i = 0; i < curves.size(); ++i) {
    way.courses.emplace_back(curves[i], !own, way.closed);
    Course& course = way.courses.back();
    if (!course.runs_smoothly(size)) {
      return std::nullopt;
    }
    std::vector<double> share;
    for (const std::size_t j : order) {
      share.push_back(course.share(at[i][j]));
    }
    if (way.closed) {
      const double begin = share.front();
      course.begin_at(begin);
      for (double& one : share) {
        one -= begin;
        one -= std::floor(one);
      }
      share.front() = 0.0;
      share.push_back(1.0);
    } else {
      if (std::abs(share.front()) > 1.0e-3 || std::abs(share.back() - 1.0) > 1.0e-3) {
        return std::nullopt;
      }
      share.front() = 0.0;
      share.back() = 1.0;
    }
    for (std::size_t j = 0; j + 1 < share.size(); ++j) {
      if (share[j + 1] - share[j] < 1.0e-3) {
        return std::nullopt;
      }
    }
    shares.push_back(std::move(share));
  }
  way.at.assign(shares.front().size(), 0.0);
  for (std::size_t j = 0; j < way.at.size(); ++j) {
    for (const std::vector<double>& share : shares) {
      way.at[j] += share[j] / static_cast<double>(shares.size());
    }
  }
  way.at.back() = 1.0;
  for (const std::vector<double>& share : shares) {
    way.laws.emplace_back(way.at, share, way.closed);
    for (int k = 0; k <= 200; ++k) {
      const double rate = way.laws.back()(k / 200.0)[1];
      if (!(rate > 0.3 && rate < 3.0)) {
        return std::nullopt;
      }
    }
  }
  // Where the curves' own knots lie: a third derivative may step there.
  std::vector<double> steps;
  for (std::size_t i = 0; i < curves.size(); ++i) {
    const double begin = way.closed ? way.courses[i].share(at[i][order.front()]) : 0.0;
    for (int k = 1; k <= curves[i]->NbKnots(); ++k) {
      double share = way.courses[i].share(curves[i]->Knot(k)) - begin;
      share -= std::floor(share);
      double low = 0.0;
      double high = 1.0;
      for (int half = 0; half < 50; ++half) {
        const double middle = (low + high) / 2.0;
        (way.laws[i](middle)[0] < share ? low : high) = middle;
      }
      steps.push_back((low + high) / 2.0);
    }
  }
  std::sort(steps.begin(), steps.end());
  // Spans short enough for a quintic to follow every curve.
  way.knots = way.at;
  for (bool changed = true; changed;) {
    changed = false;
    std::vector<double> finer{way.knots.front()};
    for (std::size_t k = 0; k + 1 < way.knots.size(); ++k) {
      const double a = way.knots[k];
      const double b = way.knots[k + 1];
      bool misses = false;
      for (std::size_t i = 0; i < curves.size() && !misses; ++i) {
        const Jet from = way.value(i, a);
        const Jet to = way.value(i, b);
        for (const double x : {0.25, 0.5, 0.75}) {
          misses = misses || (between(from, to, b - a, x) - way.value(i, a + (b - a) * x)[0]).Magnitude() > tolerance;
        }
      }
      if (misses) {
        // At the step nearest to the middle, where one lies well inside.
        const double middle = (a + b) / 2.0;
        double cut = middle;
        double least = 0.35 * (b - a);
        for (const double step : steps) {
          if (std::abs(step - middle) < least) {
            least = std::abs(step - middle);
            cut = step;
          }
        }
        finer.push_back(cut);
        changed = true;
      }
      finer.push_back(b);
    }
    way.knots = std::move(finer);
    if (way.knots.size() > kMostSpans) {
      return std::nullopt;
    }
  }
  return way;
}

// The poles of each curve, and of the blends that are 1 at one crossing and
// 0 at the others.
struct Poles {
  std::vector<std::vector<gp_Vec>> curves;
  std::vector<std::vector<double>> blends;
};

Poles poles_of(const Way& way) {
  Poles poles;
  for (std::size_t i = 0; i < way.courses.size(); ++i) {
    std::vector<Jet> jets;
    for (const double knot : way.knots) {
      jets.push_back(way.value(i, knot));
    }
    if (way.closed) {
      jets.back() = jets.front();
    }
    poles.curves.push_back(poles_of<gp_Vec>(way.knots, jets));
  }
  const std::size_t crossings = way.at.size() - (way.closed ? 1 : 0);
  for (std::size_t j = 0; j < crossings; ++j) {
    std::vector<double> values(way.at.size(), 0.0);
    values[j] = 1.0;
    if (way.closed && j == 0) {
      values.back() = 1.0;
    }
    const Smooth blend(way.at, values, way.closed);
    std::vector<Values> jets;
    for (const double knot : way.knots) {
      jets.push_back(blend(knot));
    }
    poles.blends.push_back(poles_of<double>(way.knots, jets));
  }
  return poles;
}

std::pair<NCollection_Array1<double>, NCollection_Array1<int>> knot_arrays(const std::vector<double>& knots) {
  const int n = static_cast<int>(knots.size());
  std::pair<NCollection_Array1<double>, NCollection_Array1<int>> arrays(NCollection_Array1<double>(1, n),
                                                                        NCollection_Array1<int>(1, n));
  for (int i = 1; i <= n; ++i) {
    arrays.first(i) = knots[static_cast<std::size_t>(i) - 1];
    arrays.second(i) = i == 1 || i == n ? kDegree + 1 : kDegree - 2;
  }
  return arrays;
}

// The crossing curves in the order in which the first curve meets them, or
// none where another meets them in a different one.
std::optional<std::vector<std::size_t>> order_of(const std::vector<std::vector<double>>& at, bool closed) {
  std::vector<std::size_t> order;
  for (std::size_t j = 0; j < at.front().size(); ++j) {
    order.push_back(j);
  }
  std::sort(order.begin(), order.end(), [&](std::size_t a, std::size_t b) { return at[0][a] < at[0][b]; });
  for (const std::vector<double>& one : at) {
    int falls = 0;
    for (std::size_t j = 0; j < order.size(); ++j) {
      falls += one[order[(j + 1) % order.size()]] <= one[order[j]] ? 1 : 0;
    }
    if (falls != 1 || (!closed && one[order.back()] <= one[order.front()])) {
      return std::nullopt;
    }
  }
  return order;
}

} // namespace

std::optional<EvenNetwork> even_network(const std::vector<occ::handle<Geom_BSplineCurve>>& ways,
                                        const std::vector<occ::handle<Geom_BSplineCurve>>& across,
                                        const std::vector<std::vector<double>>& at_way,
                                        const std::vector<std::vector<double>>& at_across,
                                        const std::vector<bool>& exact_ways, const std::vector<bool>& exact_across) {
  Bnd_Box box;
  for (const std::vector<Curve>* curves : {&ways, &across}) {
    for (const Curve& curve : *curves) {
      for (int i = 1; i <= curve->NbPoles(); ++i) {
        box.Add(curve->Pole(i));
      }
    }
  }
  const double size = std::max(1.0e-3, std::sqrt(box.SquareExtent()));
  const double tolerance = std::clamp(2.0e-8 * size, 1.0e-8, 1.0e-5);
  const auto along = order_of(at_way, ways.front()->IsClosed());
  const auto beside = order_of(at_across, across.front()->IsClosed());
  if (!along || !beside) {
    return std::nullopt;
  }
  const std::optional<Way> u = way_of(ways, at_way, *along, size, tolerance);
  const std::optional<Way> v = u ? way_of(across, at_across, *beside, size, tolerance) : std::nullopt;
  if (!v) {
    return std::nullopt;
  }
  const Poles rows = poles_of(*u);
  const Poles columns = poles_of(*v);
  // Curve ways[beside[i]] lies at v->at[i], across[along[j]] at u->at[j].
  const std::size_t nu = rows.curves.front().size();
  const std::size_t nv = columns.curves.front().size();
  std::vector<gp_Vec> net(nu * nv);
  EvenNetwork made;
  for (std::size_t i = 0; i < beside->size(); ++i) {
    const std::vector<gp_Vec>& curve = rows.curves[(*beside)[i]];
    for (std::size_t a = 0; a < nu; ++a) {
      for (std::size_t b = 0; b < nv; ++b) {
        net[a * nv + b] += curve[a] * columns.blends[i][b];
      }
    }
  }
  for (std::size_t j = 0; j < along->size(); ++j) {
    // The crossing curve less what the others make of it at its crossings.
    const std::size_t column = (*along)[j];
    std::vector<gp_Vec> rest = columns.curves[column];
    for (std::size_t i = 0; i < beside->size(); ++i) {
      const std::size_t row = (*beside)[i];
      const gp_Vec one = u->value(row, u->at[j])[0];
      const gp_Vec other = v->value(column, v->at[i])[0];
      made.off = std::max(made.off, (one - other).Magnitude());
      const gp_Vec shared = exact_ways[row] ? other : exact_across[column] ? one : (one + other) * 0.5;
      for (std::size_t b = 0; b < nv; ++b) {
        rest[b] -= shared * columns.blends[i][b];
      }
    }
    for (std::size_t a = 0; a < nu; ++a) {
      for (std::size_t b = 0; b < nv; ++b) {
        net[a * nv + b] += rest[b] * rows.blends[j][a];
      }
    }
  }
  made.off += 2.0 * tolerance;
  NCollection_Array2<gp_Pnt> poles(1, static_cast<int>(nu), 1, static_cast<int>(nv));
  for (std::size_t a = 0; a < nu; ++a) {
    for (std::size_t b = 0; b < nv; ++b) {
      poles(static_cast<int>(a) + 1, static_cast<int>(b) + 1) = gp_Pnt(net[a * nv + b].XYZ());
    }
  }
  const auto [uk, um] = knot_arrays(u->knots);
  const auto [vk, vm] = knot_arrays(v->knots);
  made.surface = new Geom_BSplineSurface(poles, uk, vk, um, vm, kDegree, kDegree);
  if (u->closed) {
    made.surface->SetUPeriodic();
  }
  if (v->closed) {
    made.surface->SetVPeriodic();
  }
  return made;
}

bool is_even(const Geom_BSplineSurface& surface) {
  constexpr int kLow = 5;
  constexpr int kFewKnots = 40;
  if (surface.UDegree() > kLow || surface.VDegree() > kLow || surface.NbUKnots() > kFewKnots ||
      surface.NbVKnots() > kFewKnots) {
    return false;
  }
  for (int k = surface.FirstUKnotIndex() + 1; k < surface.LastUKnotIndex(); ++k) {
    if (surface.UMultiplicity(k) > surface.UDegree() - 2) {
      return false;
    }
  }
  for (int k = surface.FirstVKnotIndex() + 1; k < surface.LastVKnotIndex(); ++k) {
    if (surface.VMultiplicity(k) > surface.VDegree() - 2) {
      return false;
    }
  }
  return true;
}

} // namespace mitcad::geometry::detail
