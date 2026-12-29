// SPDX-License-Identifier: MIT
// Face Blend: a ball rolled between two faces or chains of faces. The
// results are measured here on their own: the blend's contact edges
// against the faces they lie on (distance and normals), the circle through
// each section, analytic cylinders and tori, areas, neighbours, names.

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <functional>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <tuple>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepBuilderAPI_Sewing.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepGProp.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakePrism.hxx>
#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <GeomAPI_Interpolate.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_Plane.hxx>
#include <Geom_SphericalSurface.hxx>
#include <Geom_SurfaceOfLinearExtrusion.hxx>
#include <NCollection_HArray1.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Vertex.hxx>
#include <gce_MakeCirc.hxx>
#include <gp_Ax3.hxx>
#include <gp_Circ.hxx>

#include "border_measure.hpp"
#include "check.hpp"
#include "mitcad/geometry/face_blend.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/surfaces.hpp"

#include "bundled_test.hpp"

namespace test {
namespace {

namespace g = mitcad::geometry;

g::ShapePtr plane_sheet(const gp_Pnt& origin, const gp_Dir& normal, const gp_Dir& x, double u0, double u1, double v0,
                        double v1, const std::string& name) {
  const gp_Pln plane(gp_Ax3(origin, normal, x));
  return sheet_of({BRepBuilderAPI_MakeFace(plane, u0, u1, v0, v1).Face()}, {name});
}

g::FaceBlend blend_of(const g::Shape& a, const std::vector<std::string>& fa, const g::Shape& b,
                      const std::vector<std::string>& fb, double radius) {
  g::FaceBlend blend;
  blend.first.body = &a;
  blend.first.faces = fa;
  blend.second.body = &b;
  blend.second.faces = fb;
  blend.radii = {{0.0, radius}};
  return blend;
}

bool valid(const g::Shape& body) { return BRepCheck_Analyzer(body.occt()).IsValid(); }

double sheet_area(const TopoDS_Shape& shape) {
  GProp_GProps props;
  BRepGProp::SurfaceProperties(shape, props, 1.0e-8);
  return props.Mass();
}

double most_tolerance(const g::Shape& body) {
  double most = 0.0;
  for (int e = 0; e < body.edge_count(); ++e) {
    most = std::max(most, BRep_Tool::Tolerance(body.edge(e)));
  }
  for (int v = 0; v < body.vertex_count(); ++v) {
    most = std::max(most, BRep_Tool::Tolerance(body.vertex(v)));
  }
  return most;
}

std::vector<TopoDS_Face> faces_named(const g::Shape& body, const std::string& name) {
  std::vector<TopoDS_Face> out;
  for (const int f : body.find_faces(name)) {
    out.push_back(body.face(f));
  }
  return out;
}

struct Found {
  double gap = 0.0;
  double angle = 0.0;
  double radius = 0.0; // the largest share the radius is off
  int poles = 0;
  int faces = 0;
};

// The blend's faces against the two bodies' faces: v = 0 on the first, 1 on
// the second. `radius` at a point of the section (none: conics).
Found look(const g::Shape& result, const TopoDS_Shape& first, const TopoDS_Shape& second,
           const std::function<double(const gp_Pnt&)>& radius, const char* what) {
  Found found;
  for (const TopoDS_Face& face : faces_named(result, "F9:blend")) {
    const occ::handle<Geom_BSplineSurface> s = occ::down_cast<Geom_BSplineSurface>(BRep_Tool::Surface(face));
    CHECK(!s.IsNull());
    found.poles = std::max(found.poles, s->NbUPoles());
    ++found.faces;
    double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
    BRepTools::UVBounds(face, u0, u1, v0, v1);
    constexpr int kSteps = 73;
    BRepTopAdaptor_FClass2d inside(face, 1.0e-9);
    for (int i = 0; i < kSteps; ++i) {
      const double u = u0 + (u1 - u0) * (i + 0.37) / kSteps;
      for (const double v : {0.0, 1.0}) {
        // (Past a slanted end the surface runs on beside the face.)
        if (inside.Perform(gp_Pnt2d(u, v)) == TopAbs_OUT) {
          continue;
        }
        gp_Pnt p;
        gp_Vec du, dv;
        s->D1(u, v, p, du, dv);
        const SurfacePoint on = on_faces(v == 0.0 ? first : second, p);
        found.gap = std::max(found.gap, on.gap);
        const gp_Vec n = du.Crossed(dv);
        found.angle = std::max(found.angle, std::atan2(n.Crossed(on.normal).Magnitude(), std::abs(n.Dot(on.normal))) * 180 / kPi);
      }
      if (radius) {
        const gce_MakeCirc circle(s->Value(u, 0.0), s->Value(u, 0.43), s->Value(u, 1.0));
        const double r = circle.Value().Radius();
        found.radius = std::max(found.radius, std::abs(r - radius(s->Value(u, 0.0))) / radius(s->Value(u, 0.0)));
        // Every point of the section on that circle.
        for (const double v : {0.11, 0.27, 0.66, 0.9}) {
          found.radius = std::max(found.radius, std::abs(s->Value(u, v).Distance(circle.Value().Location()) - r) / r);
        }
      }
    }
  }
  std::printf("  %s: %d faces, %d poles along, off the faces %.3g mm, %.3g deg, radius off %.3g %%, tolerance %.2g mm\n",
              what, found.faces, found.poles, found.gap, found.angle, 100 * found.radius, most_tolerance(result));
  CHECK(found.faces > 0);
  CHECK(found.gap < 1.0e-3);
  CHECK(found.angle < 0.05);
  CHECK(found.radius < 1.0e-3);
  CHECK(valid(result));
  CHECK(most_tolerance(result) < 0.01);
  return found;
}

std::function<double(const gp_Pnt&)> constant(double r) {
  return [r](const gp_Pnt&) { return r; };
}

int open_edges(const g::Shape& body) {
  int open = 0;
  for (int e = 0; e < body.edge_count(); ++e) {
    int count = 0;
    for (TopExp_Explorer it(body.occt(), TopAbs_EDGE); it.More(); it.Next()) {
      count += it.Current().IsSame(body.edge(e)) ? 1 : 0;
    }
    open += count == 1 ? 1 : 0;
  }
  return open;
}

// Neighbours run along a shared edge in opposite directions: one side out.
bool oriented(const g::Shape& body) {
  for (int e = 0; e < body.edge_count(); ++e) {
    int forward = 0, back = 0;
    for (int f = 0; f < body.face_count(); ++f) {
      for (TopExp_Explorer it(body.face(f), TopAbs_EDGE); it.More(); it.Next()) {
        if (it.Current().IsSame(body.edge(e))) {
          ++(it.Current().Orientation() == TopAbs_FORWARD ? forward : back);
        }
      }
    }
    if (forward > 1 || back > 1) {
      return false;
    }
  }
  return true;
}

g::ShapePtr usable(const g::ShapePtr& body, const char* what) {
  const g::ShapePtr sewn = g::stitch({body.get()}, 0.0);
  CHECK(sewn && valid(*sewn));
  const g::ShapePtr thick = g::thicken("F8", *body, 0.5, false);
  const bool good = thick && valid(*thick);
  if (!good) {
    std::fprintf(stderr, "%s: did not thicken\n", what);
  }
  CHECK(good);
  return thick;
}

std::string refusal(const std::function<void()>& work) {
  try {
    work();
  } catch (const std::exception& error) {
    return error.what();
  }
  return "";
}

void test_two_planes_apart() {
  const g::ShapePtr floor = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 2, 60, 0, 80, "F1:a");
  const g::ShapePtr wall = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0), 0, 80, 3, 50, "F2:b");
  g::FaceBlend blend = blend_of(*floor, {"F1:a"}, *wall, {"F2:b"}, 10.0);
  const g::FaceBlendResult alone = g::face_blend("F9", blend);
  CHECK(alone.blend && !alone.first && !alone.second);
  look(*alone.blend, floor->occt(), wall->occt(), constant(10.0), "two planes");
  CHECK_NEAR(sheet_area(alone.blend->occt()), 10.0 * kPi / 2 * 80.0);
  const occ::handle<Geom_Surface> s = BRep_Tool::Surface(alone.blend->face(0));
  double worst = 0.0;
  for (int i = 0; i <= 50; ++i) {
    for (int j = 0; j <= 20; ++j) {
      double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
      s->Bounds(u0, u1, v0, v1);
      const gp_Pnt p = s->Value(u0 + (u1 - u0) * i / 50, v0 + (v1 - v0) * j / 20);
      worst = std::max(worst, std::abs(std::hypot(p.X() - 10, p.Z() - 10) - 10));
    }
  }
  std::printf("  off the cylinder %.3g mm\n", worst);
  CHECK(worst < 1.0e-6);
  blend.trim = true;
  const g::FaceBlendResult cut = g::face_blend("F9", blend);
  CHECK(cut.blend && cut.first && cut.second);
  CHECK_NEAR(sheet_area(cut.first->occt()), 50.0 * 80.0);
  CHECK_NEAR(sheet_area(cut.second->occt()), 40.0 * 80.0);
  CHECK(cut.first->face_names(0) == g::NameList{"F1:a"});
  blend.stitch = true;
  const g::FaceBlendResult one = g::face_blend("F9", blend);
  CHECK(!one.blend && one.first && !one.second);
  CHECK(one.first->face_count() == 3);
  CHECK(open_edges(*one.first) == 8);
  CHECK(oriented(*one.first));
  look(*one.first, floor->occt(), wall->occt(), constant(10.0), "two planes, stitched");
  CHECK_NEAR(sheet_area(one.first->occt()), 80.0 * (90.0 + 5.0 * kPi));
  usable(one.first, "two planes");
}

