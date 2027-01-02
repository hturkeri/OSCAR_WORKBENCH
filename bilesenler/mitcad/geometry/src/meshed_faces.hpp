// SPDX-License-Identifier: MIT
#pragma once

// Faces with a triangulation of their own over their surface's parameters,
// for analyses that sample them (Surface Deviation, Highlight Lines).
// Defined in meshed_faces.cpp.

#include <array>
#include <memory>
#include <vector>

#include <BRepAdaptor_Surface.hxx>
#include <TopoDS_Face.hxx>
#include <gp_Pnt.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>

#include "face_trims.hpp"
#include "mitcad/geometry/shape.hpp"

namespace mitcad::geometry::detail {

// A face with its surface, its trims and the way out of the material.
struct PlacedFace {
  int index = -1; // in the shape
  TopoDS_Face face;
  std::unique_ptr<BRepAdaptor_Surface> surface;
  std::unique_ptr<FaceTrims> trims;
  // +1 where du x dv points out of the material, else -1.
  double sign = 1.0;

  // In the face or on its border.
  bool holds(const gp_Pnt2d& at) const;
  // The unit normal out of the material; a zero vector where the surface
  // has none.
  gp_Vec normal(double u, double v) const;
};

struct MeshedFace : PlacedFace {
  std::vector<gp_Pnt2d> uv;
  std::vector<gp_Pnt> points;
  // Counter-clockwise seen from outside.
  std::vector<std::array<int, 3>> triangles;
};

// The faces (indices; every face when empty) copied and moved by
// `placement`; faces that share an edge share its copy. A face without a
// surface is refused in words.
std::vector<PlacedFace> placed_faces(const Shape& shape, const std::vector<int>& faces,
                                     const TopLoc_Location& placement);

// The faces (indices; every face when empty) triangulated on a copy, moved
// by `placement`, within `deflection` mm and `angle` radians. A face
// without a surface is refused in words.
std::vector<MeshedFace> meshed_faces(const Shape& shape, const std::vector<int>& faces, const TopLoc_Location& placement,
                                     double deflection, double angle);

// The diagonal of the faces' box (every face when empty).
double faces_extent(const Shape& shape, const std::vector<int>& faces);

} // namespace mitcad::geometry::detail
