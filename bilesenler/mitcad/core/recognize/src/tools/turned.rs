// SPDX-License-Identifier: MIT
//! Bosses and openings: a profile turned about an axis of its own.

use serde_json::json;

use crate::arrangement::{Arrangement, P2, Segment};
use crate::build::{Builder, Labels, positive_angle};
use crate::geom::{ANGULAR, Axis, LINEAR, Surface, Vec3, cross, dot, mul, norm, sub};
use crate::lab::Lab;
use crate::plan::base::turned_body;
use crate::plan::bench::{Bench, CLEAR};
use crate::plan::lumps::Lump;
use crate::plan::profile::{Plane, Profile};
use crate::turned::{Frame, face_samples, meridian};

use super::{Proposal, Recogniser, Seat, Seeds, Tool, ToolKind};

/// A profile turned about an axis of its own.
#[derive(Debug, Clone)]
pub struct Turned {
    pub frame: Frame,
    pub profile: Profile,
}

impl Bench {
    /// A tool turned about another axis: a countersunk hole, a boss, an
    /// opening for a swirler.
    pub fn turned(&self, lab: &mut Lab, lump: &Lump, own: &[usize]) -> Option<(Tool, f64)> {
        let shape = &lump.shape;
        let mut axes: Vec<(Axis, f64)> = Vec::new();
        for &i in own {
            let f = &shape.faces[i];
            if let Surface::Cylinder { axis, .. }
            | Surface::Cone { axis, .. }
            | Surface::Torus { axis, .. } = f.surface
            {
                match axes
                    .iter_mut()
                    .find(|(a, _)| a.same_line(axis.origin, axis.dir))
                {
                    Some(x) => x.1 += f.area,
                    None => axes.push((axis, f.area)),
                }
            }
        }
        axes.sort_by(|a, b| b.1.total_cmp(&a.1));
        let axis = axes.first()?.0;
        let mut curves = Vec::new();
        for &i in own {
            curves.extend(meridian(shape, &shape.faces[i], &axis).unwrap_or_default());
        }
        let points: Vec<P2> = shape
            .faces
            .iter()
            .flat_map(|f| face_samples(shape, f))
            .map(|p| axis.sr(p))
            .collect();
        let range = |k: usize| {
            points
                .iter()
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
                    (l.min(p[k]), h.max(p[k]))
                })
        };
        let ((s0, s1), (_, r1)) = (range(0), range(1));
        let m = 0.02 * (s1 - s0).max(r1);
        let (a, b, r) = (s0 - m, s1 + m, r1 + m);
        // A frame round the lump closes the profile where the base ends it.
        let frame_ = [
            Segment::line([a, 0.0], [b, 0.0]),
            Segment::line([b, 0.0], [b, r]),
            Segment::line([b, r], [a, r]),
            Segment::line([a, r], [a, 0.0]),
        ];
        // Loose ends run on out of the lump.
        let mut list = curves.clone();
        list.extend(frame_);
        let arrangement = Arrangement::closed(list, 4.0 * (b - a + r));
        let frame = Frame::new(axis);
        let mut taken = Vec::new();
        let (mut made, mut bad) = (0.0, 0.0);
        for (i, area) in arrangement.areas.iter().enumerate() {
            if area.inside[1] < 0.0 || area.area <= 0.0 {
                continue;
            }
            // Clear of the body's faces, as for the base's areas.
            let Some(profile) = Profile::of(&arrangement, &[i], &[]).grown(-CLEAR) else {
                continue;
            };
            let mark = lab.mark();
            let measured =
                turned_body(lab, &frame, &profile, None).and_then(|t| self.apart(lab, &t));
            lab.back(mark).ok()?;
            let Ok((whole, in_body, in_base)) = measured else {
                continue;
            };
            // What it does right and wrong.
            let (gain, wrong) = if self.adds {
                (in_body - in_base, whole - in_body)
            } else {
                (in_base - in_body, in_body)
            };
            crate::convert::trace(&format!(
                "    area {:.4} at {:.3?}: gain {gain:.4}, wrong {wrong:.4}",
                area.area, area.inside
            ));
            let small = 1e-4 * lump.volume;
            if wrong < small.max(0.2 * gain) && (self.adds || gain > small) {
                taken.push(i);
                made += gain;
                bad += wrong;
            }
        }
        if taken.is_empty() {
            return None;
        }
        let tool = Tool::Turned(Box::new(Turned {
            frame,
            profile: Profile::of(&arrangement, &taken, &[]),
        }));
        let mut miss = (bad.max(0.0) + (made - lump.volume).abs()) / lump.volume;
        crate::convert::trace(&format!(
            "  turned tool of {} areas: misses {miss:.6} of {:.4} mm3",
            taken.len(),
            lump.volume
        ));
        if (1e-4..0.02).contains(&miss) {
            miss = self.miss(lab, &tool, lump.volume).unwrap_or(miss);
        }
        (miss < 0.5).then_some((tool, miss))
    }
}

