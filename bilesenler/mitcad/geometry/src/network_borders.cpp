// SPDX-License-Identifier: MIT
#include "network_borders.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <limits>
#include <stdexcept>
#include <utility>

#include <BSplCLib.hxx>
#include <Bnd_Box.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <Precision.hxx>
#include <ShapeAnalysis_Surface.hxx>
#include <gp_Pnt.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>
#include <math_Matrix.hxx>

#include "mitcad/geometry/user_error.hpp"

namespace mitcad::geometry::detail {
namespace {

using Surface = occ::handle<Geom_BSplineSurface>;

constexpr double kDegrees = 180.0 / 3.14159265358979323846;
// A crossing curve may leave a border this far out of the tangent plane:
// under the limit of the result, since the surface keeps to the curve.
constexpr double kCrossingAngle = 0.04 / kDegrees;
// And its curvature may differ by this share of the limit.
constexpr double kCrossingBend = 0.9;
// The network's curves stay on the surface within this.
constexpr double kOnCurves = 1.0e-3;

std::string degrees_text(double radians) {
  char text[64];
  std::snprintf(text, sizeof text, "%.3g degrees", radians * kDegrees);
  return text;
}

std::string point_text(const gp_Pnt& p) {
  char text[128];
  std::snprintf(text, sizeof text, "(%g, %g, %g)", p.X(), p.Y(), p.Z());
  return text;
}

std::string network_placed_error(const std::string& said, const std::string& detail,
                                 const std::vector<ErrorPlace>& places) {
  return placed_error("boundary surface: " + said, "boundary surface: " + detail, places);
}

// --- Spline functions

// The first row of the basis functions of `degree` that are not zero at t,
// and their values and derivatives up to `order`: rows[derivative][k].
int basis_at(int degree, const NCollection_Array1<double>& flat, double t, int order,
             std::vector<std::vector<double>>& rows) {
  math_Matrix values(1, order + 1, 1, degree + 1, 0.0);
  int first = 0;
  if (BSplCLib::EvalBsplineBasis(order, degree + 1, flat, t, first, values) != 0) {
    throw std::runtime_error("a spline's basis could not be evaluated");
  }
  rows.assign(static_cast<std::size_t>(order) + 1, std::vector<double>(static_cast<std::size_t>(degree) + 1));
  for (int d = 0; d <= order; ++d) {
    for (int k = 0; k <= degree; ++k) {
      rows[static_cast<std::size_t>(d)][static_cast<std::size_t>(k)] = values(d + 1, k + 1);
    }
  }
  return first;
}

// Solves the banded systems of interpolation: row i of the matrix is a
// basis row at a condition, conditions in order of their parameters.
class Interpolation {
public:
  Interpolation(int degree, const NCollection_Array1<double>& flat, const std::vector<double>& params,
                const std::vector<int>& orders)
      : m_n(params.size()), m_band(static_cast<std::size_t>(degree) + 3), m_a(m_n * m_n, 0.0), m_pivots(m_n) {
    if (static_cast<int>(m_n) != flat.Length() - degree - 1) {
      throw std::runtime_error("a spline's conditions do not match its knots");
    }
    std::vector<std::vector<double>> rows;
    for (std::size_t i = 0; i < m_n; ++i) {
      const int first = basis_at(degree, flat, params[i], orders[i], rows);
      double largest = 0.0;
      for (const double value : rows.back()) {
        largest = std::max(largest, std::abs(value));
      }
      m_scale.push_back(largest > 0.0 ? 1.0 / largest : 1.0);
      for (std::size_t k = 0; k < rows.back().size(); ++k) {
        const std::size_t column = static_cast<std::size_t>(first - 1) + k;
        if (column < m_n) {
          at(i, column) = rows.back()[k] * m_scale.back();
        }
      }
    }
    for (std::size_t k = 0; k < m_n; ++k) {
      std::size_t pivot = k;
      for (std::size_t i = k + 1; i < std::min(m_n, k + m_band + 1); ++i) {
        if (std::abs(at(i, k)) > std::abs(at(pivot, k))) {
          pivot = i;
        }
      }
      if (!(std::abs(at(pivot, k)) > 1.0e-13)) {
        throw std::runtime_error("a spline's conditions do not determine it");
      }
      m_pivots[k] = pivot;
      const std::size_t end = std::min(m_n, k + 2 * m_band + 1);
      if (pivot != k) {
        for (std::size_t c = k; c < end; ++c) {
          std::swap(at(k, c), at(pivot, c));
        }
      }
      for (std::size_t i = k + 1; i < std::min(m_n, k + m_band + 1); ++i) {
        const double factor = at(i, k) / at(k, k);
        at(i, k) = 0.0;
        m_factors.push_back(factor);
        if (factor != 0.0) {
          for (std::size_t c = k + 1; c < end; ++c) {
            at(i, c) -= factor * at(k, c);
          }
        }
      }
    }
  }

  // The coefficients of the spline whose conditions have these values.
  std::vector<std::array<double, 4>> solve(std::vector<std::array<double, 4>> values) const {
    for (std::size_t i = 0; i < m_n; ++i) {
      for (double& value : values[i]) {
        value *= m_scale[i];
      }
    }
    std::size_t f = 0;
    for (std::size_t k = 0; k < m_n; ++k) {
      std::swap(values[k], values[m_pivots[k]]);
      for (std::size_t i = k + 1; i < std::min(m_n, k + m_band + 1); ++i, ++f) {
        for (std::size_t c = 0; c < 4; ++c) {
          values[i][c] -= m_factors[f] * values[k][c];
        }
      }
    }
    for (std::size_t k = m_n; k-- > 0;) {
      for (std::size_t c = 0; c < 4; ++c) {
        double sum = values[k][c];
        for (std::size_t j = k + 1; j < std::min(m_n, k + 2 * m_band + 1); ++j) {
          sum -= m_a[k * m_n + j] * values[j][c];
        }
        values[k][c] = sum / m_a[k * m_n + k];
      }
    }
    return values;
  }

private:
  double& at(std::size_t i, std::size_t j) { return m_a[i * m_n + j]; }

