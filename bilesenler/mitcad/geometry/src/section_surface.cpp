// SPDX-License-Identifier: MIT
#include "mitcad/geometry/section_surface.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <map>
#include <memory>
#include <stdexcept>
#include <utility>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Curve2d.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepTools_WireExplorer.hxx>
#include <BRep_Tool.hxx>
#include <NCollection_Array1.hxx>
#include <Precision.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Pnt.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>

#include "sheet_edges.hpp"
#include "spine.hpp"
#include "surface_chains.hpp"
#include "surface_fit.hpp"
#include "util.hpp"

namespace mitcad::geometry {
namespace {

constexpr const char* kWhat = "section surface";
constexpr double kPi = 3.14159265358979323846;
// A guide may end this far (mm) before a section's plane.
constexpr double kShort = 1.0e-4;
// Turns of a chain (radians) that are corners.
constexpr double kSpineCorner = 1.0e-5;
constexpr double kGuideCorner = 1.0e-4;
constexpr int kStations = 400;
// The widest arc: half its angle.
constexpr double kWidestHalf = 175.0 * kPi / 180.0;

std::string number(double value) {
  char text[32];
  std::snprintf(text, sizeof text, "%.5g", value);
  return text;
}

[[noreturn]] void refuse(const std::string& message, const std::string& detail, const std::vector<gp_Pnt>& at) {
  std::vector<ErrorPlace> places;
  for (const gp_Pnt& point : at) {
    places.push_back(point_place(point));
  }
  const std::string text = std::string(kWhat) + ": " + message;
  throw std::invalid_argument(placed_error(text, text + (detail.empty() ? "" : "; " + detail), places));
}

// A chain of curves, by the number of its piece and the share of that
// piece's parameters: 0 to the number of pieces, as the chain runs.
class Track {
public:
  Track(const BoundaryCurve& input, bool with_faces) {
    if (input.kind == BoundaryCurve::Kind::Edges) {
      m_chain = detail::joined_chain(input.edges, with_faces, kWhat);
    } else if (input.kind == BoundaryCurve::Kind::Curves && !with_faces) {
      m_chain.wire = detail::path_wire(input.curves);
    } else if (with_faces) {
      throw std::invalid_argument(
          "section surface: cubic sections leave faces: choose edges of a body as their start and end");
    } else {
      throw std::invalid_argument("section surface: the spine and the guides are curves or edges");
    }
    for (BRepTools_WireExplorer it(m_chain.wire); it.More(); it.Next()) {
      if (BRep_Tool::Degenerated(it.Current())) {
        continue;
      }
      Piece piece;
      TopoDS_Edge edge = it.Current();
      if (with_faces && m_chain.body->edge_index(edge) < 0) {
        edge = own_edge(edge);
      }
      piece.curve = std::make_shared<BRepAdaptor_Curve>(edge);
      const bool reversed = edge.Orientation() == TopAbs_REVERSED;
      piece.first = reversed ? piece.curve->LastParameter() : piece.curve->FirstParameter();
      piece.last = reversed ? piece.curve->FirstParameter() : piece.curve->LastParameter();
      if (with_faces) {
        const TopoDS_Face face = m_chain.body->face(m_chain.face_of.at(m_chain.body->edge_index(edge)));
        piece.on_face = std::make_shared<BRepAdaptor_Curve2d>(edge, face);
        piece.surface = std::make_shared<BRepAdaptor_Surface>(face, false);
        const double middle = 0.5 * (piece.first + piece.last);
        gp_Pnt p;
        gp_Vec d;
        piece.curve->D1(middle, p, d);
        piece.side = normal(piece, middle).Crossed(d).Dot(gp_Vec(detail::across_edge(edge, face, middle))) < 0.0
                         ? -1.0
                         : 1.0;
      }
      m_pieces.push_back(std::move(piece));
      const Piece& made = m_pieces.back();
      m_lengths.emplace_back(
          [&made](double t) {
            gp_Pnt p;
            gp_Vec d;
            made.curve->D1(t, p, d);
            return d.Magnitude();
          },
          made.first, made.last);
      m_length += m_lengths.back().length();
    }
    if (!(m_length > Precision::Confusion())) {
      throw std::invalid_argument("section surface: a chain of curves has no length");
    }
    m_closed = point(0.0).Distance(end_point()) <= 1.0e-6 * std::max(1.0, m_length);
  }

  int count() const { return static_cast<int>(m_pieces.size()); }
  bool closed() const { return m_closed; }
  double length() const { return m_length; }
  double length_of(int k) const { return m_lengths[static_cast<std::size_t>(k)].length(); }

  gp_Pnt point(double x) const { return at(x).point; }

  struct Place {
    gp_Pnt point;
    gp_Vec d1; // along the chain, by the share
    gp_Vec d2;
  };
  // Past the ends of an open chain: its ends.
  Place at(double x) const {
    const auto [piece, t] = found(x);
    Place place;
    piece->curve->D2(t, place.point, place.d1, place.d2);
    const double range = piece->last - piece->first;
    place.d1 *= range;
    place.d2 *= range * range;
    return place;
  }

