// SPDX-License-Identifier: MIT
#pragma once

// Whether a place in a face's parameters lies in the face, told on its exact
// boundary curves. Defined in face_trims.cpp.
//
// The boundary curves are kept as Bezier pieces, which lie in the hull of
// their poles. A ray from the place crosses a piece that lies wholly to one
// side of it as often as the piece's ends lie on either side of the ray; a
// piece the place lies beside is halved until that holds. So a place close
// to a round border is on the right side of it, however close.

#include <array>
#include <cstddef>
#include <vector>

#include <BRepAdaptor_Surface.hxx>
#include <TopoDS_Face.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_XYZ.hxx>

namespace mitcad::geometry::detail {

class FaceTrims {
public:
  FaceTrims(const TopoDS_Face& face, const BRepAdaptor_Surface& surface);

  // In the face or on its border.
  bool holds(const gp_Pnt2d& at) const;
  // Whether a part of the face may lie in the parameters' rectangle; false
  // only where none does.
  bool reaches(double u0, double u1, double v0, double v1) const;

  // The rectangle around the borders.
  const std::array<double, 2>& low() const { return m_low; }
  const std::array<double, 2>& high() const { return m_high; }
  std::size_t pieces() const { return m_pieces.size(); }

private:
  struct Piece {
    std::vector<gp_XYZ> poles; // u and v times the weight, the weight
    std::array<double, 2> low{};
    std::array<double, 2> high{};
  };
  enum class Side { Even, Odd, On };

  void add(std::vector<gp_XYZ> poles);
  // The crossings of the ray towards greater u with a piece.
  Side crossed(const std::vector<gp_XYZ>& poles, double u, double v, int depth) const;
  bool inside(double u, double v) const;

  std::vector<Piece> m_pieces;
  // The pieces by the bands of v they reach.
  std::vector<std::vector<std::size_t>> m_bands;
  std::array<double, 2> m_low{};
  std::array<double, 2> m_high{};
  std::array<double, 2> m_period{}; // 0: none
  double m_same = 0.0;
};

} // namespace mitcad::geometry::detail
