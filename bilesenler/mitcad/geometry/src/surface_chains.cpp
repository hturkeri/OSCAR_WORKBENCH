// SPDX-License-Identifier: MIT
#include "surface_chains.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <optional>
#include <stdexcept>
#include <utility>

#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepLib.hxx>
#include <BRepTools_WireExplorer.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Geom2d_Curve.hxx>
#include <GeomAbs_Shape.hxx>
#include <NCollection_Array1.hxx>
#include <Precision.hxx>
#include <TopAbs_Orientation.hxx>
#include <TopExp.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt2d.hxx>

#include "sheet_edges.hpp"
#include "util.hpp"

namespace mitcad::geometry::detail {
namespace {

// Gauss points and weights on [0, 1].
constexpr std::array<std::array<double, 2>, 4> kGauss{{{0.069431844202973714, 0.17392742256872693},
                                                        {0.33000947820757187, 0.32607257743127307},
                                                        {0.66999052179242813, 0.32607257743127307},
                                                        {0.93056815579702629, 0.17392742256872693}}};
constexpr int kLengthSteps = 64;

} // namespace

ArcLength::ArcLength(const std::function<double(double)>& speed, double first, double last)
    : m_first(first), m_last(last) {
  const double step = (last - first) / kLengthSteps;
  m_lengths.push_back(0.0);
  m_speeds.push_back(speed(first));
  for (int i = 0; i < kLengthSteps; ++i) {
    double sum = 0.0;
    for (const auto& [x, w] : kGauss) {
      sum += w * speed(first + step * (i + x));
    }
    m_lengths.push_back(m_lengths.back() + sum * std::abs(step));
    m_speeds.push_back(speed(first + step * (i + 1)));
  }
}

double ArcLength::parameter(double length) const {
  if (length <= 0.0) {
    return m_first;
  }
  if (length >= m_lengths.back()) {
    return m_last;
  }
  const auto after = std::upper_bound(m_lengths.begin(), m_lengths.end(), length);
  const std::size_t k = static_cast<std::size_t>(after - m_lengths.begin()) - 1;
  const double part = m_lengths[k + 1] - m_lengths[k];
  // The length over the step as a cubic with the speeds at its ends,
  // solved for the parameter: smooth along the curve.
  const double step = (m_last - m_first) / kLengthSteps;
  const double d0 = m_speeds[k] * std::abs(step);
  const double d1 = m_speeds[k + 1] * std::abs(step);
  const double wanted = length - m_lengths[k];
  double x = wanted / part;
  double low = 0.0;
  double high = 1.0;
  for (int i = 0; i < 40; ++i) {
    const double x2 = x * x;
    const double x3 = x2 * x;
    const double value = part * (3.0 * x2 - 2.0 * x3) + d0 * (x - 2.0 * x2 + x3) + d1 * (x3 - x2) - wanted;
    (value > 0.0 ? high : low) = x;
    const double slope = part * 6.0 * (x - x2) + d0 * (1.0 - 4.0 * x + 3.0 * x2) + d1 * (3.0 * x2 - 2.0 * x);
    double next = slope > 0.0 ? x - value / slope : 0.5 * (low + high);
    if (!(next >= low && next <= high)) {
      next = 0.5 * (low + high);
    }
    const bool done = std::abs(next - x) < 1.0e-14;
    x = next;
    if (done) {
      break;
    }
  }
  return m_first + step * (static_cast<double>(k) + x);
}

ChainCurve::ChainCurve(JoinedChain chain) : m_chain(std::move(chain)) {
  for (BRepTools_WireExplorer it(m_chain.wire); it.More(); it.Next()) {
    if (BRep_Tool::Degenerated(it.Current())) {
      continue;
    }
    Piece piece;
    piece.edge = it.Current();
    if (m_chain.body->edge_index(piece.edge) < 0) {
      // The wire has a copy of an edge that only touches the one before it:
      // the body's own is the one through its middle.
      const auto middle = [](const TopoDS_Edge& edge) {
        const BRepAdaptor_Curve curve(edge);
        return curve.Value(0.5 * (curve.FirstParameter() + curve.LastParameter()));
      };
      const gp_Pnt here = middle(piece.edge);
      for (const auto& [e, f] : m_chain.face_of) {
        if (middle(m_chain.body->edge(e)).Distance(here) < Precision::Confusion()) {
          piece.edge = TopoDS::Edge(m_chain.body->edge(e).Oriented(piece.edge.Orientation()));
          break;
        }
      }
    }
    piece.reversed = piece.edge.Orientation() == TopAbs_REVERSED;
    piece.curve = std::make_shared<BRepAdaptor_Curve>(piece.edge);
    const auto found = m_chain.face_of.find(m_chain.body->edge_index(piece.edge));
    if (found != m_chain.face_of.end() && found->second >= 0) {
      piece.face = m_chain.body->face(found->second);
      // As the edge lies in the face (a seam has two curves there).
      piece.on_face = std::make_shared<BRepAdaptor_Curve2d>(piece.edge, piece.face);
      piece.surface = std::make_shared<BRepAdaptor_Surface>(piece.face, false);
    }
    const auto speed = [&piece](double t) {
      gp_Pnt p;
      gp_Vec d;
      piece.curve->D1(t, p, d);
      return d.Magnitude();
    };
    const double a = piece.curve->FirstParameter();
    const double b = piece.curve->LastParameter();
    piece.lengths = piece.reversed ? ArcLength(speed, b, a) : ArcLength(speed, a, b);
    piece.start = m_length;
    m_length += piece.lengths.length();
    m_pieces.push_back(piece);
  }
  if (!(m_length > 0.0)) {
    throw std::invalid_argument("the chain has no length");
  }
  m_closed = BRep_Tool::IsClosed(m_chain.wire);
  for (std::size_t k = 1; k < m_pieces.size(); ++k) {
    m_joints.push_back(m_pieces[k].start / m_length);
  }
}

ChainPlace ChainCurve::place(double share) const {
  const double at = m_closed ? share - std::floor(share) : std::clamp(share, 0.0, 1.0);
  const double length = at * m_length;
  std::size_t k = m_pieces.size() - 1;
  while (k > 0 && m_pieces[k].start > length) {
    --k;
  }
  return {k, m_pieces[k].lengths.parameter(length - m_pieces[k].start)};
}

std::vector<double> ChainCurve::corners() const {
  const auto way = [](const Piece& piece, bool end) {
    gp_Pnt p;
    gp_Vec d;
    piece.curve->D1(end != piece.reversed ? piece.curve->LastParameter() : piece.curve->FirstParameter(), p, d);
    return piece.reversed ? d.Reversed() : d;
  };
  std::vector<double> found;
  const std::size_t n = m_pieces.size();
  for (std::size_t k = m_closed ? 0 : 1; k < n; ++k) {
    const gp_Vec a = way(m_pieces[(k + n - 1) % n], true);
    const gp_Vec b = way(m_pieces[k], false);
    if (a.Magnitude() > 0.0 && b.Magnitude() > 0.0 && a.Angle(b) > kCorner) {
      found.push_back(m_pieces[k].start / m_length);
    }
  }
  return found;
}

std::vector<double> ChainCurve::knots() const {
  std::vector<double> found;
  for (const Piece& piece : m_pieces) {
    const int n = piece.curve->NbIntervals(GeomAbs_C3);
    NCollection_Array1<double> at(1, n + 1);
    piece.curve->Intervals(at, GeomAbs_C3);
    for (int k = 2; k <= n; ++k) {
      double low = 0.0;
      double high = piece.lengths.length();
      for (int i = 0; i < 50; ++i) {
        const double mid = 0.5 * (low + high);
        ((piece.lengths.parameter(mid) < at(k)) == piece.reversed ? high : low) = mid;
      }
      found.push_back((piece.start + 0.5 * (low + high)) / m_length);
    }
  }
  return found;
}

std::vector<ChainCurve::RateJump> ChainCurve::rate_jumps(double size) const {
  std::vector<double> shares;
  for (const Piece& piece : m_pieces) {
    if (piece.face.IsNull()) {
      continue;
    }
    const auto on_edge = [&](double share) { return piece.on_face->Value(piece.lengths.parameter(share * piece.lengths.length())); };
    for (const bool along_u : {true, false}) {
      const BRepAdaptor_Surface& surface = *piece.surface;
      const int n = along_u ? surface.NbUIntervals(GeomAbs_C3) : surface.NbVIntervals(GeomAbs_C3);
      NCollection_Array1<double> knots(1, n + 1);
      along_u ? surface.UIntervals(knots, GeomAbs_C3) : surface.VIntervals(knots, GeomAbs_C3);
      if (n < 2) {
        continue;
      }
      constexpr int kSteps = 2000;
      const auto way = [&](double share) { return along_u ? on_edge(share).X() : on_edge(share).Y(); };
      double before = way(0.0);
      for (int i = 1; i <= kSteps; ++i) {
        const double after = way(static_cast<double>(i) / kSteps);
        for (int k = 2; k <= n; ++k) {
          const double knot = knots(k);
          if ((before < knot) == (after < knot)) {
            continue;
          }
          double low = static_cast<double>(i - 1) / kSteps;
          double high = static_cast<double>(i) / kSteps;
          for (int step = 0; step < 50; ++step) {
            const double mid = 0.5 * (low + high);
            ((way(mid) < knot) == (before < knot) ? low : high) = mid;
          }
          shares.push_back((piece.start + 0.5 * (low + high) * piece.lengths.length()) / m_length);
        }
        before = after;
      }
    }
  }
  shares.insert(shares.end(), m_joints.begin(), m_joints.end());
  if (m_closed) {
    shares.push_back(0.0);
  }
  std::sort(shares.begin(), shares.end());
  // At a corner each side is compared with its own edge.
  const std::vector<double> turns = corners();
  constexpr double kBeside = 1.0e-7;
  std::vector<RateJump> found;
  for (const double share : shares) {
    if ((!m_closed && (share < 2.0 * kBeside || share > 1.0 - 2.0 * kBeside)) ||
        (!found.empty() && share - found.back().share < 2.0 * kBeside) ||
        std::any_of(turns.begin(), turns.end(), [&](double at) { return std::abs(at - share) < 2.0 * kBeside; })) {
      continue;
    }
    const ChainStation before = station(place(share - kBeside), 3);
    const ChainStation after = station(place(share + kBeside), 3);
    const double one = before.face.rate(before.out);
    const double other =
        (before.face.normal().Dot(after.face.normal()) < 0.0 ? -1.0 : 1.0) * after.face.rate(after.out);
    if (std::abs(other - one) > 0.3 * rate_allowed(one, other, size)) {
      found.push_back({share, other - one, before.face.normal()});
    }
  }
  return found;
}

gp_Pnt ChainCurve::point(const ChainPlace& place) const { return m_pieces[place.piece].curve->Value(place.at); }

ChainStation ChainCurve::station(const ChainPlace& place, int order) const {
  const Piece& piece = m_pieces[place.piece];
  if (piece.face.IsNull()) {
    throw std::invalid_argument("a chain's edge has no face beside it");
  }
  ChainStation station;
  station.point = piece.curve->Value(place.at);
  station.out = gp_Vec(across_edge(piece.edge, piece.face, place.at));
  gp_Pnt2d uv = piece.on_face->Value(place.at);
  const SurfacePoint plain(*piece.surface, uv.X(), uv.Y(), 1);
  if (!plain.regular()) {
    throw std::runtime_error("a face has no normal at a chain's edge");
  }
  // Just inside the face, so that where the edge runs along a knot of the
  // surface the face's own side of it is read.
  const gp_Vec2d inward = plain.parameters(station.out * (-1.0e-9 * m_length));
  uv.Translate(inward);
  station.face = SurfacePoint(*piece.surface, uv.X(), uv.Y(), order);
  if (!station.face.regular()) {
    throw std::runtime_error("a face has no normal at a chain's edge");
  }
  return station;
}

ChainPlace ChainCurve::nearest(const gp_Pnt& point, const ChainPlace& guess) const {
  const auto refined = [&](std::size_t k, double t) {
    const Piece& piece = m_pieces[k];
    const double a = piece.curve->FirstParameter();
    const double b = piece.curve->LastParameter();
    for (int i = 0; i < 30; ++i) {
      gp_Pnt p;
      gp_Vec d1, d2;
      piece.curve->D2(t, p, d1, d2);
      const gp_Vec off(point, p);
      const double slope = off.Dot(d1);
      double bend = d1.SquareMagnitude() + off.Dot(d2);
      if (!(bend > 0.1 * d1.SquareMagnitude())) {
        bend = d1.SquareMagnitude();
      }
      if (!(bend > 0.0)) {
        break;
      }
      const double next = std::clamp(t - slope / bend, a, b);
      const bool done = std::abs(next - t) <= 1.0e-13 * (b - a);
      t = next;
      if (done) {
        break;
      }
    }
    return ChainPlace{k, t};
  };
  ChainPlace best = refined(guess.piece, guess.at);
  double distance = this->point(best).Distance(point);
  // Past an edge's end the next edge may be nearer (the other end of the
  // same one, of a loop of one edge).
  const std::size_t n = m_pieces.size();
  std::vector<std::size_t> beside;
  if (m_closed || guess.piece + 1 < n) {
    beside.push_back((guess.piece + 1) % n);
  }
  if (m_closed || guess.piece > 0) {
    beside.push_back((guess.piece + n - 1) % n);
  }
  for (const std::size_t k : beside) {
    const Piece& piece = m_pieces[k];
    const double a = piece.curve->FirstParameter();
    const double b = piece.curve->LastParameter();
    const bool from_first = piece.curve->Value(a).Distance(point) < piece.curve->Value(b).Distance(point);
    const ChainPlace other = refined(k, from_first ? a : b);
    const double there = this->point(other).Distance(point);
    if (there < distance - 1.0e-9) {
      best = other;
      distance = there;
    }
  }
  return best;
}

void BorderMiss::include(const BorderMiss& other) {
  gap = std::max(gap, other.gap);
  angle = std::max(angle, other.angle);
  curvature = std::max(curvature, other.curvature);
  rate = std::max(rate, other.rate);
  if (other.share > share) {
    share = other.share;
    at = other.at;
    worst = other.worst;
  }
}

std::string short_number(double value) {
  char text[32];
  std::snprintf(text, sizeof text, "%.4g", value);
  return text;
}

std::string BorderMiss::text(Continuity continuity) const {
  std::string text = "worst gap " + short_number(gap) + " mm";
  if (continuity >= Continuity::G1) {
    text += ", angle " + short_number(angle * 180.0 / 3.14159265358979323846) + " degrees";
  }
  if (continuity >= Continuity::G2) {
    text += ", curvature difference " + short_number(curvature) + " 1/mm";
  }
  if (continuity >= Continuity::G3) {
    text += ", curvature rate difference " + short_number(rate) + " 1/mm^2";
  }
  return text;
}

BorderMiss border_miss(const SurfacePoint& face, const ChainStation& border, Continuity continuity, double size,
                       const std::array<double, 2>* rates) {
  BorderMiss miss;
  miss.at = border.point;
  const auto weigh = [&miss](double value, double allowed, const char* name) {
    const double share = std::isfinite(value) ? value / allowed : 1.0e9;
    if (miss.worst.empty() || share > miss.share) {
      miss.share = share;
      miss.worst = name;
    }
  };
  miss.gap = face.point().Distance(border.point);
  weigh(miss.gap, kBorderGap, "gap");
  if (continuity == Continuity::G0) {
    return miss;
  }
  if (!face.regular()) {
    weigh(1.0e9, 1.0, "angle");
    return miss;
  }
  const double turn = face.normal().Dot(border.face.normal()) < 0.0 ? -1.0 : 1.0;
  miss.angle = std::atan2(face.normal().Crossed(border.face.normal()).Magnitude(),
                          std::abs(face.normal().Dot(border.face.normal())));
  weigh(miss.angle, kBorderAngle, "angle");
  if (continuity == Continuity::G1) {
    return miss;
  }
  const double ours = turn * face.curvature(border.out, border.out);
  const double theirs = border.face.curvature(border.out, border.out);
  miss.curvature = std::abs(ours - theirs);
  weigh(miss.curvature, std::max(0.01 * std::max(std::abs(ours), std::abs(theirs)), 1.0e-4 / size), "curvature");
  if (continuity == Continuity::G2) {
    return miss;
  }
  const double our_rate = turn * face.rate(border.out);
  double their_rate = border.face.rate(border.out);
  if (rates != nullptr) {
    their_rate = std::clamp(our_rate, (*rates)[0], (*rates)[1]);
  }
  miss.rate = std::abs(our_rate - their_rate);
  weigh(miss.rate, rate_allowed(our_rate, their_rate, size), "rate");
  return miss;
}

TopoDS_Face retrimmed(const TopoDS_Face& face, const occ::handle<Geom_Surface>& surface, const char* what) {
  const TopoDS_Face source = TopoDS::Face(face.Oriented(TopAbs_FORWARD));
  BRep_Builder builder;
  TopoDS_Face result;
  builder.MakeFace(result, surface, Precision::Confusion());
  std::vector<std::pair<TopoDS_Vertex, TopoDS_Vertex>> vertices;
  std::vector<std::pair<TopoDS_Edge, TopoDS_Edge>> edges;
  // The new vertex of an edge's end: where the edge's curve ends on the
  // surface; its tolerance covers every edge's end there.
  const auto vertex_for = [&](const TopoDS_Vertex& old, const gp_Pnt& at) {
    for (const auto& [from, to] : vertices) {
      if (from.IsSame(old)) {
        const double off = BRep_Tool::Pnt(to).Distance(at);
        builder.UpdateVertex(to, std::max(BRep_Tool::Tolerance(to), off + Precision::Confusion()));
        return to;
      }
    }
    TopoDS_Vertex made;
    builder.MakeVertex(made, at, Precision::Confusion());
    vertices.emplace_back(old, made);
    return made;
  };
  const auto edge_for = [&](const TopoDS_Edge& used) {
    for (const auto& [from, to] : edges) {
      if (from.IsSame(used)) {
        return to;
      }
    }
    const TopoDS_Edge old = TopoDS::Edge(used.Oriented(TopAbs_FORWARD));
    double first = 0.0;
    double last = 0.0;
    const occ::handle<Geom2d_Curve> on = BRep_Tool::CurveOnSurface(old, source, first, last);
    if (on.IsNull()) {
      throw std::runtime_error(std::string(what) + ": an edge has no curve on its face");
    }
    TopoDS_Edge made;
    builder.MakeEdge(made);
    const auto copy = [](const occ::handle<Geom2d_Curve>& curve) {
      return occ::down_cast<Geom2d_Curve>(curve->Copy());
    };
    if (BRep_Tool::IsClosed(old, source)) {
      double f2 = 0.0;
      double l2 = 0.0;
      const occ::handle<Geom2d_Curve> other =
          BRep_Tool::CurveOnSurface(TopoDS::Edge(old.Reversed()), source, f2, l2);
      builder.UpdateEdge(made, copy(on), copy(other), result, Precision::Confusion());
    } else {
      builder.UpdateEdge(made, copy(on), result, Precision::Confusion());
    }
    builder.Range(made, first, last);
    const gp_Pnt2d a = on->Value(first);
    const gp_Pnt2d b = on->Value(last);
    TopoDS_Vertex start;
    TopoDS_Vertex end;
    TopExp::Vertices(old, start, end);
    if (!start.IsNull()) {
      builder.Add(made, vertex_for(start, surface->Value(a.X(), a.Y())).Oriented(TopAbs_FORWARD));
    }
    if (!end.IsNull()) {
      builder.Add(made, vertex_for(end, surface->Value(b.X(), b.Y())).Oriented(TopAbs_REVERSED));
    }
    if (BRep_Tool::Degenerated(old)) {
      builder.Degenerated(made, true);
    } else if (!BRepLib::BuildCurve3d(made, 1.0e-7, GeomAbs_C1, 14, 2000)) {
      throw std::runtime_error(std::string(what) + ": an edge could not be drawn on the new surface");
    }
    edges.emplace_back(old, made);
    return made;
  };
  for (TopoDS_Iterator w(source); w.More(); w.Next()) {
    if (w.Value().ShapeType() != TopAbs_WIRE) {
      continue;
    }
    TopoDS_Wire wire;
    builder.MakeWire(wire);
    const TopoDS_Shape old = w.Value().Oriented(TopAbs_FORWARD);
    for (TopoDS_Iterator e(old); e.More(); e.Next()) {
      const TopoDS_Edge used = TopoDS::Edge(e.Value());
      builder.Add(wire, edge_for(used).Oriented(used.Orientation()));
    }
    wire.Closed(old.Closed());
    builder.Add(result, wire.Oriented(w.Value().Orientation()));
  }
  for (const auto& [old, made] : edges) {
    if (BRep_Tool::Degenerated(made)) {
      continue;
    }
    BRepLib::SameParameter(made, Precision::Confusion(), true);
    if (const std::optional<double> gap = curve_on_surface_gap(made, result); gap && *gap > BRep_Tool::Tolerance(made)) {
      builder.UpdateEdge(made, *gap + Precision::Confusion());
    }
  }
  BRepLib::UpdateTolerances(result);
  if (!BRepCheck_Analyzer(result, true, false, true).IsValid()) {
    throw std::invalid_argument(placed_error(std::string(what) + ": the face's edges cross each other on its new surface",
                                             std::string(what) + ": the trimmed face is not valid on its new surface"));
  }
  result.Orientation(face.Orientation());
  return result;
}

} // namespace mitcad::geometry::detail
