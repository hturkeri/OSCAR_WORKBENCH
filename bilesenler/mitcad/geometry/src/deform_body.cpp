// SPDX-License-Identifier: MIT
#include "mitcad/geometry/deform_body.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <limits>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>

#include <BRepBndLib.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepClass3d_SolidClassifier.hxx>
#include <BRepClass_FaceClassifier.hxx>
#include <BRepGProp.hxx>
#include <BRepLib.hxx>
#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GProp_GProps.hxx>
#include <Geom2d_Curve.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomAbs_SurfaceType.hxx>
#include <GeomAdaptor_Curve.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_Curve.hxx>
#include <Geom_Line.hxx>
#include <Geom_Plane.hxx>
#include <Geom_Surface.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_DataMap.hxx>
#include <Precision.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Ax3.hxx>
#include <gp_Trsf.hxx>

#include "face_select.hpp"
#include "history.hpp"
#include "self_crossing.hpp"
#include "smooth_fit.hpp"
#include "util.hpp"

namespace mitcad::geometry {
namespace {

using Kind = Deformation::Kind;

constexpr double kInfinite = std::numeric_limits<double>::infinity();
// What a fit is asked for (looser where the deformation sets in at a
// distance, whose edge no knots follow), and the most patches it may take.
constexpr double kFitTolerance = 5.0e-6;
constexpr double kLocalFitTolerance = 4.0e-5;
constexpr int kMostPatches = 160;
// Space folds over where a small volume becomes less than this times itself.
constexpr double kFolded = 1.0e-3;
// Points that lay closer are not looked at for a crossing (mm).
constexpr double kLeastApart = 0.01;

std::string number(double value) {
  char text[32];
  std::snprintf(text, sizeof text, "%.5g", value);
  return text;
}

// An error with its places; its detail, which agents read alone, says the
// words too.
std::string worded(const std::string& words, const std::string& detail, const std::vector<ErrorPlace>& places) {
  return placed_error(words, words + " (" + detail + ")", places);
}

// 0 to 1 with no slope and no curvature at both ends.
double eased(double t) {
  t = std::clamp(t, 0.0, 1.0);
  return t * t * t * (10.0 + t * (6.0 * t - 15.0));
}

double share(PullFalloff falloff, double t) {
  if (t >= 1.0) {
    return 0.0;
  }
  switch (falloff) {
  case PullFalloff::Round: {
    const double rest = 1.0 - t * t * t * t;
    return rest * rest * rest;
  }
  case PullFalloff::Sharp:
    return std::pow(1.0 - t * t, 8);
  case PullFalloff::Smooth:
    break;
  }
  return 1.0 - eased(t);
}

// The steepest a falloff is, over its radius.
double steepest(PullFalloff falloff) {
  switch (falloff) {
  case PullFalloff::Round:
    return 2.3947; // at t^4 = 3/11
  case PullFalloff::Sharp:
    return 2.5487; // at t^2 = 1/15
  case PullFalloff::Smooth:
    break;
  }
  return 1.875; // at the middle
}

const char* kind_name(Kind kind) {
  switch (kind) {
  case Kind::Pull:
    return "pull";
  case Kind::Bend:
    return "bend";
  case Kind::Twist:
    return "twist";
  case Kind::Taper:
    return "taper";
  case Kind::Stretch:
    return "stretch";
  }
  return "deformation";
}

// A tight box of a shape seen in a frame's coordinates.
struct Box {
  std::array<double, 3> low{kInfinite, kInfinite, kInfinite};
  std::array<double, 3> high{-kInfinite, -kInfinite, -kInfinite};

  static Box of(const TopoDS_Shape& shape, const gp_Trsf& to_frame) {
    Bnd_Box bounds;
    BRepBndLib::AddOptimal(shape.Moved(TopLoc_Location(to_frame)), bounds, false, false);
    Box box;
    if (!bounds.IsVoid()) {
      bounds.SetGap(0.0);
      bounds.Get(box.low[0], box.low[1], box.low[2], box.high[0], box.high[1], box.high[2]);
    }
    return box;
  }
  double distance(const gp_Pnt& p) const {
    double sum = 0.0;
    for (int i = 0; i < 3; ++i) {
      const auto k = static_cast<std::size_t>(i);
      const double off = std::max({low[k] - p.Coord(i + 1), p.Coord(i + 1) - high[k], 0.0});
      sum += off * off;
    }
    return std::sqrt(sum);
  }
};

// The deformation of space for one body.
class SpaceMap {
public:
  SpaceMap(const Deformation& deformation, const TopoDS_Shape& body) : m_is(deformation) {
    m_model_box = Box::of(body, gp_Trsf());
    for (std::size_t i = 0; i < 3; ++i) {
      m_size = std::max(m_size, m_model_box.high[i] - m_model_box.low[i]);
    }
    m_step = 1.0e-5 * m_size;
    for (const PulledPoint& pull : m_is.pulls) {
      m_step = std::min(m_step, 2.0e-4 * pull.radius);
    }
    for (const KeptBox& kept : m_is.kept) {
      m_step = std::min(m_step, 2.0e-4 * kept.transition);
    }
    if (!(m_size > 0.0) || !std::isfinite(m_size)) {
      throw std::invalid_argument("the body has no size");
    }
    if (m_is.kind == Kind::Pull) {
      return;
    }
    const gp_Dir along = m_is.axis.Direction();
    if (m_is.kind == Kind::Bend) {
      if (!m_is.toward) {
        throw std::invalid_argument("a bend needs the direction it turns toward");
      }
      const gp_Vec across = gp_Vec(*m_is.toward) - gp_Vec(along) * gp_Vec(*m_is.toward).Dot(gp_Vec(along));
      if (across.Magnitude() < 1.0e-6) {
        throw std::invalid_argument("the direction the bend turns toward runs along its axis; pick one across it");
      }
      m_frame = gp_Ax3(m_is.axis.Location(), along, gp_Dir(across));
    } else {
      m_frame = gp_Ax3(m_is.axis.Location(), along);
    }
    m_to_frame.SetTransformation(m_frame);
    const Box box = Box::of(body, m_to_frame);
    const double slack = 1.0e-6 * std::max(1.0, m_size);
    m_from = m_is.range ? (*m_is.range)[0] : box.low[2];
    m_to = m_is.range ? (*m_is.range)[1] : box.high[2];
    if (!(m_to - m_from > slack)) {
      throw std::invalid_argument(m_is.range ? "the range along the axis must have a length, its start before its end"
                                             : "the body has no length along the axis");
    }
    if (m_to < box.low[2] - slack || m_from > box.high[2] + slack) {
      throw std::invalid_argument("the range along the axis does not reach the body");
    }
    m_start_inside = m_from > box.low[2] + slack;
    m_end_inside = m_to < box.high[2] - slack;
    m_step = std::min(m_step, 2.0e-4 * (m_to - m_from));
    m_inner = m_is.amount < 0.0 ? -box.low[0] : box.high[0];
    m_seen_box = box;
    if ((m_start_inside || m_end_inside) && !m_is.smooth && m_is.kind != Kind::Bend) {
      const std::string kind = kind_name(m_is.kind);
      throw std::invalid_argument(
          worded("the range " + std::string(m_start_inside ? "starts" : "ends") + " inside the body, where an even " +
                           kind + " would crease the faces; make the " + kind +
                           " smooth, or let the range reach past the body",
                       "the body runs from " + number(box.low[2]) + " to " + number(box.high[2]) +
                           " mm along the axis, the range from " + number(m_from) + " to " + number(m_to) + " mm",
                       {}));
    }
  }

  double size() const { return m_size; }

  gp_Pnt operator()(const gp_Pnt& p) const {
    const double free = freedom(p);
    if (free <= 0.0) {
      return p;
    }
    const gp_Pnt to = m_is.kind == Kind::Pull ? pulled(p) : along_axis(p);
    return free >= 1.0 ? to : p.Translated(gp_Vec(p, to) * free);
  }

  // The images of the axes' directions, by differences.
  std::array<gp_Vec, 3> derivative(const gp_Pnt& p) const {
    const double h = m_step;
    std::array<gp_Vec, 3> out;
    const std::array<gp_Vec, 3> axes{gp_Vec(h, 0, 0), gp_Vec(0, h, 0), gp_Vec(0, 0, h)};
    for (std::size_t i = 0; i < 3; ++i) {
      out[i] = gp_Vec((*this)(p.Translated(-axes[i])), (*this)(p.Translated(axes[i]))) / (2.0 * h);
    }
    return out;
  }
  // What a small volume at the point becomes times: 0 or less where space
  // folds over.
  double volume_ratio(const gp_Pnt& p) const {
    const auto d = derivative(p);
    return d[0].Dot(d[1].Crossed(d[2]));
  }
  double stretch(const gp_Pnt& p) const {
    const auto d = derivative(p);
    return std::max({d[0].Magnitude(), d[1].Magnitude(), d[2].Magnitude()});
  }

