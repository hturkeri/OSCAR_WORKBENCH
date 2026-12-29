// SPDX-License-Identifier: MIT
#pragma once

// The nearest point of a set of faces to a point, with the side of the
// faces the point lies on. Defined in nearest_on_faces.cpp.

#include <memory>
#include <vector>

#include <TopLoc_Location.hxx>
#include <gp_Pnt.hxx>

#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry::detail {

struct Nearest {
  gp_Pnt point;
  // Signed by the side: positive where the point lies on the side the
  // faces' normals point to.
  double distance = 0.0;
  // The nearest point is on an open border and the point does not lie
  // square over it: past the border.
  bool past = false;
};

// The faces of a shape searched for the nearest point again and again. The
// nearest point is on an edge or where the way to it is square to a face,
// inside its trims. Edges and faces lie in a tree of boxes each, true ones:
// a part is passed over only where its box lies farther than the nearest
// point found. A line, an arc and a face of a plane, cylinder, cone, ball
// or torus is solved at once, a spline by branch and bound over its Bezier
// pieces (bezier_distance.hpp), so that no nearer point is missed by more
// than 1e-8 mm. Other surfaces and curves (an offset) are searched on
// splines beside them, by more the farther those lie from them.
class NearestOnFaces {
public:
  // `faces` by index (every face when empty), placed by `placement`.
  NearestOnFaces(const Shape& shape, const std::vector<int>& faces, const TopLoc_Location& placement);
  NearestOnFaces(const NearestOnFaces&) = delete;
  NearestOnFaces& operator=(const NearestOnFaces&) = delete;
  ~NearestOnFaces();

  Nearest to(const gp_Pnt& point) const;

private:
  struct Data;
  std::unique_ptr<Data> m_data;
};

} // namespace mitcad::geometry::detail