  // The place at a length along piece k.
  double share(int k, double length) const {
    const Piece& piece = m_pieces[static_cast<std::size_t>(k)];
    return k + (m_lengths[static_cast<std::size_t>(k)].parameter(length) - piece.first) / (piece.last - piece.first);
  }

  // The face beside the chain: its normal and the direction (both unit)
  // that continues it across the chain.
  std::pair<gp_Vec, gp_Vec> beside(double x) const {
    const auto [piece, t] = found(x);
    gp_Pnt p;
    gp_Vec d;
    piece->curve->D1(t, p, d);
    const gp_Vec n = normal(*piece, t);
    gp_Vec out = n.Crossed(d) * piece->side;
    if (out.Magnitude() < Precision::Confusion() * d.Magnitude() || !(d.Magnitude() > 0.0)) {
      throw std::runtime_error("section surface: a guide has no direction on its face");
    }
    return {n, out.Normalized()};
  }

  // The places inside the chain (and where a closed one starts) where it
  // is less than twice differentiable, with its turn there (radians) and
  // how far its curvature jumps (per mm).
  struct Joint {
    double at = 0.0;
    double turn = 0.0;
    double jump = 0.0;
  };
  std::vector<Joint> joints() const {
    std::vector<double> places;
    for (int k = 0; k < count(); ++k) {
      if (k > 0 || m_closed) {
        places.push_back(k);
      }
      const Piece& piece = m_pieces[static_cast<std::size_t>(k)];
      const int n = piece.curve->NbIntervals(GeomAbs_C3);
      NCollection_Array1<double> breaks(1, n + 1);
      piece.curve->Intervals(breaks, GeomAbs_C3);
      for (int i = 2; i <= n; ++i) {
        places.push_back(k + (breaks(i) - piece.first) / (piece.last - piece.first));
      }
    }
    std::vector<Joint> result;
    for (const double x : places) {
      constexpr double kBeside = 1.0e-9;
      const Place before = at(x - kBeside < 0.0 ? x - kBeside + count() : x - kBeside);
      const Place after = at(x + kBeside);
      Joint joint;
      joint.at = x;
      if (before.d1.Magnitude() > 0.0 && after.d1.Magnitude() > 0.0) {
        joint.turn = before.d1.Angle(after.d1);
      }
      joint.jump = (bend(before) - bend(after)).Magnitude();
      result.push_back(joint);
    }
    std::sort(result.begin(), result.end(), [](const Joint& a, const Joint& b) { return a.at < b.at; });
    return result;
  }

  static gp_Vec bend(const Place& place) {
    const double speed = place.d1.SquareMagnitude();
    return speed > 0.0 ? (place.d2 - place.d1 * (place.d2.Dot(place.d1) / speed)) / speed : gp_Vec();
  }

private:
  struct Piece {
    std::shared_ptr<BRepAdaptor_Curve> curve;
    std::shared_ptr<BRepAdaptor_Curve2d> on_face;
    std::shared_ptr<BRepAdaptor_Surface> surface;
    double first = 0.0; // as the chain runs
    double last = 0.0;
    double side = 1.0;
  };

  std::pair<const Piece*, double> found(double x) const {
    const double n = count();
    if (m_closed) {
      x -= n * std::floor(x / n);
    }
    x = std::clamp(x, 0.0, n);
    const std::size_t k = std::min(static_cast<std::size_t>(x), m_pieces.size() - 1);
    const Piece& piece = m_pieces[k];
    return {&piece, piece.first + (piece.last - piece.first) * (x - static_cast<double>(k))};
  }

  gp_Pnt end_point() const { return m_pieces.back().curve->Value(m_pieces.back().last); }

  static gp_Vec normal(const Piece& piece, double t) {
    const gp_Pnt2d uv = piece.on_face->Value(t);
    gp_Pnt p;
    gp_Vec du, dv;
    piece.surface->D1(uv.X(), uv.Y(), p, du, dv);
    gp_Vec n = du.Crossed(dv);
    if (n.Magnitude() < 1.0e-14 * (1.0 + du.SquareMagnitude() + dv.SquareMagnitude())) {
      throw std::runtime_error("section surface: the face beside a guide has no normal there");
    }
    return n.Normalized();
  }

  // The body's own edge where the wire has a copy of it.
  TopoDS_Edge own_edge(const TopoDS_Edge& copy) const {
    const auto middle = [](const TopoDS_Edge& edge) {
      const BRepAdaptor_Curve curve(edge);
      return curve.Value(0.5 * (curve.FirstParameter() + curve.LastParameter()));
    };
    for (const auto& [e, f] : m_chain.face_of) {
      if (middle(m_chain.body->edge(e)).Distance(middle(copy)) < Precision::Confusion()) {
        return TopoDS::Edge(m_chain.body->edge(e).Oriented(copy.Orientation()));
      }
    }
    throw std::runtime_error("section surface: an edge of a guide was not found in its body");
  }