  // How the map moves a face or an edge as a whole, where it does: one
  // that the pulls or the range do not reach, or that lies in a plane
  // square to the axis the map turns.
  std::optional<gp_Trsf> rigid(const TopoDS_Shape& part) const {
    const Box box = Box::of(part, gp_Trsf());
    const double slack = 1.0e-7 * std::max(1.0, m_size);
    for (const KeptBox& kept : m_is.kept) {
      bool inside = true;
      double nearest = 0.0;
      for (int i = 0; i < 3; ++i) {
        const auto k = static_cast<std::size_t>(i);
        inside = inside && box.low[k] >= kept.low.Coord(i + 1) - slack && box.high[k] <= kept.high.Coord(i + 1) + slack;
        nearest = std::max({nearest, box.low[k] - kept.high.Coord(i + 1), kept.low.Coord(i + 1) - box.high[k]});
      }
      if (inside) {
        return gp_Trsf();
      }
      if (nearest < kept.transition) {
        return std::nullopt;
      }
    }
    if (m_is.kind == Kind::Pull) {
      for (const PulledPoint& pull : m_is.pulls) {
        if (box.distance(pull.point) < pull.radius) {
          return std::nullopt;
        }
      }
      return gp_Trsf();
    }
    const Box seen = Box::of(part, m_to_frame);
    const bool level = seen.high[2] - seen.low[2] <= slack;
    if (m_start_inside && seen.high[2] <= m_from + slack) {
      return gp_Trsf();
    }
    const bool behind = m_end_inside && seen.low[2] >= m_to - slack;
    if ((!level && !behind) || (m_is.kind == Kind::Taper)) {
      return std::nullopt;
    }
    return section(level ? 0.5 * (seen.low[2] + seen.high[2]) : m_to);
  }

  // Whether no two points of the body can come together, told without a
  // look at them: the pulls together are less steep than space itself, or
  // the bend goes round a body thinner than its radius, by no more than half
  // a turn or past itself.
  bool one_to_one() const {
    if (!m_is.kept.empty()) {
      return false;
    }
    switch (m_is.kind) {
    case Kind::Pull: {
      double steep = 0.0;
      for (const PulledPoint& pull : m_is.pulls) {
        steep += steepest(pull.falloff) * pull.offset.Magnitude() / pull.radius;
      }
      return steep < 1.0 - 2.0 * kFolded;
    }
    case Kind::Bend: {
      const double sharpest = std::abs(m_is.amount) * (m_is.smooth ? 1.875 : 1.0) / (m_to - m_from);
      return m_inner * sharpest < 1.0 - 2.0 * kFolded && (std::abs(m_is.amount) <= M_PI || bent_box_is_clear());
    }
    case Kind::Stretch:
      return !m_is.smooth || (1.0 - m_is.amount) * 1.875 < 1.0 - 2.0 * kFolded;
    default:
      return true;
    }
  }

  // The size of the smallest thing the map does: infinite where it takes the
  // whole body alike.
  double smallest() const {
    double size = m_start_inside || m_end_inside ? m_to - m_from : kInfinite;
    for (const PulledPoint& pull : m_is.pulls) {
      size = std::min(size, pull.radius);
    }
    for (const KeptBox& kept : m_is.kept) {
      size = std::min(size, kept.transition);
    }
    return size;
  }

  // The size of the smallest thing the map does within `reach` of the point:
  // infinite where it does nothing by itself there.
  double scale_within(const gp_Pnt& p, double reach) const {
    double size = kInfinite;
    for (const PulledPoint& pull : m_is.pulls) {
      if (p.Distance(pull.point) < pull.radius + reach) {
        size = std::min(size, pull.radius);
      }
    }
    for (const KeptBox& kept : m_is.kept) {
      const double off = outside(kept, p);
      if (off > -reach && off < kept.transition + reach) {
        size = std::min(size, 2.0 * kept.transition);
      }
    }
    if (m_start_inside || m_end_inside) {
      const double a = p.Transformed(m_to_frame).Z();
      if (a > m_from - reach && a < m_to + reach) {
        size = std::min(size, 2.0 * (m_to - m_from));
      }
    }
    return size;
  }

  // How long a patch may be at the point (mm).
  double local_size(const gp_Pnt& p) const {
    double size = kInfinite;
    for (const PulledPoint& pull : m_is.pulls) {
      if (p.Distance(pull.point) < 1.15 * pull.radius) {
        size = std::min(size, 0.35 * pull.radius);
      }
    }
    for (const KeptBox& kept : m_is.kept) {
      const double off = outside(kept, p);
      if (off > -kept.transition && off < 2.0 * kept.transition) {
        size = std::min(size, 0.5 * kept.transition);
      }
    }
    if (m_start_inside || m_end_inside) {
      const double a = p.Transformed(m_to_frame).Z();
      if (a > m_from - 0.2 * (m_to - m_from) && a < m_to + 0.2 * (m_to - m_from)) {
        size = std::min(size, 0.3 * (m_to - m_from));
      }
    }
    return size;
  }
  bool local() const { return m_is.kind == Kind::Pull || !m_is.kept.empty() || m_start_inside || m_end_inside; }

  // Whether so many steps across the body see all of what the map does.
  bool even_enough(int steps) const {
    return !local() || (m_is.kind != Kind::Pull && m_is.kept.empty() && m_size / steps < 0.2 * (m_to - m_from));
  }

  // Points the fold check must not step over: round each pulled point and
  // in the skin of each kept box.
  std::vector<gp_Pnt> critical() const {
    std::vector<gp_Pnt> points;
    for (const PulledPoint& pull : m_is.pulls) {
      for (int i = 0; i <= 12; ++i) {
        for (int j = 0; j < 12; ++j) {
          for (int k = 0; k < 8; ++k) {
            const double lat = test_angle(k, 8) - 0.5 * M_PI;
            const double lon = 2.0 * test_angle(j, 12);
            const double r = pull.radius * i / 12.0;
            points.push_back(pull.point.Translated(
                gp_Vec(std::cos(lat) * std::cos(lon), std::cos(lat) * std::sin(lon), std::sin(lat)) * r));
          }
        }
      }
    }
    for (const KeptBox& kept : m_is.kept) {
      constexpr int kSteps = 12;
      for (int i = 0; i <= kSteps; ++i) {
        for (int j = 0; j <= kSteps; ++j) {
          for (int k = 0; k <= kSteps; ++k) {
            const std::array<int, 3> at{i, j, k};
            gp_Pnt p;
            for (int c = 0; c < 3; ++c) {
              const double low = kept.low.Coord(c + 1) - kept.transition;
              const double high = kept.high.Coord(c + 1) + kept.transition;
              p.SetCoord(c + 1, low + (high - low) * at[static_cast<std::size_t>(c)] / kSteps);
            }
            points.push_back(p);
          }
        }
      }
    }
    return points;
  }
  const std::vector<PulledPoint>& pulls() const { return m_is.pulls; }
  const Box& model_box() const { return m_model_box; }

  // Where the map bends sharper along the axis than a smooth spline: the
  // positions of the ends of an even bend inside the body.
  std::vector<double> kinks() const {
    std::vector<double> at;
    if (m_is.kind == Kind::Bend && !m_is.smooth) {
      if (m_start_inside) {
        at.push_back(m_from);
      }
      if (m_end_inside) {
        at.push_back(m_to);
      }
    }
    return at;
  }
  double along(const gp_Pnt& p) const { return p.Transformed(m_to_frame).Z(); }

  const char* name() const { return kind_name(m_is.kind); }

  // What the fold's refusal says.
  std::string fold_words() const {
    switch (m_is.kind) {
    case Kind::Bend:
      return "the bend folds the body over itself: the inside of the bend is thicker than its radius; bend by a "
             "smaller angle, over a longer range, or move the axis toward the inside";
    case Kind::Pull:
      return "the pull folds the body over itself; enlarge its radius or shorten its offset";
    default:
      return std::string("the ") + kind_name(m_is.kind) +
             " folds the body over itself where it sets in; use a smaller amount, a longer range or a wider transition";
    }
  }

