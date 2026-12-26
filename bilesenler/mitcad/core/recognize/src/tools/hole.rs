// SPDX-License-Identifier: MIT
//! Round holes and pins: a pipe along a line.

use std::f64::consts::TAU;

use serde_json::json;

use crate::arrangement::{P2, Segment, dist};
use crate::build::{Builder, positive_angle};
use crate::geom::{
    ANGULAR, Axis, Face, LINEAR, Surface, Vec3, add, cross, dot, mul, norm, sub, unit,
};
use crate::lab::Lab;
use crate::plan::bench::Bench;
use crate::plan::lumps::Lump;
use crate::plan::profile::{Plane, Profile, plain_sketch, tidy};
use crate::turned::{Frame, face_samples};

use super::{Facts, Proposal, Recogniser, Seat, Seeds, Tool, ToolKind};

/// A round hole or pin: a line in the plane through the axis at `angle`,
/// `offset` beside it.
#[derive(Debug, Clone, Copy)]
pub struct Hole {
    pub diameter: f64,
    pub angle: f64,
    pub offset: f64,
    /// Where the line crosses radius 0, or for a line along the axis the
    /// point at position 0: (position, radius).
    pub foot: P2,
    /// The line's direction in (position, radius).
    pub dir: P2,
    /// Its ends, along the direction from the foot.
    pub from: f64,
    pub to: f64,
    /// At a slant through a wall that is along the axis: its angles are
    /// named from the wall (`_Incline`, `_Swing`).
    pub slanted: bool,
}

impl Hole {
    /// The angle between the line and the wall along the axis at a point
    /// of the line (in its plane's coordinates), and how far the line is
    /// swung about the wall's normal there, from the axis' direction.
    pub fn slant(&self, at: P2) -> (f64, f64) {
        let radius = at[1].hypot(self.offset);
        let (along, out) = (self.dir[0], self.dir[1]);
        if self.offset.abs() <= LINEAR {
            // In a plane through the axis: leaning back is past 90 degrees.
            return (out.atan2(along), 0.0);
        }
        (
            (out * at[1] / radius).asin(),
            (-out * self.offset / radius).atan2(along),
        )
    }
    /// How far round the axis the point of the line is from the line's
    /// plane, where the angle of a slanted hole is that of its point.
    pub fn lead(&self, at: P2) -> f64 {
        if self.slanted && self.offset.abs() > LINEAR {
            self.offset.atan2(at[1])
        } else {
            0.0
        }
    }
    pub fn at(&self, t: f64) -> P2 {
        [
            self.foot[0] + self.dir[0] * t,
            self.foot[1] + self.dir[1] * t,
        ]
    }
    pub fn plane(&self, frame: &Frame) -> Plane {
        let f = frame.turned(self.angle);
        Plane {
            origin: add(f.axis.origin, mul(f.side(), self.offset)),
            x: f.axis.dir,
            y: f.zero,
        }
    }
    /// The line in space: the point at 0 along it and its direction.
    pub fn line(&self, frame: &Frame) -> (Vec3, Vec3) {
        let p = self.plane(frame);
        let at = |q: P2| add(p.origin, add(mul(p.x, q[0]), mul(p.y, q[1])));
        let o = at(self.foot);
        (o, sub(at(self.at(1.0)), o))
    }
    pub fn new(line: &Axis, radius: f64, points: &[Vec3], frame: &Frame) -> Self {
        let a = &frame.axis;
        let across = sub(line.dir, mul(a.dir, dot(line.dir, a.dir)));
        let middle = points
            .iter()
            .fold([0.0; 3], |m, p| add(m, mul(*p, 1.0 / points.len() as f64)));
        let ends = |origin: Vec3, dir: Vec3| {
            points
                .iter()
                .map(|p| dot(sub(*p, origin), dir))
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                    (l.min(t), h.max(t))
                })
        };
        if norm(across) < ANGULAR {
            let p = a.sr(line.origin);
            let origin = sub(line.origin, mul(a.dir, p[0]));
            let (from, to) = ends(origin, a.dir);
            let angle = if p[1] < LINEAR {
                0.0
            } else {
                frame.angle(line.origin)
            };
            return Self {
                diameter: 2.0 * radius,
                angle,
                offset: 0.0,
                foot: [0.0, p[1]],
                dir: [1.0, 0.0],
                from,
                to,
                slanted: false,
            };
        }
        let mut dir = line.dir;
        let mut out = unit(across);
        if dot(sub(middle, a.origin), out) < 0.0 {
            dir = mul(dir, -1.0);
            out = mul(out, -1.0);
        }
        let k = dot(dir, out);
        let v = sub(line.origin, a.origin);
        let foot = add(line.origin, mul(dir, -dot(v, out) / k));
        let (from, to) = ends(foot, dir);
        Self {
            diameter: 2.0 * radius,
            angle: frame.angle(add(a.origin, out)),
            offset: dot(sub(foot, a.origin), cross(a.dir, out)),
            foot: [a.sr(foot)[0], 0.0],
            dir: [dot(dir, a.dir), k],
            from,
            to,
            slanted: false,
        }
    }
    /// How far along the axis the other is from this one, where it is the
    /// same hole but for that (and its angle): not for holes along the
    /// axis, which only get longer.
    pub fn shifted(&self, o: &Self) -> Option<f64> {
        let slack = 0.05 * self.diameter;
        ((self.diameter - o.diameter).abs() < 2.0 * LINEAR
            && (self.offset - o.offset).abs() < 2.0 * LINEAR
            && self.dir[1].abs() > ANGULAR
            && dist(self.dir, o.dir) < 5.0 * ANGULAR
            && (self.foot[1] - o.foot[1]).abs() < 5.0 * LINEAR
            && (self.from - o.from).abs() < slack
            && (self.to - o.to).abs() < slack)
            .then_some(o.foot[0] - self.foot[0])
    }
    /// The same hole at another angle about the axis.
    pub fn matches(&self, o: &Self) -> bool {
        (self.diameter - o.diameter).abs() < 2.0 * LINEAR
            && (self.offset - o.offset).abs() < 2.0 * LINEAR
            && dist(self.foot, o.foot) < 5.0 * LINEAR
            && dist(self.dir, o.dir) < 5.0 * ANGULAR
            && self.from < o.to
            && o.from < self.to
    }
}

