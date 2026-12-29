// SPDX-License-Identifier: MIT
#pragma once

// Surface modelling: Face Blend, a rolling-ball blend between two faces or
// two chains of faces that need not share an edge. None changes its
// inputs. Lengths are millimetres.

#include <optional>
#include <string>
#include <vector>

#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry {

// The side of a face the ball rolls on: the one its normal points to
// (Front), the other (Back), or the one most of the other faces lie on.
enum class BlendBallSide { Auto, Front, Back };

struct BlendFaces {
  const Shape* body = nullptr;
  // References; faces beside each other, tangent where the ball passes.
  std::vector<std::string> faces;
  BlendBallSide side = BlendBallSide::Auto;
};

// The ball's radius at a share (0 to 1) of the length of its path.
struct BlendRadius {
  double position = 0.0;
  double radius = 1.0;
};

struct FaceBlend {
  BlendFaces first;
  BlendFaces second;
  // One: constant. More: a law, by rising positions; the first and the
  // last hold on before and after them.
  std::vector<BlendRadius> radii;
  // Between two positions the radius runs softly (level at each) instead
  // of evenly.
  bool smooth = false;
  // The path is counted from its other end.
  bool reverse = false;
  // Sections are conics with this rho (0 to 1, both left out) between the
  // ball's contacts, tangent to the faces there, instead of arcs.
  std::optional<double> rho;
  // The faces are cut along the contacts; what lies beyond them, seen from
  // the blend, goes, with the faces that hang on nothing else. Only the
  // faces given are cut: another face of the body across a contact's end
  // stays whole, joined to what is left of them and not to the blend.
  bool trim = false;
  // One body of the cut bodies and the blend (with `trim`).
  bool stitch = false;
};

struct FaceBlendResult {
  // The blend alone (null when stitched).
  ShapePtr blend;
  // With `trim`: the first body cut, or all in one; the second body cut
  // where it is another one and not stitched.
  ShapePtr first;
  ShapePtr second;
};

// Faces "<feature>:blend" (more than one where the ball passes from face to
// face): the sheet the ball sweeps between its contacts while it rolls
// along both face sets. A constant ball's sections are arcs square to its
// path; with a radius law they are arcs of the law's radius in the planes
// square to the path of a ball of the mean radius, by whose length the
// positions count, tangent to both faces.
//
// The blend ends where the contacts leave the faces: its end runs from the
// one's end to the other's where they are at most three radii apart along
// the path; farther apart it ends square where the first contact leaves
// (refused with `trim`). A path that closes gives a closed blend. An even
// law from 0 to 1 goes on evenly over the little a slanted end reaches past
// them.
//
// Refused in words (placed_error): solids; no ball of the radius touches
// both face sets from the sides given; a ball that does not fit into a
// hollow of a face or cuts into the faces; a path that turns more tightly
// than the ball is round, over which the blend would pass through itself;
// faces that meet at less than 0.09 degrees; a corner between faces of one
// set under the ball; a contact that does not cut its face in two (`trim`);
// a result off its faces by 0.001 mm, out of tangency by 0.05 degree or off
// its radius by 0.1 %.
FaceBlendResult face_blend(const std::string& feature, const FaceBlend& blend);

} // namespace mitcad::geometry
