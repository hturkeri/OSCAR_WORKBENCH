# SPDX-License-Identifier: MIT
# Surfaces that continue the faces beside their borders, with the real
# kernel (core/model-api/src/reference/mihad-additions.md "Networks and lofts that continue
# the faces beside them"): curvature continuous between two open sheets,
# measured on the stitched body's exact geometry, following an edit upstream,
# refused in words (tests/network_borders.json, saved); reopened and edited
# again (tests/network_borders_reopened.json).
set(mitcad_network_borders "${CMAKE_CURRENT_BINARY_DIR}/network-borders")
file(MAKE_DIRECTORY "${mitcad_network_borders}")
add_test(NAME cli.network_borders
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/network_borders.json"
          --save "${mitcad_network_borders}/design.mitcad")
set_tests_properties(cli.network_borders PROPERTIES
  WORKING_DIRECTORY "${mitcad_network_borders}"
  FIXTURES_SETUP cli_network_borders)
add_test(NAME cli.network_borders_reopened
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/network_borders_reopened.json"
          --open "${mitcad_network_borders}/design.mitcad")
set_tests_properties(cli.network_borders_reopened PROPERTIES
  WORKING_DIRECTORY "${mitcad_network_borders}"
  FIXTURES_REQUIRED cli_network_borders)
