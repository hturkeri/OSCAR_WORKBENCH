// SPDX-License-Identifier: MIT
#pragma once

// Curves and surfaces known point by point (a deformed face, the sections
// of a rolling ball), as B-splines through them within a tolerance: the
// spline passes through the points at its Greville abscissae, and patches
// are halved where it lies off the points between them. Internal to the
// geometry library.

#include <array>
#include <functional>
#include <vector>

#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <gp_Pnt.hxx>

namespace mitcad::geometry::detail {

// Where a function of one parameter is less smooth than its spline would
// be: `continuity` derivatives agree on both sides (0: a corner).
struct FitBreak {
  double at = 0.0;
  int continuity = 0;
};

// The knots of a clamped spline and its interpolation at the Greville
// abscissae.
class FitKnots {
public:
  // Over [first, last] with the breaks inside, `spans` even patches between
  // two of them.
  FitKnots(int degree, double first, double last, const std::vector<FitBreak>& breaks, int spans = 1);

  int degree() const { return m_degree; }
  const std::vector<double>& knots() const { return m_knots; }
  const std::vector<int>& multiplicities() const { return m_mults; }
  int spans() const { return static_cast<int>(m_knots.size()) - 1; }
  int poles() const { return static_cast<int>(m_flat.size()) - m_degree - 1; }
  // Where the spline is given its points: `poles()` parameters.
  const std::vector<double>& abscissae() const { return m_greville; }
  // Halves the marked patches (one mark a patch).
  void split(const std::vector<bool>& marked);

  // The span of the flat knots a parameter lies in, and the values of the
  // degree + 1 basis functions there: those of the poles from the first
  // returned on.
  int basis(double t, std::vector<double>& values) const;
  // Points at the abscissae (one after another, `width` numbers each)
  // turned into poles in place. `stride` numbers lie between two of one
  // row, `rows` rows start `row_step` numbers apart.
  void solve(std::vector<double>& points, int width, int stride, int rows, int row_step) const;

private:
  void update();

  int m_degree = 5;
  std::vector<double> m_knots;
  std::vector<int> m_mults;
  std::vector<double> m_flat;
  std::vector<double> m_greville;
  // The collocation matrix, factored: per row its band.
  std::vector<double> m_band;
};

// How finely a fit looks and how far it goes.
struct FitLimits {
  double tolerance = 1.0e-5; // mm, between the points
  int most_spans = 200;      // a way
};

// Several numbers known along one parameter (points, or poles with their
// weights) as splines over the same knots: `values` holds the poles, `width`
// numbers each. `off` gives how far (mm) what the first numbers make lies
// from what the second do.
struct FittedValues {
  FitKnots knots;
  std::vector<double> values;
  double deviation = 0.0;
};
using ValuesAt = std::function<void(double t, double* out)>;
using ValuesOff = std::function<double(const double* a, const double* b)>;
FittedValues fit_values(const ValuesAt& f, int width, const ValuesOff& off, FitKnots knots, const FitLimits& limits);

struct FittedCurve {
  occ::handle<Geom_BSplineCurve> curve;
  double deviation = 0.0;
};

// The curve through f over [first, last] at the same parameters. `size`,
// where given, is how long (mm) a patch may be at a parameter: the size of
// what happens to the curve there, which few test points would step over.
FittedCurve fit_curve(const std::function<gp_Pnt(double)>& f, double first, double last,
                      const std::vector<FitBreak>& breaks, const FitLimits& limits,
                      const std::function<double(double)>& size = {});

struct FittedSurface {
  occ::handle<Geom_BSplineSurface> surface;
  double deviation = 0.0;
};

// The surface through f over the parameter rectangle, likewise; `size` how
// long a patch may be at (u, v), `extra` parameters where it is asked for
// besides an even grid.
FittedSurface fit_surface(const std::function<gp_Pnt(double, double)>& f, const std::array<double, 4>& range,
                          const std::vector<FitBreak>& u_breaks, const std::vector<FitBreak>& v_breaks,
                          const FitLimits& limits, const std::function<double(double, double)>& size = {},
                          const std::vector<std::array<double, 2>>& extra = {});

} // namespace mitcad::geometry::detail
