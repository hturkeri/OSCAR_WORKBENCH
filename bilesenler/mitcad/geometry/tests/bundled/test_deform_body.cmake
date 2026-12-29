# SPDX-License-Identifier: MIT
# Deform Body: points pulled, bends, twists, tapers and stretches.
target_sources(test_geometry_surfaces PRIVATE tests/test_deform_body.cpp)
add_test(NAME geometry.deform_body COMMAND test_geometry_surfaces deform_body)
