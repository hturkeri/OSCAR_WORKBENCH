// SPDX-License-Identifier: MIT
// Match Surface on trimmed faces, chosen edges, closed chains, parts of a
// chain and with G3 (surface_fills.hpp, match_surface). The face's surface
// S is moved by a field D of displacements over its parameters: the
// smoothest spline field that puts the chain on the target's (G0), turns
// the surface into the target's tangent planes there (G1), gives it the
// target's curvature across (G2) and the rate that changes (G3), and is
// nothing along the edges that stay. S + D is trimmed by the face's own
// curves in the parameters. The conditions of each order are set for the
// normal's direction only: what they leave free (how the parameters slide
// in the surface) is taken from the field that meets the orders below, so
// the edges beside the chain are not forced. The result is measured, with a
// finer field where it misses, and refused where no field meets it.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <limits>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <BRepAdaptor_Surface.hxx>
#include <BRepBndLib.hxx>
#include <BRepTools.hxx>
#include <BRepTools_WireExplorer.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <Geom2d_Curve.hxx>
#include <GeomAbs_Shape.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_RectangularTrimmedSurface.hxx>
#include <Geom_Surface.hxx>
#include <NCollection_Array1.hxx>
#include <TopAbs_Orientation.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec2d.hxx>

#include "face_select.hpp"
#include "sheet_edges.hpp"
#include "spline_field.hpp"
#include "surface_chains.hpp"
#include "surface_contact.hpp"
#include "util.hpp"

namespace mitcad::geometry::detail {
namespace {

constexpr double kPi = 3.14159265358979323846;
// Parts of a chain shorter than this share are not matched.
constexpr double kLeastRange = 0.01;
// The most of a chain a matched part takes to return to where the face was.
constexpr double kReturn = 0.25;

// One edge of the face as its boundary runs, the face on the left in the
// parameters.
struct BoundaryPiece {
  int edge = -1;
  occ::handle<Geom2d_Curve> curve;
  double from = 0.0; // the curve's parameters, in the way it runs
  double to = 0.0;
  bool seam = false;
  bool degenerate = false;
  bool shared = false; // with another face of the body

  gp_Pnt2d uv(double share) const { return curve->Value(from + (to - from) * share); }
};

struct BoundaryLoop {
  std::vector<BoundaryPiece> pieces;
  bool outer = false;
};

// The face, its surface and its boundary.
struct Patch {
  TopoDS_Face face; // forward
  bool reversed = false;
  occ::handle<Geom_Surface> surface;
  GeomAdaptor_Surface adaptor;
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  bool around_u = false; // the face goes all the way round and meets itself
  bool around_v = false;
  double scale_u = 1.0; // mm a unit of the parameter, about
  double scale_v = 1.0;
  std::vector<BoundaryLoop> loops;

  gp_Pnt point(const gp_Pnt2d& uv) const { return adaptor.Value(uv.X(), uv.Y()); }
};

Patch patch_of(const Shape& body, int f) {
  Patch patch;
  const TopoDS_Face& face = body.face(f);
  patch.reversed = face.Orientation() == TopAbs_REVERSED;
  patch.face = TopoDS::Face(face.Oriented(TopAbs_FORWARD));
  patch.surface = BRep_Tool::Surface(patch.face);
  BRepTools::UVBounds(patch.face, patch.u1, patch.u2, patch.v1, patch.v2);
  if (!(patch.u2 > patch.u1 && patch.v2 > patch.v1)) {
    throw std::runtime_error("match surface: the face has no extent");
  }
  patch.adaptor.Load(patch.surface);
  constexpr int kSteps = 8;
  double du = 0.0;
  double dv = 0.0;
  for (int i = 0; i <= kSteps; ++i) {
    for (int j = 0; j <= kSteps; ++j) {
      gp_Pnt p;
      gp_Vec a, b;
      patch.adaptor.D1(patch.u1 + (patch.u2 - patch.u1) * i / kSteps, patch.v1 + (patch.v2 - patch.v1) * j / kSteps, p,
                       a, b);
      du += a.Magnitude();
      dv += b.Magnitude();
    }
  }
  patch.scale_u = std::max(du / ((kSteps + 1) * (kSteps + 1)), 1.0e-9);
  patch.scale_v = std::max(dv / ((kSteps + 1) * (kSteps + 1)), 1.0e-9);
  const EdgeFaces edge_faces(body);
  const TopoDS_Wire outer = BRepTools::OuterWire(patch.face);
  for (TopExp_Explorer w(patch.face, TopAbs_WIRE); w.More(); w.Next()) {
    const TopoDS_Wire& wire = TopoDS::Wire(w.Current());
    BoundaryLoop loop;
    loop.outer = wire.IsSame(outer);
    int edges = 0;
    for (TopExp_Explorer e(wire, TopAbs_EDGE); e.More(); e.Next()) {
      ++edges;
    }
    for (BRepTools_WireExplorer it(wire, patch.face); it.More(); it.Next()) {
      const TopoDS_Edge& edge = it.Current();
      BoundaryPiece piece;
      double first = 0.0;
      double last = 0.0;
      piece.curve = BRep_Tool::CurveOnSurface(edge, patch.face, first, last);
      if (piece.curve.IsNull()) {
        throw std::runtime_error("match surface: an edge has no curve on its face");
      }
      const bool back = edge.Orientation() == TopAbs_REVERSED;
      piece.from = back ? last : first;
      piece.to = back ? first : last;
      piece.edge = body.edge_index(edge);
      piece.seam = BRep_Tool::IsClosed(edge, patch.face);
      piece.degenerate = BRep_Tool::Degenerated(edge);
      if (piece.seam) {
        const gp_Pnt2d a = piece.uv(0.0);
        const gp_Pnt2d b = piece.uv(1.0);
        (std::abs(b.X() - a.X()) / (patch.u2 - patch.u1) < std::abs(b.Y() - a.Y()) / (patch.v2 - patch.v1)
             ? patch.around_u
             : patch.around_v) = true;
      } else if (!piece.degenerate && piece.edge >= 0) {
        for (const int beside : edge_faces.at(piece.edge)) {
          piece.shared = piece.shared || beside != f;
        }
      }
      loop.pieces.push_back(piece);
    }
    if (static_cast<int>(loop.pieces.size()) != edges) {
      throw std::runtime_error("match surface: the face's boundary could not be followed");
    }
    patch.loops.push_back(loop);
  }
  return patch;
}

// A chain of the face's edges by the share of its length, on the surface.
struct SourceChain {
  std::size_t loop = 0;
  std::vector<BoundaryPiece> pieces;
  std::vector<ArcLength> lengths; // of each piece's share 0 to 1
  std::vector<double> starts;
  double length = 0.0;
  bool closed = false;

