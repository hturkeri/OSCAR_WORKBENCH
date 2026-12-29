// SPDX-License-Identifier: MIT
#include "meshed_faces.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <utility>

#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_Copy.hxx>
#include <BRepMesh_IncrementalMesh.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <NCollection_IndexedMap.hxx>
#include <Poly_Triangulation.hxx>
#include <TopExp.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>

namespace mitcad::geometry::detail {

namespace {

std::vector<int> asked(const Shape& shape, const std::vector<int>& faces) {
  std::vector<int> out;
  if (faces.empty()) {
    for (int f = 0; f < shape.face_count(); ++f) {
      out.push_back(f);
    }
    return out;
  }
  for (const int f : faces) {
    if (f < 0 || f >= shape.face_count()) {
      throw std::invalid_argument("a face asked about is not on the body");
    }
    if (std::find(out.begin(), out.end(), f) == out.end()) {
      out.push_back(f);
    }
  }
  return out;
}

} // namespace

bool PlacedFace::holds(const gp_Pnt2d& at) const { return trims->holds(at); }

gp_Vec PlacedFace::normal(double u, double v) const {
  gp_Pnt p;
  gp_Vec du;
  gp_Vec dv;
  surface->D1(u, v, p, du, dv);
  gp_Vec n = du.Crossed(dv);
  const double length = n.Magnitude();
  if (!(length > 1e-12 * std::max(1e-12, du.Magnitude() * dv.Magnitude()))) {
    return gp_Vec(0.0, 0.0, 0.0);
  }
  return n * (sign / length);
}

double faces_extent(const Shape& shape, const std::vector<int>& faces) {
  Bnd_Box box;
  for (const int f : asked(shape, faces)) {
    BRepBndLib::AddOptimal(shape.face(f), box, false, false);
  }
  return box.IsVoid() ? 0.0 : std::sqrt(box.SquareExtent());
}

namespace {

// The faces asked alone, copied: the shape keeps its own triangulation,
// and faces that share an edge still share its copy.
TopoDS_Shape copied(const Shape& shape, const std::vector<int>& indices) {
  TopoDS_Compound picked;
  BRep_Builder builder;
  builder.MakeCompound(picked);
  for (const int f : indices) {
    TopLoc_Location location;
    if (BRep_Tool::Surface(shape.face(f), location).IsNull()) {
      throw std::invalid_argument("the faces of a mesh body have no surfaces to measure on");
    }
    builder.Add(picked, shape.face(f));
  }
  return BRepBuilderAPI_Copy(picked, false, false).Shape();
}

// The copy's faces in the order asked.
std::vector<PlacedFace> placed(const TopoDS_Shape& copy, const std::vector<int>& indices) {
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> map;
  TopExp::MapShapes(copy, TopAbs_FACE, map);
  if (map.Extent() != static_cast<int>(indices.size())) {
    throw std::runtime_error("the copied body lost a face");
  }
  std::vector<PlacedFace> out;
  for (std::size_t i = 0; i < indices.size(); ++i) {
    PlacedFace face;
    face.index = indices[i];
    face.face = TopoDS::Face(map(static_cast<int>(i) + 1));
    const bool mirrored = face.face.Location().Transformation().IsNegative();
    face.sign = (face.face.Orientation() == TopAbs_REVERSED) != mirrored ? -1.0 : 1.0;
    face.surface = std::make_unique<BRepAdaptor_Surface>(face.face, false);
    face.trims = std::make_unique<FaceTrims>(face.face, *face.surface);
    out.push_back(std::move(face));
  }
  return out;
}

} // namespace

std::vector<PlacedFace> placed_faces(const Shape& shape, const std::vector<int>& faces,
                                     const TopLoc_Location& placement) {
  const std::vector<int> indices = asked(shape, faces);
  TopoDS_Shape copy = copied(shape, indices);
  copy.Location(placement * copy.Location());
  return placed(copy, indices);
}

std::vector<MeshedFace> meshed_faces(const Shape& shape, const std::vector<int>& faces, const TopLoc_Location& placement,
                                     double deflection, double angle) {
  const std::vector<int> indices = asked(shape, faces);
  TopoDS_Shape copy = copied(shape, indices);
  const BRepMesh_IncrementalMesh mesher(copy, deflection, false, angle, true);
  copy.Location(placement * copy.Location());
  std::vector<MeshedFace> out;
  for (PlacedFace& face : placed(copy, indices)) {
    MeshedFace meshed;
    static_cast<PlacedFace&>(meshed) = std::move(face);
    TopLoc_Location location;
    const occ::handle<Poly_Triangulation> mesh = BRep_Tool::Triangulation(meshed.face, location);
    if (mesh.IsNull() || !mesh->HasUVNodes() || mesh->NbTriangles() == 0) {
      throw std::runtime_error("a face could not be divided into triangles to measure it");
    }
    for (int n = 1; n <= mesh->NbNodes(); ++n) {
      const gp_Pnt2d uv = mesh->UVNode(n);
      meshed.uv.push_back(uv);
      meshed.points.push_back(meshed.surface->Value(uv.X(), uv.Y()));
    }
    for (int t = 1; t <= mesh->NbTriangles(); ++t) {
      int a = 0;
      int b = 0;
      int c = 0;
      mesh->Triangle(t).Get(a, b, c);
      if (meshed.sign < 0.0) {
        std::swap(b, c);
      }
      meshed.triangles.push_back({a - 1, b - 1, c - 1});
    }
    out.push_back(std::move(meshed));
  }
  return out;
}

} // namespace mitcad::geometry::detail
