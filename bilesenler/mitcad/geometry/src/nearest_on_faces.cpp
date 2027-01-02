// SPDX-License-Identifier: MIT
#include "nearest_on_faces.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <utility>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Curve2d.hxx>
#include <BRepLib.hxx>
#include <BRepTools_WireExplorer.hxx>
#include <BRep_Tool.hxx>
#include <ElCLib.hxx>
#include <ElSLib.hxx>
#include <GeomConvert.hxx>
#include <GeomConvert_BSplineCurveToBezierCurve.hxx>
#include <GeomConvert_BSplineSurfaceToBezierSurface.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_BezierCurve.hxx>
#include <Geom_BezierSurface.hxx>
#include <Geom_RectangularTrimmedSurface.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <NCollection_IndexedMap.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Vertex.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Circ.hxx>
#include <gp_Cone.hxx>
#include <gp_Torus.hxx>
#include <gp_Vec.hxx>

#include "bezier_distance.hpp"
#include "meshed_faces.hpp"

namespace mitcad::geometry::detail {
namespace {

constexpr double kInfinity = std::numeric_limits<double>::infinity();
constexpr double kPi = 3.14159265358979323846;
// Distances (mm) closer than this are the same.
constexpr double kSame = 1e-9;
constexpr double kMostLoose = 1e-3;
// A foot is square below the point where the way to it strays from the
// normal by less than this share of its length (or this length, mm).
constexpr double kSquareShare = 1e-6;
constexpr double kSquareLength = 1e-7;
// Round faces and edges are boxed in pieces of at most this angle.
constexpr double kPiece = kPi / 8.0;

struct Box {
  std::array<double, 3> low{kInfinity, kInfinity, kInfinity};
  std::array<double, 3> high{-kInfinity, -kInfinity, -kInfinity};

  void add(const gp_Pnt& p, double around) {
    for (int k = 0; k < 3; ++k) {
      const auto i = static_cast<std::size_t>(k);
      low[i] = std::min(low[i], p.Coord(k + 1) - around);
      high[i] = std::max(high[i], p.Coord(k + 1) + around);
    }
  }
  void add(const Box& b) {
    for (std::size_t i = 0; i < 3; ++i) {
      low[i] = std::min(low[i], b.low[i]);
      high[i] = std::max(high[i], b.high[i]);
    }
  }
  double distance(const gp_Pnt& p) const {
    double sum = 0.0;
    for (int k = 0; k < 3; ++k) {
      const auto i = static_cast<std::size_t>(k);
      const double off = std::max({low[i] - p.Coord(k + 1), p.Coord(k + 1) - high[i], 0.0});
      sum += off * off;
    }
    return std::sqrt(sum);
  }
};

// A tree of boxes over items, halved at the middle of the longest side.
class BoxTree {
public:
  void build(std::vector<Box> boxes) {
    m_boxes = std::move(boxes);
    m_order.resize(m_boxes.size());
    std::iota(m_order.begin(), m_order.end(), std::size_t{0});
    m_nodes.clear();
    if (!m_boxes.empty()) {
      split(0, m_boxes.size());
    }
  }

  // Calls `visit(item)` for the items whose boxes are nearer than
  // `limit()`, nearer boxes first where the tree tells.
  template <typename Limit, typename Visit>
  void search(const gp_Pnt& p, const Limit& limit, const Visit& visit) const {
    if (m_nodes.empty()) {
      return;
    }
    std::vector<std::pair<double, std::size_t>> stack{{m_nodes[0].box.distance(p), 0}};
    while (!stack.empty()) {
      const auto [near, at] = stack.back();
      stack.pop_back();
      if (near >= limit()) {
        continue;
      }
      const Node& node = m_nodes[at];
      if (node.left == 0) {
        for (std::size_t i = node.first; i < node.last; ++i) {
          if (m_boxes[m_order[i]].distance(p) < limit()) {
            visit(m_order[i]);
          }
        }
        continue;
      }
      std::pair<double, std::size_t> a{m_nodes[node.left].box.distance(p), node.left};
      std::pair<double, std::size_t> b{m_nodes[node.right].box.distance(p), node.right};
      if (a.first < b.first) {
        std::swap(a, b);
      }
      stack.push_back(a); // the nearer one is taken next
      stack.push_back(b);
    }
  }

private:
  struct Node {
    Box box;
    std::size_t first = 0;
    std::size_t last = 0;
    std::size_t left = 0; // 0: a leaf
    std::size_t right = 0;
  };

  std::size_t split(std::size_t first, std::size_t last) {
    const std::size_t at = m_nodes.size();
    m_nodes.emplace_back();
    Box box;
    for (std::size_t i = first; i < last; ++i) {
      box.add(m_boxes[m_order[i]]);
    }
    m_nodes[at].box = box;
    m_nodes[at].first = first;
    m_nodes[at].last = last;
    if (last - first > 4) {
      std::size_t axis = 0;
      for (std::size_t k = 1; k < 3; ++k) {
        if (box.high[k] - box.low[k] > box.high[axis] - box.low[axis]) {
          axis = k;
        }
      }
      const std::size_t middle = (first + last) / 2;
      const auto begin = m_order.begin();
      std::nth_element(begin + static_cast<std::ptrdiff_t>(first), begin + static_cast<std::ptrdiff_t>(middle),
                       begin + static_cast<std::ptrdiff_t>(last), [&](std::size_t a, std::size_t b) {
                         return m_boxes[a].low[axis] + m_boxes[a].high[axis] <
                                m_boxes[b].low[axis] + m_boxes[b].high[axis];
                       });
      const std::size_t left = split(first, middle);
      const std::size_t right = split(middle, last);
      m_nodes[at].left = left;
      m_nodes[at].right = right;
    }
    return at;
  }

