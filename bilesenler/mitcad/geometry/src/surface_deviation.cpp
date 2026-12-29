// SPDX-License-Identifier: MIT
// Surface Deviation: the signed distance from one body's faces to another
// body (surface_deviation.hpp).
#include "mitcad/geometry/surface_deviation.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>
#include <map>
#include <stdexcept>
#include <utility>

#include <BRepAdaptor_Curve2d.hxx>
#include <BRep_Tool.hxx>
#include <NCollection_Map.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>

#include "meshed_faces.hpp"
#include "mitcad/geometry/cancel.hpp"
#include "mitcad/geometry/input_check.hpp"
#include "nearest_on_faces.hpp"

namespace mitcad::geometry {
namespace {

constexpr double kInfinity = std::numeric_limits<double>::infinity();
constexpr double kPi = 3.14159265358979323846;
// The longest side when none is asked: a share of the faces' extent.
constexpr double kSpacingShare = 1.0 / 40.0;
// The measured faces' own triangles start within this share of the extent
// and this angle: how well their borders are followed.
constexpr double kStartShare = 5e-4;
constexpr double kStartAngle = 0.2;
// Triangles a border of the reference crosses are halved this many times
// beyond the spacing, so that the area past it is told finely.
constexpr double kBorderShare = 0.125;
// A triangle this much narrower than long is a sliver.
constexpr double kNarrow = 1e-3;
// Extremes refined: the best points at least a spacing apart.
constexpr std::size_t kSeeds = 8;

struct Sample {
  gp_Pnt2d uv;
  gp_Pnt point;
  gp_Pnt nearest;
  double value = 0.0;
  bool past = false;
};

// One face's triangles halved until the distance is resolved.
class FaceSamples {
public:
  FaceSamples(const detail::MeshedFace& face, const detail::NearestOnFaces& reference, double spacing)
      : m_face(face), m_reference(reference) {
    for (const gp_Pnt2d& uv : face.uv) {
      m_samples.push_back(measured(uv));
    }
    for (const std::array<int, 3>& t : face.triangles) {
      slice(t, spacing);
    }
  }

  Sample measured(const gp_Pnt2d& uv) const {
    Sample sample;
    sample.uv = uv;
    sample.point = m_face.surface->Value(uv.X(), uv.Y());
    const detail::Nearest nearest = m_reference.to(sample.point);
    sample.nearest = nearest.point;
    sample.value = nearest.distance;
    sample.past = nearest.past;
    return sample;
  }

  bool done() const { return m_pending.empty(); }
  const std::vector<Sample>& samples() const { return m_samples; }
  const std::vector<std::array<int, 3>>& triangles() const { return m_kept; }
  const detail::MeshedFace& face() const { return m_face; }

  // A pending triangle measured at the middles of its sides.
  struct Judged {
    std::array<int, 3> corners{};
    std::array<int, 3> middles{};
    std::array<bool, 3> halved{};
    double apart = 0.0;
    // How far over what is allowed it is: over 1, it should be halved.
    double need = 0.0;
    // The points its parts may add at most.
    std::size_t cost = 0;
    bool split = false;
  };

  std::vector<Judged>& judged() { return m_judged; }