pub fn hole_body(lab: &mut Lab, hole: &Hole, frame: &Frame) -> Result<Vec<String>, String> {
    let line = Segment::line(hole.at(hole.from), hole.at(hole.to));
    let sketch = plain_sketch(
        lab,
        &hole.plane(frame),
        &Profile {
            curves: vec![line],
            ..Profile::default()
        },
    )?;
    let pipe = json!({"type": "pipe", "path": {"sketch": sketch, "curves": ["c3"]},
                      "size": hole.diameter, "operation": "new_body"});
    Ok(vec![format!("{}.b0", lab.feature("", pipe)?)])
}

/// How far a point is off a surface, with a sign; none for a surface
/// without a form.
fn off(surface: &Surface, p: Vec3) -> Option<f64> {
    Some(match *surface {
        Surface::Plane { origin, normal } => dot(sub(p, origin), normal),
        Surface::Cylinder { axis, radius } => axis.distance(p) - radius,
        Surface::Cone {
            axis,
            at,
            radius,
            half_angle,
        } => {
            let s = dot(sub(p, at), axis.dir);
            (axis.distance(p) - (radius + s * half_angle.tan()).abs()) * half_angle.cos()
        }
        Surface::Sphere { center, radius } => norm(sub(p, center)) - radius,
        Surface::Torus {
            center,
            axis,
            major,
            minor,
        } => {
            let v = sub(p, center);
            let s = dot(v, axis.dir);
            let r = norm(sub(v, mul(axis.dir, s)));
            (r - major).hypot(s) - minor
        }
        Surface::Other => return None,
    })
}

