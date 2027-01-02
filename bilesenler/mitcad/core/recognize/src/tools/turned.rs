// SPDX-License-Identifier: MIT
//! Bosses and openings: a profile turned about an axis of its own.

use serde_json::json;

use crate::arrangement::{Arrangement, P2, Segment};
use crate::build::sketch::Share;
use crate::build::{Builder, Labels, positive_angle};
use std::f64::consts::TAU;

use crate::geom::{ANGULAR, Axis, LINEAR, Shape, Surface, Vec3, cross, dot, mul, norm, sub, turn};
use crate::lab::Lab;
use crate::plan::base::{Base, revolve, turned_body};
use crate::plan::bench::{Bench, CLEAR};
use crate::plan::lumps::Lump;
use crate::plan::profile::{Plane, Profile, plain_sketch};
use crate::turned::{Frame, face_samples, meridian};

use super::{Proposal, Recogniser, Seat, Seeds, Tool, ToolKind};

/// A profile turned about an axis of its own.
#[derive(Debug, Clone)]
pub struct Turned {
    pub frame: Frame,
    pub profile: Profile,
    /// Areas of the base's meridian plane the tool keeps out of: where the
    /// body has nothing all round the axis, a boss that runs on through
    /// the wall ends at the wall.
    pub clip: Option<Profile>,
}

