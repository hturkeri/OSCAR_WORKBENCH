// SPDX-License-Identifier: MIT
// Ruled Surface with a length law, an angle law or a strip on both sides
// of its chain (surface_offsets.hpp).

#include <algorithm>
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

// How a strip's lines lean at an end of an edge to meet the neighbour's,
// as shares of the width: along the edge, which changes neither their
// length square to the edge nor their angle and fades to the edge's other
// end; and, where the faces beside the two edges differ at the corner, by
// a rest that fades within twice the width.
struct Lean {
  double along = 0.0;
  gp_Vec rest;
  double reach = 0.0; // mm

  double fading(double from_end) const {
    const double x = std::clamp(1.0 - from_end / reach, 0.0, 1.0);
    return x * x * (3.0 - 2.0 * x);
  }
};

// An edge of a chain, its rail and where it starts along the chain.
struct Link {
  int edge = -1;
  int face = -1;
  std::unique_ptr<Rail> rail;
  double start = 0.0;
  Lean first;
  Lean last;
  TopoDS_Vertex end; // where the chain leaves it
};

struct RailChain {
  std::vector<Link> links;
  double length = 0.0;
  bool closed = false;
};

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
  const bool back = (left < 0.0) != spec.reverse_laws;
  if (back && !lone_loop) {
    std::vector<std::pair<int, TopoDS_Vertex>> other;
    for (std::size_t i = order.size(); i-- > 0;) {
      other.emplace_back(order[i].first, start_of(order[i]));
    }
    order = std::move(other);
  }
  if (chain.closed) {
    // From the first edge given.
    for (const int e : picked) {
      const auto found = std::find_if(order.begin(), order.end(), [&](const auto& link) { return link.first == e; });
      if (found != order.end()) {
        std::rotate(order.begin(), found, order.end());
        break;
      }
    }
  }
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

// Leans the last line of the strip off one edge and the first line of the
// next edge's until they are one: along their edges where that is enough
// (both edges on one smooth face).
void mitre(Link& before, const gp_Vec& t1, const gp_Vec& d1, Link& after, const gp_Vec& t2, const gp_Vec& d2,
           double width) {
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
  before.last.along = a;
  before.last.rest = common - d1 - t1 * a;
  after.first.along = b;
  after.first.rest = common - d2 - t2 * b;
  if (std::max(before.last.rest.Magnitude(), after.first.rest.Magnitude()) > 1.0e-9) {
    before.last.reach = std::min(2.0 * width, before.rail->length());
    after.first.reach = std::min(2.0 * width, after.rail->length());
  }
}

// A strip off an edge between two lengths along it, `side` 1 or -1.
occ::handle<Geom_BSplineSurface> strip(const RuledSpec& spec, const RailChain& chain, const Link& link, double from,
                                       double to, double side) {
  const double length = link.rail->length();
  const auto width = [&](double s) {
    return law_at(spec.distance_law, spec.distance, std::min(1.0, (link.start + s) / chain.length));
  };
  detail::FitSpec fit;
  fit.u1 = from;
  fit.u2 = to;
  fit.v_degree = 1;
  // Smooth laws are level where their pieces meet: once differentiable.
  const auto add_breaks = [&](const std::optional<Law>& law) {
    if (!law) {
      return;
    }
    for (const LawPoint& point : law->points) {
      const double s = point.at * chain.length - link.start;
      if (s > from + 1.0e-7 * length && s < to - 1.0e-7 * length &&
          std::none_of(fit.u_breaks.begin(), fit.u_breaks.end(),
                       [&](const detail::SplineBreak& knot) { return std::abs(knot.at - s) < 1.0e-7 * length; })) {
        fit.u_breaks.push_back({s, 1});
      }
    }
    std::sort(fit.u_breaks.begin(), fit.u_breaks.end(),
              [](const detail::SplineBreak& a, const detail::SplineBreak& b) { return a.at < b.at; });
  };
  add_breaks(spec.distance_law);
  add_breaks(spec.angle_law);
  const auto leaning = [&](const Rail::Place& place, double s) {
    const double x = s / length;
    gp_Vec lean = place.tangent * (link.first.along * (1.0 - x) + link.last.along * x);
    if (link.first.reach > 0.0) {
      lean += link.first.rest * link.first.fading(s);
    }
    if (link.last.reach > 0.0) {
      lean += link.last.rest * link.last.fading(length - s);
    }
    return lean;
  };
  const occ::handle<Geom_BSplineSurface> made =
      detail::fitted_surface(
          fit,
          [&](double s, double w) {
            const Rail::Place place = link.rail->at(s);
            if (w == 0.0) {
              return place.point;
            }
            const gp_Vec d =
                direction(spec, place, std::min(1.0, (link.start + s) / chain.length)) + leaning(place, s);
            return place.point.Translated(d * (side * width(s) * w));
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

// Where along an edge a law in proportion bends.
std::vector<double> bends(const RuledSpec& spec, const RailChain& chain, const Link& link) {
  const double length = link.rail->length();
  std::vector<double> at{0.0};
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
      const std::size_t count = chain.links.size();
      for (std::size_t i = 0; count > 1 && i + (chain.closed ? 0 : 1) < count; ++i) {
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
          mitre(before, end.tangent, d1, after, begin.tangent, d2, width);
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
      for (const Link& link : chain.links) {
        // A free edge has no name: the strip is named after its face.
        const std::string& edge = copy->edge_name(link.edge);
        const std::string& source = edge.empty() ? detail::primary_name(*copy, link.face) : edge;
        const std::vector<double> at = bends(spec, chain, link);
        for (std::size_t k = 0; k + 1 < at.size(); ++k) {
          faces.emplace_back(detail::whole_face(strip(spec, chain, link, at[k], at[k + 1], 1.0), "ruled surface"),
                             face_name(spec.feature, "ruled", source));
          if (spec.both_sides) {
            faces.emplace_back(detail::whole_face(strip(spec, chain, link, at[k], at[k + 1], -1.0), "ruled surface"),
                               face_name(spec.feature, "opposite", source));
          }
        }
      }
    }
    return detail::sewn_faces(faces, static_cast<int>(chains.size()), "ruled surface");
  });
}

} // namespace mitcad::geometry
