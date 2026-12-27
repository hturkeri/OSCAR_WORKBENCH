#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Synthetic STEP test parts for mitcad-recognize: combustor features.

Each case is a small B-rep part (CadQuery / OpenCASCADE) written as
<case>.step with its ground truth <case>.json. See README.md.

    python make_corpus.py --out /home/user/corpus [--only <case>] [--jobs 4]
"""
import argparse
import json
import math
import os
import re
import sys
import time
from math import cos, sin, tan, radians, degrees, hypot, sqrt, pi

import cadquery as cq

V = cq.Vector
W = cq.Workplane
O = V(0, 0, 0)
XA = V(1, 0, 0)
CASES = {}

CLASSES = {
    "A": "liner holes", "B": "film cooling", "C": "dome", "D": "swirlers",
    "E": "bosses and fittings", "F": "flanges and mounts",
    "G": "seals and grooves", "H": "casing and diffuser",
    "I": "edge treatments", "J": "thin sheet, welds, ribs", "K": "fuel side",
    "L": "periodic sectors and copies", "M": "further combustor features",
    "Z": "assemblies",
}


def case(cls):
    """Register a case function under its feature class letter."""
    def deco(fn):
        CASES[fn.__name__] = (cls, fn)
        return fn
    return deco


class Skip(Exception):
    """The kernel could not make the shape; the case is listed as skipped."""


# ---------------------------------------------------------------- helpers

def solid(s):
    """The one solid of a boolean's result."""
    ss = s.Solids()
    if len(ss) != 1:
        raise Skip("boolean gave %d solids" % len(ss))
    return ss[0]


def prof(pts, fil=None):
    """Face in the meridian plane (XY) from (x, r) points.
    fil: {point index: radius} rounds corners with tangent arcs."""
    w = cq.Wire.makePolygon([V(x, r, 0) for x, r in pts], close=True)
    f = cq.Face.makeFromWires(w)
    by_r = {}
    for i, r in (fil or {}).items():
        by_r.setdefault(r, []).append(i)
    for r, idx in sorted(by_r.items()):
        vs = [v for v in f.Vertices()
              if any(abs(v.X - pts[i][0]) < 1e-7 and abs(v.Y - pts[i][1]) < 1e-7
                     for i in idx)]
        f = f.fillet2D(r, vs)
    return f


def rev(pts, fil=None, angle=360.0, start=0.0):
    """Turn a meridian outline (points or a face) about the X axis."""
    f = prof(pts, fil) if isinstance(pts, list) else pts
    s = cq.Solid.revolve(f.outerWire(), f.innerWires(), angle, O, XA)
    return rotx(s, start) if start else s


def tube(x0, x1, ri, ro, **kw):
    return rev([(x0, ri), (x1, ri), (x1, ro), (x0, ro)], **kw)


def rotx(s, deg):
    return s.rotate(O, XA, deg)


def polar(s, n=None, a0=0.0, angles=None):
    """Copies of s round the X axis."""
    if angles is None:
        angles = [a0 + 360.0 * i / n for i in range(n)]
    return [rotx(s, a) if a else s for a in angles]


def cut(base, tools):
    tools = tools if isinstance(tools, (list, tuple)) else [tools]
    return solid(base.cut(*tools)) if tools else base


def fuse(base, parts, clean=True):
    parts = parts if isinstance(parts, (list, tuple)) else [parts]
    s = base.fuse(*parts)
    return solid(s.clean() if clean else s)


def common(a, b):
    return solid(a.intersect(b))


def cyl(p, d, dia, length, back=0.0):
    """Cylinder from p along d; back extends it behind p."""
    d = V(*d).normalized()
    return cq.Solid.makeCylinder(dia / 2.0, length + back, V(*p) - d * back, d)


def hole_dir(tilt=90.0, tang=0.0):
    """Axis of a hole at angle 0 (wall along X, outward +Y): tilt is the
    angle to the wall in the meridian plane, tang swings it about the
    radial line towards +Z."""
    a, b = radians(tilt), radians(tang)
    return V(cos(a) * cos(b), sin(a), cos(a) * sin(b))


def hole_tools(x, r, dia, n=None, a0=0.0, tilt=90.0, tang=0.0, half=None,
               angles=None):
    """Round cutters through the wall point (x, r), patterned round X."""
    d = hole_dir(tilt, tang)
    half = half or (3.0 + dia) / max(abs(d.y), 0.2)
    return polar(cyl((x, r, 0), d, dia, 2 * half, 0).translate(d * -half),
                 n, a0, angles)


def radial_prism(sketch, r0, r1):
    """Extrude an XY sketch (u along X, v tangential) along the radial
    line at angle 0, from radius r0 to r1."""
    f = sketch if isinstance(sketch, cq.Face) else face_of(sketch)
    s = cq.Solid.extrudeLinear(f.outerWire(), f.innerWires(), V(0, 0, r1 - r0))
    return s.translate(V(0, 0, r0)).rotate(O, XA, -90)


def axial_prism(sketch, x0, x1):
    """Extrude an XY sketch along the X axis: sketch (u, v) -> (Y=v, Z=-u)."""
    f = sketch if isinstance(sketch, cq.Face) else face_of(sketch)
    s = cq.Solid.extrudeLinear(f.outerWire(), f.innerWires(), V(0, 0, x1 - x0))
    return s.rotate(O, V(0, 1, 0), 90).translate(V(x0, 0, 0))


def face_of(wp):
    """Face of the pending closed wires of a workplane."""
    ws = [w for w in wp.ctx.pendingWires] or [o for o in wp.vals()
                                             if isinstance(o, cq.Wire)]
    ws = sorted(ws, key=lambda w: -cq.Face.makeFromWires(w).Area())
    return cq.Face.makeFromWires(ws[0], ws[1:])


def rad(p):
    return hypot(p.y, p.z)


def dist_axis(p, a0, d):
    v = p - V(*a0)
    d = V(*d).normalized()
    return (v - d * v.dot(d)).Length


def edges_where(s, pred, n=9):
    """Edges all of whose sample points satisfy pred."""
    out = []
    for e in s.Edges():
        if all(pred(e.positionAt(i / (n - 1.0))) for i in range(n)):
            out.append(e)
    return out


def fillet(s, r, edges):
    if not edges:
        raise Skip("no edge found to round")
    try:
        out = s.fillet(r, edges)
    except Exception as ex:  # kernel failure
        raise Skip("fillet failed: %s" % str(ex)[:60])
    return solid(out)


def chamfer(s, d, edges):
    if not edges:
        raise Skip("no edge found to chamfer")
    try:
        out = s.chamfer(d, None, edges)
    except Exception as ex:
        raise Skip("chamfer failed: %s" % str(ex)[:60])
    return solid(out)


def naca(chord, thick, camber=0.0, pos=0.4, n=20):
    """NACA 4-digit section as a face in XY: chord on X from 0, blunt
    trailing edge. thick and camber are fractions of the chord."""
    up, lo = [], []
    for i in range(n + 1):
        x = 0.5 * (1 - cos(pi * i / n))
        yt = 5 * thick * (0.2969 * sqrt(x) - 0.1260 * x - 0.3516 * x ** 2
                          + 0.2843 * x ** 3 - 0.1015 * x ** 4)
        if camber and x < pos:
            yc = camber / pos ** 2 * (2 * pos * x - x * x)
        elif camber:
            yc = camber / (1 - pos) ** 2 * (1 - 2 * pos + 2 * pos * x - x * x)
        else:
            yc = 0.0
        up.append(V(x * chord, (yc + yt) * chord, 0))
        lo.append(V(x * chord, (yc - yt) * chord, 0))
    pts = up[::-1] + lo[1:]
    sp = cq.Edge.makeSpline(pts)
    te = cq.Edge.makeLine(pts[-1], pts[0])
    return cq.Face.makeFromWires(cq.Wire.assembleEdges([sp, te]))


def bent_path(pts, r):
    """Wire through 3D points with every corner rounded by radius r."""
    pts = [V(*p) for p in pts]
    edges, cur = [], pts[0]
    for i in range(1, len(pts) - 1):
        a = (pts[i] - pts[i - 1]).normalized()
        b = (pts[i + 1] - pts[i]).normalized()
        phi = math.acos(max(-1.0, min(1.0, a.dot(b))))
        d = r * tan(phi / 2)
        p1, p2 = pts[i] - a * d, pts[i] + b * d
        bis = (b - a).normalized()
        mid = pts[i] + bis * (r / cos(phi / 2) - r)
        edges.append(cq.Edge.makeLine(cur, p1))
        edges.append(cq.Edge.makeThreePointArc(p1, mid, p2))
        cur = p2
    edges.append(cq.Edge.makeLine(cur, pts[-1]))
    return cq.Wire.assembleEdges(edges)


def pipe(path, do, di=0.0):
    """Round tube swept along a wire."""
    p0 = path.positionAt(0)
    t0 = path.tangentAt(0)
    pl = cq.Plane(origin=p0, normal=t0)
    outer = W(pl).circle(do / 2.0).val()
    inner = [W(pl).circle(di / 2.0).val()] if di else []
    return solid(cq.Solid.sweep(outer, inner, path, True, True))


def reaxis(bodies, origin, direction):
    """Move bodies made about X onto another axis."""
    d = V(*direction).normalized()
    ax = XA.cross(d)
    out = []
    for name, s in bodies:
        if ax.Length > 1e-12:
            s = s.rotate(O, ax, degrees(math.acos(XA.dot(d))))
        out.append((name, s.translate(V(*origin))))
    return out, {"origin": list(origin), "dir": [round(c, 9) for c in d.toTuple()]}


def liner(x0=0.0, x1=60.0, ri=60.0, t=1.5):
    return tube(x0, x1, ri, ri + t)


def boss_on(base, p, d, do, h, inner, back=30.0):
    """Join a round boss (axis from wall point p along d, height h above
    p) to base. inner: solid of everything inside the wall's mid surface,
    so that the boss ends within the wall."""
    b = cyl(p, d, do, h, back)
    return fuse(base, solid(b.cut(inner)))


def under(pts):
    """Solid of revolution below a meridian polyline (down to the axis)."""
    return rev([(pts[0][0], 0)] + list(pts) + [(pts[-1][0], 0)])


def radial_vanes(n, r0, r1, x0, x1, thick, angle):
    """Flat vanes extruded along X. The vane's mid line starts on R=r0 at
    the given angle to the radial line there and runs out to R=r1; the
    ends are cut to the ring r0..r1. One vane at angle 0 plus copies."""
    b = radians(angle)
    run = -r0 * cos(b) + sqrt(r1 ** 2 - (r0 * sin(b)) ** 2)
    ext = 2 * thick
    v = cq.Solid.makeBox(x1 - x0, run + 2 * ext, thick, V(x0, -ext, -thick / 2))
    v = v.rotate(O, XA, angle).translate(V(0, r0, 0))
    v = common(v, tube(x0 - 1, x1 + 1, r0, r1))
    return polar(v, n)


def thicken(pts, t):
    """Closed outline of a wall: the polyline pts and its copy moved t to
    the left of the direction of travel (mitred corners)."""
    off = []
    n = len(pts)
    for i in range(n):
        a = pts[max(i - 1, 0)]
        b = pts[i]
        c = pts[min(i + 1, n - 1)]
        d1 = V(b[0] - a[0], b[1] - a[1], 0) if i > 0 else V(c[0] - b[0], c[1] - b[1], 0)
        d2 = V(c[0] - b[0], c[1] - b[1], 0) if i < n - 1 else d1
        n1 = V(-d1.y, d1.x, 0).normalized()
        n2 = V(-d2.y, d2.x, 0).normalized()
        m = (n1 + n2).normalized()
        k = t / m.dot(n1)
        off.append((b[0] + m.x * k, b[1] + m.y * k))
    return list(pts) + off[::-1]


def add_boss(s, x, rm, ro, ang, do, h, dh, fr, inner):
    """Round boss about a radial axis at station x and angle ang (deg) on
    a cylindrical wall (mid radius rm, outer ro): joined, foot rounded by
    fr (0: sharp), hole dh (0: none)."""
    ca, sa = cos(radians(ang)), sin(radians(ang))
    p, d = (x, rm * ca, rm * sa), (0, ca, sa)
    s = boss_on(s, p, d, do, h, inner)
    if fr:
        s = fillet(s, fr, edges_where(
            s, lambda q: abs(dist_axis(q, p, d) - do / 2) < 0.02
            and abs(rad(q) - ro) < 0.02))
    if dh:
        s = cut(s, cyl(p, d, dh, h + 10, 10))
    return s


# ------------------------------------------------------- A. liner holes

RI, T = 60.0, 1.5
RM = RI + T / 2


@case("A")
def holes_radial_row():
    s = cut(liner(), hole_tools(30, RM, 3.0, 24))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, length=60, n=24, d=3.0, x=30),
                expect="revolve (tube) + 1 radial round hole D=3 at X=30, "
                       "circular pattern N=24")


@case("A")
def holes_radial_row_axis_z():
    s = cut(liner(), hole_tools(30, RM, 3.0, 24))
    bodies, axis = reaxis([("Liner", s)], (0, 0, 0), (0, 0, 1))
    return dict(bodies=bodies, axis=axis,
                params=dict(ri=RI, wall=T, length=60, n=24, d=3.0, station=30),
                expect="as holes_radial_row, engine axis found as Z")


@case("A")
def holes_radial_row_axis_skew():
    s = cut(liner(), hole_tools(30, RM, 3.0, 24))
    bodies, axis = reaxis([("Liner", s)], (25, -40, 10), (2, 1, 2))
    return dict(bodies=bodies, axis=axis,
                params=dict(ri=RI, wall=T, length=60, n=24, d=3.0, station=30),
                expect="as holes_radial_row, engine axis skew: through "
                       "(25,-40,10) along (2,1,2)/3")


@case("A")
def holes_inclined_30():
    s = cut(liner(), hole_tools(30, RM, 1.2, 36, tilt=30))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, n=36, d=1.2, x=30, r_axis_point=RM,
                            tilt_from_wall_deg=30, tangential_deg=0),
                expect="revolve + round hole D=1.2 whose axis lies in the "
                       "meridian plane at 30 deg to the wall, pattern N=36")


@case("A")
def holes_inclined_20():
    s = cut(liner(), hole_tools(30, RM, 1.0, 30, tilt=20))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, n=30, d=1.0, x=30, r_axis_point=RM,
                            tilt_from_wall_deg=20, tangential_deg=0),
                expect="revolve + round hole D=1.0 inclined 20 deg to the "
                       "wall, pattern N=30")


@case("A")
def holes_compound_30_45():
    s = cut(liner(), hole_tools(30, RM, 1.2, 36, tilt=30, tang=45))
    d = hole_dir(30, 45)
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, n=36, d=1.2, x=30, r_axis_point=RM,
                            tilt_from_wall_deg=30, tangential_deg=45,
                            axis_dir_at_angle0=[round(c, 9) for c in d.toTuple()]),
                expect="revolve + round hole D=1.2 with compound angle "
                       "(30 deg to the wall, swung 45 deg tangentially), "
                       "pattern N=36")


@case("A")
def effusion_staggered():
    tools = []
    for i in range(8):
        tools += hole_tools(10 + 5.5 * i, RM, 1.0, 36, a0=5.0 * (i % 2), tilt=30)
    s = cut(liner(), tools)
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, rows=8, n_per_row=36, d=1.0,
                            x_first=10, x_pitch=5.5, tilt_from_wall_deg=30,
                            stagger_deg=5.0, holes=288),
                expect="revolve + 8 rows of inclined holes (30 deg) D=1.0, "
                       "N=36 each, odd rows turned half a pitch (5 deg): "
                       "2 linear patterns of 4 rows, or 8 rows")


@case("A")
def effusion_compound_staggered():
    tools = []
    for i in range(6):
        tools += hole_tools(12 + 7.0 * i, RM, 0.8, 30, a0=6.0 * (i % 2),
                            tilt=25, tang=30)
    s = cut(liner(), tools)
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, rows=6, n_per_row=30, d=0.8,
                            x_first=12, x_pitch=7.0, tilt_from_wall_deg=25,
                            tangential_deg=30, stagger_deg=6.0, holes=180),
                expect="revolve + 6 staggered rows of compound-angle holes "
                       "D=0.8, N=30 each")


@case("A")
def holes_conical_wall():
    # wall from (0, 50) to (50, 70): half angle atan(20/50)
    g = math.atan2(20, 50)
    nx, nr = -sin(g) * T, cos(g) * T
    s = rev([(0, 50), (50, 70), (50 + nx, 70 + nr), (nx, 50 + nr)])
    xm, rm = 25 + nx / 2, 60 + nr / 2
    s = cut(s, hole_tools(xm, rm, 2.5, 20, tilt=90 + degrees(g)))
    return dict(bodies=[("Liner", s)],
                params=dict(r_small=50, r_large=70, length=50, wall=T,
                            half_angle_deg=degrees(g), n=20, d=2.5,
                            hole_mid_point=[xm, rm]),
                expect="revolve (cone) + round hole D=2.5 normal to the "
                       "conical wall, pattern N=20")


@case("A")
def holes_plunged():
    n, d, lip, h = 8, 10.0, 1.0, 4.0
    rc = d / 2 + lip
    top = sqrt(RM ** 2 - rc ** 2)
    collar = cyl((30, RI - h, 0), (0, 1, 0), 2 * rc, top - (RI - h))
    s = fuse(liner(), polar(collar, n))
    s = cut(s, hole_tools(30, RM, d, n, half=12))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, n=n, d=d, x=30, lip_thickness=lip,
                            lip_height_inward=h),
                expect="revolve + plunged hole: collar D=12 turned about the "
                       "radial hole axis reaching 4 mm inward, joined, with "
                       "through hole D=10; pattern N=8")


def _slot_case(sk, n, params, expect, x1=60.0):
    tool = radial_prism(sk, RI - 3, RI + T + 3)
    return dict(bodies=[("Liner", cut(liner(x1=x1), polar(tool, n)))],
                params=dict(ri=RI, wall=T, n=n, **params), expect=expect)


