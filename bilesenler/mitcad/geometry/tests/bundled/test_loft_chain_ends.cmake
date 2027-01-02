# SPDX-License-Identifier: MIT
# Lofts that leave a chain of a body's edges tangent to the faces beside it
# or also curved as they are.
target_sources(test_geometry_surfaces PRIVATE tests/test_loft_chain_ends.cpp)
add_test(NAME geometry.loft_chain_ends COMMAND test_geometry_surfaces loft_chain_ends)