  // What the refusal of a body that passes through itself says.
  std::string crossing_words() const {
    if (m_is.kind == Kind::Bend) {
      return "the bend brings parts of the body together so that they pass through each other; bend by a smaller angle, "
             "or over a longer range";
    }
    return std::string("the ") + kind_name(m_is.kind) +
           " brings parts of the body together so that they pass through each other; use a smaller amount";
  }

private:
  // Whether the body's box, bent by more than half a turn, passes clear of
  // itself: cut into slabs square to the axis, those more than half a turn
  // apart are held against each other in the plane of the bend (nearer ones
  // cannot meet while the body is thinner than the bend's radius).
  bool bent_box_is_clear() const {
    constexpr int kSlabs = 120;
    struct Slab {
      double from = 0.0, to = 0.0; // the bend's angle
      std::array<gp_XY, 4> corners;
    };
    std::vector<double> cuts;
    if (m_start_inside) {
      cuts.push_back(m_seen_box.low[2]);
    }
    for (int i = 0; i <= kSlabs; ++i) {
      cuts.push_back(m_from + (m_to - m_from) * i / kSlabs);
    }
    if (m_end_inside) {
      cuts.push_back(m_seen_box.high[2]);
    }
    std::vector<Slab> slabs;
    double widest = 0.0;
    for (std::size_t i = 0; i + 1 < cuts.size(); ++i) {
      const std::array<double, 3> a = bent(cuts[i]);
      const std::array<double, 3> b = bent(cuts[i + 1]);
      const auto place = [&](const std::array<double, 3>& axis, double x) {
        return gp_XY(axis[1] + x * std::cos(axis[2]), axis[0] - x * std::sin(axis[2]));
      };
      slabs.push_back({std::abs(a[2]), std::abs(b[2]),
                       {place(a, m_seen_box.low[0]), place(a, m_seen_box.high[0]), place(b, m_seen_box.high[0]),
                        place(b, m_seen_box.low[0])}});
      if (std::abs(b[2] - a[2]) > 0.0) {
        for (const double x : {m_seen_box.low[0], m_seen_box.high[0]}) {
          widest = std::max(widest, place(a, x).Subtracted(place(b, x)).Modulus() * std::abs(b[2] - a[2]));
        }
      }
    }
    // What a slab's round sides stand off its corners' quadrangle, at most.
    const double margin = 2.0 * widest + 1.0e-6 * m_size;
    const auto apart = [&](const Slab& one, const Slab& other) {
      for (const Slab* of : {&one, &other}) {
        for (std::size_t k = 0; k < 4; ++k) {
          const gp_XY side = of->corners[(k + 1) % 4] - of->corners[k];
          const double length = side.Modulus();
          if (length < 1.0e-12) {
            continue;
          }
          const gp_XY n(side.Y() / length, -side.X() / length);
          std::array<double, 2> low{kInfinite, kInfinite}, high{-kInfinite, -kInfinite};
          for (std::size_t c = 0; c < 4; ++c) {
            low[0] = std::min(low[0], n.Dot(one.corners[c]));
            high[0] = std::max(high[0], n.Dot(one.corners[c]));
            low[1] = std::min(low[1], n.Dot(other.corners[c]));
            high[1] = std::max(high[1], n.Dot(other.corners[c]));
          }
          if (low[1] - high[0] > margin || low[0] - high[1] > margin) {
            return true;
          }
        }
      }
      return false;
    };
    for (std::size_t i = 0; i < slabs.size(); ++i) {
      for (std::size_t j = i + 1; j < slabs.size(); ++j) {
        if (slabs[j].to - slabs[i].from > M_PI && !apart(slabs[i], slabs[j])) {
          return false;
        }
      }
    }
    return true;
  }

  static double test_angle(int i, int n) { return M_PI * (i + 0.5) / n; }

  // How far outside the box a point lies along the axis it is farthest out
  // on (negative inside).
  static double outside(const KeptBox& kept, const gp_Pnt& p) {
    double most = -kInfinite;
    for (int i = 1; i <= 3; ++i) {
      most = std::max({most, p.Coord(i) - kept.high.Coord(i), kept.low.Coord(i) - p.Coord(i)});
    }
    return most;
  }
  // 0 in a kept box, 1 past its transition.
  double freedom(const gp_Pnt& p) const {
    double free = 1.0;
    for (const KeptBox& kept : m_is.kept) {
      double still = 1.0;
      for (int i = 1; i <= 3; ++i) {
        const double off = std::max(p.Coord(i) - kept.high.Coord(i), kept.low.Coord(i) - p.Coord(i));
        still *= 1.0 - eased(off / kept.transition);
      }
      free *= 1.0 - still;
    }
    return free;
  }
  gp_Pnt pulled(const gp_Pnt& p) const {
    gp_Vec move(0.0, 0.0, 0.0);
    for (const PulledPoint& pull : m_is.pulls) {
      const double off = p.Distance(pull.point) / pull.radius;
      if (off < 1.0) {
        move += pull.offset * share(pull.falloff, off);
      }
    }
    return p.Translated(move);
  }

  // The share of the amount reached at a position along the axis.
  double reached(double a) const {
    const double t = (a - m_from) / (m_to - m_from);
    if (m_is.smooth) {
      return eased(t);
    }
    // An even one runs on beyond the body.
    const double low = m_start_inside ? 0.0 : -kInfinite;
    const double high = m_end_inside ? 1.0 : kInfinite;
    return std::clamp(t, low, high);
  }
  // The bent axis at a position: along it, across it (toward the bend),
  // and the angle there.
  std::array<double, 3> bent(double a) const {
    const double length = m_to - m_from;
    const double phi = m_is.amount;
    const double angle = phi * reached(a);
    if (!m_is.smooth) {
      const double r = length / phi;
      const double inside = angle * r; // the length bent so far
      const double rest = a - m_from - inside;
      return {m_from + r * std::sin(angle) + rest * std::cos(angle), r * (1.0 - std::cos(angle)) + rest * std::sin(angle),
              angle};
    }
    const double t = (a - m_from) / length;
    const double upto = std::clamp(t, 0.0, 1.0);
    double x = 0.0;
    double y = 0.0;
    // Gauss-Legendre over four parts.
    constexpr std::array<double, 5> nodes{0.1488743389816312, 0.4333953941292472, 0.6794095682990244,
                                          0.8650633666889845, 0.9739065285171717};
    constexpr std::array<double, 5> weights{0.2955242247147529, 0.2692667193099963, 0.2190863625159820,
                                            0.1494513491505806, 0.0666713443086881};
    constexpr int kParts = 4;
    for (int part = 0; part < kParts; ++part) {
      const double middle = upto * (part + 0.5) / kParts;
      const double half = upto * 0.5 / kParts;
      for (std::size_t i = 0; i < nodes.size(); ++i) {
        for (const double side : {-1.0, 1.0}) {
          const double at = phi * eased(middle + side * half * nodes[i]);
          x += weights[i] * half * std::cos(at);
          y += weights[i] * half * std::sin(at);
        }
      }
    }
    const double rest = a - m_from - upto * length;
    return {m_from + x * length + rest * std::cos(angle), y * length + rest * std::sin(angle), angle};
  }
  gp_Pnt along_axis(const gp_Pnt& p) const {
    gp_Pnt q = p.Transformed(m_to_frame);
    const double x = q.X();
    const double y = q.Y();
    const double a = q.Z();
    switch (m_is.kind) {
    case Kind::Bend: {
      const std::array<double, 3> axis = bent(a);
      q.SetCoord(axis[1] + x * std::cos(axis[2]), y, axis[0] - x * std::sin(axis[2]));
      break;
    }
    case Kind::Twist: {
      const double angle = m_is.amount * reached(a);
      q.SetCoord(x * std::cos(angle) - y * std::sin(angle), x * std::sin(angle) + y * std::cos(angle), a);
      break;
    }
    case Kind::Taper: {
      const double scale = 1.0 + (m_is.amount - 1.0) * reached(a);
      q.SetCoord(x * scale, y * scale, a);
      break;
    }
    case Kind::Stretch:
      q.SetZ(a + (m_is.amount - 1.0) * (m_to - m_from) * reached(a));
      break;
    case Kind::Pull:
      break;
    }
    return q.Transformed(m_to_frame.Inverted());
  }
  // How the plane square to the axis at a position moves.
  gp_Trsf section(double a) const {
    gp_Trsf within;
    switch (m_is.kind) {
    case Kind::Bend: {
      const std::array<double, 3> axis = bent(a);
      gp_Trsf turn;
      turn.SetRotation(gp_Ax1(gp_Pnt(0, 0, a), gp_Dir(0, 1, 0)), axis[2]);
      gp_Trsf move;
      move.SetTranslation(gp_Vec(axis[1], 0.0, axis[0] - a));
      within = move * turn;
      break;
    }
    case Kind::Twist:
      within.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), m_is.amount * reached(a));
      break;
    case Kind::Stretch:
      within.SetTranslation(gp_Vec(0.0, 0.0, (m_is.amount - 1.0) * (m_to - m_from) * reached(a)));
      break;
    default:
      break;
    }
    return m_to_frame.Inverted() * within * m_to_frame;
  }

