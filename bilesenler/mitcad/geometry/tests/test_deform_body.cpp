// SPDX-License-Identifier: MIT
// Deform Body: points pulled, bends, twists, tapers and stretches. The
// results are measured here on their own: the distance of the faces from
// the exact image (a cylinder, a cone, the deformation written out again),
// volumes, normals across tangent edges, tolerances, names, neighbours.

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepAlgoAPI_Fuse.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepGProp.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakePrism.hxx>
#include <BRepPrimAPI_MakeRevol.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_Plane.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <gp_Ax2.hxx>

#include "border_measure.hpp"
#include "check.hpp"
#include "mitcad/geometry/deform_body.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/surfaces.hpp"

#include "bundled_test.hpp"

namespace test {
namespace {

namespace g = mitcad::geometry;
using Kind = g::Deformation::Kind;

g::ShapePtr named(const TopoDS_Shape& shape) {
  std::vector<g::Shape::NamedFace> names;
  int i = 0;
  for (TopExp_Explorer it(shape, TopAbs_FACE); it.More(); it.Next()) {
    names.push_back({it.Current(), {"F1:f" + std::to_string(i++)}});
  }
  return std::make_shared<g::Shape>(shape, names);
}

double solid_volume(const g::Shape& body) {
  GProp_GProps props;
  BRepGProp::VolumeProperties(body.occt(), props, 1.0e-9);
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

// Valid, the same faces, edges and vertices with the same names, faces
// joined as before, small tolerances.
void check_kept(const g::Shape& before, const g::Shape& after, const char* what) {
  if (!BRepCheck_Analyzer(after.occt()).IsValid()) {
    std::fprintf(stderr, "%s: not valid\n", what);
    ++failures;
  }
  CHECK(after.face_count() == before.face_count());
  CHECK(after.edge_count() == before.edge_count());
  CHECK(after.vertex_count() == before.vertex_count());
  for (int f = 0; f < std::min(after.face_count(), before.face_count()); ++f) {
    CHECK(after.face_names(f) == before.face_names(f));
    CHECK(after.face(f).Orientation() == before.face(f).Orientation());
  }
  for (int e = 0; e < std::min(after.edge_count(), before.edge_count()); ++e) {
    CHECK(after.edge_name(e) == before.edge_name(e));
  }
  CHECK(most_tolerance(after) < 0.01);
  std::size_t poles = 0;
  for (int f = 0; f < after.face_count(); ++f) {
    const occ::handle<Geom_BSplineSurface> s = occ::down_cast<Geom_BSplineSurface>(BRep_Tool::Surface(after.face(f)));
    if (!s.IsNull()) {
      poles = std::max(poles, static_cast<std::size_t>(s->NbUPoles()) * static_cast<std::size_t>(s->NbVPoles()));
    }
  }
  std::printf("  %s: %d faces, tolerance %.2g mm, at most %zu poles\n", what, after.face_count(), most_tolerance(after),
              poles);
}

// The largest distance of a point of the new faces from the exact image of
// the old faces' points at the same parameters (planes: to the new plane),
// and of normals from the image's.
struct Off {
  double gap = 0.0;
  double angle = 0.0;
};
Off off_image(const g::Shape& before, const g::Shape& after, const std::function<gp_Pnt(const gp_Pnt&)>& map) {
  Off off;
  for (int f = 0; f < before.face_count(); ++f) {
    TopLoc_Location location;
    const occ::handle<Geom_Surface> old = BRep_Tool::Surface(before.face(f));
    const occ::handle<Geom_Surface> now = BRep_Tool::Surface(after.face(f));
    const occ::handle<Geom_Plane> plane = occ::down_cast<Geom_Plane>(now);
    double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
    BRepTools::UVBounds(before.face(f), u0, u1, v0, v1);
    BRepTopAdaptor_FClass2d in(before.face(f), 1.0e-7);
    constexpr int kSteps = 61;
    for (int i = 0; i <= kSteps; ++i) {
      for (int j = 0; j <= kSteps; ++j) {
        const double u = u0 + (u1 - u0) * i / kSteps;
        const double v = v0 + (v1 - v0) * j / kSteps;
        if (in.Perform(gp_Pnt2d(u, v)) == TopAbs_OUT) {
          continue;
        }
        const gp_Pnt to = map(old->Value(u, v));
        const double h = 1.0e-4;
        const auto step = [&](double du, double dv) {
          return gp_Vec(map(old->Value(u - du, v - dv)), map(old->Value(u + du, v + dv)));
        };
        const gp_Vec exact = step(h, 0.0).Crossed(step(0.0, h));
        gp_Vec normal;
        if (!plane.IsNull()) {
          off.gap = std::max(off.gap, plane->Pln().Distance(to));
          normal = gp_Vec(plane->Pln().Axis().Direction());
        } else {
          gp_Pnt p;
          gp_Vec du, dv;
          now->D1(u, v, p, du, dv);
          off.gap = std::max(off.gap, p.Distance(to));
          normal = du.Crossed(dv);
        }
        if (exact.Magnitude() > 1.0e-12 && normal.Magnitude() > 1.0e-9) {
          off.angle = std::max(off.angle, exact.Angle(normal) * 180.0 / kPi);
        }
      }
    }
  }
  return off;
}

void check_image(const g::Shape& before, const g::Shape& after, const std::function<gp_Pnt(const gp_Pnt&)>& map,
                 const char* what, double gap = 1.0e-3) {
  const Off off = off_image(before, after, map);
  std::printf("  %s: off the exact image %.3g mm, normals %.3g deg\n", what, off.gap, off.angle);
  CHECK(off.gap < gap);
  CHECK(off.angle < 0.05);
}

// What makes a body of use: it is sewn and thickened as any sheet.
void check_usable(const g::ShapePtr& sheet) {
  const g::ShapePtr sewn = g::stitch({sheet.get()}, 0.0);
  CHECK(sewn && sewn->face_count() == sheet->face_count());
  const g::ShapePtr wall = g::thicken("F9", *sheet, 0.5, false);
  CHECK(wall && BRepCheck_Analyzer(wall->occt()).IsValid());
}

g::Deformation along(Kind kind, double amount, const gp_Ax1& axis = gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0))) {
  g::Deformation d;
  d.kind = kind;
  d.amount = amount;
  d.axis = axis;
  if (kind == Kind::Bend) {
    d.toward = gp_Dir(0, 0, 1);
  }
  return d;
}

std::string refusal(const std::function<void()>& work) {
  try {
    work();
  } catch (const std::exception& error) {
    return error.what();
  }
  return "";
}

g::ShapePtr plane_sheet(double length, double width) {
  return named(BRepBuilderAPI_MakeFace(gp_Pln(), 0.0, length, 0.0, width).Face());
}

void test_a_bent_plane_is_a_cylinder() {
  const g::ShapePtr sheet = plane_sheet(100.0, 30.0);
  const double angle = 1.5;
  const g::ShapePtr bent = g::deform_body(*sheet, along(Kind::Bend, angle));
  check_kept(*sheet, *bent, "a bent plane");
  check_usable(bent);
  // The cylinder of radius length / angle about the axis over the start.
  const double r = 100.0 / angle;
  const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(bent->face(0));
  double worst = 0.0;
  for (int i = 0; i <= 200; ++i) {
    for (int j = 0; j <= 20; ++j) {
      const gp_Pnt p = surface->Value(100.0 * i / 200, 30.0 * j / 20);
      worst = std::max(worst, std::abs(std::hypot(p.X(), p.Z() - r) - r));
    }
  }
  std::printf("  radius off by %.3g mm of %.6g\n", worst, r);
  CHECK(worst < 1.0e-4);
  // The neutral length.
  GProp_GProps area;
  BRepGProp::SurfaceProperties(bent->occt(), area, 1.0e-9);
  CHECK_NEAR(area.Mass(), 3000.0);
  for (int e = 0; e < 4; ++e) {
    GProp_GProps a, b;
    BRepGProp::LinearProperties(sheet->edge(e), a);
    BRepGProp::LinearProperties(bent->edge(e), b);
    CHECK_NEAR(a.Mass(), b.Mass());
  }
}

std::function<gp_Pnt(const gp_Pnt&)> bend_map(double from, double to, double angle) {
  return [=](const gp_Pnt& p) {
    const double r = (to - from) / angle;
    const double inside = std::clamp(p.X(), from, to) - from;
    const double rest = p.X() - from - inside;
    const double t = inside / r;
    return gp_Pnt(from + (r - p.Z()) * std::sin(t) + rest * std::cos(t), p.Y(),
                  r - (r - p.Z()) * std::cos(t) + rest * std::sin(t));
  };
}

void test_a_bent_box_stays_a_solid() {
  const g::ShapePtr box = named(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, -4), 100.0, 30.0, 8.0).Shape());
  const g::ShapePtr bent = g::deform_body(*box, along(Kind::Bend, 2.0));
  check_kept(*box, *bent, "a bent box");
  check_image(*box, *bent, bend_map(0.0, 100.0, 2.0), "a bent box");
  // The neutral plane is the middle: the volume stays.
  CHECK_NEAR_TOL(solid_volume(*bent), 24000.0, 1.0e-6);
  // The other way, the axis on a face.
  const g::ShapePtr back = g::deform_body(*box, along(Kind::Bend, -2.0));
  check_kept(*box, *back, "a box bent the other way");
  check_image(*box, *back, bend_map(0.0, 100.0, -2.0), "a box bent the other way");
}

