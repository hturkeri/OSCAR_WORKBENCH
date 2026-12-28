# SPDX-License-Identifier: MIT
# The panel side of the lugs bridged in GitHub mitcad/Mitcad#1321
# (mitcad#3822), on a command state: Blend Surface's sides each one body's
# edges (the field to correct named, two bodies' edges selected before the
# command split a side each in pick order), and Surface Loft's end
# conditions at a chain of edges (Free, Tangent, Smooth and Perpendicular to
# Face, the face beside the edges, no point conditions; a point's Point Tangent set back to Free).
target_sources(test_app PRIVATE tests/blend_sides.cpp commands/BlendSides.cpp commands/BlendSides.hpp
               commands/LoftEnds.cpp commands/LoftEnds.hpp framework/Command.cpp framework/Command.hpp)