  // The parameters at a share of the length and the direction it runs
  // there, on the piece given back.
  std::size_t at(double share, gp_Pnt2d& uv, gp_Vec2d& along) const {
    const double wanted = std::clamp(share, 0.0, 1.0) * length;
    std::size_t k = pieces.size() - 1;
    while (k > 0 && starts[k] > wanted) {
      --k;
    }
    const BoundaryPiece& piece = pieces[k];
    const double t = lengths[k].parameter(wanted - starts[k]);
    gp_Pnt2d p;
    gp_Vec2d d;
    piece.curve->D1(piece.from + (piece.to - piece.from) * t, p, d);
    uv = p;
    along = d * (piece.to - piece.from);
    return k;
  }
};

SourceChain source_chain(const Patch& patch, std::size_t loop, std::vector<BoundaryPiece> pieces) {
  SourceChain chain;
  chain.loop = loop;
  chain.pieces = std::move(pieces);
  for (const BoundaryPiece& piece : chain.pieces) {
    const auto speed = [&](double share) {
      gp_Pnt2d uv;
      gp_Vec2d d;
      piece.curve->D1(piece.from + (piece.to - piece.from) * share, uv, d);
      gp_Pnt p;
      gp_Vec du, dv;
      patch.adaptor.D1(uv.X(), uv.Y(), p, du, dv);
      return (du * d.X() + dv * d.Y()).Magnitude() * std::abs(piece.to - piece.from);
    };
    chain.starts.push_back(chain.length);
    chain.lengths.emplace_back(speed, 0.0, 1.0);
    chain.length += chain.lengths.back().length();
  }
  if (!(chain.length > 0.0)) {
    throw std::invalid_argument("match surface: the face's chain has no length");
  }
  const gp_Pnt start = patch.point(chain.pieces.front().uv(0.0));
  const gp_Pnt end = patch.point(chain.pieces.back().uv(1.0));
  chain.closed = start.Distance(end) < std::max(1.0e-4, 1.0e-6 * chain.length);
  return chain;
}

// The boundary split into chains: between seams and poles, and with
// `corners` also where it turns in the parameters.
std::vector<SourceChain> boundary_chains(const Patch& patch, bool corners) {
  std::vector<SourceChain> chains;
  for (std::size_t l = 0; l < patch.loops.size(); ++l) {
    const std::vector<BoundaryPiece>& pieces = patch.loops[l].pieces;
    const std::size_t n = pieces.size();
    const auto splits = [&](std::size_t k) { // between piece k and the next
      const BoundaryPiece& a = pieces[k];
      const BoundaryPiece& b = pieces[(k + 1) % n];
      if (a.seam || b.seam || a.degenerate || b.degenerate) {
        return true;
      }
      if (!corners) {
        return false;
      }
      const auto way = [&](const BoundaryPiece& piece, double share) {
        gp_Pnt2d p;
        gp_Vec2d d;
        piece.curve->D1(piece.from + (piece.to - piece.from) * share, p, d);
        d *= piece.to - piece.from;
        return gp_Vec2d(d.X() * patch.scale_u, d.Y() * patch.scale_v);
      };
      return std::abs(way(a, 1.0).Angle(way(b, 0.0))) > 15.0 * kPi / 180.0;
    };
    std::size_t first = n;
    for (std::size_t k = 0; k < n && first == n; ++k) {
      if (splits(k)) {
        first = (k + 1) % n;
      }
    }
    const bool whole = first == n;
    std::vector<BoundaryPiece> run;
    for (std::size_t i = 0; i < n; ++i) {
      const std::size_t k = ((whole ? 0 : first) + i) % n;
      if (!pieces[k].seam && !pieces[k].degenerate) {
        run.push_back(pieces[k]);
      }
      if (!run.empty() && (i + 1 == n || splits(k))) {
        chains.push_back(source_chain(patch, l, run));
        run.clear();
      }
    }
  }
  return chains;
}

std::string named_face(const Shape& body, int f) { return primary_name(body, f); }

// The chain of the face that is matched: the edges chosen, else the side
// nearest the target.
SourceChain chosen_chain(const Shape& body, int f, const Patch& patch, const MatchEdges& edges,
                         const ChainCurve& target) {
  if (edges.edges.empty() && edges.openings.empty()) {
    std::optional<SourceChain> best;
    double nearest = std::numeric_limits<double>::infinity();
    std::vector<gp_Pnt> there;
    for (int i = 0; i <= 200; ++i) {
      there.push_back(target.point(target.place(i / 200.0)));
    }
    for (SourceChain& chain : boundary_chains(patch, !target.closed())) {
      if (chain.closed != target.closed()) {
        continue;
      }
      double sum = 0.0;
      constexpr int kSteps = 16;
      for (int i = 0; i <= kSteps; ++i) {
        gp_Pnt2d uv;
        gp_Vec2d along;
        chain.at(static_cast<double>(i) / kSteps, uv, along);
        const gp_Pnt p = patch.point(uv);
        double least = std::numeric_limits<double>::infinity();
        for (const gp_Pnt& q : there) {
          least = std::min(least, p.Distance(q));
        }
        sum += least;
      }
      if (sum < nearest) {
        nearest = sum;
        best = std::move(chain);
      }
    }
    if (!best) {
      const std::string why = target.closed() ? "match surface: the target's edges close into a loop, but no loop of "
                                                "the face's edges does"
                                              : "match surface: the target's edges are an open chain, but the face has "
                                                "only closed loops; choose the edges of the face to match";
      throw std::invalid_argument(face_error(named_face(body, f), why, why + " (face " + named_face(body, f) + ")"));
    }
    return *best;
  }
  const std::vector<int> picked = sheet_edges(body, edges.edges, edges.openings);
  std::set<int> left(picked.begin(), picked.end());
  for (std::size_t l = 0; l < patch.loops.size(); ++l) {
    const std::vector<BoundaryPiece>& pieces = patch.loops[l].pieces;
    const std::size_t n = pieces.size();
    std::vector<char> in(n, 0);
    std::size_t count = 0;
    for (std::size_t k = 0; k < n; ++k) {
      if (left.count(pieces[k].edge) != 0) {
        if (pieces[k].seam) {
          throw std::invalid_argument(
              edge_error(body.edge_name(pieces[k].edge),
                         "match surface: a chosen edge is where the face meets itself, which cannot be matched",
                         "match surface: edge " + body.edge_name(pieces[k].edge) + " is a seam of the face"));
        }
        in[k] = 1;
        ++count;
      }
    }
    if (count == 0) {
      continue;
    }
    std::size_t first = 0;
    if (count < n) {
      while (!(in[first] != 0 && in[(first + n - 1) % n] == 0)) {
        ++first;
      }
    }
    std::vector<BoundaryPiece> run;
    for (std::size_t i = 0; i < n && in[(first + i) % n] != 0; ++i) {
      run.push_back(pieces[(first + i) % n]);
      left.erase(run.back().edge);
    }
    if (run.size() != count) {
      throw std::invalid_argument("match surface: the chosen edges of the face do not join into one chain");
    }
    if (!left.empty()) {
      break;
    }
    return source_chain(patch, l, run);
  }
  if (left.size() == picked.size() || left.empty()) {
    const std::string name = body.edge_name(picked.front());
    throw std::invalid_argument(edge_error(name, "match surface: a chosen edge does not bound the face to match",
                                           "match surface: edge " + name + " does not bound face " +
                                               named_face(body, f)));
  }
  const std::string name = body.edge_name(*left.begin());
  throw std::invalid_argument(
      edge_error(name, "match surface: the chosen edges are not one chain of the face to match",
                 "match surface: edge " + name + " is not in one chain of face " + named_face(body, f) +
                     " with the other chosen edges"));
}

// Which place of the target's chain each place of the face's meets.
struct Pairing {
  double start = 0.0;
  double slope = 1.0;
  double from = 0.0; // the part of the face's chain that is matched
  double to = 1.0;
  // Corners that meet corners, and the ends between them: the shares of
  // both, the first's rising. Straight between; empty: straight throughout.
  std::vector<std::array<double, 2>> corners;