/// Where a line (a point and a unit direction) goes through faces, within
/// the range and a few radii beyond, in their order along it: each place
/// with the tangent of the angle between the line and the face's normal
/// there (times a pipe's radius: how far past the place its rim reaches).
pub fn crossings(
    faces: &[&Face],
    line: &(Vec3, Vec3),
    radius: f64,
    range: (f64, f64),
) -> Vec<(f64, f64)> {
    let (o, d) = *line;
    let at = |t: f64| add(o, mul(d, t));
    let reach = (range.1 - range.0).max(2.0 * radius);
    let (lo, hi) = (range.0 - 2.0 * reach, range.1 + 2.0 * reach);
    const STEPS: usize = 240;
    let mut found: Vec<(f64, f64)> = Vec::new();
    for f in faces {
        let g = |t: f64| off(&f.surface, at(t));
        let mut before: Option<(f64, f64)> = None;
        for k in 0..=STEPS {
            let t = lo + (hi - lo) * k as f64 / STEPS as f64;
            let Some(v) = g(t) else { break };
            if let Some((t0, v0)) = before
                && v0 * v <= 0.0
                && v0 != v
            {
                let (mut a, mut b, mut va) = (t0, t, v0);
                for _ in 0..60 {
                    let c = 0.5 * (a + b);
                    let vc = g(c).unwrap_or(0.0);
                    if va * vc <= 0.0 {
                        b = c;
                    } else {
                        a = c;
                        va = vc;
                    }
                }
                let t = 0.5 * (a + b);
                let p = at(t);
                // On the face, not on the rest of its surface.
                let grow = radius + LINEAR;
                let inside = (0..3).all(|i| p[i] > f.min[i] - grow && p[i] < f.max[i] + grow);
                // The normal, from the surface's fall along three directions.
                let h = 1e-4 * radius.max(1.0);
                let n: Vec3 = std::array::from_fn(|i| {
                    let mut e = [0.0; 3];
                    e[i] = h;
                    let (u, w) = (off(&f.surface, add(p, e)), off(&f.surface, sub(p, e)));
                    u.zip(w).map_or(0.0, |(u, w)| u - w)
                });
                let cos = dot(unit(n), d).abs();
                if inside && cos > 0.05 && !found.iter().any(|x| (x.0 - t).abs() < 1e-6) {
                    found.push((t, (1.0 - cos * cos).max(0.0).sqrt() / cos));
                }
            }
            before = Some((t, v));
        }
    }
    found.sort_by(|a, b| a.0.total_cmp(&b.0));
    found
}

/// The first and the last place a line goes through faces, each with how
/// far past it the rim of a pipe of the radius reaches. None where it goes
/// through fewer than two.
pub fn through(
    faces: &[&Face],
    line: &(Vec3, Vec3),
    radius: f64,
    range: (f64, f64),
) -> Option<((f64, f64), (f64, f64))> {
    let found = crossings(faces, line, radius, range);
    let (first, last) = (*found.first()?, *found.last()?);
    (last.0 - first.0 > LINEAR).then_some(((first.0, radius * first.1), (last.0, radius * last.1)))
}

/// Whether the faces that are not flat are all cylinders about the axis:
/// walls along it.
pub fn along_axis(faces: &[&Face], axis: &Axis) -> bool {
    faces.iter().all(|f| match f.surface {
        Surface::Plane { .. } => true,
        Surface::Cylinder { axis: own, .. } => axis.same_line(own.origin, own.dir),
        _ => false,
    })
}

/// The angle of a run's first place, as a value and its parameter.
pub fn first_angle(b: &mut Builder, seat: &Seat, own: f64) -> Result<(f64, String), String> {
    let a = positive_angle(own + seat.first);
    let pitch = TAU / seat.count as f64;
    let a = if seat.count > 1 {
        a.rem_euclid(pitch)
    } else {
        a
    };
    let a = if (a - pitch).abs() < 1e-6 { 0.0 } else { a };
    let angle = b.angle(
        &format!("{}_Angle", seat.label),
        a,
        "of the first one about the axis",
    )?;
    Ok((a, angle))
}

/// Round holes, each cylinder of the lump one.
pub struct Holes;

