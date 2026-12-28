# SPDX-License-Identifier: MIT
# Surface Deviation: distances between spheres, to a box's edges and corners
# from both sides, over open borders, between offset free-form faces, with
# their extremes, means and areas known.
target_sources(test_geometry_surfaces PRIVATE tests/test_surface_deviation.cpp)
add_test(NAME geometry.surface_deviation COMMAND test_geometry_surfaces surface_deviation)