void test_a_bend_in_part_of_a_body() {
  const g::ShapePtr box = named(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, -4), 100.0, 30.0, 8.0).Shape());
  g::Deformation d = along(Kind::Bend, 1.0);
  d.range = {{30.0, 70.0}};
  const g::ShapePtr bent = g::deform_body(*box, d);
  check_kept(*box, *bent, "a box bent in its middle");
  check_image(*box, *bent, bend_map(30.0, 70.0, 1.0), "a box bent in its middle");
  CHECK_NEAR_TOL(solid_volume(*bent), 24000.0, 1.0e-6);
  // Softly, in a plate with a hole and round corners.
  BRepAlgoAPI_Cut cut(box->occt(), BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(50, 15, -10), gp_Dir(0, 0, 1)), 7.0, 20.0).Shape());
  const g::ShapePtr plate = named(cut.Shape());
  d.smooth = true;
  const g::ShapePtr soft = g::deform_body(*plate, d);
  check_kept(*plate, *soft, "a plate with a hole bent softly");
  CHECK_NEAR_TOL(solid_volume(*soft), solid_volume(*plate), 1.0e-5);
}

void test_a_tapered_cylinder_is_a_cone() {
  const g::ShapePtr rod = named(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), 20.0, 60.0).Shape());
  const g::ShapePtr cone = g::deform_body(*rod, along(Kind::Taper, 0.5));
  check_kept(*rod, *cone, "a tapered cylinder");
  check_image(*rod, *cone,
              [](const gp_Pnt& p) {
                const double k = 1.0 - 0.5 * p.X() / 60.0;
                return gp_Pnt(p.X(), p.Y() * k, p.Z() * k);
              },
              "a tapered cylinder", 1.0e-4);
  CHECK_NEAR(solid_volume(*cone), kPi * 60.0 / 3.0 * (400.0 + 200.0 + 100.0));
  // A box's walls lean and stay planes.
  const g::ShapePtr box = named(BRepPrimAPI_MakeBox(gp_Pnt(0, -10, -10), 50.0, 20.0, 20.0).Shape());
  const g::ShapePtr wedge = g::deform_body(*box, along(Kind::Taper, 0.4));
  check_kept(*box, *wedge, "a tapered box");
  for (int f = 0; f < wedge->face_count(); ++f) {
    CHECK(!occ::down_cast<Geom_Plane>(BRep_Tool::Surface(wedge->face(f))).IsNull());
  }
  CHECK_NEAR(solid_volume(*wedge), 50.0 / 3.0 * (400.0 + 160.0 + 64.0));
}