  double operator()(double share) const {
    if (corners.empty()) {
      return start + slope * share;
    }
    std::size_t k = 1;
    while (k + 1 < corners.size() && corners[k][0] < share) {
      ++k;
    }
    const auto& [s1, t1] = corners[k - 1];
    const auto& [s2, t2] = corners[k];
    return t1 + (t2 - t1) * (share - s1) / (s2 - s1);
  }
};

// Where the face's chain turns by more than kCorner between two edges.
std::vector<double> corners_of(const Patch& patch, const SourceChain& source) {
  const auto way = [&](const BoundaryPiece& piece, double share) {
    gp_Pnt2d uv;
    gp_Vec2d d;
    piece.curve->D1(piece.from + (piece.to - piece.from) * share, uv, d);
    gp_Pnt p;
    gp_Vec du, dv;
    patch.adaptor.D1(uv.X(), uv.Y(), p, du, dv);
    return (du * d.X() + dv * d.Y()) * (piece.to - piece.from);
  };
  std::vector<double> found;
  const std::size_t n = source.pieces.size();
  for (std::size_t k = source.closed ? 0 : 1; k < n; ++k) {
    const gp_Vec a = way(source.pieces[(k + n - 1) % n], 1.0);
    const gp_Vec b = way(source.pieces[k], 0.0);
    if (a.Magnitude() > 0.0 && b.Magnitude() > 0.0 && a.Angle(b) > kCorner) {
      found.push_back(source.starts[k] / source.length);
    }
  }
  return found;
}

// Puts the corners of the matched part onto the target's corners that they
// come nearest to.
void pair_corners(Pairing& pairing, const std::vector<double>& ours, const std::vector<double>& theirs, bool closed) {
  constexpr double kReach = 0.08;
  std::vector<std::array<double, 2>> pairs;
  for (const double share : ours) {
    if (!closed && (share <= pairing.from + 1.0e-6 || share >= pairing.to - 1.0e-6)) {
      continue;
    }
    const double wanted = pairing(share);
    double best = 2.0 * kReach;
    for (const double corner : theirs) {
      double off = corner - wanted;
      if (closed) {
        off -= std::round(off);
      }
      if (std::abs(off) < std::abs(best)) {
        best = off;
      }
    }
    if (std::abs(best) <= kReach) {
      pairs.push_back({share, wanted + best});
    }
  }
  if (pairs.empty()) {
    return;
  }
  if (closed) {
    // Round past both ends.
    std::vector<std::array<double, 2>> round;
    for (const int turn : {-1, 0, 1}) {
      for (const std::array<double, 2>& pair : pairs) {
        round.push_back({pair[0] + turn, pair[1] + turn * pairing.slope});
      }
    }
    pairs = round;
  } else {
    pairs.insert(pairs.begin(), {pairing.from, pairing(pairing.from)});
    pairs.push_back({pairing.to, pairing(pairing.to)});
  }
  for (std::size_t k = 1; k < pairs.size(); ++k) {
    if (!((pairs[k][1] - pairs[k - 1][1]) * pairing.slope > 0.0)) {
      return; // two corners at one
    }
  }
  pairing.corners = pairs;
}

std::array<double, 2> checked_range(const std::array<double, 2>& range, const char* which) {
  if (!(range[0] >= 0.0 && range[1] <= 1.0 && range[1] - range[0] >= kLeastRange)) {
    char text[200];
    std::snprintf(text, sizeof text,
                  "match surface: the matched part of the %s runs from a smaller to a larger share of its length, "
                  "both between 0 and 1",
                  which);
    throw std::invalid_argument(text);
  }
  return range;
}

Pairing paired(const Patch& patch, const SourceChain& source, const ChainCurve& target, const MatchEdges& edges) {
  const auto point = [&](double share) {
    gp_Pnt2d uv;
    gp_Vec2d along;
    source.at(share, uv, along);
    return patch.point(uv);
  };
  const auto there = [&](double share) { return target.point(target.place(share)); };
  Pairing pairing;
  if (source.closed) {
    if (edges.range || edges.target_range) {
      throw std::invalid_argument(
          "match surface: a closed chain has no ends to match a part between; it is matched all the way round");
    }
    // The start and the way round that leave the pairs nearest each other.
    constexpr int kSteps = 48;
    std::vector<gp_Pnt> ours;
    for (int i = 0; i < kSteps; ++i) {
      ours.push_back(point(static_cast<double>(i) / kSteps));
    }
    const auto apart = [&](double start, double slope) {
      double sum = 0.0;
      for (int i = 0; i < kSteps; ++i) {
        sum += ours[static_cast<std::size_t>(i)].SquareDistance(there(start + slope * i / kSteps));
      }
      return sum;
    };
    double best = std::numeric_limits<double>::infinity();
    constexpr int kStarts = 96;
    for (const double slope : {1.0, -1.0}) {
      for (int i = 0; i < kStarts; ++i) {
        const double sum = apart(static_cast<double>(i) / kStarts, slope);
        if (sum < best) {
          best = sum;
          pairing.start = static_cast<double>(i) / kStarts;
          pairing.slope = slope;
        }
      }
    }
    // Refined between the starts beside the best (golden section).
    double a = pairing.start - 1.0 / kStarts;
    double b = pairing.start + 1.0 / kStarts;
    const double part = 0.5 * (std::sqrt(5.0) - 1.0);
    for (int i = 0; i < 40; ++i) {
      const double x = b - part * (b - a);
      const double y = a + part * (b - a);
      (apart(x, pairing.slope) < apart(y, pairing.slope) ? b : a) =
          apart(x, pairing.slope) < apart(y, pairing.slope) ? y : x;
    }
    pairing.start = 0.5 * (a + b);
    pair_corners(pairing, corners_of(patch, source), target.corners(), true);
    return pairing;
  }
  std::array<double, 2> range{0.0, 1.0};
  if (edges.range) {
    range = checked_range(*edges.range, "face's edges");
  }
  std::array<double, 2> meets = range;
  if (edges.target_range) {
    meets = checked_range(*edges.target_range, "target's edges");
  }
  if (patch.reversed) {
    // The face's boundary runs the other way round than its surface's.
    range = {1.0 - range[1], 1.0 - range[0]};
    meets = {1.0 - meets[1], 1.0 - meets[0]};
  }
  const gp_Pnt start = point(0.0);
  const gp_Pnt end = point(1.0);
  const bool back = start.Distance(there(1.0)) + end.Distance(there(0.0)) <
                    start.Distance(there(0.0)) + end.Distance(there(1.0));
  pairing.from = range[0];
  pairing.to = range[1];
  pairing.slope = (meets[1] - meets[0]) / (range[1] - range[0]);
  pairing.start = meets[0] - pairing.slope * range[0];
  if (back) {
    pairing.slope = -pairing.slope;
    pairing.start = 1.0 - pairing.start;
  }
  pair_corners(pairing, corners_of(patch, source), target.corners(), false);
  return pairing;
}

// Where the rate at which the target's curvature changes jumps (across a knot
// of its face), a surface that does not jump there goes from one to the other
// over this many of its own spans to either side, and no more than this share
// of the matched part.
constexpr double kRateSpans = 2.0;
constexpr double kRateReach = 0.02;

// How far from the chain, in sizes of it, the face moves at most where it is
// too long for the whole of it to.
constexpr double kNeighbourhood = 4.0;

// How many multiplications the fields of one match take together, about,
// before no finer one is begun.
constexpr double kMostWork = 2.5e10;

// A field that turns more sharply than this many times the smooth guide does
// has bumps, as one too coarse for what it is to meet gets: a finer one is
// tried.
constexpr double kRough = 1.8;

// How fast the surface runs inward, for a chain of the size.
double place_speed(const gp_Vec& inward, double size) { return std::max(inward.Magnitude(), 0.1 * size); }

// Inward along the parameters from an edge that runs `along` (the face on
// its left), `size` mm long on the surface, square to the edge there.
gp_Vec2d inward_of(const Patch& patch, const gp_Pnt2d& uv, const gp_Vec2d& along, double size, double left) {
  const SurfacePoint here(patch.adaptor, uv.X(), uv.Y(), 1);
  const gp_Vec2d turned(-along.Y() * left, along.X() * left);
  if (here.regular()) {
    const gp_Vec tangent = here.first(along);
    if (tangent.Magnitude() > 1.0e-12) {
      gp_Vec across = here.normal().Crossed(tangent);
      across.Normalize();
      gp_Vec2d d = here.parameters(across * size);
      if (d.Dot(turned) < 0.0) {
        d.Reverse();
      }
      return d;
    }
  }
  // At a pole: straight across in the parameters.
  const gp_Vec2d d(turned.X() * patch.scale_v, turned.Y() * patch.scale_u);
  const double length = std::hypot(d.X() * patch.scale_u, d.Y() * patch.scale_v);
  return length > 0.0 ? d * (size / length) : d;
}

// The surface's own knots inside (first, last), each with how many
// derivatives are continuous across it.
std::vector<SplineBreak> surface_breaks(const Patch& patch, bool along_u, double first, double last, int& degree,
                                        bool& exact) {
  std::vector<SplineBreak> found;
  occ::handle<Geom_Surface> basis = patch.surface;
  while (const auto trimmed = occ::down_cast<Geom_RectangularTrimmedSurface>(basis)) {
    basis = trimmed->BasisSurface();
  }
  const double margin = 1.0e-9 * (last - first);
  const auto spline = occ::down_cast<Geom_BSplineSurface>(basis);
  exact = false;
  if (!spline.IsNull()) {
    degree = std::max(degree, along_u ? spline->UDegree() : spline->VDegree());
    exact = !spline->IsURational() && !spline->IsVRational();
    if (!(along_u ? spline->IsUPeriodic() : spline->IsVPeriodic())) {
      const int p = along_u ? spline->UDegree() : spline->VDegree();
      const int n = along_u ? spline->NbUKnots() : spline->NbVKnots();
      for (int k = 2; k < n; ++k) {
        const double x = along_u ? spline->UKnot(k) : spline->VKnot(k);
        if (x > first + margin && x < last - margin) {
          found.push_back({x, std::max(0, p - (along_u ? spline->UMultiplicity(k) : spline->VMultiplicity(k)))});
        }
      }
      return found;
    }
  }
  const GeomAdaptor_Surface part(patch.surface, along_u ? first : patch.u1, along_u ? last : patch.u2,
                                 along_u ? patch.v1 : first, along_u ? patch.v2 : last);
  // Knots where the surface is not C(c + 1) are at most C(c).
  int c = 0;
  for (const GeomAbs_Shape order : {GeomAbs_C1, GeomAbs_C2, GeomAbs_C3, GeomAbs_CN}) {
    const int n = along_u ? part.NbUIntervals(order) : part.NbVIntervals(order);
    NCollection_Array1<double> knots(1, n + 1);
    along_u ? part.UIntervals(knots, order) : part.VIntervals(knots, order);
    for (int k = 2; k <= n; ++k) {
      const double x = knots(k);
      const bool known = std::any_of(found.begin(), found.end(),
                                     [&](const SplineBreak& b) { return std::abs(b.at - x) <= margin; });
      if (!known && x > first + margin && x < last - margin) {
        found.push_back({x, c});
      }
    }
    ++c;
  }
  return found;
}

// Knots over [first, last], `finest` mm apart within [low, high] (where the
// chain lies) and growing apart away from it.
std::vector<double> graded(double first, double last, double scale, double low, double high, double finest,
                           bool periodic, int least) {
  const double period = last - first;
  const double widest = std::max(finest, period * scale / 8.0);
  const auto spacing = [&](double x) {
    double off = std::max({low - x, x - high, 0.0});
    if (periodic) {
      off = std::min({off, std::max(low - (x - period), 0.0), std::max((x + period) - high, 0.0)});
      off = std::max(off, 0.0);
    }
    return std::min(finest + 0.3 * off * scale, widest) / scale;
  };
  constexpr int kSteps = 4000;
  std::vector<double> sums{0.0};
  for (int i = 0; i < kSteps; ++i) {
    sums.push_back(sums.back() + period / kSteps / spacing(first + period * (i + 0.5) / kSteps));
  }
  const int count = std::max(static_cast<int>(std::ceil(sums.back())), least);
  std::vector<double> knots;
  std::size_t at = 0;
  for (int k = 1; k < count; ++k) {
    const double wanted = sums.back() * k / count;
    while (sums[at + 1] < wanted) {
      ++at;
    }
    knots.push_back(first +
                    period * (static_cast<double>(at) + (wanted - sums[at]) / (sums[at + 1] - sums[at])) / kSteps);
  }
  return knots;
}

// `more` added to `breaks` where no knot lies within `near` of it.
void add_breaks(std::vector<SplineBreak>& breaks, const std::vector<SplineBreak>& more, double near) {
  const std::vector<SplineBreak> before = breaks;
  for (const SplineBreak& knot : more) {
    const bool close = std::any_of(before.begin(), before.end(),
                                   [&](const SplineBreak& b) { return std::abs(b.at - knot.at) <= near; });
    if (!close) {
      breaks.push_back(knot);
    }
  }
}

// Two lists of knots as one, each keeping the lower continuity.
std::vector<SplineBreak> joined_breaks(std::vector<SplineBreak> breaks, const std::vector<SplineBreak>& more,
                                       double near) {
  for (const SplineBreak& knot : more) {
    const auto same = std::find_if(breaks.begin(), breaks.end(),
                                   [&](const SplineBreak& b) { return std::abs(b.at - knot.at) <= near; });
    if (same == breaks.end()) {
      breaks.push_back(knot);
    } else {
      same->continuity = std::min(same->continuity, knot.continuity);
    }
  }
  return breaks;
}

int order_of(Continuity continuity) {
  switch (continuity) {
  case Continuity::G0:
    return 0;
  case Continuity::G1:
    return 1;
  case Continuity::G2:
    return 2;
  case Continuity::G3:
    break;
  }
  return 3;
}

const char* words_of(Continuity continuity) {
  switch (continuity) {
  case Continuity::G0:
    return "touching";
  case Continuity::G1:
    return "tangent (G1)";
  case Continuity::G2:
    return "with the same curvature (G2)";
  case Continuity::G3:
    break;
  }
  return "with the same change of curvature (G3)";
}

class TrimmedMatch {
public:
  TrimmedMatch(const Shape& body, int f, const EdgeChain& target, Continuity continuity, const MatchEdges& edges)
      : m_body(body), m_f(f), m_continuity(continuity), m_order(order_of(continuity)), m_patch(patch_of(body, f)),
        m_target(joined_chain(target, continuity != Continuity::G0, "match surface")),
        m_source(chosen_chain(body, f, m_patch, edges, m_target)) {
    if (m_source.closed != m_target.closed()) {
      throw std::invalid_argument(m_source.closed
                                      ? "match surface: the face's edges close into a loop, but the target's edges "
                                        "are an open chain"
                                      : "match surface: the target's edges close into a loop, but the face's edges "
                                        "are an open chain");
    }
    m_pairing = paired(m_patch, m_source, m_target, edges);
    Bnd_Box box;
    BRepBndLib::Add(body.occt(), box, false);
    BRepBndLib::Add(target.body->occt(), box, false);
    m_size = std::max(std::sqrt(box.SquareExtent()), 1.0e-3);
    if (m_order == 3) {
      m_jumps = m_target.rate_jumps(m_size);
    }
    find_left();
    find_kept();
    refuse_shared_chain();
    refuse_shared_beside();
  }

