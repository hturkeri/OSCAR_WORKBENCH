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
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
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
  FaceSamples(const detail::MeshedFace& face, const detail::NearestOnFaces& reference)
      : m_face(face), m_reference(reference) {
    for (const gp_Pnt2d& uv : face.uv) {
      m_samples.push_back(measured(uv));
    }
    m_pending = face.triangles;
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
  std::size_t pending() const { return m_pending.size(); }
  const std::vector<Sample>& samples() const { return m_samples; }
  const std::vector<std::array<int, 3>>& triangles() const { return m_kept; }
  const detail::MeshedFace& face() const { return m_face; }

  // One round of halving; `last` keeps the triangles however coarse.
  void refine(double spacing, double accuracy, bool last, SurfaceDeviation& out) {
    std::vector<std::array<int, 3>> next;
    for (const std::array<int, 3>& t : m_pending) {
      const std::array<int, 3> mid{middle(t[0], t[1]), middle(t[1], t[2]), middle(t[2], t[0])};
      bool split = false;
      double apart = 0.0;
      double longest = 0.0;
      int past = 0;
      for (std::size_t k = 0; k < 3; ++k) {
        const Sample& a = at(t[k]);
        const Sample& b = at(t[(k + 1) % 3]);
        const Sample& m = at(mid[k]);
        longest = std::max(longest, a.point.Distance(b.point));
        past += (a.past ? 1 : 0) + (m.past ? 1 : 0);
        if (!a.past && !b.past && !m.past) {
          apart = std::max(apart, std::abs(m.value - 0.5 * (a.value + b.value)));
        }
      }
      split = longest > spacing || apart > accuracy || (past > 0 && past < 6 && longest > kBorderShare * spacing);
      // A step at an edge of the reference can never be resolved.
      if (longest < 1e-4 * spacing) {
        split = false;
      }
      if (split && !last) {
        next.push_back({t[0], mid[0], mid[2]});
        next.push_back({mid[0], t[1], mid[1]});
        next.push_back({mid[2], mid[1], t[2]});
        next.push_back({mid[0], mid[1], mid[2]});
        continue;
      }
      if (split) {
        out.complete = false;
      }
      out.resolved = std::max(out.resolved, apart);
      keep(t, mid, out);
    }
    m_pending = std::move(next);
  }

private:
  const Sample& at(int i) const { return m_samples[static_cast<std::size_t>(i)]; }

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
  std::vector<std::array<int, 3>> m_kept;
  std::map<std::pair<int, int>, int> m_middles;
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

// The largest along the face's edges, refined between the samples beside
// the best few.
void along_edges(const FaceSamples& face, std::size_t index, double side, double spacing, Candidate& best) {
  for (TopExp_Explorer it(face.face().face, TopAbs_EDGE); it.More(); it.Next()) {
    const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
    if (BRep_Tool::Degenerated(edge)) {
      continue;
    }
    const BRepAdaptor_Curve2d on(edge, face.face().face);
    const double first = on.FirstParameter();
    const double last = on.LastParameter();
    double length = 0.0;
    gp_Pnt before;
    for (int i = 0; i <= 32; ++i) {
      const gp_Pnt2d uv = on.Value(first + (last - first) * i / 32);
      const gp_Pnt p = face.face().surface->Value(uv.X(), uv.Y());
      length += i > 0 ? p.Distance(before) : 0.0;
      before = p;
    }
    const int count = std::clamp(static_cast<int>(std::ceil(length / spacing)), 8, 400);
    const auto value = [&](double t) {
      Candidate c{index, face.measured(on.Value(t)), -kInfinity};
      c.score = c.sample.past ? -kInfinity : side * c.sample.value;
      return c;
    };
    std::vector<Candidate> row;
    for (int i = 0; i <= count; ++i) {
      row.push_back(value(first + (last - first) * i / count));
    }
    std::vector<std::size_t> order(row.size());
    for (std::size_t i = 0; i < order.size(); ++i) {
      order[i] = i;
    }
    std::sort(order.begin(), order.end(), [&row](std::size_t a, std::size_t b) { return row[a].score > row[b].score; });
    for (std::size_t n = 0; n < std::min<std::size_t>(3, order.size()); ++n) {
      const std::size_t i = order[n];
      if (row[i].score > best.score) {
        best = row[i];
      }
      // Nothing to gain between samples that stay well under the best.
      const double beside = std::max(i > 0 ? std::abs(row[i].score - row[i - 1].score) : 0.0,
                                     i + 1 < row.size() ? std::abs(row[i].score - row[i + 1].score) : 0.0);
      if (row[i].score + beside < best.score) {
        continue;
      }
      const double step = (last - first) / count;
      double low = std::max(first, first + (static_cast<double>(i) - 1.0) * step);
      double high = std::min(last, first + (static_cast<double>(i) + 1.0) * step);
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
}

// The largest (`side` 1) or the smallest (-1) distance over the faces.
std::optional<DeviationExtreme> extreme(const std::vector<FaceSamples>& faces, double side, double spacing) {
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
  for (std::size_t f = 0; f < faces.size(); ++f) {
    along_edges(faces[f], f, side, spacing, best);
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
  const detail::NearestOnFaces nearest(reference, reference_faces, TopLoc_Location(placement));
  std::vector<FaceSamples> sampled;
  sampled.reserve(meshed.size());
  for (const detail::MeshedFace& face : meshed) {
    throw_if_cancelled();
    sampled.emplace_back(face, nearest);
  }
  // The points there would be after another round, its triangles halved and
  // measured: three middles a triangle at most, and three of each quarter.
  const auto next_total = [&sampled] {
    std::size_t count = 0;
    for (const FaceSamples& face : sampled) {
      count += face.samples().size() + 9 * face.pending();
    }
    return count;
  };
  // Round by round over every face, so that where the points run out all
  // faces are measured alike.
  const std::size_t most = static_cast<std::size_t>(std::max(options.max_points, 1));
  bool last = false;
  while (std::any_of(sampled.begin(), sampled.end(), [](const FaceSamples& f) { return !f.done(); })) {
    last = last || next_total() > most;
    for (FaceSamples& face : sampled) {
      throw_if_cancelled();
      face.refine(out.spacing, options.accuracy, last, out);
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
  out.largest = extreme(sampled, 1.0, out.spacing);
  out.smallest = extreme(sampled, -1.0, out.spacing);
  return out;
}

} // namespace mitcad::geometry
