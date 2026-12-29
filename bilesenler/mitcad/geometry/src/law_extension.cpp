// SPDX-License-Identifier: MIT
// Ruled Surface with a length law, an angle law or a strip on both sides
// of its chain (surface_offsets.hpp).

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepPrimAPI_MakeRevol.hxx>
#include <BRep_Tool.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Ax1.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>

#include "face_select.hpp"
#include "history.hpp"
#include "mitcad/geometry/surface_offsets.hpp"
#include "sheet_edges.hpp"
#include "surface_chains.hpp"
#include "surface_fit.hpp"
#include "util.hpp"

namespace mitcad::geometry {
namespace {

constexpr double kSameWay = 1.0e-9;
// Strips are joined where they lie no farther apart than this (mm).
constexpr double kMeet = 1.0e-4;

// An edge as its chain runs along it, measured by its length, and the
// directions the strip leaves it in.
class Rail {
public:
  Rail(const TopoDS_Edge& edge, const TopoDS_Face& face, bool forward)
      : m_curve(edge), m_surface(face, false), m_forward(forward),
        m_reversed_face(face.Orientation() == TopAbs_REVERSED) {
    const double a = m_curve.FirstParameter();
    const double b = m_curve.LastParameter();
    const auto speed = [this](double t) {
      gp_Pnt p;
      gp_Vec d;
      m_curve.D1(t, p, d);
      return d.Magnitude();
    };
    m_lengths = forward ? detail::ArcLength(speed, a, b) : detail::ArcLength(speed, b, a);
    if (!(m_lengths.length() > 1.0e-9)) {
      throw std::invalid_argument("ruled surface: an edge has no length");
    }
    double first = 0.0;
    double last = 0.0;
    m_on_face = BRep_Tool::CurveOnSurface(edge, face, first, last);
    if (m_on_face.IsNull()) {
      throw std::runtime_error("ruled surface: an edge has no curve on its face");
    }
    // Which side of the edge the face lies on, once for all of it.
    const double middle = 0.5 * (a + b);
    gp_Pnt p;
    gp_Vec along;
    m_curve.D1(middle, p, along);
    if (along.Magnitude() < 1.0e-12) {
      throw std::runtime_error("ruled surface: an edge has no tangent");
    }
    m_side = normal(middle).Crossed(along).Dot(gp_Vec(detail::across_edge(edge, face, middle))) < 0.0 ? -1.0 : 1.0;
  }

  double length() const { return m_lengths.length(); }

  struct Place {
    gp_Pnt point;
    gp_Vec tangent; // unit, as the chain runs
    gp_Vec out;     // unit, continues the face across the edge
    gp_Vec normal;  // unit, the face's
  };

  Place at(double length) const {
    const double t = m_lengths.parameter(length);
    Place place;
    m_curve.D1(t, place.point, place.tangent);
    if (place.tangent.Magnitude() < 1.0e-12) {
      throw std::runtime_error("ruled surface: an edge has no tangent");
    }
    place.tangent.Normalize();
    place.normal = normal(t);
    place.out = place.normal.Crossed(place.tangent) * m_side;
    if (place.out.Magnitude() < 1.0e-9) {
      throw std::runtime_error("ruled surface: the face has no direction across the edge");
    }
    place.out.Normalize();
    if (!m_forward) {
      place.tangent.Reverse();
    }
    return place;
  }

private:
  gp_Vec normal(double t) const {
    const gp_Pnt2d uv = m_on_face->Value(t);
    gp_Pnt p;
    gp_Vec du;
    gp_Vec dv;
    m_surface.D1(uv.X(), uv.Y(), p, du, dv);
    gp_Vec n = du.Crossed(dv);
    if (n.Magnitude() < 1.0e-14 * (1.0 + du.SquareMagnitude() + dv.SquareMagnitude())) {
      throw std::runtime_error("ruled surface: the face beside an edge has no normal there");
    }
    n.Normalize();
    return m_reversed_face ? n.Reversed() : n;
  }

