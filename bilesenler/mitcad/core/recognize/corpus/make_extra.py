#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Further synthetic parts for mitcad-recognize, beside make_corpus.py:
rows on a pushed base, a flow volume whose holes are jets, drillings that
meet in one lump. Same files as the corpus (<case>.step, <case>.json), so
run_corpus.py --corpus <out> grades them.

    python make_extra.py --out /home/user/corpus_r3 [--only <case>]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_corpus as mc  # noqa: E402

cq, V = mc.cq, mc.V
CASES = {}


def case(cls):
    def deco(fn):
        CASES[fn.__name__] = (cls, fn)
        return fn
    return deco


@case("F")
def plate_hole_rows():
    """A plate with a row of five holes and a grid of three by two."""
    s = cq.Solid.makeBox(90, 50, 6, V(20, 30, -3))
    tools = [mc.cyl((30 + 12 * i, 40, -4), (0, 0, 1), 5.0, 8) for i in range(5)]
    tools += [mc.cyl((40 + 10 * i, 58 + 8 * j, -4), (0, 0, 1), 3.0, 8)
              for i in range(3) for j in range(2)]
    s = mc.cut(s, tools)
    return dict(bodies=[("Plate", s)],
                params=dict(size=[90, 50, 6], row_n=5, row_d=5.0, row_pitch=12,
                            grid_n=6, grid_d=3.0, grid_pitch=[10, 8]),
                expect="extrude of a rectangle + hole D=5 with a linear "
                       "pattern of 5 at pitch 12 + hole D=3 with a grid 3 x 2 "
                       "at pitches 10 and 8")


@case("F")
def bracket_hole_rows():
    """An angle bracket pushed along Z: three holes in a row along the
    push in one leg, four in a row across it in the other."""
    pts = [(0, 0), (60, 0), (60, 5), (5, 5), (5, 40), (0, 40)]
    s = cq.Workplane("XY").polyline(pts).close().extrude(40).val()
    s = s.translate(V(10, 80, -20))
    tools = [mc.cyl((9, 100, -12 + 12 * i), (1, 0, 0), 4.0, 7) for i in range(3)]
    tools += [mc.cyl((24 + 11 * i, 79, 0), (0, 1, 0), 5.0, 7) for i in range(4)]
    s = mc.cut(s, tools)
    return dict(bodies=[("Bracket", s)],
                params=dict(legs=[60, 40], thickness=5, width=40,
                            row_a_n=3, row_a_d=4.0, row_a_pitch=12,
                            row_b_n=4, row_b_d=5.0, row_b_pitch=11),
                expect="extrude of an L + hole D=4 with a linear pattern of 3 "
                       "at pitch 12 along the push + hole D=5 with a linear "
                       "pattern of 4 at pitch 11 across it")


@case("M")
def flow_volume_jets():
    """The fluid of a can: the gas path inside the liner, the plenum
    round it, and the liner's holes as round columns of fluid between."""
    gas = mc.rev([(0, 0), (100, 0), (100, 40), (0, 40)])
    plenum = mc.tube(-10, 100, 42, 55)
    jets = mc.polar(mc.cyl((30, 39, 0), (0, 1, 0), 6.0, 4), 8)
    jets += mc.polar(mc.cyl((60, 39, 0), (0, 1, 0), 2.5, 4), 24, a0=7.5)
    s = mc.fuse(gas, [plenum] + jets)
    return dict(bodies=[("Fluid", s)],
                params=dict(gas_r=40, plenum_r=[42, 55], wall=2,
                            jet_n=8, jet_d=6.0, jet_x=30,
                            cooling_n=24, cooling_d=2.5, cooling_x=60),
                expect="flow volume: revolve (gas path and plenum, two "
                       "regions) + 8 jets D=6 at X=30 and 24 jets D=2.5 at "
                       "X=60 that join the two regions through the liner's "
                       "wall; rows named Jet, not Pin")