  detail::JoinedChain m_chain;
  std::vector<Piece> m_pieces;
  std::vector<detail::ArcLength> m_lengths;
  double m_length = 0.0;
  bool m_closed = false;
};

// The spine by its length: the plane of the section there.
class SpinePlanes {
public:
  explicit SpinePlanes(const BoundaryCurve& spine) : m_track(spine, false) {
    double at = 0.0;
    for (int k = 0; k < m_track.count(); ++k) {
      m_starts.push_back(at);
      at += m_track.length_of(k);
    }
    for (const Track::Joint& joint : m_track.joints()) {
      if (joint.turn > kSpineCorner && joint.at > 0.0) {
        refuse("the spine has a corner; its curves must run smoothly into each other",
               "a turn of " + number(joint.turn * 180.0 / kPi) + " degrees", {m_track.point(joint.at)});
      }
    }
  }

  const Track& track() const { return m_track; }
  double length() const { return m_track.length(); }

  struct Plane {
    gp_Pnt at;
    gp_Vec along; // unit
    double off(const gp_Pnt& p) const { return gp_Vec(at, p).Dot(along); }
  };
  Plane plane(double s) const {
    std::size_t k = m_starts.size() - 1;
    while (k > 0 && m_starts[k] > s) {
      --k;
    }
    const Track::Place place = m_track.at(m_track.share(static_cast<int>(k), s - m_starts[k]));
    if (!(place.d1.Magnitude() > 0.0)) {
      throw std::runtime_error("section surface: the spine has no direction at a point");
    }
    return {place.point, place.d1.Normalized()};
  }

  // How the spine bends at a length: towards its centre there, 1/mm.
  gp_Vec bend(double s) const {
    std::size_t k = m_starts.size() - 1;
    while (k > 0 && m_starts[k] > s) {
      --k;
    }
    return Track::bend(m_track.at(m_track.share(static_cast<int>(k), s - m_starts[k])));
  }

  // Refuses a closed spine with a corner where it closes.
  void check_closing() const {
    for (const Track::Joint& joint : m_track.joints()) {
      if (joint.turn > kSpineCorner && joint.at == 0.0) {
        refuse("the spine has a corner where it closes; it must run smoothly into its own start",
               "a turn of " + number(joint.turn * 180.0 / kPi) + " degrees", {m_track.point(0.0)});
      }
    }
  }

  // The length where a share of the track lies.
  double length_at(double x) const {
    const int k = std::min(static_cast<int>(x), m_track.count() - 1);
    double low = 0.0;
    double high = m_track.length_of(k);
    for (int i = 0; i < 60; ++i) {
      const double middle = 0.5 * (low + high);
      (m_track.share(k, middle) < x ? low : high) = middle;
    }
    return m_starts[static_cast<std::size_t>(k)] + 0.5 * (low + high);
  }

private:
  Track m_track;
  std::vector<double> m_starts;
};

// Where the sections' planes cut a guide: the same crossing followed from
// the spine's start to its end.
class Guide {
public:
  Guide(const BoundaryCurve& input, bool with_faces, const char* name, const SpinePlanes& spine)
      : m_track(input, with_faces), m_name(name), m_spine(spine) {
    const SpinePlanes::Plane first = spine.plane(0.0);
    // The crossing nearest the spine's start.
    double best = 1.0e300;
    double start = 0.0;
    const auto offer = [&](double x) {
      const double d = m_track.point(x).Distance(first.at);
      if (d < best) {
        best = d;
        start = x;
      }
    };
    const int n = 200 * m_track.count();
    double before = first.off(m_track.point(0.0));
    if (std::abs(before) <= kShort) {
      offer(0.0);
    }
    for (int i = 1; i <= n; ++i) {
      const double x = i / 200.0;
      const double off = first.off(m_track.point(i == n ? static_cast<double>(m_track.count()) : x));
      if ((off > 0.0) != (before > 0.0)) {
        offer(solved(first, x - 1.0 / 200.0, x));
      }
      before = off;
    }
    if (!m_track.closed() && std::abs(before) <= kShort) {
      offer(m_track.count());
    }
    if (best > 1.0e299) {
      refuse(std::string("the ") + m_name + " guide does not cross the plane square to the spine at its start",
             "every guide must reach as far as the spine", {first.at, m_track.point(0.0)});
    }
    m_at.emplace_back(0.0, start);
    double last = start;
    double older = start;
    for (int i = 1; i <= kStations; ++i) {
      throw_if_cancelled();
      const double s = spine.length() * i / kStations;
      const double x = near(s, i > 1 ? 2.0 * last - older : last, true);
      m_at.emplace_back(s, x);
      older = last;
      last = x;
    }
  }

  const Track& track() const { return m_track; }
  const char* name() const { return m_name; }

  double crossing(double s) const {
    const double step = m_spine.length() / kStations;
    const std::size_t i = std::min(static_cast<std::size_t>(std::max(0.0, s / step)), m_at.size() - 2);
    const double share = std::clamp((s - m_at[i].first) / step, 0.0, 1.0);
    if (share == 0.0) {
      return m_at[i].second;
    }
    if (share == 1.0) {
      return m_at[i + 1].second;
    }
    return near(s, m_at[i].second + (m_at[i + 1].second - m_at[i].second) * share, false);
  }