@case("A")
def slots_racetrack_axial():
    return _slot_case(W("XY").center(30, 0).slot2D(12, 4, 0), 12,
                      dict(x=30, length=12, width=4, long_axis="axial"),
                      "revolve + obround slot 12 x 4 (long axis along X) cut "
                      "radially, pattern N=12")


@case("A")
def slots_racetrack_circumferential():
    return _slot_case(W("XY").center(30, 0).slot2D(10, 3, 90), 10,
                      dict(x=30, length=10, width=3, long_axis="tangential"),
                      "revolve + obround slot 10 x 3 (long axis tangential) "
                      "cut radially, pattern N=10")


@case("A")
def slots_rect_rounded():
    sk = W("XY").center(30, 0).rect(14, 6).extrude(1).edges("|Z").fillet(1.0) \
        .faces("<Z").wires().val()
    return _slot_case(cq.Face.makeFromWires(sk), 10,
                      dict(x=30, length=14, width=6, corner_r=1.0),
                      "revolve + rectangular slot 14 x 6 with corner radii "
                      "R=1 cut radially, pattern N=10")


@case("A")
def holes_d_shaped():
    a, b = 2.5, sqrt(16 - 6.25)
    sk = W("XY").moveTo(30 + a, -b).threePointArc((30 - 4, 0), (30 + a, b)).close()
    return _slot_case(sk, 8, dict(x=30, d=8.0, flat_offset=a),
                      "revolve + D-shaped hole (circle D=8 with a flat 2.5 "
                      "from the centre) cut radially, pattern N=8")


@case("A")
def holes_elliptical():
    sk = W("XY").center(30, 0).ellipse(4.0, 2.0)
    return _slot_case(sk, 12, dict(x=30, major=8.0, minor=4.0),
                      "revolve + elliptical hole 8 x 4 (major axis along X) "
                      "cut radially, pattern N=12")


@case("A")
def holes_counterbored():
    t, n = 3.0, 12
    ro = RI + t
    s = cut(liner(t=t), hole_tools(30, RI + t / 2, 3.0, n))
    cb = cyl((30, ro - 1.2, 0), (0, 1, 0), 6.0, 6)
    s = cut(s, polar(cb, n))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=t, n=n, d=3.0, x=30, cbore_d=6.0,
                            cbore_depth_at_axis=1.2),
                expect="revolve + radial hole D=3 with counterbore D=6 "
                       "(flat floor 1.2 below the outer wall), pattern N=12")


@case("A")
def holes_countersunk():
    t, n = 3.0, 12
    ro = RI + t
    s = cut(liner(t=t), hole_tools(30, RI + t / 2, 3.0, n))
    cs = cq.Solid.makeCone(1.5, 4.5, 3.0, V(30, ro - 1.6, 0), V(0, 1, 0))
    s = cut(s, polar(cs, n))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=t, n=n, d=3.0, x=30,
                            csk_included_angle_deg=90,
                            csk_d_at_outer_wall_axis=6.2),
                expect="revolve + radial hole D=3 with 90 deg countersink "
                       "from outside, pattern N=12")


@case("A")
def slot_single_large():
    sk = W("XY").center(30, 0).slot2D(30, 12, 0)
    return _slot_case(sk, 1, dict(x=30, length=30, width=12),
                      "revolve + ONE obround slot 30 x 12, no pattern")


@case("A")
def holes_unequal_spacing():
    ang = [0, 25, 70, 110, 180, 200, 275, 330]
    s = cut(liner(), hole_tools(30, RM, 4.0, angles=ang))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, d=4.0, x=30, angles_deg=ang),
                expect="revolve + 8 equal radial holes D=4 at unequal "
                       "angles: one hole feature with a list of angles, not "
                       "an even pattern")


@case("A")
def holes_two_rows_same_station():
    s = cut(liner(), hole_tools(30, RM, 6.0, 12) +
            hole_tools(30, RM, 2.5, 12, a0=15))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, x=30,
                            row1=dict(n=12, d=6.0, a0_deg=0),
                            row2=dict(n=12, d=2.5, a0_deg=15)),
                expect="revolve + two hole rows at X=30: D=6 N=12 and "
                       "D=2.5 N=12 turned half a pitch")


# ------------------------------------------------------ B. film cooling

@case("B")
def louvre_splash_ring():
    pts = [(0, 60), (40, 60), (40, 61.5), (28, 61.5), (28, 65), (70, 65),
           (70, 66.5), (26, 66.5), (26, 61.5), (0, 61.5)]
    s = rev(pts)
    feed = cyl((24, 63.25, 0), (1, 0, 0), 2.0, 6)
    s = cut(s, polar(feed, 40))
    return dict(bodies=[("Liner", s)],
                params=dict(r_up=60, r_down=65, wall=1.5, lip_x=[28, 40],
                            slot_height=3.5, web_x=[26, 28], feed_n=40,
                            feed_d=2.0, feed_r=63.25, feed_axis="axial"),
                expect="revolve (stepped wall with lip) + axial feed hole "
                       "D=2 at R=63.25 through the web, pattern N=40")


@case("B")
def stacked_ring_liner():
    # Three rings, each overlapping the next with a film slot between.
    t, gap, ln, lap = 1.2, 2.5, 26.0, 8.0
    lo, hi = [], []
    for i in range(3):
        r = 60 + i * (t + gap)
        x = i * ln
        # inner edge of ring i runs to x+ln+lap (the lip)
        lo += [(x, r), (x + ln + (lap if i < 2 else 0), r)]
        if i < 2:
            lo += [(x + ln + lap, r + t), (x + ln, r + t), (x + ln, r + t + gap)]
    for i in reversed(range(3)):
        r = 60 + i * (t + gap)
        x = i * ln
        hi += [(x + (ln if i == 2 else 0), r + t)] if i == 2 else []
        if i > 0:
            hi += [(x - t, r + t), (x - t, r - gap)]
        else:
            hi += [(0, r + t)]
    s = rev(lo + hi)
    tools = []
    for i in (1, 2):
        r = 60 + i * (t + gap) - gap / 2
        tools += polar(cyl((i * ln - t - 1, r, 0), (1, 0, 0), 1.6, t + 2), 48)
    s = cut(s, tools)
    return dict(bodies=[("Liner", s)],
                params=dict(rings=3, wall=t, slot_height=gap, ring_length=ln,
                            lip_overlap=lap, r_first=60, feed_n=48,
                            feed_d=1.6, feed_rows=2),
                expect="revolve (three stepped rings with two lips) + 2 "
                       "rows of axial feed holes D=1.6, N=48 each")


@case("B")
def cooling_skirt_castellated():
    pts = [(0, 60), (50, 60), (50, 61.2), (30, 61.2), (30, 65), (70, 65),
           (70, 66.2), (20, 66.2), (20, 61.2), (0, 61.2)]
    s = rev(pts)
    # axial slots machined through the band, 2.2 high, 3 wide
    sk = W("XY").center(0, 63.1).rect(3.0, 2.2)
    slot = axial_prism(sk, 19, 31)
    s = cut(s, polar(slot, 36))
    return dict(bodies=[("Liner", s)],
                params=dict(band_x=[20, 30], slot_n=36, slot_width=3.0,
                            slot_height=2.2, slot_r_mid=63.1, lip_x=[30, 50]),
                expect="revolve (wall, band and lip) + rectangular slot "
                       "3 x 2.2 cut along X through the band, pattern N=36")


# ---------------------------------------------------------------- C. dome

@case("C")
def dome_swirler_seats():
    n, rs = 8, 75.0
    s = tube(0, 3, 50, 100)
    s = fuse(s, polar(cyl((-6, rs, 0), (1, 0, 0), 36.0, 9), n))
    s = cut(s, polar(cyl((-8, rs, 0), (1, 0, 0), 30.0, 14), n))
    return dict(bodies=[("Dome", s)],
                params=dict(ri=50, ro=100, plate=3, n=n, seat_r=rs,
                            opening_d=30.0, collar_d=36.0, collar_height=6),
                expect="revolve (plate) + seat turned about an axis "
                       "parallel to X at R=75 (collar D=36, opening D=30), "
                       "pattern N=8")


@case("C")
def dome_canted():
    n, rs, cant = 8, 75.0, 12.0
    d = V(-cos(radians(cant)), sin(radians(cant)), 0)
    p = (1.5, rs, 0)
    s = tube(0, 3, 45, 105)
    inner = rev([(1.5, 0), (60, 0), (60, 200), (1.5, 200)])
    col = solid(cyl(p, d, 36.0, 8, 30).cut(inner))
    s = fuse(s, polar(col, n))
    s = cut(s, polar(cyl(p, d, 30.0, 40, 20), n))
    return dict(bodies=[("Dome", s)],
                params=dict(ri=45, ro=105, plate=3, n=n, seat_point=list(p),
                            cant_deg=cant, opening_d=30.0, collar_d=36.0,
                            seat_axis_at_angle0=[round(c, 9) for c in d.toTuple()]),
                expect="revolve (plate) + seat turned about an axis in the "
                       "meridian plane tilted 12 deg to X, pattern N=8")


@case("C")
def dome_cooling_pattern_of_patterns():
    n, rs, m, rc = 6, 75.0, 10, 19.0
    s = tube(0, 2.5, 50, 100)
    tools = [cyl((-2, rs, 0), (1, 0, 0), 30.0, 8)]
    for j in range(m):
        a = 2 * pi * j / m
        tools.append(cyl((-2, rs + rc * cos(a), rc * sin(a)), (1, 0, 0), 1.5, 8))
    alls = []
    for t in tools:
        alls += polar(t, n)
    s = cut(s, alls)
    return dict(bodies=[("Dome", s)],
                params=dict(ri=50, ro=100, plate=2.5, n=n, seat_r=rs,
                            opening_d=30.0, cooling_n_per_seat=m,
                            cooling_d=1.5, cooling_circle_r=rc),
                expect="revolve + opening D=30 at R=75 with 10 holes D=1.5 "
                       "on a circle R=19 about the seat axis (pattern about "
                       "the seat), all patterned N=6 about X")


@case("C")
def dome_torus_fillet():
    t, r = 1.5, 8.0
    pts = [(40, 55 - t), (0, 55 - t), (0, 100 + t), (40, 100 + t), (40, 100),
           (t, 100), (t, 55), (40, 55)]
    s = rev(pts, {1: r + t, 2: r + t, 5: r, 6: r})
    return dict(bodies=[("Dome", s)],
                params=dict(r_inner_liner=55, r_outer_liner=100, wall=t,
                            rounding_r_inside=r, rounding_r_outside=r + t,
                            length=40),
                expect="one revolve whose sketch has arcs R=8 / R=9.5 "
                       "(torus faces about X), or a sharp revolve + fillets")


def _deflector(rs=75.0, ri=52.0, ro=98.0, x0=0.0, rh=15.0, t=2.0, fl=5.0):
    """Sector plate with an opening and a flared lip about the injector
    axis (parallel to X at radius rs, angle 0)."""
    plate = tube(x0, x0 + t, ri, ro, angle=43.0, start=-21.5)
    lip = rev([(x0, rh), (x0 + 3, rh), (x0 + 9, rh + fl), (x0 + 9, rh + fl + 1.5),
               (x0 + t, rh + 1.5), (x0, rh + 1.5)])
    s = fuse(plate, lip.translate(V(0, rs, 0)))
    return cut(s, cyl((x0 - 2, rs, 0), (1, 0, 0), 2 * rh, t + 4))


@case("C")
def heat_shield_deflectors():
    n = 8
    one = _deflector()
    bodies = [("Deflector_%d" % (i + 1), b) for i, b in enumerate(polar(one, n))]
    return dict(bodies=bodies,
                params=dict(n=n, sector_deg=43.0, ri=52, ro=98, plate=2,
                            injector_r=75, opening_d=30, lip_end_d_inner=40,
                            lip_length=9, lip_wall=1.5),
                expect="8 equal bodies round X: each a sector of a turned "
                       "plate (43 deg) + flared lip turned about the "
                       "injector axis (parallel to X at R=75) + opening "
                       "D=30; made once and patterned")


@case("C")
def deflector_pin_fins():
    rs = 75.0
    s = _deflector(rs)
    studs = [(rs + a, b) for a in (-15, 15) for b in (-17, 17)]
    pins = []
    for i in range(-5, 6):
        for j in range(-6, 7):
            y, z = rs + 4.5 * i, 4.5 * j
            r, a = hypot(y, z), abs(degrees(math.atan2(z, y)))
            if not (54.5 < r < 95.5 and a < 19.5):
                continue
            if hypot(y - rs, z) < 19.5:
                continue
            if any(hypot(y - sy, z - sz) < 5.0 for sy, sz in studs):
                continue
            pins.append((y, z))
    parts = [cyl((1, y, z), (-1, 0, 0), 5.0, 11) for y, z in studs]
    parts += [cyl((1, y, z), (-1, 0, 0), 1.6, 3.5) for y, z in pins]
    s = fuse(s, parts)
    return dict(bodies=[("Deflector", s)],
                params=dict(sector_deg=43.0, ri=52, ro=98, plate=2,
                            injector_r=rs, opening_d=30, studs=4, stud_d=5.0,
                            stud_length=10, stud_yz=studs, pin_fins=len(pins),
                            pin_d=1.6, pin_height=2.5, pin_pitch=4.5,
                            pin_grid="square, parallel to X"),
                expect="sector of a turned plate + flared lip + opening; "
                       "on the back 4 studs D=5 L=10 and a square grid of "
                       "%d pin fins D=1.6 H=2.5 (extrudes along -X, linear "
                       "patterns)" % len(pins))


# ------------------------------------------------------------ D. swirlers

def _plates(x_gap0=2.0, x_gap1=10.0, ro=25.0, r_inj=6.0, r_exit=12.0, t=2.0):
    return [tube(x_gap0 - t, x_gap0, r_inj, ro),
            tube(x_gap1, x_gap1 + t, r_exit, ro)]


@case("D")
def swirler_radial_flat_vanes():
    n, ang, th = 12, 45.0, 1.5
    pl = _plates()
    s = fuse(pl[0], [pl[1]] + radial_vanes(n, 13, 24, 1, 11, th, ang))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, vane_angle_to_radial_deg=ang, thickness=th,
                            vane_r=[13, 24], passage_x=[2, 10], plate=2,
                            ro=25, r_injector=6, r_exit=12),
                expect="revolve (two plates) + flat vane extruded along X "
                       "(sketch: rectangle at 45 deg to the radial line, "
                       "kept to R13..24), pattern N=12")


@case("D")
def swirler_radial_flat_vanes_axis_z():
    r = swirler_radial_flat_vanes()
    bodies, axis = reaxis(r["bodies"], (0, 0, 20), (0, 0, 1))
    r.update(bodies=bodies, axis=axis,
             expect=r["expect"] + "; axis is Z through (0,0,20)")
    return r


@case("D")
def swirler_radial_curved_vanes():
    n, th, rc, c = 12, 1.2, 14.0, (20.0, 12.0)
    pl = _plates()
    ring = cq.Solid.makeCylinder(rc + th / 2, 10, V(1, c[0], c[1]), XA).cut(
        cq.Solid.makeCylinder(rc - th / 2, 12, V(0, c[0], c[1]), XA))
    pieces = ring.intersect(tube(0, 12, 13, 24)).Solids()
    # the camber circle crosses the ring twice: keep the piece on one side
    pieces = [p for p in pieces
              if c[0] * p.Center().z - c[1] * p.Center().y < 0]
    if len(pieces) != 1:
        raise Skip("curved vane: %d pieces" % len(pieces))
    s = fuse(pl[0], [pl[1]] + polar(pieces[0], n))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, thickness=th, camber_radius=rc,
                            camber_centre_yz_vane1=list(c), vane_r=[13, 24],
                            passage_x=[2, 10], plate=2, ro=25),
                expect="revolve (two plates) + vane extruded along X whose "
                       "section is a circular arc band (R 13.4 / 14.6 about "
                       "(Y20, Z12)) kept to R13..24, pattern N=12")


def _axial_shell(length=12.0):
    return [tube(0, length, 5, 8), tube(0, length, 20, 22)]


@case("D")
def swirler_axial_flat_vanes():
    n, ang, th = 10, 40.0, 1.0
    hub, shroud = _axial_shell()
    v = cq.Solid.makeBox(40, 16, th, V(-20, -8, -th / 2))
    v = v.rotate(O, V(0, 1, 0), ang).translate(V(6, 14, 0))
    v = common(v, tube(0, 12, 7.5, 20.5))
    s = fuse(hub, [shroud] + polar(v, n))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, vane_angle_to_axis_deg=ang, thickness=th,
                            hub_r=[5, 8], shroud_r=[20, 22], length=12),
                expect="revolve (hub and shroud) + flat vane: plate 1 mm "
                       "inclined 40 deg to X, extruded radially, kept "
                       "between hub and shroud, pattern N=10")


@case("D")
def swirler_axial_helical_vanes():
    n, twist, th = 10, 45.0, 1.0
    hub, shroud = _axial_shell()
    v = W("YZ").moveTo(14, 0).rect(13.4, th).twistExtrude(12, twist).val()
    s = fuse(hub, [shroud] + polar(v, n))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, thickness=th, twist_deg_over_length=twist,
                            length=12, hub_r=[5, 8], shroud_r=[20, 22],
                            helix_lead=12 * 360 / twist),
                expect="revolve (hub and shroud) + helically twisted vanes "
                       "(free-form helicoid faces): 10 equal lumps kept as "
                       "plain solids, or a twisted sweep, patterned N=10",
                note="free-form: the README says such vanes stay plain solids")


@case("D")
def swirler_aerofoil_vanes_extruded():
    n, chord, stag = 12, 12.0, 40.0
    pl = _plates()
    f = naca(chord, 0.14, 0.05).translate(V(-chord / 2, 0, 0))
    f = f.rotate(O, V(0, 0, 1), stag).translate(V(0, 19, 0))
    v = axial_prism(f, 1, 11)
    s = fuse(pl[0], [pl[1]] + polar(v, n))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, section="NACA 5414, blunt trailing edge",
                            chord=chord, chord_angle_to_tangent_deg=stag,
                            mid_chord_r=19, passage_x=[2, 10]),
                expect="revolve (two plates) + aerofoil vane: spline section "
                       "extruded along X, pattern N=12 (section carried as "
                       "a spline)")


