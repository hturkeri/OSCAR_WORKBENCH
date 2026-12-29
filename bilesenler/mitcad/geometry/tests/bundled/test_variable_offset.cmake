# SPDX-License-Identifier: MIT
# Variable Offset: a face offset by distances that change over it.
target_sources(test_geometry_surfaces PRIVATE tests/test_variable_offset.cpp)
add_test(NAME geometry.variable_offset COMMAND test_geometry_surfaces variable_offset)
