// SPDX-License-Identifier: MIT
#pragma once

// The control net of a face (surface_poles.hpp): the B-spline surface under
// it, how the face's parameters map onto it, and its refits. Internal to
// the geometry library.

#include <functional>
#include <vector>

#include <Geom2d_Curve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_Surface.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <gp_Pnt2d.hxx>

#include "mitcad/geometry/surface_poles.hpp"

namespace mitcad::geometry::detail {

// The parameters of a surface as those of the B-spline surface it was
// turned into. The rational quadratic arcs of a circle run through their
// angles unevenly: there an angle maps to the parameter of its point.
struct ParameterMap {
  bool u_angular = false;
  bool v_angular = false;
  bool u_periodic = false;
  bool v_periodic = false;
  std::vector<double> u_knots;
  std::vector<double> v_knots;

  bool identity() const { return !u_angular && !v_angular; }
  gp_Pnt2d operator()(const gp_Pnt2d& uv) const;
  // One of the net's parameters as the source's.
  double back(double t, bool u) const;
};

struct FaceNet {
  occ::handle<Geom_Surface> source;     // the face's surface where the body is
  occ::handle<Geom_BSplineSurface> net; // the same as a B-spline surface
  ParameterMap map;                     // from the source's parameters to the net's
  double u1 = 0.0, u2 = 0.0, v1 = 0.0, v2 = 0.0; // the net's range in the source's parameters
  bool natural = false;                 // the face is bounded by that range alone
  double conversion = 0.0;              // the net's largest distance from the source
  std::vector<double> u_own;            // the knots of the face's own net, a refit's too, in the
  std::vector<double> v_own;            // source's parameters
};

FaceNet face_net(const TopoDS_Face& face);

// An edge of a face (its seams and collapsed ones left out) and its curve
// in the source's parameters.
struct FaceEdge {
  TopoDS_Edge edge; // as in the forward face
  occ::handle<Geom2d_Curve> curve;
  double first = 0.0;
  double last = 0.0;
  bool ring = false; // ends where it starts
  int side = -1;     // the NetSide it lies on; -1: a trim inside the net
};

std::vector<FaceEdge> face_edges(const TopoDS_Face& face, const FaceNet& net);

// Where surfaces may change their course, in the source's parameters: the
// knots of the face's own net and those of `net` (its parameters mapped by
// the face's map).
std::vector<double> joint_knots(const FaceNet& face, const Geom_BSplineSurface& net, bool u);
// Those between `from` and `to`, with these two.
std::vector<double> joint_knots(const FaceNet& face, const Geom_BSplineSurface& net, bool u, double from, double to);

// The places from `first` to `last`, both included, where the curve has a
// corner or crosses one of the knots (repeated by the period, 0: none).
std::vector<double> breaks_along(const occ::handle<Geom2d_Curve>& curve, double first, double last,
                                 const std::vector<double>& u_knots, double u_period,
                                 const std::vector<double>& v_knots, double v_period);
// The same for the face's own net and `net`.
std::vector<double> breaks_along(const occ::handle<Geom2d_Curve>& curve, double first, double last,
                                 const FaceNet& face, const Geom_BSplineSurface& net);

// The largest value between the first and the last break: every piece
// between two is sampled, `least` places in all, and the peaks climbed.
double largest_along(const std::vector<double>& breaks, int least, const std::function<double(double)>& value);

// `each` or more places inside each piece between neighbouring knots, so
// many that there are `least` in all.
std::vector<double> stations_inside(const std::vector<double>& knots, int each, int least);

// The control points (u * v count + v) of the face's net that shape it
// along its trims inside the net.
std::vector<bool> shaping_trims(const FaceNet& face, const std::vector<FaceEdge>& edges);

// The net rebuilt: `net` is the new one, its parameters the source's where
// it is fitted (`exact` false) and the net's where it is the same surface.
struct Refit {
  FaceNet face;
  bool exact = false;
};

// Fits with the edges at each side at least as `holds` asks and the trims
// inside as `trims` does; throws in words where an edge of the face misses
// that. A side without an edge of the face is not held. A side collapsed
// to a point stays one.
Refit refit(const TopoDS_Face& of, const FaceNet& face, const NetFit& fit, const BorderHolds& holds,
            BorderHold trims);

// The largest distance between the face on `net`, a refit, and the surface
// it came from, measured both ways over the face alone, and between its
// edges and where they were.
double largest_deviation(const TopoDS_Face& face, const FaceNet& net);

// Which sides are collapsed to a point (never in a closed direction).
std::array<bool, 4> collapsed_sides(const Geom_BSplineSurface& net);

} // namespace mitcad::geometry::detail