def _twisted_vane(radii, staggers, chords, thick=0.12, camber=0.04):
    ws = []
    for r, sg, c in zip(radii, staggers, chords):
        f = naca(c, thick, camber).translate(V(-c / 2, 0, 0))
        f = f.rotate(O, V(0, 0, 1), sg).translate(V(0, 0, r)).rotate(O, XA, -90)
        ws.append(f.outerWire())
    return cq.Solid.makeLoft(ws)


@case("D")
def swirler_aerofoil_vanes_twisted():
    n = 10
    radii, stag, chords = [7.3, 14.0, 20.7], [20.0, 35.0, 50.0], [10, 11, 12]
    hub, shroud = _axial_shell()
    v = _twisted_vane(radii, stag, chords).translate(V(6, 0, 0))
    s = fuse(hub, [shroud] + polar(v, n))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, section="NACA 4412, blunt trailing edge",
                            section_radii=radii, stagger_deg=stag,
                            chords=chords, hub_r=[5, 8], shroud_r=[20, 22]),
                expect="revolve (hub and shroud) + lofted twisted aerofoil "
                       "vanes (free-form), N=10: plain solids or a loft",
                note="free-form")


@case("D")
def swirler_tangential_ports():
    n, d, off = 8, 3.0, 8.0
    s = tube(0, 14, 10, 18)
    s = cut(s, polar(cyl((7, 0, off), (0, 1, 0), d, 25), n))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, d=d, axis_offset_from_x=off, x=7,
                            ring_r=[10, 18], length=14),
                expect="revolve (ring) + round hole D=3 normal to X whose "
                       "axis passes 8 mm from X, pattern N=8")


@case("D")
def swirler_double_radial_counter():
    n = 10
    back = tube(0, 2, 6, 26)
    split = rev([(10, 14), (20, 14), (20, 15.2), (12, 15.2), (12, 26), (10, 26)])
    front = tube(20, 22, 18, 26)
    v1 = radial_vanes(n, 15, 25, 1, 11, 1.4, 45.0)
    v2 = radial_vanes(n, 19, 25, 11, 21, 1.4, -45.0)
    s = fuse(back, [split, front] + v1 + v2)
    return dict(bodies=[("Swirler", s)],
                params=dict(n_primary=n, n_secondary=n, primary_angle_deg=45,
                            secondary_angle_deg=-45, thickness=1.4,
                            primary=dict(x=[2, 10], r=[15, 25]),
                            secondary=dict(x=[12, 20], r=[19, 25]),
                            splitter=dict(plate_x=[10, 12], lip_r=[14, 15.2],
                                          lip_end_x=20)),
                expect="revolve (three plates, the middle with a splitter "
                       "lip) + two rows of flat vanes extruded along X, "
                       "+45 and -45 deg, N=10 each")


@case("D")
def swirler_venturi_flare():
    n = 10
    back = tube(0, 2, 6, 26)
    front = rev([(10, 13), (18, 10), (28, 20), (28, 21.7), (18, 11.7),
                 (12, 13.95), (12, 26), (10, 26)])
    s = fuse(back, [front] + radial_vanes(n, 15, 25, 1, 11, 1.4, 45.0))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, vane_angle_deg=45, thickness=1.4,
                            vane_r=[15, 25], passage_x=[2, 10],
                            venturi_inlet_r=13, throat_r=10, throat_x=18,
                            flare_exit_r=20, flare_exit_x=28,
                            flare_half_angle_deg=45),
                expect="revolve (plate, front plate with venturi and "
                       "45 deg flare) + flat vanes extruded along X, N=10")


@case("D")
def ferrule_anti_rotation_tabs():
    n = 3
    s = rev([(0, 8), (6, 8), (6, 9.5), (1.5, 9.5), (1.5, 16), (0, 16)])
    tab = axial_prism(W("XY").center(0, 17.5).rect(5, 5), 0, 1.5)
    s = fuse(s, polar(tab, n))
    return dict(bodies=[("Ferrule", s)],
                params=dict(bore_r=8, neck_ro=9.5, neck_length=6, flange_ro=16,
                            flange=1.5, tabs=n, tab_width=5, tab_ro=20),
                expect="revolve (collar with flange) + tab 5 wide to R=20 "
                       "extruded along X, pattern N=3")


# ------------------------------------------------ E. bosses and fittings

def _near(a, b, tol=0.02):
    return abs(a - b) < tol


def _boss_case(ri, t, x1, x, do, h, dh, fr, n=1, name="Liner"):
    rm, ro = ri + t / 2, ri + t
    s = liner(0, x1, ri, t)
    inner = under([(-1, rm), (x1 + 1, rm)])
    p = (x, rm, 0)
    for a in [360.0 * i / n for i in range(n)]:
        ca, sa = cos(radians(a)), sin(radians(a))
        pa, da = (x, rm * ca, rm * sa), (0, ca, sa)
        s = boss_on(s, pa, da, do, h, inner)
        if fr:
            s = fillet(s, fr, edges_where(
                s, lambda q: _near(dist_axis(q, pa, da), do / 2)
                and _near(rad(q), ro)))
        s = cut(s, cyl(pa, da, dh, h + 10, 10))
    return s, dict(ri=ri, wall=t, length=x1, n=n, x=x, boss_d=do,
                   boss_top_r=rm + h, hole_d=dh, foot_fillet_r=fr)


@case("E")
def boss_igniter_liner():
    s, p = _boss_case(60, 1.5, 60, 30, 16.0, 8.0, 10.0, 1.5)
    return dict(bodies=[("Liner", s)], params=p,
                expect="revolve + boss D=16 turned about a radial axis at "
                       "X=30 (top at R=68.75), joined, fillet R=1.5 at its "
                       "foot (saddle), through hole D=10")


@case("E")
def boss_injector_casing():
    s, p = _boss_case(120, 2.5, 80, 40, 28.0, 10.0, 16.0, 2.0, n=6,
                      name="Casing")
    return dict(bodies=[("Casing", s)], params=p,
                expect="revolve (casing) + boss D=28 about a radial axis, "
                       "fillet R=2 at the foot, hole D=16; pattern N=6")


def _pad_case(sk, shape, size):
    ri, t = 100.0, 2.0
    s = liner(0, 60, ri, t)
    pad = radial_prism(sk, ri + 0.3, ri + t + 6)
    s = fuse(s, pad)
    s = cut(s, cyl((30, ri - 5, 0), (0, 1, 0), 8.0, 20))
    return dict(bodies=[("Casing", s)],
                params=dict(ri=ri, wall=t, x=30, pad=shape, pad_size=size,
                            pad_top_r=ri + t + 6, hole_d=8.0),
                expect="revolve + %s pad extruded along the radial line at "
                       "X=30 up to R=108 (flat top), plain hole D=8" % shape)


@case("E")
def boss_borescope_hex_pad():
    return _pad_case(W("XY").center(30, 0).polygon(6, 16 / cos(radians(30))),
                     "hexagonal", "16 across flats")


@case("E")
def boss_borescope_square_pad():
    return _pad_case(W("XY").center(30, 0).rect(16, 16), "square", "16 x 16")


@case("E")
def boss_on_cone():
    t = 2.0
    g = math.atan2(20, 50)
    nx, nr = -sin(g), cos(g)
    s = rev([(0, 50), (50, 70), (50 + nx * t, 70 + nr * t), (nx * t, 50 + nr * t)])
    mid = [(-5 + nx * t / 2, 48 + nr * t / 2), (55 + nx * t / 2, 72 + nr * t / 2)]
    p = (25 + nx * t / 2, 60 + nr * t / 2, 0)
    d = (nx, nr, 0)
    s = boss_on(s, p, d, 14.0, 7.0, under(mid))

    def on_foot(q):
        r_out = 50 + nr * t + (q.x - nx * t) * 20 / 50
        return _near(dist_axis(q, p, d), 7.0) and _near(rad(q), r_out, 0.03)
    s = fillet(s, 1.2, edges_where(s, on_foot))
    s = cut(s, cyl(p, d, 8.0, 20, 10))
    return dict(bodies=[("Liner", s)],
                params=dict(r_small=50, r_large=70, length=50, wall=t,
                            half_angle_deg=degrees(g), boss_d=14.0,
                            boss_height_above_mid_wall=7.0, hole_d=8.0,
                            foot_fillet_r=1.2, boss_point=list(p),
                            boss_axis=[nx, nr, 0]),
                expect="revolve (cone) + boss D=14 about an axis normal to "
                       "the conical wall, fillet R=1.2 at the foot, hole D=8")


@case("E")
def boss_inclined():
    rm = RI + T / 2
    s = liner()
    p, d = (30, rm, 0), (sin(radians(30)), cos(radians(30)), 0)
    s = boss_on(s, p, d, 14.0, 10.0, under([(-1, rm), (61, rm)]))
    s = cut(s, cyl(p, d, 8.0, 25, 12))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, boss_d=14.0, hole_d=8.0,
                            boss_point=list(p), incline_from_radial_deg=30,
                            boss_axis=[round(c, 9) for c in d],
                            boss_length_above_mid_wall=10.0),
                expect="revolve + boss D=14 about an axis in the meridian "
                       "plane 30 deg from the radial line, hole D=8")


# ------------------------------------------------ F. flanges and mounts

def _flange(foot=2.0):
    pts = [(0, 100), (30, 100), (30, 102), (4, 102), (4, 120), (0, 120)]
    return rev(pts, {3: foot} if foot else None)


FLANGE = dict(shell_ri=100, shell_wall=2, length=30, flange_x=[0, 4],
              flange_ro=120, foot_fillet_r=2.0)


def _bolts(r, d, n=None, angles=None, x0=-2.0, ln=10.0):
    return polar(cyl((x0, r, 0), (1, 0, 0), d, ln), n, angles=angles)


@case("F")
def flange_bolt_circle():
    s = cut(_flange(), _bolts(111, 5.5, 16))
    return dict(bodies=[("Flange", s)],
                params=dict(FLANGE, n=16, bolt_d=5.5, bolt_circle_r=111),
                expect="revolve (shell with flange, foot R=2) + axial hole "
                       "D=5.5 at R=111, pattern N=16")


@case("F")
def flange_scalloped():
    n = 12
    s = cut(_flange(), _bolts(111, 5.5, n))
    sc = cq.Solid.makeCylinder(12.0, 8, V(-2, 126, 0), XA)
    s = cut(s, polar(sc, n, a0=15.0))
    return dict(bodies=[("Flange", s)],
                params=dict(FLANGE, n=n, bolt_d=5.5, bolt_circle_r=111,
                            scallop_r=12.0, scallop_centre_r=126,
                            scallop_a0_deg=15),
                expect="revolve + bolt hole pattern N=12 + scallop (round "
                       "cut R=12 about an axis parallel to X at R=126) "
                       "between the bolts, pattern N=12")


@case("F")
def flange_unequal_missing_bolt():
    ang = [0, 30, 60, 120, 150, 185, 210, 240, 270, 300, 330]
    s = cut(_flange(), _bolts(111, 5.5, angles=ang))
    return dict(bodies=[("Flange", s)],
                params=dict(FLANGE, bolt_d=5.5, bolt_circle_r=111,
                            angles_deg=ang, missing_deg=90, moved="180 -> 185"),
                expect="revolve + 11 bolt holes: pitch 30 deg with the hole "
                       "at 90 deg missing and one moved to 185 deg")


@case("F")
def flange_spot_faces():
    n = 12
    s = cut(_flange(), _bolts(112, 6.5, n))
    s = cut(s, polar(cyl((3.4, 112, 0), (1, 0, 0), 13.0, 6), n))
    return dict(bodies=[("Flange", s)],
                params=dict(FLANGE, n=n, bolt_d=6.5, bolt_circle_r=112,
                            spot_face_d=13.0, spot_face_depth=0.6,
                            spot_face_side="x=4 (shell side)"),
                expect="revolve + bolt hole D=6.5 with spot face D=13 deep "
                       "0.6, pattern N=12")


@case("F")
def ring_radial_pin_holes():
    s = cut(tube(0, 12, 50, 58), polar(cyl((6, 53, 0), (0, 1, 0), 4.0, 10), 6))
    return dict(bodies=[("Ring", s)],
                params=dict(ri=50, ro=58, length=12, n=6, pin_d=4.0, x=6,
                            depth_from_od=5.0, bottom="flat, blind"),
                expect="revolve + blind radial pin hole D=4 deep 5 from the "
                       "outside, pattern N=6")


def _lug():
    sk = W("XY").moveTo(-7, 62).lineTo(7, 62).lineTo(7, 76) \
        .threePointArc((0, 83), (-7, 76)).close()
    return axial_prism(sk, 0, 6)


@case("F")
def mount_lugs():
    n = 3
    s = fuse(tube(0, 6, 60, 64), polar(_lug(), n))
    s = cut(s, polar(cyl((-1, 76, 0), (1, 0, 0), 6.0, 8), n))
    return dict(bodies=[("Ring", s)],
                params=dict(ring_r=[60, 64], thickness=6, n=n, lug_width=14,
                            lug_end_r=7, hole_r=76, hole_d=6.0),
                expect="revolve (ring) + lug extruded along X (width 14, "
                       "round end R=7 about the hole) with axial hole D=6 "
                       "at R=76, pattern N=3")


@case("F")
def mount_ears_tangential_hole():
    n = 4
    f = face_of(W("XY").moveTo(8, 62).lineTo(22, 62).lineTo(22, 74)
                .threePointArc((15, 81), (8, 74)).close())
    ear = cq.Solid.extrudeLinear(f.outerWire(), [], V(0, 0, 5)).translate(V(0, 0, -2.5))
    s = fuse(tube(0, 30, 60, 63), polar(ear, n))
    s = cut(s, polar(cyl((15, 74, -5), (0, 0, 1), 6.0, 10), n))
    return dict(bodies=[("Casing", s)],
                params=dict(shell_r=[60, 63], length=30, n=n, ear_thickness=5,
                            ear_x=[8, 22], hole_x=15, hole_r=74, hole_d=6.0),
                expect="revolve + ear in the meridian plane (extruded "
                       "tangentially, 5 thick) with a tangential hole D=6, "
                       "pattern N=4")


@case("F")
def bracket_l():
    f = prof([(0, 0), (40, 0), (40, 5), (5, 5), (5, 30), (0, 30)], {3: 4.0})
    s = cq.Solid.extrudeLinear(f.outerWire(), [], V(0, 0, 30))
    s = cut(s, [cyl((15, -1, 8), (0, 1, 0), 6.0, 8),
                cyl((30, -1, 22), (0, 1, 0), 6.0, 8)])
    slot = W("YZ").workplane(offset=-2).center(18, 15).slot2D(12, 5, 90) \
        .extrude(10).val()
    s = cut(s, slot)
    s = s.translate(V(20, 90, -15))
    return dict(bodies=[("Bracket", s)],
                params=dict(legs=[40, 30], thickness=5, width=30,
                            inner_fillet_r=4.0, holes=2, hole_d=6.0,
                            slot=[12, 5], placed_at=[20, 90, -15]),
                expect="no turned base: extrude of an L sketch (inner "
                       "corner R=4) + 2 holes D=6 + 1 obround slot 12 x 5",
                note="the README says bodies without a turned base stay "
                     "plain solids today")


@case("F")
def sheet_clip():
    t, r = 0.8, 1.5
    pts = [(0, 0), (20 + t, 0), (20 + t, 10), (35, 10), (35, 10 + t),
           (20, 10 + t), (20, t), (0, t)]
    f = prof(pts, {1: r + t, 5: r + t, 2: r, 6: r})
    s = cq.Solid.extrudeLinear(f.outerWire(), [], V(0, 0, 12))
    s = cut(s, cyl((8, -1, 6), (0, 1, 0), 4.0, 3))
    s = s.translate(V(10, 70, -6))
    return dict(bodies=[("Clip", s)],
                params=dict(thickness=t, width=12, bend_inner_r=r,
                            bend_outer_r=r + t, legs=[20, 10, 15], hole_d=4.0,
                            placed_at=[10, 70, -6]),
                expect="no turned base: thin sheet 0.8, Z profile with two "
                       "90 deg bends (inner R=1.5) extruded 12, hole D=4")


@case("F")
def dowel_pins_patterned():
    n = 8
    pin = rev([(0, 0), (16, 0), (16, 2.5), (15.5, 3), (0.5, 3), (0, 2.5)])
    pin = pin.translate(V(0, 90, 0))
    return dict(bodies=[("Pin_%d" % (i + 1), b)
                        for i, b in enumerate(polar(pin, n))],
                params=dict(n=n, pin_d=6.0, length=16, chamfer=0.5,
                            circle_r=90),
                expect="8 equal bodies round X: one pin (revolve about its "
                       "own axis, parallel to X at R=90) patterned N=8")


@case("F")
def studs_patterned():
    n = 6
    ring = cut(tube(0, 4, 80, 100), _bolts(90, 5.0, n))
    stud = rev([(0, 0), (20, 0), (20, 3), (6, 3), (6, 4), (4, 4), (4, 2.5),
                (0, 2.5)]).translate(V(0, 90, 0))
    bodies = [("Ring", ring)] + [("Stud_%d" % (i + 1), b)
                                 for i, b in enumerate(polar(stud, n))]
    return dict(bodies=bodies,
                params=dict(n=n, ring_r=[80, 100], ring_thickness=4,
                            circle_r=90, shank_d=5.0, collar_d=8.0,
                            thread_d=6.0, stud_length=20),
                expect="ring: revolve + hole pattern N=6; studs: 6 equal "
                       "turned bodies (stepped) patterned round X")


# ------------------------------------------------ G. seals and grooves

@case("G")
def groove_oring_outer():
    pts = [(0, 40), (30, 40), (30, 50), (22, 50), (22, 48), (19, 48), (19, 50),
           (11, 50), (11, 48), (8, 48), (8, 50), (0, 50)]
    return dict(bodies=[("Sleeve", rev(pts))],
                params=dict(ri=40, ro=50, length=30, grooves=2, width=3,
                            depth=2, groove_x=[[8, 11], [19, 22]]),
                expect="one revolve; grooves 3 x 2 on the outer cylinder "
                       "are part of the sketch (or 2 revolved cuts)")


