// SPDX-License-Identifier: MIT
#pragma once

// Whether the faces of a shape pass through each other or themselves away
// from where they are joined: their triangles are searched for crossings,
// and each one is followed to the exact surfaces. Internal to the geometry
// library.

#include <functional>
#include <optional>
#include <vector>

#include <gp_Pnt.hxx>
#include <gp_Pnt2d.hxx>

#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry::detail {

// A point of a face, by the face's index in the shape and the parameters of
// its surface.
struct OnFace {
  int face = -1;
  gp_Pnt2d uv;
};

struct Crossing {
  gp_Pnt at;
  OnFace one;
  OnFace other;
};

struct CrossingSearch {
  std::optional<Crossing> found;
  // False where the shape has too many triangles or places to look at, or a
  // face that cannot be cut into triangles, and none was found.
  bool finished = true;
};

// `apart` tells how far (mm) two points of the faces that came together lie
// apart along them (in the shape they were made from): beside a joint they
// are close, and what lies closer than `least` is no crossing. `fine`: how
// closely (mm) the triangles follow the faces, within a thousandth and a
// hundred thousandth of the shape's extent; crossings less deep are missed.
// `faces`: only these (by index; every face when empty).
CrossingSearch find_crossing(const Shape& shape, const std::vector<int>& faces, double least, double fine,
                             const std::function<double(const OnFace&, const OnFace&)>& apart);

} // namespace mitcad::geometry::detail
