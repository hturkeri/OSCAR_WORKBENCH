# SPDX-License-Identifier: MIT
# A STEP file's bodies made again as features (`import-parametric`,
# mihad-additions.md "Bodies without history made parametric"): a small
# reverse-flow combustor made by MitCad and written as STEP; its bodies come
# back parametric, equal to the file's; the saved design follows its
# parameters (a hole's diameter and count, a vane count); a block comes back
# as a pushed profile; a body with neither an axis nor a direction stays as
# it is, with exit code 1.
#
# cmake -DCLI=<mitcad-cli> -DSCRIPTS=<tests> -DWORK=<folder> -P parametric-test.cmake

foreach(var CLI SCRIPTS WORK)
  if(NOT DEFINED ${var})
    message(FATAL_ERROR "parametric-test.cmake needs -D${var}=...")
  endif()
endforeach()

function(cli status)
  execute_process(COMMAND "${CLI}" ${ARGN} WORKING_DIRECTORY "${WORK}"
                  RESULT_VARIABLE got OUTPUT_VARIABLE out ERROR_VARIABLE err)
  if(NOT got EQUAL status)
    message(FATAL_ERROR "mitcad-cli ${ARGN}: ${got}, not ${status}:\n${out}${err}")
  endif()
  set(out "${out}${err}" PARENT_SCOPE)
endfunction()

function(expect what)
  foreach(pattern ${ARGN})
    if(NOT out MATCHES "${pattern}")
      message(FATAL_ERROR "${what}: no '${pattern}' in:\n${out}")
    endif()
  endforeach()
endfunction()

file(REMOVE_RECURSE "${WORK}")
file(MAKE_DIRECTORY "${WORK}")

cli(0 run "${SCRIPTS}/parametric_combustor.json")
cli(0 import-parametric combustor.step --save made.mitcad --report report.json)
expect("the report"
  "6 parametric, 0 partly plain, 0 plain"
  "Liner_Hole1: round hole x24, diameter 5.0000 mm"
  "Liner_Hole2: round hole x30, diameter 1.8000 mm"
  "Deflector x4 "
  "Swirler_Vane1: vane x8"
  "Swirler_Vane2: vane x10")
file(READ "${WORK}/report.json" report)
string(JSON bodies LENGTH "${report}" bodies)
math(EXPR last "${bodies} - 1")
foreach(i RANGE ${last})
  string(JSON result GET "${report}" bodies ${i} result)
  string(JSON difference GET "${report}" bodies ${i} difference)
  if(NOT result STREQUAL "parametric" OR difference GREATER 1e-6)
    message(FATAL_ERROR "body ${i}: ${result}, difference ${difference}")
  endif()
endforeach()

# The surfaces of all bodies lie on the file's.
cli(0 compare-step made.mitcad combustor.step --max-deviation 0.001 --max-relative 1e-6)

# Edited: other holes, and fewer and more vanes than the file has. The
# second row, up to a cone, is a pattern of bodies the combine follows.
foreach(edit "6:10:1402.61" "9:10:1464.51" "8:7:1406.6[78]" "8:12:1468.6[78]")
  string(REPLACE ":" ";" edit "${edit}")
  list(GET edit 0 first)
  list(GET edit 1 second)
  list(GET edit 2 volume)
  file(WRITE "${WORK}/edit.json" "[
    {\"cmd\": \"set_parameter\", \"name\": \"Liner_Hole1_D\", \"expression\": \"6 mm\"},
    {\"cmd\": \"set_parameter\", \"name\": \"Liner_Hole1_N\", \"expression\": \"20\"},
    {\"cmd\": \"set_parameter\", \"name\": \"Swirler_Vane1_N\", \"expression\": \"${first}\"},
    {\"cmd\": \"set_parameter\", \"name\": \"Swirler_Vane2_N\", \"expression\": \"${second}\"}]")
  cli(0 run edit.json --open made.mitcad)
  expect("${first} and ${second} vanes" "Bodies: 6" "Liner [^\n]*volume 50245.0" "Swirler [^\n]*volume ${volume}")
endforeach()

# Planned in two documents side by side, within a time that is enough: the
# same bodies. With no time at all every body stays as imported, and the
# report says why.
cli(0 import-parametric combustor.step --seconds 3600 --jobs 2 --report beside.json)
expect("two documents" "6 parametric, 0 partly plain, 0 plain" "Liner_Hole1: round hole x24, diameter 5.0000 mm"
       "Swirler_Vane2: vane x10")
file(READ "${WORK}/beside.json" beside)
string(JSON jobs GET "${beside}" jobs)
string(JSON budget GET "${beside}" budget)
if(NOT jobs EQUAL 2 OR NOT budget EQUAL 3600)
  message(FATAL_ERROR "two documents: jobs ${jobs}, budget ${budget}")
endif()
cli(1 import-parametric combustor.step --seconds 0.001 --report late.json)
expect("no time" "0 parametric, 0 partly plain, 6 plain" "the time was not enough for"
       "not tried: the conversion's 0 s were over")
file(READ "${WORK}/late.json" late)
string(JSON over GET "${late}" bodies 0 out_of_time)
if(NOT over)
  message(FATAL_ERROR "no time: the first body is not out of time")
endif()
cli(2 import-parametric combustor.step --seconds soon)

# A block has no axis: it is a profile pushed along a direction.
file(WRITE "${WORK}/block.json" [=[
[{"cmd": "add_feature", "def": {"type": "box", "plane": {"type": "origin", "plane": "xy"}, "corner": [0, 0],
  "length": 30, "width": 20, "height": 10, "operation": "new_body"}},
 {"cmd": "export", "path": "block.step"}]
]=])
cli(0 run block.json)
cli(0 import-parametric block.step)
expect("the block" "1 parametric, 0 partly plain, 0 plain" "volume 6000" "[(]extrude[)]: ok")

# A frustum of four slanted walls has neither an axis nor a direction.
file(WRITE "${WORK}/frustum.json" [=[
[{"cmd": "sketch.create"},
 {"cmd": "sketch.add_line", "sketch": "F1", "start": [0, 0], "end": [30, 0]},
 {"cmd": "sketch.add_line", "sketch": "F1", "start": [30, 0], "end": [26, 20]},
 {"cmd": "sketch.add_line", "sketch": "F1", "start": [26, 20], "end": [3, 17]},
 {"cmd": "sketch.add_line", "sketch": "F1", "start": [3, 17], "end": [0, 0]},
 {"cmd": "add_feature", "def": {"type": "extrude",
   "profiles": [{"sketch": "F1", "region": "r{c1[c10,c4],c4[c1,c7],c7[c4,c10],c10[c7,c1]}"}],
   "extent": {"type": "distance", "distance": 10, "taper": -0.2}, "operation": "new_body"}},
 {"cmd": "export", "path": "frustum.step"}]
]=])
cli(0 run frustum.json)
cli(1 import-parametric frustum.step)
expect("the frustum" "0 parametric, 0 partly plain, 1 plain" "volume 4045")
