# SPDX-License-Identifier: MIT
# Ruled Surface with length and angle laws along its chain.
target_sources(test_geometry_surfaces PRIVATE tests/test_law_extension.cpp)
add_test(NAME geometry.law_extension COMMAND test_geometry_surfaces law_extension)
