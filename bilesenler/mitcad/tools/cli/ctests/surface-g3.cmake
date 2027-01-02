# SPDX-License-Identifier: MIT
# G3 with the real kernel (mitcad#455): a blend between a spline's strip and
# a cylinder's and a match onto it, sewn and measured edge by edge, through
# an edit upstream; what refuses G3 (tests/surface_g3.json, saved);
# reopened and edited again (tests/surface_g3_reopened.json).
set(mitcad_surface_g3 "${CMAKE_CURRENT_BINARY_DIR}/surface-g3")
file(MAKE_DIRECTORY "${mitcad_surface_g3}")
add_test(NAME cli.surface_g3
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/surface_g3.json"
          --save "${mitcad_surface_g3}/design.mitcad")
set_tests_properties(cli.surface_g3 PROPERTIES
  WORKING_DIRECTORY "${mitcad_surface_g3}"
  FIXTURES_SETUP cli_surface_g3)
add_test(NAME cli.surface_g3_reopened
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/surface_g3_reopened.json"
          --open "${mitcad_surface_g3}/design.mitcad")
set_tests_properties(cli.surface_g3_reopened PROPERTIES
  WORKING_DIRECTORY "${mitcad_surface_g3}"
  FIXTURES_REQUIRED cli_surface_g3)
