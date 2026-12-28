# SPDX-License-Identifier: MIT
# Highlight lines on a cylinder, a ball, a torus and a free-form sheet, each
# point against the distance of its normal line from the light line; planes
# cut through a ball, a cylinder, a torus, a rounded box and free-form
# sheets, with the known curvatures, joints and inflections.
target_sources(test_geometry_surfaces PRIVATE tests/test_surface_lines.cpp)
add_test(NAME geometry.surface_lines COMMAND test_geometry_surfaces surface_lines)
