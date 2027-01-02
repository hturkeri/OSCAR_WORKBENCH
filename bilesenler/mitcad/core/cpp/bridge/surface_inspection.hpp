// SPDX-License-Identifier: MIT
#pragma once

// C++ half of core/ffi/src/kernel/surface_inspection.rs: highlight lines,
// section curvature and surface deviation. A name that finds no face of the
// shape is an error.

#include "mitcad/geometry/shape.hpp"
#include "rust/cxx.h"

namespace mitcad::bridge {

// Shared with Rust; defined in the generated
// mitcad_bridge/kernel/surface_inspection.h.
struct LightRowInfo;
struct HighlightInfo;
struct CutCurveInfo;
struct DeviationParams;
struct DeviationInfo;

HighlightInfo highlight_lines(const geometry::Shape& shape, rust::Slice<const rust::String> faces,
                              const LightRowInfo& row, double deviation);

rust::Vec<CutCurveInfo> section_curvature(const geometry::Shape& shape, rust::Slice<const rust::String> faces,
                                          rust::Slice<const double> planes, double deviation);

DeviationInfo surface_deviation(const geometry::Shape& shape, rust::Slice<const rust::String> faces,
                                const geometry::Shape& reference, rust::Slice<const rust::String> reference_faces,
                                const DeviationParams& params);

} // namespace mitcad::bridge
