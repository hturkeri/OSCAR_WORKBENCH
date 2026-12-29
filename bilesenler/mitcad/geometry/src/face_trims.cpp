// SPDX-License-Identifier: MIT
#include "face_trims.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <utility>

#include <BRep_Tool.hxx>
#include <Geom2dConvert.hxx>
#include <Geom2dConvert_BSplineCurveToBezierCurve.hxx>
#include <Geom2d_BSplineCurve.hxx>
#include <Geom2d_BezierCurve.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom2d_Line.hxx>
#include <Geom2d_TrimmedCurve.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>

namespace mitcad::geometry::detail {
namespace {

// Of the parameters' extent: a place this near a border is on it.
constexpr double kOn = 1e-12;
constexpr std::size_t kMostBands = 4096;

gp_XYZ pole(const gp_Pnt2d& at, double weight) { return gp_XYZ(at.X() * weight, at.Y() * weight, weight); }

} // namespace

FaceTrims::FaceTrims(const TopoDS_Face& face, const BRepAdaptor_Surface& surface) {
  constexpr double kInfinity = std::numeric_limits<double>::infinity();
  m_low = {kInfinity, kInfinity};
  m_high = {-kInfinity, -kInfinity};
  m_period = {surface.IsUPeriodic() ? surface.UPeriod() : 0.0, surface.IsVPeriodic() ? surface.VPeriod() : 0.0};
  // The boundary's curves one after another, as they run.
  std::vector<std::pair<gp_Pnt2d, gp_Pnt2d>> ends;
  for (TopExp_Explorer it(face.Oriented(TopAbs_FORWARD), TopAbs_EDGE); it.More(); it.Next()) {
    const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
    if (edge.Orientation() == TopAbs_INTERNAL || edge.Orientation() == TopAbs_EXTERNAL) {
      continue;
    }
    double first = 0.0;
    double last = 0.0;
    const occ::handle<Geom2d_Curve> curve =
        BRep_Tool::CurveOnSurface(edge, TopoDS::Face(face.Oriented(TopAbs_FORWARD)), first, last);
    if (curve.IsNull() || !(last > first)) {
      continue;
    }
    gp_Pnt2d a = curve->Value(first);
    gp_Pnt2d b = curve->Value(last);
    if (!occ::down_cast<Geom2d_Line>(curve).IsNull()) {
      add({pole(a, 1.0), pole(b, 1.0)});
    } else {
      const occ::handle<Geom2d_BSplineCurve> spline =
          Geom2dConvert::CurveToBSplineCurve(new Geom2d_TrimmedCurve(curve, first, last));
      Geom2dConvert_BSplineCurveToBezierCurve parts(spline);
      for (int i = 1; i <= parts.NbArcs(); ++i) {
        const occ::handle<Geom2d_BezierCurve> arc = parts.Arc(i);
        std::vector<gp_XYZ> poles;
        for (int k = 1; k <= arc->NbPoles(); ++k) {
          poles.push_back(pole(arc->Pole(k), arc->Weight(k)));
        }
        add(std::move(poles));
      }
      a = spline->StartPoint();
      b = spline->EndPoint();
    }
    if (edge.Orientation() == TopAbs_REVERSED) {
      std::swap(a, b);
    }
    ends.emplace_back(a, b);
  }
  // Closed where one curve's end and the next one's start lie apart: every
  // ray crosses the whole border an even number of times then.
  std::vector<bool> used(ends.size(), false);
  for (std::size_t i = 0; i < ends.size(); ++i) {
    std::size_t next = ends.size();
    double near = kInfinity;
    for (std::size_t k = 1; k <= ends.size(); ++k) {
      const std::size_t j = (i + k) % ends.size();
      if (used[j]) {
        continue;
      }
      const double apart = ends[i].second.Distance(ends[j].first);
      if (apart < near) {
        near = apart;
        next = j;
      }
      if (near < 1e-9) {
        break;
      }
    }
    if (next == ends.size()) {
      continue;
    }
    used[next] = true;
    if (near > 0.0) {
      add({pole(ends[i].second, 1.0), pole(ends[next].first, 1.0)});
    }
  }
  if (m_pieces.empty()) {
    m_low = {surface.FirstUParameter(), surface.FirstVParameter()};
    m_high = {surface.LastUParameter(), surface.LastVParameter()};
    return;
  }
  m_same = kOn * std::max({1.0, m_high[0] - m_low[0], m_high[1] - m_low[1]});
  m_bands.resize(std::clamp<std::size_t>(m_pieces.size(), 1, kMostBands));
  const double height = m_high[1] - m_low[1];
  const auto band = [&](double v) {
    const double share = height > 0.0 ? (v - m_low[1]) / height : 0.0;
    return static_cast<std::size_t>(std::clamp(share, 0.0, 1.0) * static_cast<double>(m_bands.size() - 1));
  };
  for (std::size_t i = 0; i < m_pieces.size(); ++i) {
    for (std::size_t b = band(m_pieces[i].low[1] - m_same); b <= band(m_pieces[i].high[1] + m_same); ++b) {
      m_bands[b].push_back(i);
    }
  }
}

void FaceTrims::add(std::vector<gp_XYZ> poles) {
  Piece piece;
  piece.low = {std::numeric_limits<double>::infinity(), std::numeric_limits<double>::infinity()};
  piece.high = {-piece.low[0], -piece.low[1]};
  for (const gp_XYZ& p : poles) {
    const std::array<double, 2> at{p.X() / p.Z(), p.Y() / p.Z()};
    for (std::size_t k = 0; k < 2; ++k) {
      piece.low[k] = std::min(piece.low[k], at[k]);
      piece.high[k] = std::max(piece.high[k], at[k]);
    }
  }
  for (std::size_t k = 0; k < 2; ++k) {
    m_low[k] = std::min(m_low[k], piece.low[k]);
    m_high[k] = std::max(m_high[k], piece.high[k]);
  }
  piece.poles = std::move(poles);
  m_pieces.push_back(std::move(piece));
}

FaceTrims::Side FaceTrims::crossed(const std::vector<gp_XYZ>& poles, double u, double v, int depth) const {
  std::array<double, 2> low{std::numeric_limits<double>::infinity(), std::numeric_limits<double>::infinity()};
  std::array<double, 2> high{-low[0], -low[1]};
  for (const gp_XYZ& p : poles) {
    const std::array<double, 2> at{p.X() / p.Z(), p.Y() / p.Z()};
    for (std::size_t k = 0; k < 2; ++k) {
      low[k] = std::min(low[k], at[k]);
      high[k] = std::max(high[k], at[k]);
    }
  }
  if (v < low[1] - m_same || v > high[1] + m_same || u > high[0] + m_same) {
    return Side::Even;
  }
  const double from = poles.front().Y() / poles.front().Z();
  const double to = poles.back().Y() / poles.back().Z();
  if (u < low[0] - m_same) {
    return (from > v) != (to > v) ? Side::Odd : Side::Even;
  }
  if (poles.size() == 2) {
    // A straight piece: how far the place lies beside it.
    const double du = poles[1].X() / poles[1].Z() - poles[0].X() / poles[0].Z();
    const double dv = to - from;
    const double length = std::hypot(du, dv);
    const double side = length > 0.0
                            ? ((u - poles[0].X() / poles[0].Z()) * dv - (v - from) * du) / length
                            : 0.0;
    if (std::abs(side) <= m_same) {
      return Side::On;
    }
    return (from > v) != (to > v) && (side < 0.0) == (dv > 0.0) ? Side::Odd : Side::Even;
  }
  if ((high[0] - low[0] <= m_same && high[1] - low[1] <= m_same) || depth > 60) {
    return Side::On;
  }
  std::vector<gp_XYZ> left(poles.size());
  std::vector<gp_XYZ> right = poles;
  for (std::size_t k = 0; k < poles.size(); ++k) {
    left[k] = right.front();
    for (std::size_t i = 0; i + 1 < poles.size() - k; ++i) {
      right[i] = (right[i] + right[i + 1]) * 0.5;
    }
  }
  const Side a = crossed(left, u, v, depth + 1);
  if (a == Side::On) {
    return a;
  }
  const Side b = crossed(right, u, v, depth + 1);
  return b == Side::On ? b : a == b ? Side::Even : Side::Odd;
}

bool FaceTrims::inside(double u, double v) const {
  if (u < m_low[0] - m_same || u > m_high[0] + m_same || v < m_low[1] - m_same || v > m_high[1] + m_same) {
    return false;
  }
  const double height = m_high[1] - m_low[1];
  const double share = height > 0.0 ? std::clamp((v - m_low[1]) / height, 0.0, 1.0) : 0.0;
  bool odd = false;
  for (const std::size_t i : m_bands[static_cast<std::size_t>(share * static_cast<double>(m_bands.size() - 1))]) {
    const Piece& piece = m_pieces[i];
    if (v < piece.low[1] - m_same || v > piece.high[1] + m_same || u > piece.high[0] + m_same) {
      continue;
    }
    const Side side = crossed(piece.poles, u, v, 0);
    if (side == Side::On) {
      return true;
    }
    odd = odd != (side == Side::Odd);
  }
  return odd;
}

bool FaceTrims::holds(const gp_Pnt2d& at) const {
  if (m_pieces.empty()) {
    return true;
  }
  // Brought to the borders by whole periods.
  std::array<double, 2> x{at.X(), at.Y()};
  for (std::size_t k = 0; k < 2; ++k) {
    if (m_period[k] > 0.0) {
      x[k] -= m_period[k] * std::floor((x[k] - m_low[k] + m_same) / m_period[k]);
    }
  }
  return inside(x[0], x[1]);
}

bool FaceTrims::reaches(double u0, double u1, double v0, double v1) const {
  for (const Piece& piece : m_pieces) {
    if (piece.low[0] <= u1 + m_same && piece.high[0] >= u0 - m_same && piece.low[1] <= v1 + m_same &&
        piece.high[1] >= v0 - m_same) {
      return true;
    }
  }
  return holds(gp_Pnt2d(0.5 * (u0 + u1), 0.5 * (v0 + v1)));
}

} // namespace mitcad::geometry::detail