  TopoDS_Face face() {
    // Finer and finer fields until the border keeps well within what is
    // allowed; the best is taken when the time is up.
    std::optional<BorderMiss> best;
    occ::handle<Geom_BSplineSurface> surface;
    std::optional<std::string> spoilt;
    double rough = 0.0;
    std::size_t stepped = 0;
    const auto good = [&] { return best && best->share <= 0.4 && !spoilt && rough <= kRough; };
    // Whether a surface is better than the best so far: one that is in
    // shape, then one that meets the target, then one without bumps.
    const auto better = [&](const BorderMiss& miss, bool bad, double bumps) {
      if (!best || spoilt.has_value() != bad) {
        return !best || spoilt.has_value();
      }
      const bool meets = miss.share <= 0.95;
      if (meets != (best->share <= 0.95)) {
        return meets;
      }
      if (meets && std::max(bumps, rough) > kRough) {
        return bumps < rough;
      }
      return miss.share < best->share;
    };
    // Where the conditions are hard to meet together, holding them harder
    // meets them in fewer steps, at some loss of evenness; and where the way
    // the parameters slide in the surface folds it, another way is tried.
    // Only a part of a chain needs a guide fine enough for the way back.
    struct Attempt {
      double hold;
      Guide guide;
    };
    const Guide even{8.0, 0.0, 0.15, 1.0e4, false};
    const Guide square{8.0, 0.0, 0.0, 1.0e4, true};
    // The rate takes a firmer hold to be met in few steps.
    const double firm = m_order == 3 ? 1.0e6 : 1.0e4;
    const auto quick = [](double spans) { return Guide{8.0, spans, 0.0, 1.0e8, false}; };
    const std::vector<Attempt> attempts =
        m_rest.empty() ? std::vector<Attempt>{{firm, even}, {firm, square}, {100.0 * firm, even}}
                       : std::vector<Attempt>{{1.0e4, quick(3.0)}, {1.0e4, quick(4.0)}, {1.0e4, quick(2.0)},
                                              {1.0e6, quick(3.0)}};
    for (std::size_t attempt = 0; attempt < attempts.size() && !good(); ++attempt) {
      if (attempt > 0 && best && best->share <= 0.95 && !spoilt) {
        break;
      }
      m_way = attempts[attempt].guide;
      m_guide.reset();
      double before = std::numeric_limits<double>::infinity();
      int spoils = 0;
      for (const int fineness : {8, 16, 32, 56, 84}) {
        throw_if_cancelled();
        // Well enough where a finer field takes much longer.
        if (fineness > 32 && m_work > 0.01 * kMostWork && best && best->share <= 0.7 && !spoilt && rough <= kRough) {
          break;
        }
        // Equations too uneven to be solved: of a face far longer than its
        // chain only what is near moves; else the conditions are held less.
        occ::handle<Geom_BSplineSurface> made;
        double hold = attempts[attempt].hold;
        for (int tries = 0; tries < 3; ++tries) {
          try {
            made = bent(fineness, hold);
            break;
          } catch (const UnevenField&) {
            if (m_near) {
              hold *= 1.0e-2;
            }
            m_near = true;
            m_guide.reset();
          }
        }
        if (made.IsNull()) {
          break; // too large to be finer
        }
        const BorderMiss miss = measured(*made);
        std::optional<std::string> bad = misshapen(*made);
        if (better(miss, bad.has_value(), m_rough)) {
          best = miss;
          rough = m_rough;
          stepped = m_stepped;
          surface = made;
          spoilt = bad;
        }
        spoils += bad && miss.share <= 0.4 ? 1 : 0;
        if (good() || spoils >= 2 || (m_work > 0.02 * kMostWork && fineness >= 32 && miss.share > 20.0 && miss.share > 0.5 * before)) {
          break;
        }
        before = miss.share;
      }
    }
    if (!best) {
      const std::string name = named_face(m_body, m_f);
      throw std::invalid_argument(placed_error(
          "match surface: the face is too narrow beside these edges, or its surface divided too finely, to be matched "
          "with this continuity; match a lower one, or rebuild the face with fewer patches or wider first",
          "match surface: no field could be solved for face " + name, {face_place(name)}));
    }
    if (spoilt) {
      throw std::invalid_argument(*spoilt);
    }
    if (best->share > 0.95) {
      refuse(*best);
    }
    m_stepped = stepped;
    return retrimmed(m_body.face(m_f), surface, "match surface");
  }

  // At how many places the target's own curvature rate jumps along the
  // chain, so that the face made only comes to it beside them.
  std::size_t passed_jumps() const { return m_stepped; }

private:
  // A stretch of an edge that stays where it is.
  struct Kept {
    BoundaryPiece piece;
    double from = 0.0; // shares of the piece's parameter range
    double to = 1.0;
    bool shape = true;     // the surface keeps its shape along it too
    bool required = false; // the result is measured there
  };

  // How the field that shows the slide of the parameters is made.
  struct Guide {
    double spans = 8.0;    // over the chain, about
    double returns = 0.0;  // over the way back beside a part that is matched
    double smooth = 0.0;   // SplineField::solve
    double hold = 1.0e4;
    // None at all: the surface leaves the target square to its edges, and
    // the field may bend where those do.
    bool square = false;
  };

  // Which side of the boundary the face lies on in the parameters.
  void find_left() {
    BRepTopAdaptor_FClass2d inside(m_patch.face, 1.0e-9);
    int votes = 0;
    for (const double share : {0.21, 0.37, 0.5, 0.68, 0.83}) {
      gp_Pnt2d uv;
      gp_Vec2d along;
      m_source.at(share, uv, along);
      const gp_Vec2d in = inward_of(m_patch, uv, along, 1.0e-3 * m_source.length, 1.0);
      const TopAbs_State state = inside.Perform(uv.Translated(in));
      const TopAbs_State other = inside.Perform(uv.Translated(-in));
      votes += state == TopAbs_IN && other != TopAbs_IN ? 1 : state != TopAbs_IN && other == TopAbs_IN ? -1 : 0;
    }
    m_left = votes < 0 ? -1.0 : 1.0;
  }

  void find_kept() {
    // The chain's extent on the surface: the scale of the field near it.
    gp_Pnt2d uv;
    gp_Vec2d along;
    m_low_u = m_low_v = std::numeric_limits<double>::infinity();
    m_high_u = m_high_v = -m_low_u;
    for (int i = 0; i <= 200; ++i) {
      m_source.at(i / 200.0, uv, along);
      m_low_u = std::min(m_low_u, uv.X());
      m_high_u = std::max(m_high_u, uv.X());
      m_low_v = std::min(m_low_v, uv.Y());
      m_high_v = std::max(m_high_v, uv.Y());
    }
    m_feature = std::hypot((m_high_u - m_low_u) * m_patch.scale_u, (m_high_v - m_low_v) * m_patch.scale_v);
    m_feature = std::max(m_feature, 1.0e-6);
    std::vector<gp_Pnt> ends;
    if (!m_source.closed) {
      ends = {m_patch.point(m_source.pieces.front().uv(0.0)), m_patch.point(m_source.pieces.back().uv(1.0))};
    }
    const auto on_chain = [&](const gp_Pnt& p) {
      return std::any_of(ends.begin(), ends.end(), [&](const gp_Pnt& q) { return p.Distance(q) < 1.0e-5; });
    };
    std::set<int> chain;
    for (const BoundaryPiece& piece : m_source.pieces) {
      chain.insert(piece.edge);
    }
    bool any = false;
    std::vector<BoundaryPiece> beside;
    for (const BoundaryLoop& loop : m_patch.loops) {
      for (const BoundaryPiece& piece : loop.pieces) {
        if (piece.seam || chain.count(piece.edge) != 0) {
          continue;
        }
        const bool touches = !piece.degenerate && (on_chain(m_patch.point(piece.uv(0.0))) ||
                                                   on_chain(m_patch.point(piece.uv(1.0))));
        if (piece.shared || piece.degenerate || (loop.outer && !touches)) {
          m_kept.push_back({piece, 0.0, 1.0, !touches, !piece.degenerate});
          any = any || !touches;
        }
        if (touches) {
          beside.push_back(piece);
        }
      }
    }
    // Corners the chain does not reach stay too, and where the edges beside
    // it have none (a half disc), the point farthest from it.
    std::optional<gp_Pnt2d> farthest;
    double most = 0.0;
    for (const BoundaryPiece& piece : beside) {
      for (const double share : {0.0, 0.25, 0.5, 0.75, 1.0}) {
        const gp_Pnt2d p = piece.uv(share);
        const gp_Pnt here = m_patch.point(p);
        double off = std::numeric_limits<double>::infinity();
        for (int i = 0; i <= 40; ++i) {
          m_source.at(i / 40.0, uv, along);
          off = std::min(off, here.Distance(m_patch.point(uv)));
        }
        if (off > most) {
          most = off;
          farthest = p;
        }
      }
    }
    if (!any && farthest) {
      m_corner = farthest;
    }
    // The chain's rest beyond the part matched and its way back.
    if (m_pairing.from > 0.0) {
      m_return = std::min(m_return, std::min(m_pairing.from, kReturn) * m_source.length);
      m_rest.push_back({0.0, std::max(0.0, m_pairing.from - kReturn)});
    }
    if (m_pairing.to < 1.0) {
      m_return = std::min(m_return, std::min(1.0 - m_pairing.to, kReturn) * m_source.length);
      m_rest.push_back({std::min(1.0, m_pairing.to + kReturn), 1.0});
    }
  }

