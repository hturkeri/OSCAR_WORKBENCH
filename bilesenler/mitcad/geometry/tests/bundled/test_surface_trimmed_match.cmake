# SPDX-License-Identifier: MIT
# Match and Fair Surface on trimmed faces, chosen edges, closed chains and
# parts of a chain, and G3 of Match and Blend Surface (mitcad#455): every
# border measured by plane sections, the edges that stay, refusals.
target_sources(test_geometry_surfaces PRIVATE tests/test_surface_trimmed_match.cpp)
add_test(NAME geometry.surface_trimmed_match COMMAND test_geometry_surfaces surface_trimmed_match)
set_tests_properties(geometry.surface_trimmed_match PROPERTIES TIMEOUT 900)