std::function<gp_Pnt(const gp_Pnt&)> twist_map(double length, double angle) {
  return [=](const gp_Pnt& p) {
    const double t = angle * p.X() / length;
    return gp_Pnt(p.X(), p.Y() * std::cos(t) - p.Z() * std::sin(t), p.Y() * std::sin(t) + p.Z() * std::cos(t));
  };
}

void test_a_twist_keeps_the_volume() {
  const g::ShapePtr box = named(BRepPrimAPI_MakeBox(gp_Pnt(0, -10, -10), 80.0, 20.0, 20.0).Shape());
  const g::ShapePtr twisted = g::deform_body(*box, along(Kind::Twist, kPi));
  check_kept(*box, *twisted, "a twisted box");
  check_image(*box, *twisted, twist_map(80.0, kPi), "a twisted box");
  CHECK_NEAR_TOL(solid_volume(*twisted), 32000.0, 1.0e-6);
  // With round edges and a hole across.
  BRepFilletAPI_MakeFillet fillet(box->occt());
  for (TopExp_Explorer it(box->occt(), TopAbs_EDGE); it.More(); it.Next()) {
    fillet.Add(3.0, TopoDS::Edge(it.Current()));
  }
  BRepAlgoAPI_Cut cut(fillet.Shape(), BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(40, 0, -20), gp_Dir(0, 0, 1)), 5.0, 40.0).Shape());
  const g::ShapePtr round = named(cut.Shape());
  const g::ShapePtr turned = g::deform_body(*round, along(Kind::Twist, 1.2));
  check_kept(*round, *turned, "a rounded block with a hole, twisted");
  check_image(*round, *turned, twist_map(80.0, 1.2), "a rounded block, twisted");
  std::printf("  volume %.9g against %.9g\n", solid_volume(*turned), solid_volume(*round));
  CHECK_NEAR_TOL(solid_volume(*turned), solid_volume(*round), 1.0e-5);
}