impl Recogniser for Holes {
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Result<Option<Proposal>, String> {
        let shape = &lump.shape;
        let mut lines: Vec<(Axis, f64)> = Vec::new();
        let round = own.iter().all(|&i| match shape.faces[i].surface {
            Surface::Cylinder { axis, radius } => {
                if !lines
                    .iter()
                    .any(|(a, r)| a.same_line(axis.origin, axis.dir) && (r - radius).abs() < LINEAR)
                {
                    lines.push((axis, radius));
                }
                true
            }
            _ => false,
        });
        if round && lines.len() <= 4 {
            let mut found = Vec::new();
            let mut measured = 0.0;
            // What the holes of a lump of several make, all together.
            let mut made = 0.0;
            for (line, radius) in &lines {
                let points: Vec<Vec3> = own
                    .iter()
                    .filter(|&&i| matches!(shape.faces[i].surface, Surface::Cylinder { axis, .. } if axis.same_line(line.origin, line.dir)))
                    .flat_map(|&i| face_samples(shape, &shape.faces[i]))
                    .collect();
                let hole = Hole::new(line, *radius, &points, &bench.frame);
                // Past the wall where there is room, else as deep as it is.
                let m = hole.diameter.max(0.2 * (hole.to - hole.from)) * 0.5;
                let s = 0.05 * hole.diameter;
                let mut variants = Vec::new();
                // Where the line goes through the faces the base explains,
                // and how far past it the rim of a slanted hole reaches.
                let walls: Vec<&Face> = shape
                    .faces
                    .iter()
                    .filter(|f| !own.contains(&f.index))
                    .collect();
                let dir = hole.line(&bench.frame);
                let crossed = through(&walls, &dir, *radius, (hole.from, hole.to));
                let hole = Hole {
                    slanted: crossed.is_some_and(|(a, b)| a.1.min(b.1) > 0.05 * radius)
                        && along_axis(&walls, &bench.frame.axis),
                    ..hole
                };
                let longer = |a: f64, b: f64| {
                    Tool::Hole(Hole {
                        from: hole.from - a,
                        to: hole.to + b,
                        ..hole
                    })
                };
                if let Some((a, b)) = crossed {
                    crate::convert::trace(&format!(
                        "    hole D {:.4}: ends {:.4} to {:.4}, through the walls {:.4} (+{:.4}) to {:.4} (+{:.4})",
                        hole.diameter, hole.from, hole.to, a.0, a.1, b.0, b.1
                    ));
                    // A slanted hole is named at the point of its line half
                    // way through the wall's thickness: the tool's middle.
                    let off = |t: f64| (hole.dir[1] * t).hypot(hole.offset);
                    let half = 0.5 * (off(a.0) + off(b.0));
                    let middle = (hole.slanted && half > hole.offset.abs())
                        .then(|| (half * half - hole.offset * hole.offset).sqrt() / hole.dir[1]);
                    let reach = |ka: f64, kb: f64, more: f64| {
                        let (mut from, mut to) = (a.0 - ka * a.1 - more, b.0 + kb * b.1 + more);
                        if let Some(m) = middle.filter(|m| *m > from && *m < to) {
                            let longer = (m - from).max(to - m);
                            (from, to) = (m - longer, m + longer);
                        }
                        Tool::Hole(Hole { from, to, ..hole })
                    };
                    if a.1.max(b.1) > s {
                        variants.push(reach(1.5, 1.5, m));
                        variants.push(reach(1.05, 1.05, s));
                    }
                }
                variants.extend([
                    longer(m, m),
                    longer(s, s),
                    longer(m, 0.0),
                    longer(0.0, m),
                    longer(0.0, 0.0),
                ]);
                if lines.len() == 1 && !partial {
                    if let Some((tool, miss)) = bench.first(lab, variants, lump.volume) {
                        found.push(tool);
                        measured = miss;
                    }
                } else {
                    // Part of a lump: only the material it must not touch.
                    for v in variants {
                        let mark = lab.mark();
                        let wrong = v.kind().trial(lab, &bench.frame).and_then(|t| {
                            let whole = lab.volumes(&t)?;
                            let o = lab.overlaps(&t, &bench.body)?;
                            let wrong = if bench.adds && !partial {
                                whole - o
                            } else if bench.adds {
                                0.0
                            } else {
                                o
                            };
                            if partial || wrong >= 1e-3 * lump.volume {
                                return Ok((wrong, 0.0));
                            }
                            let in_base = lab.overlaps(&t, &bench.base)?;
                            Ok((wrong, if bench.adds { whole - in_base } else { in_base }))
                        });
                        lab.back(mark)?;
                        if let Ok((w, m)) = wrong
                            && w < 1e-3 * lump.volume
                        {
                            made += m;
                            found.push(v);
                            break;
                        }
                    }
                }
            }
            // Holes that together make less than the lump are its ends
            // (a slot's), not the lump.
            let short = lines.len() > 1 && !partial && made < 0.99 * lump.volume;
            if found.len() == lines.len() && !short {
                return Ok(Some(Proposal {
                    tools: found,
                    miss: 0.0,
                    measured,
                }));
            }
        }
        Ok(None)
    }
}