/// Lumps whose faces are turned about an axis of their own.
pub struct Turnings;

impl Recogniser for Turnings {
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        _partial: bool,
    ) -> Result<Option<Proposal>, String> {
        // One that misses more than 1 % is kept for when no other kind
        // makes the lump: what it misses stays plain.
        Ok(bench
            .turned(lab, lump, own)
            .map(|(tool, measured)| Proposal {
                tools: vec![tool],
                miss: if measured < 0.01 { 0.0 } else { measured },
                measured,
            }))
    }
}

impl ToolKind for Turned {
    fn stems(&self, adds: bool) -> (&'static str, &'static str) {
        if adds {
            ("turned boss", "Boss")
        } else {
            ("turned opening", "Opening")
        }
    }
    fn cost(&self) -> usize {
        self.profile.len()
    }
    fn trial(&self, lab: &mut Lab, _frame: &Frame) -> Result<Vec<String>, String> {
        turned_body(lab, &self.frame, &self.profile, None)
    }
    fn place(&self, axis: &Axis) -> P2 {
        let o = self.frame.axis;
        let c = self.profile.inside.first().map_or(o.origin, |p| o.at(p[0]));
        let v = sub(c, axis.origin);
        let s = dot(v, axis.dir);
        [s, norm(sub(v, mul(axis.dir, s)))]
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        _shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        Ok(Seeds {
            uids: b.turned(seat.label, seat.frame, self, seat.first, seat.adds)?,
            bodies: false,
        })
    }
}

impl Builder<'_, '_> {
    pub fn turned(
        &mut self,
        name: &str,
        frame: &Frame,
        t: &Turned,
        angle: f64,
        adds: bool,
    ) -> Result<Vec<String>, String> {
        let own = turn_axis(&t.frame.axis, frame, angle);
        let labels = [
            format!("{name}_X"),
            format!("{name}_R"),
            format!("{name}_Round"),
        ];
        let labels = Labels {
            along: &labels[0],
            away: &labels[1],
            radius: &labels[2],
        };
        // In the plane through both axes where there is one.
        let out = sub(own.origin, frame.axis.origin);
        let normal = cross(frame.axis.dir, own.dir);
        let radial = {
            let along = dot(out, frame.axis.dir);
            sub(out, crate::geom::mul(frame.axis.dir, along))
        };
        let parallel = norm(normal) < ANGULAR;
        let square = dot(frame.axis.dir, own.dir).abs() < ANGULAR;
        let meets = !parallel && (dot(out, normal) / norm(normal)).abs() < LINEAR;
        let (uid, plane, origin) = if (parallel && norm(radial) > LINEAR) || (square && meets) {
            let toward = if parallel {
                crate::geom::add(frame.axis.origin, radial)
            } else {
                crate::geom::add(frame.axis.origin, own.dir)
            };
            let a = self.angle(
                &format!("{name}_Angle"),
                positive_angle(frame.angle(toward)),
                "about the axis",
            )?;
            let (uid, plane) = self.turned_plane(name, frame, &a, None)?;
            let o = plane.to(if parallel {
                frame.axis.origin
            } else {
                own.origin
            });
            (
                uid,
                plane,
                if parallel {
                    [0.0, plane.to(own.origin)[1]]
                } else {
                    [o[0], 0.0]
                },
            )
        } else {
            let fixed = Plane {
                origin: own.origin,
                x: own.dir,
                y: Frame::new(own).zero,
            };
            (
                self.feature(&format!("{name} plane"), fixed.fixed())?,
                fixed,
                [0.0, 0.0],
            )
        };
        // The profile's own coordinates to the sketch's.
        let d3 = own.dir;
        let dir = [dot(d3, plane.x), dot(d3, plane.y)];
        let o = plane.to(own.origin);
        let map = |p: P2| {
            [
                o[0] + p[0] * dir[0] - p[1] * dir[1],
                o[1] + p[0] * dir[1] + p[1] * dir[0],
            ]
        };
        let profile = t.profile.moved(&map);
        let sketch = self.profile_sketch(name, &uid, &profile, origin, &labels, false)?;
        let regions = self.lab.regions(&sketch, &profile.inside)?;
        let uid = self.feature(
            name,
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"},
                   "axis": {"origin": own.origin, "direction": own.dir},
                   "operation": if adds { "join" } else { "cut" }, "participants": self.pieces}),
        )?;
        Ok(vec![uid])
    }
}

pub fn turn_axis(own: &Axis, frame: &Frame, angle: f64) -> Axis {
    let a = &frame.axis;
    let turn = |v: Vec3| crate::geom::turn(v, a.dir, angle);
    let mut t = *own;
    t.origin = crate::geom::add(a.origin, turn(sub(own.origin, a.origin)));
    t.dir = turn(own.dir);
    t
}
