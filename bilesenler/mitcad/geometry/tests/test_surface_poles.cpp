// SPDX-License-Identifier: MIT
// Edit Surface and Rebuild Surface: a face's control net read, moved and
// refitted. The results are measured here on their own: points of the new
// face projected onto the old surface, points of the old borders onto the
// new ones, normals and mean curvatures at the borders.

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <functional>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepBuilderAPI_Copy.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepLib.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepTools.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <Geom2d_Circle.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom2d_Line.hxx>
#include <GeomAPI_ProjectPointOnCurve.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomLProp_SLProps.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_ConicalSurface.hxx>
#include <Geom_CylindricalSurface.hxx>
#include <Geom_OffsetSurface.hxx>
#include <Geom_Plane.hxx>
#include <Geom_SphericalSurface.hxx>
#include <Geom_SurfaceOfLinearExtrusion.hxx>
#include <Geom_SurfaceOfRevolution.hxx>
#include <Geom_ToroidalSurface.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <NCollection_IndexedDataMap.hxx>
#include <NCollection_List.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Ax1.hxx>
#include <gp_Ax2d.hxx>
#include <gp_Ax3.hxx>

#include "check.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "mitcad/geometry/query.hpp"
#include "mitcad/geometry/surface_poles.hpp"
#include "mitcad/geometry/surfaces.hpp"

#include "bundled_test.hpp"