  // The lengths along the spine where the planes reach a place of the
  // guide (a closed one may be passed more than once).
  std::vector<double> reached(double x) const {
    std::vector<double> found;
    const int laps = m_track.closed() ? 2 : 0;
    for (int lap = -laps; lap <= laps; ++lap) {
      const double wanted = x + lap * m_track.count();
      for (std::size_t i = 0; i + 1 < m_at.size(); ++i) {
        const double a = m_at[i].second - wanted;
        const double b = m_at[i + 1].second - wanted;
        if (b == 0.0) {
          found.push_back(m_at[i + 1].first);
          continue;
        }
        if (a == 0.0 || (a > 0.0) == (b > 0.0)) {
          continue;
        }
        double low = m_at[i].first;
        double high = m_at[i + 1].first;
        for (int k = 0; k < 50; ++k) {
          const double middle = 0.5 * (low + high);
          ((crossing(middle) - wanted > 0.0) == (a > 0.0) ? low : high) = middle;
        }
        found.push_back(0.5 * (low + high));
      }
    }
    return found;
  }

  // Refuses, with the place, a guide that runs back against the spine
  // between its crossings.
  void check_onward() const {
    const double way = m_at.back().second < m_at.front().second ? -1.0 : 1.0;
    const auto [low, high] = std::minmax(m_at.front().second, m_at.back().second);
    const int looks = 2000 * m_track.count();
    std::size_t i = 0;
    for (int k = 0; k <= looks; ++k) {
      const double x = way > 0.0 ? low + (high - low) * k / looks : high - (high - low) * k / looks;
      while (i + 2 < m_at.size() && (m_at[i + 1].second - x) * way < 0.0) {
        ++i;
      }
      const double step = m_at[i + 1].second - m_at[i].second;
      const double share = step != 0.0 ? std::clamp((x - m_at[i].second) / step, 0.0, 1.0) : 0.0;
      const double s = m_at[i].first + (m_at[i + 1].first - m_at[i].first) * share;
      const Track::Place place = m_track.at(x);
      if (place.d1.Dot(m_spine.plane(s).along) * way < -1.0e-9 * place.d1.Magnitude()) {
        refuse_turning(s, place.point);
      }
    }
  }

private:
  [[noreturn]] void refuse_turning(double s, const gp_Pnt& at) const {
    refuse(std::string("the ") + m_name +
               " guide turns back against the spine, so a plane square to the spine cuts it more than once",
           "at " + number(s) + " of " + number(m_spine.length()) + " mm along the spine", {at});
  }

  // Why the guide does not cross the plane at a length, looked for as far
  // as `most` round the place it was expected at.
  [[noreturn]] void refuse_missed(double s, double guess, double most) const {
    const SpinePlanes::Plane plane = m_spine.plane(s);
    const std::string where = "at " + number(s) + " of " + number(m_spine.length()) + " mm along the spine";
    const std::string guide = std::string("the ") + m_name + " guide ";
    const double count = m_track.count();
    const gp_Pnt here = m_track.point(guess);
    m_spine.check_closing();
    if (gp_Vec(plane.at, here).Dot(m_spine.bend(s)) > 1.0 - 1.0e-2) {
      refuse(guide + "lies farther from the spine, on the inside of its bend, than the spine's radius there, where "
                     "the planes square to the spine cross each other",
             where, {plane.at, here});
    }
    // Followed past a turn already.
    if (m_at.size() > 2) {
      check_onward();
    }
    double before = 0.0;
    bool along = true;
    const double low = m_track.closed() ? guess - most : std::max(0.0, guess - most);
    const double high = m_track.closed() ? guess + most : std::min(count, guess + most);
    for (int i = 0; i <= 400; ++i) {
      const Track::Place place = m_track.at(low + (high - low) * i / 400.0);
      const double way = place.d1.Dot(plane.along) / std::max(place.d1.Magnitude(), 1.0e-300);
      if (before * way < 0.0) {
        refuse_turning(s, place.point);
      }
      before = std::abs(way) > 1.0e-6 ? way : before;
      along = along && std::abs(way) < 1.0e-2;
    }
    if (along) {
      refuse(guide + "runs along a plane square to the spine there instead of crossing it", where, {plane.at, here});
    }
    if (!m_track.closed()) {
      const gp_Pnt end = m_track.point(guess < 0.5 * count ? 0.0 : count);
      refuse(guide + "ends before the spine does; it must reach the plane square to the spine's end",
             where + ", " + number(std::abs(plane.off(end))) + " mm short", {plane.at, end});
    }
    refuse(guide + "does not cross a plane square to the spine", where, {plane.at, here});
  }

