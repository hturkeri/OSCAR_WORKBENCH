// SPDX-License-Identifier: MIT
#pragma once

// A network's surface from curves that are first given one even course:
// parameters that agree where they cross and run smoothly between.
// Internal to the geometry library.

#include <optional>
#include <vector>

#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Standard_Handle.hxx>

namespace mitcad::geometry::detail {

struct EvenNetwork {
  occ::handle<Geom_BSplineSurface> surface; // the ways constant V, the crossing curves constant U
  double off = 0.0;                         // how far it may lie from the curves
};

// GeomFill_Gordon keeps each curve as it is and brings the parameters of
// the crossings together by a law with a corner at each, or raises rational
// curves to the product of all their weights. Where circles whose seams
// differ, or curves whose crossings differ in a rounding error, meet, its
// surface is of a high degree (up to 21) with creases in its parameters:
// nothing smooth can be added to it at a border.
//
// Here every curve is rewritten as a quintic spline with continuous second
// derivatives, within a few 1e-6 mm, over parameters common to all curves
// of its way: a curve that is such a polynomial already by its own
// parameter, the others by their length. The surface through them blends
// them with cubic splines; closed curves (`ways_closed`, `across_closed`)
// without a seam.
//
// `ways[i]` and `across[j]` cross once, at the parameters `at_way[i][j]`
// and `at_across[j][i]`; all curves of a way run alike and end at their
// outermost crossings, or all are closed. None where this does not hold,
// where a curve has a corner or a step in its curvature, or where the
// curves of a way run too differently.
std::optional<EvenNetwork> even_network(const std::vector<occ::handle<Geom_BSplineCurve>>& ways,
                                        const std::vector<occ::handle<Geom_BSplineCurve>>& across,
                                        const std::vector<std::vector<double>>& at_way,
                                        const std::vector<std::vector<double>>& at_across,
                                        const std::vector<bool>& exact_ways, const std::vector<bool>& exact_across);

// Whether something smooth can be added to the surface as it is: of a low
// degree, with continuous second derivatives and few knots (each is cut
// into several along a border that is met).
bool is_even(const Geom_BSplineSurface& surface);

} // namespace mitcad::geometry::detail
