// SPDX-License-Identifier: MIT
#include "edge_side.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <limits>
#include <stdexcept>
#include <utility>

#include <BRepBndLib.hxx>
#include <BRepTools.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <ShapeAnalysis_Surface.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt2d.hxx>

#include "face_select.hpp"
#include "mitcad/geometry/user_error.hpp"

namespace mitcad::geometry::detail {
namespace {

// v = a x + b y + a part square to both: (a, b).
std::pair<double, double> in_plane(const gp_Vec& v, const gp_Vec& x, const gp_Vec& y) {
  const double e = x.Dot(x);
  const double f = x.Dot(y);
  const double g = y.Dot(y);
  const double det = e * g - f * f;
  if (!(std::abs(det) > 1.0e-24 * std::max(1.0, e * g))) {
    return {0.0, 0.0};
  }
  const double r = v.Dot(x);
  const double s = v.Dot(y);
  return {(r * g - s * f) / det, (s * e - r * f) / det};
}

// The middle of an edge, for an error's detail.
std::string middle_text(const TopoDS_Edge& edge) {
  const BRepAdaptor_Curve curve(edge);
  const gp_Pnt p = curve.Value(0.5 * (curve.FirstParameter() + curve.LastParameter()));
  char text[128];
  std::snprintf(text, sizeof text, "(%.6g, %.6g, %.6g)", p.X(), p.Y(), p.Z());
  return text;
}

} // namespace

std::map<int, int> faces_beside(const Shape& body, const std::vector<int>& edges, const std::string& face_name,
                                bool needed, const char* what) {
  int face = -1;
  if (!face_name.empty()) {
    const std::vector<int> found = resolve_faces(body, {face_name}, "face");
    if (found.size() != 1) {
      throw std::invalid_argument(face_error(face_name, std::string(what) + ": the face is not one face",
                                             std::string(what) + ": face " + face_name + " is not one face"));
    }
    face = found.front();
  }
  std::map<int, int> beside_edges;
  const EdgeFaces edge_faces(body);
  for (const int e : edges) {
    const std::vector<int> beside = edge_faces.at(e);
    int f = -1;
    if (face >= 0) {
      if (std::find(beside.begin(), beside.end(), face) == beside.end()) {
        const std::string edge_name = body.edge_name(e);
        // A free edge has no name of its own.
        std::vector<ErrorPlace> places{face_place(face_name)};
        if (!edge_name.empty()) {
          places.push_back(edge_place(edge_name));
        }
        throw std::invalid_argument(placed_error(
            std::string(what) + ": the face is not beside an edge of the chain",
            std::string(what) + ": face " + face_name + " is not beside " +
                (edge_name.empty() ? "the free edge near " + middle_text(body.edge(e)) : "edge " + edge_name),
            places));
      }
      f = face;
    } else if (beside.size() == 1) {
      f = beside.front();
    } else if (needed) {
      const std::string why = " lies between two faces; name the face beside the chain";
      throw std::invalid_argument(edge_error(body.edge_name(e), std::string(what) + ": an edge" + why,
                                             std::string(what) + ": edge " + body.edge_name(e) + why));
    }
    beside_edges[e] = f;
  }
  return beside_edges;
}

EdgeSide EdgeSide::of_plane(const gp_Pln& plane) {
  EdgeSide side;
  side.m_on_plane = true;
  side.m_plane = plane;
  return side;
}

void EdgeSide::add(const TopoDS_Edge& edge, const TopoDS_Face& face) {
  Piece piece;
  TopoDS_Edge on_face;
  for (TopExp_Explorer it(face, TopAbs_EDGE); it.More(); it.Next()) {
    if (it.Current().IsSame(edge)) {
      on_face = TopoDS::Edge(it.Current());
      break;
    }
  }
  if (on_face.IsNull()) {
    throw std::invalid_argument("an edge of the chain is not an edge of the face beside it");
  }
  piece.edge_reversed = on_face.Orientation() == TopAbs_REVERSED;
  piece.face_reversed = face.Orientation() == TopAbs_REVERSED;
  piece.curve.Initialize(on_face);
  piece.surface.Initialize(face, false);
  double first = 0.0;
  double last = 0.0;
  piece.pcurve = BRep_Tool::CurveOnSurface(on_face, face, first, last);
  if (piece.pcurve.IsNull()) {
    throw std::runtime_error("an edge has no curve on its face");
  }
  const double a = piece.curve.FirstParameter();
  const double b = piece.curve.LastParameter();
  const int count = std::clamp(8 * piece.curve.NbIntervals(GeomAbs_C2), 32, 512);
  for (int i = 0; i <= count; ++i) {
    const double t = a + (b - a) * i / count;
    piece.samples.emplace_back(t, piece.curve.Value(t));
  }
  piece.closed = piece.samples.front().second.Distance(piece.samples.back().second) <= 1.0e-6;
  m_pieces.push_back(std::move(piece));
}

std::pair<double, double> EdgeSide::nearest(const Piece& piece, const gp_Pnt& p) {
  std::size_t best = 0;
  double least = std::numeric_limits<double>::max();
  for (std::size_t i = 0; i < piece.samples.size(); ++i) {
    const double d = piece.samples[i].second.SquareDistance(p);
    if (d < least) {
      least = d;
      best = i;
    }
  }
  const std::size_t last = piece.samples.size() - 1;
  const std::pair<double, double> found = nearest_from(piece, p, best);
  if (!piece.closed || (best != 0 && best != last)) {
    return found;
  }
  // The seam of a closed edge is the first sample and the last: the nearest
  // point may lie to either side of it.
  const std::pair<double, double> other = nearest_from(piece, p, last - best);
  return other.second < found.second ? other : found;
}

std::pair<double, double> EdgeSide::nearest_from(const Piece& piece, const gp_Pnt& p, std::size_t sample) {
  // Newton between the neighbouring samples, halving where it leaves them.
  double low = piece.samples[sample == 0 ? 0 : sample - 1].first;
  double high = piece.samples[std::min(sample + 1, piece.samples.size() - 1)].first;
  double t = piece.samples[sample].first;
  const double close = 1.0e-15 * std::max({1.0, std::abs(low), std::abs(high)});
  for (int i = 0; i < 60; ++i) {
    gp_Pnt q;
    gp_Vec d1;
    gp_Vec d2;
    piece.curve.D2(t, q, d1, d2);
    const gp_Vec off(p, q);
    const double slope = off.Dot(d1); // of half the squared distance
    if (slope == 0.0) {
      break;
    }
    (slope > 0.0 ? high : low) = t;
    const double bend = d1.Dot(d1) + off.Dot(d2);
    double next = bend > 0.0 ? t - slope / bend : (low + high) / 2.0;
    if (!(next >= low && next <= high)) {
      next = (low + high) / 2.0;
    }
    const double step = std::abs(next - t);
    t = next;
    if (step <= close) {
      break;
    }
  }
  return {t, piece.curve.Value(t).Distance(p)};
}

EdgeSide::Local EdgeSide::local_at(const Piece& piece, double t) {
  Local local;
  gp_Vec d1;
  piece.curve.D1(t, local.point, d1);
  const gp_Pnt2d uv = piece.pcurve->Value(t);
  gp_Pnt on;
  piece.surface.D2(uv.X(), uv.Y(), on, local.su, local.sv, local.suu, local.svv, local.suv);
  gp_Vec normal = local.su.Crossed(local.sv);
  const double scale = local.su.Magnitude() * local.sv.Magnitude();
  if (!(normal.Magnitude() > 1.0e-9 * std::max(scale, 1.0e-300)) || !(scale > 0.0)) {
    throw std::invalid_argument("the face beside the chain has no normal at a point of the chain");
  }
  normal.Normalize();
  local.normal = piece.face_reversed ? -normal : normal;
  if (piece.edge_reversed) {
    d1.Reverse();
  }
  // The face lies to the left of its edges about its normal.
  gp_Vec out = d1.Crossed(local.normal);
  if (out.Magnitude() > 1.0e-12) {
    local.out = out.Normalized();
    local.has_out = true;
  }
  return local;
}

EdgeSide::Local EdgeSide::at(const gp_Pnt& p) const {
  if (m_on_plane) {
    Local local;
    const gp_Vec n(m_plane.Axis().Direction());
    const double off = gp_Vec(m_plane.Location(), p).Dot(n);
    local.point = p.Translated(n * -off);
    local.gap = std::abs(off);
    local.normal = n;
    local.su = gp_Vec(m_plane.XAxis().Direction());
    local.sv = gp_Vec(m_plane.YAxis().Direction());
    return local;
  }
  if (m_pieces.empty()) {
    throw std::runtime_error("a chain has no face beside it");
  }
  const Piece* best = nullptr;
  std::pair<double, double> found(0.0, std::numeric_limits<double>::max());
  for (const Piece& piece : m_pieces) {
    const std::pair<double, double> here = nearest(piece, p);
    if (best == nullptr || here.second < found.second) {
      best = &piece;
      found = here;
    }
  }
  Local local = local_at(*best, found.first);
  local.gap = found.second;
  return local;
}

std::vector<gp_Pnt> EdgeSide::along(std::size_t i, int count) const {
  std::vector<gp_Pnt> points;
  const BRepAdaptor_Curve& curve = m_pieces.at(i).curve;
  const double a = curve.FirstParameter();
  const double b = curve.LastParameter();
  for (int k = 0; k < count; ++k) {
    points.push_back(curve.Value(a + (b - a) * (k + 0.5) / count));
  }
  return points;
}

EdgeSide EdgeSide::beside(const occ::handle<Geom_BSplineCurve>& curve) const {
  if (m_on_plane || m_pieces.size() < 2) {
    return *this;
  }
  // The edges some inner point of which lies on the curve, and those some
  // inner point of the curve lies on (a piece of an edge).
  constexpr double kOn = 1.0e-4;
  std::vector<gp_Pnt> points;
  const int count = std::clamp(8 * curve->NbKnots(), 64, 1024);
  const double a = curve->FirstParameter();
  const double b = curve->LastParameter();
  for (int i = 0; i <= count; ++i) {
    points.push_back(curve->Value(a + (b - a) * i / count));
  }
  const auto on_curve = [&](const gp_Pnt& p) {
    double least = std::numeric_limits<double>::max();
    for (std::size_t i = 0; i + 1 < points.size(); ++i) {
      const gp_Vec chord(points[i], points[i + 1]);
      const double square = chord.SquareMagnitude();
      const double s =
          square > 0.0 ? std::clamp(gp_Vec(points[i], p).Dot(chord) / square, 0.0, 1.0) : 0.0;
      // A chord lies off its curve by up to an eighth of its length times
      // its turn: judged with the chord's own length as slack.
      least = std::min(least, points[i].Translated(chord * s).Distance(p) - 0.05 * std::sqrt(square));
    }
    return least <= kOn;
  };
  EdgeSide only;
  for (const Piece& piece : m_pieces) {
    const double t0 = piece.curve.FirstParameter();
    const double t1 = piece.curve.LastParameter();
    bool takes = on_curve(piece.curve.Value(0.5 * (t0 + t1))) && on_curve(piece.curve.Value(0.7 * t0 + 0.3 * t1));
    for (std::size_t i = 1; i + 1 < points.size() && !takes; i += 7) {
      const std::pair<double, double> near = nearest(piece, points[i]);
      const double margin = 1.0e-6 * (t1 - t0);
      takes = near.second <= kOn && near.first > t0 + margin && near.first < t1 - margin;
    }
    if (takes) {
      only.m_pieces.push_back(piece);
    }
  }
  return only.m_pieces.empty() ? *this : only;
}

double EdgeSide::bending(const Local& local, const gp_Vec& d) {
  const auto [a, b] = in_plane(d, local.su, local.sv);
  return a * a * local.suu.Dot(local.normal) + 2.0 * a * b * local.suv.Dot(local.normal) +
         b * b * local.svv.Dot(local.normal);
}

double BorderFit::max_gap() { return 1.0e-3; }
double BorderFit::max_angle() { return 0.05 * 3.14159265358979323846 / 180.0; }

void BorderFit::add(const EdgeSide::Local& face, const gp_Pnt& p, const gp_Vec& su, const gp_Vec& sv,
                    const gp_Vec& suu, const gp_Vec& suv, const gp_Vec& svv, double size) {
  const double off = face.point.Distance(p);
  if (off > gap) {
    gap = off;
    gap_at = p;
  }
  gp_Vec normal = su.Crossed(sv);
  if (!(normal.Magnitude() > 1.0e-9 * su.Magnitude() * sv.Magnitude())) {
    angle = 3.14159265358979323846;
    angle_at = p;
    return;
  }
  normal.Normalize();
  if (normal.Dot(face.normal) < 0.0) {
    normal.Reverse();
  }
  const double turn = std::atan2(normal.Crossed(face.normal).Magnitude(), normal.Dot(face.normal));
  if (turn > angle) {
    angle = turn;
    angle_at = p;
  }
  if (!face.has_out) {
    return;
  }
  // The normal curvatures across the chain, both about the same side.
  EdgeSide::Local made;
  made.normal = normal;
  made.su = su;
  made.sv = sv;
  made.suu = suu;
  made.suv = suv;
  made.svv = svv;
  gp_Vec across = face.out - normal * face.out.Dot(normal);
  if (!(across.Magnitude() > 1.0e-9)) {
    return;
  }
  across.Normalize();
  const double here = EdgeSide::bending(made, across);
  const double there = EdgeSide::bending(face, face.out);
  const double allowed = std::max(0.01 * std::max(std::abs(here), std::abs(there)), 1.0e-4 / size);
  const double ratio = std::abs(here - there) / allowed;
  if (ratio > bend) {
    bend = ratio;
    bend_at = p;
    bend_made = here;
    bend_face = there;
  }
}

bool BorderFit::good(bool curved) const {
  return gap <= max_gap() && angle <= max_angle() && (!curved || bend <= 1.0);
}

gp_Pnt BorderFit::worst_at(bool curved) const {
  if (gap > max_gap()) {
    return gap_at;
  }
  return angle > max_angle() || !curved ? angle_at : bend_at;
}

std::string BorderFit::words(bool curved) const {
  char text[256];
  const gp_Pnt at = worst_at(curved);
  if (gap > max_gap()) {
    std::snprintf(text, sizeof text, "it lies %.3g mm off the edge at (%g, %g, %g)", gap, at.X(), at.Y(), at.Z());
  } else if (angle > max_angle() || !curved) {
    std::snprintf(text, sizeof text, "the normals differ by %.3g degrees at (%g, %g, %g)",
                  angle * 180.0 / 3.14159265358979323846, at.X(), at.Y(), at.Z());
  } else {
    std::snprintf(text, sizeof text, "the curvature across the edge is %.4g instead of %.4g per mm at (%g, %g, %g)",
                  bend_made, bend_face, at.X(), at.Y(), at.Z());
  }
  return text;
}

double size_of(const TopoDS_Shape& shape) {
  Bnd_Box box;
  BRepBndLib::Add(shape, box);
  return box.IsVoid() ? 1.0 : std::max(1.0e-3, std::sqrt(box.SquareExtent()));
}

BorderFit measure_border(const TopoDS_Shape& made, const EdgeSide& side) {
  struct Made {
    occ::handle<Geom_Surface> surface;
    occ::handle<ShapeAnalysis_Surface> analysis;
    Bnd_Box box;
  };
  std::vector<Made> faces;
  for (TopExp_Explorer it(made, TopAbs_FACE); it.More(); it.Next()) {
    Made face;
    face.surface = BRep_Tool::Surface(TopoDS::Face(it.Current()));
    face.analysis = new ShapeAnalysis_Surface(face.surface);
    BRepBndLib::Add(it.Current(), face.box);
    face.box.Enlarge(1.0e-2);
    faces.push_back(face);
  }
  const double size = size_of(made);
  BorderFit fit;
  constexpr int kStations = 40;
  for (std::size_t i = 0; i < side.size(); ++i) {
    for (const gp_Pnt& p : side.along(i, kStations)) {
      const Made* best = nullptr;
      gp_Pnt2d uv;
      double least = std::numeric_limits<double>::max();
      for (const Made& face : faces) {
        if (face.box.IsOut(p)) {
          continue;
        }
        const gp_Pnt2d found = face.analysis->ValueOfUV(p, 1.0e-7);
        const double d = face.surface->Value(found.X(), found.Y()).Distance(p);
        if (d < least) {
          least = d;
          best = &face;
          uv = found;
        }
      }
      if (best == nullptr) {
        fit.gap = std::max(fit.gap, 1.0e-2);
        fit.gap_at = p;
        continue;
      }
      gp_Pnt q;
      gp_Vec su, sv, suu, svv, suv;
      best->surface->D2(uv.X(), uv.Y(), q, su, sv, suu, svv, suv);
      fit.add(side.at(p), q, su, sv, suu, suv, svv, size);
    }
  }
  return fit;
}

} // namespace mitcad::geometry::detail