@case("G")
def groove_piston_ring_inner():
    pts = [(0, 50), (8, 50), (8, 53), (10.5, 53), (10.5, 50), (18, 50),
           (18, 53), (20.5, 53), (20.5, 50), (30, 50), (30, 60), (0, 60)]
    return dict(bodies=[("Housing", rev(pts))],
                params=dict(ri=50, ro=60, length=30, grooves=2, width=2.5,
                            depth=3, groove_x=[[8, 10.5], [18, 20.5]]),
                expect="one revolve; grooves 2.5 x 3 in the bore")


@case("G")
def groove_face_seal():
    pts = [(0, 60), (8, 60), (8, 90), (0, 90), (0, 75.5), (2.5, 75.5),
           (2.5, 72), (0, 72)]
    s = cut(rev(pts), _bolts(83, 5.5, 12, x0=-1))
    return dict(bodies=[("Flange", s)],
                params=dict(ri=60, ro=90, thickness=8, groove_r=[72, 75.5],
                            groove_depth=2.5, groove_face="x=0", n=12,
                            bolt_d=5.5, bolt_circle_r=83),
                expect="revolve with a face groove R72..75.5 deep 2.5 on "
                       "the face X=0 + bolt hole pattern N=12")


@case("G")
def fishmouth_seal_land():
    fm = rev([(0, 58), (20, 58), (20, 59.5), (8, 59.5), (8, 62.5), (20, 62.5),
              (20, 64), (0, 64)])
    tongue = tube(10, 60, 60.4, 61.6)
    return dict(bodies=[("Fishmouth", fm), ("Liner", tongue)],
                params=dict(slot_r=[59.5, 62.5], slot_depth=12,
                            land_wall=1.5, tongue_r=[60.4, 61.6],
                            tongue_x=[10, 60], radial_clearance=0.9),
                expect="2 turned bodies: fishmouth (U section open along "
                       "+X) and the liner tongue sliding in it")


@case("G")
def rim_castellations():
    n = 12
    notch = radial_prism(W("XY").center(30, 0).rect(8, 6), 58, 65)
    s = cut(tube(0, 30, 60, 63), polar(notch, n))
    return dict(bodies=[("Ring", s)],
                params=dict(ri=60, ro=63, length=30, n=n, notch_width=6,
                            notch_depth_axial=4, rim_x=30),
                expect="revolve + open notch 6 wide, 4 deep on the rim "
                       "X=30 (cut radially), pattern N=12")


@case("G")
def key_slot():
    s = cut(tube(0, 20, 15, 30), cq.Solid.makeBox(22, 5.3, 5, V(-1, 12, -2.5)))
    return dict(bodies=[("Hub", s)],
                params=dict(ri=15, ro=30, length=20, key_width=5,
                            key_top_r=17.3),
                expect="revolve + ONE key slot 5 wide to Y=17.3 extruded "
                       "along X through the bore, no pattern")


@case("G")
def labyrinth_teeth():
    n, pitch, root, tip, h = 5, 5.0, 2.0, 0.4, 3.0
    pts = [(0, 30), (30, 30), (30, 34)]
    for i in reversed(range(n)):
        x = 4 + i * pitch
        pts += [(x + root, 34), (x + root / 2 + tip / 2, 34 + h),
                (x + root / 2 - tip / 2, 34 + h), (x, 34)]
    pts.append((0, 34))
    return dict(bodies=[("Seal", rev(pts))],
                params=dict(ri=30, ro=34, length=30, teeth=n, pitch=pitch,
                            root_width=root, tip_width=tip, height=h,
                            first_x=4),
                expect="one revolve: 5 knife-edge teeth in the sketch (or "
                       "one tooth and a linear pattern along X)")


# ------------------------------------------------ H. casing and diffuser

@case("H")
def casing_flanged_bosses():
    pts = [(0, 120), (100, 120), (100, 140), (95, 140), (95, 122.5),
           (5, 122.5), (5, 140), (0, 140)]
    s = rev(pts, {4: 2.5, 5: 2.5})
    s = cut(s, _bolts(132, 6.5, 24, x0=-1, ln=7) + _bolts(132, 6.5, 24, x0=94, ln=7))
    inner = under([(-1, 121.25), (101, 121.25)])
    bosses = [dict(x=50, ang=0, do=26.0, h=10, dh=16.0),
              dict(x=50, ang=180, do=26.0, h=10, dh=16.0),
              dict(x=30, ang=90, do=14.0, h=8, dh=8.0)]
    for b in bosses:
        s = add_boss(s, b["x"], 121.25, 122.5, b["ang"], b["do"], b["h"],
                     b["dh"], 2.0, inner)
    return dict(bodies=[("Casing", s)],
                params=dict(ri=120, wall=2.5, length=100, flange_ro=140,
                            flange_thickness=5, flange_foot_r=2.5, bolts_n=24,
                            bolt_d=6.5, bolt_circle_r=132, bosses=bosses,
                            boss_foot_fillet_r=2.0, boss_h_from_r=121.25),
                expect="revolve (shell, two flanges, foot R=2.5) + 2 bolt "
                       "hole patterns N=24 + 2 equal bosses D=26 (pattern "
                       "N=2) + 1 boss D=14, each with foot fillet R=2 and "
                       "a hole")


def _prediffuser():
    inner = rev(thicken([(40, 62), (0, 70)], 2.0))
    outer = rev(thicken([(0, 80), (40, 92)], 2.0))
    region = rev([(-1, 69.2), (41, 60.8), (41, 93.3), (-1, 80.7)])
    return inner, outer, region


@case("H")
def prediffuser_struts():
    n = 8
    inner, outer, region = _prediffuser()
    st = radial_prism(naca(24, 0.20).translate(V(8, 0, 0)), 50, 105)
    st = common(st, region)
    s = fuse(inner, [outer] + polar(st, n))
    return dict(bodies=[("Diffuser", s)],
                params=dict(n=n, section="NACA 0020, blunt trailing edge",
                            chord=24, strut_x=[8, 32], lean_deg=0,
                            inner_wall=dict(r_in=70, r_out=62, wall=2),
                            outer_wall=dict(r_in=80, r_out=92, wall=2),
                            length=40),
                expect="revolve (two conical walls) + strut: aerofoil "
                       "section extruded along the radial line, kept "
                       "between the walls, pattern N=8 (the direction of "
                       "extrusion turns with the pattern)")


@case("H")
def diffuser_struts_leaned():
    n, lean = 8, 20.0
    inner, outer, region = _prediffuser()
    st = radial_prism(naca(24, 0.20).translate(V(8, 0, 0)), 35, 120)
    st = st.rotate(V(0, 75, 0), V(1, 75, 0), lean)
    st = common(st, region)
    s = fuse(inner, [outer] + polar(st, n))
    return dict(bodies=[("Diffuser", s)],
                params=dict(n=n, section="NACA 0020, blunt trailing edge",
                            chord=24, strut_x=[8, 32], lean_deg=lean,
                            lean_pivot_r=75,
                            inner_wall=dict(r_in=70, r_out=62, wall=2),
                            outer_wall=dict(r_in=80, r_out=92, wall=2)),
                expect="as prediffuser_struts, the extrusion leaned 20 deg "
                       "from the radial line in the plane normal to X")


@case("H")
def dump_diffuser_cowl():
    oc = rev([(-40, 82), (-10, 88), (-10, 125), (40, 125), (40, 127),
              (-12, 127), (-12, 89.6), (-40, 84)])
    ic = rev([(-40, 73), (-40, 71), (-12, 65.4), (-12, 28), (40, 28),
              (40, 30), (-10, 30), (-10, 67)])
    co = rev([(30, 101.5), (8.5, 101.5), (8.5, 86), (10, 86), (10, 100),
              (30, 100)], {1: 11.5, 4: 10.0})
    ci = rev([(30, 53.5), (30, 55), (10, 55), (10, 69), (8.5, 69),
              (8.5, 53.5)], {5: 11.5, 2: 10.0})
    return dict(bodies=[("Casing_Outer", oc), ("Casing_Inner", ic),
                        ("Cowl_Outer", co), ("Cowl_Inner", ci)],
                params=dict(prediffuser_x=[-40, -10], inlet_r=[73, 82],
                            exit_r=[67, 88], dump_r=[30, 125], wall=2,
                            cowl_wall=1.5, cowl_bend_r=10.0,
                            cowl_lip_r=[69, 86], cowl_nose_x=8.5),
                expect="4 turned bodies: two casings with the pre-diffuser "
                       "walls and the dump step, two cowl lips (sketch "
                       "with arcs R=10 / 11.5)")


@case("H")
def ogv_twisted():
    n = 20
    radii, stag, chords = [88.6, 100.0, 111.4], [15.0, 22.0, 30.0], [13, 13.5, 14]
    v = _twisted_vane(radii, stag, chords).translate(V(8, 0, 0))
    s = fuse(tube(0, 16, 86, 90), [tube(0, 16, 110, 114)] + polar(v, n))
    return dict(bodies=[("OGV", s)],
                params=dict(n=n, section="NACA 4412, blunt trailing edge",
                            section_radii=radii, stagger_deg=stag,
                            chords=chords, hub_r=[86, 90], shroud_r=[110, 114],
                            length=16),
                expect="revolve (hub and shroud) + 20 lofted twisted vanes "
                       "(free-form): plain solids or a loft, patterned",
                note="free-form")


@case("H")
def reverse_flow_turning_duct():
    fo = face_of(W("XY").moveTo(-10, 120).lineTo(0, 120)
                 .threePointArc((30, 90), (0, 60)).lineTo(-10, 60)
                 .lineTo(-10, 58.5).lineTo(0, 58.5)
                 .threePointArc((31.5, 90), (0, 121.5)).lineTo(-10, 121.5).close())
    fi = face_of(W("XY").moveTo(-10, 102).lineTo(0, 102)
                 .threePointArc((12, 90), (0, 78)).lineTo(-10, 78)
                 .lineTo(-10, 79.5).lineTo(0, 79.5)
                 .threePointArc((10.5, 90), (0, 100.5)).lineTo(-10, 100.5).close())
    return dict(bodies=[("Turn_Outer", rev(fo)), ("Turn_Inner", rev(fi))],
                params=dict(bend_centre=[0, 90], outer_wall_r=[30, 31.5],
                            inner_wall_r=[10.5, 12], straight=10, wall=1.5,
                            turn_deg=180),
                expect="2 turned bodies, each one revolve of a sketch with "
                       "a 180 deg arc (torus faces about X)")


@case("H")
def casing_split_line():
    xs = [10, 25, 40, 55, 70]
    half = tube(0, 80, 100, 103, angle=180.0, start=-90.0)
    fl = [cq.Solid.makeBox(80, 5, 16, V(0, 0, 102)),
          cq.Solid.makeBox(80, 5, 16, V(0, 0, -118))]
    s = fuse(half, fl)
    tools = [cyl((x, -1, z), (0, 1, 0), 6.5, 8) for x in xs for z in (111, -111)]
    s = cut(s, tools)
    return dict(bodies=[("Casing_Upper", s), ("Casing_Lower", rotx(s, 180))],
                params=dict(ri=100, wall=3, length=80, split_plane="Y=0",
                            flange_thickness=5, flange_z=[102, 118],
                            bolts_per_side=5, bolt_d=6.5, bolt_x=xs,
                            bolt_z=111),
                expect="2 equal half shells (180 deg of a revolve) each "
                       "with two longitudinal flanges (extrudes along X) "
                       "and 2 x 5 bolt holes normal to the split plane "
                       "(linear patterns along X); the second is the "
                       "first turned 180 deg")


# -------------------------------------------------- I. edge treatments

@case("I")
def chamfer_hole_edges():
    n, rb, d, c = 12, 111.0, 6.0, 0.5
    s = cut(_flange(), _bolts(rb, d, n))

    def rim(q):
        if not (_near(q.x, 0) or _near(q.x, 4)):
            return False
        a = round(math.atan2(q.z, q.y) / (2 * pi / n)) * 2 * pi / n
        return _near(hypot(q.y - rb * cos(a), q.z - rb * sin(a)), d / 2)
    s = chamfer(s, c, edges_where(s, rim))
    return dict(bodies=[("Flange", s)],
                params=dict(FLANGE, n=n, bolt_d=d, bolt_circle_r=rb,
                            chamfer=c, chamfer_sides="both"),
                expect="revolve + bolt hole D=6 with chamfer 0.5 x 45 deg "
                       "on both edges, pattern N=12")


@case("I")
def chamfer_radial_hole_edges():
    t, n, d, c = 3.0, 8, 5.0, 0.5
    s = cut(liner(t=t), hole_tools(30, RI + t / 2, d, n))

    def rim(q):
        a = round(math.atan2(q.z, q.y) / (2 * pi / n)) * 2 * pi / n
        ax = (0, cos(a), sin(a))
        return _near(rad(q), RI + t) and _near(dist_axis(q, (30, 0, 0), ax), d / 2)
    s = chamfer(s, c, edges_where(s, rim))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=t, n=n, d=d, x=30, chamfer=c,
                            chamfer_side="outer wall (saddle edge)"),
                expect="revolve + radial hole D=5 with chamfer 0.5 on its "
                       "outer (saddle) edge, pattern N=8")


@case("I")
def chamfer_lug():
    n, c = 3, 1.0
    s = fuse(tube(0, 6, 60, 64), polar(_lug(), n))
    s = cut(s, polar(cyl((-1, 76, 0), (1, 0, 0), 6.0, 8), n))

    def outline(q):
        if not (_near(q.x, 0) or _near(q.x, 6)):
            return False
        a = round(math.atan2(q.z, q.y) / (2 * pi / n)) * 2 * pi / n
        y = q.y * cos(a) + q.z * sin(a)
        z = -q.y * sin(a) + q.z * cos(a)
        return (_near(abs(z), 7) and 62 < y < 76.01) or \
            (y > 75.99 and _near(hypot(y - 76, z), 7))
    s = chamfer(s, c, edges_where(s, outline))
    return dict(bodies=[("Ring", s)],
                params=dict(ring_r=[60, 64], thickness=6, n=n, lug_width=14,
                            lug_end_r=7, hole_r=76, hole_d=6.0, chamfer=c,
                            chamfer_edges="lug outline on both faces"),
                expect="revolve + lug extruded along X with hole, chamfer "
                       "1 x 45 deg along the lug outline on both faces, "
                       "pattern N=3")


@case("I")
def fillet_vane_roots():
    n, ang, th, fr = 12, 45.0, 1.5, 0.3
    pl = _plates()
    s = fuse(pl[0], [pl[1]] + radial_vanes(n, 13, 24, 1, 11, th, ang))
    s = fillet(s, fr, edges_where(
        s, lambda q: (_near(q.x, 2) or _near(q.x, 10))
        and 12.99 < rad(q) < 24.01))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, vane_angle_to_radial_deg=ang, thickness=th,
                            vane_r=[13, 24], passage_x=[2, 10],
                            root_fillet_r=fr, fillet_ends="both plates"),
                expect="as swirler_radial_flat_vanes + constant fillet "
                       "R=0.3 round every vane root at both plates "
                       "(4 edges a root, sharp corners)")


@case("I")
def fillet_vane_roots_obround():
    n, ang, th, fr, r0, run = 12, 45.0, 1.6, 0.6, 14.5, 11.0
    pl = _plates()
    v = cq.Solid.makeBox(10, run, th, V(1, 0, -th / 2))
    v = fuse(v, [cq.Solid.makeCylinder(th / 2, 10, V(1, 0, 0), XA),
                 cq.Solid.makeCylinder(th / 2, 10, V(1, run, 0), XA)])
    v = v.rotate(O, XA, ang).translate(V(0, r0, 0))
    s = fuse(pl[0], [pl[1]] + polar(v, n))
    s = fillet(s, fr, edges_where(
        s, lambda q: (_near(q.x, 2) or _near(q.x, 10))
        and 12.99 < rad(q) < 24.01))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, vane_angle_to_radial_deg=ang, thickness=th,
                            section="obround, both ends full round",
                            leading_edge_centre_r=r0, mid_line_length=run,
                            passage_x=[2, 10], root_fillet_r=fr,
                            fillet_ends="both plates"),
                expect="revolve (two plates) + obround vane extruded along "
                       "X, pattern N=12, + constant fillet R=0.6 round "
                       "every vane root at both plates")


@case("I")
def fillet_variable_radius():
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    f = prof([(0, 0), (40, 0), (40, 6), (6, 6), (6, 30), (0, 30)])
    s = cq.Solid.extrudeLinear(f.outerWire(), [], V(0, 0, 30))
    es = edges_where(s, lambda q: _near(q.x, 6) and _near(q.y, 6))
    if len(es) != 1:
        raise Skip("edge not found")
    mk = BRepFilletAPI_MakeFillet(s.wrapped)
    mk.Add(2.0, 6.0, es[0].wrapped)
    try:
        mk.Build()
        s = solid(cq.Shape.cast(mk.Shape()))
    except Exception as ex:
        raise Skip("variable fillet failed: %s" % str(ex)[:60])
    s = s.translate(V(20, 90, -15))
    return dict(bodies=[("Bracket", s)],
                params=dict(legs=[40, 30], thickness=6, width=30,
                            fillet_r_start=2.0, fillet_r_end=6.0,
                            fillet_edge="inner corner, along Z",
                            placed_at=[20, 90, -15]),
                expect="extrude of an L sketch + variable-radius fillet "
                       "R=2..6 along the inner corner",
                note="no turned base")


@case("I")
def fillet_boss_saddle():
    ri, t = 60.0, 2.0
    s = liner(0, 60, ri, t)
    s = add_boss(s, 30, ri + t / 2, ri + t, 0, 20.0, 9.0, 0, 3.0,
                 under([(-1, ri + t / 2), (61, ri + t / 2)]))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=ri, wall=t, x=30, boss_d=20.0, boss_top_r=70,
                            fillet_r=3.0, hole="none"),
                expect="revolve + solid boss D=20 about a radial axis + "
                       "fillet R=3 on the saddle curve where they meet")


