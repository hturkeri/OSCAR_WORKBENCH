// SPDX-License-Identifier: MIT
#pragma once

// C++ half of core/ffi/src/kernel/surface_poles.rs: a face's control net
// read, moved (Edit Surface) and refitted (Rebuild Surface).

#include <cstdint>
#include <memory>

#include "mitcad/geometry/shape.hpp"
#include "rust/cxx.h"

namespace mitcad::bridge {

// Shared with Rust; defined in the generated mitcad_bridge/kernel/surface_poles.h.
struct NetFitData;
struct RebuiltData;
struct SurfaceEditData;
struct SurfacePolesData;

// geometry::surface_poles, edit_surface and rebuild_surface on `body`; an
// empty `face` is its only one, `tolerance` has one value or none.
SurfacePolesData surface_poles(const geometry::Shape& body, rust::Str face, const SurfaceEditData& edit);
std::shared_ptr<geometry::Shape> edit_surface(const geometry::Shape& body, rust::Str face,
                                              const SurfaceEditData& edit);
std::shared_ptr<geometry::Shape> rebuild_surface(const geometry::Shape& body, rust::Str face, const NetFitData& fit,
                                                 std::uint8_t borders, rust::Slice<const double> tolerance,
                                                 RebuiltData& measured);

} // namespace mitcad::bridge
