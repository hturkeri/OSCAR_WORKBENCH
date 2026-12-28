// SPDX-License-Identifier: MIT
#pragma once

// What two surfaces compare where they meet: the point, the normal, the
// normal curvature in a direction and how fast that curvature changes along
// it (G0 to G3). Defined in surface_contact.cpp.

#include <Adaptor3d_Surface.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>
#include <gp_Vec2d.hxx>

namespace mitcad::geometry::detail {

// A surface at one of its parameters, with derivatives up to `order`
// (1 to 3). `regular` is false where the parametrisation is singular (a
// pole); the forms below then mean nothing. The normal is du x dv.
class SurfacePoint {
public:
  SurfacePoint() = default;
  SurfacePoint(const Adaptor3d_Surface& surface, double u, double v, int order);

  bool regular() const { return m_regular; }
  const gp_Pnt& point() const { return m_p; }
  const gp_Vec& normal() const { return m_n; }
  const gp_Vec& du() const { return m_d10; }
  const gp_Vec& dv() const { return m_d01; }

  // The parameter direction whose image is the vector's part in the
  // tangent plane.
  gp_Vec2d parameters(const gp_Vec& vector) const;
  // The first, second and third derivative along the straight parameter
  // line in the direction `d`.
  gp_Vec first(const gp_Vec2d& d) const;
  gp_Vec second(const gp_Vec2d& d) const;
  gp_Vec third(const gp_Vec2d& d) const;

  // The second fundamental form of two tangent vectors: of a unit vector
  // twice, the normal curvature in its direction.
  double curvature(const gp_Vec& a, const gp_Vec& b) const;
  // The covariant derivative of the second fundamental form, three times
  // the same tangent vector: of a unit vector, the rate the curvature of
  // the normal section in its direction changes with length there. It does
  // not depend on the parametrisation, so two surfaces with the same
  // points, normals and curvatures along a curve are G3 across it where
  // their rates across it agree.
  double rate(const gp_Vec& a) const;

private:
  gp_Pnt m_p;
  gp_Vec m_n, m_d10, m_d01, m_d20, m_d11, m_d02, m_d30, m_d21, m_d12, m_d03;
  bool m_regular = false;
};

} // namespace mitcad::geometry::detail