@case("I")
def fillet_full_round_leading_edge():
    n, ang, th, r0, r1 = 10, 50.0, 2.0, 14.0, 24.0
    pl = _plates()
    b = radians(ang)
    run = -r0 * cos(b) + sqrt(r1 ** 2 - (r0 * sin(b)) ** 2)
    v = cq.Solid.makeBox(10, run + 4, th, V(1, 0, -th / 2))
    v = fuse(v, cq.Solid.makeCylinder(th / 2, 10, V(1, 0, 0), XA))
    v = v.rotate(O, XA, ang).translate(V(0, r0, 0))
    v = common(v, tube(0, 12, 8, r1))
    s = fuse(pl[0], [pl[1]] + polar(v, n))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, vane_angle_to_radial_deg=ang, thickness=th,
                            leading_edge_r=th / 2, leading_edge_centre_r=r0,
                            vane_outer_r=r1, passage_x=[2, 10]),
                expect="revolve (two plates) + flat vane extruded along X "
                       "with a full-round leading edge (R = half the "
                       "thickness; no flat left), pattern N=10",
                note="the round is made as a tangent arc in the section: "
                     "the kernel's fillet cannot remove the whole face")


@case("I")
def fillet_removes_face():
    n = 6
    s = tube(0, 60, 100, 102)
    sk = W("XY").moveTo(-5, 101).lineTo(5, 101).lineTo(5, 104) \
        .threePointArc((0, 109), (-5, 104)).close()
    s = fuse(s, polar(axial_prism(sk, 15, 45), n))
    return dict(bodies=[("Casing", s)],
                params=dict(ri=100, wall=2, n=n, pad_width=10, pad_x=[15, 45],
                            pad_side_top_r=104, rounding_r=5.0,
                            pad_crown_r=109),
                expect="revolve + pad 10 wide extruded along X whose top "
                       "is one rounding R=5 (two fillets that meet: the "
                       "flat top is gone), pattern N=6",
                note="made as a tangent arc in the section")


# -------------------------------------------- J. thin sheet, welds, ribs

@case("J")
def sheet_liner_thin():
    t = 0.8
    s = rev(thicken([(0, 60), (20, 60), (35, 66), (60, 66)], t))
    s = cut(s, hole_tools(48, 66.4, 5.0, 20))
    return dict(bodies=[("Liner", s)],
                params=dict(wall=t, inner_outline=[[0, 60], [20, 60], [35, 66],
                                                   [60, 66]], n=20, d=5.0, x=48),
                expect="revolve of a 0.8 mm sheet (cylinder, cone, "
                       "cylinder) + radial hole D=5, pattern N=20")


@case("J")
def ribs_axial():
    n = 12
    rib = axial_prism(W("XY").center(0, 104.25).rect(3, 5.5), 5, 55)
    s = fuse(tube(0, 60, 100, 102), polar(rib, n))
    return dict(bodies=[("Casing", s)],
                params=dict(ri=100, wall=2, length=60, n=n, rib_width=3,
                            rib_top_r=107, rib_x=[5, 55]),
                expect="revolve + axial rib 3 wide to Y=107 extruded along "
                       "X from 5 to 55, pattern N=12")


@case("J")
def ribs_circumferential():
    pts = [(0, 100), (70, 100), (70, 102)]
    for i in reversed(range(4)):
        x = 10 + 15 * i
        pts += [(x + 2, 102), (x + 2, 107), (x, 107), (x, 102)]
    pts.append((0, 102))
    return dict(bodies=[("Casing", rev(pts))],
                params=dict(ri=100, wall=2, length=70, ribs=4, rib_width=2,
                            rib_height=5, first_x=10, pitch=15),
                expect="one revolve with 4 ribs in the sketch (or one rib "
                       "and a linear pattern along X)")


@case("J")
def gussets_flange():
    n = 12
    f = prof([(3.5, 101.5), (20, 101.5), (3.5, 116)])
    g = cq.Solid.extrudeLinear(f.outerWire(), [], V(0, 0, 2)).translate(V(0, 0, -1))
    s = fuse(_flange(), polar(g, n, a0=15.0))
    s = cut(s, _bolts(111, 5.5, n))
    return dict(bodies=[("Flange", s)],
                params=dict(FLANGE, n=n, bolt_d=5.5, bolt_circle_r=111,
                            gussets=n, gusset_thickness=2, gusset_x_end=20,
                            gusset_r_end=116, gusset_a0_deg=15),
                expect="revolve + bolt holes N=12 + triangular gusset "
                       "(2 thick, extruded tangentially) between flange "
                       "and shell, pattern N=12 between the bolts")


@case("J")
def weld_bead_turned():
    bead = face_of(W("XY").moveTo(5.5, 61.0).lineTo(9, 61.0).lineTo(9, 61.5)
                   .threePointArc((7.85, 63.35), (6, 64.5)).lineTo(5.5, 64.5)
                   .close())
    s = fuse(tube(-10, 50, 60, 61.5), [tube(0, 6, 61.5, 80), rev(bead)])
    return dict(bodies=[("Weldment", s)],
                params=dict(liner_r=[60, 61.5], flange_x=[0, 6], flange_ro=80,
                            bead_leg=3.0, bead_corner=[6, 61.5],
                            bead_face="convex arc through (7.85, 63.35)"),
                expect="one revolve: liner, flange and a fillet weld bead "
                       "with 3 mm legs and a convex face (torus)")


@case("J")
def weld_bead_boss_swept():
    ri, t, do, rb = 60.0, 1.5, 16.0, 1.2
    rm, ro = ri + t / 2, ri + t
    s = liner(0, 60, ri, t)
    p, d = (30, rm, 0), (0, 1, 0)
    s = boss_on(s, p, d, do, 8.0, under([(-1, rm), (61, rm)]))
    es = edges_where(s, lambda q: _near(dist_axis(q, p, d), do / 2)
                     and _near(rad(q), ro))
    if not es:
        raise Skip("saddle curve not found")
    path = cq.Wire.assembleEdges(es)
    try:
        bead = pipe(path, 2 * rb)
        s = fuse(s, bead)
    except Skip:
        raise
    except Exception as ex:
        raise Skip("sweep along the saddle curve failed: %s" % str(ex)[:60])
    s = cut(s, cyl(p, d, 10.0, 20, 10))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=ri, wall=t, x=30, boss_d=do, boss_top_r=rm + 8,
                            hole_d=10.0, bead_section_d=2 * rb,
                            bead_path="saddle curve of boss and outer wall"),
                expect="revolve + boss with hole + weld bead: a round "
                       "section D=2.4 swept along the curve where boss and "
                       "wall meet (free-form)")


def wiggle_strip(n, lo=62.0, hi=65.0, t=0.4, rr=1.0, x0=0, x1=10):
    """The strip of corrugated_wiggle_strip with another count of waves:
    what a design whose `Wave_N` was edited is measured against
    (run_corpus.py does not use it; see README.md, "Edits")."""
    pts = []
    for i in range(2 * n):
        r = hi if i % 2 == 0 else lo
        a = pi * i / n
        pts.append(V(r * sin(a), r * cos(a), 0))
    f = cq.Face.makeFromWires(cq.Wire.makePolygon(pts, close=True))
    mid = f.fillet2D(rr, f.Vertices()).outerWire()
    wo, wi = mid.offset2D(t / 2), mid.offset2D(-t / 2)
    if len(wo) != 1 or len(wi) != 1:
        raise Skip("offset of the wave gave %d/%d wires" % (len(wo), len(wi)))
    return axial_prism(cq.Face.makeFromWires(wo[0], [wi[0]]), x0, x1)


@case("J")
def corrugated_wiggle_strip():
    n, lo, hi, t, rr = 40, 62.0, 65.0, 0.4, 1.0
    pts = []
    for i in range(2 * n):
        r = hi if i % 2 == 0 else lo
        a = pi * i / n
        pts.append(V(r * sin(a), r * cos(a), 0))
    w = cq.Wire.makePolygon(pts, close=True)
    f = cq.Face.makeFromWires(w)
    f = f.fillet2D(rr, f.Vertices())
    mid = f.outerWire()
    wo, wi = mid.offset2D(t / 2), mid.offset2D(-t / 2)
    if len(wo) != 1 or len(wi) != 1:
        raise Skip("offset of the wave gave %d/%d wires" % (len(wo), len(wi)))
    band = cq.Face.makeFromWires(wo[0], [wi[0]])
    strip = axial_prism(band, 0, 10)
    return dict(bodies=[("Ring_Inner", tube(-5, 15, 60, 61.3)),
                        ("Wiggle_Strip", strip),
                        ("Ring_Outer", tube(0, 30, 65.7, 67))],
                params=dict(waves=n, mid_r_low=lo, mid_r_high=hi,
                            thickness=t, bend_mid_r=rr, length=10,
                            ring_inner_r=[60, 61.3], ring_outer_r=[65.7, 67]),
                expect="2 turned rings + wiggle strip: wavy closed band "
                       "0.4 thick with 40 waves extruded along X (one "
                       "wave sketched and patterned N=40)")


# ------------------------------------------------------------ K. fuel side

def _hexed(s, x0, x1, af, r_big):
    """Cut six wrench flats (af across) on the turned stretch x0..x1."""
    hexp = axial_prism(W("XY").polygon(6, af / cos(radians(30))), x0 - 1, x1 + 1)
    return cut(s, solid(tube(x0, x1, 0, r_big).cut(hexp)))


def _injector():
    """Injector about X: tip at the origin, inlet at X=55."""
    s = rev([(0, 0), (0, 4), (3, 6), (30, 6), (30, 9), (34, 9), (34, 11),
             (42, 11), (42, 8), (55, 8), (55, 0)])
    s = _hexed(s, 34, 42, 20.0, 13)
    arm_d = (cos(radians(60)), sin(radians(60)), 0)
    s = fuse(s, cyl((48, 0, 0), arm_d, 8.0, 25))
    return cut(s, [cyl((6, 0, 0), (1, 0, 0), 4.0, 50),
                   cyl((48, 0, 0), arm_d, 4.0, 26),
                   cyl((10, -8, 0), (0, 1, 0), 2.0, 16),
                   cyl((10, 0, -8), (0, 0, 1), 2.0, 16)])


@case("K")
def injector_body():
    s = _injector()
    # the injector stands radially: its axis is Y through (40, 0, 0),
    # the tip at Y=100 pointing at the engine axis
    s = s.rotate(O, V(0, 0, 1), 90).translate(V(40, 100, 0))
    return dict(bodies=[("Injector", s)],
                axis=dict(origin=[40, 100, 0], dir=[0, 1, 0],
                          note="the injector's own axis; the engine axis "
                               "is X"),
                params=dict(stem_r=6, tip_r=4, collar_r=9, hex_across_flats=20,
                            hex_turned_r=11, hex_s=[34, 42], inlet_r=8,
                            length=55, bore_d=4.0, bore_s=[6, 55],
                            cross_holes=2, cross_d=2.0, cross_s=10,
                            arm_d=8.0, arm_bore_d=4.0, arm_angle_deg=60,
                            arm_from_s=48, arm_length=25),
                expect="revolve about the body's own axis (Y through "
                       "X=40) + 6 flats (hexagon 20 across flats cut on "
                       "the turned R=11) + axial bore D=4 + 2 cross holes "
                       "D=2 + feed arm D=8 at 60 deg to the axis with "
                       "bore D=4")


def _pigtail():
    path = bent_path([(-5, 130, 0), (-18, 130, 0), (-18, 112, 0),
                      (-18, 112, 14), (-32, 112, 14)], 5.0)
    return pipe(path, 4.0, 2.5)


@case("K")
def fuel_manifold_pigtails():
    n = 8
    man = cq.Solid.makeTorus(130, 5, O, XA).cut(cq.Solid.makeTorus(130, 4, O, XA))
    man = cut(man, polar(cyl((0, 130, 0), (-1, 0, 0), 2.5, 7), n))
    try:
        tail = _pigtail()
    except Exception as ex:
        raise Skip("pipe sweep failed: %s" % str(ex)[:60])
    bodies = [("Manifold", man)] + [("Pigtail_%d" % (i + 1), b)
                                    for i, b in enumerate(polar(tail, n))]
    return dict(bodies=bodies,
                params=dict(n=n, ring_r=130, tube_od=10, tube_id=8,
                            outlet_d=2.5, pigtail_od=4.0, pigtail_id=2.5,
                            bend_r=5.0,
                            pigtail_path=[[-5, 130, 0], [-18, 130, 0],
                                          [-18, 112, 0], [-18, 112, 14],
                                          [-32, 112, 14]]),
                expect="manifold: torus tube (revolve of a ring section) + "
                       "outlet hole pattern N=8; pigtails: 8 equal bodies, "
                       "a tube swept along a 3D path of 4 lines and 3 "
                       "bends R=5, patterned round X")


@case("K")
def banjo_fitting():
    eye = rev([(100, 5), (103, 5), (103, 6.5), (107, 6.5), (107, 5), (110, 5),
               (110, 9), (100, 9)]).rotate(O, V(0, 0, 1), 90)
    s = fuse(eye, cyl((7, 105, 0), (1, 0, 0), 8.0, 23))
    s = cut(s, cyl((6, 105, 0), (1, 0, 0), 4.0, 30))
    bolt = rev([(96, 0), (96, 4.9), (110, 4.9), (110, 7.5), (115, 7.5), (115, 0)])
    bolt = _hexed(bolt, 110, 115, 14.0, 9)
    bolt = cut(bolt, [cyl((95, 0, 0), (1, 0, 0), 3.0, 11),
                      cyl((105, -6, 0), (0, 1, 0), 2.5, 12)])
    bolt = bolt.rotate(O, V(0, 0, 1), 90)
    return dict(bodies=[("Banjo", s), ("Banjo_Bolt", bolt)],
                axis=dict(origin=[0, 0, 0], dir=[0, 1, 0],
                          note="eye and bolt are turned about Y; the stem "
                               "about a line parallel to X at Y=105"),
                params=dict(eye_r=[5, 9], eye_y=[100, 110],
                            eye_groove_r=6.5, eye_groove_y=[103, 107],
                            stem_d=8.0, stem_bore_d=4.0, stem_x_end=30,
                            bolt_d=9.8, bolt_y=[96, 110], head_af=14.0,
                            head_y=[110, 115], bolt_bore_d=3.0,
                            bolt_cross_d=2.5, bolt_cross_y=105),
                expect="banjo: revolve about Y (eye with inner groove) + "
                       "stem D=8 turned about a line parallel to X, bore "
                       "D=4; bolt: revolve about Y + 6 flats + axial bore "
                       "+ cross hole")


# ----------------------------------------- L. periodic sectors and copies

@case("L")
def sector_45_liner_half_holes():
    s = tube(0, 60, RI, RI + T, angle=45.0, start=-22.5)
    tools = hole_tools(20, RM, 6.0, angles=[-22.5, 22.5]) + \
        hole_tools(40, RM, 3.0, angles=[-15.0, 0.0, 15.0])
    s = cut(s, tools)
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, length=60, sector_deg=45,
                            sector_from_deg=-22.5,
                            row1=dict(x=20, d=6.0, n_full_ring=8, a0_deg=22.5,
                                      note="half holes on both cut planes"),
                            row2=dict(x=40, d=3.0, n_full_ring=24, a0_deg=0)),
                expect="full-ring revolve + hole D=6 pattern N=8 (on the "
                       "cut planes) + hole D=3 pattern N=24, then the "
                       "45 deg sector cut last")


def _dome_u(r_in, r_out, t, rr, leg, **kw):
    pts = [(leg, r_in - t), (0, r_in - t), (0, r_out + t), (leg, r_out + t),
           (leg, r_out), (t, r_out), (t, r_in), (leg, r_in)]
    return rev(pts, {1: rr + t, 2: rr + t, 5: rr, 6: rr}, **kw)


@case("L")
def sector_one_swirler():
    rs = 77.5
    s = _dome_u(50, 105, 1.5, 8.0, 40, angle=45.0, start=-22.5)
    s = fuse(s, solid(cyl((-5, rs, 0), (1, 0, 0), 34.0, 5.75).cut(
        cyl((-6, rs, 0), (1, 0, 0), 28.0, 9))))
    s = cut(s, cyl((-6, rs, 0), (1, 0, 0), 28.0, 9))
    return dict(bodies=[("Dome", s)],
                params=dict(sector_deg=45, n_full_ring=8, r_inner_liner=50,
                            r_outer_liner=105, wall=1.5, rounding_r=8.0,
                            seat_r=rs, opening_d=28.0, collar_d=34.0,
                            collar_x=[-5, 0]),
                expect="full-ring revolve (dome with roundings R=8 and "
                       "liner stubs) + seat (collar D=34, opening D=28 "
                       "about an axis parallel to X at R=77.5) pattern "
                       "N=8, then the 45 deg sector cut last")


def _bolt():
    b = rev([(-4, 0), (-4, 5.6), (0, 5.6), (0, 3), (20, 3), (20, 0)])
    return _hexed(b, -4, 0, 10.0, 7).translate(V(0, 111, 0))


@case("L")
def bolts_equal_bodies():
    n = 12
    return dict(bodies=[("Bolt_%d" % (i + 1), b)
                        for i, b in enumerate(polar(_bolt(), n))],
                params=dict(n=n, circle_r=111, shank_d=6.0, shank_length=20,
                            head_af=10.0, head_height=4, head_turned_r=5.6),
                expect="12 equal bodies round X: one bolt (revolve about "
                       "its own axis + 6 flats) and a circular pattern "
                       "N=12")


@case("L")
def bolts_equal_instances():
    n = 12
    locs = [cq.Location(V(0, 0, 0), V(1, 0, 0), 360.0 * i / n) for i in range(n)]
    return dict(inst=[("Bolt", _bolt(), locs)],
                params=dict(n=n, circle_r=111, shank_d=6.0, shank_length=20,
                            head_af=10.0, head_height=4, head_turned_r=5.6,
                            step_structure="one product, 12 placements"),
                expect="as bolts_equal_bodies; in the STEP the bolt is one "
                       "product used 12 times with different placements")