  double solved(const SpinePlanes::Plane& plane, double low, double high) const {
    double at_low = plane.off(m_track.point(low));
    double x = 0.5 * (low + high);
    for (int i = 0; i < 100; ++i) {
      const Track::Place place = m_track.at(x);
      const double off = plane.off(place.point);
      if (off == 0.0) {
        return x;
      }
      if ((off > 0.0) == (at_low > 0.0)) {
        low = x;
        at_low = off;
      } else {
        high = x;
      }
      const double slope = place.d1.Dot(plane.along);
      double next = slope != 0.0 ? x - off / slope : low - 1.0;
      if (!(next > std::min(low, high) && next < std::max(low, high))) {
        next = 0.5 * (low + high);
      }
      const bool done = std::abs(next - x) <= 1.0e-15 * std::max(1.0, std::abs(x)) || std::abs(high - low) < 1.0e-15;
      x = next;
      if (done) {
        break;
      }
    }
    return x;
  }

  // The crossing nearest the guess, looked for ever farther from it.
  double near(double s, double guess, bool stepping) const {
    const SpinePlanes::Plane plane = m_spine.plane(s);
    const double count = m_track.count();
    const bool open = !m_track.closed();
    if (open) {
      guess = std::clamp(guess, 0.0, count);
    }
    const Track::Place here = m_track.at(guess);
    const double off = plane.off(here.point);
    if (off == 0.0) {
      return guess;
    }
    const double speed = std::max(here.d1.Magnitude(), 1.0e-6 * m_track.length());
    const double most = (stepping ? std::max(20.0 * m_spine.length() / kStations, 0.05 * m_track.length())
                                  : 0.05 * m_track.length() + 0.5 * m_spine.length() / kStations) /
                        speed;
    double reach = std::min(most, std::max(2.0 * std::abs(off) / speed, 1.0e-12 * count));
    double low = guess;
    double high = guess;
    for (;;) {
      const double next_low = open ? std::max(0.0, guess - reach) : guess - reach;
      const double next_high = open ? std::min(count, guess + reach) : guess + reach;
      const bool below = next_low < low && (plane.off(m_track.point(next_low)) > 0.0) != (off > 0.0);
      const bool above = next_high > high && (plane.off(m_track.point(next_high)) > 0.0) != (off > 0.0);
      if (below || above) {
        const double x1 = below ? solved(plane, next_low, low) : 0.0;
        const double x2 = above ? solved(plane, high, next_high) : 0.0;
        return below && above ? (guess - x1 < x2 - guess ? x1 : x2) : below ? x1 : x2;
      }
      low = next_low;
      high = next_high;
      if (reach >= most) {
        break;
      }
      reach = std::min(most, 2.0 * reach);
    }
    if (open) {
      // An end just before the plane.
      for (const double end : {0.0, count}) {
        if (std::abs(end - guess) <= most && std::abs(plane.off(m_track.point(end))) <= kShort) {
          return end;
        }
      }
    }
    refuse_missed(s, guess, most);
  }

  Track m_track;
  const char* m_name;
  const SpinePlanes& m_spine;
  std::vector<std::pair<double, double>> m_at; // spine length, place of the guide
};

// One section, from v = 0 on the start guide to v = 1 on the end guide.
struct Section {
  SectionShape shape = SectionShape::Line;
  gp_Pnt a;
  gp_Pnt b;
  gp_Vec across; // of an arc: unit, square to the chord
  double half = 0.0; // of an arc: half its angle, signed
  gp_Pnt p1;     // a cubic's inner control points; a conic's apex
  gp_Pnt p2;
  double weight = 1.0; // of a conic's apex

  gp_Pnt at(double v) const {
    const gp_Vec chord(a, b);
    switch (shape) {
    case SectionShape::Arc: {
      const double q = 2.0 * v - 1.0;
      double x = q;
      double y = 0.0;
      if (std::abs(half) < 1.0e-3) {
        const double rest = 1.0 - q * q;
        x = q * (1.0 + half * half * rest / 6.0);
        y = 0.5 * half * rest * (1.0 + half * half * (1.0 - 0.5 * (1.0 + q * q)) / 6.0);
      } else {
        x = std::sin(q * half) / std::sin(half);
        y = (std::cos(q * half) - std::cos(half)) / std::sin(half);
      }
      return a.Translated(chord * (0.5 + 0.5 * x) + across * (0.5 * chord.Magnitude() * y));
    }
    case SectionShape::Conic: {
      const double w0 = (1.0 - v) * (1.0 - v);
      const double w1 = 2.0 * weight * v * (1.0 - v);
      const double w2 = v * v;
      return a.Translated((gp_Vec(a, p1) * w1 + chord * w2) / (w0 + w1 + w2));
    }
    case SectionShape::Cubic: {
      const double u = 1.0 - v;
      return a.Translated(gp_Vec(a, p1) * (3.0 * u * u * v) + gp_Vec(a, p2) * (3.0 * u * v * v) +
                          chord * (v * v * v));
    }
    case SectionShape::Line:
      break;
    }
    return a.Translated(chord * v);
  }
};

class Sections {
public:
  explicit Sections(const SectionSpec& spec) : m_spec(spec), m_spine(spec.spine) {
    const bool faces = spec.shape == SectionShape::Cubic;
    add(spec.start, faces, "start");
    add(spec.end, faces, "end");
    if (spec.shape == SectionShape::Arc && spec.middle) {
      m_middle = add(*spec.middle, false, "middle");
    }
    if (spec.shape == SectionShape::Conic) {
      if (spec.apex) {
        m_apex = add(*spec.apex, false, "apex");
      }
      if (spec.shoulder) {
        m_shoulder = add(*spec.shoulder, false, "shoulder");
      }
    }
    // Every station once, so that what cannot be made is refused where it
    // is first met along the spine.
    double side = 0.0;
    for (int i = 0; i <= kStations; ++i) {
      const double s = length() * i / kStations;
      const Section& section = at(s);
      if (m_apex >= 0 || (m_shoulder >= 0 && spec.shape == SectionShape::Conic)) {
        const double height = gp_Vec(section.a, section.p1).Dot(section.across);
        if (side * height < 0.0) {
          refuse("the apex crosses from one side of the line between the start and the end guide to the other",
                 "at " + number(s) + " mm along the spine", {section.p1});
        }
        side = height;
      }
    }
  }