void test_a_stretch() {
  const g::ShapePtr ball = named(BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, 0), 15.0).Shape());
  const g::ShapePtr egg = g::deform_body(*ball, along(Kind::Stretch, 1.6));
  check_kept(*ball, *egg, "a stretched ball");
  check_image(*ball, *egg, [](const gp_Pnt& p) { return gp_Pnt(-15.0 + (p.X() + 15.0) * 1.6, p.Y(), p.Z()); },
              "a stretched ball");
  CHECK_NEAR(solid_volume(*egg), 1.6 * 4.0 / 3.0 * kPi * 3375.0);
}

void test_a_pull_leaves_the_rest() {
  const g::ShapePtr box = named(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 100.0, 80.0, 20.0).Shape());
  g::Deformation d;
  d.pulls = {{gp_Pnt(50, 40, 20), gp_Vec(0, 0, 8), 19.0, g::PullFalloff::Smooth}};
  const g::ShapePtr pulled = g::deform_body(*box, d);
  check_kept(*box, *pulled, "a pulled box");
  const auto map = [](const gp_Pnt& p) {
    const double t = std::min(1.0, p.Distance(gp_Pnt(50, 40, 20)) / 19.0);
    return gp_Pnt(p.X(), p.Y(), p.Z() + 8.0 * (1.0 - t * t * t * (10.0 - 15.0 * t + 6.0 * t * t)));
  };
  check_image(*box, *pulled, map, "a pulled box");
  // Five faces are the old ones on the old surfaces.
  int same = 0;
  for (int f = 0; f < 6; ++f) {
    same += BRep_Tool::Surface(pulled->face(f)) == BRep_Tool::Surface(box->face(f)) ? 1 : 0;
  }
  CHECK(same == 5);
  // Outside the radius the pulled face is where it was.
  double off = 0.0;
  for (int f = 0; f < 6; ++f) {
    const occ::handle<Geom_Surface> was = BRep_Tool::Surface(box->face(f));
    const occ::handle<Geom_Surface> now = BRep_Tool::Surface(pulled->face(f));
    double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
    BRepTools::UVBounds(box->face(f), u0, u1, v0, v1);
    for (int i = 0; i <= 150; ++i) {
      for (int j = 0; j <= 150; ++j) {
        const double u = u0 + (u1 - u0) * i / 150, v = v0 + (v1 - v0) * j / 150;
        if (was->Value(u, v).Distance(gp_Pnt(50, 40, 20)) > 19.0) {
          off = std::max(off, was->Value(u, v).Distance(now->Value(u, v)));
        }
      }
    }
  }
  std::printf("  moved outside the radius: %.3g mm\n", off);
  CHECK(off < 1.0e-4);
  // Over an edge and a corner, by two points at once.
  d.pulls = {{gp_Pnt(100, 40, 20), gp_Vec(4, 0, 6), 25.0, g::PullFalloff::Round},
             {gp_Pnt(0, 0, 20), gp_Vec(-3, -3, 3), 30.0, g::PullFalloff::Sharp}};
  const g::ShapePtr two = g::deform_body(*box, d);
  check_kept(*box, *two, "a box pulled at an edge and a corner");
}

