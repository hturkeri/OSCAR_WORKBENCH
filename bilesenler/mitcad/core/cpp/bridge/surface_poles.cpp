// SPDX-License-Identifier: MIT
#include "bridge/surface_poles.hpp"

#include <algorithm>
#include <cstddef>
#include <limits>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include "mitcad/geometry/surface_poles.hpp"
#include "mitcad_bridge/kernel/surface_poles.h"

namespace mitcad::bridge {
namespace {

// A count of the model's; one past the numbers of C++ is past every net.
int count(std::uint32_t value) {
  return static_cast<int>(std::min<std::uint32_t>(value, std::numeric_limits<int>::max()));
}

geometry::BorderHold hold(std::uint8_t value) {
  switch (value) {
  case 1:
    return geometry::BorderHold::G0;
  case 2:
    return geometry::BorderHold::G1;
  case 3:
    return geometry::BorderHold::G2;
  default:
    return geometry::BorderHold::Free;
  }
}

geometry::NetFit net_fit(const NetFitData& fit) {
  geometry::NetFit out;
  out.u_degree = count(fit.u_degree);
  out.v_degree = count(fit.v_degree);
  out.u_spans = count(fit.u_spans);
  out.v_spans = count(fit.v_spans);
  return out;
}

geometry::SurfaceEdit surface_edit(const SurfaceEditData& edit) {
  geometry::SurfaceEdit out;
  if (edit.has_rebuild) {
    out.rebuild = net_fit(edit.rebuild);
  }
  out.u_count = count(edit.u_count);
  out.v_count = count(edit.v_count);
  out.u_degree = count(edit.degree[0]);
  out.v_degree = count(edit.degree[1]);
  out.u_spans = count(edit.patches[0]);
  out.v_spans = count(edit.patches[1]);
  out.lock_trims = edit.lock_trims;
  out.moves.reserve(edit.moves.size());
  for (const PoleMoveData& move : edit.moves) {
    geometry::PoleMove converted;
    converted.u = move.u;
    converted.v = move.v;
    converted.offset = gp_Vec(move.offset[0], move.offset[1], move.offset[2]);
    converted.radius = move.radius;
    converted.linear = move.linear;
    out.moves.push_back(converted);
  }
  for (std::size_t side = 0; side < out.locks.size(); ++side) {
    out.locks[side] = hold(edit.locks[side]);
  }
  return out;
}

rust::Vec<double> coordinates(const std::vector<gp_Pnt>& points) {
  rust::Vec<double> out;
  out.reserve(points.size() * 3);
  for (const gp_Pnt& point : points) {
    out.push_back(point.X());
    out.push_back(point.Y());
    out.push_back(point.Z());
  }
  return out;
}

template <typename To, typename From> rust::Vec<To> values(const std::vector<From>& from) {
  rust::Vec<To> out;
  out.reserve(from.size());
  for (const auto& value : from) {
    out.push_back(static_cast<To>(value));
  }
  return out;
}

} // namespace

SurfacePolesData surface_poles(const geometry::Shape& body, rust::Str face, const SurfaceEditData& edit) {
  const geometry::SurfacePoles poles = geometry::surface_poles(body, std::string(face), surface_edit(edit));
  SurfacePolesData out;
  out.u_degree = static_cast<std::uint32_t>(poles.u_degree);
  out.v_degree = static_cast<std::uint32_t>(poles.v_degree);
  out.u_count = static_cast<std::uint32_t>(poles.u_count);
  out.v_count = static_cast<std::uint32_t>(poles.v_count);
  out.u_closed = poles.u_closed;
  out.v_closed = poles.v_closed;
  out.rational = poles.rational;
  out.trimmed = poles.trimmed;
  out.u_knots = values<double>(poles.u_knots);
  out.v_knots = values<double>(poles.v_knots);
  out.u_multiplicities = values<std::uint32_t>(poles.u_multiplicities);
  out.v_multiplicities = values<std::uint32_t>(poles.v_multiplicities);
  out.poles = coordinates(poles.poles);
  out.moved = coordinates(poles.moved);
  out.weights = values<double>(poles.weights);
  out.locked = values<bool>(poles.locked);
  out.deviation = poles.deviation;
  return out;
}

std::shared_ptr<geometry::Shape> edit_surface(const geometry::Shape& body, rust::Str face,
                                              const SurfaceEditData& edit) {
  return geometry::edit_surface(body, std::string(face), surface_edit(edit));
}

std::shared_ptr<geometry::Shape> rebuild_surface(const geometry::Shape& body, rust::Str face, const NetFitData& fit,
                                                 std::uint8_t borders, rust::Slice<const double> tolerance,
                                                 RebuiltData& measured) {
  const std::optional<double> within = tolerance.empty() ? std::nullopt : std::optional<double>(tolerance[0]);
  geometry::RebuiltSurface rebuilt =
      geometry::rebuild_surface(body, std::string(face), net_fit(fit), hold(borders), within);
  measured.deviation = rebuilt.deviation;
  measured.exact = rebuilt.exact;
  measured.u_count = static_cast<std::uint32_t>(rebuilt.u_count);
  measured.v_count = static_cast<std::uint32_t>(rebuilt.v_count);
  return std::move(rebuilt.body);
}

} // namespace mitcad::bridge
