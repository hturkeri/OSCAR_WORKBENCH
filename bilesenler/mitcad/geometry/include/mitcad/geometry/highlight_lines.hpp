// SPDX-License-Identifier: MIT
#pragma once

// Highlight lines: a row of parallel light lines over a body's faces, each
// with the points of the faces whose normal line meets it. Where N is the
// normal at the point Q, B the light line's direction and A a point of it,
// that is (B x N) . (A - Q) = 0; the distance between the two lines is
// |(B x N) . (A - Q)| / |B x N|, and the points where it is at most half a
// width make a highlight band. The whole normal line counts, both ways, so
// a face turned away from the lights has highlight lines too. They do not
// depend on the view: a highlight line breaks where faces meet at an angle,
// kinks where they are only tangent and runs on smoothly where they are
// curvature continuous.

#include <array>
#include <cstdint>
#include <vector>

#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry {

// The light lines: `count` of them along `along`, `spacing` apart along
// `across` (square to `along`), their middle at `center`.
struct LightRow {
  gp_Pnt center;
  gp_Dir along{0.0, 1.0, 0.0};
  gp_Dir across{1.0, 0.0, 0.0};
  int count = 1;
  double spacing = 1.0;

  // A point of line i, 0 to count - 1.
  gp_Pnt at(int i) const { return center.Translated(gp_Vec(across) * (spacing * (i - 0.5 * (count - 1)))); }
};

// One piece of a light line's highlight on one face.
struct HighlightCurve {
  int line = 0;
  std::size_t face = 0; // the place in the list of faces asked
  bool closed = false;  // the last point is the first one again
  // Points on the surface where the normal line meets the light line, the
  // chords between them within the deviation asked, and the normals out of
  // the material there.
  std::vector<gp_Pnt> points;
  std::vector<gp_Vec> normals;
};

struct HighlightLines {
  std::vector<HighlightCurve> curves;
  // The faces' triangles, fine enough that the distance to a light line
  // runs evenly over each, for drawing the bands: vertices with their unit
  // normals, triangles counter-clockwise seen from outside, face by face.
  std::vector<gp_Pnt> vertices;
  std::vector<gp_Vec> normals;
  std::vector<std::array<std::uint32_t, 3>> triangles;
  std::vector<std::uint32_t> face_triangles;
};

// The highlight lines of the row on the faces (indices; every face when
// empty), within `deviation` mm. The body is not modified. A loop of a
// highlight line smaller than the triangles it is searched on may be missed.
HighlightLines highlight_lines(const Shape& body, const std::vector<int>& faces, const LightRow& row,
                               double deviation);

} // namespace mitcad::geometry