void test_a_freeform_sheet_of_joined_faces() {
  const occ::handle<Geom_BSplineSurface> wave = waved(0, 80, 0, 60);
  const g::ShapePtr whole = sheet_of({trimmed(wave, {gp_Pnt2d(2, 3), gp_Pnt2d(75, 8), gp_Pnt2d(70, 55), gp_Pnt2d(6, 50)})}, {"F1:a"});
  g::Deformation twist = along(Kind::Twist, 0.8);
  const g::ShapePtr turned = g::deform_body(*whole, twist);
  check_kept(*whole, *turned, "a trimmed wave twisted");
  check_usable(turned);
  // A tube of a side and two caps opened: two faces joined smoothly.
  const TopoDS_Shape block = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 60.0, 40.0, 30.0).Shape();
  BRepFilletAPI_MakeFillet fillet(block);
  fillet.Add(8.0, edge_near(block, gp_Pnt(30, 0, 30)));
  const g::ShapePtr body = named(fillet.Shape());
  g::Deformation d;
  d.pulls = {{gp_Pnt(30, 4, 28), gp_Vec(0, -3, 5), 26.0, g::PullFalloff::Smooth}};
  const g::ShapePtr pulled = g::deform_body(*body, d);
  check_kept(*body, *pulled, "a rounded edge pulled");
  // The faces that were tangent still are.
  double worst = 0.0;
  for (int e = 0; e < pulled->edge_count(); ++e) {
    const std::array<int, 2> f = pulled->edge_faces(e);
    if (!BRep_Tool::HasContinuity(body->edge(e), body->face(f[0]), body->face(f[1])) ||
        BRep_Tool::Continuity(body->edge(e), body->face(f[0]), body->face(f[1])) == GeomAbs_C0) {
      continue;
    }
    Measured m;
    measure(m, pulled->face(f[0]), pulled->face(f[1]), pulled->edge(e));
    CHECK(m.gap < 1.0e-3);
    worst = std::max(worst, m.angle);
  }
  std::printf("  tangent faces after the pull: %.3g deg\n", worst);
  CHECK(worst < 0.05);
}

void test_a_kept_region_stays() {
  const g::ShapePtr box = named(BRepPrimAPI_MakeBox(gp_Pnt(0, -10, -5), 120.0, 20.0, 10.0).Shape());
  g::Deformation d = along(Kind::Bend, 0.6);
  d.kept = {{gp_Pnt(-1, -11, -20), gp_Pnt(30, 11, 20), 40.0}};
  const g::ShapePtr bent = g::deform_body(*box, d);
  check_kept(*box, *bent, "a bend with a kept end");
  double off = 0.0;
  double far = 0.0;
  for (int f = 0; f < 6; ++f) {
    if (!occ::down_cast<Geom_Plane>(BRep_Tool::Surface(bent->face(f))).IsNull()) {
      continue;
    }
    const occ::handle<Geom_Surface> was = BRep_Tool::Surface(box->face(f));
    const occ::handle<Geom_Surface> now = BRep_Tool::Surface(bent->face(f));
    double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
    BRepTools::UVBounds(box->face(f), u0, u1, v0, v1);
    for (int i = 0; i <= 200; ++i) {
      for (int j = 0; j <= 10; ++j) {
        const double u = u0 + (u1 - u0) * i / 200, v = v0 + (v1 - v0) * j / 10;
        const gp_Pnt p = was->Value(u, v);
        const double by = p.Distance(now->Value(u, v));
        if (p.X() <= 30.0) {
          off = std::max(off, by);
        }
        far = std::max(far, by);
      }
    }
  }
  std::printf("  kept within %.3g mm, moved up to %.3g mm\n", off, far);
  CHECK(off < 1.0e-4);
  CHECK(far > 20.0);
}

