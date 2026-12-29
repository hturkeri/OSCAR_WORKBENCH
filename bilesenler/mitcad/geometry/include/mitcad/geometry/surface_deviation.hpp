// SPDX-License-Identifier: MIT
#pragma once

// Surface Deviation: how far the faces of one body lie from another body.
//
// From points on the measured faces the nearest point of the reference
// faces is found on the exact surfaces, inside their trims, or on their
// edges. The distance is signed by the reference face's normal out of the
// material: positive outside it. Where the nearest point lies on an edge or
// at a corner, the side is told by the sum of the normals of the faces there
// (each weighted by its angle at a corner), which is right at convex and
// concave edges alike. Where it lies on an open border and not square
// below the point, the point is past the border: it has no deviation and is
// reported apart.
//
// The points are the corners and the middles of the sides of triangles over
// the measured faces, their sides halved until none is longer than `spacing` and
// the distance at each middle is within `accuracy` of the mean of its two
// ends. So a feature narrower than `spacing` may be missed, and a value
// between the points is known within about `accuracy`; both are reported,
// and whether `max_points` ended the halving first (`complete`; the faces'
// own first triangles and their middles are always measured). The
// extremes are then refined on the surface and along the faces' edges to
// where the distance is really largest and smallest nearby.

#include <array>
#include <cstdint>
#include <optional>
#include <vector>

#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>

#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry {

struct SurfaceDeviationOptions {
  double spacing = 0.0;   // mm; 0: a fortieth of the measured faces' extent
  double accuracy = 0.005; // mm
  int max_points = 200000;
};

// The largest or the smallest signed distance: where on the measured face
// (its index in the body) and the reference's nearest point.
struct DeviationExtreme {
  double value = 0.0;
  gp_Pnt at;
  gp_Pnt nearest;
  int face = -1;
};

struct SurfaceDeviation {
  // The points with their distances, in the measured body's coordinates;
  // `past` 1 where the point is past an open border of the reference (its
  // value then the distance to the border).
  std::vector<gp_Pnt> points;
  std::vector<double> values;
  std::vector<std::uint8_t> past;
  // Triangles of the points, counter-clockwise seen from outside, face
  // after face: `face_triangles` of each measured face in the order asked.
  std::vector<std::array<std::uint32_t, 3>> triangles;
  std::vector<std::uint32_t> face_triangles;
  // Over the measured area with a deviation, weighted by area (mm^2, mm);
  // `past_area` is the area past the reference's open borders.
  double area = 0.0;
  double past_area = 0.0;
  double mean = 0.0;
  double mean_magnitude = 0.0;
  double rms = 0.0;
  std::optional<DeviationExtreme> largest;  // none when all is past a border
  std::optional<DeviationExtreme> smallest;
  double spacing = 0.0;  // the longest side allowed
  double accuracy = 0.0; // what was asked
  double resolved = 0.0; // the largest difference left at a side's middle
  bool complete = true;  // false: the points ran out first
};

// The deviation of `faces` of `body` (indices; every face when empty) from
// `reference_faces` of `reference` (every face when empty) placed by
// `placement` in the body's coordinates. Neither shape is modified. A face
// without a surface (a mesh body's) is refused in words.
SurfaceDeviation surface_deviation(const Shape& body, const std::vector<int>& faces, const Shape& reference,
                                   const std::vector<int>& reference_faces, const gp_Trsf& placement,
                                   const SurfaceDeviationOptions& options = SurfaceDeviationOptions());

} // namespace mitcad::geometry