void test_a_radius_law() {
  const g::ShapePtr floor = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 0, 60, 0, 80, "F1:a");
  const g::ShapePtr wall = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0), 0, 80, 0, 50, "F2:b");
  g::FaceBlend blend = blend_of(*floor, {"F1:a"}, *wall, {"F2:b"}, 5.0);
  blend.radii = {{0.0, 5.0}, {1.0, 13.0}};
  blend.trim = blend.stitch = true;
  g::FaceBlendResult one = g::face_blend("F9", blend);
  // Which end is position 0: where the contact is 5 mm from the corner.
  const auto at_end = [&](const g::Shape& body, double y) {
    double x = 1.0e9;
    for (int v = 0; v < body.vertex_count(); ++v) {
      const gp_Pnt p = BRep_Tool::Pnt(body.vertex(v));
      if (std::abs(p.Y() - y) < 1.0e-4 && std::abs(p.Z()) < 1.0e-4) {
        x = std::min(x, p.X());
      }
    }
    return x;
  };
  const double low = at_end(*one.first, 0.0);
  const bool rising = std::abs(low - 5.0) < 0.01;
  std::printf("  radius at the ends %.6g, %.6g\n", low, at_end(*one.first, 80.0));
  CHECK_NEAR_TOL(low + at_end(*one.first, 80.0), 18.0, 1.0e-6);
  const auto even = [&](const gp_Pnt& p) { return rising ? 5.0 + 0.1 * p.Y() : 13.0 - 0.1 * p.Y(); };
  look(*one.first, floor->occt(), wall->occt(), even, "an even law");
  CHECK(oriented(*one.first));
  usable(one.first, "an even law");
  blend.reverse = true;
  one = g::face_blend("F9", blend);
  CHECK_NEAR_TOL(at_end(*one.first, 0.0), 18.0 - low, 1.0e-6);
  // Softly over three radii.
  blend.reverse = false;
  blend.smooth = true;
  blend.radii = {{0.0, 6.0}, {0.5, 12.0}, {1.0, 6.0}};
  one = g::face_blend("F9", blend);
  const auto soft = [](const gp_Pnt& p) {
    const double t = 1.0 - std::abs(p.Y() - 40.0) / 40.0;
    return 6.0 + 6.0 * t * t * t * (10 - 15 * t + 6 * t * t);
  };
  const Found f = look(*one.first, floor->occt(), wall->occt(), soft, "a soft law");
  CHECK(f.faces == 1);
  // An even law with a corner: two faces.
  blend.smooth = false;
  one = g::face_blend("F9", blend);
  CHECK(faces_named(*one.first, "F9:blend").size() == 2);
  CHECK(valid(*one.first));
}