  Deformation m_is;
  gp_Ax3 m_frame;
  gp_Trsf m_to_frame;
  double m_from = 0.0;
  double m_to = 1.0;
  bool m_start_inside = false;
  bool m_end_inside = false;
  double m_size = 0.0;
  double m_step = 0.0;  // of the differences
  double m_inner = 0.0; // (Bend) how far the body reaches toward its inside
  Box m_seen_box;       // the body in the frame's coordinates
  Box m_model_box;
};

[[noreturn]] void refuse_fold(const SpaceMap& map, const gp_Pnt& at) {
  throw std::invalid_argument(worded(map.fold_words(),
                                     "a small volume there becomes " + number(map.volume_ratio(at)) + " times itself",
                                     {point_place(at)}));
}

occ::handle<Geom_Surface> placed_surface(const TopoDS_Face& face) {
  TopLoc_Location location;
  const occ::handle<Geom_Surface> surface = BRep_Tool::Surface(face, location);
  if (surface.IsNull() || location.IsIdentity()) {
    return surface;
  }
  return occ::down_cast<Geom_Surface>(surface->Transformed(location.Transformation()));
}

// The places inside a curve's or surface's range where it is less than
// smooth, each with the derivatives that agree there.
template <class Count, class Intervals>
std::vector<detail::FitBreak> smoothness_breaks(double first, double last, Count&& count, Intervals&& intervals) {
  std::vector<detail::FitBreak> out;
  const auto add = [&](GeomAbs_Shape shape, int continuity) {
    const int n = count(shape);
    NCollection_Array1<double> at(1, n + 1);
    intervals(at, shape);
    for (int i = 2; i <= n; ++i) {
      const double t = at.Value(i);
      const bool known = std::any_of(out.begin(), out.end(), [&](const detail::FitBreak& b) {
        return std::abs(b.at - t) <= 1.0e-9 * (last - first);
      });
      if (!known) {
        out.push_back({t, continuity});
      }
    }
  };
  add(GeomAbs_C1, 0);
  add(GeomAbs_C2, 1);
  add(GeomAbs_C3, 2);
  add(GeomAbs_CN, 3);
  return out;
}

class Deformer {
public:
  Deformer(const Shape& body, const SpaceMap& map) : m_body(body), m_map(map) {}

  ShapePtr run() {
    prepare_faces();
    check_inside();
    prepare_vertices();
    prepare_edges();
    const TopoDS_Shape result = rebuilt(m_body.occt());
    regularity();
    if (!BRepCheck_Analyzer(result).IsValid()) {
      // (Said as what it is where parts of the body came together.)
      Shape broken(result, {});
      std::vector<int> whole;
      for (int f = 0; f < broken.face_count(); ++f) {
        if (BRepCheck_Analyzer(broken.face(f)).IsValid()) {
          whole.push_back(f); // (no other one can be cut into triangles)
        }
      }
      if (!whole.empty()) {
        check_crossing(broken, whole);
      }
      const std::optional<detail::CheckFinding> finding = detail::check_finding(result);
      throw std::invalid_argument(placed_error(
          "the deformed body is not valid: its faces cross each other or themselves; use a smaller deformation",
          "the deformed body is not valid" + (finding ? finding->text : std::string()), {}));
    }
    for (TopExp_Explorer it(result, TopAbs_SOLID); it.More(); it.Next()) {
      GProp_GProps volume;
      BRepGProp::VolumeProperties(it.Current(), volume);
      if (!(volume.Mass() > 0.0)) {
        throw std::invalid_argument("the deformation turns the body inside out");
      }
    }
    std::vector<Shape::NamedFace> names;
    for (int f = 0; f < m_body.face_count(); ++f) {
      names.push_back({m_faces[static_cast<std::size_t>(f)].made, m_body.face_names(f)});
    }
    auto shape = std::make_shared<Shape>(result, names);
    if (m_body.has_open_edge_names()) {
      std::vector<Shape::NamedOpenEdge> open = m_body.named_open_edges();
      for (Shape::NamedOpenEdge& named : open) {
        const int e = m_body.edge_index(named.edge);
        if (e >= 0) {
          named.edge = m_edges[static_cast<std::size_t>(e)].made;
        }
      }
      shape->set_open_edge_names(open);
    }
    check_crossing(*shape);
    if (m_deviation > 1.0e-4) {
      shape->add_info("The deformed faces lie within " + number(m_deviation) + " mm of the exact deformation");
    }
    return shape;
  }

private:
  struct FaceImage {
    occ::handle<Geom_Surface> surface;
    // Its curves on the surface are the old ones; a plane made anew has
    // none.
    bool same_parameters = true;
    TopoDS_Face made;
  };
  struct EdgeImage {
    TopoDS_Edge made;
  };

  int face_count() const { return m_body.face_count(); }

  // The refusal of a face or an edge the fit cannot follow.
  [[noreturn]] void refuse_fit(double deviation, const ErrorPlace& place) const {
    throw std::invalid_argument(
        worded("the deformation is too sharp for this face or edge to follow within " + number(kDeformTolerance) +
                         " mm; use a smaller amount, a larger radius, or a longer range",
                     "the image is " + number(deviation) + " mm off with " + std::to_string(kMostPatches) + " patches",
                     {place}));
  }

  void prepare_faces() {
    m_faces.resize(static_cast<std::size_t>(face_count()));
    for (int f = 0; f < face_count(); ++f) {
      const TopoDS_Face face = TopoDS::Face(m_body.face(f).Oriented(TopAbs_FORWARD));
      const occ::handle<Geom_Surface> surface = placed_surface(face);
      if (surface.IsNull()) {
        throw std::invalid_argument("a face of the body has no surface");
      }
      FaceImage& image = m_faces[static_cast<std::size_t>(f)];
      if (const std::optional<gp_Trsf> moved = m_map.rigid(face)) {
        image.surface = moved->Form() == gp_Identity ? surface
                                                     : occ::down_cast<Geom_Surface>(surface->Transformed(*moved));
        continue;
      }
      double u0 = 0.0, u1 = 0.0, v0 = 0.0, v1 = 0.0;
      BRepTools::UVBounds(face, u0, u1, v0, v1);
      if (!(u1 > u0) || !(v1 > v0)) {
        throw std::invalid_argument("a face of the body has no extent");
      }
      keep_in_bounds(*surface, u0, u1, v0, v1);
      check_folds(*surface, u0, u1, v0, v1);
      check_local_folds(face, *surface, {u0, u1, v0, v1});
      if (const occ::handle<Geom_Plane> plane = plane_image(face, *surface, u0, u1, v0, v1); !plane.IsNull()) {
        image.surface = plane;
        image.same_parameters = false;
        continue;
      }
      const GeomAdaptor_Surface adaptor(surface, u0, u1, v0, v1);
      std::vector<detail::FitBreak> u_breaks = smoothness_breaks(
          u0, u1, [&](GeomAbs_Shape s) { return adaptor.NbUIntervals(s); },
          [&](NCollection_Array1<double>& t, GeomAbs_Shape s) { adaptor.UIntervals(t, s); });
      std::vector<detail::FitBreak> v_breaks = smoothness_breaks(
          v0, v1, [&](GeomAbs_Shape s) { return adaptor.NbVIntervals(s); },
          [&](NCollection_Array1<double>& t, GeomAbs_Shape s) { adaptor.VIntervals(t, s); });
      axis_breaks(*surface, {u0, u1, v0, v1}, u_breaks, v_breaks);
      const detail::FitLimits limits{m_map.local() ? kLocalFitTolerance : kFitTolerance, kMostPatches};
      std::function<double(double, double)> size;
      std::vector<std::array<double, 2>> feet;
      if (m_map.local()) {
        size = [&](double u, double v) { return m_map.local_size(surface->Value(u, v)); };
        feet = pulled_feet(surface, u0, u1, v0, v1);
      }
      const detail::FittedSurface fitted =
          detail::fit_surface([&](double u, double v) { return m_map(surface->Value(u, v)); }, {u0, u1, v0, v1}, u_breaks,
                              v_breaks, limits, size, feet);
      if (fitted.deviation > kDeformTolerance) {
        refuse_fit(fitted.deviation, face_place(m_body.face_names(f).empty() ? "" : m_body.face_names(f).front()));
      }
      m_deviation = std::max(m_deviation, fitted.deviation);
      image.surface = fitted.surface;
    }
  }

  // The parameter box of a face lies in its surface's, up to rounding.
  static void keep_in_bounds(const Geom_Surface& surface, double& u0, double& u1, double& v0, double& v1) {
    double a0 = 0.0, a1 = 0.0, b0 = 0.0, b1 = 0.0;
    surface.Bounds(a0, a1, b0, b1);
    const auto keep = [](double& low, double& high, double least, double most, bool periodic) {
      const double slack = 1.0e-6 * (high - low);
      if (periodic) {
        const double period = most - least;
        if (std::abs(high - low - period) < slack) {
          high = low + period;
        }
        return;
      }
      if (low < least || std::abs(low - least) < slack) {
        low = least;
      }
      if (high > most || std::abs(high - most) < slack) {
        high = most;
      }
    };
    keep(u0, u1, a0, a1, surface.IsUPeriodic());
    keep(v0, v1, b0, b1, surface.IsVPeriodic());
  }