  // An edge between two faces of the body can only be matched where it
  // already lies on the target.
  void refuse_shared_chain() const {
    for (std::size_t k = 0; k < m_source.pieces.size(); ++k) {
      if (!m_source.pieces[k].shared) {
        continue;
      }
      for (int i = 0; i <= 20; ++i) {
        const double share =
            (m_source.starts[k] + m_source.lengths[k].length() * i / 20.0) / m_source.length;
        if (share < m_pairing.from || share > m_pairing.to) {
          continue;
        }
        gp_Pnt2d uv;
        gp_Vec2d along;
        m_source.at(share, uv, along);
        const double off = m_patch.point(uv).Distance(m_target.point(m_target.place(m_pairing(share))));
        if (off > kBorderGap) {
          const std::string name = m_body.edge_name(m_source.pieces[k].edge);
          throw std::invalid_argument(edge_error(
              name,
              "match surface: an edge to match joins another face of the body, which would come apart; match a free "
              "edge, or unstitch the face first",
              "match surface: edge " + name + " joins another face of the body and would move " + short_number(off) +
                  " mm"));
        }
      }
    }
  }

  // An edge beside the chain that joins another face stays, so the chain
  // cannot leave its end.
  void refuse_shared_beside() {
    if (m_source.closed) {
      return;
    }
    for (const double end : {0.0, 1.0}) {
      if (end < m_pairing.from || end > m_pairing.to) {
        continue;
      }
      gp_Pnt2d uv;
      gp_Vec2d along;
      m_source.at(end, uv, along);
      const gp_Pnt here = m_patch.point(uv);
      const double off = here.Distance(m_target.point(m_target.place(m_pairing(end))));
      for (const Kept& kept : m_kept) {
        const bool beside = here.Distance(m_patch.point(kept.piece.uv(0.0))) < 1.0e-5 ||
                            here.Distance(m_patch.point(kept.piece.uv(1.0))) < 1.0e-5;
        if (off > kBorderGap && kept.required && beside) {
          BorderMiss miss;
          miss.at = here;
          miss.worst = "kept";
          m_moved = off;
          m_moved_edge = kept.piece.edge;
          refuse(miss);
        }
      }
    }
  }

  // The smooth surface of this fineness (spans along the chain, about); null
  // when it would take too long.
  occ::handle<Geom_BSplineSurface> bent(int fineness, double hold) {
    const Patch& patch = m_patch;
    const int degree = m_order == 3 ? 7 : 5;
    // Of the third derivatives at least: where edges stay, the face keeps its
    // curvature across them too, for what it met there before.
    const int bending = std::max(m_order + 1, 3);
    // The box of the field: the face's, with a margin where its surface
    // goes on.
    double su1 = 0, su2 = 0, sv1 = 0, sv2 = 0;
    patch.surface->Bounds(su1, su2, sv1, sv2);
    const auto widened = [](double a, double b, double lowest, double highest, bool around, bool period) {
      const double margin = around ? 0.0 : 0.02 * (b - a);
      if (around || period) {
        return std::pair{a - margin, b + margin};
      }
      return std::pair{std::max(a - margin, std::min(a, lowest)), std::min(b + margin, std::max(b, highest))};
    };
    const auto [all_u1, all_u2] =
        widened(patch.u1, patch.u2, su1, su2, patch.around_u, patch.surface->IsUPeriodic());
    const auto [all_v1, all_v2] =
        widened(patch.v1, patch.v2, sv1, sv2, patch.around_v, patch.surface->IsVPeriodic());
    double u1 = all_u1, u2 = all_u2, v1 = all_v1, v2 = all_v2;
    // Cut off where the face goes on far beyond the chain: the field is
    // nothing there, as smoothly as it bends.
    std::array<int, 4> still{};
    if (m_near) {
      const double reach = std::max(kNeighbourhood * m_feature, 10.0 * m_border_moves);
      const auto cut = [&](double& first, double& last, double low, double high, double scale, int* ends) {
        if (first < low - 1.25 * reach / scale) {
          first = low - reach / scale;
          ends[0] = bending + 1;
        }
        if (last > high + 1.25 * reach / scale) {
          last = high + reach / scale;
          ends[1] = bending + 1;
        }
      };
      if (!patch.around_u) {
        cut(u1, u2, m_low_u, m_high_u, patch.scale_u, &still[0]);
      }
      if (!patch.around_v) {
        cut(v1, v2, m_low_v, m_high_v, patch.scale_v, &still[2]);
      }
    }
    const double finest = m_feature / fineness;
    const double part = m_pairing.to - m_pairing.from;
    m_reach = std::min(kRateReach, kRateSpans * finest / (part * m_source.length)) * part * std::abs(m_pairing.slope);
    int degree_u = degree;
    int degree_v = degree;
    bool exact_u = false;
    bool exact_v = false;
    const std::vector<SplineBreak> own_u = surface_breaks(patch, true, all_u1, all_u2, degree_u, exact_u);
    const std::vector<SplineBreak> own_v = surface_breaks(patch, false, all_v1, all_v2, degree_v, exact_v);
    if (!m_guide) {
      // Smoother than the field itself, on a few even knots.
      constexpr int kGuideDegree = 7;
      const double wide = m_way.returns > 0.0 ? std::min(m_feature / m_way.spans, m_return / m_way.returns)
                                             : m_feature / m_way.spans;
      const auto even = [&](double a, double b, double scale, double low, double high, bool around) {
        std::vector<SplineBreak> breaks;
        for (const double x : graded(a, b, scale, low, high, wide, around, around ? 2 * kGuideDegree + 2 : 4)) {
          breaks.push_back({x, kGuideDegree - 1});
        }
        return SplineSpace(a, b, kGuideDegree, breaks, around);
      };
      SplineField guide(even(u1, u2, patch.scale_u, m_low_u, m_high_u, patch.around_u),
                        even(v1, v2, patch.scale_v, m_low_v, m_high_v, patch.around_v));
      guide.keep_still(still);
      if (!m_way.square) {
        solve(guide, bending, wide, m_way.hold, nullptr);
        m_guide_turns = most_turned(guide);
      }
      m_guide = std::move(guide);
    }
    std::vector<SplineBreak> target_u;
    std::vector<SplineBreak> target_v;
    if (m_way.square || m_order == 3) {
      for (const double at : m_target.knots()) {
        double low = m_pairing.from;
        double high = m_pairing.to;
        const bool up = m_pairing(high) > m_pairing(low);
        const double wanted = m_target.closed() ? at + std::ceil(std::min(m_pairing(low), m_pairing(high)) - at) : at;
        if ((m_pairing(low) < wanted) == (m_pairing(high) < wanted)) {
          continue;
        }
        for (int i = 0; i < 50; ++i) {
          const double mid = 0.5 * (low + high);
          ((m_pairing(mid) < wanted) == up ? low : high) = mid;
        }
        gp_Pnt2d uv;
        gp_Vec2d along;
        m_source.at(0.5 * (low + high), uv, along);
        const double du = std::abs(along.X()) * patch.scale_u;
        const double dv = std::abs(along.Y()) * patch.scale_v;
        const double here = du > dv ? uv.X() : uv.Y();
        std::vector<SplineBreak>& into = du > dv ? target_u : target_v;
        if (m_order < 3) {
          into.push_back({here, 2});
          continue;
        }
        // The target's edge is only C2 there, and the rate across must not
        // show it: finer spans close by even it out.
        for (const double off : {-0.5, -0.25, 0.25, 0.5}) {
          into.push_back({here + off * finest / (du > dv ? patch.scale_u : patch.scale_v), degree - 1});
        }
      }
    }
    const auto space = [&](double a, double b, double scale, double low, double high, bool around,
                           const std::vector<SplineBreak>& own, const std::vector<SplineBreak>& target) {
      std::vector<SplineBreak> breaks;
      // The field bends as the surface does across a knot where the
      // surface is no smoother than the order asked, if the chain comes to
      // the knot; elsewhere nothing is asked of it that needs it.
      const double beside = 1.0e-6 * (b - a);
      for (const SplineBreak& knot : own) {
        if (knot.continuity <= m_order && knot.at >= low - beside && knot.at <= high + beside) {
          breaks.push_back(knot);
        }
      }
      if (!target.empty()) {
        std::vector<SplineBreak> inside;
        for (const SplineBreak& knot : target) {
          if (knot.at > a + 0.02 * finest / scale && knot.at < b - 0.02 * finest / scale) {
            inside.push_back(knot);
          }
        }
        add_breaks(breaks, inside, 0.02 * finest / scale);
      }
      std::vector<SplineBreak> even;
      for (const double x : graded(a, b, scale, low, high, finest, around, around ? 2 * degree + 2 : 4)) {
        even.push_back({x, degree - 1});
      }
      add_breaks(breaks, even, breaks.empty() ? 0.0 : 0.3 * finest / scale);
      return SplineSpace(a, b, degree, breaks, around);
    };
    SplineField field(space(u1, u2, patch.scale_u, m_low_u, m_high_u, patch.around_u, own_u, target_u),
                      space(v1, v2, patch.scale_v, m_low_v, m_high_v, patch.around_v, own_v, target_v));
    if (m_work + field.cost() > kMostWork) {
      return {};
    }
    m_work += field.cost();
    field.keep_still(still);
    solve(field, bending, finest, hold, &*m_guide);
    m_rough = most_turned(field) / std::max(m_guide_turns, 1.0e-300);
    // S + D on both's knots: S itself where it is a polynomial spline, else
    // close to it on knots fine enough.
    const auto joint = [&](const SplineSpace& moved, double first, double last, const std::vector<SplineBreak>& own,
                           int top, bool exact) {
      std::vector<SplineBreak> bends = moved.breaks();
      for (const double end : {moved.first(), moved.last()}) {
        if (end > first && end < last) {
          bends.push_back({end, bending});
        }
      }
      std::vector<SplineBreak> breaks = joined_breaks(bends, own, 1.0e-9 * (last - first));
      if (!exact) {
        std::vector<SplineBreak> even;
        const int steps = std::max(24, fineness);
        for (int k = 1; k < steps; ++k) {
          even.push_back({first + (last - first) * k / steps, top - 1});
        }
        add_breaks(breaks, even, 0.3 * (last - first) / steps);
      }
      return SplineSpace(first, last, top, breaks, false);
    };
    const SplineSpace to_u = joint(field.u(), all_u1, all_u2, own_u, degree_u, exact_u);
    const SplineSpace to_v = joint(field.v(), all_v1, all_v2, own_v, degree_v, exact_v);
    if (to_u.count() > 1200 || to_v.count() > 1200 || static_cast<double>(to_u.count()) * to_v.count() > 4.0e5) {
      return {};
    }
    return interpolated_surface(to_u, to_v, [&](double u, double v) {
      return patch.adaptor.Value(u, v).Translated(field.value(u, v));
    });
  }