namespace test {
namespace {

namespace g = mitcad::geometry;
using g::BorderHold;

constexpr double kGap = 1.0e-3;    // G0, mm
constexpr double kAngle = 0.05;    // G1, degrees
constexpr double kDegrees = 180.0 / kPi;

g::ShapePtr sheet_of(const std::vector<TopoDS_Face>& faces) {
  BRep_Builder builder;
  TopoDS_Shell shell;
  builder.MakeShell(shell);
  std::vector<g::Shape::NamedFace> names;
  for (std::size_t i = 0; i < faces.size(); ++i) {
    builder.Add(shell, faces[i]);
    names.push_back({faces[i], {"F2:side(c" + std::to_string(i + 1) + ")"}});
  }
  return std::make_shared<g::Shape>(shell, names);
}

g::ShapePtr sheet_of(const occ::handle<Geom_Surface>& surface, double u1, double u2, double v1, double v2) {
  return sheet_of({BRepBuilderAPI_MakeFace(surface, u1, u2, v1, v2, 1.0e-7).Face()});
}

// A freely curved cubic surface over about 60 by 40 mm: 3 patches in u, 2
// in v, curved both ways, on knots of its own.
occ::handle<Geom_BSplineSurface> wave() {
  NCollection_Array2<gp_Pnt> poles(1, 6, 1, 5);
  for (int i = 1; i <= 6; ++i) {
    for (int j = 1; j <= 5; ++j) {
      const double x = 12.0 * (i - 1);
      const double y = 10.0 * (j - 1);
      poles(i, j) = gp_Pnt(x + 0.8 * std::sin(j), y + 0.5 * std::cos(2.0 * i),
                           6.0 * std::sin(x / 17.0) * std::cos(y / 15.0) + 0.02 * x * y / 10.0);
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

// A freely curved Bezier surface of degree 6 by 5 over the same place.
g::ShapePtr swell_sheet() {
  NCollection_Array2<gp_Pnt> poles(1, 7, 1, 6);
  for (int i = 1; i <= 7; ++i) {
    for (int j = 1; j <= 6; ++j) {
      const double x = 10.0 * (i - 1);
      const double y = 8.0 * (j - 1);
      poles(i, j) = gp_Pnt(x + 0.8 * std::sin(j), y + 0.5 * std::cos(2.0 * i),
                           14.0 * std::sin(x / 14.0) * std::cos(y / 13.0) + 0.02 * x * y / 10.0);
    }
  }
  NCollection_Array1<double> knots(1, 2);
  knots(1) = 0.0, knots(2) = 1.0;
  NCollection_Array1<int> mu(1, 2);
  mu(1) = 7, mu(2) = 7;
  NCollection_Array1<int> mv(1, 2);
  mv(1) = 6, mv(2) = 6;
  return sheet_of(new Geom_BSplineSurface(poles, knots, knots, mu, mv, 6, 5), 0.0, 1.0, 0.0, 1.0);
}

g::ShapePtr wave_sheet() { return sheet_of(wave(), 0.0, 3.0, 0.0, 2.0); }

// The wave with a round hole in its middle and one oblique outer side.
g::ShapePtr trimmed_wave() {
  const occ::handle<Geom_BSplineSurface> surface = wave();
  const std::array<gp_Pnt2d, 4> corners{gp_Pnt2d(0.2, 0.15), gp_Pnt2d(2.8, 0.3), gp_Pnt2d(2.5, 1.85), gp_Pnt2d(0.3, 1.7)};
  BRepBuilderAPI_MakeWire outer;
  for (std::size_t i = 0; i < 4; ++i) {
    const gp_Pnt2d a = corners[i];
    const gp_Pnt2d b = corners[(i + 1) % 4];
    const occ::handle<Geom2d_Line> line = new Geom2d_Line(a, gp_Dir2d(gp_Vec2d(a, b)));
    outer.Add(BRepBuilderAPI_MakeEdge(line, surface, 0.0, a.Distance(b)).Edge());
  }
  const occ::handle<Geom2d_Circle> round = new Geom2d_Circle(gp_Ax2d(gp_Pnt2d(1.5, 1.0), gp_Dir2d(1, 0)), 0.3);
  const TopoDS_Wire hole = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(round, surface).Edge()).Wire();
  BRepBuilderAPI_MakeFace face(surface, outer.Wire(), true);
  face.Add(TopoDS::Wire(hole.Reversed()));
  TopoDS_Face made = face.Face();
  BRepLib::BuildCurves3d(made, 1.0e-7);
  BRepLib::SameParameter(made, 1.0e-7);
  return sheet_of({made});
}

g::PoleMove move(int u, int v, const gp_Vec& by, double radius = 0.0, bool linear = false) {
  g::PoleMove out;
  out.u = u;
  out.v = v;
  out.offset = by;
  out.radius = radius;
  out.linear = linear;
  return out;
}

g::SurfaceEdit edit_of(const g::Shape& body, std::vector<g::PoleMove> moves, g::BorderHolds locks = {},
                       std::optional<g::NetFit> rebuild = std::nullopt, const std::string& face = "") {
  g::SurfaceEdit edit;
  edit.rebuild = rebuild;
  edit.locks = locks;
  const g::SurfacePoles net = g::surface_poles(body, face, edit);
  edit.u_count = net.u_count;
  edit.v_count = net.v_count;
  edit.moves = std::move(moves);
  return edit;
}

TopoDS_Face face_of(const g::Shape& body) { return body.face(0); }

bool valid(const g::Shape& body) { return BRepCheck_Analyzer(body.occt()).IsValid(); }

double area(const TopoDS_Shape& shape) {
  GProp_GProps props;
  BRepGProp::SurfaceProperties(shape, props, 1.0e-6);
  return props.Mass();
}

int free_edges(const g::Shape& body) {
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

// Points over the face's parameter range, inside its trims when asked.
std::vector<gp_Pnt> points_of(const TopoDS_Face& face, int steps) {
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  BRepTools::UVBounds(face, u1, u2, v1, v2);
  const BRepAdaptor_Surface surface(face);
  std::vector<gp_Pnt> out;
  for (int i = 0; i <= steps; ++i) {
    for (int j = 0; j <= steps; ++j) {
      out.push_back(surface.Value(u1 + (u2 - u1) * i / steps, v1 + (v2 - v1) * j / steps));
    }
  }
  return out;
}

struct Beside {
  double gap = 0.0;
  gp_Vec normal;
  double mean = 0.0; // mean curvature
  bool regular = false;
};

// The surface of `face` at the point nearest `p` (over the whole surface).
Beside beside(const TopoDS_Face& face, const gp_Pnt& p) {
  const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(face);
  GeomAPI_ProjectPointOnSurf project(p, surface, 1.0e-10);
  Beside out;
  if (project.NbPoints() == 0) {
    // The nearest point lies on the surface's border.
    double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
    surface->Bounds(u1, u2, v1, v2);
    out.gap = 1.0e9;
    double u = u1;
    double v = v1;
    const auto on = [&](const occ::handle<Geom_Curve>& curve, bool iso_u, double value) {
      GeomAPI_ProjectPointOnCurve near(p, curve);
      const auto take = [&](double t) {
        const double d = curve->Value(t).Distance(p);
        if (d < out.gap) {
          out.gap = d;
          u = iso_u ? value : t;
          v = iso_u ? t : value;
        }
      };
      if (near.NbPoints() > 0) {
        take(near.LowerDistanceParameter());
      }
      take(curve->FirstParameter());
      take(curve->LastParameter());
    };
    on(surface->UIso(u1), true, u1);
    on(surface->UIso(u2), true, u2);
    on(surface->VIso(v1), false, v1);
    on(surface->VIso(v2), false, v2);
    GeomLProp_SLProps props(surface, u, v, 2, 1.0e-9);
    out.regular = props.IsNormalDefined() && props.IsCurvatureDefined();
    if (out.regular) {
      out.normal = gp_Vec(props.Normal());
      out.mean = props.MeanCurvature();
    }
    return out;
  }
  out.gap = project.LowerDistance();
  double u = 0, v = 0;
  project.LowerDistanceParameters(u, v);
  GeomLProp_SLProps props(surface, u, v, 2, 1.0e-9);
  out.regular = props.IsNormalDefined() && props.IsCurvatureDefined();
  if (out.regular) {
    out.normal = gp_Vec(props.Normal());
    out.mean = props.MeanCurvature();
  }
  return out;
}

// The largest distance of the points of `from` from the surface of `to`.
double distance(const TopoDS_Face& from, const TopoDS_Face& to, int steps = 40) {
  double worst = 0.0;
  for (const gp_Pnt& p : points_of(from, steps)) {
    worst = std::max(worst, beside(to, p).gap);
  }
  return worst;
}

struct Border {
  double gap = 0.0;       // from the edges of the new face
  double angle = 0.0;     // degrees
  double curvature = 0.0; // the difference as a share of what may differ (1 %, or 1e-4 / size)
};

// The borders of `was` whose middle `chosen` takes, on `is`: how far they
// lie from its edges, and how its normals and curvatures differ there.
Border border(const TopoDS_Face& was, const TopoDS_Face& is, const std::function<bool(const gp_Pnt&)>& chosen,
              double size = 70.0) {
  Border out;
  for (TopExp_Explorer it(was, TopAbs_EDGE); it.More(); it.Next()) {
    const TopoDS_Edge edge = TopoDS::Edge(it.Current());
    if (BRep_Tool::Degenerated(edge) || BRep_Tool::IsClosed(edge, was)) {
      continue;
    }
    const BRepAdaptor_Curve curve(edge);
    const auto at = [&](double t) {
      return curve.Value(curve.FirstParameter() + (curve.LastParameter() - curve.FirstParameter()) * t);
    };
    if (!chosen(at(0.5))) {
      continue;
    }
    for (int i = 0; i <= 100; ++i) {
      const gp_Pnt p = at(i / 100.0);
      double gap = 1.0e9;
      for (TopExp_Explorer other(is, TopAbs_EDGE); other.More(); other.Next()) {
        const TopoDS_Edge& candidate = TopoDS::Edge(other.Current());
        if (BRep_Tool::Degenerated(candidate)) {
          continue;
        }
        double first = 0, last = 0;
        const occ::handle<Geom_Curve> line = BRep_Tool::Curve(candidate, first, last);
        gap = std::min({gap, line->Value(first).Distance(p), line->Value(last).Distance(p)});
        GeomAPI_ProjectPointOnCurve near(p, line, first, last);
        if (near.NbPoints() > 0) {
          gap = std::min(gap, near.LowerDistance());
        }
      }
      out.gap = std::max(out.gap, gap);
      const Beside a = beside(was, p);
      const Beside b = beside(is, p);
      if (a.regular && b.regular) {
        double angle = a.normal.Angle(b.normal);
        double mean = b.mean;
        if (angle > 0.5 * kPi) {
          angle = kPi - angle;
          mean = -mean;
        }
        out.angle = std::max(out.angle, angle * kDegrees);
        const double may = std::max(0.01 * std::max(std::abs(a.mean), std::abs(mean)), 1.0e-4 / size);
        out.curvature = std::max(out.curvature, std::abs(a.mean - mean) / may);
      }
    }
  }
  return out;
}

const auto everywhere = [](const gp_Pnt&) { return true; };

// The poles of the face's surface as the kernel reads them.
double pole_gap(const g::SurfacePoles& net, const std::vector<gp_Pnt>& expected) {
  double worst = net.poles.size() == expected.size() ? 0.0 : 1.0e9;
  for (std::size_t k = 0; k < std::min(net.poles.size(), expected.size()); ++k) {
    worst = std::max(worst, net.poles[k].Distance(expected[k]));
  }
  return worst;
}

// What holds of every result: valid, one surface whose face keeps its
// name, thickened into a solid and stitched.
void check_usable(const g::ShapePtr& sheet, const char* what, bool wall = true) {
  const int before = failures;
  CHECK(valid(*sheet));
  CHECK(!sheet->find_faces("F2:side(c1)").empty());
  if (wall) {
    const g::ShapePtr solid = g::thicken("F9", *sheet, 0.5, false);
    CHECK(valid(*solid));
    const double skin = area(sheet->occt());
    // MitCad's volume: OCCT's adaptive one is off by far on an offset face
    // of many patches (4381 for 1908 mm3 on a tube of 64).
    const double wall_volume = g::volume(*solid);
    std::printf("%s thickened: %.3f mm3, its area by the thickness %.3f mm3\n", what, wall_volume, 0.5 * skin);
    CHECK(std::abs(wall_volume - 0.5 * skin) < 0.05 * 0.5 * skin);
  }
  const g::ShapePtr sewn = g::stitch({sheet.get()}, 0.0);
  CHECK(sewn->face_count() == sheet->face_count());
  if (failures != before) {
    std::fprintf(stderr, "  (of %s)\n", what);
  }
}

// --- The net

void test_the_net_of_a_cylinder_is_exact() {
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(gp_Pnt(5, 0, 0), gp_Dir(0, 0, 1)), 20.0);
  const g::ShapePtr tube = sheet_of(cylinder, 0.0, 2.0 * kPi, 0.0, 30.0);
  const g::SurfacePoles net = g::surface_poles(*tube, "", {});
  CHECK(net.rational && net.u_closed && !net.v_closed && !net.trimmed);
  CHECK(net.u_degree == 2 && net.v_degree == 1);
  CHECK(net.v_count == 2);
  CHECK(static_cast<int>(net.poles.size()) == net.u_count * net.v_count);
  CHECK(net.deviation == 0.0);
  // Every control point is 20 mm or 20 / cos(half an arc) off the axis.
  const double half = kPi / (net.u_count / 2);
  for (std::size_t k = 0; k < net.poles.size(); ++k) {
    const double r = std::hypot(net.poles[k].X() - 5.0, net.poles[k].Y());
    CHECK(std::abs(r * net.weights[k] - 20.0) < 1e-9 || std::abs(r - 20.0) < 1e-9);
    CHECK(r <= 20.0 / std::cos(half) + 1e-9);
  }
  // A quarter of it is no closed net.
  const g::SurfacePoles part = g::surface_poles(*sheet_of(cylinder, 0.3, 0.3 + kPi / 2, 0.0, 30.0), "", {});
  CHECK(!part.u_closed && part.rational);
  CHECK(part.poles.front().Distance(cylinder->Value(0.3, 0.0)) < 1e-9);
}

void test_the_net_of_a_freeform_face_is_its_own() {
  const g::SurfacePoles net = g::surface_poles(*wave_sheet(), "", {});
  CHECK(net.u_degree == 3 && net.v_degree == 3 && net.u_count == 6 && net.v_count == 5);
  CHECK(!net.rational && !net.u_closed && !net.v_closed && !net.trimmed);
  CHECK((net.u_knots == std::vector<double>{0.0, 1.0, 2.3, 3.0}));
  CHECK((net.v_multiplicities == std::vector<int>{4, 1, 4}));
  std::vector<gp_Pnt> poles;
  for (int i = 1; i <= 6; ++i) {
    for (int j = 1; j <= 5; ++j) {
      poles.push_back(wave()->Pole(i, j));
    }
  }
  CHECK(pole_gap(net, poles) == 0.0);
  const g::SurfacePoles trimmed = g::surface_poles(*trimmed_wave(), "", {});
  CHECK(trimmed.trimmed);
  CHECK(pole_gap(trimmed, poles) == 0.0);
}

occ::handle<Geom_Curve> moved_curve(const occ::handle<Geom_Curve>& curve, const gp_Vec& by) {
  // In the plane y = 0, so that turned about Z it does not cross itself.
  const occ::handle<Geom_BSplineCurve> flat = occ::down_cast<Geom_BSplineCurve>(curve->Translated(by));
  for (int i = 1; i <= flat->NbPoles(); ++i) {
    const gp_Pnt p = flat->Pole(i);
    flat->SetPole(i, gp_Pnt(p.X(), 0.0, p.Z()));
  }
  return flat;
}

void test_the_nets_of_swept_and_offset_faces() {
  // A freeform outline turned about Z, and the wave 2 mm off.
  const occ::handle<Geom_Surface> turned =
      new Geom_SurfaceOfRevolution(moved_curve(wave()->VIso(1.0), gp_Vec(20, 0, 0)), gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)));
  const occ::handle<Geom_Surface> offset = new Geom_OffsetSurface(wave(), 2.0);
  const occ::handle<Geom_Surface> swept = new Geom_SurfaceOfLinearExtrusion(wave()->UIso(1.0), gp_Dir(1, 0, 0.2));
  const std::array<g::ShapePtr, 3> sheets{sheet_of(turned, 0.2, 1.9, 0.0, 3.0), sheet_of(offset, 0.0, 3.0, 0.0, 2.0),
                                          sheet_of(swept, 0.0, 2.0, 0.0, 30.0)};
  for (std::size_t i = 0; i < sheets.size(); ++i) {
    const g::SurfacePoles net = g::surface_poles(*sheets[i], "", {});
    const g::ShapePtr lifted =
        g::edit_surface(*sheets[i], "", edit_of(*sheets[i], {move(net.u_count - 1, -1, gp_Vec(0, 0, 3))}));
    CHECK(valid(*lifted));
    // Only the offset one had to be approached, which is told.
    CHECK(lifted->infos().empty() == (i != 1));
    // The row across stays, so does the face there.
    const g::RebuiltSurface higher =
        g::rebuild_surface(*sheets[i], "", {}, BorderHold::Free, {});
    CHECK(higher.exact);
    const double off = distance(face_of(*higher.body), face_of(*sheets[i]), 25);
    std::printf("%s face: net %d by %d, told %.2e mm off, measured %.2e mm\n",
                i == 0 ? "turned" : i == 1 ? "offset" : "swept", net.u_count, net.v_count, net.deviation, off);
    CHECK(off <= (i == 1 ? 5e-4 : 1e-9));
    CHECK(i == 1 ? net.deviation <= 5e-4 : net.deviation == 0.0);
  }
}

// --- Edit

void test_a_control_point_of_a_plane_lifts_a_known_bump() {
  const g::ShapePtr flat = sheet_of(new Geom_Plane(gp_Ax3()), 0.0, 30.0, 0.0, 20.0);
  g::NetFit cubic;
  cubic.u_degree = 3;
  cubic.v_degree = 3;
  const g::SurfaceEdit edit = edit_of(*flat, {move(1, 2, gp_Vec(0, 0, 9))}, {}, cubic);
  CHECK(edit.u_count == 4 && edit.v_count == 4);
  const g::ShapePtr bump = g::edit_surface(*flat, "", edit);
  check_usable(bump, "the bump");
  // z = 9 B1(s) B2(t) of cubic Bernstein functions over x = 30 s, y = 20 t.
  double worst = 0.0;
  for (int i = 0; i <= 20; ++i) {
    for (int j = 0; j <= 20; ++j) {
      const double s = i / 20.0;
      const double t = j / 20.0;
      const double z = 9.0 * 3.0 * s * (1 - s) * (1 - s) * 3.0 * t * t * (1 - t);
      worst = std::max(worst, beside(face_of(*bump), gp_Pnt(30.0 * s, 20.0 * t, z)).gap);
    }
  }
  std::printf("bump of a plane: %.2e mm from its formula\n", worst);
  CHECK(worst < 1e-7);
  // The borders did not move: the same edges.
  CHECK(border(face_of(*flat), face_of(*bump), everywhere).gap < 1e-9);
  // The moved net is what the edited face has.
  const g::SurfacePoles asked = g::surface_poles(*flat, "", edit);
  const g::SurfacePoles made = g::surface_poles(*bump, "", {});
  CHECK(pole_gap(made, asked.moved) < 1e-12);
}

void test_locked_borders_of_a_freeform_face_stay() {
  const g::ShapePtr sheet = wave_sheet();
  const auto at_start = [](const gp_Pnt& p) { return p.X() < 5.0; };
  const auto at_end = [](const gp_Pnt& p) { return p.X() > 55.0; };
  g::BorderHolds locks{};
  for (const BorderHold hold : {BorderHold::G0, BorderHold::G1, BorderHold::G2}) {
    locks[g::kUStart] = hold;
    // Everything within 60 mm of the far row follows as far as it may.
    const g::SurfaceEdit edit = edit_of(*sheet, {move(5, -1, gp_Vec(2, 1, 8), 60.0)}, locks);
    const g::ShapePtr edited = g::edit_surface(*sheet, "", edit);
    check_usable(edited, "an edited freeform face");
    const Border kept = border(face_of(*sheet), face_of(*edited), at_start);
    std::printf("wave locked G%d at u start: %.2e mm, %.2e deg, curvature %.2e of its limit\n",
                static_cast<int>(hold) - 1, kept.gap, kept.angle, kept.curvature);
    CHECK(kept.gap <= kGap);
    CHECK(hold == BorderHold::G0 ? kept.angle > 1.0 : kept.angle <= kAngle);
    CHECK(hold == BorderHold::G2 ? kept.curvature <= 1.0 : kept.curvature > 1.0);
    // The far row went along whole.
    const TopoDS_Face face = face_of(*edited);
    double off = 0.0;
    for (int i = 0; i <= 20; ++i) {
      const gp_Pnt to = wave()->Value(3.0, 0.1 * i).Translated(gp_Vec(2, 1, 8));
      off = std::max(off, beside(face, to).gap);
    }
    CHECK(off < 1e-9);
    CHECK(border(face_of(*sheet), face, at_end).gap > 5.0);
  }
}

void test_the_falloff_fades_with_the_distance() {
  const g::ShapePtr sheet = sheet_of(new Geom_Plane(gp_Ax3()), 0.0, 60.0, 0.0, 60.0);
  g::NetFit fit;
  fit.u_degree = 3;
  fit.v_degree = 3;
  for (const bool linear : {false, true}) {
    const g::SurfaceEdit edit = edit_of(*sheet, {move(0, 0, gp_Vec(0, 0, 10), 40.0, linear)}, {}, fit);
    const g::SurfacePoles net = g::surface_poles(*sheet, "", edit);
    const auto z = [&](int u, int v) { return net.moved[static_cast<std::size_t>(u * net.v_count + v)].Z(); };
    // The control points are 20 mm apart: half the radius, then the radius.
    CHECK_NEAR(z(0, 0), 10.0);
    CHECK_NEAR(z(0, 1), 5.0);
    const double t = std::sqrt(2.0) / 2.0;
    CHECK_NEAR(z(1, 1), linear ? 10.0 * (1 - t) : 10.0 * (1 - t * t * (3 - 2 * t)));
    CHECK(z(2, 0) == 0.0 && z(3, 3) == 0.0);
    CHECK(valid(*g::edit_surface(*sheet, "", edit)));
  }
}

void test_a_trimmed_face_keeps_its_trims() {
  const g::ShapePtr sheet = trimmed_wave();
  const g::SurfaceEdit edit = edit_of(*sheet, {move(2, 2, gp_Vec(1, 0, 7)), move(3, 2, gp_Vec(0, 0, 4))});
  const g::ShapePtr edited = g::edit_surface(*sheet, "", edit);
  check_usable(edited, "an edited trimmed face");
  CHECK(free_edges(*edited) == 5);
  // Each edge runs along the same curve of the parameters.
  const TopoDS_Face was = face_of(*sheet);
  const TopoDS_Face is = face_of(*edited);
  const BRepAdaptor_Surface surface(is);
  double worst = 0.0;
  double by = 0.0;
  for (TopExp_Explorer it(was, TopAbs_EDGE); it.More(); it.Next()) {
    double first = 0, last = 0;
    const occ::handle<Geom2d_Curve> trim = BRep_Tool::CurveOnSurface(TopoDS::Edge(it.Current()), was, first, last);
    for (int i = 0; i <= 100; ++i) {
      const gp_Pnt2d uv = trim->Value(first + (last - first) * i / 100.0);
      const gp_Pnt to = surface.Value(uv.X(), uv.Y());
      by = std::max(by, to.Distance(wave()->Value(uv.X(), uv.Y())));
      double gap = 1.0e9;
      for (TopExp_Explorer e(is, TopAbs_EDGE); e.More(); e.Next()) {
        double a = 0, b = 0;
        const occ::handle<Geom_Curve> curve = BRep_Tool::Curve(TopoDS::Edge(e.Current()), a, b);
        gap = std::min({gap, curve->Value(a).Distance(to), curve->Value(b).Distance(to)});
        GeomAPI_ProjectPointOnCurve near(to, curve, a, b);
        if (near.NbPoints() > 0) {
          gap = std::min(gap, near.LowerDistance());
        }
      }
      worst = std::max(worst, gap);
    }
  }
  std::printf("trims of the edited wave: moved up to %.2f mm, %.2e mm from the edges\n", by, worst);
  CHECK(by > 1.0);
  CHECK(worst <= 1e-5);
}

// Two halves of the wave that meet along u = 1.3.
g::ShapePtr two_halves() {
  const TopoDS_Face a = BRepBuilderAPI_MakeFace(wave(), 0.0, 1.3, 0.0, 2.0, 1.0e-7).Face();
  const TopoDS_Face b = BRepBuilderAPI_MakeFace(wave(), 1.3, 3.0, 0.0, 2.0, 1.0e-7).Face();
  const g::ShapePtr first = sheet_of({a});
  const auto second = std::make_shared<g::Shape>(b, std::vector<g::Shape::NamedFace>{{b, {"F3:side(c1)"}}});
  return g::stitch({first.get(), second.get()}, 0.0);
}

void test_a_joined_face_stays_joined_or_is_refused() {
  const g::ShapePtr pair = two_halves();
  CHECK(pair->face_count() == 2);
  CHECK(free_edges(*pair) == 6);
  const std::string face = "F3:side(c1)";
  const g::SurfacePoles net = g::surface_poles(*pair, face, {});
  CHECK(!net.trimmed);
  // The row at the shared edge is the one of least x.
  const bool first = net.poles.front().X() < net.poles.back().X();
  const int shared = first ? 0 : net.u_count - 1;
  const int away = first ? net.u_count - 1 : 0;
  CHECK(throws_with([&] { g::edit_surface(*pair, face, edit_of(*pair, {move(shared, 1, gp_Vec(0, 0, 3))}, {}, {}, face)); },
                    "would come off a face joined to it"));
  g::BorderHolds locks{};
  locks[first ? g::kUStart : g::kUEnd] = BorderHold::G1;
  const g::ShapePtr edited =
      g::edit_surface(*pair, face, edit_of(*pair, {move(away, -1, gp_Vec(0, 0, 6), 25.0)}, locks, {}, face));
  check_usable(edited, "an edited joined face");
  CHECK(edited->face_count() == 2);
  CHECK(free_edges(*edited) == 6);
  CHECK(edited->find_faces(face).size() == 1);
  const TopoDS_Face was = TopoDS::Face(pair->face(pair->find_faces(face).front()));
  const TopoDS_Face is = TopoDS::Face(edited->face(edited->find_faces(face).front()));
  const gp_Pnt middle = wave()->Value(1.3, 1.0);
  const Border kept = border(was, is, [&](const gp_Pnt& p) { return p.Distance(middle) < 3.0; });
  std::printf("joined halves: %.2e mm, %.2e deg at the shared edge\n", kept.gap, kept.angle);
  CHECK(kept.gap <= kGap);
  CHECK(kept.angle <= kAngle);
}

void test_closed_and_pointed_faces_are_edited() {
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  const g::ShapePtr tube = sheet_of(cylinder, 0.0, 2.0 * kPi, 0.0, 30.0);
  // The tube flared at its top, its foot kept with its tangents.
  g::NetFit fit;
  fit.v_degree = 3;
  fit.v_spans = 2;
  g::BorderHolds locks{};
  locks[g::kVStart] = BorderHold::G1;
  locks[g::kVEnd] = BorderHold::G0;
  g::SurfaceEdit edit = edit_of(*tube, {}, locks, fit);
  CHECK(edit.v_count == 5);
  const int nu = edit.u_count;
  edit.moves = {move(0, 2, gp_Vec(6, 0, 0)), move(nu / 2, 2, gp_Vec(-3, 0, 1), 12.0)};
  const g::ShapePtr flared = g::edit_surface(*tube, "", edit);
  check_usable(flared, "an edited tube");
  CHECK(free_edges(*flared) == 2);
  const Border foot = border(face_of(*tube), face_of(*flared), [](const gp_Pnt& p) { return p.Z() < 1.0; });
  const Border top = border(face_of(*tube), face_of(*flared), [](const gp_Pnt& p) { return p.Z() > 29.0; });
  std::printf("tube: foot %.2e mm %.2e deg, top %.2e mm %.2f deg\n", foot.gap, foot.angle, top.gap, top.angle);
  CHECK(foot.gap <= kGap && foot.angle <= kAngle);
  CHECK(top.gap <= kGap && top.angle > 0.1);
  CHECK(distance(face_of(*flared), face_of(*tube)) > 0.5);
  // A closed direction has no border to lock.
  g::BorderHolds seam{};
  seam[g::kUStart] = BorderHold::G0;
  CHECK(throws_with([&] { edit_of(*tube, {}, seam); }, "closes on itself in U"));

  // A dome: its tip is one point, however many control points it has.
  const occ::handle<Geom_Surface> sphere = new Geom_SphericalSurface(gp_Ax3(), 25.0);
  const g::ShapePtr dome = sheet_of(sphere, 0.0, 2.0 * kPi, 0.3, 0.5 * kPi);
  const g::SurfacePoles net = g::surface_poles(*dome, "", {});
  CHECK(net.u_closed && net.rational);
  const g::ShapePtr pointed =
      g::edit_surface(*dome, "", edit_of(*dome, {move(1, net.v_count - 1, gp_Vec(0, 0, 4))}));
  CHECK(valid(*pointed));
  CHECK(free_edges(*pointed) == 1);
  CHECK(beside(face_of(*pointed), gp_Pnt(0, 0, 29)).gap < 1e-9);
  CHECK(border(face_of(*dome), face_of(*pointed), everywhere).gap <= kGap);

  // A ring closes both ways.
  const occ::handle<Geom_Surface> torus = new Geom_ToroidalSurface(gp_Ax3(), 30.0, 8.0);
  const g::ShapePtr ring = sheet_of(torus, 0.0, 2.0 * kPi, 0.0, 2.0 * kPi);
  const g::SurfacePoles both = g::surface_poles(*ring, "", {});
  CHECK(both.u_closed && both.v_closed);
  const g::ShapePtr dented = g::edit_surface(*ring, "", edit_of(*ring, {move(0, 0, gp_Vec(4, 0, 0))}));
  CHECK(valid(*dented));
  CHECK(free_edges(*dented) == 0);
  CHECK(distance(face_of(*dented), face_of(*ring), 24) > 0.5);
}

void test_a_cone_follows_a_row() {
  const occ::handle<Geom_Surface> cone = new Geom_ConicalSurface(gp_Ax3(), 0.4, 15.0);
  const g::ShapePtr sheet = sheet_of(cone, 0.2, 0.2 + 0.6 * kPi, 0.0, 30.0);
  const g::SurfacePoles net = g::surface_poles(*sheet, "", {});
  CHECK(net.v_count == 2 && !net.u_closed);
  const g::ShapePtr edited =
      g::edit_surface(*sheet, "", edit_of(*sheet, {move(-1, net.v_count - 1, gp_Vec(0, 0, 10))}));
  check_usable(edited, "an edited cone");
  // The rows are the ends of straight lines: each point of them goes along.
  double worst = 0.0;
  for (int i = 0; i <= 30; ++i) {
    const double u = 0.2 + 0.6 * kPi * i / 30.0;
    for (int j = 0; j <= 10; ++j) {
      const gp_Pnt to = cone->Value(u, 3.0 * j).Translated(gp_Vec(0, 0, j));
      worst = std::max(worst, beside(face_of(*edited), to).gap);
    }
  }
  std::printf("cone with its top row lifted: %.2e mm from its formula\n", worst);
  CHECK(worst < 1e-6);
}

void test_edits_are_refused_in_words() {
  const g::ShapePtr sheet = wave_sheet();
  g::BorderHolds locks{};
  locks[g::kVEnd] = BorderHold::G1;
  const g::SurfaceEdit held = edit_of(*sheet, {move(2, 3, gp_Vec(0, 0, 1))}, locks);
  CHECK(throws_with([&] { g::edit_surface(*sheet, "", held); }, "locked border"));
  g::SurfaceEdit other = edit_of(*sheet, {move(2, 2, gp_Vec(0, 0, 1))});
  other.u_count = 9;
  CHECK(throws_with([&] { g::edit_surface(*sheet, "", other); }, "6 by 5 control points now"));
  CHECK(throws_with([&] { g::edit_surface(*sheet, "", edit_of(*sheet, {move(6, 0, gp_Vec(0, 0, 1))})); },
                    "does not have"));
  const TopoDS_Shape box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape();
  const g::Shape solid(box, {{TopExp_Explorer(box, TopAbs_FACE).Current(), {"F2:side(c1)"}}});
  g::SurfaceEdit lift;
  lift.u_count = 2;
  lift.v_count = 2;
  lift.moves = {move(0, 0, gp_Vec(0, 0, 1))};
  CHECK(throws_with([&] { g::edit_surface(solid, "F2:side(c1)", lift); }, "solid"));
  // With no face named too, though the box has six.
  CHECK(throws_with([&] { g::edit_surface(g::Shape(box, {}), "", lift); }, "the body is a solid"));
  CHECK(throws_with([&] { g::edit_surface(*two_halves(), "", lift); }, "2 faces"));
}

// --- Rebuild

g::NetFit net_fit(int u_degree, int v_degree, int u_spans, int v_spans) {
  g::NetFit fit;
  fit.u_degree = u_degree;
  fit.v_degree = v_degree;
  fit.u_spans = u_spans;
  fit.v_spans = v_spans;
  return fit;
}

void test_raising_the_degree_is_exact() {
  const g::ShapePtr sheet = wave_sheet();
  const g::RebuiltSurface raised = g::rebuild_surface(*sheet, "", net_fit(5, 4, 0, 0), BorderHold::Free, 1e-6);
  check_usable(raised.body, "a face of raised degree");
  CHECK(raised.exact && raised.deviation == 0.0);
  const g::SurfacePoles net = g::surface_poles(*raised.body, "", {});
  CHECK(net.u_degree == 5 && net.v_degree == 4);
  CHECK(net.u_count == raised.u_count && net.v_count == raised.v_count);
  const double off = distance(face_of(*raised.body), face_of(*sheet));
  // A tube too, with its weights.
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  const g::ShapePtr tube = sheet_of(cylinder, 0.0, 2.0 * kPi, 0.0, 30.0);
  const g::RebuiltSurface higher = g::rebuild_surface(*tube, "", net_fit(4, 3, 0, 3), BorderHold::G1, 1e-6);
  check_usable(higher.body, "a tube of raised degree");
  CHECK(higher.exact);
  double round = 0.0;
  for (const gp_Pnt& p : points_of(face_of(*higher.body), 60)) {
    round = std::max(round, std::abs(std::hypot(p.X(), p.Y()) - 20.0));
  }
  std::printf("raised degree: wave %.2e mm, tube %.2e mm\n", off, round);
  CHECK(off < 1e-9);
  CHECK(round < 1e-9);
}

void check_deviation(const char* what, const g::Shape& was, const g::RebuiltSurface& is, double most) {
  const double measured = std::max(distance(face_of(*is.body), face_of(was), 60),
                                   border(face_of(*is.body), face_of(was), everywhere).gap);
  std::printf("%s: %d by %d control points, reported %.3e mm, measured %.3e mm\n", what, is.u_count, is.v_count,
              is.deviation, measured);
  CHECK(!is.exact);
  CHECK(is.deviation <= most);
  // The reported one is the largest: nothing measured lies above it, and
  // the dense measurement comes close to it.
  CHECK(measured <= is.deviation * 1.02 + 1e-7);
  CHECK(measured >= is.deviation * 0.8 - 1e-7);
}

void test_analytic_faces_are_refitted_without_weights() {
  const g::ShapePtr tube =
      sheet_of(new Geom_CylindricalSurface(gp_Ax3(), 20.0), 0.0, 2.0 * kPi, 0.0, 30.0);
  const g::RebuiltSurface round = g::rebuild_surface(*tube, "", net_fit(3, 1, 16, 1), BorderHold::G1, {});
  check_deviation("cylinder", *tube, round, 1e-2);
  check_usable(round.body, "a refitted tube");
  const g::SurfacePoles net = g::surface_poles(*round.body, "", {});
  CHECK(net.u_closed && !net.rational && net.u_degree == 3 && net.u_count == 16);
  const Border kept = border(face_of(*tube), face_of(*round.body), everywhere);
  std::printf("cylinder borders: %.2e mm, %.2e deg\n", kept.gap, kept.angle);
  CHECK(kept.gap <= kGap && kept.angle <= kAngle);

  // The same tube as a net with weights: its arcs run unevenly, so it takes
  // more patches, and fewer are refused.
  const g::RebuiltSurface raised = g::rebuild_surface(*tube, "", net_fit(4, 3, 0, 2), BorderHold::Free, {});
  CHECK(raised.exact);
  CHECK(throws_with([&] { g::rebuild_surface(*raised.body, "", net_fit(3, 3, 16, 1), BorderHold::G1, {}); },
                "borders"));
  const g::RebuiltSurface even = g::rebuild_surface(*raised.body, "", net_fit(3, 3, 64, 1), BorderHold::G1, {});
  check_deviation("cylinder with weights", *tube, even, 1e-3);
  const Border uneven = border(face_of(*tube), face_of(*even.body), everywhere);
  std::printf("its borders: %.2e mm, %.2e deg\n", uneven.gap, uneven.angle);
  CHECK(uneven.gap <= kGap && uneven.angle <= kAngle);
  check_usable(even.body, "a refitted tube with weights");

  const g::ShapePtr patch =
      sheet_of(new Geom_SphericalSurface(gp_Ax3(), 25.0), 0.1, 1.3, -0.4, 0.8);
  const g::RebuiltSurface ball = g::rebuild_surface(*patch, "", net_fit(4, 4, 2, 2), BorderHold::G1, 0.01);
  check_deviation("sphere patch", *patch, ball, 0.01);
  check_usable(ball.body, "a refitted sphere patch");
  const Border sides = border(face_of(*patch), face_of(*ball.body), everywhere);
  std::printf("sphere patch borders: %.2e mm, %.2e deg\n", sides.gap, sides.angle);
  CHECK(sides.gap <= kGap && sides.angle <= kAngle);

  const g::ShapePtr ring = sheet_of(new Geom_ToroidalSurface(gp_Ax3(), 30.0, 8.0), 0.0, 2.0 * kPi, 0.0, 2.0 * kPi);
  const g::RebuiltSurface torus = g::rebuild_surface(*ring, "", net_fit(3, 3, 12, 12), BorderHold::Free, 0.05);
  check_deviation("torus", *ring, torus, 0.05);
  CHECK(valid(*torus.body) && free_edges(*torus.body) == 0);

  const g::ShapePtr cone = sheet_of(new Geom_ConicalSurface(gp_Ax3(), 0.4, 15.0), 0.2, 2.0, 0.0, 30.0);
  const g::RebuiltSurface fitted = g::rebuild_surface(*cone, "", net_fit(5, 1, 2, 1), BorderHold::G0, 0.01);
  check_deviation("cone", *cone, fitted, 0.01);
  check_usable(fitted.body, "a refitted cone");
  CHECK(border(face_of(*cone), face_of(*fitted.body), everywhere).gap <= kGap);

  // A plane is held by any net.
  const g::ShapePtr flat = sheet_of(new Geom_Plane(gp_Ax3()), 0.0, 30.0, 0.0, 20.0);
  const g::RebuiltSurface level = g::rebuild_surface(*flat, "", net_fit(3, 2, 4, 2), BorderHold::G1, 1e-6);
  CHECK(level.exact && level.u_count == 7 && level.v_count == 4);
  CHECK(distance(face_of(*level.body), face_of(*flat)) < 1e-9);
}

void test_a_freeform_face_is_refitted_within_a_tolerance_or_refused() {
  const g::ShapePtr sheet = wave_sheet();
  const g::RebuiltSurface free = g::rebuild_surface(*sheet, "", net_fit(3, 3, 1, 1), BorderHold::Free, {});
  check_deviation("wave with one patch", *sheet, free, 3.0);
  check_usable(free.body, "a wave with one patch");
  CHECK(free.u_count == 4 && free.v_count == 4);
  CHECK(throws_with([&] { g::rebuild_surface(*sheet, "", net_fit(3, 3, 1, 1), BorderHold::Free, 0.001); },
                    "more than the tolerance of 0.001 mm"));
  CHECK(throws_with([&] { g::rebuild_surface(*sheet, "", net_fit(3, 3, 1, 1), BorderHold::G0, {}); },
                    "would leave its borders"));
  // More patches than its own split them: the same surface.
  const g::RebuiltSurface split = g::rebuild_surface(*sheet, "", net_fit(0, 0, 11, 7), BorderHold::G2, 1e-6);
  CHECK(split.exact && split.u_count == 14 && split.v_count == 10);
  const double same = distance(face_of(*split.body), face_of(*sheet));
  std::printf("wave split into 11 by 7 patches: %.2e mm\n", same);
  CHECK(same < 1e-9);
  // Enough patches of a lower degree keep the borders with their tangents.
  const g::ShapePtr swell = swell_sheet();
  const g::RebuiltSurface kept = g::rebuild_surface(*swell, "", net_fit(4, 4, 6, 5), BorderHold::G1, 0.01);
  check_deviation("swell with 6 by 5 patches", *swell, kept, 0.01);
  check_usable(kept.body, "a swell with 6 by 5 patches");
  const Border sides = border(face_of(*swell), face_of(*kept.body), everywhere);
  std::printf("its borders: %.2e mm, %.2e deg\n", sides.gap, sides.angle);
  CHECK(sides.gap <= kGap && sides.angle <= kAngle);
  CHECK(throws_with([&] { g::rebuild_surface(*sheet, "", net_fit(10, 0, 0, 0), BorderHold::Free, {}); }, "degree"));
  CHECK(throws_with([&] { g::rebuild_surface(*sheet, "", net_fit(0, 0, 101, 0), BorderHold::Free, {}); }, "patches"));
}

void test_a_trimmed_and_a_joined_face_are_refitted() {
  const g::ShapePtr sheet = trimmed_wave();
  const g::RebuiltSurface fine = g::rebuild_surface(*sheet, "", net_fit(4, 4, 6, 5), BorderHold::Free, 0.05);
  check_usable(fine.body, "a refitted trimmed face");
  CHECK(free_edges(*fine.body) == 5);
  const double off = distance(face_of(*fine.body), face_of(*sheet), 50);
  const Border sides = border(face_of(*sheet), face_of(*fine.body), everywhere);
  std::printf("trimmed wave: reported %.3e mm, range measured %.3e mm, trims %.3e mm\n", fine.deviation, off, sides.gap);
  CHECK(fine.deviation <= 0.05);
  CHECK(sides.gap <= 0.1);
  // Fewer patches fit it: its trims lie on the new surface, at the same
  // places of it.
  const g::RebuiltSurface fewer = g::rebuild_surface(*sheet, "", net_fit(3, 3, 2, 2), BorderHold::Free, 1.0);
  check_usable(fewer.body, "a trimmed face with fewer patches");
  CHECK(!fewer.exact && free_edges(*fewer.body) == 5);
  double edges_off = 0.0;
  for (TopExp_Explorer it(face_of(*fewer.body), TopAbs_EDGE); it.More(); it.Next()) {
    const BRepAdaptor_Curve curve(TopoDS::Edge(it.Current()));
    for (int i = 0; i <= 100; ++i) {
      const double t = curve.FirstParameter() + (curve.LastParameter() - curve.FirstParameter()) * i / 100.0;
      edges_off = std::max(edges_off, beside(face_of(*fewer.body), curve.Value(t)).gap);
    }
  }
  const Border went = border(face_of(*sheet), face_of(*fewer.body), everywhere);
  std::printf("trimmed wave with 2 by 2 patches: reported %.3e mm, trims %.3e mm off, %.2e mm from the surface\n",
              fewer.deviation, went.gap, edges_off);
  CHECK(edges_off <= 1e-5);
  CHECK(went.gap > 1e-3 && went.gap <= 1.02 * fewer.deviation);
  // A joined face: refused where the shared edge would open, kept where
  // the borders hold.
  const g::ShapePtr pair = two_halves();
  CHECK(throws_with([&] { g::rebuild_surface(*pair, "F3:side(c1)", net_fit(2, 2, 1, 1), BorderHold::Free, {}); },
                    "would come off a face joined to it"));
  const g::RebuiltSurface kept =
      g::rebuild_surface(*pair, "F3:side(c1)", net_fit(5, 5, 8, 8), BorderHold::G1, 0.01);
  check_usable(kept.body, "a refitted joined face");
  CHECK(kept.body->face_count() == 2 && free_edges(*kept.body) == 6);
}

void test_an_edit_of_a_rebuilt_net_tells_its_deviation() {
  const g::ShapePtr sheet = swell_sheet();
  g::SurfaceEdit edit = edit_of(*sheet, {move(4, 4, gp_Vec(0, 0, 2))}, {}, net_fit(4, 4, 6, 5));
  const g::SurfacePoles net = g::surface_poles(*sheet, "", edit);
  CHECK(net.deviation > 0.0 && net.deviation < 0.01);
  const g::ShapePtr edited = g::edit_surface(*sheet, "", edit);
  check_usable(edited, "an edited rebuilt net");
  CHECK(!edited->infos().empty());
  CHECK(border(face_of(*sheet), face_of(*edited), everywhere).gap <= kGap);
}

// A reversed face keeps its side.
void test_a_reversed_face_keeps_its_side() {
  TopoDS_Face face = BRepBuilderAPI_MakeFace(new Geom_CylindricalSurface(gp_Ax3(), 20.0), 0.0, 2.0 * kPi, 0.0, 30.0,
                                             1.0e-7).Face();
  face.Reverse();
  const g::ShapePtr tube = sheet_of({face});
  const g::ShapePtr edited = g::edit_surface(*tube, "", edit_of(*tube, {move(0, 1, gp_Vec(3, 0, 0))}));
  CHECK(valid(*edited));
  CHECK(edited->face(0).Orientation() == TopAbs_REVERSED);
  const g::RebuiltSurface fitted = g::rebuild_surface(*tube, "", net_fit(3, 1, 16, 1), BorderHold::G0, 0.01);
  CHECK(valid(*fitted.body));
  CHECK(fitted.body->face(0).Orientation() == TopAbs_REVERSED);
  check_usable(fitted.body, "a refitted reversed tube");
}

// --- What an independent tester found

// Cubic nets on given knots, their control points at `at` of the knots'
// averages.
occ::handle<Geom_BSplineSurface> cubic_on(const std::vector<double>& ku, const std::vector<double>& kv,
                                          const std::function<gp_Pnt(double, double)>& at) {
  const auto places = [](const std::vector<double>& knots) {
    std::vector<double> flat(3, knots.front());
    flat.insert(flat.end(), knots.begin(), knots.end());
    flat.insert(flat.end(), 3, knots.back());
    std::vector<double> out;
    for (std::size_t i = 0; i + 4 < flat.size(); ++i) {
      out.push_back((flat[i + 1] + flat[i + 2] + flat[i + 3]) / 3.0);
    }
    return out;
  };
  const std::vector<double> pu = places(ku);
  const std::vector<double> pv = places(kv);
  NCollection_Array2<gp_Pnt> poles(1, static_cast<int>(pu.size()), 1, static_cast<int>(pv.size()));
  for (std::size_t i = 0; i < pu.size(); ++i) {
    for (std::size_t j = 0; j < pv.size(); ++j) {
      poles(static_cast<int>(i) + 1, static_cast<int>(j) + 1) = at(pu[i], pv[j]);
    }
  }
  const auto arrays = [](const std::vector<double>& knots) {
    const int n = static_cast<int>(knots.size());
    std::pair<NCollection_Array1<double>, NCollection_Array1<int>> out{NCollection_Array1<double>(1, n),
                                                                      NCollection_Array1<int>(1, n)};
    for (int i = 1; i <= n; ++i) {
      out.first(i) = knots[static_cast<std::size_t>(i) - 1];
      out.second(i) = i == 1 || i == n ? 4 : 1;
    }
    return out;
  };
  const auto u = arrays(ku);
  const auto v = arrays(kv);
  return new Geom_BSplineSurface(poles, u.first, v.first, u.second, v.second, 3, 3);
}

// The largest gap of the edges' curves from their curves on their faces,
// and by how much one is above its edge's tolerance.
struct Kept {
  double gap = 0.0;
  double above = 0.0;
};

Kept kept_edges(const g::Shape& body) {
  Kept out;
  for (TopExp_Explorer f(body.occt(), TopAbs_FACE); f.More(); f.Next()) {
    const TopoDS_Face face = TopoDS::Face(f.Current());
    for (TopExp_Explorer it(face, TopAbs_EDGE); it.More(); it.Next()) {
      const TopoDS_Edge edge = TopoDS::Edge(it.Current());
      if (BRep_Tool::Degenerated(edge)) {
        continue;
      }
      double first = 0, last = 0;
      const occ::handle<Geom_Curve> curve = BRep_Tool::Curve(edge, first, last);
      const occ::handle<Geom2d_Curve> on = BRep_Tool::CurveOnSurface(edge, face, first, last);
      const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(face);
      double gap = 0.0;
      for (int i = 0; i <= 5000; ++i) {
        const double t = first + (last - first) * i / 5000.0;
        const gp_Pnt2d uv = on->Value(t);
        gap = std::max(gap, curve->Value(t).Distance(surface->Value(uv.X(), uv.Y())));
      }
      out.gap = std::max(out.gap, gap);
      out.above = std::max(out.above, gap - BRep_Tool::Tolerance(edge));
    }
  }
  return out;
}

// A ridge 2 mm wide and 1.33 mm high on a sheet of 1000 mm, between the
// places an even grid would measure.
void test_a_narrow_ridge_is_not_overlooked() {
  const double at = 0.34375;
  const double w = 0.001;
  const std::vector<double> knots{0.0, at - 2 * w, at - w, at, at + w, at + 2 * w, 1.0};
  const auto z = [&](double u) { return std::abs(u - at) < 0.4 * w ? 2.0 : 0.0; };
  const TopoDS_Face ridged = BRepBuilderAPI_MakeFace(
      cubic_on(knots, {0.0, 1.0}, [&](double u, double v) { return gp_Pnt(1000 * u, 1000 * v, z(u)); }), 1.0e-7);
  const TopoDS_Face next = BRepBuilderAPI_MakeFace(
      cubic_on(knots, {0.0, 1.0},
               [&](double u, double v) { return gp_Pnt(1000 * u, 1000 * (1 + v), z(u) - 300 * v * v); }),
      1.0e-7);
  const g::ShapePtr sheet = sheet_of({ridged});
  const g::NetFit fit = net_fit(3, 3, 5, 1);
  const g::RebuiltSurface free = g::rebuild_surface(*sheet, "", fit, BorderHold::Free, {});
  const double height = BRep_Tool::Surface(ridged)->Value(at, 0.5).Z();
  const double peak = beside(face_of(*free.body), gp_Pnt(1000 * at, 500, height)).gap;
  std::printf("ridge %.3f mm high: reported %.3f mm, its peak %.3f mm off\n", height, free.deviation, peak);
  CHECK(height > 1.3 && peak > 1.2);
  CHECK(free.deviation >= peak - 1e-6 && free.deviation <= height + 0.05);
  CHECK(throws_with([&] { g::rebuild_surface(*sheet, "", fit, BorderHold::Free, 0.01); }, "more than the tolerance"));
  CHECK(throws_with([&] { g::rebuild_surface(*sheet, "", fit, BorderHold::G0, {}); }, "would leave its borders"));
  // Joined to a face along it, it would come off that face.
  const auto other = std::make_shared<g::Shape>(next, std::vector<g::Shape::NamedFace>{{next, {"F3:side(c1)"}}});
  const g::ShapePtr pair = g::stitch({sheet.get(), other.get()}, 0.001);
  CHECK(free_edges(*pair) == 6);
  CHECK(throws_with([&] { g::rebuild_surface(*pair, "F2:side(c1)", fit, BorderHold::Free, {}); },
                    "would come off a face joined to it"));
}

g::ShapePtr trimmed_sheet(const occ::handle<Geom_Surface>& surface, const std::array<double, 4>& box,
                          const gp_Pnt2d& middle, double radius) {
  const std::array<gp_Pnt2d, 4> corners{gp_Pnt2d(box[0], box[2]), gp_Pnt2d(box[1], box[2]), gp_Pnt2d(box[1], box[3]),
                                        gp_Pnt2d(box[0], box[3])};
  BRepBuilderAPI_MakeWire outer;
  for (std::size_t i = 0; i < 4; ++i) {
    const gp_Pnt2d a = corners[i];
    const gp_Pnt2d b = corners[(i + 1) % 4];
    outer.Add(BRepBuilderAPI_MakeEdge(new Geom2d_Line(a, gp_Dir2d(gp_Vec2d(a, b))), surface, 0.0, a.Distance(b)).Edge());
  }
  const TopoDS_Wire hole =
      BRepBuilderAPI_MakeWire(
          BRepBuilderAPI_MakeEdge(new Geom2d_Circle(gp_Ax2d(middle, gp_Dir2d(1, 0)), radius), surface).Edge())
          .Wire();
  BRepBuilderAPI_MakeFace face(surface, outer.Wire(), true);
  face.Add(TopoDS::Wire(hole.Reversed()));
  TopoDS_Face made = face.Face();
  BRepLib::BuildCurves3d(made, 1.0e-7);
  BRepLib::SameParameter(made, 1.0e-7);
  return sheet_of({made});
}

// The hole lies over a knot of the round face's net (its arcs meet there).
void test_a_round_face_with_a_hole_is_edited_and_raised() {
  const occ::handle<Geom_Surface> cylinder = new Geom_CylindricalSurface(gp_Ax3(), 20.0);
  for (const double middle : {0.9, 1.5, 1.9}) {
    const g::ShapePtr sheet = trimmed_sheet(cylinder, {0.3, 2.8, 0.0, 30.0}, gp_Pnt2d(middle, 13.0), 0.5);
    const g::RebuiltSurface raised = g::rebuild_surface(*sheet, "", net_fit(3, 3, 0, 0), BorderHold::G2, 1e-6);
    CHECK(raised.exact && valid(*raised.body) && free_edges(*raised.body) == 5);
    const g::SurfacePoles net = g::surface_poles(*sheet, "", {});
    const g::ShapePtr edited = g::edit_surface(
        *sheet, "", edit_of(*sheet, {move(net.u_count / 2, net.v_count - 1, gp_Vec(0, 1, 0))}));
    CHECK(valid(*edited) && free_edges(*edited) == 5);
    for (const g::ShapePtr& made : {raised.body, edited}) {
      const Kept kept = kept_edges(*made);
      std::printf("round face with a hole at %.1f: edges %.2e mm off, %.2e mm above their tolerance\n", middle,
                  kept.gap, kept.above);
      CHECK(kept.gap <= 1e-5 && kept.above <= 0.0);
    }
    CHECK(border(face_of(*sheet), face_of(*raised.body), everywhere).gap <= 1e-5);
  }
}

// Arcs whose inner knots fall on even shares of the edge.
void test_a_raised_round_face_keeps_its_edges() {
  for (const double radius : {20.0, 2000.0}) {
    for (const double turn : {0.5, 0.75, 0.31, 1.0}) {
      const g::ShapePtr arc =
          sheet_of(new Geom_CylindricalSurface(gp_Ax3(), radius), 0.0, 2.0 * kPi * turn, 0.0, radius);
      const g::RebuiltSurface raised = g::rebuild_surface(*arc, "", net_fit(3, 0, 0, 0), BorderHold::G0, 1e-6);
      const Kept kept = kept_edges(*raised.body);
      std::printf("arc of %.0f degrees, radius %g mm, raised: edges %.2e mm off\n", 360 * turn, radius, kept.gap);
      CHECK(raised.exact && valid(*raised.body));
      CHECK(kept.gap <= 1e-7 && kept.above <= 0.0);
    }
  }
}

// A hump under a round trim: the edge that counts is the trim, not the
// sides of the surface under it.
void test_the_trimmed_edges_are_what_is_kept() {
  std::vector<double> knots;
  for (int i = 0; i <= 12; ++i) {
    knots.push_back(i / 12.0);
  }
  const occ::handle<Geom_BSplineSurface> surface = cubic_on(knots, knots, [](double u, double v) {
    const double r = std::hypot(u - 0.5, v - 0.5) / 0.4;
    return gp_Pnt(100 * u, 100 * v, r < 1 ? 8 * (1 - r * r) * (1 - r * r) : 0.0);
  });
  const TopoDS_Edge round = BRepBuilderAPI_MakeEdge(
      new Geom2d_Circle(gp_Ax2d(gp_Pnt2d(0.5, 0.5), gp_Dir2d(1, 0)), 0.25), surface);
  TopoDS_Face face = BRepBuilderAPI_MakeFace(surface, BRepBuilderAPI_MakeWire(round).Wire(), true);
  BRepLib::BuildCurves3d(face, 1.0e-7);
  BRepLib::SameParameter(face, 1.0e-7);
  const g::ShapePtr disc = sheet_of({face});
  for (const BorderHold hold : {BorderHold::G0, BorderHold::G1, BorderHold::G2}) {
    CHECK(throws_with([&] { g::rebuild_surface(*disc, "", net_fit(3, 3, 3, 3), hold, {}); }, "borders"));
  }
  g::BorderHolds sides{};
  sides[g::kUStart] = BorderHold::G2;
  CHECK(throws_with([&] { edit_of(*disc, {}, sides); }, "no edge at the U start side"));
  // Locked, the trim stays with its tangents and curvature, and the points
  // that shape it cannot be moved.
  g::SurfaceEdit edit;
  edit.lock_trims = true;
  const g::SurfacePoles net = g::surface_poles(*disc, "", edit);
  edit.u_count = net.u_count;
  edit.v_count = net.v_count;
  edit.moves = {move(7, 7, gp_Vec(0, 0, 10), 60.0)};
  CHECK(!net.locked[static_cast<std::size_t>(7 * net.v_count + 7)]);
  const g::ShapePtr edited = g::edit_surface(*disc, "", edit);
  const Border kept = border(face_of(*disc), face_of(*edited), everywhere);
  const double went = distance(face_of(*edited), face_of(*disc));
  std::printf("locked round trim: %.2e mm, %.2e deg, curvature %.2e of its limit; the face moved %.2f mm\n", kept.gap,
              kept.angle, kept.curvature, went);
  CHECK(kept.gap <= 1e-4 && kept.angle <= kAngle && kept.curvature <= 1.0);
  CHECK(went > 2.0);
  edit.moves = {move(7, 11, gp_Vec(0, 0, 10))};
  CHECK(throws_with([&] { g::edit_surface(*disc, "", edit); }, "locked border or trimmed edge"));
  // A side the face does reach is locked as ever, beside a hole.
  const g::ShapePtr holed = trimmed_sheet(surface, {0.0, 1.0, 0.0, 1.0}, gp_Pnt2d(0.5, 0.5), 0.2);
  const g::SurfaceEdit beside_hole = edit_of(*holed, {move(5, 7, gp_Vec(0, 0, 3))}, sides);
  CHECK(valid(*g::edit_surface(*holed, "", beside_hole)));
}

void test_slips_at_a_joined_edge_do_not_add_up() {
  g::ShapePtr pair = two_halves();
  const std::string face = "F3:side(c1)";
  const g::SurfacePoles net = g::surface_poles(*pair, face, {});
  const int shared = net.poles.front().X() < net.poles.back().X() ? 0 : net.u_count - 1;
  int made = 0;
  bool refused = false;
  while (made < 10 && !refused) {
    try {
      pair = g::edit_surface(*pair, face, edit_of(*pair, {move(shared, -1, gp_Vec(0, 0, 0.0004))}, {}, {}, face));
      ++made;
    } catch (const std::invalid_argument& error) {
      refused = std::string(error.what()).find("would come off a face joined to it") != std::string::npos;
      CHECK(refused);
      break;
    }
  }
  std::printf("slips of 0.0004 mm: %d taken before the joined edge would open by more than 0.001 mm\n", made);
  CHECK(refused && made == 2);
}

void test_a_face_without_area_or_folded_is_refused() {
  const g::ShapePtr tube = sheet_of(new Geom_CylindricalSurface(gp_Ax3(), 20.0), 0.0, 2.0 * kPi, 0.0, 60.0);
  const auto top = [&](double by) {
    return g::edit_surface(*tube, "", edit_of(*tube, {move(-1, 1, gp_Vec(0, 0, by))}));
  };
  CHECK(throws_with([&] { top(-60.0); }, "no area"));
  CHECK(throws_with([&] { top(-90.0); }, "onto its other side"));
  CHECK(valid(*top(-59.0)));
  const g::ShapePtr flat = sheet_of(new Geom_Plane(gp_Ax3()), 0.0, 50.0, 0.0, 40.0);
  const auto inner = [&](double by) {
    return g::edit_surface(*flat, "", edit_of(*flat, {move(-1, 1, gp_Vec(0, by, 0))}, {}, net_fit(3, 3, 0, 0)));
  };
  CHECK(throws_with([&] { inner(90.0); }, "fold the face back onto itself"));
  CHECK(valid(*inner(15.0)));
  // Swung over a hinge it is no fold.
  CHECK(valid(*g::edit_surface(*flat, "", edit_of(*flat, {move(-1, 1, gp_Vec(0, -60, 30))}))));
}

void test_a_net_of_other_patches_is_not_taken_for_the_old() {
  // Two patches of degree 3 and one of degree 4: five control points.
  const g::ShapePtr flat = sheet_of(new Geom_Plane(gp_Ax3()), 0.0, 30.0, 0.0, 20.0);
  const g::RebuiltSurface cubic = g::rebuild_surface(*flat, "", net_fit(3, 3, 2, 1), BorderHold::Free, {});
  const g::RebuiltSurface quartic = g::rebuild_surface(*flat, "", net_fit(4, 3, 1, 1), BorderHold::Free, {});
  g::SurfaceEdit edit = edit_of(*cubic.body, {move(2, 1, gp_Vec(0, 0, 3))});
  edit.u_degree = 3;
  edit.v_degree = 3;
  edit.u_spans = 2;
  edit.v_spans = 1;
  CHECK(valid(*g::edit_surface(*cubic.body, "", edit)));
  CHECK(throws_with([&] { g::edit_surface(*quartic.body, "", edit); }, "degree 4 by 3 now"));
  edit.u_degree = 0;
  edit.v_degree = 0;
  CHECK(throws_with([&] { g::edit_surface(*quartic.body, "", edit); }, "patches 1 by 1 now"));
  // Not known, not compared.
  edit.u_spans = 0;
  edit.v_spans = 0;
  CHECK(valid(*g::edit_surface(*quartic.body, "", edit)));
}

// A sheet of about 100 by 80 mm with `height` mm of waves in it, 22 by 18
// patches.
g::ShapePtr waves(double height) {
  NCollection_Array2<gp_Pnt> poles(1, 25, 1, 21);
  for (int i = 1; i <= 25; ++i) {
    for (int j = 1; j <= 21; ++j) {
      const double u = (i - 1) / 24.0;
      const double v = (j - 1) / 20.0;
      poles(i, j) = gp_Pnt(100 * u, 80 * v, height * std::sin(2.6 * u + 0.4) * std::cos(2.1 * v));
    }
  }
  const auto even = [](int spans) {
    NCollection_Array1<double> knots(1, spans + 1);
    NCollection_Array1<int> mults(1, spans + 1);
    for (int i = 0; i <= spans; ++i) {
      knots(i + 1) = double(i) / spans;
      mults(i + 1) = i == 0 || i == spans ? 4 : 1;
    }
    return std::pair(knots, mults);
  };
  const auto [ku, mu] = even(22);
  const auto [kv, mv] = even(18);
  return sheet_of(new Geom_BSplineSurface(poles, ku, kv, mu, mv, 3, 3), 0.0, 1.0, 0.0, 1.0);
}

void test_a_curved_face_folded_onto_itself_is_refused() {
  // The control point slid along the face past the next ones: only a flat
  // face turns back at once, others round an edge of 0.00001 to 0.1 mm.
  for (const double height : {0.0, 0.01, 1.0, 12.0}) {
    const g::ShapePtr sheet = waves(height);
    const auto slid = [&](const gp_Vec& by) { return g::edit_surface(*sheet, "", edit_of(*sheet, {move(12, 10, by)})); };
    for (const double by : {5.0, 8.0}) {
      CHECK(valid(*slid(gp_Vec(by, 0, 0))));
    }
    for (const double by : {15.0, 20.0, 60.0, 150.0}) {
      CHECK(throws_with([&] { slid(gp_Vec(by, 0, 0)); }, "fold the face back onto itself"));
    }
    // A tall, thin peak is no fold.
    CHECK(valid(*slid(gp_Vec(0, 0, 80))));
  }
}

void test_a_side_in_one_point_keeps_its_tangents() {
  const occ::handle<Geom_Surface> ball = new Geom_SphericalSurface(gp_Ax3(), 25.0);
  const g::ShapePtr octant = sheet_of(ball, 0.0, 0.5 * kPi, 0.0, 0.5 * kPi);
  const g::ShapePtr wedge = sheet_of(ball, 0.0, 1.2, -0.5 * kPi, 0.5 * kPi);
  for (const g::ShapePtr& sheet : {octant, wedge}) {
    for (const int degree : {3, 4, 5}) {
      for (const int spans : {16, 20, 31}) {
        const g::RebuiltSurface made =
            g::rebuild_surface(*sheet, "", net_fit(degree, degree, spans, spans), BorderHold::G1, {});
        CHECK(valid(*made.body) && made.deviation < 1e-3);
        // Beside the pole, against the sphere's own normal.
        const occ::handle<Geom_Surface> on = BRep_Tool::Surface(face_of(*made.body));
        double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
        on->Bounds(u1, u2, v1, v2);
        double worst = 0.0;
        for (int i = 0; i <= 20; ++i) {
          for (const double in : {1e-4, 1e-3, 1e-2}) {
            gp_Pnt p;
            gp_Vec du, dv;
            on->D1(u1 + (u2 - u1) * i / 20.0, v2 - (v2 - v1) * in, p, du, dv);
            worst = std::max(worst, du.Crossed(dv).Angle(gp_Vec(gp_Pnt(0, 0, 0), p)) * kDegrees);
          }
        }
        CHECK(worst < kAngle);
      }
    }
  }
}

void test_a_tube_with_a_hole_is_refitted_at_any_size() {
  // Edges once a rounding farther off than their tolerance said.
  struct Case {
    double hole, angle;
    int u, v;
  };
  for (const Case& c : {Case{24, 0, 24, 12}, Case{26, 0.3, 32, 16}, Case{30, 0, 24, 12}, Case{32, 0.3, 24, 12},
                        Case{34, 0, 16, 4}, Case{34, kPi / 4, 16, 4}, Case{34, kPi / 2, 16, 4}}) {
    const gp_Dir way(std::cos(c.angle), std::sin(c.angle), 0);
    const TopoDS_Shape cut =
        BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(20.0, 60.0).Shape(),
                        BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 30).Translated(gp_Vec(way) * -50.0), way),
                                                 c.hole / 2, 100.0)
                            .Shape())
            .Shape();
    for (TopExp_Explorer f(cut, TopAbs_FACE); f.More(); f.Next()) {
      const BRepAdaptor_Surface on(TopoDS::Face(f.Current()));
      if (on.GetType() == GeomAbs_Cylinder && std::abs(on.Cylinder().Radius() - 20.0) < 1e-9) {
        const g::ShapePtr tube = sheet_of({TopoDS::Face(BRepBuilderAPI_Copy(f.Current()).Shape())});
        const g::RebuiltSurface made = g::rebuild_surface(*tube, "", net_fit(3, 3, c.u, c.v), BorderHold::Free, {});
        const Kept kept = kept_edges(*made.body);
        std::printf("tube with a hole of %.0f mm: edges %.2e mm off, %.2e mm above their tolerance\n", c.hole, kept.gap,
                    kept.above);
        CHECK(valid(*made.body) && kept.gap <= 1e-5 && kept.above <= 0.0);
      }
    }
  }
}

} // namespace
} // namespace test

