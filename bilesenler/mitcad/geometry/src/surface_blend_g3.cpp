// SPDX-License-Identifier: MIT
// Blend Surface with a G3 end (surface_fills.hpp, blend_surface): across,
// each station's curve is of degree seven with the point, tangent, second
// and third derivative its continuity asks at both ends; along, splines of
// degree five through the stations. An end's third derivative across is
// taken so that the rate the normal curvature changes with is the face's
// (SurfacePoint::rate), which does not depend on the parameters. The blend
// is measured against both faces, with more stations where it misses, and
// refused where no number of them meets the ends.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <Bnd_Box.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <Geom_BSplineSurface.hxx>
#include <TopoDS_Face.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include "spline_field.hpp"
#include "surface_chains.hpp"
#include "surface_contact.hpp"
#include "util.hpp"

namespace mitcad::geometry::detail {
namespace {

// One end's part of a station's curve: its point and derivatives into the
// blend (the curve's own way at the first end, against it at the second).
struct EndData {
  gp_Pnt point;
  gp_Vec first, second, third;
};

class EndCurve {
public:
  EndCurve(const BlendEnd& end)
      : m_curve(joined_chain(end.chain, end.continuity != Continuity::G0, "blend surface")),
        m_continuity(end.continuity), m_fullness(1.0 + end.bulge) {}

  const ChainCurve& curve() const { return m_curve; }
  Continuity continuity() const { return m_continuity; }