void test_a_boss_on_a_plate_is_a_torus() {
  const g::ShapePtr plate = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), -50, 50, -50, 50, "F1:a");
  const occ::handle<Geom_Surface> round = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 20.0);
  const g::ShapePtr boss = sheet_of({part_of(round, 0.0, 2 * kPi, 1.0, 40.0)}, {"F2:b"});
  g::FaceBlend blend = blend_of(*plate, {"F1:a"}, *boss, {"F2:b"}, 5.0);
  blend.trim = blend.stitch = true;
  const g::FaceBlendResult one = g::face_blend("F9", blend);
  look(*one.first, plate->occt(), boss->occt(), constant(5.0), "a boss on a plate");
  double worst = 0.0;
  for (const TopoDS_Face& face : faces_named(*one.first, "F9:blend")) {
    const occ::handle<Geom_Surface> s = BRep_Tool::Surface(face);
    double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
    s->Bounds(u0, u1, v0, v1);
    for (int i = 0; i <= 300; ++i) {
      for (int j = 0; j <= 20; ++j) {
        const gp_Pnt p = s->Value(u0 + (u1 - u0) * i / 300, v0 + (v1 - v0) * j / 20);
        worst = std::max(worst, std::abs(std::hypot(std::hypot(p.X(), p.Y()) - 25.0, p.Z() - 5.0) - 5.0));
      }
    }
  }
  std::printf("  off the torus %.3g mm\n", worst);
  CHECK(worst < 1.0e-4);
  // The plate's border and the boss' top.
  CHECK(one.first->face_count() == 3);
  CHECK(oriented(*one.first));
  const double torus = 2 * kPi * 5.0 * (kPi / 2 * 25.0 - 5.0);
  CHECK_NEAR_TOL(sheet_area(one.first->occt()), 10000.0 - kPi * 625.0 + 2 * kPi * 20 * 35 + torus, 1.0e-6);
  usable(one.first, "a boss on a plate");
}

void test_freeform_faces() {
  const g::ShapePtr wave = sheet_of({part_of(waved(0, 80, 0, 60), 0, 80, 0, 60)}, {"F1:a"});
  // A wall across it, leaning and longer than it.
  const g::ShapePtr wall = plane_sheet(gp_Pnt(40, -10, 0), gp_Dir(1, 0, 0.25), gp_Dir(0, 1, 0), 0, 90, -5, 60, "F2:b");
  g::FaceBlend blend = blend_of(*wave, {"F1:a"}, *wall, {"F2:b"}, 7.0);
  blend.first.side = g::BlendBallSide::Front;
  blend.second.side = g::BlendBallSide::Front;
  const g::FaceBlendResult alone = g::face_blend("F9", blend);
  for (const std::string& info : alone.blend->infos()) {
    std::printf("  %s\n", info.c_str());
  }
  look(*alone.blend, wave->occt(), wall->occt(), constant(7.0), "a wave and a wall");
  // The other side of the wall.
  blend.second.side = g::BlendBallSide::Back;
  const g::FaceBlendResult other = g::face_blend("F9", blend);
  look(*other.blend, wave->occt(), wall->occt(), constant(7.0), "the wall's other side");
  // Trimmed: the wall runs past the wave by more than three radii at the ends?
  // By 10 and 20 mm: within them, the end runs across.
  blend.second.side = g::BlendBallSide::Front;
  blend.trim = blend.stitch = true;
  const g::FaceBlendResult one = g::face_blend("F9", blend);
  CHECK(valid(*one.first));
  CHECK(oriented(*one.first));
  CHECK(one.first->face_count() == 3);
  std::printf("  stitched: tolerance %.2g mm, area %.8g\n", most_tolerance(*one.first), sheet_area(one.first->occt()));
  // Each contact edge against both faces that share it.
  Measured m;
  for (int e = 0; e < one.first->edge_count(); ++e) {
    const std::array<int, 2> f = one.first->edge_faces(e);
    if (f[0] >= 0 && f[1] >= 0 && f[0] != f[1]) {
      measure(m, one.first->face(f[0]), one.first->face(f[1]), one.first->edge(e));
    }
  }
  m.print("contacts");
  CHECK(m.stations > 100 && m.gap < 1.0e-3 && m.angle < 0.05);
  usable(one.first, "a wave and a wall");
}

// The walls of a rounded box as a sheet, and a floor larger than it.
void test_a_chain_of_faces() {
  const TopoDS_Shape block = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 1), 60.0, 40.0, 30.0).Shape();
  BRepFilletAPI_MakeFillet fillet(block);
  for (const gp_Pnt& p : {gp_Pnt(0, 0, 16), gp_Pnt(60, 0, 16), gp_Pnt(60, 40, 16), gp_Pnt(0, 40, 16)}) {
    fillet.Add(12.0, edge_near(block, p));
  }
  BRepBuilderAPI_Sewing sewing(1.0e-6);
  for (TopExp_Explorer it(fillet.Shape(), TopAbs_FACE); it.More(); it.Next()) {
    const occ::handle<Geom_Plane> plane = occ::down_cast<Geom_Plane>(BRep_Tool::Surface(TopoDS::Face(it.Current())));
    if (plane.IsNull() || std::abs(plane->Axis().Direction().Z()) < 0.5) {
      sewing.Add(it.Current());
    }
  }
  sewing.Perform();
  std::vector<g::Shape::NamedFace> names;
  std::vector<std::string> references;
  int i = 0;
  for (TopExp_Explorer it(sewing.SewedShape(), TopAbs_FACE); it.More(); it.Next()) {
    references.push_back("F2:w" + std::to_string(i++));
    names.push_back({it.Current(), {references.back()}});
  }
  CHECK(references.size() == 8);
  const auto walls = std::make_shared<g::Shape>(sewing.SewedShape(), names);
  const g::ShapePtr floor = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), -30, 90, -30, 70, "F1:a");
  g::FaceBlend blend = blend_of(*floor, {"F1:a"}, *walls, references, 6.0);
  blend.trim = blend.stitch = true;
  g::FaceBlendResult one = g::face_blend("F9", blend);
  look(*one.first, floor->occt(), walls->occt(), constant(6.0), "round a rounded box");
  CHECK(oriented(*one.first));
  CHECK(open_edges(*one.first) == 4 + 8);
  // Inside, where the ball fits the corners' hollows.
  blend.first.side = g::BlendBallSide::Front;
  blend.second.side = g::BlendBallSide::Back;
  blend.trim = blend.stitch = false;
  one = g::face_blend("F9", blend);
  look(*one.blend, floor->occt(), walls->occt(), constant(6.0), "inside a rounded box");
  // And where it does not.
  blend.radii = {{0.0, 14.0}};
  const std::string text = refusal([&] { g::face_blend("F9", blend); });
  std::printf("  %s\n", text.substr(0, text.find('\n')).c_str());
  CHECK(text.find("does not fit into the hollow") != std::string::npos);
}