  void check_folds(const Geom_Surface& surface, double u0, double u1, double v0, double v1) const {
    constexpr int kSteps = 24;
    for (int i = 0; i <= kSteps; ++i) {
      for (int j = 0; j <= kSteps; ++j) {
        const gp_Pnt p = surface.Value(u0 + (u1 - u0) * i / kSteps, v0 + (v1 - v0) * j / kSteps);
        // (Of a trimmed face the parts cut away do not matter.)
        if (!(m_map.volume_ratio(p) > kFolded) && in_box(p) && on_body(p)) {
          refuse_fold(m_map, p);
        }
      }
    }
  }

  // A place downhill of a start where the map's volume ratio is least: from
  // step to step, each half as long once none leads further down. `ratio` is
  // infinite where no part of the body lies.
  template <std::size_t N>
  static double least_ratio(std::array<double, N>& at, std::array<double, N> step,
                            const std::function<double(const std::array<double, N>&)>& ratio) {
    double least = ratio(at);
    for (int halving = 0; halving < 16 && least > kFolded;) {
      std::array<double, N> best = at;
      double lower = least;
      // Every way with -1, 0 or 1 step along each of the parameters.
      int ways = 1;
      for (std::size_t k = 0; k < N; ++k) {
        ways *= 3;
      }
      for (int way = 0; way < ways; ++way) {
        std::array<double, N> to = at;
        int rest = way;
        for (std::size_t k = 0; k < N; ++k) {
          to[k] += step[k] * (rest % 3 - 1);
          rest /= 3;
        }
        const double here = ratio(to);
        if (here < lower) {
          lower = here;
          best = to;
        }
      }
      if (lower < least) {
        at = best;
        least = lower;
      } else {
        for (double& s : step) {
          s *= 0.5;
        }
        ++halving;
      }
    }
    return least;
  }

  // The fold check where the map does something small against the face: its
  // parameters are halved until the cells are a small part of that, and the
  // least volume ratio is looked for from the lowest of them.
  void check_local_folds(const TopoDS_Face& face, const Geom_Surface& surface, const std::array<double, 4>& range) const {
    if (!m_map.local() || m_map.one_to_one()) {
      return;
    }
    const BRepTopAdaptor_FClass2d inside(face, 1.0e-9);
    const std::function<double(const std::array<double, 2>&)> ratio = [&](const std::array<double, 2>& uv) {
      if (uv[0] < range[0] || uv[0] > range[1] || uv[1] < range[2] || uv[1] > range[3] ||
          inside.Perform(gp_Pnt2d(uv[0], uv[1]), false) == TopAbs_OUT) {
        return kInfinite;
      }
      return m_map.volume_ratio(surface.Value(uv[0], uv[1]));
    };
    struct Cell {
      std::array<double, 2> middle{};
      std::array<double, 2> half{};
    };
    std::vector<Cell> open;
    constexpr int kStart = 8;
    const std::array<double, 2> half{(range[1] - range[0]) / (2 * kStart), (range[3] - range[2]) / (2 * kStart)};
    for (int i = 0; i < kStart; ++i) {
      for (int j = 0; j < kStart; ++j) {
        open.push_back({{range[0] + half[0] * (2 * i + 1), range[2] + half[1] * (2 * j + 1)}, half});
      }
    }
    std::vector<std::pair<double, Cell>> low;
    for (std::size_t looked = 0; !open.empty() && looked < 200000; ++looked) {
      const Cell cell = open.back();
      open.pop_back();
      const auto point = [&](double i, double j) {
        return surface.Value(cell.middle[0] + cell.half[0] * i, cell.middle[1] + cell.half[1] * j);
      };
      const gp_Pnt p = point(0, 0);
      const double along_u = std::max(p.Distance(point(1, 0)), p.Distance(point(-1, 0)));
      const double along_v = std::max(p.Distance(point(0, 1)), p.Distance(point(0, -1)));
      const double reach = 1.2 * std::max({along_u, along_v, p.Distance(point(1, 1)), p.Distance(point(-1, 1)),
                                           p.Distance(point(1, -1)), p.Distance(point(-1, -1))});
      const double scale = m_map.scale_within(p, reach);
      if (!std::isfinite(scale)) {
        continue;
      }
      if (reach > 0.12 * scale) {
        const std::size_t k = along_u >= along_v ? 0 : 1;
        for (const double side : {-0.5, 0.5}) {
          Cell part = cell;
          part.middle[k] += side * cell.half[k];
          part.half[k] *= 0.5;
          open.push_back(part);
        }
        continue;
      }
      // (A cell across the face's border is looked at by its corners too.)
      Cell best = cell;
      double least = ratio(cell.middle);
      for (const double i : {-1.0, 1.0}) {
        for (const double j : {-1.0, 1.0}) {
          const std::array<double, 2> corner{cell.middle[0] + i * cell.half[0], cell.middle[1] + j * cell.half[1]};
          const double here = std::isfinite(least) ? kInfinite : ratio(corner);
          if (here < least) {
            least = here;
            best.middle = corner;
          }
        }
      }
      if (std::isfinite(least)) {
        low.push_back({least, best});
      }
    }
    constexpr std::size_t kStarts = 12;
    const std::size_t starts = std::min(kStarts, low.size());
    std::partial_sort(low.begin(), low.begin() + static_cast<std::ptrdiff_t>(starts), low.end(),
                      [](const auto& a, const auto& b) { return a.first < b.first; });
    for (std::size_t k = 0; k < starts; ++k) {
      std::array<double, 2> at = low[k].second.middle;
      if (!(least_ratio<2>(at, low[k].second.half, ratio) > kFolded)) {
        refuse_fold(m_map, surface.Value(at[0], at[1]));
      }
    }
  }

  // The point of the body as it was that a point of a new face comes from.
  gp_Pnt before(const detail::OnFace& on) const {
    const auto f = static_cast<std::size_t>(on.face);
    const occ::handle<Geom_Surface> surface = placed_surface(TopoDS::Face(m_body.face(on.face).Oriented(TopAbs_FORWARD)));
    if (m_faces[f].same_parameters) {
      return surface->Value(on.uv.X(), on.uv.Y());
    }
    // A plane made anew: the parameters of the old one whose image it is.
    const gp_Pnt wanted = m_faces[f].surface->Value(on.uv.X(), on.uv.Y());
    double u0 = 0.0, u1 = 0.0, v0 = 0.0, v1 = 0.0;
    BRepTools::UVBounds(m_body.face(on.face), u0, u1, v0, v1);
    gp_Pnt2d uv;
    double nearest = kInfinite;
    constexpr int kSteps = 12;
    for (int i = 0; i <= kSteps; ++i) {
      for (int j = 0; j <= kSteps; ++j) {
        const gp_Pnt2d at(u0 + (u1 - u0) * i / kSteps, v0 + (v1 - v0) * j / kSteps);
        const double d = m_map(surface->Value(at.X(), at.Y())).Distance(wanted);
        if (d < nearest) {
          nearest = d;
          uv = at;
        }
      }
    }
    for (int round = 0; round < 20 && nearest > 1.0e-7; ++round) {
      const double h = 1.0e-5 * std::max(u1 - u0, v1 - v0);
      const auto image = [&](double du, double dv) { return m_map(surface->Value(uv.X() + du, uv.Y() + dv)); };
      const gp_Vec du = gp_Vec(image(-h, 0), image(h, 0)) / (2.0 * h);
      const gp_Vec dv = gp_Vec(image(0, -h), image(0, h)) / (2.0 * h);
      const gp_Vec off(image(0, 0), wanted);
      const double e = du.Dot(du), g = dv.Dot(dv), m = du.Dot(dv);
      const double det = e * g - m * m;
      if (!(det > 1.0e-14 * e * g)) {
        break;
      }
      uv.SetCoord(uv.X() + (off.Dot(du) * g - off.Dot(dv) * m) / det, uv.Y() + (off.Dot(dv) * e - off.Dot(du) * m) / det);
      nearest = image(0, 0).Distance(wanted);
    }
    return surface->Value(uv.X(), uv.Y());
  }

