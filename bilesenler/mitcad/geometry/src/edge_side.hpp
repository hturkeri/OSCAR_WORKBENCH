// SPDX-License-Identifier: MIT
#pragma once

// The faces beside a chain of a body's edges, as surfaces that continue
// them read them: at a point of the chain the face's normal, the direction
// that continues the face across the chain and its second derivatives; and
// how well a surface made against such a chain meets it. Networks with
// continuous borders and lofts that leave a chain of edges tangent or
// curved as the faces beside it use both. Internal to the geometry library.

#include <map>
#include <string>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Standard_Handle.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Pln.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry::detail {

// The face beside each of the body's `edges`: `face` where it is given (it
// must be beside every edge), else the edge's one face. An edge between two
// faces without `face` is refused in words when `needed`, else its face is
// -1. `what` begins the messages.
std::map<int, int> faces_beside(const Shape& body, const std::vector<int>& edges, const std::string& face,
                                bool needed, const char* what);

class EdgeSide {
public:
  // The face at a point of the chain.
  struct Local {
    gp_Pnt point;      // the chain's nearest point
    double gap = 0.0;  // how far it is
    gp_Vec normal;     // the face's, its orientation applied (unit)
    bool has_out = false; // false beside a sketch's plane, which has no side
    gp_Vec out;        // continues the face across the edge (unit, square to it)
    gp_Vec su, sv, suu, suv, svv;
  };

  // The side of curves on a plane (a planar sketch's): the plane itself.
  static EdgeSide of_plane(const gp_Pln& plane);

  void add(const TopoDS_Edge& edge, const TopoDS_Face& face);

  bool empty() const { return !m_on_plane && m_pieces.empty(); }
  std::size_t size() const { return m_pieces.size(); }

  Local at(const gp_Pnt& p) const;

  // Points of edge `i`, at `count` equal steps' middles of its parameter.
  std::vector<gp_Pnt> along(std::size_t i, int count) const;

  // Only the edges that run along the curve (one edge of a section, or a
  // joined run of them), all of them where none is found.
  EdgeSide beside(const occ::handle<Geom_BSplineCurve>& curve) const;

  // The normal component of the second derivative of a curve on the face
  // whose first derivative is `d` (taken in the tangent plane).
  static double bending(const Local& local, const gp_Vec& d);

private:
  struct Piece {
    BRepAdaptor_Curve curve;
    BRepAdaptor_Surface surface;
    occ::handle<Geom2d_Curve> pcurve;
    bool edge_reversed = false; // in the face, the face's orientation applied
    bool face_reversed = false;
    bool closed = false; // its two ends are one point
    std::vector<std::pair<double, gp_Pnt>> samples;
  };
  // The parameter of the piece's point nearest to p, and its distance.
  static std::pair<double, double> nearest(const Piece& piece, const gp_Pnt& p);
  // The same between the neighbours of a sample.
  static std::pair<double, double> nearest_from(const Piece& piece, const gp_Pnt& p, std::size_t sample);
  static Local local_at(const Piece& piece, double t);

  std::vector<Piece> m_pieces;
  bool m_on_plane = false;
  gp_Pln m_plane;
};

// How a surface meets the faces beside a chain, the worst over the points
// measured. The limits are docs' for every continuous border: the edge
// within 0.001 mm, the normals within 0.05 degree, the normal curvature
// across it within 1 % of the larger one or, where flat, 1e-4 / size.
struct BorderFit {
  double gap = 0.0;
  double angle = 0.0; // radians
  double bend = 0.0;  // the curvature difference over what is allowed there
  gp_Pnt gap_at, angle_at, bend_at;
  double bend_made = 0.0, bend_face = 0.0; // the curvatures at bend_at

  // The surface's derivatives at its point `p` against the face there.
  void add(const EdgeSide::Local& face, const gp_Pnt& p, const gp_Vec& su, const gp_Vec& sv, const gp_Vec& suu,
           const gp_Vec& suv, const gp_Vec& svv, double size);

  static double max_gap();
  static double max_angle();
  // Whether it is within the limits (the curvature only with `curved`).
  bool good(bool curved) const;
  // What is out of them, for agents: "the normals differ by 0.3 degrees at
  // (1, 2, 3)".
  std::string words(bool curved) const;
  gp_Pnt worst_at(bool curved) const;
};

// The faces of `made` against the chain, at points along each of its edges
// (each measured on the nearest face of `made`).
BorderFit measure_border(const TopoDS_Shape& made, const EdgeSide& side);

// The diagonal of the shape's box.
double size_of(const TopoDS_Shape& shape);

} // namespace mitcad::geometry::detail