  // Measures the pending triangles and tells which sides to halve.
  void judge(double spacing, double accuracy) {
    m_judged.clear();
    for (const std::array<int, 3>& t : m_pending) {
      Judged now;
      now.corners = t;
      now.middles = {middle(t[0], t[1]), middle(t[1], t[2]), middle(t[2], t[0])};
      // Only the sides that need it are halved: along a crease of the
      // distance (over a rim) the triangles stay long, across it they get
      // short.
      std::array<double, 3> lengths{};
      std::array<double, 3> strays{};
      int past = 0;
      for (std::size_t k = 0; k < 3; ++k) {
        const Sample& a = at(t[k]);
        const Sample& b = at(t[(k + 1) % 3]);
        const Sample& m = at(now.middles[k]);
        lengths[k] = a.point.Distance(b.point);
        past += (a.past ? 1 : 0) + (m.past ? 1 : 0);
        if (!a.past && !b.past && !m.past) {
          strays[k] = std::abs(m.value - 0.5 * (a.value + b.value));
          now.apart = std::max(now.apart, strays[k]);
        }
      }
      const bool border = past > 0 && past < 6;
      for (std::size_t k = 0; k < 3; ++k) {
        // A step at an edge of the reference can never be resolved.
        if (lengths[k] < 1e-4 * spacing) {
          continue;
        }
        const double need = std::max({lengths[k] / spacing, strays[k] / accuracy,
                                      border ? lengths[k] / (kBorderShare * spacing) : 0.0});
        now.halved[k] = need > 1.0;
        now.need = std::max(now.need, need);
      }
      if (now.need > 1.0) {
        // A sliver keeps its shape with every side halved; with some of
        // them it may come back again and again. Over a border of the
        // reference even triangles tell the area past it best.
        if (border || sliver(t, *std::max_element(lengths.begin(), lengths.end()))) {
          now.halved = {true, true, true};
        }
        now.cost = 3 * static_cast<std::size_t>(std::count(now.halved.begin(), now.halved.end(), true));
      }
      m_judged.push_back(now);
    }
  }

  // Halves those chosen; the others are kept.
  void divide(SurfaceDeviation& out) {
    m_pending.clear();
    for (const Judged& now : m_judged) {
      if (now.split) {
        divide(now.corners, now.middles, now.halved, m_pending);
        continue;
      }
      out.complete = out.complete && !(now.need > 1.0);
      out.resolved = std::max(out.resolved, now.apart);
      keep(now.corners, now.middles, out);
    }
    m_judged.clear();
  }

private:
  const Sample& at(int i) const { return m_samples[static_cast<std::size_t>(i)]; }

  // The points that part a side into pieces no longer than the spacing,
  // its ends too, from `from` on.
  std::vector<int> along(int from, int to, double spacing) {
    const std::pair<int, int> key = std::minmax(from, to);
    std::vector<int>& row = m_rows[key];
    if (row.empty()) {
      const Sample a = at(key.first);
      const Sample b = at(key.second);
      constexpr double kMostParts = 100.0;
      const int parts =
          static_cast<int>(std::clamp(std::ceil(a.point.Distance(b.point) / spacing), 1.0, kMostParts));
      row.push_back(key.first);
      for (int i = 1; i < parts; ++i) {
        const double share = static_cast<double>(i) / parts;
        m_samples.push_back(measured(gp_Pnt2d(a.uv.XY() * (1.0 - share) + b.uv.XY() * share)));
        row.push_back(static_cast<int>(m_samples.size()) - 1);
      }
      row.push_back(key.second);
    }
    std::vector<int> out = row;
    if (from != key.first) {
      std::reverse(out.begin(), out.end());
    }
    return out;
  }

  // A triangle to start from. One with two long sides and a short one (a
  // strip along a round wall) is cut across into slices: halving its sides
  // again and again would make them ever narrower too.
  void slice(const std::array<int, 3>& t, double spacing) {
    constexpr double kLong = 4.0;
    std::array<double, 3> lengths{};
    for (std::size_t k = 0; k < 3; ++k) {
      lengths[k] = at(t[k]).point.Distance(at(t[(k + 1) % 3]).point);
    }
    const auto k = static_cast<std::size_t>(std::min_element(lengths.begin(), lengths.end()) - lengths.begin());
    const double other = std::min(lengths[(k + 1) % 3], lengths[(k + 2) % 3]);
    if (!(other > kLong * std::max(lengths[k], 0.5 * spacing)) || lengths[k] < 1e-6 * spacing) {
      m_pending.push_back(t);
      return;
    }
    // From the short side a b to the corner c.
    const std::vector<int> left = along(t[k], t[(k + 2) % 3], spacing);
    const std::vector<int> right = along(t[(k + 1) % 3], t[(k + 2) % 3], spacing);
    std::size_t i = 0;
    std::size_t j = 0;
    while (i + 1 < left.size() || j + 1 < right.size()) {
      const bool on_left =
          j + 1 >= right.size() ||
          (i + 1 < left.size() && (i + 1) * (right.size() - 1) <= (j + 1) * (left.size() - 1));
      if (on_left) {
        if (left[i + 1] != right[j]) {
          m_pending.push_back({left[i], right[j], left[i + 1]});
        }
        ++i;
      } else {
        if (right[j + 1] != left[i]) {
          m_pending.push_back({left[i], right[j], right[j + 1]});
        }
        ++j;
      }
    }
  }