  // Parts of the body that lay apart must not pass through each other, as the
  // straight ends beside a bend of more than half a turn do.
  void check_crossing(Shape& result, const std::vector<int>& faces = {}) const {
    if (m_map.one_to_one()) {
      return;
    }
    // Beside a joint the new faces cross by what they are off each other;
    // everything farther apart that comes together is a crossing, however
    // close it lay (two fins on a long plate).
    double off = m_deviation;
    for (int e = 0; e < result.edge_count(); ++e) {
      off = std::max(off, BRep_Tool::Tolerance(result.edge(e)));
    }
    for (int v = 0; v < result.vertex_count(); ++v) {
      off = std::max(off, BRep_Tool::Tolerance(result.vertex(v)));
    }
    const double least = std::min(0.01 * m_map.size(), std::max(kLeastApart, 20.0 * off));
    const detail::CrossingSearch search =
        detail::find_crossing(result, faces, least, 0.02 * m_map.smallest(), [&](const detail::OnFace& a, const detail::OnFace& b) {
          return before(a).Distance(before(b));
        });
    if (search.found) {
      const gp_Pnt a = before(search.found->one);
      const gp_Pnt b = before(search.found->other);
      throw std::invalid_argument(worded(m_map.crossing_words(),
                                         "points that lay " + number(a.Distance(b)) + " mm apart come together",
                                         {point_place(search.found->at)}));
    }
    if (!search.finished) {
      result.add_note("It could not be checked that the body does not pass through itself after the " +
                      std::string(m_map.name()) + ": it is too large or too finely shaped; look at it before going on");
    }
  }
  bool in_box(const gp_Pnt& p) const { return m_map.model_box().distance(p) <= 1.0e-6 * m_map.size(); }
  // Whether the point lies in the body or on its faces.
  bool on_body(const gp_Pnt& p) const {
    for (TopExp_Explorer it(m_body.occt(), TopAbs_SOLID); it.More(); it.Next()) {
      BRepClass3d_SolidClassifier in(it.Current(), p, 1.0e-6);
      if (in.State() == TopAbs_IN || in.State() == TopAbs_ON) {
        return true;
      }
    }
    for (int f = 0; f < face_count(); ++f) {
      if (Box::of(m_body.face(f), gp_Trsf()).distance(p) > 1.0e-5 * m_map.size()) {
        continue;
      }
      const occ::handle<Geom_Surface> surface = placed_surface(m_body.face(f));
      GeomAPI_ProjectPointOnSurf foot(p, surface);
      if (foot.NbPoints() > 0 && foot.LowerDistance() < 1.0e-5 * m_map.size()) {
        double u = 0.0, v = 0.0;
        foot.LowerDistanceParameters(u, v);
        const BRepClass_FaceClassifier on(m_body.face(f), gp_Pnt2d(u, v), 1.0e-6);
        if (on.State() == TopAbs_IN || on.State() == TopAbs_ON) {
          return true;
        }
      }
    }
    return false;
  }

  // The fold check inside the body and round what the map does locally.
  void check_inside() const {
    if (m_map.one_to_one()) {
      return;
    }
    std::vector<gp_Pnt> points = m_map.critical();
    const bool solid = TopExp_Explorer(m_body.occt(), TopAbs_SOLID).More();
    if (solid) {
      search_inside(points);
      constexpr int kSteps = 14;
      const Box& box = m_map.model_box();
      for (int i = 0; i <= kSteps; ++i) {
        for (int j = 0; j <= kSteps; ++j) {
          for (int k = 0; k <= kSteps; ++k) {
            points.emplace_back(box.low[0] + (box.high[0] - box.low[0]) * i / kSteps,
                                box.low[1] + (box.high[1] - box.low[1]) * j / kSteps,
                                box.low[2] + (box.high[2] - box.low[2]) * k / kSteps);
          }
        }
      }
    }
    int tested = 0;
    for (const gp_Pnt& p : points) {
      if (in_box(p) && !(m_map.volume_ratio(p) > kFolded) && ++tested < 4000 && on_body(p)) {
        refuse_fold(m_map, p);
      }
    }
  }

