// SPDX-License-Identifier: MIT
#pragma once

// A value that changes along something: given at positions from 0 to 1 and
// running between them, in proportion or level at every position. Used by
// Ruled Surface (its length and angle along a chain) and Variable Offset.

#include <vector>

namespace mitcad::geometry {

struct LawPoint {
  double at = 0.0; // 0 to 1
  double value = 0.0;
};

struct Law {
  std::vector<LawPoint> points; // two or more, in increasing order
  // Between two positions: in proportion, or as 3 x^2 - 2 x^3, level at
  // both. Before the first and after the last the value stays.
  bool smooth = false;

  // Throws, in words, where the positions or values cannot be used; `what`
  // names the law ("the length").
  void check(const char* what) const;
  double value(double at) const;
  double slope_before(double at) const;
  double slope_after(double at) const;
  bool same_ends() const;
};

} // namespace mitcad::geometry