impl ToolKind for Hole {
    fn stems(&self, adds: bool) -> (&'static str, &'static str) {
        if adds {
            ("round pin", "Pin")
        } else {
            ("round hole", "Hole")
        }
    }
    fn cost(&self) -> usize {
        1
    }
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String> {
        hole_body(lab, self, frame)
    }
    fn place(&self, _axis: &Axis) -> P2 {
        self.at(0.5 * (self.from + self.to))
    }
    fn absorb(&self, other: &Tool) -> Option<(Tool, f64)> {
        let Tool::Hole(h) = other else { return None };
        if !self.matches(h) {
            return None;
        }
        let both = Hole {
            from: self.from.min(h.from),
            to: self.to.max(h.to),
            ..*self
        };
        Some((Tool::Hole(both), h.angle - self.angle))
    }
    fn reaches(&self, _at: P2) -> bool {
        // A hole the plane cuts is a row of its own that `absorb` joins.
        false
    }
    fn walls(&self, adds: bool) -> bool {
        !adds && self.dir[1].abs() > 0.5
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        let lead = self.lead(self.at(0.5 * (self.from + self.to)));
        let (a, angle) = first_angle(b, seat, self.angle + lead)?;
        let hole = Hole {
            angle: a - lead,
            ..*self
        };
        Ok(Seeds {
            uids: b.hole(seat.name, seat.frame, &hole, shared, &angle, seat.adds)?,
            bodies: false,
        })
    }
    fn facts(&self) -> Facts {
        Facts {
            diameter: Some(self.diameter),
        }
    }
}

impl Builder<'_, '_> {
    /// The values the runs of a row of holes share: the diameter, where
    /// the line is (`_R` off the axis for one along it, else `_X` along
    /// the axis at the point given), `_Offset` beside the axis and `_Tilt`
    /// from square to it; then for a slanted hole `_Incline` and `_Swing`,
    /// which the two before follow, and how far off the axis the point is
    /// in the line's plane. Seven, empty where there is none.
    pub fn line_values(
        &mut self,
        name: &str,
        h: &Hole,
        at: P2,
        shared: &mut Vec<String>,
        diameter: f64,
    ) -> Result<(), String> {
        let axial = h.dir[1].abs() < ANGULAR;
        shared.push(self.length(&format!("{name}_D"), diameter, "diameter")?);
        if axial {
            shared.push(self.length(&format!("{name}_R"), h.foot[1], "distance from the axis")?);
        } else {
            shared.push(self.length(
                &format!("{name}_X"),
                at[0],
                "position along the axis at the wall",
            )?);
        }
        if h.slanted && !axial {
            let (incline, swing) = h.slant(at);
            let i = self.angle(
                &format!("{name}_Incline"),
                incline,
                "between the hole and the wall",
            )?;
            if h.offset.abs() > LINEAR {
                let s = self.angle(
                    &format!("{name}_Swing"),
                    swing,
                    "of the hole about the wall's normal, from the axis' direction",
                )?;
                let radius = tidy(at[1].hypot(h.offset));
                let root = format!(
                    "sqrt(sin({i}) * sin({i}) + cos({i}) * sin({s}) * cos({i}) * sin({s}))"
                );
                shared.push(self.parameter(
                    &format!("{name}_Offset"),
                    format!("-{radius} mm * cos({i}) * sin({s}) / {root}"),
                    "beside the axis: follows the incline and the swing",
                )?);
                shared.push(self.parameter(
                    &format!("{name}_Tilt"),
                    format!("atan2(cos({i}) * cos({s}), {root})"),
                    "from square to the axis: follows the incline and the swing",
                )?);
                shared.push(i.clone());
                shared.push(s);
                shared.push(format!("{radius} mm * sin({i}) / {root}"));
            } else {
                shared.push(String::new());
                shared.push(self.parameter(
                    &format!("{name}_Tilt"),
                    format!("90 deg - {i}"),
                    "from square to the axis: follows the incline",
                )?);
                shared.extend([i, String::new(), String::new()]);
            }
            return Ok(());
        }
        if h.offset.abs() > LINEAR {
            shared.push(self.length(&format!("{name}_Offset"), h.offset, "beside the axis")?);
        } else {
            shared.push(String::new());
        }
        let tilt = h.dir[0].atan2(h.dir[1]);
        if !axial && tilt.abs() > ANGULAR {
            shared.push(self.angle(&format!("{name}_Tilt"), tilt, "from square to the axis")?);
        } else {
            shared.push(String::new());
        }
        shared.extend([String::new(), String::new(), String::new()]);
        Ok(())
    }

