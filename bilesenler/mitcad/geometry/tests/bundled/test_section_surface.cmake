# SPDX-License-Identifier: MIT
# Section Surface: lines, arcs, conics and cubics square to a spine.
target_sources(test_geometry_surfaces PRIVATE tests/test_section_surface.cpp)
add_test(NAME geometry.section_surface COMMAND test_geometry_surfaces section_surface)