  std::size_t m_n;
  std::size_t m_band;
  std::vector<double> m_a;
  std::vector<std::size_t> m_pivots;
  std::vector<double> m_factors;
  std::vector<double> m_scale;
};

NCollection_Array1<double> flat_of(const std::vector<double>& knots) {
  NCollection_Array1<double> flat(1, static_cast<int>(knots.size()));
  for (std::size_t i = 0; i < knots.size(); ++i) {
    flat(static_cast<int>(i) + 1) = knots[i];
  }
  return flat;
}

// A cubic vector function, continuous in its second derivative.
class Cubic {
public:
  Cubic() = default;

  // Through `values` at the ascending `params` (four or more), with the
  // derivatives `start` and `end` (none, the first, or the first and the
  // second) at its ends. At the params `loose` (none next to an end) it is
  // continuous in its first derivative only: for each of them `params` and
  // `values` hold one more point in the span after it, no knot of its own
  // (`free`, ascending).
  Cubic(const std::vector<double>& params, const std::vector<gp_Vec>& values, const std::vector<gp_Vec>& start,
        const std::vector<gp_Vec>& end, const std::vector<double>& loose, const std::vector<double>& free) {
    std::vector<double> knots(4, params.front());
    const std::size_t n = params.size();
    // An inner knot at each value but, where an end has no derivative, not at
    // the one next to it; one more within the end's span for a second one.
    m_inner.assign(params.begin() + (start.empty() ? 2 : 1), params.end() - (end.empty() ? 2 : 1));
    m_inner.erase(std::remove_if(m_inner.begin(), m_inner.end(),
                                 [&free](double t) { return std::binary_search(free.begin(), free.end(), t); }),
                  m_inner.end());
    m_inner.insert(m_inner.end(), loose.begin(), loose.end());
    std::sort(m_inner.begin(), m_inner.end());
    if (start.size() > 1) {
      m_inner.insert(m_inner.begin(), 0.5 * (params[0] + params[1]));
    }
    if (end.size() > 1) {
      m_inner.push_back(0.5 * (params[n - 2] + params[n - 1]));
    }
    knots.insert(knots.end(), m_inner.begin(), m_inner.end());
    knots.insert(knots.end(), 4, params.back());
    m_flat = flat_of(knots);
    std::vector<double> at;
    std::vector<int> orders;
    std::vector<std::array<double, 4>> rows;
    const auto add = [&](double t, int order, const gp_Vec& value) {
      at.push_back(t);
      orders.push_back(order);
      rows.push_back({value.X(), value.Y(), value.Z(), 0.0});
    };
    add(params.front(), 0, values.front());
    for (std::size_t d = 0; d < start.size(); ++d) {
      add(params.front(), static_cast<int>(d) + 1, start[d]);
    }
    for (std::size_t i = 1; i + 1 < n; ++i) {
      add(params[i], 0, values[i]);
    }
    for (std::size_t d = end.size(); d-- > 0;) {
      add(params.back(), static_cast<int>(d) + 1, end[d]);
    }
    add(params.back(), 0, values.back());
    m_coefficients = Interpolation(3, m_flat, at, orders).solve(rows);
  }

  bool empty() const { return m_coefficients.empty(); }
  const std::vector<double>& inner_knots() const { return m_inner; }

  gp_Vec operator()(double t) const {
    gp_Vec sum;
    if (empty()) {
      return sum;
    }
    std::vector<std::vector<double>> rows;
    const int first = basis_at(3, m_flat, std::clamp(t, m_flat.First(), m_flat.Last()), 0, rows);
    for (std::size_t k = 0; k < 4; ++k) {
      const std::array<double, 4>& c = m_coefficients[static_cast<std::size_t>(first - 1) + k];
      sum += gp_Vec(c[0], c[1], c[2]) * rows[0][k];
    }
    return sum;
  }

private:
  NCollection_Array1<double> m_flat;
  std::vector<double> m_inner;
  std::vector<std::array<double, 4>> m_coefficients;
};

using Function = std::function<gp_Vec(double)>;
// The error allowed at a parameter, within a span of a length, at a share of
// it from its nearer end.
using Tolerance = std::function<double(double, double, double)>;

// Quintic Hermite functions on [0, 1], zero with two derivatives at 1: h1
// has slope 1 at 0, h2 a second derivative of 1, all else at 0 zero.
double h1(double t) { return t >= 1.0 ? 0.0 : t - t * t * t * (6.0 - 8.0 * t + 3.0 * t * t); }
double h2(double t) { return t >= 1.0 ? 0.0 : 0.5 * t * t * (1.0 - t) * (1.0 - t) * (1.0 - t); }

// --- The network on its surface

struct Isoline {
  double at = 0.0;
  const NetworkCurve* curve = nullptr;
};

// The parameter of each curve on the surface it is an isoline of (constant
// V for `ways`, constant U else), ascending.
std::vector<Isoline> isolines(const Surface& surface, const std::vector<NetworkCurve>& curves, bool ways) {
  double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
  surface->Bounds(u0, u1, v0, v1);
  const double low = ways ? v0 : u0;
  const double high = ways ? v1 : u1;
  const occ::handle<ShapeAnalysis_Surface> analysis = new ShapeAnalysis_Surface(surface);
  std::vector<Isoline> lines;
  for (const NetworkCurve& curve : curves) {
    std::vector<double> found;
    for (int i = 1; i <= 7; ++i) {
      const double t = curve.curve->FirstParameter() +
                       (curve.curve->LastParameter() - curve.curve->FirstParameter()) * i / 8.0;
      const gp_Pnt2d uv = analysis->ValueOfUV(curve.curve->Value(t), 1.0e-9);
      found.push_back(ways ? uv.Y() : uv.X());
    }
    std::sort(found.begin(), found.end());
    double at = found[found.size() / 2];
    const double close = 1.0e-5 * (high - low);
    if (at - low <= close) {
      at = low;
    } else if (high - at <= close) {
      at = high;
    }
    lines.push_back({at, &curve});
  }
  std::sort(lines.begin(), lines.end(), [](const Isoline& a, const Isoline& b) { return a.at < b.at; });
  return lines;
}

// One border's correction: `slope` and `bend` along it (functions of S),
// running from T = `from` over `length` into the surface.
struct Correction {
  double from = 0.0;
  double into = 1.0; // the sign of T into the surface
  double length = 1.0;
  Cubic slope;
  Cubic bend;