/// A profile turned about its axis, without what the areas of `clip`
/// turned about the base's take of it.
fn clipped(
    lab: &mut Lab,
    frame: &Frame,
    profile: &Profile,
    base: &Frame,
    clip: Option<&Profile>,
) -> Result<Vec<String>, String> {
    let mut t = turned_body(lab, frame, profile, None)?;
    let Some(clip) = clip else {
        return Ok(t);
    };
    let mark = lab.mark();
    let cut = (|| {
        let sketch = plain_sketch(lab, &base.meridian_plane(), clip)?;
        let regions = lab.regions(&sketch, &clip.inside)?;
        let mut cut = revolve(regions, base, None);
        cut["operation"] = json!("cut");
        cut["participants"] = json!(t);
        let uid = lab.feature("", cut)?;
        lab.made(&uid)
    })();
    match cut {
        Ok(more) => t.extend(more),
        // Nothing of it is there.
        Err(_) => lab.back(mark)?,
    }
    Ok(t)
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
        crate::convert::trace(&format!(
            "    turned about {:.4?} {:.4?}: {} own faces of {}",
            axis.origin,
            axis.dir,
            own.len(),
            shape.faces.len()
        ));
        let mut curves = Vec::new();
        for &i in own {
            curves.extend(meridian(shape, &shape.faces[i], &axis).unwrap_or_default());
        }
        // The lump's extent, without what is far from its own faces: cut
        // with the base a little smaller, a lump comes with a film of the
        // body's whole wall.
        let (mut lo, mut hi) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
        for &i in own {
            for k in 0..3 {
                lo[k] = lo[k].min(shape.faces[i].min[k]);
                hi[k] = hi[k].max(shape.faces[i].max[k]);
            }
        }
        let m = 0.1 * norm(sub(hi, lo));
        let near = |f: &crate::geom::Face| {
            own.contains(&f.index) || crate::plan::dressup_off::outside(f.min, f.max, lo, hi) < m
        };
        // What is added may end on a face the base's axis explains as
        // well, a lip's flat end square to both axes: its curve parts the
        // profile there, and the trials tell which side is the lump.
        if self.adds {
            for f in shape
                .faces
                .iter()
                .filter(|f| !own.contains(&f.index) && near(f))
            {
                curves.extend(meridian(shape, f, &axis).unwrap_or_default());
            }
        }
        let points: Vec<P2> = shape
            .faces
            .iter()
            .filter(|f| near(f))
            .flat_map(|f| face_samples(shape, f))
            .chain(feet(shape, own, &axis))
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
        crate::convert::trace(&format!(
            "    curves {curves:.3?} in {s0:.3}..{s1:.3}, to {r1:.3}"
        ));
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
        let small = 1e-4 * lump.volume;
        let mut clip: Option<Profile> = None;
        let (mut taken, mut made, mut bad);
        loop {
            (taken, made, bad) = (Vec::new(), 0.0, 0.0);
            // The trials keep clear of the body's faces, as for the base's
            // areas: the tool a little smaller, what clips it a little
            // larger.
            let clear = clip
                .as_ref()
                .map(|c| c.grown(CLEAR).unwrap_or_else(|| c.clone()));
            let mut over = false;
            for (i, area) in arrangement.areas.iter().enumerate() {
                if area.inside[1] < 0.0 || area.area <= 0.0 {
                    continue;
                }
                let Some(profile) = Profile::of(&arrangement, &[i], &[]).grown(-CLEAR) else {
                    continue;
                };
                let mark = lab.mark();
                let measured = clipped(lab, &frame, &profile, &self.frame, clear.as_ref())
                    .and_then(|t| self.apart(lab, &t));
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
                if wrong < small.max(0.2 * gain) && (self.adds || gain > small) {
                    taken.push(i);
                    made += gain;
                    bad += wrong;
                } else if gain > small {
                    over = true;
                }
            }
            // An area that makes the lump and more beside the body: a boss
            // that runs on through the wall. It ends where the body has
            // nothing all round the axis.
            if clip.is_some() || !self.adds || !over {
                break;
            }
            let ends = [a, b].into_iter().flat_map(|s| {
                let side = frame.zero;
                (0..24).map(move |k| {
                    let out = crate::geom::turn(side, axis.dir, TAU * k as f64 / 24.0);
                    crate::geom::add(axis.at(s), mul(out, r))
                })
            });
            clip = self.air(lab, &ends.collect::<Vec<_>>(), 1e-2 * small);
            if clip.is_none() {
                break;
            }
        }
        if taken.is_empty() {
            return None;
        }
        let tool = Tool::Turned(Box::new(Turned {
            frame,
            profile: Profile::of(&arrangement, &taken, &[]),
            clip,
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

    /// The areas of the base's meridian plane, as far as the points reach,
    /// where the body has nothing all round the axis.
    fn air(&self, lab: &mut Lab, reach: &[Vec3], small: f64) -> Option<Profile> {
        #[allow(irrefutable_let_patterns)]
        let Base::Turned { profile, .. } = &self.form else {
            return None;
        };
        if !profile.free.is_empty() {
            return None;
        }
        let axis = &self.frame.axis;
        let (mut s0, mut s1) = (f64::INFINITY, f64::NEG_INFINITY);
        let (mut r0, mut r1) = (f64::INFINITY, 0.0_f64);
        for p in reach {
            let [s, r] = axis.sr(*p);
            (s0, s1, r0, r1) = (s0.min(s), s1.max(s), r0.min(r), r1.max(r));
        }
        // Down to the axis where the points come near it.
        if r0 < 0.05 * r1 {
            r0 = 0.0;
        }
        let mut list = profile.curves.clone();
        list.extend([
            Segment::line([s0, r0], [s1, r0]),
            Segment::line([s1, r0], [s1, r1]),
            Segment::line([s1, r1], [s0, r1]),
            Segment::line([s0, r1], [s0, r0]),
        ]);
        let arrangement = Arrangement::closed(list, 4.0 * (s1 - s0 + r1));
        let mut air = Vec::new();
        for (i, area) in arrangement.areas.iter().enumerate() {
            let [s, r] = area.inside;
            if area.area <= 0.0 || r < r0 || r > r1 || s < s0 || s > s1 {
                continue;
            }
            let Some(cell) = Profile::of(&arrangement, &[i], &[]).grown(-CLEAR) else {
                continue;
            };
            let mark = lab.mark();
            let shared = turned_body(lab, &self.frame, &cell, None).and_then(|t| {
                self.body
                    .iter()
                    .map(|b| lab.interference(&t, b))
                    .sum::<Result<f64, String>>()
            });
            lab.back(mark).ok()?;
            crate::convert::trace(&format!(
                "    air? area {:.4} at {:.3?}: {shared:.6?} of the body",
                area.area, area.inside
            ));
            if shared.is_ok_and(|v| v <= small) {
                air.push(i);
            }
        }
        (!air.is_empty()).then(|| Profile::of(&arrangement, &air, &[]))
    }
}

/// How far a point is off a surface; none for a ring or a free form.
/// `on` is a point of the surface: it tells which way a cone opens.
fn off(surface: &Surface, on: Vec3, p: Vec3) -> Option<f64> {
    match *surface {
        Surface::Plane { origin, normal } => Some(dot(sub(p, origin), normal)),
        Surface::Cylinder { axis, radius } => Some(axis.distance(p) - radius),
        Surface::Sphere { center, radius } => Some(norm(sub(p, center)) - radius),
        Surface::Cone {
            axis,
            at,
            radius,
            half_angle,
        } => {
            let s0 = axis.sr(at)[0];
            let slope = half_angle.tan().abs();
            let r = |q: Vec3, sign: f64| {
                let [s, r] = axis.sr(q);
                r - (radius + sign * (s - s0) * slope)
            };
            let sign = if r(on, 1.0).abs() <= r(on, -1.0).abs() {
                1.0
            } else {
                -1.0
            };
            Some(r(p, sign))
        }
        _ => None,
    }
}

/// Points of the curves a lump's own cylinders about `axis` meet other
/// faces in: the saddle a boss stands on a curved wall with. The edges
/// tell only their ends, and the saddle dips between them.
fn feet(shape: &Shape, own: &[usize], axis: &Axis) -> Vec<Vec3> {
    let mut out = Vec::new();
    let side = crate::geom::any_normal(axis.dir);
    for &i in own {
        let f = &shape.faces[i];
        let Surface::Cylinder { axis: line, radius } = f.surface else {
            continue;
        };
        if !axis.same_line(line.origin, line.dir) {
            continue;
        }
        for &e in &f.edges {
            let e = &shape.edges[e];
            if e.line || e.circle.is_some() || e.seam() {
                continue;
            }
            let Some(other) = e.faces.iter().find(|&&o| o != i) else {
                continue;
            };
            let wall = &shape.faces[*other].surface;
            // Along the cylinder, as far as the edge's box reaches.
            let corners = (0..8).map(|k| -> Vec3 {
                std::array::from_fn(|c| if k >> c & 1 == 0 { e.min[c] } else { e.max[c] })
            });
            let (lo, hi) = corners.fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
                let s = axis.sr(p)[0];
                (l.min(s), h.max(s))
            });
            for k in 0..48 {
                let out_of = crate::geom::turn(side, axis.dir, TAU * k as f64 / 48.0);
                let at = |s: f64| crate::geom::add(axis.at(s), mul(out_of, radius));
                let (Some(mut a), Some(b)) =
                    (off(wall, e.start, at(lo)), off(wall, e.start, at(hi)))
                else {
                    break;
                };
                if a * b > 0.0 {
                    continue;
                }
                let (mut l, mut h) = (lo, hi);
                for _ in 0..40 {
                    let m = 0.5 * (l + h);
                    let Some(v) = off(wall, e.start, at(m)) else {
                        break;
                    };
                    if v * a <= 0.0 {
                        h = m;
                    } else {
                        l = m;
                        a = v;
                    }
                }
                let p = at(0.5 * (l + h));
                if (0..3).all(|c| p[c] > e.min[c] - LINEAR && p[c] < e.max[c] + LINEAR) {
                    out.push(p);
                }
            }
        }
    }
    out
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
    fn trial(&self, lab: &mut Lab, base: &Frame) -> Result<Vec<String>, String> {
        clipped(lab, &self.frame, &self.profile, base, self.clip.as_ref())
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
        // One that ends at the wall is a body of its own first: the end
        // is cut of it, and the row joins the bodies.
        if let Some(clip) = &self.clip {
            let uids = b.turned(seat.label, seat.frame, self, seat.first, None)?;
            let bodies = b.lab.made(&uids[0])?;
            b.clip(seat.label, seat.frame, clip, &bodies)?;
            return Ok(Seeds {
                uids: bodies,
                bodies: true,
            });
        }
        let mut uids = b.turned(seat.label, seat.frame, self, seat.first, Some(seat.adds))?;
        // The rounding at its foot goes with it into the row.
        if let Some(revolve) = uids.last().cloned() {
            uids.extend(b.seed_fillets(seat, &revolve)?);
        }
        Ok(Seeds {
            uids,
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
        adds: Option<bool>,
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
        let operation = match adds {
            Some(true) => "join",
            Some(false) => "cut",
            None => "new_body",
        };
        let pieces: &[String] = if adds.is_some() { &self.pieces } else { &[] };
        let pieces = pieces.to_vec();
        // Tilted in a plane through the body's axis: the tilt is a value.
        if meets && !square {
            // The plane's side the tool is on.
            let mid = own.at(t.profile.inside.first().map_or(0.0, |p| p[0]));
            let mut across = sub(mid, frame.axis.at(frame.axis.sr(mid)[0]));
            if norm(across) < LINEAR {
                across = sub(own.dir, mul(frame.axis.dir, dot(own.dir, frame.axis.dir)));
            }
            let a = self.angle(
                &format!("{name}_Angle"),
                positive_angle(frame.angle(crate::geom::add(frame.axis.origin, across))),
                "about the axis",
            )?;
            let (plane_uid, plane) = self.turned_plane(name, frame, &a, None)?;
            // The line runs the way the body's axis does.
            let mut dir = [dot(own.dir, plane.x), dot(own.dir, plane.y)];
            let mut profile = t.profile.clone();
            if dir[0] < 0.0 {
                dir = [-dir[0], -dir[1]];
                profile = profile.moved(&|p: P2| [-p[0], p[1]]);
            }
            let at = plane.to(own.origin);
            let profile = profile.moved(&|p: P2| {
                [
                    at[0] + p[0] * dir[0] - p[1] * dir[1],
                    at[1] + p[0] * dir[1] + p[1] * dir[0],
                ]
            });
            let zero = plane.to(frame.axis.origin);
            let (sketch, line) =
                self.canted_sketch(name, &plane_uid, &profile, zero, at, dir, &labels)?;
            let regions = self.lab.regions(&sketch, &profile.inside)?;
            let uid = self.feature(
                name,
                json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"},
                       "axis": {"sketch": sketch, "curve": line},
                       "operation": operation, "participants": pieces}),
            )?;
            return Ok(vec![uid]);
        }
        // A frame turned away from the seams of the faces it was read from
        // ([`Frame::clear_of_seams`]) is drawn in its own zero plane: in
        // the plane through both axes its faces would close on themselves
        // where the imported body's do, and the kernel cannot cut the one
        // from the other there.
        let zero = turn(t.frame.zero, frame.axis.dir, angle);
        let clear = norm(cross(t.frame.zero, Frame::new(t.frame.axis).zero)) > ANGULAR
            && dot(zero, own.dir).abs() < ANGULAR;
        let (uid, plane, origin) = if clear {
            let fixed = Plane {
                origin: own.origin,
                x: own.dir,
                y: zero,
            };
            (
                self.feature(&format!("{name} plane"), fixed.fixed())?,
                fixed,
                [0.0, 0.0],
            )
        } else if (parallel && norm(radial) > LINEAR) || (square && meets) {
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
                   "operation": operation, "participants": pieces}),
        )?;
        Ok(vec![uid])
    }
}

impl Builder<'_, '_> {
    /// The cut that ends a boss at the wall it runs through: the areas
    /// turned about the base's axis, their lines at the base's own values.
    pub fn clip(
        &mut self,
        name: &str,
        frame: &Frame,
        clip: &Profile,
        of: &[String],
    ) -> Result<String, String> {
        let labels = [format!("{name}_Clip_X"), format!("{name}_Clip_R")];
        let labels = Labels {
            along: &labels[0],
            away: &labels[1],
            radius: "Round",
        };
        let plane = self.meridian(frame)?;
        self.dress.share = Share::Take;
        let sketch = self.profile_sketch(
            &format!("{name} end"),
            &plane,
            clip,
            [0.0, 0.0],
            &labels,
            false,
        );
        self.dress.share = Share::None;
        let regions = self.lab.regions(&sketch?, &clip.inside)?;
        self.feature(
            &format!("{name} end"),
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"},
                   "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir},
                   "operation": "cut", "participants": of}),
        )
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