# ------------------------------------- M. further combustor features

@case("M")
def double_wall_impingement():
    tools = []
    for i in range(4):
        tools += hole_tools(12 + 12.0 * i, 64.4, 1.2, 24, a0=7.5 * (i % 2))
    outer = cut(tube(0, 60, 64, 64.8), tools)
    tools = []
    for i in range(4):
        tools += hole_tools(18 + 12.0 * i, RM, 0.8, 30, a0=6.0 * (i % 2), tilt=30)
    inner = cut(liner(), tools)
    return dict(bodies=[("Impingement_Sheet", outer), ("Liner", inner)],
                params=dict(gap=2.5, sheet_r=[64, 64.8], liner_r=[60, 61.5],
                            impingement=dict(rows=4, n=24, d=1.2, x_first=12,
                                             x_pitch=12, stagger_deg=7.5),
                            effusion=dict(rows=4, n=30, d=0.8, x_first=18,
                                          x_pitch=12, tilt_from_wall_deg=30,
                                          stagger_deg=6.0)),
                expect="2 turned bodies: sheet with 4 staggered rows of "
                       "radial holes D=1.2 N=24; liner with 4 staggered "
                       "rows of 30 deg holes D=0.8 N=30")


@case("M")
def hula_seal_fingers():
    n, t = 36, 0.4
    s = rev(thicken([(0, 60), (6, 60), (14, 63), (22, 63), (30, 60.6)], t))
    slit = radial_prism(W("XY").center(21, 0).rect(26, 1.0), 57, 67)
    s = cut(s, polar(slit, n))
    return dict(bodies=[("Hula_Seal", s)],
                params=dict(sheet=t, fingers=n, slit_width=1.0,
                            slit_x=[8, "free end"], crown_r=63,
                            outline=[[0, 60], [6, 60], [14, 63], [22, 63],
                                     [30, 60.6]]),
                expect="revolve of an arched 0.4 mm sheet + slit 1.0 wide "
                       "from X=8 to the free end, pattern N=36 (spring "
                       "fingers)")


@case("M")
def keyhole_expansion_slits():
    n = 12
    slit = radial_prism(W("XY").center(51, 0).rect(22, 0.8), 57, 65)
    s = cut(liner(), polar(slit, n) + hole_tools(40, RM, 3.0, n))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=T, n=n, slit_width=0.8,
                            slit_x=[40, 60], stop_hole_d=3.0, stop_hole_x=40),
                expect="revolve + keyhole slit: slot 0.8 wide from X=40 "
                       "to the rim with a stop hole D=3 at its end, "
                       "pattern N=12")


@case("M")
def swirler_helical_slots():
    n, twist = 6, 40.0
    s = tube(0, 12, 4, 10)
    c = W("YZ").moveTo(9.5, 0).rect(4.0, 2.0).twistExtrude(14, twist * 14 / 12).val()
    c = rotx(c.translate(V(-1, 0, 0)), -twist / 12)
    s = cut(s, polar(c, n))
    return dict(bodies=[("Swirler", s)],
                params=dict(n=n, hub_r=[4, 10], length=12, slot_width=2.0,
                            slot_floor_r=7.5, twist_deg_over_length=twist,
                            helix_lead=12 * 360 / twist),
                expect="revolve (plug) + helical slot 2 wide down to "
                       "R=7.5 on the outside (free-form helicoid walls), "
                       "pattern N=6",
                note="free-form")


@case("M")
def liner_tile_pedestals():
    s = tube(0, 40, 60, 62, angle=40.0, start=-20.0)
    studs = [(10, -10.0), (10, 10.0), (30, -10.0), (30, 10.0)]
    parts, npin = [], 0
    for x, a in studs:
        parts.append(rotx(cyl((x, 61.5, 0), (0, 1, 0), 4.0, 10.5), a))
    for i in range(7):
        for j in range(7):
            x, a = 5.0 + 5 * i, -15.0 + 5 * j
            if any(abs(x - sx) < 4 and abs(a - sa) < 4 for sx, sa in studs):
                continue
            parts.append(rotx(cyl((x, 61.5, 0), (0, 1, 0), 1.5, 2.5), a))
            npin += 1
    s = fuse(s, parts)
    return dict(bodies=[("Tile", s)],
                params=dict(sector_deg=40, r=[60, 62], length=40, studs=4,
                            stud_d=4.0, stud_top_r=72, stud_x_deg=studs,
                            pedestals=npin, pedestal_d=1.5, pedestal_top_r=64,
                            pedestal_x_pitch=5, pedestal_pitch_deg=5),
                expect="40 deg sector of a revolve + %d radial pedestals "
                       "D=1.5 (rows along X, pattern round X) + 4 radial "
                       "studs D=4" % npin)


@case("M")
def sheet_swaged_bead():
    t, r = 0.8, 1.5
    pts = thicken([(0, 60), (20, 60), (23, 62), (26, 60), (50, 60)], t)
    s = rev(pts, {1: r + t, 2: r, 3: r + t, 8: r, 7: r + t, 6: r})
    return dict(bodies=[("Liner", s)],
                params=dict(sheet=t, ri=60, length=50, bead_x=[20, 26],
                            bead_height=2.0, bend_r_inside=r,
                            bend_r_outside=r + t),
                expect="one revolve of a 0.8 mm sheet with a swaged "
                       "stiffening bead 2 high (three bends, R=1.5 inside)")


@case("M")
def holes_fan_shaped():
    n, d, tilt, half = 24, 1.2, 30.0, 10.0
    t = 2.0
    rm = RI + t / 2
    dv = hole_dir(tilt)
    p = V(30, rm, 0)
    ln = 4.0
    cone = cq.Solid.makeCone(d / 2, d / 2 + ln * tan(radians(half)), ln, p, dv * -1)
    tool = solid(hole_tools(30, rm, d, 1, tilt=tilt)[0].fuse(cone))
    s = cut(liner(t=t), polar(tool, n))
    return dict(bodies=[("Liner", s)],
                params=dict(ri=RI, wall=t, n=n, d=d, x=30, r_axis_point=rm,
                            tilt_from_wall_deg=tilt, flare_half_angle_deg=half,
                            flare_from="mid wall towards the inner side",
                            flare_axis="the hole's axis"),
                expect="revolve + inclined hole D=1.2 at 30 deg whose inner "
                       "half opens as a cone (10 deg half angle) about the "
                       "same axis (shaped / diffuser hole), pattern N=24")


# ---------------------------------------------------------- flow volumes

def _flow_sector(rs, passage, vanes, x_dome=-12.0, gap=None):
    """The air in a 45 degree sector of a liner with one swirler: plenum,
    chamber and (gap: its radii) a slot round the dome that joins them,
    all turned about X; and the swirler's passage, turned about the
    swirler's own axis (parallel to X at R = rs), without its vanes.
    passage: (x, r) outline about the swirler's axis; vanes: solids about
    X, moved onto the swirler's axis here."""
    r0, r1 = 50.0, 105.0
    if gap:
        pts = [(-30, r0), (x_dome, r0), (x_dome, gap[0]), (0, gap[0]),
               (0, r0), (60, r0), (60, r1), (-30, r1)]
        air = rev(pts, angle=45.0, start=-22.5)
    else:
        air = tube(-30, 60, r0, r1, angle=45.0, start=-22.5)
    at = V(0, rs, 0)
    if passage:
        air = fuse(air, rev(passage).translate(at))
    return cut(air, [v.translate(at) for v in vanes])


@case("M")
def flowvol_swirler_radial():
    n, ang, th, rs = 12, 45.0, 1.5, 76.0
    passage = [(-12, 20), (-12, 24), (-2, 24), (-2, 9), (0, 9), (0, 0),
               (-8, 0), (-8, 20)]
    s = _flow_sector(rs, passage,
                     radial_vanes(n, 11, 19, -8.5, -1.5, th, ang),
                     gap=(102.0, 105.0))
    return dict(bodies=[("Air", s)],
                params=dict(sector_deg=45, n_full_ring=8, swirler_r=rs,
                            vanes=n, vane_angle_to_radial_deg=ang,
                            thickness=th, vane_r=[11, 19], gap_x=[-8, -2],
                            shroud_r=[20, 24], exit_d=18.0,
                            liner_r=[50, 105], dome_x=[-12, 0],
                            dome_slot_r=[102, 105]),
                expect="the flow volume (negative) of a liner sector with "
                       "one radial swirler: revolve about X (plenum, slot "
                       "round the dome, chamber) + the swirler's passage, "
                       "a revolve about the swirler's own axis (shroud "
                       "annulus, vane gap, exit D=18) from which 12 flat "
                       "vanes are missing: a pattern N=12 about the "
                       "swirler's axis, cut from the passage; then the "
                       "45 deg sector")


@case("M")
def flowvol_swirler_double():
    n, th, rs = 10, 1.4, 76.0
    passage = [(-14, 20), (-14, 24), (-1, 24), (-1, 11), (0, 11), (0, 8.5),
               (-5, 8.5), (-5, 20), (-7, 20), (-7, 7), (0, 7), (0, 0),
               (-11, 0), (-11, 20)]
    vanes = radial_vanes(n, 12, 19, -11.5, -6.5, th, 45.0) + \
        radial_vanes(n, 12, 19, -5.5, -0.5, th, -45.0)
    s = _flow_sector(rs, passage, vanes, x_dome=-14.0, gap=(102.0, 105.0))
    return dict(bodies=[("Air", s)],
                params=dict(sector_deg=45, n_full_ring=8, swirler_r=rs,
                            n_primary=n, n_secondary=n,
                            primary_angle_deg=45, secondary_angle_deg=-45,
                            thickness=th, vane_r=[12, 19],
                            primary_x=[-11, -7], secondary_x=[-5, -1],
                            shroud_r=[20, 24], primary_exit_d=14.0,
                            secondary_exit_r=[8.5, 11],
                            splitter=dict(plate_x=[-7, -5], lip_r=[7, 8.5]),
                            liner_r=[50, 105], dome_x=[-14, 0],
                            dome_slot_r=[102, 105]),
                expect="the flow volume of a liner sector with one double "
                       "(radial-radial, counter-rotating) swirler: revolve "
                       "about X + the swirler's passage about its own "
                       "axis (shroud, two vane gaps either side of a "
                       "splitter, round primary exit and annular secondary "
                       "exit) from which two rows of 10 flat vanes are "
                       "missing, +45 and -45 deg: two patterns N=10 about "
                       "the swirler's axis; then the 45 deg sector")


@case("M")
def flowvol_swirler_axial_slots():
    n, ang, w, rs = 8, 40.0, 2.4, 76.0
    ring = rev([(-10, 6), (-2, 6), (-2, 16), (-10, 16)])
    slot = cq.Solid.makeBox(40, 10, w, V(-20, -5, -w / 2))
    slot = slot.rotate(O, V(0, 1, 0), ang).translate(V(-6, 8, 0))
    metal = cut(ring, polar(slot, n))
    s = _flow_sector(rs, None, [metal])
    return dict(bodies=[("Air", s)],
                params=dict(sector_deg=45, n_full_ring=8, swirler_r=rs,
                            n_slots=n, slot_angle_to_axis_deg=ang,
                            slot_width=w, slot_r=[3, 13], ring_r=[6, 16],
                            ring_x=[-10, -2],
                            liner_r=[50, 105]),
                expect="the flow volume of a liner sector round a swirler "
                       "ring with slanted slots: revolve about X, from "
                       "which the ring is missing (a revolve about the "
                       "swirler's own axis) and to which its 8 slots are "
                       "added again (flat-walled, 40 deg to the axis, "
                       "open to the bore, pattern N=8 about the swirler's axis); then the "
                       "45 deg sector")


def _fins(n, hub, tip, x0, x1, thick, lean):
    """Flat fins on a hub about X: a slab through the axis, leaned about
    its radial line, kept to the ring hub..tip between x0 and x1 with a
    slanted leading edge. The first half a step from angle 0."""
    slab = cq.Solid.makeBox(60, 40, thick, V(-30, 0, -thick / 2))
    slab = slab.rotate(O, V(0, 1, 0), lean).translate(V((x0 + x1) / 2, 0, 0))
    ring = rev([(x0, hub - 1), (x1, hub - 1), (x1, tip - 0.5),
                (x1 - 2, tip), (x1 - 4, tip), (x0, hub)])
    return polar(common(slab, ring), n, a0=180.0 / n)


def _swirler_air(fr=None, liner=None, n=8, th=1.6, rs=70.0):
    """The air of a 45 degree liner sector from which a swirler is
    missing, all of it turned about the swirler's own axis (parallel to X
    at R = rs): a centre body with n flat fins (fr: their root fillet
    on the hub) and a shroud with a venturi whose flare runs past the two
    liners and, where the sector is wider, turns with an arc into a flat
    dome plate. liner: the radii of the fillets where the dome meets the
    liners, (chamber side, plenum side)."""
    at = V(0, rs, 0)
    hub = rev([(-32, 0), (-32, 4), (-20, 4), (-17, 6), (2, 6), (2, 0)])
    metal = fuse(hub, _fins(n, 6.0, 12.1, -14, -6, th, 0.0))
    if fr:
        metal = fillet(metal, fr, edges_where(
            metal, lambda q: _near(rad(q), 6.0, 0.01) and -14.5 < q.x < -5.5))
    shroud = rev(thicken([(-16, 12), (-8, 12), (-3, 10), (4, 26), (4, 60)],
                         1.2), fil={2: 4.2, 7: 3.0, 3: 6.2, 6: 5.0})
    air = tube(-30, 60, 50.0, 90.0, angle=45.0, start=-22.5)
    s = cut(air, [metal.translate(at), shroud.translate(at)])

    def mid(q):
        # The middle of the dome's sheet at the point's distance from
        # the swirler's axis.
        dz = hypot(q.y - rs, q.z)
        return 3.4 if dz > 26.3 else -3 + (dz - 10) * 7 / 16 - 0.65

    for r, chamber in zip(liner or (), (True, False)):
        # Where the sheet's faces on one side meet the two liners: the
        # plate, the arc and the cone, one chain from side to side.
        def on(q, chamber=chamber):
            return (q.x > mid(q)) == chamber and -4 < q.x < 5.5 \
                and (_near(rad(q), 50.0, 0.01) or _near(rad(q), 90.0, 0.01))
        s = fillet(s, r, edges_where(s, on))
    return s


_SWIRLER_AIR = dict(sector_deg=45, n_full_ring=8, swirler_r=70.0, fins=8,
                    fin_thickness=1.6, hub_r=6,
                    shroud_r=[12, 13.2], venturi_round_r=[3.0, 4.2],
                    dome_round_r=[5.0, 6.2], liner_r=[50, 90])


@case("M")
def flowvol_swirler_rounded():
    fr = 0.4
    return dict(bodies=[("Air", _swirler_air(fr=fr))],
                params=dict(_SWIRLER_AIR, root_fillet_r=fr),
                expect="the flow volume of a liner sector from which a "
                       "swirler is missing: a centre body with 8 flat "
                       "fins (pattern N=8 about the swirler's own axis, "
                       "root fillet R=0.4 on the hub in the pattern) and "
                       "its shroud with a venturi and a dome plate (turned "
                       "about the swirler's axis, the arcs R=5 and R=6.2 "
                       "between flare and plate cut into pieces by the "
                       "liners: arcs of that outline); then the 45 deg "
                       "sector")


@case("M")
def flowvol_dome_rounded():
    return dict(bodies=[("Air", _swirler_air(liner=(1.0, 2.0)))],
                params=dict(_SWIRLER_AIR,
                            fillet_r=dict(chamber_side=1.0, plenum_side=2.0)),
                expect="as flowvol_swirler_rounded without the fins' "
                       "fillets + fillets R=1 (chamber side) and R=2 "
                       "(plenum side) where the dome meets the two liners: "
                       "each runs from one side of the sector to the other "
                       "over the plate, the arc about the swirler's axis "
                       "and the flare")


@case("M")
def flowvol_swirler_dome_rounded():
    fr = 0.4
    return dict(bodies=[("Air", _swirler_air(fr=fr, liner=(1.0, 2.0)))],
                params=dict(_SWIRLER_AIR, root_fillet_r=fr,
                            fillet_r=dict(chamber_side=1.0, plenum_side=2.0)),
                expect="flowvol_swirler_rounded and flowvol_dome_rounded "
                       "in one: the fins' root fillets R=0.4 in the fins' "
                       "pattern, the arcs R=5 and R=6.2 in the swirler's "
                       "outline, the fillets R=1 and R=2 over them where "
                       "the dome meets the liners")


@case("M")
def flowvol_jet_fillets():
    n, d, fr = 24, 4.0, 0.6
    inner = tube(-20, 40, 50.0, 80.0, angle=45.0, start=-22.5)
    outer = tube(-20, 40, 83.0, 95.0, angle=45.0, start=-22.5)
    jets = [cyl((10, 79, 0), (0, 1, 0), d, 5.0).rotate(O, XA, a)
            for a in (-15.0, 0.0, 15.0)]
    s = fuse(inner, [outer] + jets)
    s = fillet(s, fr, edges_where(
        s, lambda q: (_near(rad(q), 80.0, 0.05) or _near(rad(q), 83.0, 0.05))
        and 7 < q.x < 13))
    return dict(bodies=[("Air", s)],
                params=dict(sector_deg=45, n=n, d=d, x=10, wall_r=[80, 83],
                            fillet_r=fr, fillet_ends="both walls"),
                expect="the flow volume of a liner sector and the annulus "
                       "outside it, joined by a row of jets (the air in "
                       "the wall's holes, D=4, N=24 in the full ring, 3 "
                       "in the sector) whose two ends are rounded R=0.6 "
                       "(the holes' rounded rims): the fillets in the "
                       "row's pattern")


# ------------------------------------------------- rows, jets, drillings
# Placements and drillings the classes above have none of: linear rows and
# a grid on a pushed base, the holes of a wall as round bars of fluid,
# drillings that meet in one lump.