  gp_Vec at(double s, double t) const {
    const double x = (t - from) * into / length;
    if (x >= 1.0) {
      return {};
    }
    gp_Vec sum = slope(s) * (length * h1(x));
    if (!bend.empty()) {
      sum += bend(s) * (length * length * h2(x));
    }
    return sum;
  }
};

// The first and second derivatives of h1 and h2 at 0 are (1, 0) and (0, 1).
//
// A network closed along U is fitted as an open one: across its seam, where
// its last crossing curve is its first again, the surface has a crease that
// grows from the borders, so no smooth function could turn it at a border
// there. These take the crease away where it starts: half the jump of
// S_uv, S_uvv, S_uuv and S_uuvv at a border's seam from either side, run out
// at the next crossing curve and at the next curve along the border.
struct Seam {
  double u0 = 0.0, u1 = 1.0;
  double after = 1.0, before = 1.0; // to the next crossing curves
  struct Corner {
    double from = 0.0;
    double into = 1.0;
    double length = 1.0;
    // [the derivatives along U less one][those into the surface less one]
    std::array<std::array<gp_Vec, 2>, 2> half;
  };
  std::vector<Corner> corners;

  // The run along U of the halves with one and with two derivatives there.
  std::array<double, 2> along(double u) const {
    const double x = (u - u0) / after;
    const double y = (u1 - u) / before;
    return {after * h1(x) + before * h1(y), after * after * h2(x) - before * before * h2(y)};
  }

  gp_Vec at(double u, double v) const {
    const std::array<double, 2> run = along(u);
    gp_Vec sum;
    for (const Corner& corner : corners) {
      const double y = (v - corner.from) * corner.into / corner.length;
      const std::array<double, 2> across{corner.length * h1(y), corner.length * corner.length * h2(y)};
      for (std::size_t i = 0; i < 2; ++i) {
        for (std::size_t j = 0; j < 2; ++j) {
          sum += corner.half[i][j] * (run[i] * across[j]);
        }
      }
    }
    return sum;
  }

