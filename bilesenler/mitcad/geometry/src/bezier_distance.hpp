// SPDX-License-Identifier: MIT
#pragma once

// The places of a Bezier patch (or curve) nearest to a point, found by
// branch and bound with true lower bounds. Defined in bezier_distance.cpp.
//
// With S = X / W the patch, the squared distance to a point p less r^2 has
// the sign of |X - p W|^2 - r^2 W^2, a polynomial of twice the degrees. In
// Bernstein form its values lie in the hull of its coefficients: where none
// is negative, no point of the patch is nearer than r. A part where that is
// not told is left when it has no place where the distance is level, solved
// when the polynomial is convex on it (one lowest place, found by Newton's
// steps), and halved otherwise.

#include <array>
#include <vector>

#include <gp_Pnt.hxx>
#include <gp_XYZ.hxx>

namespace mitcad::geometry::detail {

struct BezierPatch {
  // Orders - 1; v 0 for a curve.
  int u_degree = 0;
  int v_degree = 0;
  // Its place in the parameters of the surface or the curve.
  std::array<double, 2> u{};
  std::array<double, 2> v{};
  // Its poles' box.
  std::array<double, 3> low{};
  std::array<double, 3> high{};
  // Its sides as curves, where a crease (a knot without a common tangent)
  // may lie on them: the nearest place there need not be a level one. In
  // the patch's own parameters, the side's as u.
  struct Side;
  std::vector<Side> creases;

  // From poles and weights, u after v: pole (i, j) at i * (v_degree + 1) + j.
  BezierPatch(int u_degree, int v_degree, const std::vector<gp_Pnt>& poles, const std::vector<double>& weights);

private:
  friend class PatchSearch;
  gp_XYZ m_origin;
  double m_size2 = 0.0; // the largest squared distance of a pole from it
  bool m_rational = false;
  // |X|^2, W X and W^2 in Bernstein form of twice the degrees.
  std::vector<double> m_square;
  std::vector<gp_XYZ> m_mixed;
  std::vector<double> m_weight;
};

struct BezierPatch::Side {
  BezierPatch curve;
  bool along_u = false; // u runs along it
  double at = 0.0;      // the other parameter
};

// What a search asks and tells.
class PatchFeet {
public:
  virtual ~PatchFeet() = default;
  // Only places nearer than this matter; it may shrink from call to call.
  virtual double limit() const = 0;
  // The lowest place of a part of the patch, in the parameters of its
  // surface or curve; `inner` where the distance is level there.
  virtual void take(double u, double v, bool inner) = 0;
};

// Calls `feet.take` for the places of the patch that may be nearest to p.
void search_patch(const BezierPatch& patch, const gp_Pnt& p, PatchFeet& feet);

} // namespace mitcad::geometry::detail
