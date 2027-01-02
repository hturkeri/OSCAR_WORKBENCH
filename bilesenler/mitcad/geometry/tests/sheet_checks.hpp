// SPDX-License-Identifier: MIT
#pragma once

// Surface bodies the tests of laws, variable offsets and section surfaces
// make, and what holds of every result.

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <exception>
#include <memory>
#include <string>
#include <vector>

#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepLib.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <Geom2d_Circle.hxx>
#include <Geom2d_Line.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_Surface.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <NCollection_IndexedDataMap.hxx>
#include <NCollection_List.hxx>
#include <TopExp.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Ax2d.hxx>
#include <gp_Vec2d.hxx>

#include "check.hpp"
#include "mitcad/geometry/surfaces.hpp"

namespace test {

namespace geo = mitcad::geometry;

inline geo::ShapePtr sheet(const std::vector<TopoDS_Face>& faces) {
  BRep_Builder builder;
  TopoDS_Shell shell;
  builder.MakeShell(shell);
  std::vector<geo::Shape::NamedFace> names;
  for (std::size_t i = 0; i < faces.size(); ++i) {
    builder.Add(shell, faces[i]);
    names.push_back({faces[i], {"F2:side(c" + std::to_string(i + 1) + ")"}});
  }
  return std::make_shared<geo::Shape>(shell, names);
}

inline geo::ShapePtr sheet(const occ::handle<Geom_Surface>& surface, double u1, double u2, double v1, double v2) {
  return sheet({BRepBuilderAPI_MakeFace(surface, u1, u2, v1, v2, 1.0e-7).Face()});
}

// A freely curved cubic surface over about 60 by 40 mm on uneven knots,
// curved both ways: u from 0 to 3, v from 0 to 2.
inline occ::handle<Geom_BSplineSurface> freeform() {
  NCollection_Array2<gp_Pnt> poles(1, 6, 1, 5);
  for (int i = 1; i <= 6; ++i) {
    for (int j = 1; j <= 5; ++j) {
      const double x = 12.0 * (i - 1);
      const double y = 10.0 * (j - 1);
      poles(i, j) = gp_Pnt(x + 0.8 * std::sin(j), y + 0.5 * std::cos(2.0 * i),
                           6.0 * std::sin(x / 17.0) * std::cos(y / 15.0) + 0.002 * x * y);
    }
  }
  NCollection_Array1<double> ku(1, 4);
  ku(1) = 0.0, ku(2) = 1.0, ku(3) = 2.3, ku(4) = 3.0;
  NCollection_Array1<int> mu(1, 4);
  mu(1) = 4, mu(2) = 1, mu(3) = 1, mu(4) = 4;
  NCollection_Array1<double> kv(1, 3);
  kv(1) = 0.0, kv(2) = 0.9, kv(3) = 2.0;
  NCollection_Array1<int> mv(1, 3);
  mv(1) = 4, mv(2) = 1, mv(3) = 4;
  return new Geom_BSplineSurface(poles, ku, kv, mu, mv, 3, 3);
}

// The freeform surface with four oblique sides and a round hole.
inline geo::ShapePtr trimmed_freeform() {
  const occ::handle<Geom_BSplineSurface> surface = freeform();
  const gp_Pnt2d corners[] = {{0.2, 0.15}, {2.8, 0.3}, {2.5, 1.85}, {0.3, 1.7}};
  BRepBuilderAPI_MakeWire outer;
  for (int i = 0; i < 4; ++i) {
    const gp_Pnt2d a = corners[i];
    const gp_Pnt2d b = corners[(i + 1) % 4];
    outer.Add(BRepBuilderAPI_MakeEdge(new Geom2d_Line(a, gp_Dir2d(gp_Vec2d(a, b))), surface, 0.0, a.Distance(b)).Edge());
  }
  const occ::handle<Geom2d_Circle> round = new Geom2d_Circle(gp_Ax2d(gp_Pnt2d(1.5, 1.0), gp_Dir2d(1, 0)), 0.3);
  const TopoDS_Wire hole = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(round, surface).Edge()).Wire();
  BRepBuilderAPI_MakeFace face(surface, outer.Wire(), true);
  face.Add(TopoDS::Wire(hole.Reversed()));
  TopoDS_Face made = face.Face();
  BRepLib::BuildCurves3d(made, 1.0e-7);
  BRepLib::SameParameter(made, 1.0e-7);
  return sheet({made});
}

inline bool valid(const geo::Shape& body) { return BRepCheck_Analyzer(body.occt()).IsValid(); }

inline double area(const TopoDS_Shape& shape) {
  GProp_GProps props;
  BRepGProp::SurfaceProperties(shape, props, 1.0e-6);
  return props.Mass();
}

inline double volume(const TopoDS_Shape& shape) {
  GProp_GProps props;
  BRepGProp::VolumeProperties(shape, props, 1.0e-6);
  return props.Mass();
}

inline int free_edges(const geo::Shape& body) {
  int count = 0;
  NCollection_IndexedDataMap<TopoDS_Shape, NCollection_List<TopoDS_Shape>, TopTools_ShapeMapHasher> faces;
  TopExp::MapShapesAndAncestors(body.occt(), TopAbs_EDGE, TopAbs_FACE, faces);
  for (int i = 1; i <= faces.Extent(); ++i) {
    const TopoDS_Edge& edge = TopoDS::Edge(faces.FindKey(i));
    if (!BRep_Tool::Degenerated(edge) && faces(i).Extent() == 1 &&
        !BRep_Tool::IsClosed(edge, TopoDS::Face(faces(i).First()))) {
      ++count;
    }
  }
  return count;
}

// Valid, stitched, and thickened into a solid of about the wall's volume.
inline void check_usable(const geo::ShapePtr& body, const char* what, double wall = 0.5) {
  const int before = failures;
  CHECK(valid(*body));
  CHECK(geo::stitch({body.get()}, 0.0)->face_count() == body->face_count());
  if (wall > 0.0) {
    try {
      const geo::ShapePtr solid = geo::thicken("F9", *body, wall, false);
      CHECK(valid(*solid));
      const double skin = wall * area(body->occt());
      CHECK(std::abs(std::abs(volume(solid->occt())) - skin) < 0.08 * skin);
    } catch (const std::exception& error) {
      std::fprintf(stderr, "  thicken: %s\n", error.what());
      CHECK(!"thicken");
    }
  }
  if (failures != before) {
    std::fprintf(stderr, "  (of %s)\n", what);
  }
}

// Whether the call is refused with the text in its message, and the
// message names no point, edge or face.
template <class Call> bool refused(Call&& call, const char* text) {
  try {
    call();
  } catch (const std::exception& error) {
    const std::string all = error.what();
    const std::string message = all.substr(0, all.find("\n[placed: "));
    if (message.find(text) != std::string::npos && message.find("E{") == std::string::npos &&
        message.find("F2:") == std::string::npos) {
      return true;
    }
    std::fprintf(stderr, "  refused otherwise: %s\n", all.c_str());
    return false;
  }
  std::fprintf(stderr, "  not refused (expected: %s)\n", text);
  return false;
}

} // namespace test
