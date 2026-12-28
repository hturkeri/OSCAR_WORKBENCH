// SPDX-License-Identifier: MIT
#pragma once

// Smooth B-spline fields over a parameter box: the space of splines one
// way, the tensor field of vectors two ways, the field of least bending
// that meets linear conditions on its values and derivatives along curves,
// and a surface through a function's values. Defined in spline_field.cpp;
// used by Match Surface on trimmed faces (surface_trimmed_match.cpp) and
// the G3 blend (surface_blend_g3.cpp).

#include <array>
#include <functional>
#include <vector>

#include <Geom_BSplineSurface.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>
#include <gp_Vec2d.hxx>

namespace mitcad::geometry::detail {

// A knot inside a range and how many derivatives are continuous across it.
struct SplineBreak {
  double at = 0.0;
  int continuity = 0;
};

// Splines of one degree on a range: clamped at its ends, or periodic.
class SplineSpace {
public:
  static constexpr int kMostDegree = 25;
  // The values and derivatives of the degree + 1 functions that are not 0
  // at a place: [order][function].
  using Values = std::vector<std::vector<double>>;

  SplineSpace() = default;
  SplineSpace(double first, double last, int degree, std::vector<SplineBreak> breaks, bool periodic);

  int degree() const { return m_degree; }
  int count() const { return m_count; }
  bool periodic() const { return m_periodic; }
  double first() const { return m_first; }
  double last() const { return m_last; }
  const std::vector<SplineBreak>& breaks() const { return m_breaks; }

  // Fills `values` with orders 0 to `order` at x; returns the first
  // function's place, whose index is index(place + k) for the k-th value.
  int evaluate(double x, int order, Values& values) const;
  int index(int place) const { return m_periodic ? place % m_count : place; }
  // The integrals over the range of the products of the functions'
  // derivatives of the order, count x count row by row.
  std::vector<double> products(int order) const;
  // One place per function where values at them determine a spline.
  std::vector<double> places() const;

private:
  int span(double x) const;

  int m_degree = 0;
  int m_count = 0;
  bool m_periodic = false;
  double m_first = 0.0;
  double m_last = 1.0;
  std::vector<SplineBreak> m_breaks;
  std::vector<double> m_flat;
};

// A vector field over the box of two spaces.
class SplineField {
public:
  SplineField(SplineSpace u, SplineSpace v);

  const SplineSpace& u() const { return m_u; }
  const SplineSpace& v() const { return m_v; }
  // The field's derivative of the order along the parameter direction d.
  gp_Vec along(double u, double v, const gp_Vec2d& d, int order) const;
  gp_Vec value(double u, double v) const { return along(u, v, gp_Vec2d(1, 0), 0); }

  // A condition on the field: its derivative of the order along `d` at
  // (u, v) is `value`, counted with `weight`.
  struct Condition {
    double u = 0.0;
    double v = 0.0;
    gp_Vec2d d;
    int order = 0;
    gp_Vec value;
    double weight = 1.0;
  };

  // Makes the field the one of least bending of the order (the integral of
  // the squared derivatives of that order over the box, the parameters
  // scaled by `scale_u` and `scale_v`) that meets the conditions, as
  // closely as the spaces allow. Returns the farthest a condition is
  // missed.
  double solve(int bending, double scale_u, double scale_v, const std::vector<Condition>& conditions);

  // How many multiplications a solve takes, about.
  double cost() const;

private:
  SplineSpace m_u;
  SplineSpace m_v;
  std::vector<std::array<double, 3>> m_c; // m_v.count() per function of u
};

// The B-spline surface of the two clamped spaces through the function's
// values at their places: the function itself where it lies in the space.
occ::handle<Geom_BSplineSurface> interpolated_surface(const SplineSpace& u, const SplineSpace& v,
                                                      const std::function<gp_Pnt(double, double)>& value);

} // namespace mitcad::geometry::detail
