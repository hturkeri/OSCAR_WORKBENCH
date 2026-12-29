# SPDX-License-Identifier: MIT
# A surface body cut by a cylinder, a sphere and an extrusion keeps the part
# outside them (tests/cut_surface_body.json).
add_test(NAME cli.cut_surface_body
  COMMAND mitcad-cli run "${CMAKE_CURRENT_SOURCE_DIR}/tests/cut_surface_body.json")