  // The most the field's second derivatives by length are over the face.
  double most_turned(const SplineField& field) const {
    constexpr int kSteps = 60;
    double most = 0.0;
    for (int i = 0; i <= kSteps; ++i) {
      for (int j = 0; j <= kSteps; ++j) {
        const double u = m_patch.u1 + (m_patch.u2 - m_patch.u1) * i / kSteps;
        const double v = m_patch.v1 + (m_patch.v2 - m_patch.v1) * j / kSteps;
        for (const gp_Vec2d& way : {gp_Vec2d(1.0 / m_patch.scale_u, 0.0), gp_Vec2d(0.0, 1.0 / m_patch.scale_v)}) {
          most = std::max(most, field.along(u, v, way, 2).Magnitude());
        }
      }
    }
    return most;
  }

  // Where along the chain the field's conditions are set, and their weights:
  // evenly, and closer where the field has more freedom, at the ends and
  // where the chain crosses a knot it may bend at.
  std::vector<std::array<double, 2>> condition_places(double finest, const SplineField& field) const {
    const double part = m_pairing.to - m_pairing.from;
    const int count = std::clamp(static_cast<int>(part * m_source.length / (finest / 4.0)), 60, 1200);
    std::vector<double> close;
    if (!m_source.closed) {
      close = {0.0, 1.0};
    }
    // Which spans of the field a place of the chain lies in.
    const auto spans = [&](double share) {
      gp_Pnt2d uv;
      gp_Vec2d along;
      m_source.at(m_pairing.from + part * share, uv, along);
      const auto before = [](const SplineSpace& space, double x) {
        return std::count_if(space.breaks().begin(), space.breaks().end(), [&](const SplineBreak& knot) {
          return knot.continuity < space.degree() - 1 && knot.at < x;
        });
      };
      return std::pair{before(field.u(), uv.X()), before(field.v(), uv.Y())};
    };
    auto here = spans(0.0);
    for (int i = 1; i <= count; ++i) {
      const auto next = spans(static_cast<double>(i) / count);
      if (next != here) {
        double a = static_cast<double>(i - 1) / count;
        double b = static_cast<double>(i) / count;
        for (int k = 0; k < 40; ++k) {
          const double mid = 0.5 * (a + b);
          (spans(mid) == here ? a : b) = mid;
        }
        close.push_back(0.5 * (a + b));
      }
      here = next;
    }
    std::vector<double> at;
    for (int i = 0; i <= count - (m_source.closed ? 1 : 0); ++i) {
      at.push_back(static_cast<double>(i) / count);
    }
    const double span = std::min(finest / (part * m_source.length), 0.25);
    for (const double x : close) {
      for (const double off : {0.0, 0.03, 0.09, 0.17, 0.27, 0.39, 0.53, 0.69, 0.87}) {
        for (const double side : {-1.0, 1.0}) {
          const double y = x + side * std::max(off * span, 1.0e-9);
          if (y >= 0.0 && y <= 1.0) {
            at.push_back(y);
          }
        }
      }
    }
    std::sort(at.begin(), at.end());
    std::vector<std::array<double, 2>> found;
    for (std::size_t i = 0; i < at.size(); ++i) {
      const double gap = (i + 1 < at.size() ? at[i + 1] : 1.0) - (i > 0 ? at[i - 1] : 0.0);
      found.push_back({m_pairing.from + part * at[i], std::max(0.5 * gap, 0.1 / count)});
    }
    return found;
  }

