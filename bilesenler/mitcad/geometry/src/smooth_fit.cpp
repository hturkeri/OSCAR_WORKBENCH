// SPDX-License-Identifier: MIT
#include "smooth_fit.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>
#include <stdexcept>

#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>

#include "mitcad/geometry/cancel.hpp"

namespace mitcad::geometry::detail {
namespace {

std::size_t at(int i) { return static_cast<std::size_t>(i); }

constexpr int kDegree = 5;
// The places inside a patch where a fit is held against its points.
constexpr std::array<double, 4> kBetween{0.13, 0.38, 0.64, 0.89};

} // namespace

FitKnots::FitKnots(int degree, double first, double last, const std::vector<FitBreak>& breaks, int spans)
    : m_degree(degree) {
  if (!(last > first)) {
    throw std::invalid_argument("a curve without a parameter range");
  }
  std::vector<FitBreak> inner = breaks;
  std::sort(inner.begin(), inner.end(), [](const FitBreak& a, const FitBreak& b) { return a.at < b.at; });
  const double least = 1.0e-7 * (last - first);
  std::vector<double> ends{first};
  std::vector<int> mults{degree + 1};
  for (const FitBreak& b : inner) {
    const int mult = std::clamp(degree - b.continuity, 1, degree);
    if (b.at - ends.back() <= least && ends.size() > 1) {
      mults.back() = std::max(mults.back(), mult);
    } else if (b.at - first > least && last - b.at > least) {
      ends.push_back(b.at);
      mults.push_back(mult);
    }
  }
  ends.push_back(last);
  mults.push_back(degree + 1);
  for (std::size_t k = 0; k < ends.size(); ++k) {
    m_knots.push_back(ends[k]);
    m_mults.push_back(mults[k]);
    if (k + 1 < ends.size()) {
      for (int i = 1; i < spans; ++i) {
        m_knots.push_back(ends[k] + (ends[k + 1] - ends[k]) * i / spans);
        m_mults.push_back(1);
      }
    }
  }
  update();
}

void FitKnots::split(const std::vector<bool>& marked) {
  std::vector<double> knots;
  std::vector<int> mults;
  for (std::size_t k = 0; k < m_knots.size(); ++k) {
    knots.push_back(m_knots[k]);
    mults.push_back(m_mults[k]);
    if (k + 1 < m_knots.size() && marked[k]) {
      knots.push_back(0.5 * (m_knots[k] + m_knots[k + 1]));
      mults.push_back(1);
    }
  }
  m_knots = std::move(knots);
  m_mults = std::move(mults);
  update();
}

int FitKnots::basis(double t, std::vector<double>& values) const {
  const int p = m_degree;
  const int n = poles();
  int span = static_cast<int>(std::upper_bound(m_flat.begin(), m_flat.end(), t) - m_flat.begin()) - 1;
  span = std::clamp(span, p, n - 1);
  values.assign(at(p + 1), 0.0);
  std::array<double, 16> left{};
  std::array<double, 16> right{};
  values[0] = 1.0;
  for (int j = 1; j <= p; ++j) {
    left[at(j)] = t - m_flat[at(span + 1 - j)];
    right[at(j)] = m_flat[at(span + j)] - t;
    double saved = 0.0;
    for (int r = 0; r < j; ++r) {
      const double w = values[at(r)] / (right[at(r + 1)] + left[at(j - r)]);
      values[at(r)] = saved + right[at(r + 1)] * w;
      saved = left[at(j - r)] * w;
    }
    values[at(j)] = saved;
  }
  return span - p;
}

void FitKnots::update() {
  const int p = m_degree;
  m_flat.clear();
  for (std::size_t k = 0; k < m_knots.size(); ++k) {
    m_flat.insert(m_flat.end(), at(m_mults[k]), m_knots[k]);
  }
  const int n = poles();
  m_greville.assign(at(n), 0.0);
  for (int i = 0; i < n; ++i) {
    double sum = 0.0;
    for (int j = 1; j <= p; ++j) {
      sum += m_flat[at(i + j)];
    }
    m_greville[at(i)] = sum / p;
  }
  m_greville.front() = m_flat.front();
  m_greville.back() = m_flat.back();
  // The rows of the band: columns i - p to i + p. The matrix is totally
  // positive: its factors need no exchange of rows.
  const int width = 2 * p + 1;
  m_band.assign(at(n * width), 0.0);
  std::vector<double> values;
  for (int i = 0; i < n; ++i) {
    const int from = basis(m_greville[at(i)], values);
    for (int j = 0; j <= p; ++j) {
      const int column = from + j - i + p;
      if (column >= 0 && column < width) {
        m_band[at(i * width + column)] = values[at(j)];
      }
    }
  }
  for (int i = 0; i < n; ++i) {
    const double pivot = m_band[at(i * width + p)];
    if (!(std::abs(pivot) > 1.0e-14)) {
      throw std::runtime_error("a spline's points do not fit its knots");
    }
    for (int k = i + 1; k <= std::min(n - 1, i + p); ++k) {
      double& lower = m_band[at(k * width + i - k + p)];
      if (lower == 0.0) {
        continue;
      }
      lower /= pivot;
      for (int j = i + 1; j <= std::min(n - 1, i + p); ++j) {
        m_band[at(k * width + j - k + p)] -= lower * m_band[at(i * width + j - i + p)];
      }
    }
  }
}

void FitKnots::solve(std::vector<double>& points, int width, int stride, int rows, int row_step) const {
  const int p = m_degree;
  const int n = poles();
  const int band = 2 * p + 1;
  for (int row = 0; row < rows; ++row) {
    double* const start = points.data() + static_cast<std::ptrdiff_t>(row) * row_step;
    const auto value = [&](int i, int c) -> double& { return start[static_cast<std::ptrdiff_t>(i) * stride + c]; };
    for (int i = 0; i < n; ++i) {
      for (int k = std::max(0, i - p); k < i; ++k) {
        const double lower = m_band[at(i * band + k - i + p)];
        for (int c = 0; c < width; ++c) {
          value(i, c) -= lower * value(k, c);
        }
      }
    }
    for (int i = n - 1; i >= 0; --i) {
      for (int k = i + 1; k <= std::min(n - 1, i + p); ++k) {
        const double upper = m_band[at(i * band + k - i + p)];
        for (int c = 0; c < width; ++c) {
          value(i, c) -= upper * value(k, c);
        }
      }
      for (int c = 0; c < width; ++c) {
        value(i, c) /= m_band[at(i * band + p)];
      }
    }
  }
}

namespace {

NCollection_Array1<double> knot_array(const FitKnots& knots) {
  NCollection_Array1<double> out(1, knots.spans() + 1);
  for (int i = 0; i <= knots.spans(); ++i) {
    out.SetValue(i + 1, knots.knots()[at(i)]);
  }
  return out;
}

NCollection_Array1<int> mult_array(const FitKnots& knots) {
  NCollection_Array1<int> out(1, knots.spans() + 1);
  for (int i = 0; i <= knots.spans(); ++i) {
    out.SetValue(i + 1, knots.multiplicities()[at(i)]);
  }
  return out;
}

bool any(const std::vector<bool>& marked) { return std::find(marked.begin(), marked.end(), true) != marked.end(); }

// How often patches are halved at most.
constexpr int kRounds = 14;

} // namespace

FittedValues fit_values(const ValuesAt& f, int width, const ValuesOff& off, FitKnots knots, const FitLimits& limits) {
  const int p = knots.degree();
  std::vector<double> exact(at(width));
  std::vector<double> made(at(width));
  std::vector<double> basis;
  for (int round = 0;; ++round) {
    throw_if_cancelled();
    const int n = knots.poles();
    std::vector<double> poles(at(n * width));
    for (int i = 0; i < n; ++i) {
      f(knots.abscissae()[at(i)], poles.data() + static_cast<std::ptrdiff_t>(i) * width);
    }
    knots.solve(poles, width, width, 1, 0);
    std::vector<bool> marked(at(knots.spans()), false);
    double worst = 0.0;
    for (int k = 0; k < knots.spans(); ++k) {
      for (const double share : kBetween) {
        const double t = knots.knots()[at(k)] * (1.0 - share) + knots.knots()[at(k + 1)] * share;
        const int from = knots.basis(t, basis);
        std::fill(made.begin(), made.end(), 0.0);
        for (int j = 0; j <= p; ++j) {
          for (int c = 0; c < width; ++c) {
            made[at(c)] += basis[at(j)] * poles[at((from + j) * width + c)];
          }
        }
        f(t, exact.data());
        const double by = off(made.data(), exact.data());
        worst = std::max(worst, by);
        marked[at(k)] = marked[at(k)] || by > limits.tolerance;
      }
    }
    if (!any(marked) || round >= kRounds || knots.spans() >= limits.most_spans) {
      return {std::move(knots), std::move(poles), worst};
    }
    knots.split(marked);
  }
}

FittedCurve fit_curve(const std::function<gp_Pnt(double)>& f, double first, double last,
                      const std::vector<FitBreak>& breaks, const FitLimits& limits,
                      const std::function<double(double)>& size) {
  FitKnots knots(kDegree, first, last, breaks, 2);
  if (size) {
    // Patches no longer than what happens there.
    for (int round = 0; round < kRounds; ++round) {
      std::vector<bool> marked(at(knots.spans()), false);
      for (int k = 0; k < knots.spans(); ++k) {
        const double a = knots.knots()[at(k)];
        const double b = knots.knots()[at(k + 1)];
        double length = 0.0;
        double least = std::numeric_limits<double>::infinity();
        gp_Pnt before = f(a);
        constexpr int kSteps = 24;
        for (int i = 0; i <= kSteps; ++i) {
          const double t = a + (b - a) * i / kSteps;
          const gp_Pnt here = f(t);
          length += here.Distance(before);
          before = here;
          least = std::min(least, size(t));
        }
        marked[at(k)] = length > least;
      }
      if (!any(marked) || knots.spans() >= limits.most_spans) {
        break;
      }
      knots.split(marked);
    }
  }
  const FittedValues fitted = fit_values(
      [&](double t, double* out) {
        const gp_Pnt p = f(t);
        p.Coord(out[0], out[1], out[2]);
      },
      3,
      [](const double* a, const double* b) {
        return gp_Pnt(a[0], a[1], a[2]).Distance(gp_Pnt(b[0], b[1], b[2]));
      },
      knots, limits);
  const int n = fitted.knots.poles();
  NCollection_Array1<gp_Pnt> net(1, n);
  for (int i = 0; i < n; ++i) {
    net.SetValue(i + 1, gp_Pnt(fitted.values[at(3 * i)], fitted.values[at(3 * i + 1)], fitted.values[at(3 * i + 2)]));
  }
  return {new Geom_BSplineCurve(net, knot_array(fitted.knots), mult_array(fitted.knots), kDegree), fitted.deviation};
}

FittedSurface fit_surface(const std::function<gp_Pnt(double, double)>& f, const std::array<double, 4>& range,
                          const std::vector<FitBreak>& u_breaks, const std::vector<FitBreak>& v_breaks,
                          const FitLimits& limits, const std::function<double(double, double)>& size,
                          const std::vector<std::array<double, 2>>& extra) {
  FitKnots us(kDegree, range[0], range[1], u_breaks, 2);
  FitKnots vs(kDegree, range[2], range[3], v_breaks, 2);
  if (size) {
    // The grid the sizes are asked for on: each cell's lengths both ways
    // and its least size.
    constexpr int kGrid = 96;
    std::vector<double> gu;
    std::vector<double> gv;
    for (int i = 0; i <= kGrid; ++i) {
      gu.push_back(range[0] + (range[1] - range[0]) * i / kGrid);
      gv.push_back(range[2] + (range[3] - range[2]) * i / kGrid);
    }
    for (const auto& at_uv : extra) {
      gu.push_back(std::clamp(at_uv[0], range[0], range[1]));
      gv.push_back(std::clamp(at_uv[1], range[2], range[3]));
    }
    std::sort(gu.begin(), gu.end());
    std::sort(gv.begin(), gv.end());
    const std::size_t nu = gu.size();
    const std::size_t nv = gv.size();
    std::vector<gp_Pnt> points;
    std::vector<double> sizes;
    points.reserve(nu * nv);
    sizes.reserve(nu * nv);
    for (const double u : gu) {
      for (const double v : gv) {
        points.push_back(f(u, v));
        sizes.push_back(size(u, v));
      }
    }
    // Per grid line of u its least size, and the most a step to the next
    // one is long; the same of v.
    const auto lines = [&](bool of_u, std::vector<double>& least, std::vector<double>& longest) {
      const std::size_t n = of_u ? nu : nv;
      const std::size_t m = of_u ? nv : nu;
      least.assign(n, std::numeric_limits<double>::infinity());
      longest.assign(n, 0.0);
      for (std::size_t i = 0; i < n; ++i) {
        for (std::size_t j = 0; j < m; ++j) {
          const std::size_t here = of_u ? i * nv + j : j * nv + i;
          least[i] = std::min(least[i], sizes[here]);
          if (i + 1 < n) {
            const std::size_t next = of_u ? here + nv : here + 1;
            longest[i] = std::max(longest[i], points[here].Distance(points[next]));
          }
        }
      }
    };
    for (const bool of_u : {true, false}) {
      std::vector<double> least;
      std::vector<double> longest;
      lines(of_u, least, longest);
      const std::vector<double>& grid = of_u ? gu : gv;
      FitKnots& knots = of_u ? us : vs;
      for (int round = 0; round < kRounds; ++round) {
        std::vector<bool> marked(at(knots.spans()), false);
        for (int k = 0; k < knots.spans(); ++k) {
          const double a = knots.knots()[at(k)];
          const double b = knots.knots()[at(k + 1)];
          double length = 0.0;
          double smallest = std::numeric_limits<double>::infinity();
          for (std::size_t i = 0; i < grid.size(); ++i) {
            if (i + 1 < grid.size() && grid[i + 1] > grid[i]) {
              const double shared = std::min(b, grid[i + 1]) - std::max(a, grid[i]);
              if (shared > 0.0) {
                length += longest[i] * shared / (grid[i + 1] - grid[i]);
                smallest = std::min({smallest, least[i], least[i + 1]});
              }
            }
          }
          marked[at(k)] = length > smallest;
        }
        if (!any(marked) || knots.spans() >= limits.most_spans) {
          break;
        }
        knots.split(marked);
      }
    }
  }
  for (int round = 0;; ++round) {
    throw_if_cancelled();
    const int nu = us.poles();
    const int nv = vs.poles();
    const std::vector<double>& gu = us.abscissae();
    const std::vector<double>& gv = vs.abscissae();
    std::vector<double> points;
    points.reserve(at(3 * nu * nv));
    for (const double u : gu) {
      for (const double v : gv) {
        const gp_Pnt p = f(u, v);
        points.insert(points.end(), {p.X(), p.Y(), p.Z()});
      }
    }
    // Solved across one way the net holds the lines at the abscissae of
    // the other: held against the points there, each way by itself.
    std::vector<double> along_u = points;
    us.solve(along_u, 3, 3 * nv, nv, 3);
    std::vector<double> along_v = points;
    vs.solve(along_v, 3, 3, nu, 3 * nv);
    double worst = 0.0;
    const auto off_lines = [&](bool of_u) {
      const FitKnots& knots = of_u ? us : vs;
      const std::vector<double>& net = of_u ? along_u : along_v;
      const std::vector<double>& other = of_u ? gv : gu;
      std::vector<bool> marked(at(knots.spans()), false);
      std::vector<double> values;
      for (int k = 0; k < knots.spans(); ++k) {
        for (const double share : kBetween) {
          const double t = knots.knots()[at(k)] * (1.0 - share) + knots.knots()[at(k + 1)] * share;
          const int from = knots.basis(t, values);
          for (std::size_t line = 0; line < other.size(); ++line) {
            gp_XYZ sum(0.0, 0.0, 0.0);
            for (int j = 0; j <= kDegree; ++j) {
              const std::size_t slot = of_u ? 3 * (at(from + j) * at(nv) + line) : 3 * (line * at(nv) + at(from + j));
              sum += gp_XYZ(net[slot], net[slot + 1], net[slot + 2]) * values[at(j)];
            }
            const double off = gp_Pnt(sum).Distance(of_u ? f(t, other[line]) : f(other[line], t));
            worst = std::max(worst, off);
            marked[at(k)] = marked[at(k)] || off > 0.5 * limits.tolerance;
          }
        }
      }
      return marked;
    };
    std::vector<bool> u_marked = off_lines(true);
    std::vector<bool> v_marked = off_lines(false);
    const auto full = [&](const FitKnots& knots) { return knots.spans() >= limits.most_spans; };
    if (full(us)) {
      std::fill(u_marked.begin(), u_marked.end(), false);
    }
    if (full(vs)) {
      std::fill(v_marked.begin(), v_marked.end(), false);
    }
    if ((!any(u_marked) && !any(v_marked)) || round >= kRounds) {
      vs.solve(along_u, 3, 3, nu, 3 * nv);
      NCollection_Array2<gp_Pnt> net(1, nu, 1, nv);
      for (int i = 0; i < nu; ++i) {
        for (int j = 0; j < nv; ++j) {
          const std::size_t slot = at(3 * (i * nv + j));
          net.SetValue(i + 1, j + 1, gp_Pnt(along_u[slot], along_u[slot + 1], along_u[slot + 2]));
        }
      }
      return {new Geom_BSplineSurface(net, knot_array(us), knot_array(vs), mult_array(us), mult_array(vs), kDegree,
                                      kDegree),
              worst};
    }
    if (any(u_marked)) {
      us.split(u_marked);
    }
    if (any(v_marked)) {
      vs.split(v_marked);
    }
  }
}

} // namespace mitcad::geometry::detail
