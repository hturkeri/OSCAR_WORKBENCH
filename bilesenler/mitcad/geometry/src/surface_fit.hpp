// SPDX-License-Identifier: MIT
#pragma once

// A B-spline surface through a function of two parameters, its knots put
// where the function needs them, and the faces made from such surfaces.
// Used by Ruled Surface's laws, Variable Offset and Section Surface.

#include <functional>
#include <string>
#include <utility>
#include <vector>

#include <Geom_BSplineSurface.hxx>
#include <TopoDS_Face.hxx>
#include <gp_Pnt.hxx>

#include "mitcad/geometry/shape.hpp"
#include "spline_field.hpp"

namespace mitcad::geometry::detail {

struct FitSpec {
  double u1 = 0.0, u2 = 1.0, v1 = 0.0, v2 = 1.0;
  int u_degree = 5;
  int v_degree = 5;
  // Where the function is less smooth than the surface may be.
  std::vector<SplineBreak> u_breaks;
  std::vector<SplineBreak> v_breaks;
  double tolerance = 1.0e-6; // what the knots are set for
  double most = 1.0e-4;      // farther off, the fit is refused
};

struct FittedSurface {
  occ::handle<Geom_BSplineSurface> surface; // on the function's parameters
  double worst = 0.0; // the largest distance found between the two at the same parameters
};

// Degrees lower than asked are taken where they hold the function without
// knots of its own. `value` is called for many v at one u before the next
// u. Throws a runtime_error naming `what` when the fit stays farther off
// than `most`.
FittedSurface fitted_surface(const FitSpec& spec, const std::function<gp_Pnt(double, double)>& value,
                             const char* what);

// Shares of a cell between knots where fits are measured, off the places
// they run through.
inline constexpr double kOffKnots[] = {0.03, 0.17, 0.31, 0.46, 0.58, 0.71, 0.86, 0.97};

// The face of the whole surface.
TopoDS_Face whole_face(const occ::handle<Geom_BSplineSurface>& surface, const char* what);

// The named faces sewn into one body: `sheets` is how many connected parts
// it may have. Throws where edges that should be shared are not, or the
// result is not valid.
ShapePtr sewn_faces(const std::vector<std::pair<TopoDS_Shape, std::string>>& faces, int sheets, const char* what);

} // namespace mitcad::geometry::detail
