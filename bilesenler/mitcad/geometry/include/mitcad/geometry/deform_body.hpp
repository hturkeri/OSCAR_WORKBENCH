// SPDX-License-Identifier: MIT
#pragma once

// Surface modelling: Deform Body, a surface or solid body carried through
// a deformation of space (points pulled, a bend, a twist, a taper or a
// stretch along an axis), face by face. Lengths are millimetres, angles
// radians.

#include <array>
#include <optional>
#include <vector>

#include <gp_Ax1.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry {

// How the offset of a pulled point fades over its radius (all level at the
// point and gone at the radius, curvature continuous).
enum class PullFalloff {
  Smooth, // evenly: half of it at half the radius
  Round,  // wide: most of it kept until near the radius
  Sharp,  // narrow: gone soon beside the point
};

struct PulledPoint {
  gp_Pnt point;
  gp_Vec offset;
  double radius = 1.0;
  PullFalloff falloff = PullFalloff::Smooth;
};

// A box along the axes of the body's coordinates in which nothing moves;
// the deformation sets in over `transition` round it.
struct KeptBox {
  gp_Pnt low;
  gp_Pnt high;
  double transition = 1.0;
};

struct Deformation {
  enum class Kind { Pull, Bend, Twist, Taper, Stretch };
  Kind kind = Kind::Pull;
  std::vector<PulledPoint> pulls; // (Pull)

  // The others: along the axis, over `range` (positions from the axis'
  // point, the first the smaller; the body's extent when empty). What lies
  // before the range stays, what lies behind it moves as its end does.
  gp_Ax1 axis;
  std::optional<std::array<double, 2>> range;
  // The direction the bend turns toward (its part square to the axis).
  std::optional<gp_Dir> toward;
  // Bend and Twist: the whole angle. Taper: the size across the axis at
  // the range's end over that at its start. Stretch: the range's length
  // after over before.
  double amount = 0.0;
  // The amount set in and out softly over the range instead of evenly.
  bool smooth = false;

  std::vector<KeptBox> kept;
};

// How far a deformed face or edge may lie from the exact image (mm).
inline constexpr double kDeformTolerance = 1.0e-3;

// The body deformed: each face the image of itself, joined to the same
// neighbours, with its names. An even bend keeps the lengths on the plane
// through the axis square to `toward` and turns it onto a cylinder of the
// radius length / angle; a twist keeps the volume. Faces that only move
// keep their surface, plane faces whose image is plane stay planes; the
// others become B-splines within kDeformTolerance (most far closer; the
// largest deviation is in the infos where it exceeds 0.0001 mm).
//
// Refused in words (placed_error): a deformation that folds space over
// inside the body (a pull with the smooth falloff does past an offset of its
// radius / 1.875); parts of the body that lay apart and pass through each
// other, as the straight ends beside a bend of 270 degrees (where the body
// has too many triangles to tell, a note says so); an even twist, taper or stretch whose range starts or
// ends inside the body (it would crease the faces there); an image that
// cannot be followed within the tolerance; a result that is not valid.
ShapePtr deform_body(const Shape& body, const Deformation& deformation);

} // namespace mitcad::geometry