// A pull along a sheet folds it past an offset of its radius / the steepest
// slope of its falloff, however small it is against the sheet and wherever
// it lies between the places looked at.
void test_small_pulls_fold_where_they_should() {
  const g::ShapePtr sheet = plane_sheet(1000.0, 1000.0);
  const g::ShapePtr plate = named(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, -10), 1000.0, 1000.0, 10.0).Shape());
  g::Deformation d;
  for (const double radius : {5.0, 30.0}) {
    for (const auto& [falloff, slope] : {std::pair(g::PullFalloff::Smooth, 1.875), std::pair(g::PullFalloff::Round, 2.3947),
                                         std::pair(g::PullFalloff::Sharp, 2.5487)}) {
      for (const gp_Dir& along : {gp_Dir(1, 0, 0), gp_Dir(0.6, -0.8, 0)}) {
        for (const g::ShapePtr& body : {sheet, plate}) {
          for (const double share : {0.99, 1.01}) {
            d.pulls = {{gp_Pnt(437.3, 211.9, 0), gp_Vec(along) * (share * radius / slope), radius, falloff}};
            const bool folds = refusal([&] { g::deform_body(*body, d); }).find("folds the body over") != std::string::npos;
            CHECK(folds == (share > 1.0));
          }
        }
      }
    }
  }
  // Beside a trimmed sheet's hole nothing is refused for what is cut away.
  const g::ShapePtr ring = named(BRepAlgoAPI_Cut(sheet->occt(), BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(437.3, 211.9, -5), gp_Dir(0, 0, 1)), 4.9, 10.0).Shape()).Shape());
  d.pulls = {{gp_Pnt(437.3, 211.9, 0), gp_Vec(4, 0, 0), 5.0, g::PullFalloff::Smooth}};
  CHECK(refusal([&] { g::deform_body(*ring, d); }).empty());
}

// The straight ends beside a bend of more than half a turn.
void test_ends_that_cross_are_refused() {
  const auto rod = [](double length) { return named(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), 2.0, length).Shape()); };
  const auto bent = [](const g::ShapePtr& body, double degrees, double from, double to) {
    g::Deformation d = along(Kind::Bend, degrees * kPi / 180.0);
    d.range = {{from, to}};
    const std::string text = refusal([&] { check_kept(*body, *g::deform_body(*body, d), "a rod bent far"); });
    std::printf("  %g degrees: %s\n", degrees, text.substr(0, text.find('\n')).c_str());
    return text;
  };
  const char* words = "pass through each other";
  CHECK(bent(rod(200.0), 180.0, 80.0, 120.0).empty());
  CHECK(bent(rod(200.0), 270.0, 80.0, 120.0).find(words) != std::string::npos);
  CHECK(bent(rod(200.0), -270.0, 80.0, 120.0).find(words) != std::string::npos);
  CHECK(bent(rod(200.0), 300.0, 80.0, 120.0).find(words) != std::string::npos);
  // Short ends stay clear, and so does a ring that does not quite close.
  CHECK(bent(rod(50.0), 270.0, 5.0, 45.0).empty());
  CHECK(bent(rod(200.0), 340.0, 0.0, 200.0).empty());
  // A sheet, and a plate whose sides are planes that lie on themselves.
  CHECK(bent(plane_sheet(200.0, 30.0), 270.0, 80.0, 120.0).find(words) != std::string::npos);
  CHECK(bent(named(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, -1), 200.0, 30.0, 2.0).Shape()), 270.0, 80.0, 120.0).find(words) !=
        std::string::npos);
  // The same sheet's ends passing beside each other: one half is cut away on
  // each side.
  BRepAlgoAPI_Cut left(plane_sheet(200.0, 30.0)->occt(), BRepPrimAPI_MakeBox(gp_Pnt(-1, 14, -1), 81.0, 17.0, 2.0).Shape());
  BRepAlgoAPI_Cut both(left.Shape(), BRepPrimAPI_MakeBox(gp_Pnt(120, -1, -1), 81.0, 17.0, 2.0).Shape());
  CHECK(bent(named(both.Shape()), 270.0, 80.0, 120.0).empty());
}

