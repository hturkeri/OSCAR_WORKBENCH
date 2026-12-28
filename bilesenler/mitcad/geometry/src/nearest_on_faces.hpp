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

// The faces of a shape searched for the nearest point again and again:
// their triangles and their edges' chords in a tree of boxes each, the
// near ones followed to the exact surface or curve. A triangle or a chord is
// passed over only where it lies farther than the nearest point found, by
// more than it strays from its surface or curve (measured on it when the
// search is made); where very many lie equally near (the middle of a ball),
// the search ends with a point that is nearest within that stray.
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
