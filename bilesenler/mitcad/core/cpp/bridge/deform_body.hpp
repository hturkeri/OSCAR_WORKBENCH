// SPDX-License-Identifier: MIT
#pragma once

// C++ half of core/ffi/src/kernel/deform_body.rs: a body carried through a
// deformation of space (Deform Body).

#include <memory>

#include "mitcad/geometry/shape.hpp"
#include "rust/cxx.h"

namespace mitcad::bridge {

// Shared with Rust; defined in the generated mitcad_bridge/kernel/deform_body.h.
struct DeformData;

// geometry::deform_body.
std::shared_ptr<geometry::Shape> deform_body(const geometry::Shape& body, const DeformData& deformation);

} // namespace mitcad::bridge