@case("F")
def plate_hole_rows():
    """A plate with a row of five holes and a grid of three by two."""
    s = cq.Solid.makeBox(90, 50, 6, V(20, 30, -3))
    tools = [cyl((30 + 12 * i, 40, -4), (0, 0, 1), 5.0, 8) for i in range(5)]
    tools += [cyl((40 + 10 * i, 58 + 8 * j, -4), (0, 0, 1), 3.0, 8)
              for i in range(3) for j in range(2)]
    s = cut(s, tools)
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
    tools = [cyl((9, 100, -12 + 12 * i), (1, 0, 0), 4.0, 7) for i in range(3)]
    tools += [cyl((24 + 11 * i, 79, 0), (0, 1, 0), 5.0, 7) for i in range(4)]
    s = cut(s, tools)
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
    gas = rev([(0, 0), (100, 0), (100, 40), (0, 40)])
    plenum = tube(-10, 100, 42, 55)
    jets = polar(cyl((30, 39, 0), (0, 1, 0), 6.0, 4), 8)
    jets += polar(cyl((60, 39, 0), (0, 1, 0), 2.5, 4), 24, a0=7.5)
    s = fuse(gas, [plenum] + jets)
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
    s = rev([(0, 0), (60, 0), (60, 20), (0, 20)])
    tools = [cyl((0, 10, 0), (1, 0, 0), 5.0, 40, back=1),
             cyl((30, 10, 0), (0, 1, 0), 4.0, 11)]
    s = cut(s, tools)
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
    s = rev([(0, 0), (60, 0), (60, 25), (0, 25)])
    tip = 3.0 / tan(radians(59))
    drill = rev([(0, 0), (35, 0), (35 + tip, 0), (35, 3), (0, 3)][0:1]
                   + [(35 + tip, 0), (35, 3), (-1, 3), (-1, 0)]).translate(V(0, 12, 0))
    a = radians(50)
    tools = [drill,
             cyl((20, 12, 0), (0, 1, 0), 3.0, 14),
             cyl((30, 12, 0), (cos(a), sin(a), 0), 4.0, 22, back=1.0)]
    s = cut(s, tools)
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
    tools = [cyl((-1, 15, 15), (1, 0, 0), 6.0, 42),
             cyl((20, -1, 15), (0, 1, 0), 4.0, 16)]
    s = cut(s, tools)
    return dict(bodies=[("Manifold", s)],
                params=dict(size=[40, 30, 30], main_d=6.0, branch_d=4.0),
                expect="extrude of a rectangle + through hole D=6 along X + "
                       "hole D=4 along Y that meets it")


# ---------------------------------------------------------- test sections

def _injector_slots(n, x0, x1, r_in, r_out, width, offset, nick=None):
    """Flat-walled slots through the wall of an injector's tip about X:
    boxes from x0 to x1, `width` wide, their middle `offset` beside the
    radial line, from inside r_in to beyond r_out. nick: the radius at
    which one wall has a nick 0.004 mm long and 0.002 mm deep, drawn as
    a spline, as two features that met a hair apart leave it: a sliver
    of a free-form face in every slot."""
    lo, hi, far = offset - width / 2, offset + width / 2, r_out + 3.0
    if nick is None:
        box = cq.Solid.makeBox(x1 - x0, far - r_in, width, V(x0, r_in, lo))
        return polar(box, n)
    e = 0.002
    pts = [V(x0, r_in, lo), V(x0, far, lo), V(x0, far, hi),
           V(x0, nick + e, hi), V(x0, nick - e, hi), V(x0, r_in, hi)]
    edges = [cq.Edge.makeLine(pts[i], pts[(i + 1) % 6]) for i in range(6)]
    edges[3] = cq.Edge.makeSpline([pts[3], V(x0, nick, hi + e), pts[4]])
    wire = cq.Wire.assembleEdges(edges)
    return polar(cq.Solid.extrudeLinear(wire, [], V(x1 - x0, 0, 0)), n)


def _duct(x0, x1, y, z, at=(0.0, 0.0)):
    """A rectangular duct along X, y wide and z high, centred on `at`."""
    return cq.Solid.makeBox(x1 - x0, y, z,
                            V(x0, at[0] - y / 2, at[1] - z / 2))


@case("M")
def flowvol_test_section():
    w, n_tip, n_wall = 130.0, 8, 12
    plenum = cut(_duct(-150, 0, w, w), tube(-2, 0, 0, 22))
    chamber = cut(_duct(6, 90, w, w), tube(6, 24, 0, 18))
    inlet = rev([(-230, 0), (-230, 20), (-175, 20), (-150, 40), (-150, 0)])
    # The injector's passages: a bore that widens into a cavity in the
    # tip, and an annulus round it that ends in the wall.
    core = rev([(-2, 0), (-2, 5), (12, 5), (14, 10), (20, 10), (20, 0)])
    annulus = tube(-2, 9, 12, 15)
    slots = _injector_slots(n_tip, 15, 19, 8, 18, 2.5, 4.25) + \
        _injector_slots(n_wall, 6, 9, 13.5, 18, 2.0, 3.0, nick=16.5)
    s = fuse(plenum, [inlet, chamber, core, annulus] + slots)
    return dict(bodies=[("Air", s)],
                params=dict(duct=[w, w], plenum_x=[-150, 0], wall_x=[0, 6],
                            chamber_x=[6, 90], land=dict(r=22, x=[-2, 0]),
                            inlet=dict(pipe_d=40, pipe_x=[-230, -175],
                                       cone_x=[-175, -150], cone_d=80),
                            tip=dict(r=18, x=[6, 24]), bore_d=10,
                            cavity=dict(r=10, x=[14, 20]),
                            annulus_r=[12, 15], n_tip_slots=n_tip,
                            tip_slot=dict(x=[15, 19], width=2.5, offset=4.25),
                            n_wall_slots=n_wall,
                            wall_slot=dict(x=[6, 9], width=2.0, offset=3.0,
                                           sliver_at_r=16.5)),
                expect="the flow volume of a test section: a square duct "
                       "pushed along X from the plenum's start to the "
                       "chamber's end; the inlet pipe and its cone, a "
                       "revolve joined on the duct's end; the wall "
                       "between plenum and chamber with the injector "
                       "that stands in the chamber, one body turned about "
                       "X and cut from the duct, from which the slots of "
                       "the tip (pattern N=8) and of the wall (pattern "
                       "N=12) are missing: flat-walled, pushed along X. "
                       "A wall of each of the 12 has a sliver of a "
                       "free-form face (0.004 mm long), which is no wall "
                       "of the slot's outline")


@case("M")
def flowvol_test_section_stack():
    y, z, n, at = 100.0, 70.0, 6, (10.0, 0.0)
    move = V(0, at[0], at[1])
    plenum = _duct(-120, 0, y, z)
    chamber = cut(_duct(5, 100, y, z), tube(5, 20, 0, 14).translate(move))
    core = rev([(0, 0), (0, 6), (10, 6), (10, 9), (16, 9), (16, 0)])
    slots = _injector_slots(n, 11, 15, 7, 14, 3.0, 3.5)
    stack = cyl((60, y / 2 - 1, 0), (0, 1, 0), 24, 41)
    s = fuse(plenum, [chamber, stack] +
             [p.translate(move) for p in [core] + slots])
    return dict(bodies=[("Air", s)],
                params=dict(duct=[y, z], plenum_x=[-120, 0], wall_x=[0, 5],
                            chamber_x=[5, 100], injector_at=list(at),
                            tip=dict(r=14, x=[5, 20]), bore_d=12,
                            cavity=dict(r=9, x=[10, 16]), n_slots=n,
                            slot=dict(x=[11, 15], width=3.0, offset=3.5),
                            stack=dict(d=24, x=60, h=40)),
                expect="the flow volume of a test section with a stack: a "
                       "rectangular duct pushed along X; the wall with an "
                       "injector beside the duct's middle, one body "
                       "turned about the injector's own axis and cut from "
                       "the duct, from which 6 flat-walled slots are "
                       "missing (pattern N=6 about that axis); the stack, "
                       "a round boss D=24 on the chamber's side along Y")


# --------------------------------------------------------- Z. assemblies

def _reverse_flow(sector):
    """Reverse-flow annular combustor, 8 injectors: full ring or the
    45 deg periodic sector about angle 0."""
    n = 8
    kw = dict(angle=45.0, start=-22.5) if sector else {}

    def pat(tool, m, a0=0.0):
        angs = []
        for i in range(m):
            a = (a0 + 360.0 * i / m + 180.0) % 360.0 - 180.0
            if not sector or abs(a) <= 22.5 + 1e-9:
                angs.append(a)
        return polar(tool, angles=sorted(angs))

    def row(x, r, d, m, a0=0.0, tilt=90.0):
        return pat(hole_tools(x, r, d, 1, tilt=tilt)[0], m, a0)

    # liners with the 180 deg turn at the rear
    fo = face_of(W("XY").moveTo(6, 135).lineTo(90, 135)
                 .threePointArc((140, 85), (90, 35)).lineTo(80, 35)
                 .lineTo(80, 33.8).lineTo(90, 33.8)
                 .threePointArc((141.2, 85), (90, 136.2)).lineTo(6, 136.2).close())
    lo = rev(fo, **kw)
    tools = row(35, 135.6, 6.0, 16) + row(62, 135.6, 9.0, 16, 11.25)
    for i in range(3):
        tools += row(14 + 5.0 * i, 135.6, 1.0, 48, 1.875 + 3.75 * (i % 2), 30.0)
    lo = cut(lo, tools)
    lo = add_boss(lo, 48, 135.6, 136.2, 10.0, 14.0, 6.0, 9.0, 1.0,
                  under([(0, 135.6), (95, 135.6)]))
    fi = face_of(W("XY").moveTo(6, 100).lineTo(90, 100)
                 .threePointArc((105, 85), (90, 70)).lineTo(80, 70)
                 .lineTo(80, 71.2).lineTo(90, 71.2)
                 .threePointArc((103.8, 85), (90, 98.8)).lineTo(6, 98.8).close())
    li = cut(rev(fi, **kw),
             row(35, 99.4, 5.0, 16) + row(62, 99.4, 8.0, 16, 11.25))
    # dome with seats
    rs = 117.5
    dome = _dome_u(101.2, 133.8, 1.2, 3.0, 14, **kw)
    dome = fuse(dome, pat(cyl((-4, rs, 0), (1, 0, 0), 25.0, 4.6), n))
    dome = cut(dome, pat(cyl((-6, rs, 0), (1, 0, 0), 20.0, 10), n))
    defl = _deflector(rs, 102.0, 133.0, 5.0, 10.0, 1.5, 3.5)
    sw = fuse(tube(-14, -12, 3, 12),
              [tube(-6, -4, 10, 12)] + radial_vanes(8, 7.5, 11.2, -13, -5, 1.0, 45.0))
    sw = sw.translate(V(0, rs, 0))
    # casing: flange in front, closed at the rear, bosses
    cas = rev([(-30, 150), (150, 150), (150, 20), (152.5, 20), (152.5, 152.5),
               (-25, 152.5), (-25, 165), (-30, 165)], {5: 2.5}, **kw)
    cas = cut(cas, pat(cyl((-31, 158.5, 0), (1, 0, 0), 6.0, 7), 24, 7.5))
    inner = under([(-31, 151.25), (140, 151.25)])
    for a in ([0.0] if sector else [360.0 * i / n for i in range(n)]):
        cas = add_boss(cas, -10, 151.25, 152.5, a, 24.0, 9.0, 14.0, 2.0, inner)
    cas = add_boss(cas, 48, 151.25, 152.5, 10.0, 16.0, 8.0, 10.0, 1.5, inner)
    # pre-diffuser with struts
    dfi = rev(thicken([(-35, 112), (-75, 120)], 2.0), **kw)
    dfo = rev(thicken([(-75, 135), (-35, 143)], 2.0), **kw)
    region = rev([(-76, 119.2), (-34, 110.8), (-34, 144.2), (-76, 135.8)])
    st = common(radial_prism(naca(22, 0.20).translate(V(-66, 0, 0)), 100, 155),
                region)
    dif = fuse(dfi, [dfo] + pat(st, n))
    bodies = [("Casing", cas), ("Diffuser", dif), ("Liner_Outer", lo),
              ("Liner_Inner", li), ("Dome", dome)]
    if sector:
        bodies += [("Deflector", defl), ("Swirler", sw)]
    else:
        bodies += [("Deflector_%d" % (i + 1), b) for i, b in enumerate(polar(defl, n))]
        bodies += [("Swirler_%d" % (i + 1), b) for i, b in enumerate(polar(sw, n))]
    params = dict(
        injectors=n, sector_deg=45 if sector else 360,
        liner_outer=dict(r=[135, 136.2], x=[6, 90], turn_centre=[90, 85],
                         turn_r=[50, 51.2], exit_r=35,
                         primary=dict(n=16, d=6.0, x=35),
                         dilution=dict(n=16, d=9.0, x=62, a0_deg=11.25),
                         effusion=dict(rows=3, n=48, d=1.0, x_first=14,
                                       x_pitch=5, tilt_from_wall_deg=30,
                                       a0_deg=[1.875, 5.625, 1.875]),
                         igniter_boss=dict(x=48, angle_deg=10, d=14.0,
                                           hole_d=9.0, top_r=141.6,
                                           foot_fillet_r=1.0)),
        liner_inner=dict(r=[98.8, 100], x=[6, 90], turn_r=[13.8, 15],
                         exit_r=70, primary=dict(n=16, d=5.0, x=35),
                         dilution=dict(n=16, d=8.0, x=62, a0_deg=11.25)),
        dome=dict(r=[100, 135], wall=1.2, rounding_r=3.0, leg_x=14,
                  seat_r=rs, opening_d=20.0, collar_d=25.0, collar_x=[-4, 0]),
        deflector=dict(sector_deg=43, r=[102, 133], x=[5, 6.5],
                       opening_d=20.0, lip_end_x=14,
                       lip_end_r_about_seat=[13.5, 15]),
        swirler=dict(axis_r=rs, vanes=8, vane_angle_deg=45, thickness=1.0,
                     vane_r=[7.5, 11.2], x=[-14, -4], ro=12, exit_r=10),
        casing=dict(r=[150, 152.5], x=[-30, 152.5], rear_wall_ri=20,
                    flange_ro=165, flange_x=[-30, -25], foot_fillet_r=2.5,
                    bolts=dict(n=24, d=6.0, r=158.5, a0_deg=7.5),
                    injector_boss=dict(n=n, x=-10, d=24.0, hole_d=14.0,
                                       top_r=160.25, foot_fillet_r=2.0),
                    igniter_boss=dict(x=48, angle_deg=10, d=16.0, hole_d=10.0,
                                      top_r=159.25, foot_fillet_r=1.5)),
        diffuser=dict(x=[-75, -35], inner_r=[120, 112], outer_r=[135, 143],
                      wall=2, struts=n, section="NACA 0020", chord=22,
                      strut_x=[-66, -44]))
    return bodies, params


def _pin_plate(n, pitch, chord, stag, h, t):
    plate = cq.Solid.makeBox(60, 24, t, V(0, 0, 0))
    f = naca(chord, 0.2, 0.03).translate(V(-chord / 2, 0, 0))
    f = f.rotate(O, V(0, 0, 1), stag)
    pin = cq.Solid.extrudeLinear(f.outerWire(), [], V(0, 0, h + 1))
    pins = [pin.translate(V(8 + pitch * i, 12, t - 1)) for i in range(n)]
    return fuse(plate, pins).translate(V(15, -40, 25))


@case("M")
def plate_aerofoil_pins():
    n, pitch, chord, stag, h, t = 5, 11.0, 8.0, 25.0, 5.0, 8.0
    s = _pin_plate(n, pitch, chord, stag, h, t)
    return dict(bodies=[("Plate", s)],
                params=dict(n=n, pitch=pitch, section="NACA 3420, blunt "
                            "trailing edge", chord=chord, stagger_deg=stag,
                            pin_height=h, plate=[60, 24, t],
                            placed_at=[15, -40, 25]),
                expect="no turned base: extrude of a rectangle + aerofoil "
                       "pin: spline section extruded 5, row of 5 at pitch 11",
                note="free-form on a pushed base")


@case("M")
def plate_aerofoil_pins_tall():
    n, pitch, chord, stag, h, t = 5, 11.0, 8.0, 25.0, 6.0, 4.0
    s = _pin_plate(n, pitch, chord, stag, h, t)
    return dict(bodies=[("Plate", s)],
                params=dict(n=n, pitch=pitch, section="NACA 3420, blunt "
                            "trailing edge", chord=chord, stagger_deg=stag,
                            pin_height=h, plate=[60, 24, t],
                            placed_at=[15, -40, 25]),
                expect="no turned base: extrude of a rectangle + aerofoil "
                       "pin: spline section extruded 6, row of 5 at pitch 11",
                note="free-form on a pushed base; the pins are taller than "
                     "the plate is thick")


@case("M")
def blade_single_twisted():
    radii, stag, chords = [0.0, 20.0, 40.0], [10.0, 25.0, 40.0], [20, 17, 14]
    s = _twisted_vane(radii, stag, chords).translate(V(30, 10, -5))
    return dict(bodies=[("Blade", s)],
                params=dict(section="NACA 4412, blunt trailing edge",
                            section_heights=radii, stagger_deg=stag,
                            chords=chords, placed_at=[30, 10, -5]),
                expect="no base: one loft through three aerofoil sections, "
                       "turned and scaled along the height",
                note="free-form, one solid")


@case("M")
def transition_round_to_rect():
    def duct(r, w, h, c):
        a = cq.Wire.assembleEdges([cq.Edge.makeCircle(r, O, V(0, 0, 1))])
        b = W("XY").workplane(offset=40).rect(w, h).val()
        b = b.fillet2D(c, b.Vertices())
        return cq.Solid.makeLoft([a, b])
    s = cut(duct(20, 50, 30, 6), duct(18, 46, 26, 4))
    s = s.rotate(O, V(0, 1, 0), 90).translate(V(12, 0, 30))
    return dict(bodies=[("Duct", s)],
                params=dict(round_r=[18, 20], rect_outer=[50, 30],
                            rect_corner_r=[4, 6], wall=2, length=40,
                            placed_at=[12, 0, 30]),
                expect="no turned base: loft from a circle to a rounded "
                       "rectangle, hollow with a wall of 2",
                note="free-form, one solid")