  // The least volume ratio inside a solid, from the lowest of the points: in
  // all of its box first, and where space folds there, on the body.
  void search_inside(const std::vector<gp_Pnt>& points) const {
    std::vector<std::pair<double, gp_Pnt>> low;
    for (const gp_Pnt& p : points) {
      if (in_box(p)) {
        low.push_back({m_map.volume_ratio(p), p});
      }
    }
    std::sort(low.begin(), low.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
    const std::function<double(const std::array<double, 3>&)> anywhere = [&](const std::array<double, 3>& x) {
      const gp_Pnt p(x[0], x[1], x[2]);
      return in_box(p) ? m_map.volume_ratio(p) : kInfinite;
    };
    const std::function<double(const std::array<double, 3>&)> on_it = [&](const std::array<double, 3>& x) {
      const gp_Pnt p(x[0], x[1], x[2]);
      return in_box(p) && on_body(p) ? m_map.volume_ratio(p) : kInfinite;
    };
    const auto place = [](const gp_Pnt& p) { return std::array<double, 3>{p.X(), p.Y(), p.Z()}; };
    constexpr std::size_t kStarts = 8;
    bool folds = false;
    for (std::size_t k = 0; k < std::min(kStarts, low.size()) && !folds; ++k) {
      std::array<double, 3> at = place(low[k].second);
      const double step = 0.05 * m_map.scale_within(low[k].second, 0.0);
      if (std::isfinite(step) && !(least_ratio<3>(at, {step, step, step}, anywhere) > kFolded)) {
        folds = true;
        if (on_body(gp_Pnt(at[0], at[1], at[2]))) {
          refuse_fold(m_map, gp_Pnt(at[0], at[1], at[2]));
        }
      }
    }
    std::size_t started = 0;
    for (std::size_t k = 0; k < std::min<std::size_t>(200, low.size()) && folds && started < 3; ++k) {
      std::array<double, 3> at = place(low[k].second);
      const double step = 0.05 * m_map.scale_within(low[k].second, 0.0);
      if (!std::isfinite(step) || !on_body(low[k].second)) {
        continue;
      }
      ++started;
      if (!(least_ratio<3>(at, {step, step, step}, on_it) > kFolded)) {
        refuse_fold(m_map, gp_Pnt(at[0], at[1], at[2]));
      }
    }
  }

  static constexpr int kPlaneSteps = 120;
  // The plane the image of a plane face lies on, or none.
  occ::handle<Geom_Plane> plane_image(const TopoDS_Face& face, const Geom_Surface& surface, double u0, double u1,
                                      double v0, double v1) const {
    if (!m_map.even_enough(kPlaneSteps) || GeomAdaptor_Surface(placed_surface(face)).GetType() != GeomAbs_Plane) {
      return {};
    }
    const auto image = [&](double s, double t) { return m_map(surface.Value(u0 + (u1 - u0) * s, v0 + (v1 - v0) * t)); };
    const gp_Pnt middle = image(0.5, 0.5);
    const gp_Vec du(image(0.0, 0.5), image(1.0, 0.5));
    const gp_Vec dv(image(0.5, 0.0), image(0.5, 1.0));
    const gp_Vec normal = du.Crossed(dv);
    if (!(normal.Magnitude() > 1.0e-9 * du.Magnitude() * dv.Magnitude())) {
      return {};
    }
    const gp_Dir n(normal);
    const int steps = m_map.local() ? kPlaneSteps : 24;
    for (int i = 0; i <= steps; ++i) {
      for (int j = 0; j <= steps; ++j) {
        const gp_Pnt p = image(static_cast<double>(i) / steps, static_cast<double>(j) / steps);
        if (std::abs(gp_Vec(middle, p).Dot(gp_Vec(n))) > 1.0e-7) {
          return {};
        }
      }
    }
    return new Geom_Plane(gp_Ax3(middle, n, gp_Dir(du)));
  }

  // Where the bend's ends cross the face along its parameter lines, the
  // lines are knots of the image.
  void axis_breaks(const Geom_Surface& surface, const std::array<double, 4>& range, std::vector<detail::FitBreak>& u,
                   std::vector<detail::FitBreak>& v) const {
    for (const double kink : m_map.kinks()) {
      for (const bool of_u : {true, false}) {
        const auto position = [&](double t, double other) {
          const double low = of_u ? range[2] : range[0];
          const double high = of_u ? range[3] : range[1];
          const double o = low + (high - low) * other;
          return m_map.along(of_u ? surface.Value(t, o) : surface.Value(o, t));
        };
        const double first = of_u ? range[0] : range[2];
        const double last = of_u ? range[1] : range[3];
        constexpr int kSteps = 40;
        bool alone = true;
        for (int i = 0; i <= kSteps && alone; ++i) {
          const double t = first + (last - first) * i / kSteps;
          const double here = position(t, 0.0);
          for (const double other : {0.21, 0.5, 0.77, 1.0}) {
            alone = alone && std::abs(position(t, other) - here) < 1.0e-7 * m_map.size();
          }
        }
        if (!alone) {
          continue;
        }
        for (int i = 0; i < kSteps; ++i) {
          double a = first + (last - first) * i / kSteps;
          double b = first + (last - first) * (i + 1) / kSteps;
          double fa = position(a, 0.5) - kink;
          const double fb = position(b, 0.5) - kink;
          if (fa * fb > 0.0 || fa == 0.0) {
            continue;
          }
          for (int k = 0; k < 60; ++k) {
            const double m = 0.5 * (a + b);
            const double fm = position(m, 0.5) - kink;
            if (fa * fm <= 0.0) {
              b = m;
            } else {
              a = m;
              fa = fm;
            }
          }
          (of_u ? u : v).push_back({0.5 * (a + b), 1});
        }
      }
    }
  }

  std::vector<std::array<double, 2>> pulled_feet(const occ::handle<Geom_Surface>& surface, double u0, double u1,
                                                 double v0, double v1) const {
    std::vector<std::array<double, 2>> feet;
    for (const PulledPoint& pull : m_map.pulls()) {
      GeomAPI_ProjectPointOnSurf foot(pull.point, surface, u0, u1, v0, v1);
      if (foot.NbPoints() > 0) {
        double u = 0.0, v = 0.0;
        foot.LowerDistanceParameters(u, v);
        feet.push_back({u, v});
      }
    }
    return feet;
  }

  void prepare_vertices() {
    BRep_Builder builder;
    for (int v = 0; v < m_body.vertex_count(); ++v) {
      const gp_Pnt p = BRep_Tool::Pnt(m_body.vertex(v));
      TopoDS_Vertex made;
      builder.MakeVertex(made, m_map(p), Precision::Confusion());
      m_vertices.push_back(made);
    }
  }

  std::vector<int> faces_of(int e) const {
    std::vector<int> out;
    for (const int f : m_beside.at(e)) {
      if (std::find(out.begin(), out.end(), f) == out.end()) {
        out.push_back(f);
      }
    }
    return out;
  }

  void prepare_edges() {
    BRep_Builder builder;
    const TopLoc_Location here;
    for (int e = 0; e < m_body.edge_count(); ++e) {
      const TopoDS_Edge edge = TopoDS::Edge(m_body.edge(e).Oriented(TopAbs_FORWARD));
      const std::vector<int> faces = faces_of(e);
      TopoDS_Edge made;
      double first = 0.0;
      double last = 0.0;
      BRep_Tool::Range(edge, first, last);
      occ::handle<Geom_Curve> image;
      bool straight = false;
      const bool degenerated = BRep_Tool::Degenerated(edge);
      if (degenerated) {
        builder.MakeEdge(made);
      } else {
        TopLoc_Location location;
        occ::handle<Geom_Curve> curve = BRep_Tool::Curve(edge, location, first, last);
        if (curve.IsNull()) {
          throw std::invalid_argument("an edge of the body has no curve");
        }
        if (!location.IsIdentity()) {
          curve = occ::down_cast<Geom_Curve>(curve->Transformed(location.Transformation()));
        }
        if (const std::optional<gp_Trsf> moved = m_map.rigid(edge)) {
          image = moved->Form() == gp_Identity ? curve : occ::down_cast<Geom_Curve>(curve->Transformed(*moved));
        } else {
          const bool planes = std::all_of(faces.begin(), faces.end(), [&](int f) {
            return !m_faces[static_cast<std::size_t>(f)].same_parameters;
          });
          if (planes && !faces.empty()) {
            const gp_Pnt a = m_map(curve->Value(first));
            const gp_Pnt b = m_map(curve->Value(last));
            if (a.Distance(b) > 1.0e-6) {
              const occ::handle<Geom_Line> line = new Geom_Line(a, gp_Dir(gp_Vec(a, b)));
              straight = true;
              for (int i = 1; i < 40 && straight; ++i) {
                const gp_Pnt p = m_map(curve->Value(first + (last - first) * i / 40));
                straight = gp_Vec(a, p).Crossed(gp_Vec(line->Lin().Direction())).Magnitude() < 1.0e-7;
              }
              if (straight) {
                image = line;
                first = 0.0;
                last = a.Distance(b);
              }
            }
          }
          if (!straight) {
            image = fitted_edge(e, curve, first, last);
          }
        }
        builder.MakeEdge(made, image, Precision::Confusion());
      }
      double off = 0.0;
      for (const int f : faces) {
        off = std::max(off, add_to_face(made, edge, f, image, degenerated, first, last));
      }
      builder.Range(made, first, last);
      if (degenerated) {
        builder.Degenerated(made, true);
      }
      const double worn = degenerated ? 0.0 : BRep_Tool::Tolerance(edge);
      if (off > std::max(10.0 * kDeformTolerance, 4.0 * worn)) {
        refuse_fit(off, edge_place(m_body.edge_name(e)));
      }
      const double tolerance = std::max(Precision::Confusion(), off * 1.1 + 1.0e-8);
      builder.UpdateEdge(made, tolerance);
      TopoDS_Vertex start;
      TopoDS_Vertex finish;
      TopExp::Vertices(edge, start, finish);
      for (const auto& [vertex, orientation] :
           {std::pair(start, TopAbs_FORWARD), std::pair(finish, TopAbs_REVERSED)}) {
        if (vertex.IsNull()) {
          continue;
        }
        TopoDS_Vertex& end = m_vertices[static_cast<std::size_t>(m_body.vertex_index(vertex))];
        const double t = orientation == TopAbs_FORWARD ? first : last;
        double reach = tolerance;
        const gp_Pnt at = BRep_Tool::Pnt(end);
        if (!image.IsNull()) {
          reach = std::max(reach, at.Distance(image->Value(t)));
        }
        for (const int f : faces) {
          const FaceImage& face = m_faces[static_cast<std::size_t>(f)];
          if (!face.same_parameters) {
            continue;
          }
          double a = 0.0, b = 0.0;
          const TopoDS_Face old = TopoDS::Face(m_body.face(f).Oriented(TopAbs_FORWARD));
          const occ::handle<Geom2d_Curve> on = BRep_Tool::CurveOnSurface(edge, old, a, b);
          if (!on.IsNull()) {
            const gp_Pnt2d uv = on->Value(orientation == TopAbs_FORWARD ? a : b);
            reach = std::max(reach, at.Distance(face.surface->Value(uv.X(), uv.Y())));
          }
        }
        builder.UpdateVertex(end, reach * 1.01 + 1.0e-9);
        builder.Add(made, end.Oriented(orientation));
      }
      m_edges.push_back({made});
    }
  }

  occ::handle<Geom_Curve> fitted_edge(int e, const occ::handle<Geom_Curve>& curve, double first, double last) {
    const GeomAdaptor_Curve adaptor(curve, first, last);
    std::vector<detail::FitBreak> breaks = smoothness_breaks(
        first, last, [&](GeomAbs_Shape s) { return adaptor.NbIntervals(s); },
        [&](NCollection_Array1<double>& t, GeomAbs_Shape s) { adaptor.Intervals(t, s); });
    // The bend's ends.
    for (const double kink : m_map.kinks()) {
      constexpr int kSteps = 200;
      for (int i = 0; i < kSteps; ++i) {
        double a = first + (last - first) * i / kSteps;
        double b = first + (last - first) * (i + 1) / kSteps;
        double fa = m_map.along(curve->Value(a)) - kink;
        const double fb = m_map.along(curve->Value(b)) - kink;
        if (fa * fb > 0.0 || fa == 0.0) {
          continue;
        }
        for (int k = 0; k < 60; ++k) {
          const double m = 0.5 * (a + b);
          const double fm = m_map.along(curve->Value(m)) - kink;
          if (fa * fm <= 0.0) {
            b = m;
          } else {
            a = m;
            fa = fm;
          }
        }
        breaks.push_back({0.5 * (a + b), 1});
      }
    }
    std::function<double(double)> size;
    if (m_map.local()) {
      size = [&](double t) { return m_map.local_size(curve->Value(t)); };
    }
    const detail::FittedCurve fitted =
        detail::fit_curve([&](double t) { return m_map(curve->Value(t)); }, first, last, breaks,
                          {m_map.local() ? 0.5 * kLocalFitTolerance : kFitTolerance, 4 * kMostPatches}, size);
    if (fitted.deviation > kDeformTolerance) {
      refuse_fit(fitted.deviation, edge_place(m_body.edge_name(e)));
    }
    m_deviation = std::max(m_deviation, fitted.deviation);
    return fitted.curve;
  }

  // Gives the new edge its curves on the new face; how far they lie from
  // its curve in space.
  double add_to_face(const TopoDS_Edge& made, const TopoDS_Edge& edge, int f, const occ::handle<Geom_Curve>& image,
                     bool degenerated, double first, double last) const {
    const FaceImage& face = m_faces[static_cast<std::size_t>(f)];
    const TopLoc_Location here;
    BRep_Builder builder;
    double off = 0.0;
    // (Often enough to see the ripples between a fitted curve's knots: the
    // edge's tolerance covers them.)
    const occ::handle<Geom_BSplineCurve> spline = occ::down_cast<Geom_BSplineCurve>(image);
    const int steps = std::clamp(spline.IsNull() ? 200 : 12 * (spline->NbKnots() - 1), 200, 8000);
    if (!face.same_parameters) {
      const gp_Pln plane = occ::down_cast<Geom_Plane>(face.surface)->Pln();
      for (int i = 0; i <= steps && !image.IsNull(); ++i) {
        off = std::max(off, plane.Distance(image->Value(first + (last - first) * i / steps)));
      }
      return off;
    }
    const TopoDS_Face old = TopoDS::Face(m_body.face(f).Oriented(TopAbs_FORWARD));
    double a = 0.0;
    double b = 0.0;
    const occ::handle<Geom2d_Curve> one = BRep_Tool::CurveOnSurface(edge, old, a, b);
    if (one.IsNull()) {
      throw std::invalid_argument("an edge of the body has no curve on its face");
    }
    occ::handle<Geom2d_Curve> two;
    if (BRep_Tool::IsClosed(edge, old)) {
      two = BRep_Tool::CurveOnSurface(TopoDS::Edge(edge.Reversed()), old, a, b);
    }
    // (Copies: the curves of the input stay its own.)
    const occ::handle<Geom2d_Curve> one_copy = occ::down_cast<Geom2d_Curve>(one->Copy());
    if (two.IsNull()) {
      builder.UpdateEdge(made, one_copy, face.surface, here, Precision::Confusion());
    } else {
      builder.UpdateEdge(made, one_copy, occ::down_cast<Geom2d_Curve>(two->Copy()), face.surface, here,
                         Precision::Confusion());
    }
    if (degenerated) {
      builder.Range(made, face.surface, here, a, b);
      return 0.0;
    }
    for (int i = 0; i <= steps; ++i) {
      const double t = first + (last - first) * i / steps;
      const gp_Pnt p = image->Value(t);
      for (const occ::handle<Geom2d_Curve>& on : {one, two}) {
        if (!on.IsNull()) {
          const gp_Pnt2d uv = on->Value(t);
          off = std::max(off, p.Distance(face.surface->Value(uv.X(), uv.Y())));
        }
      }
    }
    return off;
  }

  TopoDS_Shape rebuilt(const TopoDS_Shape& shape) {
    switch (shape.ShapeType()) {
    case TopAbs_VERTEX:
      return m_vertices[static_cast<std::size_t>(m_body.vertex_index(shape))].Oriented(shape.Orientation());
    case TopAbs_EDGE:
      return m_edges[static_cast<std::size_t>(m_body.edge_index(shape))].made.Oriented(shape.Orientation());
    default:
      break;
    }
    // (By its place too: the two ends of an extrusion, or the copies of a
    // pattern, are one shape at several places.)
    if (const TopoDS_Shape* known = m_made.Seek(shape)) {
      return known->Oriented(shape.Orientation());
    }
    BRep_Builder builder;
    TopoDS_Shape made;
    const TopoDS_Shape forward = shape.Oriented(TopAbs_FORWARD);
    if (shape.ShapeType() == TopAbs_FACE) {
      const auto f = static_cast<std::size_t>(m_body.face_index(shape));
      TopoDS_Face face;
      builder.MakeFace(face, m_faces[f].surface, TopLoc_Location(), Precision::Confusion());
      builder.NaturalRestriction(face, false);
      made = face;
    } else {
      made = forward.EmptyCopied();
      made.Location(TopLoc_Location());
    }
    for (TopoDS_Iterator it(forward); it.More(); it.Next()) {
      builder.Add(made, rebuilt(it.Value()));
    }
    made.Closed(shape.Closed());
    if (shape.ShapeType() == TopAbs_FACE) {
      const auto f = static_cast<std::size_t>(m_body.face_index(shape));
      m_faces[f].made = TopoDS::Face(made);
    }
    m_made.Bind(shape, made);
    return made.Oriented(shape.Orientation());
  }

  // The new edges are as smooth as the old ones: the map has continuous
  // derivatives.
  void regularity() const {
    BRep_Builder builder;
    for (int e = 0; e < m_body.edge_count(); ++e) {
      const std::vector<int> faces = faces_of(e);
      for (std::size_t i = 0; i < faces.size(); ++i) {
        for (std::size_t j = i; j < faces.size(); ++j) {
          const TopoDS_Face& a = m_body.face(faces[i]);
          const TopoDS_Face& b = m_body.face(faces[j]);
          if (BRep_Tool::HasContinuity(m_body.edge(e), a, b)) {
            const GeomAbs_Shape smooth = std::min(BRep_Tool::Continuity(m_body.edge(e), a, b), GeomAbs_G2);
            builder.Continuity(m_edges[static_cast<std::size_t>(e)].made, m_faces[static_cast<std::size_t>(faces[i])].made,
                               m_faces[static_cast<std::size_t>(faces[j])].made, smooth);
          }
        }
      }
    }
  }

  const Shape& m_body;
  const SpaceMap& m_map;
  detail::EdgeFaces m_beside{m_body};
  std::vector<FaceImage> m_faces;
  std::vector<EdgeImage> m_edges;
  std::vector<TopoDS_Vertex> m_vertices;
  NCollection_DataMap<TopoDS_Shape, TopoDS_Shape, TopTools_ShapeMapHasher> m_made;
  double m_deviation = 0.0;
};

void check(const Deformation& is) {
  const auto finite = [](const gp_XYZ& v) {
    return std::isfinite(v.X()) && std::isfinite(v.Y()) && std::isfinite(v.Z());
  };
  if (is.kind == Kind::Pull) {
    if (is.pulls.empty()) {
      throw std::invalid_argument("no point is pulled");
    }
    for (const PulledPoint& pull : is.pulls) {
      if (!finite(pull.point.XYZ()) || !finite(pull.offset.XYZ())) {
        throw std::invalid_argument("a pulled point and its offset must be finite");
      }
      if (!(pull.radius > 0.0) || !std::isfinite(pull.radius)) {
        throw std::invalid_argument("a pull's radius must be greater than zero, got " + number(pull.radius));
      }
    }
  } else {
    if (!std::isfinite(is.amount)) {
      throw std::invalid_argument(std::string("the ") + kind_name(is.kind) + " must be a number");
    }
    const bool angle = is.kind == Kind::Bend || is.kind == Kind::Twist;
    if (angle && std::abs(is.amount) < 1.0e-9) {
      throw std::invalid_argument(std::string("the angle of the ") + kind_name(is.kind) + " must not be zero");
    }
    if (is.kind == Kind::Bend && std::abs(is.amount) >= 2.0 * M_PI - 1.0e-9) {
      throw std::invalid_argument("the bend must be less than a full turn: the body's ends would meet");
    }
    if (!angle && !(is.amount > 0.0)) {
      throw std::invalid_argument(std::string("the scale of the ") + kind_name(is.kind) +
                                  " must be greater than zero, got " + number(is.amount));
    }
  }
  for (const KeptBox& kept : is.kept) {
    for (int i = 1; i <= 3; ++i) {
      if (!(kept.low.Coord(i) <= kept.high.Coord(i)) || !std::isfinite(kept.low.Coord(i)) ||
          !std::isfinite(kept.high.Coord(i))) {
        throw std::invalid_argument("a kept region needs two finite corners, the lower one first");
      }
    }
    if (!(kept.transition > 0.0) || !std::isfinite(kept.transition)) {
      throw std::invalid_argument("the transition round a kept region must be greater than zero, got " +
                                  number(kept.transition));
    }
  }
}

} // namespace

ShapePtr deform_body(const Shape& body, const Deformation& deformation) {
  return detail::run("deform body", [&]() -> ShapePtr {
    try {
      detail::require_surfaces(body.occt(), "deform body");
      check(deformation);
      // (A copy: healing a flag of it changes no input.)
      const ShapePtr copy = detail::working_copy(body);
      bool repaired = false;
      for (int e = 0; e < copy->edge_count(); ++e) {
        const TopoDS_Edge& edge = copy->edge(e);
        if (!BRep_Tool::Degenerated(edge) && (!BRep_Tool::SameParameter(edge) || !BRep_Tool::SameRange(edge))) {
          if (!repaired) {
            detail::own_pcurves(copy->occt());
            repaired = true;
          }
          BRepLib::SameParameter(edge, 1.0e-5);
        }
      }
      const SpaceMap map(deformation, copy->occt());
      return Deformer(*copy, map).run();
    } catch (const std::invalid_argument& refusal) {
      throw std::invalid_argument(std::string("deform body: ") + refusal.what());
    }
  });
}

} // namespace mitcad::geometry