  BRepAdaptor_Curve m_curve;
  BRepAdaptor_Surface m_surface;
  occ::handle<Geom2d_Curve> m_on_face;
  bool m_forward = true;
  bool m_reversed_face = false;
  double m_side = 1.0;
  detail::ArcLength m_lengths;
};

// How a strip meets its neighbour at an end of an edge. Its far border
// keeps the laws measured square to the edge as far as the edge goes; the
// strip's lines lean towards the corner so that the last one ends in the
// neighbour's first.
struct Meeting {
  // How far past the edge's end (mm along the edge) the last line ends;
  // negative at an inside corner, where the neighbour cuts the strip off
  // before the end.
  double shift = 0.0;
  double reach = 0.0; // mm: the zone of `rest`; 0 is none
  gp_Pnt target;      // where the last line ends
  gp_Vec slope;       // past the end: the far border's direction there, per mm outwards
  // Where the two borders pass each other in space, what is left to the
  // place between them; fades within the zone, before the edge's other end.
  gp_Vec rest;
};

double fading(double from_end, double reach) {
  const double x = std::clamp(1.0 - from_end / reach, 0.0, 1.0);
  return x * x * (3.0 - 2.0 * x);
}

// An edge of a chain, its rail and where it starts along the chain.
struct Link {
  int edge = -1;
  int face = -1;
  std::unique_ptr<Rail> rail;
  double start = 0.0;
  std::array<Meeting, 2> first; // of the strip and of the opposite one
  std::array<Meeting, 2> last;
  bool halved = false; // one closed edge with a corner where it closes
  TopoDS_Vertex end; // where the chain leaves it
};

struct RailChain {
  std::vector<Link> links;
  double length = 0.0;
  bool closed = false;
};

std::size_t of_side(double side) { return side > 0.0 ? 0 : 1; }

double law_at(const std::optional<Law>& law, double constant, double share) {
  return law ? law->value(share) : constant;
}

// The unit direction the strip leaves the chain in at a place.
gp_Vec direction(const RuledSpec& spec, const Rail::Place& place, double share) {
  gp_Vec d;
  switch (spec.mode) {
  case RuledMode::Normal:
    d = place.normal;
    break;
  case RuledMode::Tangent:
    d = place.out;
    break;
  case RuledMode::Direction:
    d = gp_Vec(*spec.direction);
    break;
  case RuledMode::Angle: {
    gp_Vec reference = spec.direction ? gp_Vec(*spec.direction) : place.normal;
    reference -= place.tangent * reference.Dot(place.tangent);
    if (reference.Magnitude() < 1.0e-9) {
      throw std::invalid_argument("ruled surface: the angle's reference runs along an edge");
    }
    reference.Normalize();
    gp_Vec turned = place.tangent.Crossed(reference);
    if (turned.Dot(place.out) < 0.0) {
      turned.Reverse();
    }
    const double angle = law_at(spec.angle_law, spec.angle, share);
    d = reference * std::cos(angle) + turned * std::sin(angle);
    break;
  }
  }
  return spec.flip ? d.Reversed() : d;
}

// Whether the face lies on the left of its edge as the edge's curve runs,
// seen against the face's normal.
bool face_on_left(const Shape& body, int edge, int face) {
  for (TopExp_Explorer it(body.face(face), TopAbs_EDGE); it.More(); it.Next()) {
    if (it.Current().IsSame(body.edge(edge))) {
      return it.Current().Orientation() != TopAbs_REVERSED;
    }
  }
  return true;
}

int face_beside(const Shape& body, const detail::EdgeFaces& edge_faces, int edge, int wanted) {
  std::vector<int> faces = edge_faces.at(edge);
  faces.erase(std::unique(faces.begin(), faces.end()), faces.end());
  if (wanted >= 0 && std::find(faces.begin(), faces.end(), wanted) != faces.end()) {
    return wanted;
  }
  if (faces.size() != 1) {
    const std::string name = body.edge_name(edge);
    const std::string why = " lies between two faces; give the face beside the chain";
    throw std::invalid_argument(
        edge_error(name, "ruled surface: an edge" + why, "ruled surface: edge " + name + why));
  }
  return faces.front();
}

RailChain rail_chain(const Shape& body, std::vector<std::pair<int, TopoDS_Vertex>> order, const RuledSpec& spec,
                     const detail::EdgeFaces& edge_faces, int beside, const std::vector<int>& picked) {
  const auto ends = [&](int e) {
    std::pair<TopoDS_Vertex, TopoDS_Vertex> found;
    TopExp::Vertices(TopoDS::Edge(body.edge(e).Oriented(TopAbs_FORWARD)), found.first, found.second);
    return found;
  };
  const auto start_of = [&](const std::pair<int, TopoDS_Vertex>& link) {
    const auto [a, b] = ends(link.first);
    return a.IsSame(link.second) ? b : a;
  };
  RailChain chain;
  const TopoDS_Vertex start = start_of(order.front());
  chain.closed = order.back().second.IsSame(start);
  // The way most of its length keeps the faces on the left.
  double left = 0.0;
  for (const auto& [e, end] : order) {
    const auto [a, b] = ends(e);
    const bool as_curve = a.IsSame(b) || b.IsSame(end);
    const double length =
        Rail(TopoDS::Edge(body.edge(e).Oriented(TopAbs_FORWARD)), body.face(face_beside(body, edge_faces, e, beside)), true)
            .length();
    left += face_on_left(body, e, face_beside(body, edge_faces, e, beside)) == as_curve ? length : -length;
  }
  const bool lone_loop = order.size() == 1 && chain.closed;
  const auto turn_round = [&] {
    std::vector<std::pair<int, TopoDS_Vertex>> other;
    for (std::size_t i = order.size(); i-- > 0;) {
      other.emplace_back(order[i].first, start_of(order[i]));
    }
    order = std::move(other);
  };
  if (left < 0.0 && !lone_loop) {
    turn_round();
  }
  if (chain.closed) {
    // From the start of the first edge given.
    for (const int e : picked) {
      const auto found = std::find_if(order.begin(), order.end(), [&](const auto& link) { return link.first == e; });
      if (found != order.end()) {
        std::rotate(order.begin(), found, order.end());
        break;
      }
    }
  }
  // Read from the other end: a closed chain still starts where it did.
  if (spec.reverse_laws && !lone_loop) {
    turn_round();
  }
  const bool back = (left < 0.0) != spec.reverse_laws;
  for (const auto& [e, end] : order) {
    Link link;
    link.edge = e;
    link.face = face_beside(body, edge_faces, e, beside);
    link.end = end;
    const auto [a, b] = ends(e);
    const bool forward = a.IsSame(b) ? !back : b.IsSame(end);
    link.rail =
        std::make_unique<Rail>(TopoDS::Edge(body.edge(e).Oriented(TopAbs_FORWARD)), body.face(link.face), forward);
    link.start = chain.length;
    chain.length += link.rail->length();
    chain.links.push_back(std::move(link));
  }
  return chain;
}

void check_closed(const std::optional<Law>& law, const char* what) {
  if (law && !law->same_ends()) {
    throw std::invalid_argument(std::string("ruled surface: the chain is closed, so ") + what +
                                " must be the same at the first and at the last position");
  }
}

// The strip's far border by the laws, `s` mm along the edge.
gp_Pnt lawful(const RuledSpec& spec, const RailChain& chain, const Link& link, double s, double side) {
  const Rail::Place place = link.rail->at(s);
  const double share = std::min(1.0, (link.start + s) / chain.length);
  return place.point.Translated(direction(spec, place, share) *
                                (side * law_at(spec.distance_law, spec.distance, share)));
}

// Refuses, with the reason, directions that change sides along an edge.
void check_direction(const RuledSpec& spec, const Link& link) {
  const double length = link.rail->length();
  constexpr int kLooks = 256;
  const auto refuse = [&](const std::string& why, double s) {
    const std::string text = "ruled surface: " + why;
    throw std::invalid_argument(placed_error(text, text + "; at " + std::to_string(s) + " mm along its edge",
                                             {point_place(link.rail->at(s).point)}));
  };
  const char* const along = "the direction runs along an edge, so the strip has no width there; choose a direction "
                            "that leaves the edge everywhere";
  // An angle is turned from its direction towards the outside of the face.
  const auto opening = [&](double s) {
    const Rail::Place place = link.rail->at(s);
    return place.tangent.Crossed(gp_Vec(*spec.direction)).Dot(place.out);
  };
  const auto across = [&](double s) {
    const Rail::Place place = link.rail->at(s);
    return place.tangent.Crossed(gp_Vec(*spec.direction));
  };
  if (!spec.direction || (spec.mode != RuledMode::Direction && spec.mode != RuledMode::Angle)) {
    return;
  }
  gp_Vec before;
  double opened = 0.0;
  for (int i = 0; i <= kLooks; ++i) {
    const double s = length * i / kLooks;
    const gp_Vec now = across(s);
    if (now.Magnitude() < 1.0e-6 || (i > 0 && now.Dot(before) < 0.0)) {
      refuse(along, s);
    }
    before = now;
    if (spec.mode == RuledMode::Angle) {
      const double open = opening(s);
      if (std::abs(open) < 1.0e-6 || open * opened < 0.0) {
        refuse("the direction the angle is measured from lies in the face's own plane at an edge, so the strip would "
               "change from one side of it to the other; choose a direction that stays on one side of the face",
               s);
      }
      opened = open;
    }
  }
}

// Where the two far borders come nearest each other before the edges'
// ends: how far before each. False where they do not.
bool crossing(const RuledSpec& spec, const RailChain& chain, const Link& before, const Link& after, double side,
              double& p, double& q) {
  const double most_p = before.rail->length();
  const double most_q = after.rail->length();
  const double from = std::max(p, q);
  const auto one = [&](double x) { return lawful(spec, chain, before, most_p - x, side); };
  const auto two = [&](double x) { return lawful(spec, chain, after, x, side); };
  const auto slope = [](const auto& border, double x, double most) {
    const double h = 1.0e-6 * most;
    const double low = std::max(0.0, x - h);
    const double high = std::min(most, x + h);
    return gp_Vec(border(low), border(high)) / (high - low);
  };
  for (int i = 0; i < 60; ++i) {
    const gp_Vec apart(two(q), one(p));
    const gp_Vec a = slope(one, p, most_p);
    const gp_Vec b = slope(two, q, most_q);
    const double aa = a.SquareMagnitude();
    const double bb = b.SquareMagnitude();
    const double ab = a.Dot(b);
    const double det = aa * bb - ab * ab;
    if (!(det > 1.0e-8 * aa * bb)) {
      return false;
    }
    const double dp = (-apart.Dot(a) * bb + apart.Dot(b) * ab) / det;
    const double dq = (apart.Dot(b) * aa - apart.Dot(a) * ab) / det;
    p += dp;
    q += dq;
    if (!(p > 0.0 && q > 0.0 && p < most_p && q < most_q) || std::max(p, q) > 4.0 * from) {
      return false;
    }
    if (std::max(std::abs(dp), std::abs(dq)) < 1.0e-9 * from) {
      return true;
    }
  }
  return false;
}

// Makes the last line of the strip off one edge and the first line of the
// next edge's one.
void mitre(const RuledSpec& spec, const RailChain& chain, Link& before, const Rail::Place& end, const gp_Vec& d1,
           Link& after, const Rail::Place& begin, const gp_Vec& d2, double width, double side) {
  const gp_Vec& t1 = end.tangent;
  const gp_Vec& t2 = begin.tangent;
  const double c = t1.Dot(t2);
  gp_Vec common = (d1 + d2) / (1.0 + d1.Dot(d2));
  double a = 0.0;
  double b = 0.0;
  if (1.0 - c * c > 1.0e-8) {
    // The nearest points of the lines d1 + a t1 and d2 + b t2.
    const gp_Vec apart = d2 - d1;
    a = (apart.Dot(t1) - apart.Dot(t2) * c) / (1.0 - c * c);
    b = (apart.Dot(t1) * c - apart.Dot(t2)) / (1.0 - c * c);
    common = ((d1 + t1 * a) + (d2 + t2 * b)) * 0.5;
  }
  if (std::max(std::abs(a), std::abs(b)) > 100.0) {
    throw std::invalid_argument("ruled surface: the strips turn back on each other at a corner");
  }
  const double least = 1.0e-4 * width;
  double past1 = a * width;
  double past2 = -b * width;
  gp_Pnt target = end.point.Translated(common * width);
  if (past1 < -least && past2 < -least) {
    double p = -past1;
    double q = -past2;
    if (crossing(spec, chain, before, after, side, p, q)) {
      past1 = -p;
      past2 = -q;
      const gp_Pnt one = lawful(spec, chain, before, before.rail->length() - p, side);
      target = one.Translated(gp_Vec(one, lawful(spec, chain, after, q, side)) * 0.5);
    }
  }
  const auto meet = [&](Link& link, Meeting& meeting, double past, bool at_end) {
    const double length = link.rail->length();
    const auto border = [&](double out) { return lawful(spec, chain, link, at_end ? length + out : -out, side); };
    const gp_Pnt last = border(0.0);
    meeting.target = target;
    if (past > least && past >= 0.5 * last.Distance(target)) {
      meeting.shift = past;
      const double h = 1.0e-5 * length;
      meeting.slope = (gp_Vec(border(-h), last) * 4.0 - gp_Vec(border(-2.0 * h), last)) / (2.0 * h);
    } else {
      meeting.shift = past < -least ? std::max(past, -length) : 0.0;
      meeting.rest = gp_Vec(border(meeting.shift), target);
    }
    if (meeting.shift != 0.0 || meeting.rest.Magnitude() > 1.0e-9) {
      meeting.reach = 2.0 * std::max(width, std::abs(meeting.shift));
    }
  };
  meet(before, before.last[of_side(side)], past1, true);
  meet(after, after.first[of_side(side)], past2, false);
}

// Where along an edge a law in proportion bends, in mm.
std::vector<double> law_bends(const RuledSpec& spec, const RailChain& chain, const Link& link) {
  const double length = link.rail->length();
  std::vector<double> at;
  for (const std::optional<Law>* law : {&spec.distance_law, &spec.angle_law}) {
    if (!*law || (*law)->smooth) {
      continue;
    }
    for (const LawPoint& point : (*law)->points) {
      const double s = point.at * chain.length - link.start;
      const double turn = std::abs((*law)->slope_after(point.at) - (*law)->slope_before(point.at)) / chain.length;
      if (s > 1.0e-5 * length && s < (1.0 - 1.0e-5) * length && turn > 1.0e-7 &&
          std::none_of(at.begin(), at.end(), [&](double t) { return std::abs(t - s) < 1.0e-5 * length; })) {
        at.push_back(s);
      }
    }
  }
  return at;
}

// The far ends of a strip's lines by where they leave the edge. The lines
// lean evenly from a corner to where a law bends, or to the other end: the
// strip then stays as plain as its laws, and the kernel can put a wall on it.
class FarBorder {
public:
  FarBorder(const RuledSpec& spec, const RailChain& chain, const Link& link, double side)
      : m_spec(spec), m_chain(chain), m_link(link), m_side(side), m_length(link.rail->length()),
        m_first(link.first[of_side(side)]), m_last(link.last[of_side(side)]), m_first_to(m_length), m_last_to(m_length) {
    for (const Meeting* meeting : {&m_first, &m_last}) {
      if (meeting->shift > 0.0) {
        const gp_Pnt end = lawful(spec, chain, link, meeting == &m_first ? 0.0 : m_length, side);
        m_ends[meeting == &m_first ? 0 : 1] = end;
      }
    }
    // The bends nearest the corners, where there is room before them.
    for (const double s : law_bends(spec, chain, link)) {
      if (s >= 2.0 * std::abs(m_first.shift)) {
        m_first_to = std::min(m_first_to, s);
      }
      if (m_length - s >= 2.0 * std::abs(m_last.shift)) {
        m_last_to = std::min(m_last_to, m_length - s);
      }
    }
  }