@case("K")
def cross_drilled_block():
    """A turned body with a blind drilling beside the axis that a radial
    drilling meets: one lump of two cylinders."""
    s = mc.rev([(0, 0), (60, 0), (60, 20), (0, 20)])
    tools = [mc.cyl((0, 10, 0), (1, 0, 0), 5.0, 40, back=1),
             mc.cyl((30, 10, 0), (0, 1, 0), 4.0, 11)]
    s = mc.cut(s, tools)
    return dict(bodies=[("Block", s)],
                params=dict(r=20, length=60, drill_d=5.0, drill_depth=40,
                            drill_r=10, cross_d=4.0, cross_x=30),
                expect="revolve + blind hole D=5 along the axis at R=10, "
                       "40 deep + radial hole D=4 at X=30 that meets it: two "
                       "hole features for one lump")


@case("K")
def cross_drilled_gallery():
    """A blind drilling with a drill point beside the axis, met by a
    radial and by an inclined drilling: one lump of three bores."""
    from math import cos, sin, radians, tan
    s = mc.rev([(0, 0), (60, 0), (60, 25), (0, 25)])
    tip = 3.0 / tan(radians(59))
    drill = mc.rev([(0, 0), (35, 0), (35 + tip, 0), (35, 3), (0, 3)][0:1]
                   + [(35 + tip, 0), (35, 3), (-1, 3), (-1, 0)]).translate(V(0, 12, 0))
    a = radians(50)
    tools = [drill,
             mc.cyl((20, 12, 0), (0, 1, 0), 3.0, 14),
             mc.cyl((30, 12, 0), (cos(a), sin(a), 0), 4.0, 22, back=1.0)]
    s = mc.cut(s, tools)
    return dict(bodies=[("Block", s)],
                params=dict(r=25, length=60, drill_d=6.0, drill_depth=35,
                            drill_r=12, tip_angle=118, radial_d=3.0,
                            radial_x=20, inclined_d=4.0, inclined_deg=50),
                expect="revolve + blind hole D=6 with a 118 deg point at R=12 "
                       "+ radial hole D=3 + hole D=4 at 50 deg to the axis, "
                       "all three meeting: three hole features for one lump")


@case("K")
def cross_drilled_tee():
    """Three drillings that meet in the middle of a block pushed along Z."""
    s = cq.Solid.makeBox(40, 30, 30, V(0, 0, 0))
    tools = [mc.cyl((-1, 15, 15), (1, 0, 0), 6.0, 42),
             mc.cyl((20, -1, 15), (0, 1, 0), 4.0, 16)]
    s = mc.cut(s, tools)
    return dict(bodies=[("Manifold", s)],
                params=dict(size=[40, 30, 30], main_d=6.0, branch_d=4.0),
                expect="extrude of a rectangle + through hole D=6 along X + "
                       "hole D=4 along Y that meets it")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="/home/user/corpus_r3")
    ap.add_argument("--only", action="append")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for name, (cls, fn) in sorted(CASES.items()):
        if a.only and name not in a.only:
            continue
        d = fn()
        bodies = d["bodies"]
        mc.write_step(os.path.join(a.out, name + ".step"), name, bodies, [])
        vols = [(n, s.Volume(), len(s.Faces())) for n, s in bodies]
        truth = {"case": name, "class": cls, "class_name": mc.CLASSES[cls], "units": "mm",
                 "axis": d.get("axis", {"origin": [0, 0, 0], "dir": [1, 0, 0]}),
                 "bodies": [{"name": n, "volume_mm3": v, "faces": f} for n, v, f in vols],
                 "volume_total_mm3": sum(v for _, v, _ in vols),
                 "params": d["params"], "expect": d["expect"]}
        with open(os.path.join(a.out, name + ".json"), "w") as fh:
            json.dump(truth, fh, indent=1)
        print(name, "%.3f mm3" % truth["volume_total_mm3"], [f for _, _, f in vols])


if __name__ == "__main__":
    main()