// A pipe on a pipe: both contacts are closed curves in space.
void test_a_pipe_on_a_pipe() {
  const occ::handle<Geom_Surface> large = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), 20.0);
  const occ::handle<Geom_Surface> small = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(3, 2, 0), gp_Dir(0.3, 0, 1)), 9.0);
  const g::ShapePtr a = sheet_of({part_of(large, 0.0, 2 * kPi, -50.0, 50.0)}, {"F1:a"});
  const g::ShapePtr b = sheet_of({part_of(small, 0.0, 2 * kPi, 14.0, 60.0)}, {"F2:b"});
  g::FaceBlend blend = blend_of(*a, {"F1:a"}, *b, {"F2:b"}, 4.0);
  blend.trim = blend.stitch = true;
  const g::FaceBlendResult one = g::face_blend("F9", blend);
  look(*one.first, a->occt(), b->occt(), constant(4.0), "a pipe on a pipe");
  CHECK(oriented(*one.first));
  CHECK(open_edges(*one.first) == 3);
  usable(one.first, "a pipe on a pipe");
  // A law all round.
  blend.radii = {{0.0, 3.0}, {0.5, 5.0}, {1.0, 3.0}};
  blend.smooth = true;
  const g::FaceBlendResult law = g::face_blend("F9", blend);
  CHECK(valid(*law.first));
  CHECK(oriented(*law.first));
  double least = 1.0e9, most = 0.0;
  for (const TopoDS_Face& face : faces_named(*law.first, "F9:blend")) {
    const occ::handle<Geom_Surface> s = BRep_Tool::Surface(face);
    double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
    s->Bounds(u0, u1, v0, v1);
    for (int i = 0; i <= 200; ++i) {
      const double u = u0 + (u1 - u0) * i / 200;
      const double r = gce_MakeCirc(s->Value(u, 0.0), s->Value(u, 0.5), s->Value(u, 1.0)).Value().Radius();
      least = std::min(least, r);
      most = std::max(most, r);
    }
  }
  std::printf("  the law's radii run from %.6g to %.6g\n", least, most);
  CHECK_NEAR_TOL(least, 3.0, 1.0e-3);
  CHECK_NEAR_TOL(most, 5.0, 1.0e-3);
  blend.radii.back().radius = 3.5;
  CHECK(refusal([&] { g::face_blend("F9", blend); }).find("closes on itself") != std::string::npos);
}

void test_faces_of_one_body() {
  // An angle sheet of three faces, its corner blended.
  BRepBuilderAPI_Sewing sewing(1.0e-6);
  sewing.Add(BRepBuilderAPI_MakeFace(gp_Pln(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0))), 0, 50, 0, 40).Face());
  sewing.Add(BRepBuilderAPI_MakeFace(gp_Pln(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0))), 0, 40, 0, 30).Face());
  sewing.Perform();
  std::vector<g::Shape::NamedFace> names;
  int i = 0;
  for (TopExp_Explorer it(sewing.SewedShape(), TopAbs_FACE); it.More(); it.Next()) {
    names.push_back({it.Current(), {"F1:f" + std::to_string(i++)}});
  }
  const auto angle = std::make_shared<g::Shape>(sewing.SewedShape(), names);
  g::FaceBlend blend = blend_of(*angle, {"F1:f0"}, *angle, {"F1:f1"}, 8.0);
  blend.trim = blend.stitch = true;
  const g::FaceBlendResult one = g::face_blend("F9", blend);
  look(*one.first, angle->face(0), angle->face(1), constant(8.0), "one body's corner");
  CHECK(one.first->face_count() == 3);
  CHECK(oriented(*one.first));
  CHECK_NEAR(sheet_area(one.first->occt()), 40.0 * (42.0 + 22.0 + 4.0 * kPi));
}

void test_wide_arcs_and_conics() {
  // Two planes facing each other at 12 degrees: a section of 168.
  const double lean = 6.0 * kPi / 180.0;
  const g::ShapePtr low = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(-std::sin(lean), 0, std::cos(lean)), gp_Dir(0, 1, 0), 0, 50, -160, 0, "F1:a");
  const g::ShapePtr high = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(-std::sin(lean), 0, -std::cos(lean)), gp_Dir(0, 1, 0), 0, 50, 0, 160, "F2:b");
  g::FaceBlend blend = blend_of(*low, {"F1:a"}, *high, {"F2:b"}, 9.0);
  const g::FaceBlendResult wide = g::face_blend("F9", blend);
  look(*wide.blend, low->occt(), high->occt(), constant(9.0), "a wide arc");
  CHECK_NEAR(sheet_area(wide.blend->occt()), 50.0 * 9.0 * (kPi - 2 * lean));
  // A conic between two planes.
  const g::ShapePtr floor = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 0, 60, 0, 80, "F1:a");
  const g::ShapePtr wall = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0), 0, 80, 0, 50, "F2:b");
  blend = blend_of(*floor, {"F1:a"}, *wall, {"F2:b"}, 10.0);
  for (const double rho : {0.3, 0.5, 0.75}) {
    blend.rho = rho;
    const g::FaceBlendResult conic = g::face_blend("F9", blend);
    look(*conic.blend, floor->occt(), wall->occt(), {}, "a conic");
    const occ::handle<Geom_Surface> s = BRep_Tool::Surface(conic.blend->face(0));
    // The shoulder divides the way from the chord's middle to the apex.
    const gp_Pnt shoulder = s->Value(30.0, 0.5);
    CHECK_NEAR(shoulder.X(), 5.0 * (1.0 - rho));
    CHECK_NEAR(shoulder.Z(), 5.0 * (1.0 - rho));
  }
}