  std::vector<Box> m_boxes;
  std::vector<std::size_t> m_order;
  std::vector<Node> m_nodes;
};

// An edge beside one face: where the edge runs on it.
struct EdgeSide {
  std::size_t face = 0;
  BRepAdaptor_Curve2d curve;
};

struct FaceEdge {
  TopoDS_Edge edge;
  std::unique_ptr<BRepAdaptor_Curve> curve;
  double first = 0.0;
  double last = 0.0;
  std::vector<EdgeSide> sides;
  // The corners at its two ends.
  std::array<int, 2> corners{-1, -1};
  // How far its Bezier pieces may lie from it (0: they are it).
  double stray = 0.0;
  bool open() const { return sides.size() < 2; }
};

struct Corner {
  gp_Vec normal{0.0, 0.0, 0.0}; // the faces' normals, weighted by their angles
  std::vector<gp_Vec> normals;  // one by one
  bool open = false;            // at the end of an open edge
};

// A part of a face: of a plain one a rectangle of its parameters, of
// another a Bezier patch.
struct FacePart {
  std::size_t face = 0;
  int patch = -1;
};

// A part of an edge between two of its parameters: a line, an arc, or a
// Bezier piece.
struct EdgePart {
  std::size_t edge = 0;
  double first = 0.0;
  double last = 0.0;
  gp_Pnt a;
  gp_Pnt b;
  int patch = -1;
};

struct FaceFoot {
  std::size_t face = 0;
  gp_Pnt2d uv;
  gp_Pnt point;
  double distance = kInfinity;
  bool square = false;
};

// The nearest point of the cone's half the point lies beside (a point past
// the apex lies beside it too, not only beside the other half).
void cone_parameters(const gp_Cone& cone, const gp_Pnt& p, double& u, double& v) {
  ElSLib::Parameters(cone, p, u, v);
  const gp_Vec way(cone.Location(), p);
  const double x = way.Dot(gp_Vec(cone.Position().XDirection()));
  const double y = way.Dot(gp_Vec(cone.Position().YDirection()));
  const double z = way.Dot(gp_Vec(cone.Axis().Direction()));
  const double lean = std::sin(cone.SemiAngle());
  const double along = (std::hypot(x, y) - cone.RefRadius()) * lean + z * std::cos(cone.SemiAngle());
  if (cone.RefRadius() + along * lean >= 0.0) {
    u = std::atan2(y, x);
    u += u < 0.0 ? 2.0 * kPi : 0.0;
    v = along;
  }
}

// The patch's four sides as curves.
void take_sides(const Geom_BezierSurface& made, BezierPatch& patch) {
  for (const bool along_u : {true, false}) {
    const int count = along_u ? made.NbUPoles() : made.NbVPoles();
    const int across = along_u ? made.NbVPoles() : made.NbUPoles();
    for (const bool end : {false, true}) {
      const int row = end ? across : 1;
      std::vector<gp_Pnt> poles;
      std::vector<double> weights;
      for (int k = 1; k <= count; ++k) {
        poles.push_back(along_u ? made.Pole(k, row) : made.Pole(row, k));
        weights.push_back(along_u ? made.Weight(k, row) : made.Weight(row, k));
      }
      BezierPatch curve(count - 1, 0, poles, weights);
      curve.u = along_u ? patch.u : patch.v;
      patch.creases.push_back({std::move(curve), along_u, (along_u ? patch.v : patch.u)[end ? 1 : 0]});
    }
  }
}

// Whether the normals of two neighbouring patches differ along a side they
// share.
bool has_crease(const NCollection_Array2<occ::handle<Geom_BezierSurface>>& patch) {
  const auto differ = [](const Geom_BezierSurface& a, const Geom_BezierSurface& b, bool in_u) {
    constexpr int kPlaces = 8;
    for (int k = 0; k <= kPlaces; ++k) {
      const double s = (k + 0.5) / (kPlaces + 1.0);
      gp_Pnt p;
      gp_Vec du;
      gp_Vec dv;
      a.D1(in_u ? 1.0 : s, in_u ? s : 1.0, p, du, dv);
      const gp_Vec before = du.Crossed(dv);
      b.D1(in_u ? 0.0 : s, in_u ? s : 0.0, p, du, dv);
      const gp_Vec after = du.Crossed(dv);
      const double sizes = before.Magnitude() * after.Magnitude();
      if (sizes > 0.0 && before.Dot(after) < sizes * (1.0 - 1e-13)) {
        return true;
      }
    }
    return false;
  };
  for (int i = 1; i <= patch.UpperRow(); ++i) {
    for (int j = 1; j <= patch.UpperCol(); ++j) {
      if ((i > 1 && differ(*patch(i - 1, j), *patch(i, j), true)) ||
          (j > 1 && differ(*patch(i, j - 1), *patch(i, j), false))) {
        return true;
      }
    }
  }
  return false;
}

bool square_to(const gp_Vec& way, const gp_Vec& normal) {
  const double along = way.Dot(normal);
  const double off = (way - normal * along).Magnitude();
  return off <= std::max(kSquareLength, kSquareShare * way.Magnitude());
}

} // namespace

struct NearestOnFaces::Data {
  std::vector<PlacedFace> faces;
  std::vector<BezierPatch> patches; // of the faces
  std::vector<double> strays;       // of each face's patches from it (0: they are it)
  std::vector<bool> creased;
  std::vector<FacePart> parts;
  BoxTree part_tree;
  std::vector<FaceEdge> edges;
  std::vector<BezierPatch> pieces; // of the edges
  std::vector<EdgePart> edge_parts;
  BoxTree edge_tree;
  std::vector<Corner> corners;
  // Apexes and poles, which no edge with a length ends at: the corner and
  // where it is.
  std::vector<std::pair<int, gp_Pnt>> apexes;
  // How far the edges' curves run beside the faces at most: an edge and a
  // face's point are told apart by more than this.
  double loose = kSame;