  // How far along the edge a line from `s` ends.
  double station(double s) const {
    return s - m_first.shift * std::max(0.0, 1.0 - s / m_first_to) +
           m_last.shift * std::max(0.0, 1.0 - (m_length - s) / m_last_to);
  }

  // Where the line leaves that ends at a station; outside the edge where
  // none does.
  double foot(double station) const {
    if (station <= this->station(0.0)) {
      return -1.0;
    }
    if (station >= this->station(m_length)) {
      return 2.0 * m_length;
    }
    double low = 0.0;
    double high = m_length;
    for (int i = 0; i < 100 && high - low > 1.0e-15 * m_length; ++i) {
      const double middle = 0.5 * (low + high);
      (this->station(middle) < station ? low : high) = middle;
    }
    return 0.5 * (low + high);
  }

  // Where the border is once differentiable only.
  std::vector<double> joints() const {
    // Not where nothing happens: a flat strip stays free of knots.
    constexpr double kNothing = 1.0e-9;
    const auto bent = [](const Meeting& meeting, const gp_Pnt& end) {
      return meeting.shift > 0.0 &&
             (gp_Vec(end, meeting.target) - meeting.slope * meeting.shift).Magnitude() > kNothing;
    };
    std::vector<double> at;
    if (bent(m_first, m_ends[0])) {
      at.push_back(foot(0.0));
    }
    if (bent(m_last, m_ends[1])) {
      at.push_back(foot(m_length));
    }
    if (m_first.rest.Magnitude() > kNothing) {
      at.push_back(foot(m_first.reach));
    }
    if (m_last.rest.Magnitude() > kNothing) {
      at.push_back(foot(m_length - m_last.reach));
    }
    return at;
  }