// The two ends of an extrusion are one shape at two places, and so are the
// copies of a pattern: each is made anew by itself.
void test_shapes_at_several_places() {
  const gp_Ax1 up(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1));
  const auto shares = [](const g::Shape& body) {
    for (int a = 0; a < body.face_count(); ++a) {
      for (int b = 0; b < a; ++b) {
        if (body.face(a).IsPartner(body.face(b))) {
          return true;
        }
      }
    }
    return false;
  };
  const TopoDS_Face base = BRepBuilderAPI_MakeFace(gp_Pln(), -10.0, 10.0, -6.0, 6.0).Face();
  const TopoDS_Shape prism = BRepPrimAPI_MakePrism(base, gp_Vec(0, 0, 60)).Shape();
  const TopoDS_Shape bored =
      BRepAlgoAPI_Cut(prism, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, -20, 30), gp_Dir(0, 1, 0)), 2.5, 40.0).Shape()).Shape();
  const TopoDS_Face strip = BRepBuilderAPI_MakeFace(gp_Pln(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0), gp_Dir(1, 0, 0))), 5.0, 9.0, -30.0, 0.0).Face();
  const TopoDS_Shape part = BRepPrimAPI_MakeRevol(strip, up, 2.0 * kPi / 3.0).Shape();
  for (const auto& [shape, what] : {std::pair(prism, "an extrusion"), std::pair(bored, "a bored extrusion"), std::pair(part, "a part turn")}) {
    const g::ShapePtr body = named(shape);
    CHECK(shares(*body) || shape.IsSame(bored));
    const double volume = solid_volume(*body);
    for (const auto& [kind, amount, times] : {std::tuple(Kind::Twist, 40.0 * kPi / 180.0, 1.0), std::tuple(Kind::Stretch, 1.5, 1.5),
                                              std::tuple(Kind::Taper, 0.8, (1.0 + 0.8 + 0.64) / 3.0), std::tuple(Kind::Bend, 40.0 * kPi / 180.0, 0.0)}) {
      g::Deformation d = along(kind, amount, up);
      if (kind == Kind::Bend) {
        d.toward = gp_Dir(1, 0, 0);
      }
      const g::ShapePtr result = g::deform_body(*body, d);
      check_kept(*body, *result, what);
      if (times > 0.0 && (kind != Kind::Taper || !shape.IsSame(bored))) {
        CHECK_NEAR_TOL(solid_volume(*result), times * volume, 1.0e-5);
      }
    }
  }
  // Copies beside each other in one body.
  const TopoDS_Shape one = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 10.0, 10.0, 40.0).Solid();
  gp_Trsf aside;
  aside.SetTranslation(gp_Vec(30, 0, 0));
  TopoDS_Compound two;
  BRep_Builder builder;
  builder.MakeCompound(two);
  builder.Add(two, one);
  builder.Add(two, one.Moved(TopLoc_Location(aside)));
  const g::ShapePtr both = named(two);
  const g::ShapePtr longer = g::deform_body(*both, along(Kind::Stretch, 1.5, up));
  check_kept(*both, *longer, "two copies");
  CHECK_NEAR_TOL(solid_volume(*longer), 12000.0, 1.0e-6);
  double farthest = 0.0;
  for (int v = 0; v < longer->vertex_count(); ++v) {
    farthest = std::max(farthest, BRep_Tool::Pnt(longer->vertex(v)).X());
  }
  CHECK_NEAR(farthest, 40.0);
}

