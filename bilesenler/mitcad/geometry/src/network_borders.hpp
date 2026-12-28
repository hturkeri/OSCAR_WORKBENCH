// SPDX-License-Identifier: MIT
#pragma once

// Networks of curves that meet the faces beside their outermost curves
// tangent (G1) or also with their curvature (G2). Internal to the geometry
// library.

#include <optional>
#include <string>
#include <vector>

#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Standard_Handle.hxx>

#include "edge_side.hpp"
#include "mitcad/geometry/surfaces.hpp"

namespace mitcad::geometry::detail {

// A curve of a network and, where the surface is to continue the face
// beside it, that face. `label` is how agents read the curve.
struct NetworkCurve {
  occ::handle<Geom_BSplineCurve> curve;
  std::string label;
  Continuity continuity = Continuity::G0;
  std::optional<EdgeSide> side;
};

// The surface of a network (`ways` its curves of constant V, `across` those
// of constant U, all of them on it) changed so that it meets the face
// beside each curve with a continuity, the curves staying where they are.
//
// At a border the surface's derivative across it, D, loses its part along
// the face's normal n; for G2 its second derivative gets the normal part
// that the face's curvature along D asks for. Both corrections run into
// the surface as quintic Hermite functions that end, with their first two
// derivatives, at the next curve of the network. At each crossing curve
// the corrections are zero, since such a curve must itself leave the
// border in the face's tangent plane (G2: with the face's curvature); so
// every curve of the network stays on the surface. The borders of constant
// V come first, then those of constant U against that surface: these begin
// and end with no slope (and beside a G2 border no second derivative)
// along their border, so the first borders stay met exactly. The faces of
// two borders that agree at their corner ask for no more; what is left of
// a difference in their curvatures' course runs out within the limits just
// beside the corner.
//
// Refused in words (placed_error): a crossing curve that leaves a border
// out of the face's tangent plane, back over the face, or with another
// curvature; two borders whose faces do not agree at their corner; a
// constrained curve that is not the outermost; a surface that misses a
// limit of BorderFit when measured, or leaves the network's curves
// (`off`: how far the surface given already lies from them).
occ::handle<Geom_BSplineSurface> with_borders(const occ::handle<Geom_BSplineSurface>& surface,
                                              const std::vector<NetworkCurve>& ways,
                                              const std::vector<NetworkCurve>& across, double off);

} // namespace mitcad::geometry::detail
