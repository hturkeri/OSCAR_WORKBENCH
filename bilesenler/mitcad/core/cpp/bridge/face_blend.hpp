// SPDX-License-Identifier: MIT
#pragma once

// C++ half of core/ffi/src/kernel/face_blend.rs: a ball rolled between two
// sets of faces (Face Blend).

#include <memory>

#include "mitcad/geometry/shape.hpp"
#include "rust/cxx.h"

namespace mitcad::bridge {

// Shared with Rust; defined in the generated mitcad_bridge/kernel/face_blend.h.
struct FaceBlendData;

// geometry::face_blend; one body is given as both. What is not made stays
// null.
void face_blend(rust::Str feature, const geometry::Shape& first, const geometry::Shape& second,
                const FaceBlendData& blend, std::shared_ptr<geometry::Shape>& made_blend,
                std::shared_ptr<geometry::Shape>& made_first, std::shared_ptr<geometry::Shape>& made_second);

} // namespace mitcad::bridge