void test_ends_that_differ() {
  const g::ShapePtr floor = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 0, 60, 0, 80, "F1:a");
  // The wall begins 12 mm later and ends 100 mm after.
  const g::ShapePtr wall = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0), 12, 180, 0, 50, "F2:b");
  g::FaceBlend blend = blend_of(*floor, {"F1:a"}, *wall, {"F2:b"}, 6.0);
  const g::FaceBlendResult alone = g::face_blend("F9", blend);
  CHECK(valid(*alone.blend));
  CHECK(alone.blend->infos().size() == 1);
  double y0 = 1.0e9, y1 = -1.0e9;
  for (int v = 0; v < alone.blend->vertex_count(); ++v) {
    y0 = std::min(y0, BRep_Tool::Pnt(alone.blend->vertex(v)).Y());
    y1 = std::max(y1, BRep_Tool::Pnt(alone.blend->vertex(v)).Y());
  }
  CHECK_NEAR_TOL(y0, 0.0, 1.0e-6);
  CHECK_NEAR_TOL(y1, 80.0, 1.0e-6);
  CHECK_NEAR(sheet_area(alone.blend->occt()), 3.0 * kPi * (80.0 - 6.0));
  blend.trim = true;
  const std::string text = refusal([&] { g::face_blend("F9", blend); });
  std::printf("  %s\n", text.substr(0, text.find('\n')).c_str());
  CHECK(text.find("runs off the first side") != std::string::npos);
}

// The ball's path must not turn more tightly than the ball is round where
// the sections reach toward its inside.
void test_sheets_through_themselves_are_refused() {
  const g::ShapePtr floor = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), -200, 200, -200, 200, "F1:a");
  const auto crosses = [](const std::string& text) { return text.find("the blend would pass through itself") != std::string::npos; };
  // A ball under a sphere: its path's radius R, R^2 = (20 + r)^2 - (25 - r)^2.
  const occ::handle<Geom_Surface> sphere = new Geom_SphericalSurface(gp_Ax3(gp_Pnt(0, 0, 25), gp_Dir(0, 0, 1)), 20.0);
  const g::ShapePtr ball = sheet_of({part_of(sphere, 0.0, 2 * kPi, -kPi / 2, 0.0)}, {"F2:b"});
  for (const double r : {2.501, 2.51, 2.55, 2.57}) {
    CHECK(crosses(refusal([&] { g::face_blend("F9", blend_of(*ball, {"F2:b"}, *floor, {"F1:a"}, r)); })));
  }
  for (const double r : {2.575, 2.6, 6.0}) {
    look(*g::face_blend("F9", blend_of(*ball, {"F2:b"}, *floor, {"F1:a"}, r)).blend, ball->occt(), floor->occt(), constant(r), "under a ball");
  }
  // A leaning pipe through a plane: tight at the ends of the ellipse.
  const auto pipe = [](double degrees) {
    const double t = degrees * kPi / 180.0;
    const occ::handle<Geom_Surface> round = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(std::sin(t), 0, std::cos(t))), 10.0);
    return sheet_of({part_of(round, 0.0, 2 * kPi, -190.0, 190.0)}, {"F2:b"});
  };
  for (const auto& [degrees, r, bad] : {std::tuple(45.0, 20.0, false), std::tuple(45.0, 30.0, true), std::tuple(60.0, 5.0, false),
                                        std::tuple(60.0, 12.0, true), std::tuple(70.0, 5.0, false), std::tuple(70.0, 15.0, true),
                                        std::tuple(75.0, 5.0, true)}) {
    const g::ShapePtr leaning = pipe(degrees);
    g::FaceBlend blend = blend_of(*leaning, {"F2:b"}, *floor, {"F1:a"}, r);
    blend.trim = blend.stitch = true;
    const std::string text = refusal([&] { g::face_blend("F9", blend); });
    CHECK(bad ? crosses(text) : text.empty());
  }
  // A path much smaller than the ball, with the sections outside it, is good
  // and goes round once.
  const occ::handle<Geom_Surface> well = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10.3);
  const g::ShapePtr wall = sheet_of({part_of(well, 0.0, 2 * kPi, 1.0, 40.0)}, {"F2:b"});
  g::FaceBlend inside = blend_of(*wall, {"F2:b"}, *floor, {"F1:a"}, 10.0);
  inside.first.side = g::BlendBallSide::Back;
  inside.second.side = g::BlendBallSide::Front;
  const g::FaceBlendResult bottom = g::face_blend("F9", inside);
  look(*bottom.blend, wall->occt(), floor->occt(), constant(10.0), "the bottom of a well");
  // (Pappus: the quarter circle's length times the way of its middle.)
  CHECK_NEAR_TOL(sheet_area(bottom.blend->occt()), 2 * kPi * 10.0 * (kPi / 2 * 0.3 + 10.0), 1.0e-6);
}