  // Whether the triangle is far narrower than its longest side, in space or
  // on the surface at its middle (beside a pole one may be without the
  // other).
  bool sliver(const std::array<int, 3>& t, double longest) const {
    const Sample& a = at(t[0]);
    const Sample& b = at(t[1]);
    const Sample& c = at(t[2]);
    const gp_XY middle = (a.uv.XY() + b.uv.XY() + c.uv.XY()) / 3.0;
    gp_Pnt p;
    gp_Vec du;
    gp_Vec dv;
    m_face.surface->D1(middle.X(), middle.Y(), p, du, dv);
    const double flat = std::abs((b.uv.XY() - a.uv.XY()).Crossed(c.uv.XY() - a.uv.XY())) * du.Crossed(dv).Magnitude();
    const double chords = gp_Vec(a.point, b.point).Crossed(gp_Vec(a.point, c.point)).Magnitude();
    return std::min(flat, chords) < kNarrow * longest * longest;
  }

  // The triangle's parts when the sides marked are halved.
  void divide(const std::array<int, 3>& t, const std::array<int, 3>& mid, const std::array<bool, 3>& halved,
              std::vector<std::array<int, 3>>& out) const {
    const auto count = std::count(halved.begin(), halved.end(), true);
    if (count == 3) {
      out.push_back({t[0], mid[0], mid[2]});
      out.push_back({mid[0], t[1], mid[1]});
      out.push_back({mid[2], mid[1], t[2]});
      out.push_back({mid[0], mid[1], mid[2]});
      return;
    }
    // Turned so that the odd side comes first: the one halved, or the one
    // not halved.
    const auto k = static_cast<std::size_t>(std::find(halved.begin(), halved.end(), count == 1) - halved.begin());
    const int a = t[k];
    const int b = t[(k + 1) % 3];
    const int c = t[(k + 2) % 3];
    if (count == 1) {
      out.push_back({a, mid[k], c});
      out.push_back({mid[k], b, c});
      return;
    }
    const int bc = mid[(k + 1) % 3];
    const int ca = mid[(k + 2) % 3];
    out.push_back({c, ca, bc});
    if (at(a).point.Distance(at(bc).point) <= at(b).point.Distance(at(ca).point)) {
      out.push_back({a, b, bc});
      out.push_back({a, bc, ca});
    } else {
      out.push_back({a, b, ca});
      out.push_back({b, bc, ca});
    }
  }

  int middle(int a, int b) {
    const std::pair<int, int> key = std::minmax(a, b);
    const auto found = m_middles.find(key);
    if (found != m_middles.end()) {
      return found->second;
    }
    const gp_XY uv = (at(a).uv.XY() + at(b).uv.XY()) * 0.5;
    m_samples.push_back(measured(gp_Pnt2d(uv)));
    const int made = static_cast<int>(m_samples.size()) - 1;
    m_middles.emplace(key, made);
    return made;
  }

  // The triangle kept as its four quarters, its area and the distance over
  // it added up from the three middles (exact for a quadratic).
  void keep(const std::array<int, 3>& t, const std::array<int, 3>& mid, SurfaceDeviation& out) {
    m_kept.push_back({t[0], mid[0], mid[2]});
    m_kept.push_back({mid[0], t[1], mid[1]});
    m_kept.push_back({mid[2], mid[1], t[2]});
    m_kept.push_back({mid[0], mid[1], mid[2]});
    const gp_XY ab = at(t[1]).uv.XY() - at(t[0]).uv.XY();
    const gp_XY ac = at(t[2]).uv.XY() - at(t[0]).uv.XY();
    const double flat = 0.5 * std::abs(ab.Crossed(ac));
    for (const int m : mid) {
      const Sample& s = at(m);
      gp_Pnt p;
      gp_Vec du;
      gp_Vec dv;
      m_face.surface->D1(s.uv.X(), s.uv.Y(), p, du, dv);
      const double area = flat * du.Crossed(dv).Magnitude() / 3.0;
      if (s.past) {
        out.past_area += area;
        continue;
      }
      out.area += area;
      out.mean += area * s.value;
      out.mean_magnitude += area * std::abs(s.value);
      out.rms += area * s.value * s.value;
    }
  }

