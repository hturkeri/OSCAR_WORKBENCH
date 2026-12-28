# SPDX-License-Identifier: MIT
# Match Surface on a trimmed face with the real kernel (mitcad#455): a flat
# face with a hole, its side matched G2 to a cylinder's strip and the hole's
# rim G1 to a tube, sewn and measured edge by edge, through an edit of the
# dimension upstream; Fair Surface on it, a wall of it, refusals
# (tests/match_trimmed_faces.json, saved); reopened, edited again, a part of
# the side matched (tests/match_trimmed_faces_reopened.json).
set(mitcad_match_trimmed_faces "${CMAKE_CURRENT_BINARY_DIR}/match-trimmed-faces")
file(MAKE_DIRECTORY "${mitcad_match_trimmed_faces}")
add_test(NAME cli.match_trimmed_faces
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/match_trimmed_faces.json"
          --save "${mitcad_match_trimmed_faces}/design.mitcad")
set_tests_properties(cli.match_trimmed_faces PROPERTIES
  WORKING_DIRECTORY "${mitcad_match_trimmed_faces}"
  FIXTURES_SETUP cli_match_trimmed_faces)
add_test(NAME cli.match_trimmed_faces_reopened
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/match_trimmed_faces_reopened.json"
          --open "${mitcad_match_trimmed_faces}/design.mitcad")
set_tests_properties(cli.match_trimmed_faces_reopened PROPERTIES
  WORKING_DIRECTORY "${mitcad_match_trimmed_faces}"
  FIXTURES_REQUIRED cli_match_trimmed_faces)
