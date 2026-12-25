// SPDX-License-Identifier: MIT
//! Vanes and slots: a profile pushed along the normal of its plane.

use std::f64::consts::TAU;

use serde_json::json;

use crate::arrangement::{Arrangement, P2, Segment, dist};
use crate::build::{Builder, Labels, positive_angle};
use crate::geom::{ANGULAR, Axis, LINEAR, Surface, Vec3, cross, dot, mul, sub, unit};
use crate::lab::Lab;
use crate::plan::base::turned_body;
use crate::plan::bench::Bench;
use crate::plan::lumps::Lump;
use crate::plan::profile::{Plane, Profile, plain_sketch, tidy};
use crate::turned::{Frame, common_direction, face_samples};

use super::{Proposal, Recogniser, Seat, Seeds, Tool, ToolKind};

/// A profile pushed along the normal of its plane.
#[derive(Debug, Clone)]
pub struct Prism {
    pub plane: Plane,
    pub profile: Profile,
    pub from: f64,
    pub to: f64,
    /// Its ends lie on turned faces: the meridian areas it is kept to.
    pub clip: Option<Profile>,
    /// Along the body's axis (radial vanes) or across it (axial vanes).
    pub along_axis: bool,
}

pub fn prism_body(lab: &mut Lab, prism: &Prism, frame: &Frame) -> Result<Vec<String>, String> {
    let sketch = plain_sketch(lab, &prism.plane, &prism.profile)?;
    let regions = lab.regions(&sketch, &prism.profile.inside)?;
    let body = format!(
        "{}.b0",
        lab.feature(
            "",
            json!({"type": "extrude", "profiles": regions, "operation": "new_body",
                   "start": {"type": "offset", "offset": prism.from},
                   "extent": {"type": "distance", "distance": prism.to - prism.from}}),
        )?
    );
    if let Some(clip) = &prism.clip {
        let ring = turned_body(lab, frame, clip, None)?;
        lab.feature(
            "",
            json!({"type": "combine", "target": body, "tools": ring, "operation": "intersect"}),
        )?;
    }
    Ok(vec![body])
}

