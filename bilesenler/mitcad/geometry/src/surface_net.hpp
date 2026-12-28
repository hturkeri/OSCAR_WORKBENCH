// SPDX-License-Identifier: MIT
#pragma once

// The control net of a face (surface_poles.hpp): the B-spline surface under
// it, how the face's parameters map onto it, and its refits. Internal to
// the geometry library.

#include <vector>

#include <Geom_BSplineSurface.hxx>
#include <Geom_Surface.hxx>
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
};

struct FaceNet {
  occ::handle<Geom_Surface> source;     // the face's surface where the body is
  occ::handle<Geom_BSplineSurface> net; // the same as a B-spline surface
  ParameterMap map;                     // from the source's parameters to the net's
  double u1 = 0.0, u2 = 0.0, v1 = 0.0, v2 = 0.0; // the net's range in the source's parameters
  bool natural = false;                 // the face is bounded by that range alone
  double conversion = 0.0;              // the net's largest distance from the source
};

FaceNet face_net(const TopoDS_Face& face);

// The net rebuilt: `net` is the new one, its parameters the source's where
// it is fitted (`exact` false) and the net's where it is the same surface.
struct Refit {
  FaceNet face;
  bool exact = false;
};

// Fits with each side at least as `holds` asks where the net's own
// parameters allow; throws in words where they do not. A side collapsed to
// a point stays one.
Refit refit(const FaceNet& face, const NetFit& fit, const BorderHolds& holds);

// The largest distance of the face on `net` (its parameters mapped by its
// map) from the surface it came from, over the face alone, and of its edges
// from where they were.
double largest_deviation(const TopoDS_Face& face, const FaceNet& net);

// Which sides are collapsed to a point (never in a closed direction).
std::array<bool, 4> collapsed_sides(const Geom_BSplineSurface& net);

} // namespace mitcad::geometry::detail
