// SPDX-License-Identifier: MIT
#include "bridge/deform_body.hpp"

#include <array>
#include <cstdint>

#include "mitcad/geometry/deform_body.hpp"
#include "mitcad_bridge/kernel/deform_body.h"

namespace mitcad::bridge {
namespace {

gp_Pnt point(const std::array<double, 3>& at) {
  return {at[0], at[1], at[2]};
}

geometry::PullFalloff falloff(std::uint8_t value) {
  switch (value) {
  case 1:
    return geometry::PullFalloff::Round;
  case 2:
    return geometry::PullFalloff::Sharp;
  default:
    return geometry::PullFalloff::Smooth;
  }
}

geometry::Deformation::Kind kind(DeformKindData value) {
  switch (value) {
  case DeformKindData::Bend:
    return geometry::Deformation::Kind::Bend;
  case DeformKindData::Twist:
    return geometry::Deformation::Kind::Twist;
  case DeformKindData::Taper:
    return geometry::Deformation::Kind::Taper;
  case DeformKindData::Stretch:
    return geometry::Deformation::Kind::Stretch;
  default:
    return geometry::Deformation::Kind::Pull;
  }
}

} // namespace

std::shared_ptr<geometry::Shape> deform_body(const geometry::Shape& body, const DeformData& deformation) {
  geometry::Deformation input;
  input.kind = kind(deformation.kind);
  input.pulls.reserve(deformation.pulls.size());
  for (const PulledPointData& pull : deformation.pulls) {
    input.pulls.push_back(
        {point(pull.point), gp_Vec(point(pull.offset).XYZ()), pull.radius, falloff(pull.falloff)});
  }
  if (input.kind != geometry::Deformation::Kind::Pull) {
    input.axis = gp_Ax1(point(deformation.origin), gp_Dir(point(deformation.direction).XYZ()));
    if (deformation.range.size() == 2) {
      input.range = std::array<double, 2>{deformation.range[0], deformation.range[1]};
    }
    if (input.kind == geometry::Deformation::Kind::Bend) {
      input.toward = gp_Dir(point(deformation.toward).XYZ());
    }
  }
  input.amount = deformation.amount;
  input.smooth = deformation.smooth;
  input.kept.reserve(deformation.kept.size());
  for (const KeptBoxData& kept : deformation.kept) {
    input.kept.push_back({point(kept.low), point(kept.high), kept.transition});
  }
  return geometry::deform_body(body, input);
}

} // namespace mitcad::bridge