  // Makes the field meet the conditions. What an order leaves free, how the
  // parameters slide in the surface, is taken from `guide`; the guide
  // itself (none given) is made order by order, each from the orders below,
  // up to the last but one.
  void solve(SplineField& field, int bending, double finest, double hold, const SplineField* guide) {
    const int shape_orders = std::max(m_order + 1, 3);
    using Condition = SplineField::Condition;
    const Patch& patch = m_patch;
    const double size = m_feature;
    // Conditions are met to these shares of what the result may be off: the
    // field is not bent further for more, which where a face's own data
    // jump (across a knot) would only make it swing. The shape across the
    // edges that stay is no more than asked for.
    constexpr std::array<double, 4> kShares{0.03, 0.03, 0.1, 0.3};
    constexpr std::array<double, 4> kKept{0.03, 0.3, 0.5, 3.0};
    // The guide only shows the way.
    const double close_enough = guide == nullptr ? 100.0 : 1.0;
    std::vector<Condition> held;
    // Nothing moves along the edges that stay, and where they are far from
    // the chain the surface keeps its shape across them.
    const auto keep = [&](const gp_Pnt2d& uv, const gp_Vec2d& inward, double weight, int orders) {
      if (!field.moves_at(uv.X(), uv.Y())) {
        return;
      }
      const double all = m_size;
      const std::array<double, 4> enough{kKept[0] * kBorderGap, kKept[1] * kBorderAngle * size,
                                         kKept[2] * 1.0e-4 / all * size * size,
                                         kKept[3] * 1.0e-3 / (all * all) * size * size * size};
      for (int k = 0; k < orders; ++k) {
        held.push_back({uv.X(), uv.Y(), inward, k, gp_Vec(), weight,
                        close_enough * enough[static_cast<std::size_t>(k)]});
      }
    };
    for (const Kept& kept : m_kept) {
      double length = 0.0;
      gp_Pnt last = patch.point(kept.piece.uv(0.0));
      for (int i = 1; i <= 32; ++i) {
        const gp_Pnt next = patch.point(kept.piece.uv(i / 32.0));
        length += last.Distance(next);
        last = next;
      }
      const int count = std::clamp(static_cast<int>(length / (0.5 * finest)), 80, 500);
      for (int i = 0; i <= count; ++i) {
        gp_Pnt2d uv;
        gp_Vec2d d;
        kept.piece.curve->D1(kept.piece.from + (kept.piece.to - kept.piece.from) * i / count, uv, d);
        d *= kept.piece.to - kept.piece.from;
        keep(uv, inward_of(patch, uv, d, size, m_left), std::max(length, 0.1 * size) / size / count,
             kept.shape ? shape_orders : 1);
      }
    }
    for (const auto& [a, b] : m_rest) {
      const int count = b > a ? std::clamp(static_cast<int>((b - a) * m_source.length / (0.4 * finest)), 8, 500) : 0;
      for (int i = 0; i <= count; ++i) {
        gp_Pnt2d uv;
        gp_Vec2d d;
        m_source.at(count > 0 ? a + (b - a) * i / count : a, uv, d);
        const double weight = count > 0 ? (b - a) / count : 0.01;
        keep(uv, inward_of(patch, uv, d, size, m_left), weight, shape_orders);
        if (count == 0) {
          keep(uv, d * (size / std::max(d.Magnitude(), 1.0e-300) / std::max(patch.scale_u, patch.scale_v)), weight,
               shape_orders);
        }
      }
    }
    if (m_corner) {
      keep(*m_corner, gp_Vec2d(size / patch.scale_u, 0.0), 0.05, shape_orders);
      keep(*m_corner, gp_Vec2d(0.0, size / patch.scale_v), 0.05, shape_orders);
    }
    // The chain's places and what the target says there.
    struct Asked {
      gp_Pnt2d uv;
      gp_Vec2d inward;
      std::array<gp_Vec, 4> surface; // S and its derivatives inward
      std::array<gp_Vec, 4> asked;   // of S + D
      ChainStation target;
      double weight = 0.0;
    };
    const std::vector<std::array<double, 2>> shares = condition_places(finest, field);
    std::vector<Asked> places;
    for (const auto& [share, weight] : shares) {
      Asked place;
      place.weight = weight;
      gp_Vec2d along;
      m_source.at(share, place.uv, along);
      place.inward = inward_of(patch, place.uv, along, size, m_left);
      // Just inside the face, on its side of a knot the chain runs along.
      const gp_Pnt2d inside = place.uv.Translated(place.inward * 1.0e-9);
      const SurfacePoint here(patch.adaptor, inside.X(), inside.Y(), std::max(1, m_order));
      if (m_order > 0 && !here.regular()) {
        throw std::invalid_argument("match surface: the face has no normal at a place of the edges to match");
      }
      place.uv = inside;
      place.surface[0] = gp_Vec(here.point().XYZ());
      if (guide != nullptr && m_order > 0 && !m_way.square) {
        // Across the target's chain, where the surface will lie: without
        // the slide along the chain that the guide shows. What is asked
        // across then does not lean on how what is missed changes along.
        constexpr double kStep = 1.0e-5;
        const double before = m_source.closed ? share - kStep : std::max(share - kStep, 0.0);
        const double after = m_source.closed ? share + kStep : std::min(share + kStep, 1.0);
        const auto met = [&](double at) { return m_target.point(m_target.place(m_pairing(at))); };
        const gp_Vec runs = gp_Vec(met(before), met(after)) / (after - before);
        const double speed = here.first(along).Magnitude();
        if (runs.Magnitude() > 1.0e-9 && speed > 1.0e-9) {
          const gp_Vec now = here.first(place.inward) + guide->along(inside.X(), inside.Y(), place.inward, 1);
          place.inward -= along * (m_source.length / speed * now.Dot(runs) / runs.SquareMagnitude());
        }
      }
      place.surface[1] = here.first(place.inward);
      if (m_order >= 2) {
        place.surface[2] = here.second(place.inward);
      }
      if (m_order >= 3) {
        place.surface[3] = here.third(place.inward);
      }
      const ChainPlace there = m_target.place(m_pairing(share));
      if (m_order > 0) {
        place.target = m_target.station(there, std::max(2, m_order));
      } else {
        place.target.point = m_target.point(there);
      }
      place.asked[0] = gp_Vec(place.target.point.XYZ());
      places.push_back(place);
    }
    const SplineField& slides = guide != nullptr ? *guide : field;
    const int last = guide != nullptr || m_order == 0 ? m_order : m_order - 1;
    for (int order = 0; order <= last; ++order) {
      throw_if_cancelled();
      if (order > 0) {
        // How fast the surface leaves the target's face, as a share of how
        // fast it came to the edge: where that is little or back over the
        // face, all of the chain is taken towards 1 alike, which keeps it
        // as smooth along the chain as it was.
        double straighter = 0.0;
        if (order == 1) {
          constexpr double kLeast = 0.5;
          double least = 1.0;
          for (const Asked& place : places) {
            const gp_Vec now = place.surface[1] + slides.along(place.uv.X(), place.uv.Y(), place.inward, 1);
            least = std::min(least, now.Dot(place.target.out) / place.surface[1].Magnitude());
          }
          straighter = least < kLeast ? (kLeast - least) / (1.0 - least) : 0.0;
        }
        for (std::size_t i = 0; i < places.size(); ++i) {
          Asked& place = places[i];
          gp_Vec now = place.surface[static_cast<std::size_t>(order)] +
                       slides.along(place.uv.X(), place.uv.Y(), place.inward, order);
          const SurfacePoint& on = place.target.face;
          const gp_Vec& n = on.normal();
          now -= n * now.Dot(n);
          if (order == 1 && m_way.square) {
            now = place.target.out * place.surface[1].Magnitude();
          } else if (order == 1) {
            const double speed = place.surface[1].Magnitude();
            const double away = now.Dot(place.target.out) / speed;
            now += place.target.out * (straighter * (1.0 - away) * speed);
          } else if (order == 2) {
            now += n * on.curvature(place.asked[1], place.asked[1]);
          } else {
            const gp_Vec& bend = place.asked[2];
            const gp_Vec slide = bend - n * bend.Dot(n);
            now += n * (passed_rate(m_pairing(shares[i][0]), n, on.rate(place.asked[1]), place.asked[1].Magnitude()) + 3.0 * on.curvature(slide, place.asked[1]));
          }
          place.asked[static_cast<std::size_t>(order)] = now;
        }
      }
      if (order <= 1) {
        double& most = order == 0 ? m_border_moves : m_border_turns;
        most = 0.0;
        for (const Asked& place : places) {
          most = std::max(most, order == 0 ? (place.asked[0] - place.surface[0]).Magnitude()
                                           : place.asked[1].Angle(place.surface[1]));
        }
      }
      if (guide != nullptr && order < last) {
        continue;
      }
      std::vector<Condition> conditions = held;
      for (const Asked& place : places) {
        const double speed = place_speed(order > 0 ? place.asked[1] : place.surface[1], size);
        const double curvature =
            order > 1 ? std::abs(place.target.face.curvature(place.target.out, place.target.out)) : 0.0;
        const double rate = order > 2 ? std::abs(place.target.face.rate(place.target.out)) : 0.0;
        const std::array<double, 4> enough{
            std::max(kShares[0] * kBorderGap, guide == nullptr ? 1.0e-6 * size : 0.0),
            kShares[1] * kBorderAngle * speed,
            kShares[2] * std::max(0.01 * curvature, 1.0e-4 / m_size) * speed * speed,
            kShares[3] * std::max(0.05 * rate, 1.0e-3 / (m_size * m_size)) * speed * speed * speed};
        for (int k = 0; k <= order; ++k) {
          const std::size_t s = static_cast<std::size_t>(k);
          conditions.push_back({place.uv.X(), place.uv.Y(), place.inward, k, place.asked[s] - place.surface[s],
                                place.weight * std::pow(5.0, k), close_enough * enough[s]});
        }
      }
      const bool guides = guide == nullptr;
      field.solve(bending, patch.scale_u / size, patch.scale_v / size, conditions, hold, guides ? m_way.smooth : 0.0,
                  !guides);
    }
  }

  // Calls `f` with each jump of the target's rate within reach of a share of
  // its chain, how far past it the share is, and its step seen with this
  // normal.
  template <class F> void jumps_near(double share, const gp_Vec& normal, F&& f) const {
    for (std::size_t k = 0; k < m_jumps.size(); ++k) {
      double past = share - m_jumps[k].share;
      if (m_target.closed()) {
        past -= std::round(past);
      }
      if (std::abs(past) <= m_reach) {
        f(k, past, m_jumps[k].normal.Dot(normal) < 0.0 ? -m_jumps[k].step : m_jumps[k].step);
      }
    }
  }

  // The rate asked at a share of the target's chain, for a speed across it:
  // the target's own, but over a jump, which no smooth field can follow, an
  // even way from one side's to the other's.
  double passed_rate(double share, const gp_Vec& normal, double rate, double speed) const {
    const double cube = speed * speed * speed;
    jumps_near(share, normal, [&](std::size_t, double past, double step) {
      const double gone = 0.5 * std::erfc(-past / (0.5 * m_reach * std::sqrt(2.0)));
      rate += step * cube * (gone - (past >= 0.0 ? 1.0 : 0.0));
    });
    return rate;
  }

  // What the rate may be at a share of the target's chain: the target's own,
  // and beside a jump also what lies between it and the other side's.
  std::array<double, 2> rates_near(double share, const ChainStation& station, std::set<std::size_t>& jumps) const {
    const double here = station.face.rate(station.out);
    std::array<double, 2> found{here, here};
    // The nearest place is known within the gap: so near the jump either side counts.
    const double unsure = std::max(1.0e-6, 2.0 * kBorderGap / m_target.length());
    jumps_near(share, station.face.normal(), [&](std::size_t k, double past, double step) {
      for (const double side : {-1.0, 1.0}) {
        if (past * side >= -unsure) {
          found[0] += std::min(0.0, -side * step);
          found[1] += std::max(0.0, -side * step);
        }
      }
      jumps.insert(k);
    });
    return found;
  }