// Two fins 5 mm apart on a plate of 1000 mm, one pulled through the other,
// which is kept: close against the body's size, but no joint.
void test_close_parts_that_cross_are_refused() {
  const auto fins = [](double length) {
    const TopoDS_Shape plate = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, -5), length, 60.0, 5.0).Shape();
    const TopoDS_Shape one = BRepAlgoAPI_Fuse(plate, BRepPrimAPI_MakeBox(gp_Pnt(0.5 * length - 1, 0, -1), 1.0, 60.0, 21.0).Shape()).Shape();
    return named(BRepAlgoAPI_Fuse(one, BRepPrimAPI_MakeBox(gp_Pnt(0.5 * length + 5, 0, -1), 1.0, 60.0, 21.0).Shape()).Shape());
  };
  for (const double length : {100.0, 1000.0, 4000.0}) {
    const g::ShapePtr body = fins(length);
    const double x = 0.5 * length;
    g::Deformation d;
    d.kept = {{gp_Pnt(x + 5, -10, -10), gp_Pnt(x + 15, 100, 100), 1.0}};
    d.pulls = {{gp_Pnt(x, 30, 20), gp_Vec(11, 0, 0), 19.0, g::PullFalloff::Smooth}};
    CHECK(refusal([&] { g::deform_body(*body, d); }).find("pass through each other") != std::string::npos);
    // Not as far as the other fin.
    d.pulls.front().offset = gp_Vec(3, 0, 0);
    const g::ShapePtr clear = g::deform_body(*body, d);
    check_kept(*body, *clear, "two fins that stay apart");
    CHECK(clear->notes().empty());
  }
}

void test_refusals_in_words() {
  const g::ShapePtr box = named(BRepPrimAPI_MakeBox(gp_Pnt(0, -10, -5), 100.0, 20.0, 10.0).Shape());
  const auto says = [](const std::string& text, const char* words) {
    std::printf("  %s\n", text.substr(0, text.find('\n')).c_str());
    CHECK(text.find(words) != std::string::npos);
  };
  // R = 100/6 = 16.7: a body reaching 20 toward the inside folds.
  const g::ShapePtr thick = named(BRepPrimAPI_MakeBox(gp_Pnt(0, -10, 0), 100.0, 20.0, 20.0).Shape());
  says(refusal([&] { g::deform_body(*thick, along(Kind::Bend, 6.0)); }), "folds the body over");
  g::Deformation d;
  d.pulls = {{gp_Pnt(50, 0, 5), gp_Vec(0, 0, -9), 8.0, g::PullFalloff::Smooth}};
  says(refusal([&] { g::deform_body(*box, d); }), "folds the body over");
  d = along(Kind::Twist, 1.0);
  d.range = {{20.0, 60.0}};
  says(refusal([&] { g::deform_body(*box, d); }), "crease the faces");
  d.smooth = true;
  check_kept(*box, *g::deform_body(*box, d), "a soft twist within a box");
  says(refusal([&] { g::deform_body(*box, along(Kind::Bend, 7.0)); }), "less than a full turn");
  says(refusal([&] { g::deform_body(*box, along(Kind::Taper, 0.0)); }), "greater than zero");
  d = along(Kind::Bend, 1.0);
  d.toward = gp_Dir(1, 0, 0);
  says(refusal([&] { g::deform_body(*box, d); }), "across it");
  says(refusal([&] { g::deform_body(*box, g::Deformation{}); }), "no point is pulled");
  d = along(Kind::Twist, 1.0);
  d.range = {{200.0, 260.0}};
  says(refusal([&] { g::deform_body(*box, d); }), "does not reach");
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(deform_body) {
  mitcad::geometry::enable_input_checks(true);
#define RUN(name) test::guarded(#name, test::name)
  RUN(test_a_bent_plane_is_a_cylinder);
  RUN(test_a_bent_box_stays_a_solid);
  RUN(test_a_bend_in_part_of_a_body);
  RUN(test_a_tapered_cylinder_is_a_cone);
  RUN(test_a_twist_keeps_the_volume);
  RUN(test_a_stretch);
  RUN(test_a_pull_leaves_the_rest);
  RUN(test_a_freeform_sheet_of_joined_faces);
  RUN(test_a_kept_region_stays);
  RUN(test_small_pulls_fold_where_they_should);
  RUN(test_ends_that_cross_are_refused);
  RUN(test_shapes_at_several_places);
  RUN(test_close_parts_that_cross_are_refused);
  RUN(test_refusals_in_words);
#undef RUN
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_deform_body: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