  // What it adds to a border's first and second derivatives into the
  // surface.
  std::array<gp_Vec, 2> at_border(double u, double v) const {
    const std::array<double, 2> run = along(u);
    std::array<gp_Vec, 2> sum;
    for (const Corner& corner : corners) {
      if (corner.from == v) {
        for (std::size_t j = 0; j < 2; ++j) {
          sum[j] += corner.half[0][j] * run[0] + corner.half[1][j] * run[1];
        }
      }
    }
    return sum;
  }
};

// The knots of one direction, distinct with their multiplicities.
using Knots = std::vector<std::pair<double, int>>;

// Adds a knot of the multiplicity, or raises the one that lies there.
void add_knot(Knots& knots, double at, int multiplicity, double close) {
  for (auto& [knot, count] : knots) {
    if (std::abs(knot - at) <= close) {
      count = std::max(count, multiplicity);
      return;
    }
  }
  knots.emplace_back(at, multiplicity);
}

Knots raised(const NCollection_Array1<double>& knots, const NCollection_Array1<int>& multiplicities, int degree,
             int new_degree) {
  Knots result;
  for (int i = knots.Lower(); i <= knots.Upper(); ++i) {
    const bool end = i == knots.Lower() || i == knots.Upper();
    result.emplace_back(knots(i), end ? new_degree + 1
                                      : std::min(new_degree, multiplicities(i) + new_degree - degree));
  }
  return result;
}

std::vector<double> flat_knots(Knots knots) {
  std::sort(knots.begin(), knots.end());
  std::vector<double> flat;
  for (const auto& [knot, count] : knots) {
    flat.insert(flat.end(), static_cast<std::size_t>(count), knot);
  }
  return flat;
}

std::vector<double> greville(const std::vector<double>& flat, int degree) {
  std::vector<double> points;
  for (std::size_t i = 0; i + static_cast<std::size_t>(degree) + 1 < flat.size(); ++i) {
    double sum = 0.0;
    for (int k = 1; k <= degree; ++k) {
      sum += flat[i + static_cast<std::size_t>(k)];
    }
    points.push_back(std::clamp(sum / degree, flat.front(), flat.back()));
  }
  points.front() = flat.front();
  points.back() = flat.back();
  return points;
}

// The surface plus the corrections, exactly: interpolated in a spline
// space that holds both.
Surface added(const Surface& surface, const std::vector<Correction>& corrections, const Seam& seam) {
  const bool rational = surface->IsURational() || surface->IsVRational();
  const int pu = surface->UDegree();
  const int pv = surface->VDegree();
  const int more = seam.corners.empty() ? 3 : 5;
  const int du = rational ? pu + more : std::max(pu, more);
  const int dv = rational ? pv + 5 : std::max(pv, 5);
  if (std::max(du, dv) > Geom_BSplineSurface::MaxDegree()) {
    throw std::invalid_argument("boundary surface: the network's surface is of too high a degree to meet the faces "
                                "beside its borders");
  }
  double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
  surface->Bounds(u0, u1, v0, v1);
  Knots uknots = raised(surface->UKnots(), surface->UMultiplicities(), pu, du);
  Knots vknots = raised(surface->VKnots(), surface->VMultiplicities(), pv, dv);
  for (const Correction& correction : corrections) {
    for (const Cubic* cubic : {&correction.slope, &correction.bend}) {
      for (const double knot : cubic->inner_knots()) {
        add_knot(uknots, knot, du - 2, 1.0e-9 * (u1 - u0));
      }
    }
    const double end = correction.from + correction.into * correction.length;
    if (end > v0 + 1.0e-9 * (v1 - v0) && end < v1 - 1.0e-9 * (v1 - v0)) {
      add_knot(vknots, end, dv - 2, 1.0e-9 * (v1 - v0));
    }
  }
  if (!seam.corners.empty()) {
    for (const double end : {u0 + seam.after, u1 - seam.before}) {
      if (end > u0 + 1.0e-9 * (u1 - u0) && end < u1 - 1.0e-9 * (u1 - u0)) {
        add_knot(uknots, end, du - 2, 1.0e-9 * (u1 - u0));
      }
    }
  }
  const std::vector<double> uflat = flat_knots(uknots);
  const std::vector<double> vflat = flat_knots(vknots);
  const std::vector<double> us = greville(uflat, du);
  const std::vector<double> vs = greville(vflat, dv);
  // The weights as a surface of their own.
  Surface weights;
  if (rational) {
    NCollection_Array2<gp_Pnt> net(1, surface->NbUPoles(), 1, surface->NbVPoles());
    for (int i = 1; i <= surface->NbUPoles(); ++i) {
      for (int j = 1; j <= surface->NbVPoles(); ++j) {
        net(i, j) = gp_Pnt(surface->Weight(i, j), 0.0, 0.0);
      }
    }
    weights = new Geom_BSplineSurface(net, surface->UKnots(), surface->VKnots(), surface->UMultiplicities(),
                                      surface->VMultiplicities(), pu, pv);
  }
  // Columns along U first, then rows of their coefficients along V.
  const Interpolation along_u(du, flat_of(uflat), us, std::vector<int>(us.size(), 0));
  const Interpolation along_v(dv, flat_of(vflat), vs, std::vector<int>(vs.size(), 0));
  std::vector<std::vector<std::array<double, 4>>> columns;
  for (const double v : vs) {
    std::vector<std::array<double, 4>> values;
    for (const double u : us) {
      gp_Pnt p = surface->Value(u, v);
      for (const Correction& correction : corrections) {
        p.Translate(correction.at(u, v));
      }
      p.Translate(seam.at(u, v));
      const double w = rational ? weights->Value(u, v).X() : 1.0;
      values.push_back({p.X() * w, p.Y() * w, p.Z() * w, w});
    }
    columns.push_back(along_u.solve(std::move(values)));
  }
  const int nu = static_cast<int>(us.size());
  const int nv = static_cast<int>(vs.size());
  NCollection_Array2<gp_Pnt> poles(1, nu, 1, nv);
  NCollection_Array2<double> pole_weights(1, nu, 1, nv);
  for (int i = 1; i <= nu; ++i) {
    std::vector<std::array<double, 4>> row;
    for (const std::vector<std::array<double, 4>>& column : columns) {
      row.push_back(column[static_cast<std::size_t>(i) - 1]);
    }
    row = along_v.solve(std::move(row));
    for (int j = 1; j <= nv; ++j) {
      const std::array<double, 4>& h = row[static_cast<std::size_t>(j) - 1];
      const double w = rational ? h[3] : 1.0;
      if (!(w > 1.0e-9)) {
        throw std::runtime_error("boundary surface: the network's surface could not be made to meet its borders");
      }
      poles(i, j) = gp_Pnt(h[0] / w, h[1] / w, h[2] / w);
      pole_weights(i, j) = w;
    }
  }
  const auto arrays = [](Knots knots) {
    std::sort(knots.begin(), knots.end());
    std::pair<NCollection_Array1<double>, NCollection_Array1<int>> result(
        NCollection_Array1<double>(1, static_cast<int>(knots.size())),
        NCollection_Array1<int>(1, static_cast<int>(knots.size())));
    for (std::size_t i = 0; i < knots.size(); ++i) {
      result.first(static_cast<int>(i) + 1) = knots[i].first;
      result.second(static_cast<int>(i) + 1) = knots[i].second;
    }
    return result;
  };
  const auto [uk, um] = arrays(uknots);
  const auto [vk, vm] = arrays(vknots);
  if (rational) {
    return new Geom_BSplineSurface(poles, pole_weights, uk, vk, um, vm, du, dv);
  }
  return new Geom_BSplineSurface(poles, uk, vk, um, vm, du, dv);
}

// --- One direction's borders

// The two ends of a border: whether another border was already met there.
struct Corners {
  const NetworkCurve* start = nullptr;
  const NetworkCurve* end = nullptr;
};

// The derivatives of a correction, as it runs into that border, which would
// change the surface's tangent planes there, for G2 also its curvature.
int derivatives_kept(const NetworkCurve* met) {
  return met == nullptr ? 0 : met->continuity == Continuity::G2 ? 2 : 1;
}

struct Border {
  const Surface& surface;
  const NetworkCurve& curve;
  double t = 0.0;    // the border's V
  double into = 1.0; // the sign of V into the surface
  double size = 1.0;
  const Seam* seam = nullptr;

  struct At {
    gp_Pnt p;
    gp_Vec along;  // d/du
    gp_Vec across; // into the surface
    gp_Vec second; // twice across
    EdgeSide::Local face;
  };

  At at(double s) const {
    At here;
    gp_Vec dv;
    gp_Vec duu;
    gp_Vec duv;
    surface->D2(s, t, here.p, here.along, dv, duu, here.second, duv);
    if (seam != nullptr) {
      const std::array<gp_Vec, 2> more = seam->at_border(s, t);
      dv += more[0] * into;
      here.second += more[1];
    }
    here.across = dv * into;
    here.face = curve.side->at(here.p);
    return here;
  }