  void take_faces();
  void take_plain(std::size_t face, std::vector<Box>& boxes);
  void take_patches(std::size_t face, std::vector<Box>& boxes);
  void take_edges();
  void take_corners(const NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>& vertices);
  void take_edge_parts(std::size_t edge, std::vector<Box>& boxes);

  // On a plain face's whole surface.
  FaceFoot plain_foot(const gp_Pnt& p, std::size_t face) const;
  FaceFoot foot_at(const gp_Pnt& p, std::size_t face, const gp_Pnt2d& uv) const;
  // Followed from the start by Newton's steps, wherever that ends.
  FaceFoot followed(const gp_Pnt& p, std::size_t face, const gp_Pnt2d& start) const;
  // Whether the face's surface tells its nearest point by itself.
  bool plain(std::size_t face) const { return faces[face].surface->GetType() <= GeomAbs_Torus; }
  double on_edge(const gp_Pnt& p, std::size_t edge, double start) const;
  gp_Vec face_normal(const FaceFoot& foot) const;
  // The sum of the normals beside an edge at its parameter, and each.
  gp_Vec edge_normal(const FaceEdge& edge, double t, std::vector<gp_Vec>& each) const;

  // The middle of the face's parameters.
  gp_XY middle(const PlacedFace& face) const {
    const std::array<double, 2>& low = face.trims->low();
    const std::array<double, 2>& high = face.trims->high();
    return gp_XY(0.5 * (low[0] + high[0]), 0.5 * (low[1] + high[1]));
  }
};

void NearestOnFaces::Data::take_faces() {
  std::vector<Box> boxes;
  strays.assign(faces.size(), 0.0);
  creased.assign(faces.size(), false);
  for (std::size_t f = 0; f < faces.size(); ++f) {
    if (plain(f)) {
      take_plain(f, boxes);
    } else {
      take_patches(f, boxes);
    }
  }
  part_tree.build(std::move(boxes));
}

void NearestOnFaces::Data::take_plain(std::size_t f, std::vector<Box>& boxes) {
  const BRepAdaptor_Surface& s = *faces[f].surface;
  const FaceTrims& trims = *faces[f].trims;
  const std::array<double, 2>& low = trims.low();
  const std::array<double, 2>& high = trims.high();
  // The largest second derivatives each way: how far a rectangle's
  // surface strays from what its four corners span.
  double bend_u = 0.0;
  double bend_v = 0.0;
  switch (s.GetType()) {
  case GeomAbs_Cylinder:
    bend_u = s.Cylinder().Radius();
    break;
  case GeomAbs_Cone: {
    const double lean = std::sin(s.Cone().SemiAngle());
    bend_u = std::max(std::abs(s.Cone().RefRadius() + low[1] * lean), std::abs(s.Cone().RefRadius() + high[1] * lean));
    break;
  }
  case GeomAbs_Sphere:
    bend_u = bend_v = s.Sphere().Radius();
    break;
  case GeomAbs_Torus:
    bend_u = s.Torus().MajorRadius() + s.Torus().MinorRadius();
    bend_v = s.Torus().MinorRadius();
    break;
  default:
    break;
  }
  const auto count = [&](std::size_t k, double bend) {
    if (bend > 0.0) {
      return std::clamp(static_cast<int>(std::ceil((high[k] - low[k]) / kPiece)), 1, 64);
    }
    // A face with an uneven outline leaves parts of its box out.
    return trims.pieces() > 4 ? 4 : 1;
  };
  const int nu = count(0, bend_u);
  const int nv = count(1, bend_v);
  const double du = (high[0] - low[0]) / nu;
  const double dv = (high[1] - low[1]) / nv;
  const double stray = 0.125 * (bend_u * du * du + bend_v * dv * dv) + 1e-9;
  for (int i = 0; i < nu; ++i) {
    for (int j = 0; j < nv; ++j) {
      const double u = low[0] + i * du;
      const double v = low[1] + j * dv;
      if (nu * nv > 1 && !trims.reaches(u, u + du, v, v + dv)) {
        continue;
      }
      Box box;
      for (const double cu : {u, u + du}) {
        for (const double cv : {v, v + dv}) {
          box.add(s.Value(cu, cv), stray);
        }
      }
      parts.push_back({f, -1});
      boxes.push_back(box);
    }
  }
}

void NearestOnFaces::Data::take_patches(std::size_t f, std::vector<Box>& boxes) {
  const PlacedFace& face = faces[f];
  occ::handle<Geom_Surface> surface = BRep_Tool::Surface(face.face);
  while (const auto trimmed = occ::down_cast<Geom_RectangularTrimmedSurface>(surface)) {
    surface = trimmed->BasisSurface();
  }
  const std::array<double, 2>& low = face.trims->low();
  const std::array<double, 2>& high = face.trims->high();
  occ::handle<Geom_BSplineSurface> spline = occ::down_cast<Geom_BSplineSurface>(surface);
  bool exact = true;
  if (!spline.IsNull()) {
    spline = occ::down_cast<Geom_BSplineSurface>(spline->Copy());
  } else if (!occ::down_cast<Geom_BezierSurface>(surface).IsNull()) {
    spline = GeomConvert::SurfaceToBSplineSurface(surface);
  } else {
    exact = false;
    spline = GeomConvert::SurfaceToBSplineSurface(
        new Geom_RectangularTrimmedSurface(surface, low[0], high[0], low[1], high[1]));
  }
  if (spline.IsNull()) {
    throw std::runtime_error("a face's surface could not be prepared to measure to it");
  }
  if (spline->IsUPeriodic()) {
    spline->SetUNotPeriodic();
  }
  if (spline->IsVPeriodic()) {
    spline->SetVNotPeriodic();
  }
  GeomConvert_BSplineSurfaceToBezierSurface convert(spline);
  NCollection_Array2<occ::handle<Geom_BezierSurface>> patch(1, convert.NbUPatches(), 1, convert.NbVPatches());
  NCollection_Array1<double> u(1, convert.NbUPatches() + 1);
  NCollection_Array1<double> v(1, convert.NbVPatches() + 1);
  convert.Patches(patch);
  convert.UKnots(u);
  convert.VKnots(v);
  creased[f] = has_crease(patch);
  const double period_u = face.surface->IsUPeriodic() ? face.surface->UPeriod() : 0.0;
  const double period_v = face.surface->IsVPeriodic() ? face.surface->VPeriod() : 0.0;
  for (int i = 1; i <= convert.NbUPatches(); ++i) {
    for (int j = 1; j <= convert.NbVPatches(); ++j) {
      bool reached = false;
      for (const double a : {0.0, -period_u, period_u}) {
        for (const double b : {0.0, -period_v, period_v}) {
          reached = reached || face.trims->reaches(u(i) + a, u(i + 1) + a, v(j) + b, v(j + 1) + b);
        }
      }
      if (!reached) {
        continue;
      }
      const Geom_BezierSurface& made = *patch(i, j);
      std::vector<gp_Pnt> poles;
      std::vector<double> weights;
      for (int k = 1; k <= made.NbUPoles(); ++k) {
        for (int l = 1; l <= made.NbVPoles(); ++l) {
          poles.push_back(made.Pole(k, l));
          weights.push_back(made.Weight(k, l));
        }
      }
      BezierPatch taken(made.UDegree(), made.VDegree(), poles, weights);
      taken.u = {u(i), u(i + 1)};
      taken.v = {v(j), v(j + 1)};
      if (creased[f]) {
        take_sides(made, taken);
      }
      if (!exact) {
        // How far the pieces run beside the surface, with a margin.
        constexpr int kPlaces = 4;
        for (int a = 0; a <= kPlaces; ++a) {
          for (int b = 0; b <= kPlaces; ++b) {
            const double su = (a + 0.5 * (b % 2)) / (kPlaces + 0.5);
            const double sv = (b + 0.5 * (a % 2)) / (kPlaces + 0.5);
            const FaceFoot foot = followed(made.Value(su, sv), f, gp_Pnt2d(u(i) + su * (u(i + 1) - u(i)),
                                                                          v(j) + sv * (v(j + 1) - v(j))));
            strays[f] = std::max(strays[f], foot.distance > kSame ? 2.0 * foot.distance : 0.0);
          }
        }
      }
      Box box;
      box.low = taken.low;
      box.high = taken.high;
      parts.push_back({f, static_cast<int>(patches.size())});
      patches.push_back(std::move(taken));
      boxes.push_back(box);
    }
  }
  // The boxes hold the face itself.
  for (std::size_t i = boxes.size(); i-- > 0 && parts[i].face == f;) {
    for (std::size_t k = 0; k < 3; ++k) {
      boxes[i].low[k] -= strays[f] + kSame;
      boxes[i].high[k] += strays[f] + kSame;
    }
  }
}

void NearestOnFaces::Data::take_edge_parts(std::size_t index, std::vector<Box>& boxes) {
  FaceEdge& edge = edges[index];
  const auto type = edge.curve->GetType();
  if (type == GeomAbs_Line || type == GeomAbs_Circle) {
    const double turn = type == GeomAbs_Circle ? kPiece : edge.last - edge.first;
    const int count = std::max(1, static_cast<int>(std::ceil((edge.last - edge.first) / turn - 1e-9)));
    const double step = (edge.last - edge.first) / count;
    const double stray = type == GeomAbs_Circle ? edge.curve->Circle().Radius() * step * step / 8.0 : 0.0;
    for (int i = 0; i < count; ++i) {
      EdgePart part;
      part.edge = index;
      part.first = edge.first + i * step;
      part.last = i + 1 == count ? edge.last : part.first + step;
      part.a = edge.curve->Value(part.first);
      part.b = edge.curve->Value(part.last);
      Box box;
      box.add(part.a, stray + kSame);
      box.add(part.b, stray + kSame);
      edge_parts.push_back(part);
      boxes.push_back(box);
    }
    return;
  }
  double first = 0.0;
  double last = 0.0;
  occ::handle<Geom_Curve> curve = BRep_Tool::Curve(edge.edge, first, last);
  if (curve.IsNull()) {
    TopoDS_Edge built = edge.edge;
    if (!BRepLib::BuildCurve3d(built) || (curve = BRep_Tool::Curve(built, first, last)).IsNull()) {
      throw std::invalid_argument("an edge of the faces measured against has no curve");
    }
  }
  const bool exact = type == GeomAbs_BSplineCurve || type == GeomAbs_BezierCurve;
  const occ::handle<Geom_BSplineCurve> spline =
      GeomConvert::CurveToBSplineCurve(new Geom_TrimmedCurve(curve, first, last));
  GeomConvert_BSplineCurveToBezierCurve convert(spline);
  NCollection_Array1<double> knots(1, convert.NbArcs() + 1);
  convert.Knots(knots);
  const double shift = edge.first - knots(1);
  const std::size_t start = boxes.size();
  for (int i = 1; i <= convert.NbArcs(); ++i) {
    const occ::handle<Geom_BezierCurve> arc = convert.Arc(i);
    std::vector<gp_Pnt> poles;
    std::vector<double> weights;
    for (int k = 1; k <= arc->NbPoles(); ++k) {
      poles.push_back(arc->Pole(k));
      weights.push_back(arc->Weight(k));
    }
    BezierPatch taken(arc->Degree(), 0, poles, weights);
    taken.u = {knots(i) + shift, knots(i + 1) + shift};
    for (int k = 0; !exact && k <= 8; ++k) {
      const gp_Pnt p = arc->Value(k / 8.0);
      const double t = on_edge(p, index, taken.u[0] + (taken.u[1] - taken.u[0]) * k / 8.0);
      const double off = edge.curve->Value(t).Distance(p);
      edge.stray = std::max(edge.stray, off > kSame ? 2.0 * off : 0.0);
    }
    Box box;
    box.low = taken.low;
    box.high = taken.high;
    EdgePart part;
    part.edge = index;
    part.patch = static_cast<int>(pieces.size());
    pieces.push_back(std::move(taken));
    edge_parts.push_back(part);
    boxes.push_back(box);
  }
  for (std::size_t i = start; i < boxes.size(); ++i) {
    for (std::size_t k = 0; k < 3; ++k) {
      boxes[i].low[k] -= edge.stray + kSame;
      boxes[i].high[k] += edge.stray + kSame;
    }
  }
}

void NearestOnFaces::Data::take_edges() {
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> map;
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> vertices;
  for (std::size_t f = 0; f < faces.size(); ++f) {
    for (TopExp_Explorer it(faces[f].face, TopAbs_EDGE); it.More(); it.Next()) {
      const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
      if (BRep_Tool::Degenerated(edge)) {
        const TopoDS_Vertex apex = TopExp::FirstVertex(edge);
        if (!apex.IsNull()) {
          apexes.emplace_back(vertices.Add(apex) - 1, BRep_Tool::Pnt(apex));
        }
        continue;
      }
      if (edge.Orientation() == TopAbs_INTERNAL || edge.Orientation() == TopAbs_EXTERNAL) {
        continue;
      }
      const int known = map.FindIndex(edge);
      const std::size_t index = static_cast<std::size_t>(known > 0 ? known : map.Add(edge)) - 1;
      if (known == 0) {
        FaceEdge made;
        made.edge = TopoDS::Edge(edge.Oriented(TopAbs_FORWARD));
        made.curve = std::make_unique<BRepAdaptor_Curve>(made.edge);
        made.first = made.curve->FirstParameter();
        made.last = made.curve->LastParameter();
        TopoDS_Vertex a;
        TopoDS_Vertex b;
        TopExp::Vertices(made.edge, a, b);
        if (!a.IsNull()) {
          made.corners[0] = vertices.Add(a) - 1;
        }
        if (!b.IsNull()) {
          made.corners[1] = vertices.Add(b) - 1;
        }
        edges.push_back(std::move(made));
      }
      // A seam comes twice, once each way: its two sides.
      EdgeSide side;
      side.face = f;
      side.curve.Initialize(edge, faces[f].face);
      edges[index].sides.push_back(side);
    }
  }
  std::vector<Box> boxes;
  for (std::size_t e = 0; e < edges.size(); ++e) {
    take_edge_parts(e, boxes);
    for (const EdgeSide& side : edges[e].sides) {
      constexpr int kPlaces = 11;
      for (int i = 0; i <= kPlaces; ++i) {
        const double t = edges[e].first + (edges[e].last - edges[e].first) * i / kPlaces;
        const gp_Pnt2d uv = side.curve.Value(t);
        loose = std::max(loose, 1.5 * faces[side.face].surface->Value(uv.X(), uv.Y()).Distance(edges[e].curve->Value(t)));
      }
    }
  }
  loose = std::min(loose, kMostLoose);
  edge_tree.build(std::move(boxes));
  take_corners(vertices);
}

void NearestOnFaces::Data::take_corners(
    const NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>& vertices) {
  corners.resize(static_cast<std::size_t>(vertices.Extent()));
  const auto take = [this](int corner, const gp_Vec& normal, double weight) {
    if (corner < 0 || normal.Magnitude() < 0.5 || !(weight > 0.0)) {
      return;
    }
    Corner& at = corners[static_cast<std::size_t>(corner)];
    at.normal += normal * weight;
    at.normals.push_back(normal);
  };
  for (const FaceEdge& edge : edges) {
    for (const int corner : edge.corners) {
      if (corner >= 0 && edge.open()) {
        corners[static_cast<std::size_t>(corner)].open = true;
      }
    }
  }
  for (const PlacedFace& face : faces) {
    // In the surface's own sense the material lies to the left of the
    // boundary as it runs.
    const TopoDS_Face forward = TopoDS::Face(face.face.Oriented(TopAbs_FORWARD));
    for (TopExp_Explorer wires(forward, TopAbs_WIRE); wires.More(); wires.Next()) {
      struct Pass {
        TopoDS_Edge edge;
        TopoDS_Vertex start;
      };
      std::vector<Pass> passes;
      for (BRepTools_WireExplorer it(TopoDS::Wire(wires.Current()), forward); it.More(); it.Next()) {
        passes.push_back({it.Current(), it.CurrentVertex()});
      }
      for (std::size_t i = 0; i < passes.size(); ++i) {
        const TopoDS_Edge& out = passes[i].edge;
        const int corner = vertices.FindIndex(passes[i].start) - 1;
        if (corner < 0) {
          continue;
        }
        const BRepAdaptor_Curve2d on(out, forward);
        if (BRep_Tool::Degenerated(out)) {
          // An apex or a pole: the normals all round it, read beside it.
          const gp_XY inner = middle(face);
          constexpr int kAround = 32;
          for (int k = 0; k < kAround; ++k) {
            const double t = on.FirstParameter() + (on.LastParameter() - on.FirstParameter()) * (k + 0.5) / kAround;
            const gp_XY at = on.Value(t).XY();
            // Towards the face, across the degenerate edge only.
            gp_Pnt2d p;
            gp_Vec2d along;
            on.D1(t, p, along);
            gp_XY in = inner - at;
            if (along.Magnitude() > 0.0) {
              const gp_XY d = along.XY() / along.Magnitude();
              in -= d * in.Dot(d);
            }
            const gp_XY beside = at + in * 1e-4;
            take(corner, face.normal(beside.X(), beside.Y()), 1.0 / kAround);
          }
          continue;
        }
        const TopoDS_Edge& in = passes[(i + passes.size() - 1) % passes.size()].edge;
        if (BRep_Tool::Degenerated(in)) {
          continue;
        }
        const BRepAdaptor_Curve leaving(out);
        const BRepAdaptor_Curve arriving(in);
        const bool out_back = out.Orientation() == TopAbs_REVERSED;
        const bool in_back = in.Orientation() == TopAbs_REVERSED;
        gp_Pnt p;
        gp_Vec away;
        gp_Vec to;
        leaving.D1(out_back ? leaving.LastParameter() : leaving.FirstParameter(), p, away);
        arriving.D1(in_back ? arriving.FirstParameter() : arriving.LastParameter(), p, to);
        if (out_back) {
          away.Reverse();
        }
        if (!in_back) {
          to.Reverse(); // back along the arriving edge
        }
        const gp_Pnt2d uv = on.Value(out_back ? on.LastParameter() : on.FirstParameter());
        const gp_Vec normal = face.normal(uv.X(), uv.Y());
        const gp_Vec own = normal * face.sign;
        double angle = std::atan2(away.Crossed(to).Dot(own), away.Dot(to));
        if (angle <= 1e-9) {
          angle += 2.0 * kPi;
        }
        take(corner, normal, angle);
      }
    }
  }
}

FaceFoot NearestOnFaces::Data::followed(const gp_Pnt& p, std::size_t index, const gp_Pnt2d& start) const {
  const BRepAdaptor_Surface& s = *faces[index].surface;
  // In the surface's range; brought back by whole periods where it closes
  // (a step beside a pole may run round many times).
  const auto held = [&s](double u, double v) {
    u = s.IsUPeriodic() ? u - s.UPeriod() * std::floor((u - s.FirstUParameter()) / s.UPeriod())
                        : std::clamp(u, s.FirstUParameter(), s.LastUParameter());
    v = s.IsVPeriodic() ? v - s.VPeriod() * std::floor((v - s.FirstVParameter()) / s.VPeriod())
                        : std::clamp(v, s.FirstVParameter(), s.LastVParameter());
    return gp_Pnt2d(u, v);
  };
  FaceFoot foot;
  foot.face = index;
  gp_Pnt2d uv = held(start.X(), start.Y());
  for (int round = 0; round < 30; ++round) {
    gp_Pnt q;
    gp_Vec du;
    gp_Vec dv;
    gp_Vec duu;
    gp_Vec dvv;
    gp_Vec duv;
    s.D2(uv.X(), uv.Y(), q, du, dv, duu, dvv, duv);
    const gp_Vec way(p, q);
    const double now = way.Magnitude();
    foot.uv = uv;
    foot.point = q;
    foot.distance = now;
    const double gu = way.Dot(du);
    const double gv = way.Dot(dv);
    const double e = du.SquareMagnitude();
    const double g = dv.SquareMagnitude();
    // The slope along the surface in length: nothing left to gain.
    if (std::abs(gu) <= 1e-12 * std::sqrt(e) * (1.0 + now) && std::abs(gv) <= 1e-12 * std::sqrt(g) * (1.0 + now)) {
      break;
    }
    double a = e + way.Dot(duu);
    double b = du.Dot(dv) + way.Dot(duv);
    double c = g + way.Dot(dvv);
    double det = a * c - b * b;
    if (!(a > 0.0 && c > 0.0 && det > 1e-9 * a * c)) {
      a = e;
      b = du.Dot(dv);
      c = g;
      det = a * c - b * b;
      if (!(det > 1e-14 * a * c)) {
        break; // a pole: the start is as good as any here
      }
    }
    const double su = (b * gv - c * gu) / det;
    const double sv = (b * gu - a * gv) / det;
    // Halved until it comes nearer.
    double share = 1.0;
    bool nearer = false;
    for (int half = 0; half < 24; ++half, share *= 0.5) {
      const gp_Pnt2d next = held(uv.X() + share * su, uv.Y() + share * sv);
      const gp_Pnt there = s.Value(next.X(), next.Y());
      const double then = there.Distance(p);
      if (then < now) {
        nearer = now - then > 1e-15 * (1.0 + now);
        uv = next;
        foot.uv = next;
        foot.point = there;
        foot.distance = then;
        break;
      }
    }
    if (!nearer) {
      break;
    }
  }
  return foot_at(p, index, foot.uv);
}

FaceFoot NearestOnFaces::Data::foot_at(const gp_Pnt& p, std::size_t index, const gp_Pnt2d& uv) const {
  const PlacedFace& face = faces[index];
  FaceFoot foot;
  foot.face = index;
  foot.uv = uv;
  foot.point = face.surface->Value(uv.X(), uv.Y());
  foot.distance = foot.point.Distance(p);
  const gp_Vec normal = face.normal(uv.X(), uv.Y());
  foot.square = normal.Magnitude() > 0.5 && square_to(gp_Vec(foot.point, p), normal);
  return foot;
}

FaceFoot NearestOnFaces::Data::plain_foot(const gp_Pnt& p, std::size_t index) const {
  const BRepAdaptor_Surface& s = *faces[index].surface;
  double u = 0.0;
  double v = 0.0;
  switch (s.GetType()) {
  case GeomAbs_Plane:
    ElSLib::Parameters(s.Plane(), p, u, v);
    break;
  case GeomAbs_Cylinder:
    ElSLib::Parameters(s.Cylinder(), p, u, v);
    break;
  case GeomAbs_Cone:
    cone_parameters(s.Cone(), p, u, v);
    break;
  case GeomAbs_Sphere:
    ElSLib::Parameters(s.Sphere(), p, u, v);
    break;
  default:
    ElSLib::Parameters(s.Torus(), p, u, v);
    break;
  }
  return foot_at(p, index, gp_Pnt2d(u, v));
}

double NearestOnFaces::Data::on_edge(const gp_Pnt& p, std::size_t index, double start) const {
  const FaceEdge& edge = edges[index];
  double t = std::clamp(start, edge.first, edge.last);
  double now = edge.curve->Value(t).Distance(p);
  for (int round = 0; round < 40; ++round) {
    gp_Pnt q;
    gp_Vec d1;
    gp_Vec d2;
    edge.curve->D2(t, q, d1, d2);
    const gp_Vec way(p, q);
    const double slope = way.Dot(d1);
    const double speed = d1.SquareMagnitude();
    if (!(speed > 0.0) || std::abs(slope) <= 1e-13 * std::sqrt(speed) * (1.0 + now)) {
      break;
    }
    double bend = speed + way.Dot(d2);
    if (!(bend > 1e-6 * speed)) {
      bend = speed;
    }
    double step = -slope / bend;
    bool nearer = false;
    for (int half = 0; half < 40; ++half, step *= 0.5) {
      const double next = std::clamp(t + step, edge.first, edge.last);
      const double then = edge.curve->Value(next).Distance(p);
      if (then < now) {
        nearer = now - then > 1e-15 * (1.0 + now);
        t = next;
        now = then;
        break;
      }
    }
    if (!nearer) {
      break;
    }
  }
  return t;
}

gp_Vec NearestOnFaces::Data::face_normal(const FaceFoot& foot) const {
  const PlacedFace& face = faces[foot.face];
  if (!foot.square && creased[foot.face]) {
    // A crease in the surface: the normals round it.
    const gp_XY size(face.trims->high()[0] - face.trims->low()[0], face.trims->high()[1] - face.trims->low()[1]);
    gp_Vec sum(0.0, 0.0, 0.0);
    for (const double a : {-1e-6, 1e-6}) {
      for (const double b : {-1e-6, 1e-6}) {
        const gp_Pnt2d uv(foot.uv.X() + a * size.X(), foot.uv.Y() + b * size.Y());
        if (face.holds(uv)) {
          sum += face.normal(uv.X(), uv.Y());
        }
      }
    }
    return sum;
  }
  const gp_Vec normal = face.normal(foot.uv.X(), foot.uv.Y());
  if (normal.Magnitude() > 0.5) {
    return normal;
  }
  // A pole: read beside it, towards the middle of the face's parameters.
  const gp_XY inner = middle(face);
  const gp_XY beside = foot.uv.XY() + (inner - foot.uv.XY()) * 1e-4;
  return face.normal(beside.X(), beside.Y());
}

gp_Vec NearestOnFaces::Data::edge_normal(const FaceEdge& edge, double t, std::vector<gp_Vec>& each) const {
  gp_Vec sum(0.0, 0.0, 0.0);
  for (const EdgeSide& side : edge.sides) {
    const gp_Pnt2d uv = side.curve.Value(t);
    const gp_Vec normal = faces[side.face].normal(uv.X(), uv.Y());
    if (normal.Magnitude() > 0.5) {
      sum += normal;
      each.push_back(normal);
    }
  }
  return sum;
}

NearestOnFaces::NearestOnFaces(const Shape& shape, const std::vector<int>& faces, const TopLoc_Location& placement)
    : m_data(std::make_unique<Data>()) {
  m_data->faces = placed_faces(shape, faces, placement);
  m_data->take_faces();
  m_data->take_edges();
}

NearestOnFaces::~NearestOnFaces() = default;

namespace {

// Bezier parts searched with what the caller knows already.
template <typename Limit, typename Take> class Feet final : public PatchFeet {
public:
  Feet(const Limit& limit, const Take& take) : m_limit(limit), m_take(take) {}
  double limit() const override { return m_limit(); }
  void take(double u, double v, bool inner) override { m_take(u, v, inner); }

private:
  const Limit& m_limit;
  const Take& m_take;
};

} // namespace

Nearest NearestOnFaces::to(const gp_Pnt& p) const {
  const Data& data = *m_data;
  // The edges first: their nearest point bounds what a face can add, which
  // is a place where the way to it is square to the face.
  std::size_t edge = data.edges.size();
  double at = 0.0;
  double near = kInfinity;
  const auto nearer_edge = [&](std::size_t index, double t) {
    const double distance = data.edges[index].curve->Value(t).Distance(p);
    if (distance < near) {
      near = distance;
      edge = index;
      at = t;
    }
  };
  data.edge_tree.search(
      p, [&near] { return near; },
      [&](std::size_t item) {
        const EdgePart& part = data.edge_parts[item];
        const FaceEdge& on = data.edges[part.edge];
        if (part.patch >= 0) {
          const auto limit = [&] { return near + on.stray; };
          const auto take = [&](double t, double, bool) { nearer_edge(part.edge, data.on_edge(p, part.edge, t)); };
          Feet<decltype(limit), decltype(take)> feet(limit, take);
          search_patch(data.pieces[static_cast<std::size_t>(part.patch)], p, feet);
          return;
        }
        if (on.curve->GetType() == GeomAbs_Line) {
          const gp_Vec along(part.a, part.b);
          const double length2 = along.SquareMagnitude();
          const double share = length2 > 0.0 ? std::clamp(gp_Vec(part.a, p).Dot(along) / length2, 0.0, 1.0) : 0.0;
          if (part.a.Translated(along * share).Distance(p) < near) {
            nearer_edge(part.edge, part.first + share * (part.last - part.first));
          }
          return;
        }
        double t = ElCLib::Parameter(on.curve->Circle(), p);
        t += 2.0 * kPi * std::ceil((part.first - t) / (2.0 * kPi));
        if (t <= part.last) {
          nearer_edge(part.edge, t);
        } else {
          nearer_edge(part.edge, part.first);
          nearer_edge(part.edge, part.last);
        }
      });
  int corner = -1;
  gp_Pnt apex;
  for (const auto& [index, place] : data.apexes) {
    if (place.Distance(p) < near) {
      near = place.Distance(p);
      corner = index;
      apex = place;
    }
  }
  FaceFoot best;
  best.face = data.faces.size();
  best.distance = near + data.loose;
  std::vector<std::size_t> told; // plain faces, told by one look
  data.part_tree.search(
      p, [&best] { return best.distance; },
      [&](std::size_t item) {
        const FacePart& part = data.parts[item];
        const PlacedFace& face = data.faces[part.face];
        const auto consider = [&](const FaceFoot& foot) {
          const bool counts = foot.square || (data.creased[part.face] && foot.distance < near - kSame);
          if (counts && foot.distance < best.distance && face.holds(foot.uv)) {
            best = foot;
          }
        };
        if (part.patch < 0) {
          if (std::find(told.begin(), told.end(), part.face) == told.end()) {
            told.push_back(part.face);
            consider(data.plain_foot(p, part.face));
          }
          return;
        }
        const auto limit = [&] { return best.distance + data.strays[part.face]; };
        const auto take = [&](double u, double v, bool inner) {
          const gp_Pnt2d uv(u, v);
          consider(inner ? data.followed(p, part.face, uv) : data.foot_at(p, part.face, uv));
        };
        Feet<decltype(limit), decltype(take)> feet(limit, take);
        search_patch(data.patches[static_cast<std::size_t>(part.patch)], p, feet);
      });
  // A face's point as near as the edge's, as far as the edge runs beside
  // its faces, is the edge's place seen on the face.
  const gp_Pnt border = corner >= 0 ? apex : edge < data.edges.size() ? data.edges[edge].curve->Value(at) : p;
  const bool on_face =
      best.face < data.faces.size() &&
      (best.distance <= near ||
       best.point.Distance(border) <= 2.0 * std::sqrt(2.0 * near * data.loose) + 2.0 * data.loose);
  Nearest found;
  if (on_face) {
    found.point = best.point;
    const double side = gp_Vec(best.point, p).Dot(data.face_normal(best));
    found.distance = side < 0.0 ? -best.distance : best.distance;
    return found;
  }
  std::vector<gp_Vec> normals;
  gp_Vec normal;
  bool open = false;
  if (corner >= 0) {
    found.point = apex;
  } else {
    const FaceEdge& on = data.edges[edge];
    found.point = on.curve->Value(at);
    open = on.open();
    if (found.point.Distance(on.curve->Value(on.first)) <= 1e-7) {
      corner = on.corners[0];
    } else if (found.point.Distance(on.curve->Value(on.last)) <= 1e-7) {
      corner = on.corners[1];
    }
    if (corner < 0 || data.corners[static_cast<std::size_t>(corner)].normals.empty()) {
      corner = -1;
      normal = data.edge_normal(on, at, normals);
    }
  }
  if (corner >= 0) {
    const Corner& c = data.corners[static_cast<std::size_t>(corner)];
    normal = c.normal;
    normals = c.normals;
    open = c.open;
  }
  const gp_Vec way(found.point, p);
  const double distance = way.Magnitude();
  found.distance = way.Dot(normal) < 0.0 ? -distance : distance;
  found.past = open && distance > kSquareLength &&
               std::none_of(normals.begin(), normals.end(), [&way](const gp_Vec& n) { return square_to(way, n); });
  return found;
}

} // namespace mitcad::geometry::detail
