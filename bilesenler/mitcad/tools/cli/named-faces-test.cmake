# SPDX-License-Identifier: MIT
# Names of faces (mihad-additions.md "Named faces") from the design to STEP and
# back: a rounded and bevelled block whose 11 faces are named by
# `name_faces`, among them the extrusion's top face, which has a location of
# its own; every name is in the STEP file. A design file with `named_faces`
# alone (MitCad 0.81) keeps its names, and the STEP file's names come back
# as selection sets.
#
# cmake -DCLI=<mitcad-cli> -DSCRIPTS=<tests> -DWORK=<folder> -P named-faces-test.cmake

foreach(var CLI SCRIPTS WORK)
  if(NOT DEFINED ${var})
    message(FATAL_ERROR "named-faces-test.cmake needs -D${var}=...")
  endif()
endforeach()

function(cli)
  execute_process(COMMAND "${CLI}" ${ARGN} WORKING_DIRECTORY "${WORK}"
                  RESULT_VARIABLE got OUTPUT_VARIABLE out ERROR_VARIABLE err)
  if(NOT got EQUAL 0)
    message(FATAL_ERROR "mitcad-cli ${ARGN}: ${got}:\n${out}${err}")
  endif()
  set(out "${out}" PARENT_SCOPE)
endfunction()

# The named faces of the JSON report `out` as `name status faces` in a list.
function(expect_names what)
  string(JSON count LENGTH "${out}" named_faces)
  math(EXPR last "${count} - 1")
  set(got "")
  foreach(i RANGE ${last})
    string(JSON name GET "${out}" named_faces ${i} name)
    string(JSON status GET "${out}" named_faces ${i} status)
    string(JSON faces GET "${out}" named_faces ${i} faces)
    list(APPEND got "${name} ${status} ${faces}")
  endforeach()
  if(NOT got STREQUAL "${ARGN}")
    message(FATAL_ERROR "${what}: ${got}, not ${ARGN}")
  endif()
endfunction()

# The faces of `file` named `name` in STEP: `count`.
function(expect_step file name count)
  file(READ "${WORK}/${file}" text)
  string(REGEX MATCHALL "ADVANCED_FACE\\('${name}'" found "${text}")
  list(LENGTH found got)
  if(NOT got EQUAL count)
    message(FATAL_ERROR "${file}: ${got} faces named '${name}', not ${count}")
  endif()
endfunction()

file(REMOVE_RECURSE "${WORK}")
file(MAKE_DIRECTORY "${WORK}")

cli(run "${SCRIPTS}/block_fillet_chamfer.json" --save block.mitcad)
cli(info block.mitcad --names)
if(NOT out MATCHES "Faces of F2\\.b0: (\\[[^\n]*\\])")
  message(FATAL_ERROR "no faces in:\n${out}")
endif()
set(faces "${CMAKE_MATCH_1}")
string(JSON count LENGTH "${faces}")
math(EXPR last "${count} - 1")
set(walls "")
foreach(i RANGE 1 ${last})
  string(JSON face GET "${faces}" ${i} names 0)
  list(APPEND walls "\"${face}\"")
endforeach()
string(JSON inlet GET "${faces}" 0 names 0)
string(REPLACE ";" ", " walls "${walls}")
file(WRITE "${WORK}/name.json" "[
  {\"cmd\": \"name_faces\", \"uid\": \"F2.b0\", \"faces\": [\"${inlet}\"], \"name\": \"inlet\"},
  {\"cmd\": \"name_faces\", \"uid\": \"F2.b0\", \"faces\": [${walls}], \"name\": \"wall\"},
  {\"cmd\": \"export\", \"path\": \"named.step\", \"bodies\": [\"F2.b0\"]}]")
cli(run name.json --open block.mitcad --save named.mitcad --json)
expect_names("the named block" "inlet ok 1" "wall ok ${last}")
expect_step(named.step inlet 1)
expect_step(named.step wall ${last})
expect_step(named.step "" 0)

# The file of 0.81: the list alone.
file(READ "${WORK}/named.mitcad" design)
string(JSON design REMOVE "${design}" selection_sets)
file(WRITE "${WORK}/old.mitcad" "${design}")
file(WRITE "${WORK}/export.json" "[{\"cmd\": \"export\", \"path\": \"old.step\", \"bodies\": [\"F2.b0\"]}]")
cli(run export.json --open old.mitcad --json)
expect_names("the 0.81 file" "inlet ok 1" "wall ok ${last}")
expect_step(old.step wall ${last})

# Back from STEP.
file(WRITE "${WORK}/import.json" "[{\"cmd\": \"import_file\", \"path\": \"named.step\"}]")
cli(run import.json --json)
expect_names("the imported file" "inlet ok 1" "wall ok ${last}")
