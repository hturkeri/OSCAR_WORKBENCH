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
#include <Precision.hxx>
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

bool MeshedFace::holds(const gp_Pnt2d& at) const {
  const TopAbs_State state = trims->Perform(at);
  return state == TopAbs_IN || state == TopAbs_ON;
}

gp_Vec MeshedFace::normal(double u, double v) const {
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

std::vector<MeshedFace> meshed_faces(const Shape& shape, const std::vector<int>& faces, const TopLoc_Location& placement,
                                     double deflection, double angle) {
  const std::vector<int> indices = asked(shape, faces);
  // The faces asked alone, copied: the shape keeps its own triangulation,
  // and faces that share an edge still share its copy.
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
  TopoDS_Shape copy = BRepBuilderAPI_Copy(picked, false, false).Shape();
  const BRepMesh_IncrementalMesh mesher(copy, deflection, false, angle, true);
  copy.Location(placement * copy.Location());
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> map;
  TopExp::MapShapes(copy, TopAbs_FACE, map);
  if (map.Extent() != static_cast<int>(indices.size())) {
    throw std::runtime_error("the copied body lost a face");
  }
  std::vector<MeshedFace> out;
  for (std::size_t i = 0; i < indices.size(); ++i) {
    MeshedFace meshed;
    meshed.index = indices[i];
    meshed.face = TopoDS::Face(map(static_cast<int>(i) + 1));
    TopLoc_Location location;
    const occ::handle<Poly_Triangulation> mesh = BRep_Tool::Triangulation(meshed.face, location);
    if (mesh.IsNull() || !mesh->HasUVNodes() || mesh->NbTriangles() == 0) {
      throw std::runtime_error("a face could not be divided into triangles to measure it");
    }
    const bool turned =
        (meshed.face.Orientation() == TopAbs_REVERSED) != location.Transformation().IsNegative();
    meshed.sign = turned ? -1.0 : 1.0;
    meshed.surface = std::make_unique<BRepAdaptor_Surface>(meshed.face, false);
    meshed.trims = std::make_unique<BRepTopAdaptor_FClass2d>(meshed.face, Precision::PConfusion());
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
      if (turned) {
        std::swap(b, c);
      }
      meshed.triangles.push_back({a - 1, b - 1, c - 1});
    }
    out.push_back(std::move(meshed));
  }
  return out;
}

} // namespace mitcad::geometry::detail