MITCAD_BUNDLED_TEST(surface_poles) {
  mitcad::geometry::enable_input_checks(true);
#define RUN(name) test::guarded(#name, test::name)
  RUN(test_the_net_of_a_cylinder_is_exact);
  RUN(test_the_net_of_a_freeform_face_is_its_own);
  RUN(test_the_nets_of_swept_and_offset_faces);
  RUN(test_a_control_point_of_a_plane_lifts_a_known_bump);
  RUN(test_locked_borders_of_a_freeform_face_stay);
  RUN(test_the_falloff_fades_with_the_distance);
  RUN(test_a_trimmed_face_keeps_its_trims);
  RUN(test_a_joined_face_stays_joined_or_is_refused);
  RUN(test_closed_and_pointed_faces_are_edited);
  RUN(test_a_cone_follows_a_row);
  RUN(test_edits_are_refused_in_words);
  RUN(test_raising_the_degree_is_exact);
  RUN(test_analytic_faces_are_refitted_without_weights);
  RUN(test_a_freeform_face_is_refitted_within_a_tolerance_or_refused);
  RUN(test_a_trimmed_and_a_joined_face_are_refitted);
  RUN(test_an_edit_of_a_rebuilt_net_tells_its_deviation);
  RUN(test_a_reversed_face_keeps_its_side);
  RUN(test_a_narrow_ridge_is_not_overlooked);
  RUN(test_a_round_face_with_a_hole_is_edited_and_raised);
  RUN(test_a_raised_round_face_keeps_its_edges);
  RUN(test_the_trimmed_edges_are_what_is_kept);
  RUN(test_slips_at_a_joined_edge_do_not_add_up);
  RUN(test_a_face_without_area_or_folded_is_refused);
  RUN(test_a_net_of_other_patches_is_not_taken_for_the_old);
  RUN(test_a_curved_face_folded_onto_itself_is_refused);
  RUN(test_a_side_in_one_point_keeps_its_tangents);
  RUN(test_a_tube_with_a_hole_is_refitted_at_any_size);
#undef RUN
  for (const std::string& change : mitcad::geometry::input_changes()) {
    std::fprintf(stderr, "an input changed: %s\n", change.c_str());
    ++test::failures;
  }
  if (test::failures == 0) {
    std::puts("test_surface_poles: all checks passed");
  }
  return test::failures == 0 ? 0 : 1;
}
