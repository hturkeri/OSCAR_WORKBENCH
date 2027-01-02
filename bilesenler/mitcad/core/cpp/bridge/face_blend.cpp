// SPDX-License-Identifier: MIT
#include "bridge/face_blend.hpp"

#include <cstddef>
#include <cstdint>
#include <string>
#include <utility>

#include "mitcad/geometry/face_blend.hpp"
#include "mitcad_bridge/kernel/face_blend.h"

namespace mitcad::bridge {
namespace {

geometry::BlendFaces blend_faces(const geometry::Shape& body, const rust::Vec<rust::String>& faces, std::uint8_t side) {
  geometry::BlendFaces out;
  out.body = &body;
  out.faces.reserve(faces.size());
  for (const rust::String& face : faces) {
    out.faces.emplace_back(face);
  }
  switch (side) {
  case 1:
    out.side = geometry::BlendBallSide::Front;
    break;
  case 2:
    out.side = geometry::BlendBallSide::Back;
    break;
  default:
    break;
  }
  return out;
}

} // namespace

void face_blend(rust::Str feature, const geometry::Shape& first, const geometry::Shape& second,
                const FaceBlendData& blend, std::shared_ptr<geometry::Shape>& made_blend,
                std::shared_ptr<geometry::Shape>& made_first, std::shared_ptr<geometry::Shape>& made_second) {
  geometry::FaceBlend input;
  input.first = blend_faces(first, blend.first_faces, blend.first_side);
  input.second = blend_faces(second, blend.second_faces, blend.second_side);
  input.radii.reserve(blend.radii.size() / 2);
  for (std::size_t i = 0; i + 1 < blend.radii.size(); i += 2) {
    input.radii.push_back({blend.radii[i], blend.radii[i + 1]});
  }
  input.smooth = blend.smooth;
  input.reverse = blend.reverse;
  if (!blend.rho.empty()) {
    input.rho = blend.rho[0];
  }
  input.trim = blend.trim;
  input.stitch = blend.stitch;
  geometry::FaceBlendResult made = geometry::face_blend(std::string(feature), input);
  made_blend = std::move(made.blend);
  made_first = std::move(made.first);
  made_second = std::move(made.second);
}

} // namespace mitcad::bridge
