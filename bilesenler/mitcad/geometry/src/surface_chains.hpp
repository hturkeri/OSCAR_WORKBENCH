// SPDX-License-Identifier: MIT
#pragma once

// What the parts of Blend, Match and Fair Surface share: the chain of a
// body's edges with the face beside each (surface_fills.cpp), its curve by
// length, a face put on another surface under the same trims
// (surface_chains.cpp).

#include <algorithm>
#include <array>
#include <cmath>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Curve2d.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <Geom_Surface.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "mitcad/geometry/surface_fills.hpp"
#include "surface_contact.hpp"

namespace mitcad::geometry::detail {

// The edges of a chain joined in order, of a working copy of its body, and
// the index of the face beside each (-1 where none is known).
struct JoinedChain {
  ShapePtr body;
  TopoDS_Wire wire;
  std::map<int, int> face_of;
};
JoinedChain joined_chain(const EdgeChain& input, bool faces_needed, const char* what);

// Lengths along a curve given by its speed over a range of its parameter.
class ArcLength {
public:
  ArcLength() = default;
  ArcLength(const std::function<double(double)>& speed, double first, double last);
  double length() const { return m_lengths.empty() ? 0.0 : m_lengths.back(); }
  // The parameter at this length from the first.
  double parameter(double length) const;

private:
  double m_first = 0.0;
  double m_last = 0.0;
  std::vector<double> m_lengths; // at equal steps of the parameter
  std::vector<double> m_speeds;
};

// A place of a chain: its edge and the parameter there.
struct ChainPlace {
  std::size_t piece = 0;
  double at = 0.0;
};

// A chain's point and what the face beside it says there: `out` (unit)
// continues the face across the chain.
struct ChainStation {
  gp_Pnt point;
  gp_Vec out;
  SurfacePoint face;
};

// The least turn between two edges of a chain that is a corner (radians).
inline constexpr double kCorner = 3.0 * 3.14159265358979323846 / 180.0;

// A chain of edges by the share of its length.
class ChainCurve {
public:
  explicit ChainCurve(JoinedChain chain);

  double length() const { return m_length; }
  bool closed() const { return m_closed; }
  // The shares where one edge ends and the next starts.
  const std::vector<double>& joints() const { return m_joints; }
  // The shares where the chain turns by more than kCorner between two edges
  // (0 where a closed one does so at its start).
  std::vector<double> corners() const;
  // The shares inside the edges where one's curve is not C3.
  std::vector<double> knots() const;
  // Where the rate at which the face's curvature across the chain changes
  // jumps: at the knots of the face that the chain crosses, and between two
  // faces beside it.
  struct RateJump {
    double share = 0.0;
    double step = 0.0; // the rate after it less the one before
    gp_Vec normal;     // the face's there, for the step's sign
  };
  // The jumps larger than a part of what G3 allows for a design of the size.
  std::vector<RateJump> rate_jumps(double size) const;
  ChainPlace place(double share) const;
  gp_Pnt point(const ChainPlace& place) const;
  // With the face's derivatives up to `order` (1 to 3); throws where the
  // face has no normal.
  ChainStation station(const ChainPlace& place, int order) const;
  // The place of the chain nearest the point, near `guess`.
  ChainPlace nearest(const gp_Pnt& point, const ChainPlace& guess) const;

private:
  struct Piece {
    TopoDS_Edge edge;
    TopoDS_Face face;
    std::shared_ptr<BRepAdaptor_Curve> curve;
    std::shared_ptr<BRepAdaptor_Curve2d> on_face;
    std::shared_ptr<BRepAdaptor_Surface> surface;
    bool reversed = false;
    ArcLength lengths;
    double start = 0.0;
  };
  JoinedChain m_chain;
  std::vector<Piece> m_pieces;
  std::vector<double> m_joints;
  double m_length = 0.0;
  bool m_closed = false;
};

// A measured value for an error's detail, in four digits.
std::string short_number(double value);

// How closely two faces meet at a border, against what each continuity
// allows: 1 is the most allowed.
struct BorderMiss {
  double gap = 0.0;       // mm
  double angle = 0.0;     // radians
  double curvature = 0.0; // 1/mm
  double rate = 0.0;      // 1/mm^2
  double share = 0.0;     // the worst of all as a share of what is allowed
  gp_Pnt at;
  std::string worst; // "gap", "angle", "curvature" or "rate"

  void include(const BorderMiss& other);
  // The measured values for agents.
  std::string text(Continuity continuity) const;
};
inline constexpr double kBorderGap = 1.0e-3;
// The most two curvature rates may differ, for a design of the size.
inline double rate_allowed(double a, double b, double size) {
  return std::max(0.05 * std::max(std::abs(a), std::abs(b)), 1.0e-3 / (size * size));
}
inline constexpr double kBorderAngle = 0.05 * 3.14159265358979323846 / 180.0;
// Compares a face's point (derivatives as the continuity needs) with the
// chain's station nearest it; `size` is the design's, for faces nearly
// flat. With `rates`, the least and the most of the border's rate close by
// (it may jump across a knot), the rate is compared with what lies between.
BorderMiss border_miss(const SurfacePoint& face, const ChainStation& border, Continuity continuity, double size,
                       const std::array<double, 2>* rates = nullptr);

// The face on another surface, its trims the same curves in the
// parameters: new edges and vertices on that surface, the face's own
// orientation. Throws when it is no valid face.
TopoDS_Face retrimmed(const TopoDS_Face& face, const occ::handle<Geom_Surface>& surface, const char* what);

// Match Surface on trimmed faces, chosen edges, closed chains, parts of a
// chain and G3 (surface_trimmed_match.cpp): the face `f` of the body on its
// new surface.
TopoDS_Face matched_trimmed_face(const Shape& body, int f, const EdgeChain& target, Continuity continuity,
                                 const MatchEdges& edges, std::string& told);

// How closely a face made on parameters 0 to 1 both ways, its side v = 0 on
// the target's open chain, meets the target there; `size` is the design's.
BorderMiss matched_side_miss(const TopoDS_Face& face, const EdgeChain& target, Continuity continuity, double size);

// Fair Surface on a trimmed B-spline face (surface_trimmed_fair.cpp).
TopoDS_Face faired_trimmed_face(const Shape& body, int f, const Fairing& fairing);

// Blend Surface with a G3 end (surface_blend_g3.cpp).
TopoDS_Face blended_g3_face(const BlendEnd& from, const BlendEnd& to, bool reverse_pairing);

} // namespace mitcad::geometry::detail
