// SPDX-License-Identifier: MIT
#include "bridge/surface_laws.hpp"

#include <array>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "bridge/surface_fills.hpp"
#include "bridge/surface_offsets.hpp"
#include "mitcad/geometry/section_surface.hpp"
#include "mitcad/geometry/variable_offset.hpp"
#include "mitcad_bridge/kernel/surface_laws.h"

namespace mitcad::bridge {
namespace {

geometry::SectionShape shape_of(std::uint8_t shape) {
  switch (shape) {
  case 0:
    return geometry::SectionShape::Line;
  case 1:
    return geometry::SectionShape::Arc;
  case 2:
    return geometry::SectionShape::Conic;
  case 3:
    return geometry::SectionShape::Cubic;
  default:
    throw std::invalid_argument("section surface: unknown shape " + std::to_string(shape));
  }
}

std::optional<double> value_of(const rust::Vec<double>& values) {
  return values.empty() ? std::nullopt : std::optional<double>(values[0]);
}

} // namespace

std::shared_ptr<geometry::Shape> variable_offset(rust::Str feature, const geometry::Shape& body, rust::Str face,
                                                 const VariableOffsetData& distances) {
  geometry::OffsetDistances over;
  if (!distances.corners.empty()) {
    if (distances.corners.size() != 4) {
      throw std::invalid_argument("variable offset: a face has four corners");
    }
    over.corners = std::array<double, 4>{distances.corners[0], distances.corners[1], distances.corners[2],
                                         distances.corners[3]};
  }
  over.smooth = distances.smooth;
  over.law = law_of(distances.law);
  over.along_v = distances.along_v;
  return geometry::variable_offset(std::string(feature), body, std::string(face), over);
}

std::shared_ptr<geometry::Shape> section_surface(rust::Str feature, const ShapeList& bodies,
                                                 rust::Slice<const SweepCurve> curves, const SectionData& section) {
  const auto guide = [&](const rust::Vec<BoundaryData>& data) -> std::optional<geometry::BoundaryCurve> {
    if (data.empty()) {
      return std::nullopt;
    }
    return std::move(
        boundary_curves(rust::Slice<const BoundaryData>(data.data(), data.size()), bodies, curves).front());
  };
  const auto needed = [&](const rust::Vec<BoundaryData>& data, const char* what) {
    std::optional<geometry::BoundaryCurve> found = guide(data);
    if (!found) {
      throw std::invalid_argument(std::string("section surface: no ") + what + " is given");
    }
    return std::move(*found);
  };
  geometry::SectionSpec spec;
  spec.feature = std::string(feature);
  spec.shape = shape_of(section.shape);
  spec.spine = needed(section.spine, "spine");
  spec.start = needed(section.start, "start guide");
  spec.end = needed(section.end, "end guide");
  spec.middle = guide(section.middle);
  spec.radius = value_of(section.radius);
  spec.flip = section.flip;
  spec.apex = guide(section.apex);
  spec.shoulder = guide(section.shoulder);
  spec.rho = value_of(section.rho);
  return geometry::section_surface(spec);
}

} // namespace mitcad::bridge
