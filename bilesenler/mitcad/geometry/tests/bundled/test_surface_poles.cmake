# SPDX-License-Identifier: MIT
# Edit Surface and Rebuild Surface: a face's control net moved and refitted.
target_sources(test_geometry_surfaces PRIVATE tests/test_surface_poles.cpp)
add_test(NAME geometry.surface_poles COMMAND test_geometry_surfaces surface_poles)