  double length() const { return m_spine.length(); }
  const SpinePlanes& spine() const { return m_spine; }
  const std::vector<std::unique_ptr<Guide>>& guides() const { return m_guides; }

  const Section& at(double s) const {
    const auto found = m_made.find(s);
    if (found != m_made.end()) {
      return found->second;
    }
    return m_made.emplace(s, make(s)).first->second;
  }

private:
  int add(const BoundaryCurve& input, bool with_faces, const char* name) {
    m_guides.push_back(std::make_unique<Guide>(input, with_faces, name, m_spine));
    return static_cast<int>(m_guides.size()) - 1;
  }

  gp_Pnt point(int guide, double s) const {
    const Guide& g = *m_guides[static_cast<std::size_t>(guide)];
    return g.track().point(g.crossing(s));
  }

  // The way a cubic leaves a guide: in the section's plane, tangent to the
  // face beside the guide, away from it.
  gp_Vec leaving(int guide, double s, const gp_Vec& along) const {
    const Guide& g = *m_guides[static_cast<std::size_t>(guide)];
    const double x = g.crossing(s);
    const auto [normal, out] = g.track().beside(x);
    gp_Vec way = normal.Crossed(along);
    if (way.Magnitude() < 1.0e-3) {
      refuse(std::string("the face beside the ") + g.name() +
                 " guide lies in a section's plane, so the section has no direction to leave it in",
             "at " + number(s) + " mm along the spine", {g.track().point(x)});
    }
    way.Normalize();
    return way.Dot(out) < 0.0 ? way.Reversed() : way;
  }

  Section make(double s) const {
    const gp_Vec along = m_spine.plane(s).along;
    const std::string where = "at " + number(s) + " mm along the spine";
    Section section;
    section.shape = m_spec.shape;
    section.a = point(0, s);
    section.b = point(1, s);
    const gp_Vec chord(section.a, section.b);
    const double width = chord.Magnitude();
    if (!(width > 1.0e-6 * length()) || width < 1.0e-4) {
      refuse("the start and the end guide meet, so the section there has no length", where, {section.a});
    }
    section.across = along.Crossed(chord / width);
    if (section.across.Magnitude() > 0.0) {
      section.across.Normalize();
    }
    if (section.shape == SectionShape::Arc && m_middle >= 0) {
      const gp_Pnt m = point(m_middle, s);
      const gp_Vec to_a(m, section.a);
      const gp_Vec to_b(m, section.b);
      if (std::min(to_a.Magnitude(), to_b.Magnitude()) < 1.0e-6 * width) {
        refuse("the middle guide meets the start or the end guide, so no arc is given there", where, {m});
      }
      const double angle = std::atan2(to_a.Crossed(to_b).Magnitude(), to_a.Dot(to_b));
      section.half = kPi - angle;
      if (gp_Vec(section.a, m).Dot(section.across) < 0.0) {
        section.half = -section.half;
      }
      if (std::abs(section.half) > kWidestHalf) {
        refuse("the three guides lie in one line, the middle one not between the others, so no arc runs through them",
               where, {section.a, m, section.b});
      }
    } else if (section.shape == SectionShape::Arc) {
      const double share = 0.5 * width / *m_spec.radius;
      if (share > 1.0 + 1.0e-9) {
        refuse("the radius of " + number(*m_spec.radius) +
                   " mm is less than half the distance between the guides; it must be " + number(0.5 * width) +
                   " mm or more there",
               where, {section.a, section.b});
      }
      section.half = std::asin(std::min(1.0, share)) * (m_spec.flip ? -1.0 : 1.0);
    } else if (section.shape == SectionShape::Conic) {
      conic(section, s, width, where);
    } else if (section.shape == SectionShape::Cubic) {
      section.p1 = section.a.Translated(leaving(0, s, along) * (width / 3.0));
      section.p2 = section.b.Translated(leaving(1, s, along) * (width / 3.0));
    }
    return section;
  }

