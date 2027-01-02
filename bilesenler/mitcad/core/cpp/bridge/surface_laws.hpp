// SPDX-License-Identifier: MIT
#pragma once

// C++ half of core/ffi/src/kernel/surface_laws.rs: Variable Offset and
// Section Surface.

#include <memory>

#include "bridge/shape.hpp"
#include "mitcad/geometry/shape.hpp"
#include "mitcad_bridge/kernel/surface_fills.h"
#include "mitcad_bridge/kernel/surface_offsets.h"
#include "mitcad_bridge/kernel/sweeps.h"
#include "rust/cxx.h"

namespace mitcad::bridge {

// Shared with Rust; defined in the generated mitcad_bridge/kernel/surface_laws.h.
struct VariableOffsetData;
struct SectionData;

// geometry::variable_offset.
std::shared_ptr<geometry::Shape> variable_offset(rust::Str feature, const geometry::Shape& body, rust::Str face,
                                                 const VariableOffsetData& distances);
// geometry::section_surface.
std::shared_ptr<geometry::Shape> section_surface(rust::Str feature, const ShapeList& bodies,
                                                 rust::Slice<const SweepCurve> curves, const SectionData& section);

} // namespace mitcad::bridge
