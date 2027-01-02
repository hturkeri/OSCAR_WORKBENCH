// SPDX-License-Identifier: MIT
#pragma once

// Surface modelling: Variable Offset, a face offset by a distance that
// changes over it. Lengths are millimetres.

#include <array>
#include <optional>
#include <string>

#include "mitcad/geometry/law.hpp"
#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry {

// The distances over a face, along its normal (against it where negative),
// at shares (0 to 1) of the range of its parameters U and V: the box round
// its trim curves, its whole range where it has none.
struct OffsetDistances {
  // At the four corners of the range: least u and v, greatest u and least
  // v, least u and greatest v, greatest u and v; between them in
  // proportion along U and along V, or level at the sides (`smooth`).
  std::optional<std::array<double, 4>> corners;
  bool smooth = false;
  // Or a law along U (along V with `along_v`), the same all across.
  std::optional<Law> law;
  bool along_v = false;

  double at(double u, double v) const;
};

// A new surface body of the body's face `face` (its only one when empty)
// with every point moved along the face's normal by the distance there:
// a face "<feature>:offset(<face>)", in pieces ("#k") where a law in
// proportion bends. The face keeps its trims: their curves in its
// parameters are the same. The new surface is within 0.0001 mm of the
// distances, which is measured between the places it is fitted through.
// Refused in words: distances as large as the radius the face is curved
// with on that side (within its trims), different ones where the face
// closes on itself or along a side that is one point, a face with a crease.
ShapePtr variable_offset(const std::string& feature, const Shape& body, const std::string& face,
                         const OffsetDistances& distances);

} // namespace mitcad::geometry