  void conic(Section& section, double s, double width, const std::string& where) const {
    if (m_apex >= 0) {
      section.p1 = point(m_apex, s);
    } else {
      // The shoulder lies rho of the way from the chord's middle to the apex.
      const gp_Pnt middle = section.a.Translated(gp_Vec(section.a, section.b) * 0.5);
      section.p1 = middle.Translated(gp_Vec(middle, point(m_shoulder, s)) / *m_spec.rho);
    }
    const double height = gp_Vec(section.a, section.p1).Dot(section.across);
    if (std::abs(height) < 1.0e-4 * width) {
      refuse(std::string("the ") + (m_apex >= 0 ? "apex" : "shoulder") +
                 " guide lies in line with the start and the end guide, so the conic has no apex to bend to",
             where, {section.a, section.p1, section.b});
    }
    if (m_apex < 0 || m_shoulder < 0) {
      section.weight = *m_spec.rho / (1.0 - *m_spec.rho);
      return;
    }
    // The shoulder as shares of the triangle's corners.
    const gp_Pnt p = point(m_shoulder, s);
    const gp_Vec chord(section.a, section.b);
    const gp_Vec to_apex(section.a, section.p1);
    const gp_Vec to_point(section.a, p);
    const double x = chord.Magnitude();
    const double t = to_point.Dot(section.across) / height;
    const double b = (to_point.Dot(chord) / x - t * to_apex.Dot(chord) / x) / x;
    const double a = 1.0 - t - b;
    if (!(t > 1.0e-6 && a > 1.0e-6 && b > 1.0e-6)) {
      refuse("the shoulder guide lies outside the triangle of the start, the end and the apex guide, where no conic "
             "with that apex runs",
             where, {section.a, section.p1, section.b, p});
    }
    section.weight = 0.5 * t / std::sqrt(a * b);
  }