  gp_Pnt at(double s) const {
    const double there = station(s);
    gp_Pnt point;
    if (there < 0.0 && m_first.shift > 0.0) {
      point = past(m_first, m_ends[0], -there);
    } else if (there > m_length && m_last.shift > 0.0) {
      point = past(m_last, m_ends[1], there - m_length);
    } else {
      point = lawful(m_spec, m_chain, m_link, std::clamp(there, 0.0, m_length), m_side);
    }
    // Nothing of a corner's rest is left at the edge's other end, where the
    // next corner has its own.
    const double from = station(0.0);
    const double to = station(m_length);
    if (m_first.reach > 0.0) {
      point.Translate(m_first.rest * fading(there - from, std::min(m_first.reach, to) - from));
    }
    if (m_last.reach > 0.0) {
      point.Translate(m_last.rest * fading(to - there, to - std::max(m_length - m_last.reach, from)));
    }
    return point;
  }

private:
  // Past the edge's end: on as the border ran, bent to the corner's point.
  static gp_Pnt past(const Meeting& meeting, const gp_Pnt& end, double by) {
    const double x = by / meeting.shift;
    const gp_Vec straight = meeting.slope * meeting.shift;
    return end.Translated(straight * x + (gp_Vec(end, meeting.target) - straight) * (x * x));
  }