    /// The plane a hole's line lies in: through the axis at the angle, or
    /// beside it by the offset.
    pub fn hole_plane(
        &mut self,
        name: &str,
        frame: &Frame,
        h: &Hole,
        angle: &str,
        shared: &[String],
    ) -> Result<(String, Plane), String> {
        let offset = (!shared[2].is_empty()).then(|| shared[2].clone());
        // A swung hole's angle is its point's: the plane is further round.
        let angle = if shared[5].is_empty() {
            angle.to_owned()
        } else {
            let (i, s) = (&shared[4], &shared[5]);
            format!("{angle} + atan2(cos({i}) * sin({s}), sin({i}))")
        };
        // The plane's normal is the frame's axis × side: minus the side.
        let (uid, plane) = self.turned_plane(name, frame, &angle, None)?;
        Ok(match offset {
            None => (uid, plane),
            Some(o) => {
                let side = frame.turned(h.angle).side();
                let sign = if dot(plane.normal(), side) < 0.0 {
                    "-"
                } else {
                    ""
                };
                let uid = self.feature(
                    &format!("{name} offset plane"),
                    json!({"type": "construction_plane", "definition": {
                        "type": "offset", "plane": uid, "distance": format!("{sign}{o}")}}),
                )?;
                let plane = self.datum(&uid)?;
                (uid, plane)
            }
        })
    }
}

