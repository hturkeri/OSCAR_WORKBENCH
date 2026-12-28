// SPDX-License-Identifier: MIT
#include "surface_contact.hpp"

#include <stdexcept>

namespace mitcad::geometry::detail {

SurfacePoint::SurfacePoint(const Adaptor3d_Surface& surface, double u, double v, int order) {
  switch (order) {
  case 1:
    surface.D1(u, v, m_p, m_d10, m_d01);
    break;
  case 2:
    surface.D2(u, v, m_p, m_d10, m_d01, m_d20, m_d02, m_d11);
    break;
  case 3:
    surface.D3(u, v, m_p, m_d10, m_d01, m_d20, m_d02, m_d11, m_d30, m_d03, m_d21, m_d12);
    break;
  default:
    throw std::invalid_argument("a surface point has derivatives of order 1 to 3");
  }
  m_n = m_d10.Crossed(m_d01);
  const double size = m_n.Magnitude();
  m_regular = size > 1.0e-12 && size > 1.0e-7 * m_d10.Magnitude() * m_d01.Magnitude();
  if (m_regular) {
    m_n.Divide(size);
  }
}

gp_Vec2d SurfacePoint::parameters(const gp_Vec& vector) const {
  const double e = m_d10.Dot(m_d10);
  const double f = m_d10.Dot(m_d01);
  const double g = m_d01.Dot(m_d01);
  const double det = e * g - f * f;
  const double x = vector.Dot(m_d10);
  const double y = vector.Dot(m_d01);
  return gp_Vec2d((x * g - y * f) / det, (y * e - x * f) / det);
}

gp_Vec SurfacePoint::first(const gp_Vec2d& d) const { return m_d10 * d.X() + m_d01 * d.Y(); }

gp_Vec SurfacePoint::second(const gp_Vec2d& d) const {
  return m_d20 * (d.X() * d.X()) + m_d11 * (2.0 * d.X() * d.Y()) + m_d02 * (d.Y() * d.Y());
}

gp_Vec SurfacePoint::third(const gp_Vec2d& d) const {
  const double a = d.X();
  const double b = d.Y();
  return m_d30 * (a * a * a) + m_d21 * (3.0 * a * a * b) + m_d12 * (3.0 * a * b * b) + m_d03 * (b * b * b);
}

double SurfacePoint::curvature(const gp_Vec& a, const gp_Vec& b) const {
  const gp_Vec2d x = parameters(a);
  const gp_Vec2d y = parameters(b);
  return m_d20.Dot(m_n) * x.X() * y.X() + m_d11.Dot(m_n) * (x.X() * y.Y() + x.Y() * y.X()) +
         m_d02.Dot(m_n) * x.Y() * y.Y();
}

double SurfacePoint::rate(const gp_Vec& a) const {
  // Along a parameter line with velocity a: the third derivative's normal
  // part is the form's derivative plus three times the form of the
  // acceleration's tangent part and the velocity.
  const gp_Vec2d d = parameters(a);
  const gp_Vec bend = second(d);
  const gp_Vec slide = bend - m_n * bend.Dot(m_n);
  return third(d).Dot(m_n) - 3.0 * curvature(slide, a);
}

} // namespace mitcad::geometry::detail