// Two parts of the blend that meet in a narrow neck are found on a plate of
// any size; just before they meet the blend is good and can be trimmed.
void test_a_neck_on_plates_of_any_size() {
  constexpr int kPoints = 96;
  occ::handle<NCollection_HArray1<gp_Pnt>> points = new NCollection_HArray1<gp_Pnt>(1, kPoints);
  for (int i = 0; i < kPoints; ++i) {
    const double t = 2 * kPi * i / kPoints;
    const double q = 20.0 * (1.0 + 0.7 * std::cos(2 * t));
    points->SetValue(i + 1, gp_Pnt(q * std::cos(t), q * std::sin(t), 0));
  }
  GeomAPI_Interpolate through(points, true, 1.0e-9);
  through.Perform();
  const occ::handle<Geom_Curve> outline = through.Curve();
  const g::ShapePtr neck = sheet_of(
      {part_of(new Geom_SurfaceOfLinearExtrusion(outline, gp_Dir(0, 0, 1)), outline->FirstParameter(), outline->LastParameter(), 0, 40)}, {"F2:b"});
  for (const double half : {100.0, 1000.0, 3000.0}) {
    const g::ShapePtr plate = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), -half, half, -half, half, "F1:a");
    for (const double r : {5.94, 6.06, 6.3}) {
      g::FaceBlend blend = blend_of(*neck, {"F2:b"}, *plate, {"F1:a"}, r);
      blend.first.side = g::BlendBallSide::Back;
      blend.second.side = g::BlendBallSide::Front;
      const std::string text = refusal([&] { CHECK(valid(*g::face_blend("F9", blend).blend)); });
      std::printf("  plate %g, r %g: %s\n", 2 * half, r, text.substr(0, text.find('\n')).c_str());
      CHECK(r < 6.0 ? text.empty() : text.find("pass through each other") != std::string::npos);
    }
    // Trimmed, the wall is cut at the ball's height, or it is refused: a cut
    // that went wrong is not taken for good within a tolerance of its size.
    for (const double r : {4.8, 5.94}) {
      g::FaceBlend blend = blend_of(*neck, {"F2:b"}, *plate, {"F1:a"}, r);
      blend.first.side = g::BlendBallSide::Back;
      blend.second.side = g::BlendBallSide::Front;
      blend.trim = true;
      const std::string text = refusal([&] {
        const g::FaceBlendResult cut = g::face_blend("F9", blend);
        CHECK_NEAR_TOL(sheet_area(cut.first->occt()), sheet_area(neck->occt()) * (40.0 - r) / 40.0, 1.0e-5);
        CHECK(most_tolerance(*cut.first) < 0.01);
      });
      std::printf("  trimmed, plate %g, r %g: %s\n", 2 * half, r, text.substr(0, text.find('\n')).c_str());
      CHECK(text.empty() || text.find("could not be cut along the blend; make the blend without trimming") != std::string::npos);
    }
  }
}

void test_small_bosses_on_large_plates() {
  for (const double side : {500.0, 2000.0, 5000.0}) {
    const g::ShapePtr plate = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), -side / 2, side / 2, -side / 2, side / 2, "F1:a");
    for (const double d : {20.0, 10.0, 4.0}) {
      const occ::handle<Geom_Surface> round = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(11, 7, 0), gp_Dir(0, 0, 1)), d / 2);
      const g::ShapePtr boss = sheet_of({part_of(round, 0.0, 2 * kPi, 0.0, d)}, {"F2:b"});
      const double r = d / 8;
      const g::FaceBlendResult one = g::face_blend("F9", blend_of(*boss, {"F2:b"}, *plate, {"F1:a"}, r));
      look(*one.blend, boss->occt(), plate->occt(), constant(r), "a small boss");
      CHECK_NEAR_TOL(sheet_area(one.blend->occt()), 2 * kPi * r * (kPi / 2 * (d / 2 + r) - r), 1.0e-5);
    }
  }
}

// Round the top of a box whose uprights are rounded by 5 mm: every ball
// below that goes through the corners, a larger one is told their radius.
void test_round_a_box_with_rounded_uprights() {
  const TopoDS_Shape box = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(60, 40, 30)).Shape();
  BRepFilletAPI_MakeFillet rounds(box);
  for (TopExp_Explorer it(box, TopAbs_EDGE); it.More(); it.Next()) {
    TopoDS_Vertex a, b;
    TopExp::Vertices(TopoDS::Edge(it.Current()), a, b);
    if (std::abs(BRep_Tool::Pnt(a).Z() - BRep_Tool::Pnt(b).Z()) > 1.0 && rounds.Contour(TopoDS::Edge(it.Current())) == 0) {
      rounds.Add(5.0, TopoDS::Edge(it.Current()));
    }
  }
  std::vector<TopoDS_Face> faces;
  std::vector<std::string> names;
  std::vector<std::string> sides;
  for (TopExp_Explorer it(rounds.Shape(), TopAbs_FACE); it.More(); it.Next()) {
    GProp_GProps props;
    BRepGProp::SurfaceProperties(it.Current(), props);
    const double z = props.CentreOfMass().Z();
    faces.push_back(TopoDS::Face(it.Current()));
    names.push_back(z > 29.9 ? "F1:top" : z < 0.1 ? "F1:bottom" : "F1:s" + std::to_string(names.size()));
    if (z > 0.1 && z < 29.9) {
      sides.push_back(names.back());
    }
  }
  const g::ShapePtr shell = sheet_of(faces, names);
  for (const double r : {3.5, 4.3, 4.6, 4.8, 4.99}) {
    g::FaceBlend blend = blend_of(*shell, {"F1:top"}, *shell, sides, r);
    blend.trim = blend.stitch = true;
    const std::string text = refusal([&] {
      const g::FaceBlendResult one = g::face_blend("F9", blend);
      CHECK(valid(*one.first) && open_edges(*one.first) == 0);
      look(*one.first, shell->occt(), shell->occt(), constant(r), "round a box");
    });
    std::printf("  r %g: %s\n", r, text.c_str());
    CHECK(text.empty());
  }
  for (const double r : {5.0, 5.5}) {
    const std::string text = refusal([&] { g::face_blend("F9", blend_of(*shell, {"F1:top"}, *shell, sides, r)); });
    std::printf("  %s\n", text.c_str());
    CHECK(text.find("does not fit into the hollow") != std::string::npos);
  }
}

// The walls of an extrusion: their upper and lower edges are one shape at
// two places.
void test_walls_of_an_extrusion() {
  const TopoDS_Shape prism =
      BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(gp_Pln(), 0.0, 60.0, 0.0, 40.0).Face(), gp_Vec(0, 0, 30)).Shape();
  std::vector<TopoDS_Face> faces;
  std::vector<std::string> names;
  for (TopExp_Explorer it(prism, TopAbs_FACE); it.More(); it.Next()) {
    GProp_GProps props;
    BRepGProp::SurfaceProperties(it.Current(), props);
    const gp_Pnt c = props.CentreOfMass();
    faces.push_back(TopoDS::Face(it.Current()));
    names.push_back(c.Z() < 0.1 ? "F1:bottom" : c.Z() > 29.9 ? "F1:top" : c.X() < 0.1 ? "F1:left" : c.X() > 59.9 ? "F1:right" : c.Y() < 0.1 ? "F1:front" : "F1:back");
  }
  const g::ShapePtr shell = sheet_of(faces, names);
  g::FaceBlend blend = blend_of(*shell, {"F1:left"}, *shell, {"F1:front"}, 6.0);
  blend.trim = blend.stitch = true;
  const g::FaceBlendResult upright = g::face_blend("F9", blend);
  look(*upright.first, shell->occt(), shell->occt(), constant(6.0), "an extrusion's upright");
  CHECK(upright.first->face_count() == 7);
  blend = blend_of(*shell, {"F1:left"}, *shell, {"F1:top"}, 6.0);
  blend.trim = blend.stitch = true;
  const g::FaceBlendResult rim = g::face_blend("F9", blend);
  look(*rim.first, shell->occt(), shell->occt(), constant(6.0), "an extrusion's rim");
  CHECK(rim.first->face_count() == 7);
}

