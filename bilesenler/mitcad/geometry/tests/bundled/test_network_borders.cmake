# SPDX-License-Identifier: MIT
# Boundary Surface's networks whose outermost curves continue the faces
# beside them, tangent or curved.
target_sources(test_geometry_surfaces PRIVATE tests/test_network_borders.cpp tests/border_measure.hpp)
add_test(NAME geometry.network_borders COMMAND test_geometry_surfaces network_borders)
