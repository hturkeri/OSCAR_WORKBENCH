// SPDX-License-Identifier: MIT
#pragma once

// Surface modelling: Edit Surface (a face's control points moved), Rebuild
// Surface (a face refitted with chosen degrees and patch counts) and the
// control net both work on. None changes its inputs. Lengths are
// millimetres.
//
// The net of a face: a B-spline or Bezier surface's own, over the whole
// surface where the face is trimmed inside it, cut to the face where the
// face is bounded by the surface's parameter lines alone. Any other
// surface is turned into a B-spline over the face's parameter range:
// exactly, with weights, for cylinders, cones, spheres, tori, revolved and
// extruded surfaces; within 0.0005 mm for the rest (offsets). A direction
// in which the face closes on itself is periodic: its net has no first and
// last row there, and the seam's control points move as one.

#include <array>
#include <optional>
#include <string>
#include <vector>

#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry {

// What a side of a face keeps: nothing, its border curve (G0), also its
// tangent planes (G1), also its curvature across (G2).
enum class BorderHold { Free, G0, G1, G2 };

// A net's sides, as indices of the arrays below: the row at the least u,
// at the greatest u, at the least v, at the greatest v.
enum NetSide { kUStart = 0, kUEnd = 1, kVStart = 2, kVEnd = 3 };
using BorderHolds = std::array<BorderHold, 4>;

// The degrees (1 to kMostDegree) and patch counts (1 to kMostSpans) of a
// rebuilt net each way; 0 keeps the net's own.
struct NetFit {
  int u_degree = 0;
  int v_degree = 0;
  int u_spans = 0;
  int v_spans = 0;
};
inline constexpr int kMostDegree = 9;
inline constexpr int kMostSpans = 100;

// Control points moved by `offset`: one (u and v, from 0), or a whole row
// (only u: the points of every v; only v: of every u); -1 for none. With a
// `radius` the points within it of the moved ones follow, less the farther
// they are (on the net before any move): smoothly, or in proportion.
struct PoleMove {
  int u = -1;
  int v = -1;
  gp_Vec offset;
  double radius = 0.0;
  bool linear = false;
};

struct SurfaceEdit {
  std::optional<NetFit> rebuild; // the net the moves are made on is rebuilt first, borders kept
  int u_count = 0;               // the net the moves were made on
  int v_count = 0;
  int u_degree = 0; // of that net; 0: not known, not compared
  int v_degree = 0;
  int u_spans = 0;
  int v_spans = 0;
  std::vector<PoleMove> moves;
  // At the sides the face has an edge at, the rows of control points that
  // stay: one (G0), two (G1), three (G2).
  BorderHolds locks{};
  // The control points that shape the face along its trims inside the net
  // stay: these edges, their tangents and curvature.
  bool lock_trims = false;
};

// A face's net. The arrays of points run through v for each u:
// poles[u * v_count + v].
struct SurfacePoles {
  int u_degree = 0;
  int v_degree = 0;
  int u_count = 0;
  int v_count = 0;
  bool u_closed = false;
  bool v_closed = false;
  bool rational = false;
  bool trimmed = false; // the face is not bounded by its surface's parameter range alone
  std::vector<double> u_knots;
  std::vector<double> v_knots;
  std::vector<int> u_multiplicities;
  std::vector<int> v_multiplicities;
  std::vector<gp_Pnt> poles; // before the moves
  std::vector<gp_Pnt> moved; // after them
  std::vector<double> weights;
  std::vector<bool> locked;
  double deviation = 0.0; // of the net before the moves from the face
};

// The net of the body's face `face` (its only face when empty) with the
// edit's rebuild, locks and moves. The edit's counts are checked only when
// it has moves (0: not checked).
SurfacePoles surface_poles(const Shape& body, const std::string& face, const SurfaceEdit& edit);

// The surface body with the control points of its face moved. The face
// keeps its name and its trims (the same curves in its parameters), its
// weights stay. Refused in words: a net of another size, degree or patch
// count than the moves were made on, a move of a locked control point, a
// lock at a side the face is trimmed off, moves that would take an edge
// more than 0.001 mm off the face joined to it there (however many features
// add to it), and a face left without area, folded onto itself or turned
// over flat, or not valid.
ShapePtr edit_surface(const Shape& body, const std::string& face, const SurfaceEdit& edit);

struct RefittedSurface {
  ShapePtr body;
  double deviation = 0.0; // the largest distance of the rebuilt face, and of its edges, from the face's
  bool exact = false;     // only degrees raised and patches split: the same surface (within `deviation`
                          // where the face's own had to be turned into a net)
  int u_count = 0;
  int v_count = 0;
};

// The surface body with its face refitted by least squares with the
// degrees and patches of `fit` (the same surface where these only raise
// degrees or split the patches of a smooth net without weights), `borders`
// kept at every edge of the face, its trims too. A closed direction stays
// closed. Refused in words, with the deviation reached: a
// face farther than `tolerance` from the face as it was (when given),
// borders that miss what they are to keep, and an edge that would come off
// the face joined to it there.
RefittedSurface refit_surface(const Shape& body, const std::string& face, const NetFit& fit, BorderHold borders,
                               std::optional<double> tolerance);

} // namespace mitcad::geometry