impl Builder<'_, '_> {
    pub fn hole(
        &mut self,
        name: &str,
        frame: &Frame,
        h: &Hole,
        shared: &mut Vec<String>,
        angle: &str,
        adds: bool,
    ) -> Result<Vec<String>, String> {
        let middle = h.at(0.5 * (h.from + h.to));
        let axial = h.dir[1].abs() < ANGULAR;
        if shared.is_empty() {
            self.line_values(name, h, middle, shared, h.diameter)?;
        }
        let (uid, plane) = self.hole_plane(name, frame, h, angle, shared)?;
        let place = h.plane(frame);
        let of = |p: P2| -> P2 {
            let q =
                std::array::from_fn(|i| place.origin[i] + place.x[i] * p[0] + place.y[i] * p[1]);
            plane.to(q)
        };
        let (a, b) = (of(h.at(h.from)), of(h.at(h.to)));
        let zero = of([0.0, 0.0]);
        let mut dims = Vec::new();
        let mut dim = |kind: &str, point: &str, value: String| {
            dims.push(
                json!({"id": format!("k{}", dims.len() + 1), "type": kind, "a": "p1", "b": point,
                             "value": value, "signed": true}),
            );
        };
        let mm = |v: f64| format!("{} mm", tidy(v));
        // The plane keeps the axis as its own x.
        if axial {
            dim("horizontal_distance", "p2", mm(a[0] - zero[0]));
            dim("horizontal_distance", "p3", mm(b[0] - zero[0]));
            dim("vertical_distance", "p2", shared[1].clone());
            dim("vertical_distance", "p3", shared[1].clone());
        } else {
            let x = &shared[1];
            for (p, q) in [("p2", a), ("p3", b)] {
                let along = if shared[3].is_empty() {
                    x.clone()
                } else if shared[6].is_empty() {
                    format!(
                        "{x} + ({}) * tan({})",
                        mm(q[1] - zero[1] - middle[1]),
                        shared[3]
                    )
                } else {
                    format!(
                        "{x} + ({} - {}) * tan({})",
                        mm(q[1] - zero[1]),
                        shared[6],
                        shared[3]
                    )
                };
                dim("horizontal_distance", p, along);
                dim("vertical_distance", p, mm(q[1] - zero[1]));
            }
        }
        let sketch = self.feature(
            &format!("{name} line"),
            json!({"type": "sketch", "plane": uid, "entities": [
                {"id": "p1", "type": "point", "at": zero, "fixed": true},
                {"id": "p2", "type": "point", "at": a}, {"id": "p3", "type": "point", "at": b},
                {"id": "c4", "type": "line", "start": "p2", "end": "p3"}], "dimensions": dims}),
        )?;
        let pipe = self.feature(
            name,
            json!({"type": "pipe", "path": {"sketch": sketch, "curves": ["c4"]}, "size": shared[0],
                   "operation": if adds { "join" } else { "cut" }, "participants": self.pieces}),
        )?;
        Ok(vec![pipe])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_slanted_hole_has_its_angles_from_the_wall() {
        // 30 degrees to the wall, swung 45 degrees, through the point 60.75
        // off the axis: the corpus' compound hole.
        let (i, s) = (30f64.to_radians(), 45f64.to_radians());
        let frame = Frame::new(Axis {
            origin: [0.0; 3],
            dir: [1.0, 0.0, 0.0],
        });
        let dir = [i.cos() * s.cos(), i.sin(), i.cos() * s.sin()];
        let p = [30.0, 60.75, 0.0];
        let ends = [sub(p, mul(dir, 1.5)), add(p, mul(dir, 1.5))];
        let mut h = Hole::new(&Axis::new(p, dir), 0.6, &ends, &frame);
        h.slanted = true;
        let at = h.at(0.5 * (h.from + h.to));
        let (incline, swing) = h.slant(at);
        assert!((incline - i).abs() < 1e-9 && (swing.abs() - s).abs() < 1e-9);
        // What the parameters' expressions give is the hole's own.
        let root = (incline.sin().powi(2) + (incline.cos() * swing.sin()).powi(2)).sqrt();
        let radius = at[1].hypot(h.offset);
        assert!((-radius * incline.cos() * swing.sin() / root - h.offset).abs() < 1e-9);
        let tilt = (incline.cos() * swing.cos()).atan2(root);
        assert!((tilt - h.dir[0].atan2(h.dir[1])).abs() < 1e-9);
        assert!((radius * incline.sin() / root - at[1]).abs() < 1e-9);
        let turn = (incline.cos() * swing.sin()).atan2(incline.sin());
        assert!((h.lead(at) + turn).abs() < 1e-9);
        // In a plane through the axis the incline alone tells the tilt.
        let flat = Hole {
            offset: 0.0,
            dir: [i.cos(), i.sin()],
            ..h
        };
        let (incline, swing) = flat.slant(at);
        assert!((incline - i).abs() < 1e-12 && swing == 0.0);
        assert!(
            (std::f64::consts::FRAC_PI_2 - incline - flat.dir[0].atan2(flat.dir[1])).abs() < 1e-12
        );
    }

    #[test]
    fn a_hole_takes_in_the_same_hole_at_another_angle() {
        let hole = Hole {
            diameter: 3.0,
            angle: 0.1,
            offset: 0.0,
            foot: [30.0, 0.0],
            dir: [0.0, 1.0],
            from: 59.0,
            to: 61.0,
            slanted: false,
        };
        let tool = Tool::Hole(hole);
        // The wall's other side, further round.
        let other = Tool::Hole(Hole {
            angle: 0.6,
            from: 60.0,
            to: 62.5,
            ..hole
        });
        let (tool, turn) = tool.kind().absorb(&other).unwrap();
        assert!((turn - 0.5).abs() < 1e-12);
        let Tool::Hole(h) = &tool else { unreachable!() };
        assert_eq!((h.from, h.to), (59.0, 62.5));
        let wider = Tool::Hole(Hole {
            diameter: 4.0,
            ..hole
        });
        assert!(tool.kind().absorb(&wider).is_none());
        assert_eq!(tool.kind().stems(false), ("round hole", "Hole"));
        assert!(tool.kind().walls(false) && !tool.kind().walls(true));
    }
}
