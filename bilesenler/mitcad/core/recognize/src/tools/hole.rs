// SPDX-License-Identifier: MIT
//! Round holes and pins: a pipe along a line.

use std::f64::consts::TAU;

use serde_json::json;

use crate::arrangement::{P2, Segment, dist};
use crate::build::{Builder, positive_angle};
use crate::geom::{ANGULAR, Axis, LINEAR, Surface, Vec3, add, cross, dot, mul, norm, sub, unit};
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
}

impl Hole {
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
        }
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
                let longer = |a: f64, b: f64| {
                    Tool::Hole(Hole {
                        from: hole.from - a,
                        to: hole.to + b,
                        ..hole
                    })
                };
                // Past the wall where there is room, else as deep as it is.
                let m = hole.diameter.max(0.2 * (hole.to - hole.from)) * 0.5;
                let s = 0.05 * hole.diameter;
                let variants = vec![
                    longer(m, m),
                    longer(s, s),
                    longer(m, 0.0),
                    longer(0.0, m),
                    longer(0.0, 0.0),
                ];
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
        let a = positive_angle(self.angle + seat.first);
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
        let hole = Hole { angle: a, ..*self };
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
            shared.push(self.length(&format!("{name}_D"), h.diameter, "diameter")?);
            if axial {
                shared.push(self.length(
                    &format!("{name}_R"),
                    h.foot[1],
                    "distance from the axis",
                )?);
            } else {
                shared.push(self.length(
                    &format!("{name}_X"),
                    middle[0],
                    "position along the axis at the wall",
                )?);
            }
            if h.offset.abs() > LINEAR {
                shared.push(self.length(&format!("{name}_Offset"), h.offset, "beside the axis")?);
            } else {
                shared.push(String::new());
            }
            let tilt = h.dir[0].atan2(h.dir[1]);
            if !axial && tilt.abs() > ANGULAR {
                shared.push(self.angle(
                    &format!("{name}_Tilt"),
                    tilt,
                    "from square to the axis",
                )?);
            } else {
                shared.push(String::new());
            }
        }
        let offset = (!shared[2].is_empty()).then(|| shared[2].clone());
        // The plane's normal is the frame's axis × side: minus the side.
        let (uid, plane) = self.turned_plane(name, frame, angle, None)?;
        let (uid, plane) = match offset {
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
        };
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
                } else {
                    format!(
                        "{x} + ({}) * tan({})",
                        mm(q[1] - zero[1] - middle[1]),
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
    fn a_hole_takes_in_the_same_hole_at_another_angle() {
        let hole = Hole {
            diameter: 3.0,
            angle: 0.1,
            offset: 0.0,
            foot: [30.0, 0.0],
            dir: [0.0, 1.0],
            from: 59.0,
            to: 61.0,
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