  double flat() const { return 1.0e-4 / size; }
};

// A crossing curve against the border it leaves at `s`.
void check_crossing(const Border& border, const NetworkCurve& crossing, double s) {
  const Border::At here = border.at(s);
  const double speed = here.across.Magnitude();
  const std::vector<ErrorPlace> places = [&] {
    std::vector<ErrorPlace> list{point_place(here.p)};
    const occ::handle<Geom_BSplineCurve>& c = crossing.curve;
    for (int i = 0; i <= 8; ++i) {
      list.push_back(point_place(c->Value(c->FirstParameter() + (c->LastParameter() - c->FirstParameter()) * i / 8)));
    }
    return list;
  }();
  const std::string where = " at " + point_text(here.p);
  if (!(speed > 1.0e-9 * border.size)) {
    throw std::invalid_argument(network_placed_error(
        "a crossing curve stands still where it meets a border that is to continue the face beside it",
        crossing.label + " has no direction where it leaves " + border.curve.label + where, places));
  }
  const double off = std::asin(std::clamp(here.across.Dot(here.face.normal) / speed, -1.0, 1.0));
  if (std::abs(off) > kCrossingAngle) {
    throw std::invalid_argument(network_placed_error(
        "a crossing curve leaves a border out of the tangent plane of the face beside it, so no surface "
        "through the curves can be tangent to that face",
        crossing.label + " leaves " + border.curve.label + " " + degrees_text(std::abs(off)) +
            " out of the tangent plane of the face beside it" + where,
        places));
  }
  if (here.face.has_out && here.across.Dot(here.face.out) <= 1.0e-3 * speed) {
    throw std::invalid_argument(network_placed_error(
        "a crossing curve leaves a border back over the face beside it, so the surface would fold onto that "
        "face",
        crossing.label + " leaves " + border.curve.label + " back over the face beside it" + where, places));
  }
  if (border.curve.continuity != Continuity::G2) {
    return;
  }
  const double square = here.across.SquareMagnitude();
  const double made = here.second.Dot(here.face.normal) / square;
  const double face = EdgeSide::bending(here.face, here.across) / square;
  if (std::abs(made - face) >
      kCrossingBend * std::max(0.01 * std::max(std::abs(made), std::abs(face)), border.flat())) {
    char text[128];
    std::snprintf(text, sizeof text, " with a curvature of %.4g per mm where the face has %.4g", made, face);
    throw std::invalid_argument(network_placed_error(
        "a crossing curve leaves a border with another curvature than the face beside it, so no surface "
        "through the curves can continue that face's curvature",
        crossing.label + " leaves " + border.curve.label + text + where, places));
  }
}

// `wanted` along the border as a cubic spline within `tolerance`, exactly 0
// at the crossing curves (`zeros`), where it is 0 but for noise. At the
// ends as many of its derivatives as `still` says are 0 too (another border
// is met there): where the wanted function has some, it is left just beside
// the end, within the tolerance. `wraps`: the border closes on itself
// smoothly. The noise runs out over the share `run` of the way to the next
// crossing curve.
Cubic fitted(const Function& wanted, const Tolerance& tolerance, const Border& border, const std::vector<double>& zeros,
             bool wraps, const std::array<int, 2>& still, double run) {
  double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
  border.surface->Bounds(u0, u1, v0, v1);
  // What is left at the crossing curves, taken off all along.
  std::vector<gp_Vec> noise;
  for (const double zero : zeros) {
    noise.push_back(wanted(zero));
  }
  std::vector<double> places = zeros;
  if (wraps && (zeros.front() != u0 || zeros.back() != u1)) {
    // On across the seam, where no crossing curve starts.
    places.insert(places.begin(), zeros.back() - (u1 - u0));
    noise.insert(noise.begin(), noise.back());
    places.push_back(zeros.front() + (u1 - u0));
    noise.push_back(noise[1]);
  }
  const auto left = [&](double s) {
    for (std::size_t i = 0; i + 1 < places.size(); ++i) {
      if (s <= places[i + 1] || i + 2 == places.size()) {
        const auto fading = [run](double x) {
          const double t = std::clamp(x / run, 0.0, 1.0);
          return 1.0 - t * t * t * (10.0 - 15.0 * t + 6.0 * t * t);
        };
        const double x = std::clamp((s - places[i]) / (places[i + 1] - places[i]), 0.0, 1.0);
        return noise[i] * fading(x) + noise[i + 1] * fading(1.0 - x);
      }
    }
    return gp_Vec();
  };
  const auto exact = [&](double s) { return wanted(s) - left(s); };
  // Stations: the surface's knots and the crossing curves, each span cut.
  std::vector<double> stations = zeros;
  for (int k = 1; k <= border.surface->NbUKnots(); ++k) {
    stations.push_back(border.surface->UKnot(k));
  }
  stations.push_back(u0);
  stations.push_back(u1);
  std::sort(stations.begin(), stations.end());
  const double close = 1.0e-7 * (u1 - u0);
  const auto is_zero = [&](double s) {
    return std::any_of(zeros.begin(), zeros.end(), [s](double z) { return z == s; });
  };
  std::vector<double> kept;
  for (const double s : stations) {
    if (!kept.empty() && s - kept.back() <= close) {
      if (is_zero(s)) {
        kept.back() = s;
      }
      continue;
    }
    kept.push_back(s);
  }
  // Where the surface itself runs along the border with less than a
  // continuous second derivative (a circle's knots), the function does so
  // too, and the spline may.
  std::vector<double> loose;
  for (int k = 2; k < border.surface->NbUKnots(); ++k) {
    if (border.surface->UMultiplicity(k) > border.surface->UDegree() - 2) {
      for (std::size_t i = 1; i + 1 < kept.size(); ++i) {
        if (std::abs(kept[i] - border.surface->UKnot(k)) <= close) {
          loose.push_back(kept[i]);
        }
      }
    }
  }
  stations.clear();
  for (std::size_t i = 0; i + 1 < kept.size(); ++i) {
    for (int k = 0; k < 4; ++k) {
      stations.push_back(kept[i] + (kept[i + 1] - kept[i]) * k / 4.0);
    }
  }
  stations.push_back(kept.back());
  // The slope at the ends of a closed border, across its seam.
  std::vector<gp_Vec> start;
  std::vector<gp_Vec> end;
  if (wraps) {
    const double h = 2.0e-4 * (u1 - u0);
    start = {((exact(u0 + h) - exact(u1 - h)) * 8.0 - (exact(u0 + 2.0 * h) - exact(u1 - 2.0 * h))) / (12.0 * h)};
    end = start;
  } else {
    start.assign(static_cast<std::size_t>(still[0]), gp_Vec());
    end.assign(static_cast<std::size_t>(still[1]), gp_Vec());
  }
  constexpr std::size_t kMostStations = 700;
  for (;;) {
    std::vector<double> params;
    std::vector<gp_Vec> values;
    std::vector<double> free;
    for (std::size_t i = 0; i < stations.size(); ++i) {
      const double s = stations[i];
      params.push_back(s);
      values.push_back(is_zero(s) ? gp_Vec() : exact(s));
      if (std::binary_search(loose.begin(), loose.end(), s)) {
        free.push_back(0.5 * (s + stations[i + 1]));
        params.push_back(free.back());
        values.push_back(exact(free.back()));
      }
    }
    const Cubic cubic(params, values, start, end, loose, free);
    std::vector<double> finer;
    double worst = 0.0;
    double worst_at = u0;
    bool narrow = false; // a step or a corner, which no finer spline follows
    for (std::size_t i = 0; i + 1 < stations.size(); ++i) {
      finer.push_back(stations[i]);
      const double span = stations[i + 1] - stations[i];
      double ratio = 0.0;
      for (const double x : {0.05, 0.25, 0.5, 0.75, 0.95}) {
        const double s = stations[i] + span * x;
        ratio = std::max(ratio, (cubic(s) - exact(s)).Magnitude() / tolerance(s, span, std::min(x, 1.0 - x)));
      }
      if (ratio > worst) {
        worst = ratio;
        worst_at = stations[i] + span / 2.0;
      }
      if (ratio > 1.0) {
        narrow = narrow || span < 1.0e-6 * (u1 - u0);
        finer.push_back(stations[i] + span / 2.0);
      }
    }
    finer.push_back(stations.back());
    // Spans beside much shorter ones are cut too: their slopes meet.
    std::vector<double> graded;
    for (std::size_t i = 0; i + 1 < finer.size(); ++i) {
      const double span = finer[i + 1] - finer[i];
      const double before = i > 0 ? finer[i] - finer[i - 1] : span;
      const double after = i + 2 < finer.size() ? finer[i + 2] - finer[i + 1] : span;
      graded.push_back(finer[i]);
      if (span > 5.0 * std::min(before, after) && std::min(before, after) > 1.0e-3 * (u1 - u0) / kMostStations) {
        graded.push_back(finer[i] + span / 2.0);
      }
    }
    graded.push_back(finer.back());
    finer = std::move(graded);
    if (finer.size() == stations.size()) {
      return cubic;
    }
    if (finer.size() > kMostStations || narrow) {
      const gp_Pnt p = border.surface->Value(worst_at, border.t);
      throw std::invalid_argument(network_placed_error(
          "the face beside a border does not run on smoothly along it (a corner between two faces there), "
          "so no smooth surface can continue it",
          "the face beside " + border.curve.label + " has no smooth " +
              (border.curve.continuity == Continuity::G2 ? "tangent planes and curvature" : "tangent planes") +
              " along it near " + point_text(p),
          {point_place(p)}));
    }
    stations = std::move(finer);
  }
}

// The crease across the seam of a surface closed along U, at its borders
// that are to be met.
Seam seam_of(const Surface& surface, const std::vector<Isoline>& lines, const std::vector<Isoline>& crossings) {
  Seam seam;
  double v0 = 0, v1 = 0;
  surface->Bounds(seam.u0, seam.u1, v0, v1);
  seam.after = seam.u1 - seam.u0;
  seam.before = seam.after;
  for (const Isoline& crossing : crossings) {
    if (crossing.at > seam.u0) {
      seam.after = std::min(seam.after, crossing.at - seam.u0);
    }
    if (crossing.at < seam.u1) {
      seam.before = std::min(seam.before, seam.u1 - crossing.at);
    }
  }
  for (const bool first : {true, false}) {
    const Isoline& line = first ? lines.front() : lines.back();
    if (line.curve->continuity == Continuity::G0) {
      continue;
    }
    Seam::Corner corner;
    corner.from = first ? v0 : v1;
    corner.into = first ? 1.0 : -1.0;
    corner.length = std::abs((first ? lines[1].at : lines[lines.size() - 2].at) - corner.from);
    for (int i = 0; i < 2; ++i) {
      for (int j = 0; j < 2; ++j) {
        const gp_Vec jump =
            surface->DN(seam.u1, corner.from, i + 1, j + 1) - surface->DN(seam.u0, corner.from, i + 1, j + 1);
        corner.half[static_cast<std::size_t>(i)][static_cast<std::size_t>(j)] =
            jump * (0.5 * (j == 0 ? corner.into : 1.0));
      }
    }
    seam.corners.push_back(corner);
  }
  return seam;
}

// The surface met at its borders of constant V, `lines` its network curves
// there and `crossings` those of constant U.
Surface meet(const Surface& surface, const std::vector<Isoline>& lines, const std::vector<Isoline>& crossings,
             const Corners& corners, bool wraps, double size) {
  double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
  surface->Bounds(u0, u1, v0, v1);
  const Seam seam = wraps ? seam_of(surface, lines, crossings) : Seam();
  std::vector<Correction> corrections;
  for (const bool first : {true, false}) {
    const Isoline& line = first ? lines.front() : lines.back();
    if (line.curve->continuity == Continuity::G0) {
      continue;
    }
    const Border border{surface, *line.curve, first ? v0 : v1, first ? 1.0 : -1.0, size, &seam};
    const double next = first ? lines[1].at : lines[lines.size() - 2].at;
    std::vector<double> zeros;
    for (const Isoline& crossing : crossings) {
      check_crossing(border, *crossing.curve, crossing.at);
      if (zeros.empty() || crossing.at > zeros.back()) {
        zeros.push_back(crossing.at);
      }
    }
    if (wraps) {
      // A closed border's seam is one curve, met at both ends.
      if (zeros.front() == u0 && zeros.back() != u1) {
        zeros.push_back(u1);
      } else if (zeros.back() == u1 && zeros.front() != u0) {
        zeros.insert(zeros.begin(), u0);
      }
    }
    Correction correction;
    correction.from = border.t;
    correction.into = border.into;
    correction.length = std::abs(next - border.t);
    const Function slope = [&border](double s) {
      const Border::At here = border.at(s);
      return here.face.normal * -here.across.Dot(here.face.normal);
    };
    // Where another border is met at an end, the slope there turns the
    // surface along that border: the two faces must agree on it.
    for (const bool at_start : {true, false}) {
      const NetworkCurve* const other = at_start ? corners.start : corners.end;
      if (other == nullptr) {
        continue;
      }
      const double s = at_start ? u0 : u1;
      const double h = (at_start ? 1.0e-4 : -1.0e-4) * (u1 - u0);
      const gp_Vec twist = (slope(s + h) * 4.0 - slope(s + 2.0 * h)) / (2.0 * h);
      const Border::At here = border.at(s);
      // The turn of the other border's tangent plane that would be left:
      // h1 reaches 0.2 of its length.
      const double turn = twist.Magnitude() * 0.2 * correction.length / std::max(here.along.Magnitude(), 1.0e-12);
      if (turn > 0.5 * BorderFit::max_angle()) {
        throw std::invalid_argument(network_placed_error(
            "two borders that are to continue the faces beside them meet at a corner where the two faces "
            "bend differently, so no smooth surface can continue both",
            "the faces beside " + border.curve.label + " and " + other->label + " twist differently at their corner " +
                point_text(here.p) + " (" + degrees_text(turn) + " would be left)",
            {point_place(here.p)}));
      }
    }
    const std::array<int, 2> still{derivatives_kept(corners.start), derivatives_kept(corners.end)};
    const bool curved = line.curve->continuity == Continuity::G2;
    const Tolerance turned = [&border, curved](double s, double span, double reach) {
      const Border::At here = border.at(s);
      const double speed = here.across.Magnitude();
      double angle = 2.0e-5;
      const double along = here.along.Magnitude();
      if (curved && along > 0.0) {
        // Where the surface leaves the border slantingly, the turn of the
        // tangent planes' error along the border bends it across the border
        // too: about 8 times the error over a span, and next to its ends,
        // where the error is zero, the error over the distance to them.
        const double slant = std::abs(here.across.Dot(here.along)) / along;
        const double straight = std::max(here.across.Crossed(here.along).Magnitude() / along, 1.0e-9 * speed);
        const double allowed =
            std::max(0.01 * std::abs(EdgeSide::bending(here.face, here.across)) / (speed * speed), border.flat());
        // Not below what a small step in the slope (at a seam or a corner)
        // leaves over a short span.
        angle = std::clamp(0.2 * allowed * along * span * straight / std::max(16.0 * slant, 1.0e-3 * speed), 1.0e-8,
                           angle) *
                std::min(1.0, 8.0 * reach);
      }
      return angle * speed;
    };
    correction.slope = fitted(slope, turned, border, zeros, wraps, still, 1.0);
    // The surface leaves the border along `across` now; it must not have
    // turned back over the face between the crossing curves.
    for (int i = 0; i <= 200; ++i) {
      const double s = u0 + (u1 - u0) * i / 200.0;
      const Border::At here = border.at(s);
      const gp_Vec across = here.across + correction.slope(s);
      if (!(across.Crossed(here.along).Magnitude() > 1.0e-6 * here.across.Magnitude() * here.along.Magnitude()) ||
          (here.face.has_out && across.Dot(here.face.out) <= 1.0e-3 * across.Magnitude())) {
        throw std::invalid_argument(network_placed_error(
            "between its crossing curves the surface would fold back over the face beside a border; add a "
            "crossing curve there",
            "the surface folds back over the face beside " + border.curve.label + " near " + point_text(here.p),
            {point_place(here.p)}));
      }
    }
    if (curved) {
      const Cubic& leaves = correction.slope;
      const Function bend = [&border, &leaves](double s) {
        const Border::At here = border.at(s);
        const gp_Vec across = here.across + leaves(s);
        return here.face.normal *
               (EdgeSide::bending(here.face, across) - here.second.Dot(here.face.normal));
      };
      const Tolerance within = [&border, &leaves](double s, double, double) {
        const Border::At here = border.at(s);
        const gp_Vec across = here.across + leaves(s);
        return std::max(1.0e-3 * std::abs(EdgeSide::bending(here.face, across)),
                        0.03 * border.flat() * across.SquareMagnitude());
      };
      // What a crossing curve's curvature may be off is little beside the
      // curvature there, not where that passes through zero farther on.
      correction.bend = fitted(bend, within, border, zeros, wraps, still, 0.1);
    }
    corrections.push_back(std::move(correction));
  }
  return corrections.empty() ? surface : added(surface, corrections, seam);
}

Surface exchanged(const Surface& surface) {
  const Surface turned = occ::down_cast<Geom_BSplineSurface>(surface->Copy());
  turned->ExchangeUV();
  return turned;
}

void check_outermost(const std::vector<Isoline>& lines, double low, double high) {
  for (const Isoline& line : lines) {
    if (line.curve->continuity != Continuity::G0 && line.at != low && line.at != high) {
      throw std::invalid_argument(
          network_placed_error("only the outermost curves of a network can continue the face beside them",
                               line.curve->label + " has a continuity but other curves lie on both sides of it", {}));
    }
  }
}

// How the surface meets the face beside its border of constant V at `t`.
BorderFit measured(const Surface& surface, double t, const EdgeSide& side, double size) {
  BorderFit fit;
  for (int k = 1; k < surface->NbUKnots(); ++k) {
    const double a = surface->UKnot(k);
    const double b = surface->UKnot(k + 1);
    for (const double x : {1.0e-6, 0.02, 0.2, 0.4, 0.6, 0.8, 0.98, 1.0 - 1.0e-6}) {
      const double s = a + (b - a) * x;
      gp_Pnt p;
      gp_Vec du, dv, duu, dvv, duv;
      surface->D2(s, t, p, du, dv, duu, dvv, duv);
      fit.add(side.at(p), p, du, dv, duu, duv, dvv, size);
    }
  }
  return fit;
}

void check_borders(const Surface& surface, const std::vector<Isoline>& lines, double size) {
  double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
  surface->Bounds(u0, u1, v0, v1);
  for (const bool first : {true, false}) {
    const NetworkCurve& curve = *(first ? lines.front() : lines.back()).curve;
    if (curve.continuity == Continuity::G0) {
      continue;
    }
    const bool curved = curve.continuity == Continuity::G2;
    const BorderFit fit = measured(surface, first ? v0 : v1, *curve.side, size);
    if (!fit.good(curved)) {
      throw std::invalid_argument(network_placed_error(
          std::string("no surface through the curves was found that continues ") +
              (curved ? "the tangent planes and the curvature" : "the tangent planes") + " of the face beside a border",
          "along " + curve.label + " " + fit.words(curved), {point_place(fit.worst_at(curved))}));
    }
  }
}

} // namespace

occ::handle<Geom_BSplineSurface> with_borders(const occ::handle<Geom_BSplineSurface>& surface,
                                              const std::vector<NetworkCurve>& ways,
                                              const std::vector<NetworkCurve>& across, double off) {
  const bool u_wraps = surface->IsUPeriodic();
  const bool v_wraps = surface->IsVPeriodic();
  const Surface start = occ::down_cast<Geom_BSplineSurface>(surface->Copy());
  start->SetUNotPeriodic();
  start->SetVNotPeriodic();
  double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
  start->Bounds(u0, u1, v0, v1);
  if (u_wraps || v_wraps) {
    // Opened, its knots may run on past its ends: they end there.
    start->Segment(u0, u1, v0, v1, 1.0e-9, 1.0e-9);
    start->Bounds(u0, u1, v0, v1);
  }
  const std::vector<Isoline> rows = isolines(start, ways, true);
  const std::vector<Isoline> columns = isolines(start, across, false);
  check_outermost(rows, v0, v1);
  check_outermost(columns, u0, u1);
  Bnd_Box box;
  double size = 0.0;
  for (int i = 1; i <= start->NbUPoles(); ++i) {
    for (int j = 1; j <= start->NbVPoles(); ++j) {
      box.Add(start->Pole(i, j));
    }
  }
  size = std::max(1.0e-3, std::sqrt(box.SquareExtent()));

  const Surface first = meet(start, rows, columns, {}, u_wraps, size);
  const auto met = [](const Isoline& line) {
    return line.curve->continuity == Continuity::G0 ? nullptr : line.curve;
  };
  const Surface second =
      meet(exchanged(first), columns, rows, {met(rows.front()), met(rows.back())}, v_wraps, size);
  const Surface result = exchanged(second);

  check_borders(result, rows, size);
  check_borders(second, columns, size);
  // The network's curves are where they were.
  double moved = 0.0;
  gp_Pnt moved_at;
  constexpr int kSteps = 100;
  const auto compare = [&](double u, double v) {
    const gp_Pnt p = result->Value(u, v);
    const double d = p.Distance(start->Value(u, v));
    if (d > moved) {
      moved = d;
      moved_at = p;
    }
  };
  for (int i = 0; i <= kSteps; ++i) {
    for (const Isoline& line : rows) {
      compare(u0 + (u1 - u0) * i / kSteps, line.at);
    }
    for (const Isoline& line : columns) {
      compare(line.at, v0 + (v1 - v0) * i / kSteps);
    }
  }
  if (off + moved > kOnCurves) {
    char text[64];
    std::snprintf(text, sizeof text, "%.4g mm", off + moved);
    throw std::invalid_argument(network_placed_error(
        "no surface that continues the faces beside its borders runs through every curve",
        std::string("the surface leaves the curves by up to ") + text + " near " + point_text(moved_at),
        {point_place(moved_at)}));
  }
  // It must not fold: its normal stays on the side of the network's.
  for (int i = 0; i <= 40; ++i) {
    for (int j = 0; j <= 40; ++j) {
      const double u = u0 + (u1 - u0) * i / 40.0;
      const double v = v0 + (v1 - v0) * j / 40.0;
      gp_Pnt p;
      gp_Vec du, dv;
      start->D1(u, v, p, du, dv);
      const gp_Vec was = du.Crossed(dv);
      const double scale = du.Magnitude() * dv.Magnitude();
      result->D1(u, v, p, du, dv);
      if (was.Magnitude() > 1.0e-6 * scale && du.Crossed(dv).Dot(was) <= 0.0) {
        throw std::invalid_argument(network_placed_error(
            "the surface that continues the faces beside its borders folds over itself; add crossing "
            "curves or move the inner ones away from the borders",
            "the surface folds over itself near " + point_text(p), {point_place(p)}));
      }
    }
  }
  // Closed as it was, smoothly.
  if (u_wraps) {
    result->SetUPeriodic();
    result->RemoveUKnot(result->FirstUKnotIndex(), std::max(1, result->UDegree() - 2), 1.0e-6);
  }
  if (v_wraps) {
    result->SetVPeriodic();
    result->RemoveVKnot(result->FirstVKnotIndex(), std::max(1, result->VDegree() - 2), 1.0e-6);
  }
  return result;
}

} // namespace mitcad::geometry::detail