impl Bench {
    /// A tool with walls along one direction: a vane, a slot.
    pub fn prism(
        &self,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Option<(Tool, f64)> {
        let shape = &lump.shape;
        let axis = &self.frame.axis;
        let mut d = common_direction(shape, own, axis)?;
        let along_axis = axis.parallel(d);
        let plane = if along_axis {
            d = axis.dir;
            self.frame.cross_plane()
        } else {
            if dot(sub(lump.center, axis.origin), d) < 0.0 {
                d = mul(d, -1.0);
            }
            let x = unit(sub(axis.dir, mul(d, dot(axis.dir, d))));
            Plane {
                origin: axis.origin,
                x,
                y: cross(d, x),
            }
        };
        let mut curves = Vec::new();
        let mut known = Vec::new();
        for f in &shape.faces {
            let points: Vec<P2> = face_samples(shape, f)
                .iter()
                .map(|p| plane.to(*p))
                .collect();
            match f.surface {
                Surface::Plane { normal, .. } if dot(normal, d).abs() < 5.0 * ANGULAR => {
                    let mut ends = (points[0], points[0]);
                    for a in &points {
                        for b in &points {
                            if dist(*a, *b) > dist(ends.0, ends.1) {
                                ends = (*a, *b);
                            }
                        }
                    }
                    curves.push(Segment::line(ends.0, ends.1));
                }
                Surface::Cylinder { axis: own, radius } if own.parallel(d) => {
                    let c = plane.to(own.origin);
                    let mut angles: Vec<f64> = points
                        .iter()
                        .map(|p| (p[1] - c[1]).atan2(p[0] - c[0]).rem_euclid(TAU))
                        .collect();
                    angles.sort_by(f64::total_cmp);
                    let n = angles.len();
                    let (gap, at) = (0..n)
                        .map(|i| {
                            (
                                if i + 1 < n {
                                    angles[i + 1]
                                } else {
                                    angles[0] + TAU
                                } - angles[i],
                                i,
                            )
                        })
                        .max_by(|a, b| a.0.total_cmp(&b.0))?;
                    let from = angles[(at + 1) % n];
                    let whole = gap < TAU / 20.0;
                    curves.push(if whole {
                        Segment::arc(c, radius, 0.0, TAU)
                    } else {
                        Segment::arc(c, radius, from, from + TAU - gap)
                    });
                }
                Surface::Other => {
                    // One of its ends across the direction.
                    let end = f.edges.iter().map(|&e| &shape.edges[e]).find(|e| {
                        e.free.as_ref().is_some_and(|f| {
                            f.points
                                .iter()
                                .all(|p| dot(sub(*p, f.points[0]), d).abs() < LINEAR)
                        })
                    })?;
                    let free = end.free.as_ref()?.map(&|p| plane.to(p));
                    curves.extend(crate::curves::chain(&free.points, crate::curves::CHAIN));
                    known.push(free);
                }
                _ => {}
            }
        }
        let mut arrangement = Arrangement::closed(curves.clone(), 0.5 * self.size);
        let open = arrangement.areas.is_empty();
        if open {
            // Walls alone (a vane whose nose and tail lie on turned faces):
            // closed past its ends, for the turned faces to end it.
            let at: Vec<P2> = shape
                .faces
                .iter()
                .flat_map(|f| face_samples(shape, f))
                .map(|p| plane.to(p))
                .collect();
            let range = |k: usize| {
                at.iter()
                    .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
                        (l.min(p[k]), h.max(p[k]))
                    })
            };
            let ((a, b), (c, e)) = (range(0), range(1));
            let m = 0.1 * (b - a).max(e - c);
            let corners = [
                [a - m, c - m],
                [b + m, c - m],
                [b + m, e + m],
                [a - m, e + m],
            ];
            curves.extend((0..4).map(|i| Segment::line(corners[i], corners[(i + 1) % 4])));
            // The walls run on to the frame; the area between them.
            arrangement = Arrangement::closed(curves, 4.0 * (b - a + e - c));
            let center = plane.to(lump.center);
            arrangement.areas.retain(|x| x.area > 0.0);
            let inside = (0..arrangement.areas.len()).find(|&i| arrangement.contains(i, center))?;
            arrangement.areas = vec![arrangement.areas[inside].clone()];
        }
        if arrangement.areas.is_empty() {
            return None;
        }
        let points: Vec<Vec3> = shape
            .faces
            .iter()
            .flat_map(|f| face_samples(shape, f))
            .collect();
        let (from, to) = points
            .iter()
            .map(|p| dot(sub(*p, plane.origin), d))
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                (l.min(t), h.max(t))
            });
        // The largest area; the others are what crossing walls enclose.
        let largest = (0..arrangement.areas.len()).max_by(|&a, &b| {
            arrangement.areas[a]
                .area
                .total_cmp(&arrangement.areas[b].area)
        })?;
        let all: Vec<usize> = (0..arrangement.areas.len()).collect();
        let m = 0.15 * (to - from);
        let make = |areas: &[usize], a: f64, b: f64, clip: bool| {
            Tool::Prism(Box::new(Prism {
                plane,
                profile: Profile::of(&arrangement, areas, &known),
                from: tidy(from - a),
                to: tidy(to + b),
                clip: clip.then(|| self.ring.clone()),
                along_axis,
            }))
        };
        let mut variants = Vec::new();
        for areas in [vec![largest], all] {
            for (a, b, clip) in [
                (0.0, 0.0, false),
                (m, m, false),
                (m, 0.0, false),
                (0.0, m, false),
                (m, m, true),
            ] {
                if clip && self.ring.inside.is_empty() || open && !clip {
                    continue;
                }
                variants.push(make(&areas, a, b, clip));
            }
            if arrangement.areas.len() == 1 {
                break;
            }
        }
        if partial {
            // Cut by the sector's planes: nothing whole to compare with.
            return None;
        }
        self.first(lab, variants, lump.volume)
    }
}

/// Lumps with walls along one direction.
pub struct Prisms;

impl Recogniser for Prisms {
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Result<Option<Proposal>, String> {
        Ok(bench
            .prism(lab, lump, own, partial)
            .map(|(tool, measured)| Proposal {
                tools: vec![tool],
                miss: 0.0,
                measured,
            }))
    }
}

impl ToolKind for Prism {
    fn stems(&self, adds: bool) -> (&'static str, &'static str) {
        if adds {
            ("vane", "Vane")
        } else {
            ("slot", "Slot")
        }
    }
    fn cost(&self) -> usize {
        self.profile.len()
    }
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String> {
        prism_body(lab, self, frame)
    }
    fn place(&self, _axis: &Axis) -> P2 {
        if self.along_axis {
            [0.5 * (self.from + self.to), 0.0]
        } else {
            [0.0, 0.5 * (self.from + self.to)]
        }
    }
    fn reaches(&self, at: P2) -> bool {
        // Its own ring: the lump lies in the tool's reach along the axis.
        !self.along_axis || (self.from - LINEAR <= at[0] && at[0] <= self.to + LINEAR)
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        let (uids, bodies) =
            b.prism(seat.label, seat.frame, self, shared, seat.first, seat.adds)?;
        Ok(Seeds { uids, bodies })
    }
}

