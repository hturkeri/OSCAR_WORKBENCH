# SPDX-License-Identifier: MIT
# Surfaces that continue the faces beside their borders, with the real
# kernel (core/model-api/src/reference/mihad-additions.md "Networks and lofts that continue
# the faces beside them"): curvature continuous between two open sheets,
# measured on the stitched body's exact geometry, following an edit upstream,
# refused in words (tests/loft_chain_ends.json, saved); reopened and edited
# again (tests/loft_chain_ends_reopened.json).
set(mitcad_loft_chain_ends "${CMAKE_CURRENT_BINARY_DIR}/loft-chain-ends")
file(MAKE_DIRECTORY "${mitcad_loft_chain_ends}")
add_test(NAME cli.loft_chain_ends
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/loft_chain_ends.json"
          --save "${mitcad_loft_chain_ends}/design.mitcad")
set_tests_properties(cli.loft_chain_ends PROPERTIES
  WORKING_DIRECTORY "${mitcad_loft_chain_ends}"
  FIXTURES_SETUP cli_loft_chain_ends)
add_test(NAME cli.loft_chain_ends_reopened
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/loft_chain_ends_reopened.json"
          --open "${mitcad_loft_chain_ends}/design.mitcad")
set_tests_properties(cli.loft_chain_ends_reopened PROPERTIES
  WORKING_DIRECTORY "${mitcad_loft_chain_ends}"
  FIXTURES_REQUIRED cli_loft_chain_ends)