  // At a share of the chain's length, the other end `chord` away.
  EndData at(double share, const gp_Vec& chord) const {
    const ChainPlace place = m_curve.place(share);
    EndData data;
    data.point = m_curve.point(place);
    if (m_continuity == Continuity::G0) {
      data.first = chord;
      return data;
    }
    const ChainStation station = m_curve.station(place, m_continuity == Continuity::G3 ? 3 : 2);
    data.first = station.out * (chord.Magnitude() * m_fullness);
    const gp_Vec& n = station.face.normal();
    if (m_continuity >= Continuity::G2) {
      data.second = n * station.face.curvature(data.first, data.first);
    }
    if (m_continuity == Continuity::G3) {
      // The second derivative has no part in the tangent plane: the rate
      // alone.
      data.third = n * station.face.rate(data.first);
    }
    return data;
  }

private:
  ChainCurve m_curve;
  Continuity m_continuity;
  double m_fullness;
};

// Where the second chain is met: start + slope * share.
struct EndPairing {
  double start = 0.0;
  double slope = 1.0;
  double operator()(double share) const { return start + slope * share; }
};

EndPairing paired(const ChainCurve& a, const ChainCurve& b, bool other_corners) {
  const auto pa = [&](double share) { return a.point(a.place(share)); };
  const auto pb = [&](double share) { return b.point(b.place(share)); };
  EndPairing pairing;
  if (!a.closed()) {
    const double same = pa(0.0).Distance(pb(0.0)) + pa(1.0).Distance(pb(1.0));
    const double crossed = pa(0.0).Distance(pb(1.0)) + pa(1.0).Distance(pb(0.0));
    if ((crossed < same) != other_corners) {
      pairing = {1.0, -1.0};
    }
    return pairing;
  }
  constexpr int kSteps = 800;
  double nearest = -1.0;
  for (int i = 0; i < kSteps; ++i) {
    const double distance = pb(static_cast<double>(i) / kSteps).Distance(pa(0.0));
    if (nearest < 0.0 || distance < nearest) {
      nearest = distance;
      pairing.start = static_cast<double>(i) / kSteps;
    }
  }
  if (pb(pairing.start + 0.25).Distance(pa(0.25)) > pb(pairing.start - 0.25).Distance(pa(0.25))) {
    pairing.slope = -1.0;
  }
  return pairing;
}

} // namespace

TopoDS_Face blended_g3_face(const BlendEnd& from, const BlendEnd& to, bool reverse_pairing) {
  const EndCurve a(from);
  const EndCurve b(to);
  if (a.curve().closed() != b.curve().closed()) {
    throw std::invalid_argument("blend surface: one chain is closed and the other is not");
  }
  const EndPairing pairing = paired(a.curve(), b.curve(), reverse_pairing);
  Bnd_Box box;
  BRepBndLib::Add(from.chain.body->occt(), box, false);
  BRepBndLib::Add(to.chain.body->occt(), box, false);
  const double size = std::max(std::sqrt(box.SquareExtent()), 1.0e-3);

  // The blend's point: the station's Bezier curve of degree seven.
  double held_share = -1.0;
  std::array<gp_XYZ, 8> poles;
  const auto value = [&](double share, double t) {
    if (share != held_share) {
      held_share = share;
      const gp_Pnt pa = a.curve().point(a.curve().place(share));
      const gp_Pnt pb = b.curve().point(b.curve().place(pairing(share)));
      const EndData p = a.at(share, gp_Vec(pa, pb));
      const EndData q = b.at(pairing(share), gp_Vec(pb, pa));
      const auto fill = [&poles](const EndData& end, bool mirrored) {
        const auto pole = [&](std::size_t k) -> gp_XYZ& { return poles[mirrored ? 7 - k : k]; };
        const gp_XYZ d1 = end.first.XYZ() / 7.0;
        const gp_XYZ d2 = end.second.XYZ() / 42.0;
        const gp_XYZ d3 = end.third.XYZ() / 210.0;
        pole(0) = end.point.XYZ();
        pole(1) = pole(0) + d1;
        pole(2) = pole(0) + d1 * 2.0 + d2;
        pole(3) = pole(0) + d1 * 3.0 + d2 * 3.0 + d3;
      };
      fill(p, false);
      fill(q, true);
    }
    std::array<gp_XYZ, 8> work = poles;
    for (std::size_t k = 7; k > 0; --k) {
      for (std::size_t i = 0; i < k; ++i) {
        work[i] = work[i] * (1.0 - t) + work[i + 1] * t;
      }
    }
    return gp_Pnt(work[0]);
  };

  // Where an edge of either chain ends, the data along the chain may bend.
  std::vector<double> joints = a.curve().joints();
  for (const double joint : b.curve().joints()) {
    double share = (joint - pairing.start) / pairing.slope;
    share -= std::floor(share);
    const bool known = std::any_of(joints.begin(), joints.end(),
                                   [&](double other) { return std::abs(other - share) < 1.0e-6; });
    if (!known && share > 1.0e-6 && share < 1.0 - 1.0e-6) {
      joints.push_back(share);
    }
  }
  const auto made = [&](int spans, bool bend) {
    std::vector<SplineBreak> breaks;
    if (bend) {
      for (const double joint : joints) {
        breaks.push_back({joint, 1});
      }
    }
    for (int k = 1; k < spans; ++k) {
      const double x = static_cast<double>(k) / spans;
      const bool close = bend && std::any_of(joints.begin(), joints.end(),
                                             [&](double joint) { return std::abs(joint - x) < 0.3 / spans; });
      if (!close) {
        breaks.push_back({x, 4});
      }
    }
    held_share = -1.0;
    return interpolated_surface(SplineSpace(0.0, 1.0, 5, breaks, false), SplineSpace(0.0, 1.0, 7, {}, false), value);
  };
  const auto measured = [&](const occ::handle<Geom_BSplineSurface>& surface, int spans) {
    const GeomAdaptor_Surface face(surface);
    BorderMiss worst;
    const int count = std::min(5 * spans + 1, 1200);
    for (int i = 0; i <= count; ++i) {
      const double share = static_cast<double>(i) / count;
      for (const bool second : {false, true}) {
        const EndCurve& end = second ? b : a;
        const SurfacePoint here(face, share, second ? 1.0 : 0.0, end.continuity() == Continuity::G3 ? 3 : 2);
        const ChainPlace place = end.curve().nearest(here.point(), end.curve().place(second ? pairing(share) : share));
        ChainStation station;
        if (end.continuity() == Continuity::G0) {
          station.point = end.curve().point(place);
        } else {
          station = end.curve().station(place, end.continuity() == Continuity::G3 ? 3 : 2);
        }
        worst.include(border_miss(here, station, end.continuity(), size));
      }
    }
    return worst;
  };

  std::optional<BorderMiss> best;
  occ::handle<Geom_BSplineSurface> surface;
  const int start =
      std::clamp(static_cast<int>(std::ceil(0.25 * std::max(a.curve().length(), b.curve().length()))), 12, 60);
  for (const bool bend : {false, true}) {
    if (bend && joints.empty()) {
      break;
    }
    for (int spans = start; spans <= 8 * start; spans *= 2) {
      throw_if_cancelled();
      const occ::handle<Geom_BSplineSurface> candidate = made(spans, bend);
      const BorderMiss miss = measured(candidate, spans);
      if (!best || miss.share < best->share) {
        best = miss;
        surface = candidate;
      }
      if (best->share <= 0.4) {
        break;
      }
    }
    if (best->share <= 0.95) {
      break;
    }
  }
  if (best->share > 0.95) {
    throw std::invalid_argument(placed_error(
        "blend surface: no smooth surface leaves these edges with the same change of curvature (G3) within the "
        "tolerance; the faces beside them or the edges bend too sharply",
        "blend surface: " + best->text(Continuity::G3) + ", worst in " + best->worst, {point_place(best->at)}));
  }
  BRepBuilderAPI_MakeFace make(surface, 1.0e-7);
  if (!make.IsDone()) {
    throw std::runtime_error("the surface makes no face");
  }
  return make.Face();
}

} // namespace mitcad::geometry::detail