impl Builder<'_, '_> {
    #[allow(clippy::too_many_arguments)]
    pub fn prism(
        &mut self,
        name: &str,
        frame: &Frame,
        p: &Prism,
        shared: &mut Vec<String>,
        turn: f64,
        adds: bool,
    ) -> Result<(Vec<String>, bool), String> {
        let d = p.plane.normal();
        let axis = &frame.axis;
        // Where the direction is square to the axis, on the plane turned to
        // it; a pushed direction along the axis, on the cross plane.
        let square = dot(axis.dir, d).abs() < ANGULAR;
        let (uid, plane) = if p.along_axis {
            let f = frame.turned(turn);
            let fixed = Plane {
                origin: f.axis.origin,
                x: f.zero,
                y: f.side(),
            };
            let mut uid = self.feature(&format!("{name} cross plane"), fixed.fixed())?;
            let x = self.length(
                &format!("{name}_X"),
                p.from,
                "where it starts along the axis",
            )?;
            uid = self.feature(
                &format!("{name} plane"),
                json!({"type": "construction_plane", "definition": {"type": "offset", "plane": uid, "distance": x}}),
            )?;
            (uid, fixed)
        } else if square {
            let a = frame.angle(crate::geom::add(axis.origin, d)) + turn;
            let base = Plane {
                origin: axis.origin,
                x: axis.dir,
                y: cross(frame.zero, axis.dir),
            };
            let base = self.feature(&format!("{name} zero plane"), base.fixed())?;
            let v = self.angle(
                &format!("{name}_Angle"),
                positive_angle(a),
                "about the axis",
            )?;
            let uid = self.feature(
                &format!("{name} plane"),
                json!({"type": "construction_plane", "definition": {"type": "angle", "plane": base, "angle": v,
                    "line": {"origin": axis.origin, "direction": axis.dir}}}),
            )?;
            let plane = self.datum(&uid)?;
            (uid, plane)
        } else {
            let r = |v: Vec3| crate::geom::turn(v, axis.dir, turn);
            let fixed = Plane {
                origin: axis.origin,
                x: r(p.plane.x),
                y: r(p.plane.y),
            };
            (
                self.feature(&format!("{name} plane"), fixed.fixed())?,
                fixed,
            )
        };
        // The profile turned with the seed.
        let place = Plane {
            origin: p.plane.origin,
            x: crate::geom::turn(p.plane.x, axis.dir, turn),
            y: crate::geom::turn(p.plane.y, axis.dir, turn),
        };
        let x = [dot(place.x, plane.x), dot(place.x, plane.y)];
        let map = |q: P2| [q[0] * x[0] - q[1] * x[1], q[0] * x[1] + q[1] * x[0]];
        let profile = p.profile.moved(&map);
        let sketch = self.outline(name, &uid, &profile, [0.0, 0.0], shared)?;
        let regions = self.lab.regions(&sketch, &profile.inside)?;
        let deep = self.length(&format!("{name}_H"), p.to - p.from, "how deep it goes")?;
        let start = if p.along_axis {
            json!({"type": "plane"})
        } else {
            let s = self.length(
                &format!("{name}_From"),
                p.from,
                "where it starts from the axis",
            )?;
            json!({"type": "offset", "offset": s})
        };
        let mut def = json!({"type": "extrude", "profiles": regions, "start": start,
                             "extent": {"type": "distance", "distance": deep}});
        if p.along_axis {
            def.as_object_mut().unwrap().remove("start");
        }
        let Some(clip) = &p.clip else {
            def["operation"] = json!(if adds { "join" } else { "cut" });
            def["participants"] = json!(self.pieces);
            return Ok((vec![self.feature(name, def)?], false));
        };
        // Its ends lie on turned faces: kept to the ring between them.
        def["operation"] = json!("new_body");
        let tool = format!("{}.b0", self.feature(name, def)?);
        let meridian = self.meridian(frame)?;
        let names = [
            format!("{name}_Ring_X"),
            format!("{name}_Ring_R"),
            format!("{name}_Ring_Round"),
        ];
        let labels = Labels {
            along: &names[0],
            away: &names[1],
            radius: &names[2],
        };
        let sketch = self.profile_sketch(
            &format!("{name} ring"),
            &meridian,
            clip,
            [0.0, 0.0],
            &labels,
            false,
        )?;
        let regions = self.lab.regions(&sketch, &clip.inside)?;
        self.feature(
            &format!("{name} ends"),
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"}, "operation": "intersect",
                   "participants": [tool],
                   "axis": {"origin": axis.origin, "direction": axis.dir}}),
        )?;
        Ok((vec![tool], true))
    }
}