void test_conics_on_freeform_faces() {
  const g::ShapePtr wave = sheet_of({part_of(waved(0, 80, 0, 60), 0, 80, 0, 60)}, {"F1:a"});
  const g::ShapePtr wall = plane_sheet(gp_Pnt(40, -10, 0), gp_Dir(1, 0, 0.25), gp_Dir(0, 1, 0), 0, 90, -5, 60, "F2:b");
  for (const double r : {7.0, 11.0}) {
    for (int i = 6; i < 20; ++i) {
      g::FaceBlend blend = blend_of(*wave, {"F1:a"}, *wall, {"F2:b"}, r);
      blend.first.side = blend.second.side = g::BlendBallSide::Front;
      blend.rho = 0.05 * i;
      const std::string text = refusal([&] { CHECK(valid(*g::face_blend("F9", blend).blend)); });
      if (!text.empty()) {
        std::fprintf(stderr, "radius %g, rho %g: %s\n", r, 0.05 * i, text.c_str());
      }
      CHECK(text.empty());
    }
  }
}

// Only the selected faces are cut; one across the contact's end stays.
void test_a_wall_across_the_end_stays() {
  const TopoDS_Shape block = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 40.0, 50.0, 30.0).Shape();
  for (const bool open : {true, false}) {
    BRepBuilderAPI_Sewing sewing(1.0e-6);
    for (TopExp_Explorer it(block, TopAbs_FACE); it.More(); it.Next()) {
      GProp_GProps props;
      BRepGProp::SurfaceProperties(it.Current(), props);
      if (!open || props.CentreOfMass().Z() < 29.0) {
        sewing.Add(it.Current().Reversed());
      }
    }
    sewing.Perform();
    std::vector<g::Shape::NamedFace> names;
    std::string floor, wall;
    int i = 0;
    for (TopExp_Explorer it(sewing.SewedShape(), TopAbs_FACE); it.More(); it.Next()) {
      const std::string name = "F1:f" + std::to_string(i++);
      names.push_back({it.Current(), {name}});
      GProp_GProps props;
      BRepGProp::SurfaceProperties(it.Current(), props);
      floor = props.CentreOfMass().Z() < 0.1 ? name : floor;
      wall = props.CentreOfMass().X() < 0.1 ? name : wall;
    }
    const g::Shape shell(sewing.SewedShape(), names);
    g::FaceBlend blend = blend_of(shell, {floor}, shell, {wall}, 6.0);
    blend.trim = blend.stitch = true;
    const g::FaceBlendResult one = g::face_blend("F9", blend);
    CHECK(valid(*one.first));
    CHECK(one.first->face_count() == (open ? 6 : 7));
    // The two walls beside the blend keep their 40 by 30.
    CHECK_NEAR(sheet_area(one.first->occt()), 50.0 * (34.0 + 24.0 + 30.0 + 3.0 * kPi) + 2 * 1200.0 + (open ? 0.0 : 2000.0));
  }
}

void test_faces_almost_level() {
  const g::ShapePtr one = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), -100, 0, 0, 50, "F1:a");
  const auto other = [](double degrees) {
    const double t = degrees * kPi / 180.0;
    return plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(-std::sin(t), 0, std::cos(t)), gp_Dir(std::cos(t), 0, std::sin(t)), 0, 100, 0, 50, "F2:b");
  };
  for (const double degrees : {1.0, 0.5, 0.2}) {
    for (const double r : {20.0, 200.0, 2000.0}) {
      const g::ShapePtr b = other(degrees);
      const g::FaceBlendResult made = g::face_blend("F9", blend_of(*one, {"F1:a"}, *b, {"F2:b"}, r));
      CHECK_NEAR_TOL(sheet_area(made.blend->occt()), 50.0 * r * degrees * kPi / 180.0, 1.0e-6);
    }
  }
  for (const double degrees : {0.01, 0.0}) {
    const g::ShapePtr b = other(degrees);
    CHECK(refusal([&] { g::face_blend("F9", blend_of(*one, {"F1:a"}, *b, {"F2:b"}, 200.0)); }).find("almost without an angle") !=
          std::string::npos);
  }
}

// What the blend by itself is refused for is said with trimming too.
void test_trimming_hides_no_reason() {
  const g::ShapePtr floor = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 0, 60, 0, 80, "F1:a");
  const TopoDS_Shape block = BRepPrimAPI_MakeBox(gp_Pnt(10, 10, 0), 30.0, 30.0, 30.0).Shape();
  BRepBuilderAPI_Sewing sewing(1.0e-6);
  for (TopExp_Explorer it(block, TopAbs_FACE); it.More(); it.Next()) {
    GProp_GProps props;
    BRepGProp::SurfaceProperties(it.Current(), props);
    if (std::abs(props.CentreOfMass().X() - 10.0) < 0.1 || std::abs(props.CentreOfMass().Y() - 10.0) < 0.1) {
      sewing.Add(it.Current());
    }
  }
  sewing.Perform();
  const auto corner = std::make_shared<g::Shape>(
      sewing.SewedShape(), std::vector<g::Shape::NamedFace>{{TopExp_Explorer(sewing.SewedShape(), TopAbs_FACE).Current(), {"F3:s"}}});
  std::vector<g::Shape::NamedFace> names;
  std::vector<std::string> sharp;
  for (int f = 0; f < corner->face_count(); ++f) {
    sharp.push_back("F3:s" + std::to_string(f));
    names.push_back({corner->face(f), {sharp.back()}});
  }
  const g::Shape walls(sewing.SewedShape(), names);
  g::FaceBlend blend = blend_of(*floor, {"F1:a"}, walls, sharp, 4.0);
  for (const bool trim : {false, true}) {
    blend.trim = blend.stitch = trim;
    CHECK(refusal([&] { g::face_blend("F9", blend); }).find("meet at an angle") != std::string::npos);
  }
  // A contact on the face's own border.
  const g::ShapePtr wall = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0), 0, 80, 3, 50, "F2:b");
  blend = blend_of(*floor, {"F1:a"}, *wall, {"F2:b"}, 3.0);
  blend.trim = blend.stitch = true;
  CHECK(refusal([&] { g::face_blend("F9", blend); }).find("own border") != std::string::npos);
}

