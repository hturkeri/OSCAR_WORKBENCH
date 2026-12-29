# SPDX-License-Identifier: MIT
# Match Surface of a whole side with the real kernel (mitcad#455): G2 to a
# cylinder's strip, sewn and measured (tests/match_whole_side.json); a design
# saved before the result was measured keeps its torn face with a warning
# until the match is edited (tests/match_saved_before.json).
add_test(NAME cli.match_whole_side
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/match_whole_side.json")
add_test(NAME cli.match_saved_before
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/match_saved_before.json"
          --open "${CMAKE_CURRENT_SOURCE_DIR}/tests/match_saved_before.mitcad")
# The script exported from that design builds the same match again.
add_test(NAME cli.match_saved_before_script
  COMMAND mitcad-cli export-script "${CMAKE_CURRENT_SOURCE_DIR}/tests/match_saved_before.mitcad"
          --check)