@case("Z")
def assy_reverse_flow_sector_45():
    bodies, params = _reverse_flow(True)
    return dict(bodies=bodies, params=params,
                expect="7 bodies, each a full-ring feature tree cut to the "
                       "45 deg sector last: casing (revolve, flange bolt "
                       "pattern N=24 with half holes at the cuts, injector "
                       "boss pattern N=8, 1 igniter boss, foot fillets), "
                       "diffuser (two walls + radial aerofoil strut N=8), "
                       "liners (revolve with 180 deg turn; hole rows N=16; "
                       "outer: 3 inclined effusion rows N=48 and an igniter "
                       "boss), dome (seat pattern N=8), deflector, swirler "
                       "(8 flat vanes about its own axis)")


@case("Z")
def assy_reverse_flow_full():
    bodies, params = _reverse_flow(False)
    return dict(bodies=bodies, params=params,
                expect="21 bodies: casing, diffuser, two liners, dome, 8 "
                       "equal deflectors and 8 equal swirlers (each made "
                       "once and patterned round X); features as in "
                       "assy_reverse_flow_sector_45 without the sector cut")


@case("Z")
def assy_dome_module_sector():
    rs = 77.5
    dome = sector_one_swirler()["bodies"][0][1]
    back = tube(-17, -15, 9, 17)
    front = rev([(-9, 12.7), (3, 12.7), (3, 13.9), (-7, 13.9), (-7, 17), (-9, 17)])
    sw = fuse(back, [front] + radial_vanes(10, 13.0, 16.2, -16, -8, 1.0, 45.0))
    sw = sw.translate(V(0, rs, 0))
    fer = ferrule_anti_rotation_tabs()["bodies"][0][1]
    fer = fer.rotate(O, V(0, 1, 0), 180).translate(V(-17, rs, 0))
    defl = _deflector(rs, 51.0, 104.0, 10.0, 15.0, 2.0)
    inj = _injector().rotate(O, V(0, 0, 1), 180).translate(V(-8, rs, 0))
    return dict(bodies=[("Dome", dome), ("Swirler", sw), ("Ferrule", fer),
                        ("Deflector", defl), ("Injector", inj)],
                params=dict(sector_deg=45, injector_axis_r=rs,
                            dome="as sector_one_swirler",
                            swirler=dict(vanes=10, vane_angle_deg=45,
                                         thickness=1.0, vane_r=[13, 16.2],
                                         x=[-17, 3], ro=17, nozzle_r=[12.7, 13.9]),
                            ferrule="as ferrule_anti_rotation_tabs, turned "
                                    "round, flange at X=-17",
                            deflector=dict(r=[51, 104], x=[10, 12],
                                           opening_d=30.0),
                            injector="as injector_body, about the line "
                                     "parallel to X at R=77.5, tip at X=-8"),
                expect="5 bodies about the injector axis (parallel to X at "
                       "R=77.5): dome sector with seat, radial swirler "
                       "with nozzle, ferrule with tabs, deflector with "
                       "flared lip, injector with hexagon and feed arm")


@case("Z")
def assy_straight_annular_full():
    n = 12
    # outer liner: louvre step, feed holes, primary row, plunged dilution
    lo = rev([(0, 120), (40, 120), (40, 121.5), (28, 121.5), (28, 125),
              (110, 125), (110, 126.5), (26, 126.5), (26, 121.5), (0, 121.5)])
    rc = 6.0
    collar = cyl((85, 121, 0), (0, 1, 0), 2 * rc,
                 sqrt(125.75 ** 2 - rc ** 2) - 121)
    lo = fuse(lo, polar(collar, n))
    lo = cut(lo, polar(cyl((24, 123.25, 0), (1, 0, 0), 2.0, 6), 60)
             + hole_tools(60, 125.75, 5.0, 24)
             + hole_tools(85, 125.75, 10.0, n, half=12))
    li = cut(tube(0, 110, 80, 81.5),
             hole_tools(60, 80.75, 4.0, 24) + hole_tools(85, 80.75, 8.0, n))
    rs = 100.75
    dome = _dome_u(83.0, 118.5, 1.5, 6.0, 18).translate(V(-10, 0, 0))
    dome = fuse(dome, polar(cyl((-15, rs, 0), (1, 0, 0), 22.0, 5.75), n))
    dome = cut(dome, polar(cyl((-17, rs, 0), (1, 0, 0), 18.0, 10), n))
    co = rev([(-8, 121.5), (-31.5, 121.5), (-31.5, 108), (-30, 108),
              (-30, 120), (-8, 120)], {1: 11.5, 4: 10.0})
    ci = rev([(-8, 80), (-8, 81.5), (-30, 81.5), (-30, 93.5), (-31.5, 93.5),
              (-31.5, 80)], {5: 11.5, 2: 10.0})
    cas = rev([(-80, 150), (130, 150), (130, 168), (125, 168), (125, 152.5),
               (-75, 152.5), (-75, 168), (-80, 168)], {4: 2.5, 5: 2.5})
    cas = cut(cas, _bolts(160, 6.0, 36, x0=-81, ln=7)
              + _bolts(160, 6.0, 36, x0=124, ln=7))
    inner = under([(-81, 151.25), (131, 151.25)])
    for i in range(n):
        cas = add_boss(cas, -20, 151.25, 152.5, 360.0 * i / n, 22.0, 9.0, 13.0,
                       2.0, inner)
    for a in (15.0, 195.0):
        cas = add_boss(cas, 30, 151.25, 152.5, a, 16.0, 8.0, 10.0, 1.5, inner)
    pad = radial_prism(W("XY").center(85, 0).polygon(6, 14 / cos(radians(30))),
                       150.3, 158)
    cas = fuse(cas, rotx(pad, 45.0))
    cas = cut(cas, rotx(cyl((85, 145, 0), (0, 1, 0), 6.0, 20), 45.0))
    pts = [(-80, 50), (130, 50), (130, 52.5)]
    for x in (90, 25, -40):
        pts += [(x + 3, 52.5), (x + 3, 58), (x, 58), (x, 52.5)]
    pts.append((-80, 52.5))
    casi = rev(pts)
    dfi = rev(thicken([(-40, 88), (-75, 95)], 2.0))
    dfo = rev(thicken([(-75, 106), (-40, 114)], 2.0))
    region = rev([(-76, 94.2), (-39, 86.8), (-39, 115.2), (-76, 106.8)])
    st = common(radial_prism(naca(20, 0.20).translate(V(-68, 0, 0)), 75, 125),
                region)
    dif = fuse(dfi, [dfo] + polar(st, n))
    so = rev([(125, 123), (105, 123), (105, 124.4), (116, 124.4), (116, 127.1),
              (105, 127.1), (105, 128.5), (125, 128.5)])
    si = rev([(125, 78), (105, 78), (105, 79.4), (116, 79.4), (116, 82.1),
              (105, 82.1), (105, 83.5), (125, 83.5)])
    bodies = [("Casing_Outer", cas), ("Casing_Inner", casi), ("Diffuser", dif),
              ("Cowl_Outer", co), ("Cowl_Inner", ci), ("Dome", dome),
              ("Liner_Outer", lo), ("Liner_Inner", li), ("Seal_Outer", so),
              ("Seal_Inner", si)]
    params = dict(
        injectors=n,
        liner_outer=dict(r_up=[120, 121.5], r_down=[125, 126.5], x=[0, 110],
                         lip_x=[28, 40], feed=dict(n=60, d=2.0, r=123.25),
                         primary=dict(n=24, d=5.0, x=60),
                         dilution=dict(n=n, d=10.0, x=85, collar_d=12.0,
                                       collar_to_r=121)),
        liner_inner=dict(r=[80, 81.5], x=[0, 110],
                         primary=dict(n=24, d=4.0, x=60),
                         dilution=dict(n=n, d=8.0, x=85)),
        dome=dict(r=[81.5, 120], wall=1.5, rounding_r=6.0, x=[-10, 8],
                  seat_r=rs, opening_d=18.0, collar_d=22.0, collar_x=[-15, -10]),
        cowls=dict(wall=1.5, bend_r=10.0, nose_x=-31.5, lip_r=[93.5, 108]),
        casing_outer=dict(r=[150, 152.5], x=[-80, 130], flange_ro=168,
                          flange_thickness=5, foot_fillet_r=2.5,
                          bolts=dict(n=36, d=6.0, r=160),
                          injector_boss=dict(n=n, x=-20, d=22.0, hole_d=13.0,
                                             top_r=160.25, foot_fillet_r=2.0),
                          igniter_boss=dict(angles_deg=[15, 195], x=30, d=16.0,
                                            hole_d=10.0, top_r=159.25,
                                            foot_fillet_r=1.5),
                          borescope_pad=dict(x=85, angle_deg=45, hex_af=14,
                                             top_r=158, hole_d=6.0)),
        casing_inner=dict(r=[50, 52.5], x=[-80, 130], ribs=3, rib_width=3,
                          rib_top_r=58, rib_x=[-40, 25, 90]),
        diffuser=dict(x=[-75, -40], inner_r=[95, 88], outer_r=[106, 114],
                      wall=2, struts=n, section="NACA 0020", chord=20,
                      strut_x=[-68, -48]),
        seals=dict(outer_slot_r=[124.4, 127.1], inner_slot_r=[79.4, 82.1],
                   slot_x=[105, 116], x=[105, 125]))
    return dict(bodies=bodies, params=params,
                expect="10 bodies of a straight annular combustor: outer "
                       "casing (two flanges, bolt patterns N=36, injector "
                       "boss pattern N=12, 2 igniter bosses, hexagonal "
                       "borescope pad), inner casing (3 turned ribs), "
                       "diffuser (strut pattern N=12), two cowl lips, dome "
                       "(seat pattern N=12), outer liner (louvre step, "
                       "feed holes N=60, primary N=24, plunged dilution "
                       "N=12), inner liner (two rows), two fishmouth seals")


# ------------------------------------------------------------------ output

def write_step(path, name, bodies, inst):
    """One named product per body, under a root named after the case."""
    from OCP.Interface import Interface_Static
    Interface_Static.SetCVal_s("write.step.schema", "AP214IS")
    assy = cq.Assembly(name=name)
    for bname, s in bodies:
        assy.add(s, name=bname)
    for bname, s, locs in inst:
        for i, loc in enumerate(locs):
            assy.add(s, name="%s_%d" % (bname, i + 1), loc=loc)
    assy.export(path, exportType="STEP")
    # A fixed time stamp keeps the file the same from run to run.
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    text = re.sub(r"'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d'", "'2000-01-01T00:00:00'",
                  text, count=1)
    # The writer numbers occurrences with a counter that lives as long as
    # the process: number them per file (and undo the line wrap, which
    # depends on the number's length).
    count = iter(range(1, 1 << 30))
    text = re.sub(
        r"NEXT_ASSEMBLY_USAGE_OCCURRENCE\('\d+',(.*?)\);",
        lambda m: "NEXT_ASSEMBLY_USAGE_OCCURRENCE('%d',%s);" % (
            next(count), re.sub(r"\n\s*", "", m.group(1))),
        text, flags=re.S)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def vol(s):
    """Volume by adaptive integration (the kernel's default, Shape.Volume,
    is wrong by up to 2 % on walls with many small holes), checked by a
    second integrator: on faces pushed from B-splines (NACA sections) the
    adaptive integration is wrong by 1 to 4 %, and Gauss-Kronrod is right
    (README.md, "Volumes"). Where the two differ by more than 1e-4 the
    Gauss-Kronrod value is taken; below that the adaptive one is the
    finer."""
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(s.wrapped, g, 1e-8, True, False)
    adaptive = g.Mass()
    g = GProp_GProps()
    BRepGProp.VolumePropertiesGK_s(s.wrapped, g, 1e-6, False, False, False,
                                   False, False)
    kronrod = g.Mass()
    if kronrod > 0 and abs(adaptive - kronrod) > 1e-4 * kronrod:
        return kronrod
    return adaptive


def read_volumes(path):
    shp = cq.importers.importStep(path)
    return sorted(vol(s) for o in shp.vals() for s in o.Solids())


def run_case(arg):
    name, out = arg
    cls, fn = CASES[name]
    t0 = time.time()
    try:
        res = fn()
        bodies = res.get("bodies", [])
        inst = res.get("inst", [])
        rows, placed = [], []
        for bname, s in bodies:
            placed.append((bname, s))
        for bname, s, locs in inst:
            for i, loc in enumerate(locs):
                placed.append(("%s_%d" % (bname, i + 1), s.located(loc)))
        for bname, s in placed:
            if not isinstance(s, cq.Solid):
                s = solid(s)
            v = vol(s)
            if not s.isValid() or not v > 0:
                raise Skip("body %s is not a valid closed solid" % bname)
            rows.append({"name": bname, "volume_mm3": v,
                         "faces": len(s.Faces())})
        step = os.path.join(out, name + ".step")
        write_step(step, name, bodies, inst)
        got = read_volumes(step)
        want = sorted(r["volume_mm3"] for r in rows)
        if len(got) != len(want):
            raise Skip("STEP holds %d bodies, made %d" % (len(got), len(want)))
        err = max(abs(a - b) / b for a, b in zip(got, want))
        if err > 1e-6:
            raise Skip("STEP volume differs by %.2e" % err)
        truth = {
            "case": name,
            "class": cls,
            "class_name": CLASSES[cls],
            "units": "mm",
            "axis": res.get("axis", {"origin": [0, 0, 0], "dir": [1, 0, 0]}),
            "bodies": rows,
            "volume_total_mm3": sum(want),
            "params": res.get("params", {}),
            "expect": res.get("expect", ""),
            "reimport_volume_error": err,
        }
        if "note" in res:
            truth["note"] = res["note"]
        with open(os.path.join(out, name + ".json"), "w", encoding="utf-8") as fh:
            json.dump(truth, fh, indent=1)
            fh.write("\n")
        return {"case": name, "class": cls, "ok": True, "bodies": len(rows),
                "faces": sum(r["faces"] for r in rows), "volume": sum(want),
                "sec": time.time() - t0}
    except Skip as ex:
        why = str(ex)
    except Exception as ex:  # a kernel error: the case is skipped, not faked
        why = "%s: %s" % (type(ex).__name__, str(ex)[:120])
    for ext in (".step", ".json"):
        p = os.path.join(out, name + ext)
        if os.path.exists(p):
            os.remove(p)
    return {"case": name, "class": cls, "ok": False, "why": why,
            "sec": time.time() - t0}


def check_case(arg):
    """Read a written case again: body count and volumes against its JSON."""
    name, out = arg
    try:
        with open(os.path.join(out, name + ".json"), encoding="utf-8") as fh:
            truth = json.load(fh)
        got = read_volumes(os.path.join(out, name + ".step"))
        want = sorted(b["volume_mm3"] for b in truth["bodies"])
        if len(got) != len(want):
            return name, "bodies %d, JSON %d" % (len(got), len(want))
        err = max(abs(a - b) / b for a, b in zip(got, want))
        return name, None if err <= 1e-6 else "volume differs by %.2e" % err
    except Exception as ex:
        return name, "%s: %s" % (type(ex).__name__, str(ex)[:100])


def write_index(out, rows, total):
    ok = [r for r in rows if r["ok"]]
    bad = [r for r in rows if not r["ok"]]
    lines = ["# Combustor feature corpus", "",
             "Made by `make_corpus.py` (mitcad `core/recognize/corpus`). "
             "%d cases, %d not generated." % (len(ok), len(bad)), "",
             "| case | feature class | bodies | faces | volume mm³ |",
             "|---|---|---:|---:|---:|"]
    for r in sorted(ok, key=lambda r: (r["class"], r["case"])):
        lines.append("| %s | %s. %s | %d | %d | %.3f |" % (
            r["case"], r["class"], CLASSES[r["class"]], r["bodies"],
            r["faces"], r["volume"]))
    lines += ["", "## Not generated", ""]
    if bad:
        lines += ["| case | feature class | reason |", "|---|---|---|"]
        for r in sorted(bad, key=lambda r: (r["class"], r["case"])):
            lines.append("| %s | %s. %s | %s |" % (
                r["case"], r["class"], CLASSES[r["class"]],
                r["why"].replace("|", "/").replace("\n", " ")))
    else:
        lines.append("None.")
    lines.append("")
    with open(os.path.join(out, "INDEX.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="/home/user/corpus", help="output folder")
    ap.add_argument("--only", action="append",
                    help="make only this case (may be given more than once)")
    ap.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    ap.add_argument("--list", action="store_true", help="list the cases")
    ap.add_argument("--check", action="store_true",
                    help="make nothing: read the STEP files in --out again "
                         "and compare them with their JSON")
    a = ap.parse_args()
    if a.list:
        for n, (c, _) in sorted(CASES.items(), key=lambda kv: (kv[1][0], kv[0])):
            print(c, n)
        return 0
    names = sorted(CASES)
    if a.only:
        miss = [n for n in a.only if n not in CASES]
        if miss:
            sys.exit("unknown case: %s" % ", ".join(miss))
        names = a.only
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    args = [(n, a.out) for n in names]
    work = check_case if a.check else run_case
    if a.jobs > 1 and len(args) > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(a.jobs) as pool:
            rows = list(pool.imap_unordered(work, args, chunksize=1))
    else:
        rows = [work(x) for x in args]
    if a.check:
        bad = sorted(r for r in rows if r[1])
        for name, why in bad:
            print("BAD  %-40s %s" % (name, why))
        print("%d files read again, %d differ, %.1f s" % (
            len(rows), len(bad), time.time() - t0))
        return 1 if bad else 0
    rows.sort(key=lambda r: r["case"])
    for r in rows:
        if r["ok"]:
            print("ok   %-40s %3d bodies %5d faces %8.1fs" % (
                r["case"], r["bodies"], r["faces"], r["sec"]))
        else:
            print("SKIP %-40s %s" % (r["case"], r["why"]))
    total = time.time() - t0
    if not a.only:
        write_index(a.out, rows, total)
    print("%d cases, %d skipped, %.1f s" % (
        sum(r["ok"] for r in rows), sum(not r["ok"] for r in rows), total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
