// SPDX-License-Identifier: MIT
#pragma once

// Surface modelling (mitcad#455): Blend Surface, Boundary Surface, Match
// Surface and Fair Surface. None changes its inputs. Lengths are
// millimetres.

#include <array>
#include <optional>
#include <string>
#include <vector>

#include <gp_Pln.hxx>
#include <gp_Pnt.hxx>

#include "mitcad/geometry/path_sweep.hpp"
#include "mitcad/geometry/shape.hpp"
#include "mitcad/geometry/surface_offsets.hpp"
#include "mitcad/geometry/surfaces.hpp"

namespace mitcad::geometry {

// Edges of a body that join into one chain: references and free edges of
// openings; `face` the face beside the chain where an edge lies between
// two faces (empty: each edge's one face).
struct EdgeChain {
  const Shape* body = nullptr;
  std::vector<std::string> edges;
  std::vector<OpeningEdges> openings;
  std::string face;
};

// One end of a blend: its chain, how much of the face beside the chain the
// blend repeats (G0 through the edges, G1 tangent, G2 also curved as the
// face, G3 its curvature also changing across the edge as the face's) and how full it leaves (0 the plain bridge; > -1).
struct BlendEnd {
  EdgeChain chain;
  Continuity continuity = Continuity::G1;
  double bulge = 0.0;
};

// A new surface body of one face "<feature>:blend" bridging the two
// chains (open or both closed), each end meeting its face as asked. The
// blend is cubic across (quintic with a G2 end, of degree seven with a G3
// end, which is measured before it is returned and refused in words where
// it misses) and fitted through points along the chains. Two open chains meet at the nearer corners (the sum of
// the distances between their paired ends the smaller); `reverse_pairing`
// meets the other corners instead (mitcad#3464). A closed pair keeps its
// seam matching either way.
ShapePtr blend_surface(const std::string& feature, const BlendEnd& from, const BlendEnd& to,
                       bool reverse_pairing = false);

// A curve of a boundary surface: a chain of sketch curves (in order, end
// to end) on `plane`, a chain of a body's edges, or a point.
struct BoundaryCurve {
  enum class Kind { Curves, Edges, Point };
  Kind kind = Kind::Curves;
  Path curves;
  gp_Pln plane;
  EdgeChain edges;
  gp_Pnt point;
  // How the surface meets the face beside the edges (the plane along sketch
  // curves): a boundary of a loop, or the first or the last curve of
  // either way of a network with crossing curves.
  Continuity continuity = Continuity::G0;
};

// A new surface body of one face "<feature>:boundary" filling the closed
// loop of boundaries (in order), meeting each as its continuity asks. The
// face's edges are the boundaries' curves; chains of sketch curves whose
// ends lie within 1e-6 of the largest coordinate of those ends (at least
// 1e-6 mm, as the model joins them) share a corner (mitcad#2220).
//
// The face also runs through the `guides` (mitcad#2526): sketch curves
// inside the loop (each curve of a guide's `curves` a guide of its own;
// they need not join each other or the loop), which neither bound nor
// split it, so its edges are the loop's alone. With guides, the face must
// lie within kGuideTolerance of every guide and of the loop's curves;
// refused in words otherwise (placed_error: the guide that the face
// misses and its gap in the detail, the guide and the farthest point
// painted), and a guide that is not
// sketch curves is refused.
inline constexpr double kGuideTolerance = 1.0e-2;
ShapePtr boundary_fill(const std::string& feature, const std::vector<BoundaryCurve>& loop,
                       const std::vector<BoundaryCurve>& guides = {});

// A new surface body of one face "<feature>:boundary" through a network:
// lofted through the curves `u` in order (the first or the last may be a
// point) when `v` is empty, else a Coons (two by two) or Gordon surface
// through every curve of `u` and of `v`, which must cross each other
// within 1e-3 mm. With `v`, each open curve is first cut back to its first
// and last crossing (curves may run on past the outer crossing curves,
// mitcad#2333). Refused in words (placed_error): a curve one way that does
// not meet a crossing curve (each such pair, its gap and nearest points in
// the detail, both curves painted by points along them), or curves that
// cross but no surface runs through (the fit's report in the detail, the
// crossings painted).
//
// The first and the last curve of `u` and of `v` (with both) may have a
// continuity: G1 or G2 to the faces beside a chain of edges, G1 to a
// sketch's plane. Every curve of the network still lies on the face, so
// each crossing curve must itself leave such a border in the tangent plane
// of the face beside it (G2: with its curvature); refused in words
// otherwise, and where the finished face, measured along the border, is
// more than 0.001 mm, 0.05 degree or (G2) 1 % of the normal curvature off
// (1e-4 / its size where flat).
ShapePtr boundary_network(const std::string& feature, const std::vector<BoundaryCurve>& u,
                          const std::vector<BoundaryCurve>& v);

// Which part of the face Match Surface moves (every field empty: the side
// of the face nearest the target's chain, the whole of it).
struct MatchEdges {
  // Edges of the face that join into one chain, open or closed: references
  // and free edges of openings.
  std::vector<std::string> edges;
  std::vector<OpeningEdges> openings;
  // The part of an open chain that is matched, from and to a share of its
  // length (0 to 1, the first the smaller), counted along the face's
  // boundary with the face on the left seen against its normal. Beyond it
  // the face returns to where it was over at most a quarter of the chain.
  std::optional<std::array<double, 2>> range;
  // The part of the target's chain that part meets, counted the same way
  // along (the ends that lie nearer each other are paired); `range` when
  // empty.
  std::optional<std::array<double, 2>> target_range;
  // Where a whole untrimmed side cannot be met as asked (or the body's
  // faces come apart by it), false refuses in words; true, for designs that
  // were built before it was measured, keeps what is made of it, with a note
  // (Shape::notes) that says what is not met.
  bool keep_unmet = false;

