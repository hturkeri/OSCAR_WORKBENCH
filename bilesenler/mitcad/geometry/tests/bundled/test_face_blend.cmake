# SPDX-License-Identifier: MIT
# Face Blend: a ball rolled between two faces or chains of faces.
target_sources(test_geometry_surfaces PRIVATE tests/test_face_blend.cpp)
add_test(NAME geometry.face_blend COMMAND test_geometry_surfaces face_blend)
