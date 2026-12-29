// SPDX-License-Identifier: MIT
#pragma once

// Section curvature: a body's faces cut by planes, each cut curve with its
// curvature read off the exact surface, joined across the faces it runs
// over with how smoothly it does.
//
// At a point where the surface's normal N makes an angle with the plane, the
// cut curve's curvature is the surface's normal curvature along the curve
// over the cosine of that angle (Meusnier). It is signed by the material:
// positive where the curve bulges out of it, negative where it is hollow. A
// plane that lies in a flat face gives that face's border, with the border
// curves' own curvature, never negative.

#include <cstddef>
#include <vector>

#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "mitcad/geometry/edge_continuity.hpp"
#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry {

struct CuttingPlane {
  gp_Pnt origin;
  gp_Dir normal;
};

// Where a cut curve passes from one face to the next.
struct CutJoint {
  gp_Pnt at;
  double gap = 0.0;       // mm
  double angle = 0.0;     // between the two directions, radians
  double curvature = 0.0; // the difference of the two curvatures, 1/mm
  double share = 0.0;     // over the larger, or over 1 / the faces' extent where flatter
  // How smoothly the curve runs on: G0 (a corner), G1 or G2.
  ContinuityClass reached = ContinuityClass::G2;
};

struct CutCurve {
  std::size_t plane = 0;
  bool closed = false; // the last point is the first one again
  std::vector<gp_Pnt> points;
  // Unit, in the plane, square to the curve, out of the material.
  std::vector<gp_Vec> normals;
  std::vector<double> curvatures; // 1/mm, NaN where the surface has none
  double length = 0.0;
  // The largest curvature either way (its sign kept), refined between the
  // points, and where it is; `measured` false when no point has one.
  bool measured = false;
  double largest = 0.0;
  gp_Pnt largest_at;
  // Where the curve turns from bulging to hollow, straight stretches
  // between them passed over, and ripples that stand off their chord by
  // less than 0.0001 mm (a fitted surface's); a corner (G0) is none.
  std::vector<gp_Pnt> inflections;
  std::vector<CutJoint> joints;
};

// The cut curves of the faces (indices; every face when empty) with the
// planes, the chords within `deviation` mm of the curve. The gap, the angle
// and the curvature share of `tolerances` class the joints. The body is not
// modified.
std::vector<CutCurve> section_curvature(const Shape& body, const std::vector<int>& faces,
                                            const std::vector<CuttingPlane>& planes, double deviation,
                                            const ContinuityTolerances& tolerances = ContinuityTolerances());

} // namespace mitcad::geometry