  bool whole() const { return edges.empty() && openings.empty() && !range && !target_range; }
};

// The surface body with its face `face` (its only face when empty)
// rebuilt: a chain of its edges moved onto the target's chain and meeting
// the target's face beside it with `continuity`. The face keeps its name;
// the body's faces are sewn again.
//
// A face bounded by its surface's parameter range alone whose nearest side
// meets an open chain up to G2 is rebuilt across to the opposite side,
// which is kept, where that surface measures within the limits and the body
// stays joined. Every other request (a trimmed face, chosen edges, a
// closed chain, a range, G3), and such a face where it does not, bends the
// face's surface by the smoothest field that meets the target and trims it
// by the same curves in its parameters: holes and the trims beside the chain keep their place in the
// parameters and ride along; the edges shared with other faces and the
// outer edges that do not touch the chain stay where they are. The result
// is measured against the target and the edges kept before it is returned;
// a request that cannot be met is refused in words (placed_error, the
// values measured in the detail).
ShapePtr match_surface(const Shape& body, const std::string& face, const EdgeChain& target,
                       Continuity continuity, const MatchEdges& edges = {});

// How Fair Surface moves a B-spline face's control points.
struct Fairing {
  double strength = 1.0; // the share of a full step per iteration, (0, 1]
  int iterations = 1;
  bool keep_edges = true; // also hold the row next to the boundary
  double tolerance = 0.1; // the farthest a control point moves
};

// The body with its B-spline faces among `faces` (references; every face
// when empty) faired: inner control points moved towards a net of less
// bending, boundary rows kept, until the iterations are done or an
// untrimmed face's surface only bends more by them. On a trimmed face
// every control point that shapes the surface along an edge is held, so the face keeps its edges
// and its tangents there exactly, and the net is refined where too few are
// left to move; refused in words when none is. Faces of other surface
// types stay as they are; the faces keep their names.
ShapePtr fair_surface(const Shape& body, const std::vector<std::string>& faces, const Fairing& fairing);

} // namespace mitcad::geometry
