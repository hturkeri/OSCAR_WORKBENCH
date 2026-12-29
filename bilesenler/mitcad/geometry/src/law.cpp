// SPDX-License-Identifier: MIT
#include "mitcad/geometry/law.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <stdexcept>
#include <string>

namespace mitcad::geometry {
namespace {

double slope(const Law& law, double at, bool after) {
  const std::vector<LawPoint>& p = law.points;
  for (std::size_t i = 0; i + 1 < p.size(); ++i) {
    const bool inside = after ? at >= p[i].at && at < p[i + 1].at : at > p[i].at && at <= p[i + 1].at;
    if (inside) {
      const double width = p[i + 1].at - p[i].at;
      const double x = (at - p[i].at) / width;
      const double mean = (p[i + 1].value - p[i].value) / width;
      return law.smooth ? mean * 6.0 * x * (1.0 - x) : mean;
    }
  }
  return 0.0;
}

} // namespace

void Law::check(const char* what) const {
  if (points.size() < 2) {
    throw std::invalid_argument(std::string(what) + " along the way needs values at two positions or more");
  }
  for (std::size_t i = 0; i < points.size(); ++i) {
    if (!(points[i].at >= 0.0 && points[i].at <= 1.0)) {
      throw std::invalid_argument(std::string(what) + ": a position lies between 0 and 1");
    }
    if (!std::isfinite(points[i].value)) {
      throw std::invalid_argument(std::string(what) + ": a value is not a number");
    }
    if (i > 0 && !(points[i].at - points[i - 1].at > 1.0e-6)) {
      throw std::invalid_argument(std::string(what) + ": the positions must increase");
    }
  }
}

double Law::value(double at) const {
  if (at <= points.front().at) {
    return points.front().value;
  }
  for (std::size_t i = 0; i + 1 < points.size(); ++i) {
    if (at <= points[i + 1].at) {
      const double x = (at - points[i].at) / (points[i + 1].at - points[i].at);
      const double share = smooth ? x * x * (3.0 - 2.0 * x) : x;
      return points[i].value + (points[i + 1].value - points[i].value) * share;
    }
  }
  return points.back().value;
}

double Law::slope_before(double at) const { return slope(*this, at, false); }
double Law::slope_after(double at) const { return slope(*this, at, true); }

bool Law::same_ends() const {
  const double size = std::max({1.0, std::abs(points.front().value), std::abs(points.back().value)});
  return std::abs(points.front().value - points.back().value) <= 1.0e-9 * size;
}

} // namespace mitcad::geometry