  const SectionSpec& m_spec;
  SpinePlanes m_spine;
  std::vector<std::unique_ptr<Guide>> m_guides;
  int m_middle = -1;
  int m_apex = -1;
  int m_shoulder = -1;
  mutable std::map<double, Section> m_made;
};

// Where the surface is split, and where between it is less smooth.
struct Partition {
  std::vector<double> ends;
  std::vector<double> knots;
};

Partition partition(const Sections& sections) {
  Partition parts;
  const double length = sections.length();
  std::vector<double> splits;
  const auto sharp = [](const Track::Joint& joint, const Track& track) {
    const double bend = Track::bend(track.at(joint.at)).Magnitude();
    return joint.jump > 1.0e-4 * std::max(bend, 1.0 / track.length());
  };
  for (const Track::Joint& joint : sections.spine().track().joints()) {
    const double s = sections.spine().length_at(joint.at);
    (sharp(joint, sections.spine().track()) ? splits : parts.knots).push_back(s);
  }
  for (const std::unique_ptr<Guide>& guide : sections.guides()) {
    for (const Track::Joint& joint : guide->track().joints()) {
      for (const double s : guide->reached(joint.at)) {
        (joint.turn > kGuideCorner ? splits : parts.knots).push_back(s);
      }
    }
  }
  const auto tidy = [length](std::vector<double>& at) {
    std::sort(at.begin(), at.end());
    std::vector<double> kept;
    for (const double s : at) {
      if (s > 1.0e-6 * length && s < (1.0 - 1.0e-6) * length && (kept.empty() || s - kept.back() > 1.0e-6 * length)) {
        kept.push_back(s);
      }
    }
    at = kept;
  };
  tidy(splits);
  tidy(parts.knots);
  parts.ends.push_back(0.0);
  parts.ends.insert(parts.ends.end(), splits.begin(), splits.end());
  parts.ends.push_back(length);
  return parts;
}

// The finished part keeps its sections in order along the spine, and a
// cubic's is tangent to the faces it leaves.
void check_part(const Sections& sections, const occ::handle<Geom_BSplineSurface>& surface) {
  for (int k = 1; k < surface->NbUKnots(); ++k) {
    const double from = surface->UKnot(k);
    const double width = surface->UKnot(k + 1) - from;
    for (const double share : {0.08, 0.36, 0.64, 0.92}) {
      const double s = from + width * share;
      const gp_Vec along = sections.spine().plane(s).along;
      for (int j = 0; j <= 16; ++j) {
        gp_Pnt p;
        gp_Vec ds, dv;
        surface->D1(s, j / 16.0, p, ds, dv);
        if (!(ds.Dot(along) > 1.0e-6)) {
          refuse("the sections would cross each other: the surface lies farther from the spine, on the inside of its "
                 "bend, than the spine's radius there",
                 "at " + number(s) + " mm along the spine", {p});
        }
        if (!(ds.Crossed(dv).Magnitude() > 1.0e-6 * dv.Magnitude())) {
          throw std::runtime_error("section surface: the sections have no surface between them");
        }
      }
    }
  }
}

void check_tangent(const Sections& sections, const occ::handle<Geom_BSplineSurface>& surface) {
  for (int k = 1; k < surface->NbUKnots(); ++k) {
    const double from = surface->UKnot(k);
    const double width = surface->UKnot(k + 1) - from;
    for (const double share : detail::kOffKnots) {
      const double s = from + width * share;
      for (const int side : {0, 1}) {
        const Guide& guide = *sections.guides()[static_cast<std::size_t>(side)];
        gp_Pnt p;
        gp_Vec ds, dv;
        surface->D1(s, side, p, ds, dv);
        const gp_Vec normal = ds.Crossed(dv);
        const gp_Vec wanted = guide.track().beside(guide.crossing(s)).first;
        const double angle = std::atan2(normal.Crossed(wanted).Magnitude(), std::abs(normal.Dot(wanted)));
        if (!(angle < 0.5 * detail::kBorderAngle)) {
          refuse(std::string("the surface does not leave the face beside the ") + guide.name() + " guide tangent to it",
                 "off by " + number(angle * 180.0 / kPi) + " degrees at " + number(s) + " mm along the spine", {p});
        }
      }
    }
  }
}

// The reason, where one can be told, that no smooth surface runs through
// the sections.
void explain(const Sections& sections, const SectionSpec& spec) {
  sections.spine().check_closing();
  for (const std::unique_ptr<Guide>& guide : sections.guides()) {
    guide->check_onward();
  }
  if (spec.shape == SectionShape::Arc && spec.radius) {
    double least = 1.0e300;
    double most = 0.0;
    double at = 0.0;
    for (int i = 0; i <= kStations; ++i) {
      const double s = sections.length() * i / kStations;
      const double chord = sections.at(s).a.Distance(sections.at(s).b);
      least = std::min(least, chord);
      if (chord > most) {
        most = chord;
        at = s;
      }
    }
    if (most > 2.0 * *spec.radius * (1.0 - 1.0e-3) && most - least > 1.0e-6 * most) {
      const Section& section = sections.at(at);
      refuse("the distance between the guides reaches the arcs' diameter of " + number(2.0 * *spec.radius) +
                 " mm, where the arcs change too sharply for a surface; take a larger radius",
             number(most) + " mm apart at " + number(at) + " mm along the spine", {section.a, section.b});
    }
  }
  if (spec.shape == SectionShape::Conic && spec.rho && (*spec.rho > 0.98 || *spec.rho < 0.02)) {
    const bool sharp = *spec.rho > 0.5;
    refuse("the conic's rho of " + number(*spec.rho) + " is too near " + (sharp ? "1" : "0") +
               ": the sections would be " + (sharp ? "as sharp as a corner" : "as flat as a line"),
           "", {});
  }
}

} // namespace

ShapePtr section_surface(const SectionSpec& spec) {
  if (spec.shape == SectionShape::Arc) {
    if (spec.middle.has_value() == spec.radius.has_value()) {
      throw std::invalid_argument("section surface: an arc has a middle guide or a radius, one of them");
    }
    if (spec.radius) {
      detail::require_positive("the section's radius", *spec.radius);
    }
  }
  if (spec.shape == SectionShape::Conic) {
    if (int(spec.apex.has_value()) + int(spec.shoulder.has_value()) + int(spec.rho.has_value()) != 2) {
      throw std::invalid_argument("section surface: a conic has two of an apex guide, a shoulder guide and rho");
    }
    if (spec.rho && !(*spec.rho > 0.0 && *spec.rho < 1.0)) {
      throw std::invalid_argument("section surface: a conic's rho lies between 0 and 1");
    }
  }
  return detail::run(kWhat, [&] {
    const Sections sections(spec);
    const Partition parts = partition(sections);
    const double length = sections.length();
    // A part's ends are read just inside it, where its neighbour's side of
    // a corner does not show.
    const double inside = 2.0e-9 * length;
    std::vector<std::pair<TopoDS_Shape, std::string>> faces;
    for (std::size_t i = 0; i + 1 < parts.ends.size(); ++i) {
      const double a = parts.ends[i];
      const double b = parts.ends[i + 1];
      const double first = i > 0 ? a + inside : a;
      const double last = i + 2 < parts.ends.size() ? b - inside : b;
      detail::FitSpec fit;
      fit.u1 = a;
      fit.u2 = b;
      for (const double s : parts.knots) {
        if (s > a + 1.0e-6 * length && s < b - 1.0e-6 * length) {
          fit.u_breaks.push_back({s, 1});
        }
      }
      detail::FittedSurface part;
      try {
        part = detail::fitted_surface(
            fit, [&](double s, double v) { return sections.at(std::clamp(s, first, last)).at(v); }, kWhat);
      } catch (const std::runtime_error&) {
        explain(sections, spec);
        throw;
      }
      check_part(sections, part.surface);
      if (spec.shape == SectionShape::Cubic) {
        check_tangent(sections, part.surface);
      }
      faces.emplace_back(detail::whole_face(part.surface, kWhat), face_name(spec.feature, "section"));
    }
    return detail::sewn_faces(faces, 1, kWhat);
  });
}

} // namespace mitcad::geometry