  // The new surface against the target along the matched part, and against
  // the old one along the edges that stay.
  BorderMiss measured(const Geom_BSplineSurface& surface) {
    const occ::handle<Geom_BSplineSurface> held = occ::down_cast<Geom_BSplineSurface>(surface.Copy());
    const GeomAdaptor_Surface made(held);
    BorderMiss worst;
    std::set<std::size_t> passed;
    const int count = std::clamp(static_cast<int>(1000.0 * m_source.length / m_feature), 1000, 3000) + 1;
    for (int i = 0; i <= count; ++i) {
      const double share = m_pairing.from + (m_pairing.to - m_pairing.from) * i / count;
      gp_Pnt2d uv;
      gp_Vec2d along;
      m_source.at(share, uv, along);
      const gp_Vec2d inward = inward_of(m_patch, uv, along, m_feature, m_left);
      const gp_Pnt2d inside = uv.Translated(inward * 1.0e-9);
      const SurfacePoint here(made, inside.X(), inside.Y(), std::max(1, m_order));
      const ChainPlace there = m_target.nearest(here.point(), m_target.place(m_pairing(share)));
      ChainStation station;
      if (m_order > 0) {
        station = m_target.station(there, std::max(2, m_order));
      } else {
        station.point = m_target.point(there);
      }
      BorderMiss miss = border_miss(here, station, m_continuity, m_size);
      if (m_order == 3 && miss.share > 0.4 && miss.worst == "rate") {
        std::set<std::size_t> beside;
        const std::array<double, 2> rates = rates_near(m_pairing(share), station, beside);
        const BorderMiss between = border_miss(here, station, m_continuity, m_size, &rates);
        if (miss.share > 1.0 && between.share <= 1.0) {
          passed.insert(beside.begin(), beside.end());
        }
        miss = between;
      }
      if (m_order > 0 && here.regular() && here.first(inward).Dot(station.out) <= 0.0) {
        miss.share = 1.0e6;
        miss.worst = "back";
      }
      worst.include(miss);
    }
    m_stepped = passed.size();
    for (const Kept& kept : m_kept) {
      if (!kept.required) {
        continue;
      }
      constexpr int kSteps = 101;
      for (int i = 0; i <= kSteps; ++i) {
        const gp_Pnt2d uv = kept.piece.uv(static_cast<double>(i) / kSteps);
        BorderMiss miss;
        miss.at = m_patch.point(uv);
        miss.gap = miss.at.Distance(made.Value(uv.X(), uv.Y()));
        miss.share = miss.gap / kBorderGap;
        miss.worst = "kept";
        if (miss.share > worst.share) {
          worst.share = miss.share;
          worst.worst = miss.worst;
          worst.at = miss.at;
          m_moved = miss.gap;
          m_moved_edge = kept.piece.edge;
        }
      }
    }
    return worst;
  }

  [[noreturn]] void refuse(const BorderMiss& miss) const {
    const std::string name = named_face(m_body, m_f);
    std::vector<ErrorPlace> places{face_place(name), point_place(miss.at)};
    if (miss.worst == "kept") {
      const std::string edge = m_body.edge_name(m_moved_edge);
      throw std::invalid_argument(placed_error(
          "match surface: the face cannot meet the target and keep its other edges where they are; match only a part "
          "of the edges, or a lower continuity",
          "match surface: edge " + edge + " of face " + name + " would move " + short_number(m_moved) + " mm",
          {edge_place(edge), point_place(miss.at)}));
    }
    if (miss.worst == "back") {
      throw std::invalid_argument(
          placed_error("match surface: the face would fold back over the target to meet it",
                       "match surface: face " + name + " would fold back over the target's face", places));
    }
    throw std::invalid_argument(
        placed_error(std::string("match surface: no smooth surface meets these edges ") + words_of(m_continuity) +
                         " within the tolerance",
                     "match surface: face " + name + ": " + miss.text(m_continuity) + " to the target, worst in " +
                         miss.worst,
                     places));
  }

  // What to say of a surface that folds over itself inside the face or
  // swings far away from where the face was; nothing for a good one.
  std::optional<std::string> misshapen(const Geom_BSplineSurface& surface) const {
    // What the border's own way there and its turn bring about inside, with
    // some room; the rest is swing.
    const double across = std::hypot((m_patch.u2 - m_patch.u1) * m_patch.scale_u,
                                     (m_patch.v2 - m_patch.v1) * m_patch.scale_v);
    const double most = 2.0 * m_border_moves + (0.1 + 0.5 * m_border_turns) * across;
    double moves = 0.0;
    gp_Pnt far;
    BRepTopAdaptor_FClass2d inside(m_patch.face, 1.0e-9);
    constexpr int kSteps = 60;
    for (int i = 0; i <= kSteps; ++i) {
      std::optional<gp_Vec> before;
      for (int j = 0; j <= kSteps; ++j) {
        const gp_Pnt2d uv(m_patch.u1 + (m_patch.u2 - m_patch.u1) * (i + 0.5) / (kSteps + 1),
                          m_patch.v1 + (m_patch.v2 - m_patch.v1) * (j + 0.5) / (kSteps + 1));
        if (inside.Perform(uv) != TopAbs_IN) {
          before.reset();
          continue;
        }
        gp_Pnt p;
        gp_Vec du, dv;
        surface.D1(uv.X(), uv.Y(), p, du, dv);
        const double moved = p.Distance(m_patch.point(uv));
        if (moved > moves) {
          moves = moved;
          far = p;
        }
        gp_Vec n = du.Crossed(dv);
        const SurfacePoint old(m_patch.adaptor, uv.X(), uv.Y(), 1);
        const double was = old.du().Crossed(old.dv()).Magnitude();
        const bool flat = !(n.Magnitude() > 1.0e-3 * was) && old.regular();
        if (n.Magnitude() > 0.0) {
          n.Normalize();
        }
        if (flat || (before && before->Dot(n) < -0.2)) {
          return placed_error(
              "match surface: the face would fold over itself to meet the target; the edges lie too far apart or "
              "turn too much",
              "match surface: face " + named_face(m_body, m_f) + " folds over itself",
              {face_place(named_face(m_body, m_f)), point_place(p)});
        }
        before = n;
      }
    }
    if (moves > most) {
      return placed_error(
          "match surface: the face would swing far away from where it is to meet the target; match a lower "
          "continuity, or bring the edges nearer each other first",
          "match surface: face " + named_face(m_body, m_f) + " would move " + short_number(moves) +
              " mm inside, its border " + short_number(m_border_moves) + " mm",
          {face_place(named_face(m_body, m_f)), point_place(far)});
    }
    return {};
  }

  const Shape& m_body;
  int m_f;
  Continuity m_continuity;
  int m_order;
  Patch m_patch;
  ChainCurve m_target;
  SourceChain m_source;
  Pairing m_pairing;
  double m_size = 1.0;
  double m_left = 1.0;
  double m_feature = 1.0;
  double m_low_u = 0.0, m_high_u = 0.0, m_low_v = 0.0, m_high_v = 0.0;
  std::vector<Kept> m_kept;
  std::vector<std::pair<double, double>> m_rest;
  double m_return = std::numeric_limits<double>::infinity(); // mm, the shortest way back to it
  std::optional<gp_Pnt2d> m_corner;
  Guide m_way;
  double m_guide_turns = 0.0; // most_turned() of the last guide that was solved
  std::size_t m_stepped = 0;  // passed_jumps() of the last surface measured
  double m_rough = 0.0;       // and of the field, as a share of it
  std::optional<SplineField> m_guide;
  std::vector<ChainCurve::RateJump> m_jumps; // of the target, for G3
  double m_reach = 0.0;                      // to either side of them, as a share of the target's chain
  bool m_near = false;                       // the field reaches only near the chain
  double m_work = 0.0;                       // multiplications so far, about
  double m_border_moves = 0.0; // mm, the farthest along the chain
  double m_border_turns = 0.0; // radians
  mutable double m_moved = 0.0;
  mutable int m_moved_edge = -1;
};

} // namespace

TopoDS_Face matched_trimmed_face(const Shape& body, int f, const EdgeChain& target, Continuity continuity,
                                 const MatchEdges& edges, std::string& told) {
  TrimmedMatch match(body, f, target, continuity, edges);
  const TopoDS_Face face = match.face();
  if (const std::size_t jumps = match.passed_jumps(); jumps > 0) {
    told = "the change of the target's curvature (G3) jumps at " +
           (jumps == 1 ? std::string("one place") : std::to_string(jumps) + " places") +
           " along its edges, where the target is only G2 itself; the matched face passes over each jump smoothly, "
           "within 2 % of the edges' length to either side, and is G2 there";
  }
  return face;
}

BorderMiss matched_side_miss(const TopoDS_Face& face, const EdgeChain& target, Continuity continuity, double size) {
  const int order = order_of(continuity);
  const ChainCurve chain(joined_chain(target, order > 0, "match surface"));
  const BRepAdaptor_Surface surface(face);
  const gp_Pnt start = surface.Value(0.0, 0.0);
  const gp_Pnt end = surface.Value(1.0, 0.0);
  const gp_Pnt first = chain.point(chain.place(0.0));
  const gp_Pnt last = chain.point(chain.place(1.0));
  const bool back = start.Distance(last) + end.Distance(first) < start.Distance(first) + end.Distance(last);
  BorderMiss worst;
  const auto gap = [&](const gp_Pnt& a, const gp_Pnt& b) {
    BorderMiss miss;
    miss.gap = a.Distance(b);
    miss.share = miss.gap / kBorderGap;
    miss.at = a;
    miss.worst = "gap";
    worst.include(miss);
  };
  gap(start, back ? last : first);
  gap(end, back ? first : last);
  constexpr int kStations = 1000;
  for (int i = 0; i <= kStations; ++i) {
    // Beside a corner of the target each side is compared with its own edge.
    const double s = std::clamp((i + 0.37 * (i % 2)) / kStations, 0.0, 1.0);
    const SurfacePoint here(surface, s, 1.0e-9, std::max(1, order));
    const ChainPlace there = chain.nearest(here.point(), chain.place(back ? 1.0 - s : s));
    ChainStation station;
    if (order > 0) {
      station = chain.station(there, std::max(2, order));
    } else {
      station.point = chain.point(there);
    }
    BorderMiss miss = border_miss(here, station, continuity, size);
    if (order > 0 && here.regular() && here.first(gp_Vec2d(0.0, 1.0)).Dot(station.out) <= 0.0) {
      miss.angle = kPi;
      miss.share = kPi / kBorderAngle;
      miss.worst = "angle";
    }
    worst.include(miss);
  }
  return worst;
}

} // namespace mitcad::geometry::detail