// An even law ends with the blend, also where the end is slanted: no sliver
// of a face past it.
void test_an_even_law_leaves_no_slivers() {
  const g::ShapePtr wave = sheet_of({part_of(waved(0, 80, 0, 60), 0, 80, 0, 60)}, {"F1:a"});
  const g::ShapePtr wall = plane_sheet(gp_Pnt(40, -10, 0), gp_Dir(1, 0, 0.25), gp_Dir(0, 1, 0), 0, 90, -5, 60, "F2:b");
  g::FaceBlend blend = blend_of(*wave, {"F1:a"}, *wall, {"F2:b"}, 7.0);
  blend.first.side = blend.second.side = g::BlendBallSide::Front;
  blend.radii = {{0.0, 5.0}, {1.0, 9.0}};
  CHECK(g::face_blend("F9", blend).blend->face_count() == 1);
  blend.radii = {{0.0, 5.0}, {0.5, 9.0}, {1.0, 6.0}};
  const g::FaceBlendResult two = g::face_blend("F9", blend);
  CHECK(two.blend->face_count() == 2);
  for (int f = 0; f < two.blend->face_count(); ++f) {
    CHECK(sheet_area(two.blend->face(f)) > 50.0);
  }
}

void test_refusals_in_words() {
  const g::ShapePtr floor = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0), 0, 60, 0, 80, "F1:a");
  const g::ShapePtr wall = plane_sheet(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0), gp_Dir(0, 1, 0), 0, 80, 10, 50, "F2:b");
  const auto says = [](const std::string& text, const char* words) {
    std::printf("  %s\n", text.substr(0, text.find('\n')).c_str());
    CHECK(text.find(words) != std::string::npos);
  };
  g::FaceBlend blend = blend_of(*floor, {"F1:a"}, *wall, {"F2:b"}, 70.0);
  says(refusal([&] { g::face_blend("F9", blend); }), "too large");
  blend.radii = {{0.0, 3.0}};
  says(refusal([&] { g::face_blend("F9", blend); }), "as far apart as its diameter or farther");
  blend.radii = {{0.0, 0.0}};
  says(refusal([&] { g::face_blend("F9", blend); }), "greater than zero");
  blend.radii = {{0.5, 11.0}, {0.2, 12.0}};
  says(refusal([&] { g::face_blend("F9", blend); }), "must rise");
  blend.radii = {{0.0, 12.0}};
  blend.rho = 1.0;
  says(refusal([&] { g::face_blend("F9", blend); }), "rho");
  blend.rho.reset();
  blend.stitch = true;
  says(refusal([&] { g::face_blend("F9", blend); }), "must be trimmed");
  blend.stitch = false;
  blend.first.faces = {"F1:nothing"};
  says(refusal([&] { g::face_blend("F9", blend); }), "no such face");
  // A sharp corner in a chain.
  const TopoDS_Shape block = BRepPrimAPI_MakeBox(gp_Pnt(10, 10, 0), 30.0, 30.0, 30.0).Shape();
  std::vector<g::Shape::NamedFace> names;
  std::vector<std::string> sharp;
  int i = 0;
  for (TopExp_Explorer it(block, TopAbs_FACE); it.More(); it.Next()) {
    const occ::handle<Geom_Plane> plane = occ::down_cast<Geom_Plane>(BRep_Tool::Surface(TopoDS::Face(it.Current())));
    names.push_back({it.Current(), {"F3:s" + std::to_string(i)}});
    if (std::abs(plane->Axis().Direction().Z()) < 0.5) {
      sharp.push_back("F3:s" + std::to_string(i));
    }
    ++i;
  }
  const g::Shape box(block, names);
  blend = blend_of(*floor, {"F1:a"}, box, sharp, 4.0);
  says(refusal([&] { g::face_blend("F9", blend); }), "meet at an angle");
  blend = blend_of(*floor, {"F1:a"}, box, {sharp[0]}, 4.0);
  // A face of a solid takes a blend beside it, but is not trimmed.
  look(*g::face_blend("F9", blend).blend, floor->occt(), box.face(box.find_faces(sharp[0])[0]), constant(4.0), "a solid's face");
  blend.trim = true;
  says(refusal([&] { g::face_blend("F9", blend); }), "only surface bodies are trimmed");
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(face_blend) {
  mitcad::geometry::enable_input_checks(true);
#define RUN(name) test::guarded(#name, test::name)
  RUN(test_two_planes_apart);
  RUN(test_a_radius_law);
  RUN(test_a_boss_on_a_plate_is_a_torus);
  RUN(test_freeform_faces);
  RUN(test_a_chain_of_faces);
  RUN(test_a_pipe_on_a_pipe);
  RUN(test_faces_of_one_body);
  RUN(test_wide_arcs_and_conics);
  RUN(test_ends_that_differ);
  RUN(test_sheets_through_themselves_are_refused);
  RUN(test_a_neck_on_plates_of_any_size);
  RUN(test_small_bosses_on_large_plates);
  RUN(test_round_a_box_with_rounded_uprights);
  RUN(test_walls_of_an_extrusion);
  RUN(test_conics_on_freeform_faces);
  RUN(test_a_wall_across_the_end_stays);
  RUN(test_faces_almost_level);
  RUN(test_trimming_hides_no_reason);
  RUN(test_an_even_law_leaves_no_slivers);
  RUN(test_refusals_in_words);
#undef RUN
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_face_blend: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