  const detail::MeshedFace& m_face;
  const detail::NearestOnFaces& m_reference;
  std::vector<Sample> m_samples;
  std::vector<std::array<int, 3>> m_pending;
  std::vector<Judged> m_judged;
  std::vector<std::array<int, 3>> m_kept;
  std::map<std::pair<int, int>, int> m_middles;
  std::map<std::pair<int, int>, std::vector<int>> m_rows;
};

// A place on a measured face with what is made as large as possible there.
struct Candidate {
  std::size_t face = 0;
  Sample sample;
  double score = -kInfinity;
};

// Climbs from a sample over the face: steps in eight directions, turned
// from round to round so that no ridge stops them, shorter where none
// climbs.
Candidate climbed(const FaceSamples& face, std::size_t index, const Sample& start, double side, double step) {
  Candidate best{index, start, side * start.value};
  gp_Pnt p;
  gp_Vec du;
  gp_Vec dv;
  int still = 0;
  for (int round = 0; round < 400 && step > 1e-8; ++round) {
    face.face().surface->D1(best.sample.uv.X(), best.sample.uv.Y(), p, du, dv);
    // Steps of equal length on the surface, whatever its parameters.
    const double e = du.SquareMagnitude();
    const double f = du.Dot(dv);
    const double g = dv.SquareMagnitude();
    const double det = e * g - f * f;
    if (!(e > 1e-20 && det > 1e-14 * e * g)) {
      break;
    }
    Candidate next = best;
    for (int k = 0; k < 8; ++k) {
      const double angle = 2.0 * kPi * k / 8.0 + 2.399963 * round;
      const double c = std::cos(angle) * step;
      const double s = std::sin(angle) * step;
      const double v = s * std::sqrt(e / det);
      const double u = c / std::sqrt(e) - f / e * v;
      const gp_Pnt2d uv(best.sample.uv.X() + u, best.sample.uv.Y() + v);
      if (!face.face().holds(uv)) {
        continue;
      }
      const Sample there = face.measured(uv);
      if (!there.past && side * there.value > next.score) {
        next = {index, there, side * there.value};
      }
    }
    if (next.score > best.score) {
      best = next;
      still = 0;
    } else if (++still >= 2) {
      step *= 0.5;
      still = 0;
    }
  }
  return best;
}

// The distance along the measured faces' edges, each edge once.
struct EdgeRow {
  std::size_t face = 0;
  BRepAdaptor_Curve2d on;
  double first = 0.0;
  double step = 0.0;
  std::vector<Sample> samples;
};

std::vector<EdgeRow> edge_rows(const std::vector<FaceSamples>& faces, double spacing) {
  std::vector<EdgeRow> out;
  NCollection_Map<TopoDS_Shape, TopTools_ShapeMapHasher> seen;
  for (std::size_t f = 0; f < faces.size(); ++f) {
    throw_if_cancelled();
    const detail::MeshedFace& face = faces[f].face();
    for (TopExp_Explorer it(face.face, TopAbs_EDGE); it.More(); it.Next()) {
      const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
      if (BRep_Tool::Degenerated(edge) || !seen.Add(edge)) {
        continue;
      }
      EdgeRow row;
      row.face = f;
      row.on.Initialize(edge, face.face);
      row.first = row.on.FirstParameter();
      const double range = row.on.LastParameter() - row.first;
      double length = 0.0;
      gp_Pnt before;
      for (int i = 0; i <= 32; ++i) {
        const gp_Pnt2d uv = row.on.Value(row.first + range * i / 32);
        const gp_Pnt p = face.surface->Value(uv.X(), uv.Y());
        length += i > 0 ? p.Distance(before) : 0.0;
        before = p;
      }
      const int count = std::clamp(static_cast<int>(std::ceil(length / spacing)), 8, 400);
      row.step = range / count;
      for (int i = 0; i <= count; ++i) {
        row.samples.push_back(faces[f].measured(row.on.Value(row.first + row.step * i)));
      }
      out.push_back(std::move(row));
    }
  }
  return out;
}

// The largest along an edge, refined between the samples beside the best
// few.
void along_edge(const FaceSamples& face, const EdgeRow& edge, double side, Candidate& best) {
  const auto scored = [&](const Sample& sample) {
    return Candidate{edge.face, sample, sample.past ? -kInfinity : side * sample.value};
  };
  const auto value = [&](double t) { return scored(face.measured(edge.on.Value(t))); };
  const std::size_t count = edge.samples.size();
  std::vector<double> score;
  for (const Sample& sample : edge.samples) {
    score.push_back(scored(sample).score);
  }
  std::vector<std::size_t> order(count);
  for (std::size_t i = 0; i < count; ++i) {
    order[i] = i;
  }
  std::sort(order.begin(), order.end(), [&score](std::size_t a, std::size_t b) { return score[a] > score[b]; });
  for (std::size_t n = 0; n < std::min<std::size_t>(3, count); ++n) {
    const std::size_t i = order[n];
    if (score[i] > best.score) {
      best = scored(edge.samples[i]);
    }
    // Nothing to gain between samples that stay well under the best, or
    // where the distance is the same all along.
    const double beside = std::max(i > 0 ? std::abs(score[i] - score[i - 1]) : 0.0,
                                   i + 1 < count ? std::abs(score[i] - score[i + 1]) : 0.0);
    if (!(score[i] + beside > best.score + 1e-10)) {
      continue;
    }
    double low = edge.first + edge.step * static_cast<double>(i > 0 ? i - 1 : i);
    double high = edge.first + edge.step * static_cast<double>(i + 1 < count ? i + 1 : i);
    constexpr double kGolden = 0.6180339887498949;
    double a = high - kGolden * (high - low);
    double b = low + kGolden * (high - low);
    Candidate ca = value(a);
    Candidate cb = value(b);
    for (int round = 0; round < 45; ++round) {
      if (ca.score > cb.score) {
        high = b;
        b = a;
        cb = ca;
        a = high - kGolden * (high - low);
        ca = value(a);
      } else {
        low = a;
        a = b;
        ca = cb;
        b = low + kGolden * (high - low);
        cb = value(b);
      }
    }
    for (const Candidate& c : {ca, cb}) {
      if (c.score > best.score) {
        best = c;
      }
    }
  }
}

// The largest (`side` 1) or the smallest (-1) distance over the faces.
std::optional<DeviationExtreme> extreme(const std::vector<FaceSamples>& faces, const std::vector<EdgeRow>& edges,
                                        double side, double spacing) {
  std::vector<Candidate> all;
  for (std::size_t f = 0; f < faces.size(); ++f) {
    for (const Sample& sample : faces[f].samples()) {
      if (!sample.past) {
        all.push_back({f, sample, side * sample.value});
      }
    }
  }
  std::sort(all.begin(), all.end(), [](const Candidate& a, const Candidate& b) { return a.score > b.score; });
  std::vector<Candidate> seeds;
  for (const Candidate& c : all) {
    if (seeds.size() >= kSeeds) {
      break;
    }
    const bool apart = std::none_of(seeds.begin(), seeds.end(), [&](const Candidate& s) {
      return s.face == c.face && s.sample.point.Distance(c.sample.point) < 2.0 * spacing;
    });
    // A middle between two points of a hollow border lies a little outside
    // the face: no place of an extreme.
    if (apart && faces[c.face].face().holds(c.sample.uv)) {
      seeds.push_back(c);
    }
  }
  Candidate best;
  for (const Candidate& seed : seeds) {
    const Candidate found = climbed(faces[seed.face], seed.face, seed.sample, side, 0.5 * spacing);
    if (found.score > best.score) {
      best = found;
    }
  }
  for (const EdgeRow& edge : edges) {
    along_edge(faces[edge.face], edge, side, best);
  }
  if (!(best.score > -kInfinity)) {
    return std::nullopt;
  }
  DeviationExtreme out;
  out.value = best.sample.value;
  out.at = best.sample.point;
  out.nearest = best.sample.nearest;
  out.face = faces[best.face].face().index;
  return out;
}

} // namespace

SurfaceDeviation surface_deviation(const Shape& body, const std::vector<int>& faces, const Shape& reference,
                                   const std::vector<int>& reference_faces, const gp_Trsf& placement,
                                   const SurfaceDeviationOptions& options) {
  const CheckedOperation check("surface deviation");
  if (!(options.spacing >= 0.0) || !std::isfinite(options.spacing)) {
    throw std::invalid_argument("the spacing of a surface deviation must be zero or more");
  }
  if (!(options.accuracy > 0.0) || !std::isfinite(options.accuracy)) {
    throw std::invalid_argument("the accuracy of a surface deviation must be greater than zero");
  }
  if (body.face_count() == 0 || reference.face_count() == 0) {
    throw std::invalid_argument("a surface deviation needs a body with faces on both sides");
  }
  const double extent = std::max(detail::faces_extent(body, faces), 1e-3);
  SurfaceDeviation out;
  out.accuracy = options.accuracy;
  out.spacing = options.spacing > 0.0 ? options.spacing : kSpacingShare * extent;
  const std::vector<detail::MeshedFace> meshed =
      detail::meshed_faces(body, faces, TopLoc_Location(), kStartShare * extent, kStartAngle);
  for (int f = 0; f < reference.face_count(); ++f) {
    TopLoc_Location location;
    if (BRep_Tool::Surface(reference.face(f), location).IsNull()) {
      throw std::invalid_argument("the faces of a mesh body have no surfaces and cannot be measured against");
    }
  }
  const detail::NearestOnFaces nearest(reference, reference_faces, TopLoc_Location(placement));
  std::vector<FaceSamples> sampled;
  sampled.reserve(meshed.size());
  for (const detail::MeshedFace& face : meshed) {
    throw_if_cancelled();
    sampled.emplace_back(face, nearest, out.spacing);
  }
  // Round by round over every face. Where the points run out, those that
  // are farthest from what is asked get the rest.
  const std::size_t most = static_cast<std::size_t>(std::max(options.max_points, 1));
  while (std::any_of(sampled.begin(), sampled.end(), [](const FaceSamples& f) { return !f.done(); })) {
    std::vector<FaceSamples::Judged*> wanted;
    std::size_t count = 0;
    std::size_t cost = 0;
    for (FaceSamples& face : sampled) {
      throw_if_cancelled();
      face.judge(out.spacing, options.accuracy);
      count += face.samples().size();
      for (FaceSamples::Judged& now : face.judged()) {
        if (now.need > 1.0) {
          wanted.push_back(&now);
          cost += now.cost;
        }
      }
    }
    if (count + cost > most) {
      std::stable_sort(wanted.begin(), wanted.end(),
                       [](const FaceSamples::Judged* a, const FaceSamples::Judged* b) { return a->need > b->need; });
    }
    for (FaceSamples::Judged* now : wanted) {
      if (count + now->cost > most) {
        break;
      }
      count += now->cost;
      now->split = true;
    }
    for (FaceSamples& face : sampled) {
      face.divide(out);
    }
  }
  if (out.area > 0.0) {
    out.mean /= out.area;
    out.mean_magnitude /= out.area;
    out.rms = std::sqrt(out.rms / out.area);
  }
  for (const FaceSamples& face : sampled) {
    const auto first = static_cast<std::uint32_t>(out.points.size());
    for (const Sample& sample : face.samples()) {
      out.points.push_back(sample.point);
      out.values.push_back(sample.value);
      out.past.push_back(sample.past ? 1 : 0);
    }
    for (const std::array<int, 3>& t : face.triangles()) {
      out.triangles.push_back({first + static_cast<std::uint32_t>(t[0]), first + static_cast<std::uint32_t>(t[1]),
                               first + static_cast<std::uint32_t>(t[2])});
    }
    out.face_triangles.push_back(static_cast<std::uint32_t>(face.triangles().size()));
  }
  throw_if_cancelled();
  const std::vector<EdgeRow> edges = edge_rows(sampled, out.spacing);
  out.largest = extreme(sampled, edges, 1.0, out.spacing);
  out.smallest = extreme(sampled, edges, -1.0, out.spacing);
  return out;
}

} // namespace mitcad::geometry
