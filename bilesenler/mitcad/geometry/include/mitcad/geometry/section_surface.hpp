// SPDX-License-Identifier: MIT
#pragma once

// Surface modelling: Section Surface, a surface whose sections square to a
// spine are lines, arcs, conics or cubics between guide curves. Lengths are
// millimetres.

#include <optional>
#include <string>

#include "mitcad/geometry/shape.hpp"
#include "mitcad/geometry/surface_fills.hpp"

namespace mitcad::geometry {

enum class SectionShape { Line, Arc, Conic, Cubic };

struct SectionSpec {
  std::string feature;
  SectionShape shape = SectionShape::Line;
  // Chains of sketch curves or of a body's edges (BoundaryCurve's plane
  // and continuity are not used). The sections run from `start` to `end`.
  BoundaryCurve spine;
  BoundaryCurve start;
  BoundaryCurve end;
  // An arc: through a third guide, or with a radius, the shorter arc,
  // `flip` the one bulging to the other side.
  std::optional<BoundaryCurve> middle;
  std::optional<double> radius;
  bool flip = false;
  // A conic: two of its apex (where the tangents at its ends meet), a
  // shoulder guide and rho (0 to 1, less than a half an ellipse, a half a
  // parabola, more a hyperbola). With an apex it runs through the shoulder
  // anywhere between its ends; with rho the shoulder is its point farthest
  // from the line between them.
  std::optional<BoundaryCurve> apex;
  std::optional<BoundaryCurve> shoulder;
  std::optional<double> rho;
};

// A new surface body: at each point of the spine the plane square to it
// cuts the guides, and the section there runs through those points. A
// cubic leaves its two guides, chains of edges with a face beside them,
// tangent to those faces, each end pulled by the distance between the
// guides. The guides may run on past the spine's ends. The surface's faces
// are "<feature>:section", split ("#k") where the spine's curvature jumps
// or a guide has a corner. The surface is within 0.0001 mm of the sections,
// measured between the places it is fitted through.
//
// Refused in words: a guide that does not cross every plane, runs along
// one or meets the other guide; a spine with a corner; sections that cross
// each other (a guide farther from the spine, on its inside, than the
// spine's radius); three guides in one line past the chord, a radius less
// than half the distance between the guides, an apex in line with them, a
// shoulder outside the triangle of the ends and the apex.
ShapePtr section_surface(const SectionSpec& spec);

} // namespace mitcad::geometry