  const RuledSpec& m_spec;
  const RailChain& m_chain;
  const Link& m_link;
  double m_side;
  double m_length;
  const Meeting& m_first;
  const Meeting& m_last;
  double m_first_to; // mm from its end: how far the lean of each corner goes
  double m_last_to;
  std::array<gp_Pnt, 2> m_ends;
};

// A strip off an edge between two lengths along it, `side` 1 or -1.
occ::handle<Geom_BSplineSurface> strip(const RuledSpec& spec, const RailChain& chain, const Link& link,
                                       const FarBorder& border, double from, double to) {
  const double length = link.rail->length();
  detail::FitSpec fit;
  fit.u1 = from;
  fit.u2 = to;
  fit.v_degree = 1;
  // Smooth laws are level where their pieces meet: once differentiable.
  const auto add_break = [&](double s) {
    if (s > from + 1.0e-7 * length && s < to - 1.0e-7 * length &&
        std::none_of(fit.u_breaks.begin(), fit.u_breaks.end(),
                     [&](const detail::SplineBreak& knot) { return std::abs(knot.at - s) < 1.0e-7 * length; })) {
      fit.u_breaks.push_back({s, 1});
    }
  };
  for (const std::optional<Law>* law : {&spec.distance_law, &spec.angle_law}) {
    if (*law) {
      for (const LawPoint& point : (*law)->points) {
        add_break(border.foot(point.at * chain.length - link.start));
      }
    }
  }
  for (const double s : border.joints()) {
    add_break(s);
  }
  std::sort(fit.u_breaks.begin(), fit.u_breaks.end(),
            [](const detail::SplineBreak& a, const detail::SplineBreak& b) { return a.at < b.at; });
  const occ::handle<Geom_BSplineSurface> made =
      detail::fitted_surface(
          fit,
          [&](double s, double w) {
            const gp_Pnt point = link.rail->at(s).point;
            return w == 0.0 ? point : point.Translated(gp_Vec(point, border.at(s)) * w);
          },
          "ruled surface")
          .surface;
  // Its lines may not cross: the normal keeps its side from the edge to
  // the far end (along a straight line it changes in proportion).
  for (int k = 1; k < made->NbUKnots(); ++k) {
    for (int i = 0; i <= 8; ++i) {
      const double a = made->UKnot(k);
      const double u = a + (made->UKnot(k + 1) - a) * i / 8.0;
      gp_Pnt p;
      gp_Vec du0, dv0, du1, dv1;
      made->D1(u, 0.0, p, du0, dv0);
      made->D1(u, 1.0, p, du1, dv1);
      const gp_Vec near = du0.Crossed(dv0);
      const gp_Vec far = du1.Crossed(dv1);
      if (!(near.Magnitude() > 1.0e-6 * dv0.Magnitude())) {
        throw std::invalid_argument("ruled surface: the direction runs along an edge");
      }
      if (!(far.Dot(near) > 1.0e-6 * near.SquareMagnitude())) {
        const std::string text =
            "ruled surface: the strip would fold over itself: it is wider there than the edges' curve or corner allows";
        throw std::invalid_argument(
            placed_error(text, text + ", at " + std::to_string(u) + " mm along its edge", {point_place(p)}));
      }
    }
  }
  return made;
}

// Refuses strips that would lie open along the line they share at a
// corner: both are straight there, so their ends tell.
void check_meeting(const Geom_BSplineSurface& before, const Geom_BSplineSurface& after) {
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  before.Bounds(u1, u2, v1, v2);
  const double end = u2;
  after.Bounds(u1, u2, v1, v2);
  for (const double v : {v1, v2}) {
    const gp_Pnt p = before.Value(end, v);
    const double gap = p.Distance(after.Value(u1, v));
    if (!(gap <= kMeet)) {
      const std::string text = "ruled surface: the strips do not meet at a corner with these widths and angles; use "
                               "round corners, or change the width or the angle there";
      throw std::invalid_argument(
          placed_error(text, text + "; they stay " + std::to_string(gap) + " mm apart", {point_place(p)}));
    }
  }
}

// Where along an edge its strip is cut: where a law in proportion bends.
std::vector<double> cuts(const RuledSpec& spec, const RailChain& chain, const Link& link, const FarBorder& border) {
  const double length = link.rail->length();
  std::vector<double> at{0.0};
  for (const double bend : law_bends(spec, chain, link)) {
    const double s = border.foot(bend);
    if (s > 1.0e-5 * length && s < (1.0 - 1.0e-5) * length) {
      at.push_back(s);
    }
  }
  // A strip round to its own start is two faces, which can meet there.
  if (link.halved && at.size() == 1) {
    at.push_back(0.5 * length);
  }
  at.push_back(length);
  std::sort(at.begin(), at.end());
  return at;
}

} // namespace

ShapePtr detail::law_extension(const Shape& body, const RuledSpec& spec) {
  if (spec.distance_law) {
    spec.distance_law->check("ruled surface: the width");
    for (const LawPoint& point : spec.distance_law->points) {
      if (!(point.value > 0.0)) {
        throw std::invalid_argument("ruled surface: the width must be greater than zero at every position");
      }
    }
  }
  if (spec.angle_law) {
    spec.angle_law->check("ruled surface: the angle");
    if (spec.mode != RuledMode::Angle) {
      throw std::invalid_argument("ruled surface: an angle that changes along the edges is for the angle mode");
    }
  }
  return detail::run("ruled surface", [&] {
    const ShapePtr copy = detail::working_copy(body);
    const std::vector<int> picked = detail::sheet_edges(*copy, spec.edges, spec.openings);
    const detail::EdgeFaces edge_faces(*copy);
    int beside = -1;
    if (!spec.face.empty()) {
      beside = detail::resolve_faces(*copy, {spec.face}, "face").front();
    }
    std::vector<std::pair<TopoDS_Shape, std::string>> faces;
    const auto chains = detail::edge_chains(*copy, picked);
    for (const auto& order : chains) {
      RailChain chain = rail_chain(*copy, order, spec, edge_faces, beside, picked);
      if (chain.closed) {
        check_closed(spec.distance_law, "the width");
        check_closed(spec.angle_law, "the angle");
      }
      for (const Link& link : chain.links) {
        check_direction(spec, link);
      }
      const std::size_t count = chain.links.size();
      if (count == 1 && chain.closed && (spec.distance_law || spec.angle_law)) {
        // One closed edge: a corner where it closes, or none.
        const Rail& rail = *chain.links.front().rail;
        const Rail::Place end = rail.at(rail.length());
        const Rail::Place begin = rail.at(0.0);
        chain.links.front().halved =
            std::min(end.tangent.Dot(begin.tangent), end.normal.Dot(begin.normal)) < 1.0 - kSameWay;
      }
      std::vector<std::size_t> mitred; // the edges whose end is a mitre
      for (std::size_t i = 0; (count > 1 || chain.links.front().halved) && i + (chain.closed ? 0 : 1) < count; ++i) {
        Link& before = chain.links[i];
        Link& after = chain.links[(i + 1) % count];
        const double share = i + 1 < count ? after.start / chain.length : 1.0;
        const Rail::Place end = before.rail->at(before.rail->length());
        const Rail::Place begin = after.rail->at(0.0);
        const gp_Vec d1 = direction(spec, end, share);
        const gp_Vec d2 = direction(spec, begin, i + 1 < count ? share : 0.0);
        const double cosine = std::clamp(gp_Dir(d1).Dot(gp_Dir(d2)), -1.0, 1.0);
        if (cosine < -1.0 + 1.0e-6) {
          throw std::invalid_argument("ruled surface: the strips turn back on each other at a corner");
        }
        if (cosine > 1.0 - kSameWay || spec.corners == RuledCorners::Mitre) {
          const double width = law_at(spec.distance_law, spec.distance, share);
          mitre(spec, chain, before, end, d1, after, begin, d2, width, 1.0);
          mitred.push_back(i);
          if (spec.both_sides) {
            mitre(spec, chain, before, end, d1.Reversed(), after, begin, d2.Reversed(), width, -1.0);
          }
          continue;
        }
        // A sector turned about the corner from one strip's end to the
        // other's, on each side.
        const gp_Pnt corner = BRep_Tool::Pnt(before.end);
        const double width = law_at(spec.distance_law, spec.distance, share);
        const std::string vertex = copy->vertex_name(copy->vertex_index(before.end));
        for (const double side : {1.0, -1.0}) {
          if (side < 0.0 && !spec.both_sides) {
            continue;
          }
          const TopoDS_Edge radius =
              BRepBuilderAPI_MakeEdge(corner, corner.Translated(gp_Vec(gp_Dir(d1)) * (side * width))).Edge();
          BRepPrimAPI_MakeRevol sector(radius, gp_Ax1(corner, gp_Dir(d1.Crossed(d2))), std::acos(cosine));
          if (!sector.IsDone()) {
            throw std::runtime_error("ruled surface: a round corner could not be built");
          }
          for (TopExp_Explorer f(sector.Shape(), TopAbs_FACE); f.More(); f.Next()) {
            faces.emplace_back(f.Current(),
                               face_name(spec.feature, side > 0.0 ? "corner" : "opposite_corner", vertex));
          }
        }
      }
      // Each side's strips at both ends of its edges.
      std::vector<std::array<std::array<occ::handle<Geom_BSplineSurface>, 2>, 2>> ends(count);
      for (std::size_t i = 0; i < count; ++i) {
        const Link& link = chain.links[i];
        // A free edge has no name: the strip is named after its face.
        const std::string& edge = copy->edge_name(link.edge);
        const std::string& source = edge.empty() ? detail::primary_name(*copy, link.face) : edge;
        for (const double side : {1.0, -1.0}) {
          if (side < 0.0 && !spec.both_sides) {
            continue;
          }
          const FarBorder border(spec, chain, link, side);
          const std::vector<double> at = cuts(spec, chain, link, border);
          for (std::size_t k = 0; k + 1 < at.size(); ++k) {
            const occ::handle<Geom_BSplineSurface> made = strip(spec, chain, link, border, at[k], at[k + 1]);
            if (k == 0) {
              ends[i][of_side(side)][0] = made;
            }
            ends[i][of_side(side)][1] = made;
            faces.emplace_back(detail::whole_face(made, "ruled surface"),
                               face_name(spec.feature, side > 0.0 ? "ruled" : "opposite", source));
          }
        }
      }
      for (const std::size_t i : mitred) {
        for (const std::size_t side : {0, 1}) {
          if (!ends[i][side][1].IsNull()) {
            check_meeting(*ends[i][side][1], *ends[(i + 1) % count][side][0]);
          }
        }
      }
    }
    return detail::sewn_faces(faces, static_cast<int>(chains.size()), "ruled surface");
  });
}

} // namespace mitcad::geometry
