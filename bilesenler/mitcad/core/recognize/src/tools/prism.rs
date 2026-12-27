// SPDX-License-Identifier: MIT
//! Vanes and slots: a profile pushed along the normal of its plane.

use std::f64::consts::TAU;

use serde_json::json;

use crate::arrangement::{Arrangement, Curve, MERGE, P2, Segment, dist};
use crate::build::{Builder, Labels, positive_angle};
use crate::curves::{Free, Shape as FreeShape};
use crate::geom::{
    ANGULAR, Axis, Face, LINEAR, Shape, Surface, Vec3, cross, dot, mul, norm, sub, unit,
};
use crate::lab::{Lab, Section};
use crate::plan::base::turned_body;
use crate::plan::bench::{Bench, CLEAR};
use crate::plan::lumps::{Lump, difference};
use crate::plan::profile::{Plane, Profile, entities, plain_sketch, tidy};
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
    /// A tool with walls along one direction: a vane, a slot. Its profile
    /// from the lump's faces; where that makes no tool, from what a plane
    /// across the direction cuts of the lump.
    pub fn prism(
        &self,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Option<(Tool, f64)> {
        if !partial {
            if let Some(found) = self.prism_of_faces(lab, lump, own, false) {
                return Some(found);
            }
            // Its own walls alone, where the base's faces beside them made
            // another outline (a slit through an arched sheet).
            if own.len() < lump.shape.faces.len()
                && let Some(found) = self.prism_of_faces(lab, lump, own, true)
            {
                return Some(found);
            }
        }
        self.prism_of_section(lab, lump, own, partial)
    }

    /// The sketch plane of a prism along `d` (through the axis' origin, so
    /// that a turn about the axis keeps it), the direction as the plane's
    /// normal, and whether that is the axis' own.
    pub(crate) fn prism_plane(&self, lump: &Lump, mut d: Vec3) -> (Plane, Vec3, bool) {
        let axis = &self.frame.axis;
        if axis.parallel(d) {
            return (self.frame.cross_plane(), axis.dir, true);
        }
        if dot(sub(lump.center, axis.origin), d) < 0.0 {
            d = mul(d, -1.0);
        }
        let x = unit(sub(axis.dir, mul(d, dot(axis.dir, d))));
        let plane = Plane {
            origin: axis.origin,
            x,
            y: cross(d, x),
        };
        (plane, d, false)
    }

    /// The profile read from the lump's faces, each seen along the
    /// direction they all run along.
    fn prism_of_faces(
        &self,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        alone: bool,
    ) -> Option<(Tool, f64)> {
        let shape = &lump.shape;
        let axis = &self.frame.axis;
        // Along what its faces share; a plate also across its flat sides.
        let mut directions: Vec<Vec3> = common_direction(shape, own, axis).into_iter().collect();
        if let Some(d) = plate_direction(shape, own)
            && !directions.iter().any(|o| norm(cross(*o, d)) < ANGULAR)
        {
            directions.push(d);
        }
        directions
            .into_iter()
            .find_map(|d| self.prism_along(lab, lump, own, alone, d))
    }

    /// The same along one direction.
    fn prism_along(
        &self,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        alone: bool,
        d: Vec3,
    ) -> Option<(Tool, f64)> {
        let shape = &lump.shape;
        let (plane, d, along_axis) = self.prism_plane(lump, d);
        let mut curves = Vec::new();
        let mut known = Vec::new();
        for f in &shape.faces {
            if alone && !own.contains(&f.index) {
                continue;
            }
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
                // A sliver of a free form is no wall of the outline.
                Surface::Other if crate::turned::sliver(shape, f.index) => {}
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
        let mut arrangement = Arrangement::closed(curves.clone(), 0.5 * self.size);
        // No outline, or one too small to be the lump's (a hole through an
        // ear whose foot is on the base): the walls are open.
        let enclosed: f64 = arrangement.areas.iter().map(|a| a.area.max(0.0)).sum();
        let open = arrangement.areas.is_empty()
            || (to - from > LINEAR && enclosed * (to - from) < 0.5 * lump.volume);
        // The areas a tool may take: the largest (the others are what
        // crossing walls enclose) or all of them.
        let mut choices: Vec<Vec<usize>> = Vec::new();
        if open {
            // Walls alone (a vane whose nose and tail lie on turned faces):
            // closed past its ends, for the turned faces to end it.
            let at: Vec<P2> = points.iter().map(|p| plane.to(*p)).collect();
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
            // The walls run on to the frame; the area between them: the
            // one the lump's centre is in, else (the centre in a hole
            // through it) one of those next to it.
            arrangement = Arrangement::closed(curves, 4.0 * (b - a + e - c));
            let center = plane.to(lump.center);
            arrangement.areas.retain(|x| x.area > 0.0);
            let mut order: Vec<usize> = (0..arrangement.areas.len()).collect();
            order.sort_by(|&i, &j| {
                let key = |k: usize| {
                    (
                        !arrangement.contains(k, center),
                        dist(arrangement.areas[k].inside, center),
                    )
                };
                let (p, q) = (key(i), key(j));
                p.0.cmp(&q.0).then(p.1.total_cmp(&q.1))
            });
            if !order
                .first()
                .is_some_and(|&i| arrangement.contains(i, center))
            {
                return None;
            }
            choices.extend(order.into_iter().take(3).map(|i| vec![i]));
        } else {
            let largest = (0..arrangement.areas.len()).max_by(|&a, &b| {
                arrangement.areas[a]
                    .area
                    .total_cmp(&arrangement.areas[b].area)
            })?;
            choices.push(vec![largest]);
            if arrangement.areas.len() > 1 {
                choices.push((0..arrangement.areas.len()).collect());
            }
        }
        let m = 0.15 * (to - from);
        // The ring's areas the lump lies in, where the ring has others
        // apart from them (the middles of its faces tell): the tool is
        // kept to those alone, and its clip is drawn of them alone.
        let middles: Vec<P2> = shape
            .faces
            .iter()
            .filter_map(|f| {
                let at = face_samples(shape, f);
                let n = at.len() as f64;
                (n > 0.0).then(|| {
                    let sum = at.iter().fold([0.0; 3], |s, p| crate::geom::add(s, *p));
                    self.frame.axis.sr(mul(sum, 1.0 / n))
                })
            })
            .collect();
        let near = self.ring.part(&middles);
        let make_in = |areas: &[usize], a: f64, b: f64, clip: Option<&Profile>| {
            Tool::Prism(Box::new(Prism {
                plane,
                profile: Profile::of(&arrangement, areas, &known),
                from: tidy(from - a),
                to: tidy(to + b),
                clip: clip.cloned(),
                along_axis,
            }))
        };
        let make = |areas: &[usize], a: f64, b: f64, clip: bool| {
            make_in(areas, a, b, clip.then_some(&self.ring))
        };
        let ring = !self.ring.inside.is_empty();
        let mut variants = Vec::new();
        for areas in &choices {
            if open {
                // Kept to the ring where there is one; else as thick as
                // the lump is, its open side a little inside the base.
                if let Some(near) = &near {
                    variants.push(make_in(areas, m, m, Some(near)));
                }
                if ring {
                    variants.push(make(areas, m, m, true));
                    variants.push(make(areas, 0.0, 0.0, true));
                }
                variants.push(make(areas, 0.0, 0.0, false));
                continue;
            }
            for (a, b, clip) in [
                (0.0, 0.0, false),
                (m, m, false),
                (m, 0.0, false),
                (0.0, m, false),
                (m, m, true),
            ] {
                if clip && !ring {
                    continue;
                }
                if let (true, Some(near)) = (clip, &near) {
                    variants.push(make_in(areas, a, b, Some(near)));
                }
                variants.push(make(areas, a, b, clip));
            }
        }
        if std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_some() {
            for v in &variants {
                let Tool::Prism(p) = v else { continue };
                crate::convert::trace(&format!(
                    "    prism of the faces, {:.3} to {:.3}{}: misses {:.6?}",
                    p.from,
                    p.to,
                    if p.clip.is_some() {
                        ", kept to the ring"
                    } else {
                        ""
                    },
                    self.miss(lab, v, lump.volume)
                ));
            }
        }
        self.first(lab, variants, lump.volume)
    }

    /// The lump as a body again (the lumps are undone once they are read)
    /// and the corners of its box: the caller undoes it.
    pub(crate) fn alive(&self, lab: &mut Lab, lump: &Lump) -> Result<(String, Vec<Vec3>), String> {
        let lumps = if self.adds {
            difference(lab, &self.body, &self.base)?
        } else {
            difference(lab, &self.base, &self.body)?
        };
        let (lo, hi) = lump.shape.bounds();
        let size = norm(sub(hi, lo));
        let uid = lumps
            .into_iter()
            .find(|b| {
                (b.volume - lump.volume).abs() < 1e-3 * lump.volume
                    && norm(sub(b.center, lump.center)) < 1e-3 * size + LINEAR
            })
            .map(|b| b.uid)
            .ok_or_else(|| "the lump did not come back".to_owned())?;
        let answer = lab.cad.query(&json!({"query": "bodies", "bbox": true}))?;
        let list = answer
            .as_array()
            .or_else(|| answer["bodies"].as_array())
            .cloned()
            .unwrap_or_default();
        let found = list
            .iter()
            .find(|b| b["uid"].as_str() == Some(uid.as_str()))
            .ok_or("the lump has no box")?;
        let v = |k: &str| -> Vec3 {
            std::array::from_fn(|i| found["bbox"][k][i].as_f64().unwrap_or(0.0))
        };
        let (lo, hi) = (v("min"), v("max"));
        let corners = (0..8)
            .map(|k| std::array::from_fn(|i| if k >> i & 1 == 0 { lo[i] } else { hi[i] }))
            .collect();
        Ok((uid, corners))
    }

    /// How far a tool is from making a lump, measured with a probe: the
    /// tool a little inside its own walls, since those lie on the body's
    /// and faces on one another are what booleans are slow and wrong on.
    fn probe(&self, lab: &mut Lab, probe: &Tool, volume: f64) -> Result<f64, String> {
        let mark = lab.mark();
        let result = (|| {
            let t = probe.kind().trial_on(lab, &self.form)?;
            // What it takes of the other side its walls keep off: a
            // query. What it makes may come out as nothing there: then
            // what a cut leaves tells.
            let whole = match &self.wedge {
                None => lab.volumes(&t)?,
                Some(w) => lab.overlaps(&t, std::slice::from_ref(w))?,
            };
            let (in_body, in_base) = if self.adds {
                let mut sum = 0.0;
                for b in &self.base {
                    sum += lab.interference(&t, b)?;
                }
                (lab.overlaps(&t, &self.body)?, sum)
            } else {
                let mut sum = 0.0;
                for b in &self.body {
                    sum += lab.interference(&t, b)?;
                }
                (sum, lab.overlaps(&t, &self.base)?)
            };
            let (wrong, made) = if self.adds {
                (whole - in_body, whole - in_base)
            } else {
                (in_body, in_base)
            };
            Ok((wrong.abs() + (made - wrong.max(0.0) - volume).abs()) / volume)
        })();
        lab.back(mark)?;
        result
    }

    /// The profile as a plane across the direction cuts it from the lump:
    /// exact also where the walls are free forms or end on curved faces,
    /// which the faces' edges do not tell.
    fn prism_of_section(
        &self,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Option<(Tool, f64)> {
        let shape = &lump.shape;
        let axis = &self.frame.axis;
        let directions = section_directions(shape, own, axis, lump.center);
        if directions.is_empty() {
            return None;
        }
        let points: Vec<Vec3> = shape
            .faces
            .iter()
            .flat_map(|f| face_samples(shape, f))
            .collect();
        let mark = lab.mark();
        let mut found = Vec::new();
        if let Ok((alive, corners)) = self.alive(lab, lump) {
            for d in directions {
                let (plane, d, along_axis) = self.prism_plane(lump, d);
                let range = |points: &[Vec3]| {
                    points
                        .iter()
                        .map(|p| dot(sub(*p, plane.origin), d))
                        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                            (l.min(t), h.max(t))
                        })
                };
                // As far as its edges go, and as its box does: a curved
                // end reaches past its edges.
                let (from, to) = range(&points);
                let reach = range(&corners);
                if to - from < 10.0 * LINEAR {
                    continue;
                }
                let at = |t: f64| Plane {
                    origin: crate::geom::add(plane.origin, mul(d, t)),
                    ..plane
                };
                // The same cut at three places: walls along the direction.
                let middle = dot(sub(lump.center, plane.origin), d)
                    .clamp(from + 0.4 * (to - from), from + 0.6 * (to - from));
                let Ok(section) = lab.section(&alive, &at(middle)) else {
                    continue;
                };
                if section.regions.is_empty() {
                    continue;
                }
                let same = [0.3, 0.7].iter().all(|k| {
                    lab.section(&alive, &at(from + k * (to - from)))
                        .is_ok_and(|o| same_cut(&section, &o))
                });
                crate::convert::trace(&format!(
                    "    cut across {d:.3?}: {} curves, {} free, {} areas, {}",
                    section.curves.len(),
                    section.free.len(),
                    section.regions.len(),
                    if same {
                        "the same along it"
                    } else {
                        "not the same along it"
                    }
                ));
                if same {
                    found.push((plane, along_axis, (from, to), reach, section));
                }
            }
        }
        lab.back(mark).ok()?;
        for (plane, along_axis, (from, to), reach, mut section) in found {
            // A spline that is an ellipse is one: two radii, not a curve
            // without dimensions.
            for f in &mut section.free {
                if let Some(e) = ellipse_through(&f.points) {
                    *f = e;
                }
            }
            let mut curves = section.curves.clone();
            for f in &section.free {
                curves.extend(crate::curves::chain(&f.points, crate::curves::CHAIN));
            }
            let arrangement = Arrangement::closed(curves, 10.0 * LINEAR);
            let largest = (0..arrangement.areas.len()).max_by(|&a, &b| {
                arrangement.areas[a]
                    .area
                    .total_cmp(&arrangement.areas[b].area)
            })?;
            let all: Vec<usize> = (0..arrangement.areas.len())
                .filter(|&i| arrangement.areas[i].area > 0.0)
                .collect();
            let m = 0.15 * (to - from);
            // Past the box where the box is past the edges.
            let far = |edge: f64, b: f64| {
                if b > edge + LINEAR {
                    (b - edge).min(to - from) + m
                } else {
                    0.0
                }
            };
            let (below, above) = (far(-from, -reach.0), far(to, reach.1));
            let mut lengths = Vec::new();
            if below > 0.0 || above > 0.0 {
                lengths.push((below.max(m), above.max(m), false));
                lengths.push((below, above, false));
            }
            lengths.extend([
                (0.0, 0.0, false),
                (m, m, false),
                (m, 0.0, false),
                (0.0, m, false),
                (m, m, true),
            ]);
            let mut best: Option<(Tool, f64)> = None;
            'variants: for areas in [vec![largest], all] {
                // Free curves as the cut gave them, whole: the arcs that
                // stand for them only part the plane into areas.
                let exact = if section.free.is_empty() {
                    Profile::of(&arrangement, &areas, &[])
                } else {
                    Profile {
                        curves: section.curves.clone(),
                        free: section.free.clone(),
                        inside: areas.iter().map(|&i| arrangement.areas[i].inside).collect(),
                    }
                };
                // The probe keeps `CLEAR` inside the walls: it misses that
                // much of the lump and no more.
                let inner = Profile::of(&arrangement, &areas, &[]).grown(-CLEAR);
                let outline: f64 = arrangement
                    .boundary(&areas)
                    .iter()
                    .map(Segment::length)
                    .sum();
                let area: f64 = areas.iter().map(|&i| arrangement.areas[i].area).sum();
                let slack = if inner.is_some() {
                    2.0 * CLEAR * outline / area
                } else {
                    0.0
                };
                for &(a, b, clip) in &lengths {
                    if clip && self.ring.inside.is_empty() {
                        continue;
                    }
                    // Smaller than the lump before any boolean: it cannot
                    // make it.
                    if area * (to - from + a + b) < 0.97 * lump.volume {
                        continue;
                    }
                    let make = |profile: &Profile| {
                        Tool::Prism(Box::new(Prism {
                            plane,
                            profile: profile.clone(),
                            from: tidy(from - a),
                            to: tidy(to + b),
                            clip: clip.then(|| self.ring.clone()),
                            along_axis,
                        }))
                    };
                    let Ok(miss) =
                        self.probe(lab, &make(inner.as_ref().unwrap_or(&exact)), lump.volume)
                    else {
                        continue;
                    };
                    crate::convert::trace(&format!(
                        "    prism of the cut, {:.3} to {:.3}: misses {miss:.6}",
                        from - a,
                        to + b
                    ));
                    if best.as_ref().is_none_or(|b| miss < b.1) {
                        best = Some((make(&exact), miss));
                    }
                    if miss < 1e-4 + slack {
                        break 'variants;
                    }
                }
                if arrangement.areas.len() == 1 {
                    break;
                }
            }
            // A lump a sector's plane cut is measured in the sector, as
            // the tool is: the plane's cut closes its profile.
            let _ = partial;
            if let Some(found) = best.filter(|b| b.1 < 0.01) {
                return Some(found);
            }
        }
        None
    }
}

/// The direction of a plate: across two of the lump's own planes that
/// face each other, where all its other own faces run along it (a gusset
/// between its two flat sides).
pub fn plate_direction(shape: &Shape, own: &[usize]) -> Option<Vec3> {
    let normal = |i: usize| match shape.faces[i].surface {
        Surface::Plane { origin, normal } => Some((origin, normal)),
        _ => None,
    };
    own.iter().find_map(|&i| {
        let (o, d) = normal(i)?;
        let faced = own.iter().any(|&j| {
            j != i
                && normal(j).is_some_and(|(p, n)| {
                    norm(cross(n, d)) < ANGULAR && dot(sub(p, o), d).abs() > LINEAR
                })
        });
        let walls = own
            .iter()
            .filter(|&&j| match shape.faces[j].surface {
                Surface::Plane { normal, .. } => norm(cross(normal, d)) >= ANGULAR,
                _ => true,
            })
            .collect::<Vec<_>>();
        let along = walls.iter().all(|&&j| match shape.faces[j].surface {
            Surface::Plane { normal, .. } => dot(normal, d).abs() < 5.0 * ANGULAR,
            Surface::Cylinder { axis, .. } => axis.parallel(d),
            _ => false,
        });
        (faced && !walls.is_empty() && along).then_some(unit(d))
    })
}

/// Whether two cuts of a body are the same areas at the same places.
fn same_cut(a: &Section, b: &Section) -> bool {
    let sorted = |s: &Section| {
        let mut r = s.regions.clone();
        r.sort_by(|x, y| y.area.total_cmp(&x.area));
        r
    };
    let (a, b) = (sorted(a), sorted(b));
    a.len() == b.len()
        && a.iter().zip(&b).all(|(x, y)| {
            (x.area - y.area).abs() < 1e-4 * x.area + 1e-6
                && dist(x.center, y.center) < 5.0 * LINEAR
        })
}

/// The directions a lump's walls may run along, for a plane across each to
/// tell: the one its planes and cylinders share first, then its straight
/// edges, the line to the axis at the lump, the axis, and the line across
/// both; each only where every plane and cylinder of the lump's own faces
/// runs along it or caps it. At most three.
pub fn section_directions(shape: &Shape, own: &[usize], axis: &Axis, center: Vec3) -> Vec<Vec3> {
    let along = |f: &Face, d: Vec3| -> bool {
        match f.surface {
            Surface::Plane { normal, .. } => {
                dot(normal, d).abs() < 5.0 * ANGULAR || norm(cross(normal, d)) < ANGULAR
            }
            Surface::Cylinder { axis, .. } => axis.parallel(d),
            // What a free form runs along its cuts tell.
            Surface::Other => true,
            _ => false,
        }
    };
    let mut candidates: Vec<Vec3> = common_direction(shape, own, axis).into_iter().collect();
    for &i in own {
        for &e in &shape.faces[i].edges {
            let g = &shape.edges[e];
            if g.line {
                candidates.push(sub(g.end, g.start));
            }
        }
    }
    let out = sub(center, axis.at(axis.sr(center)[0]));
    candidates.push(out);
    candidates.push(axis.dir);
    candidates.push(cross(axis.dir, out));
    let mut list: Vec<Vec3> = Vec::new();
    for d in candidates {
        if norm(d) < 1e-6 {
            continue;
        }
        let d = unit(d);
        if list.iter().any(|o| norm(cross(*o, d)) < ANGULAR) {
            continue;
        }
        // A wall along it there must be: caps alone tell nothing.
        if own.iter().all(|&i| along(&shape.faces[i], d))
            && own.iter().any(|&i| {
                !matches!(shape.faces[i].surface,
                    Surface::Plane { normal, .. } if norm(cross(normal, d)) < ANGULAR)
            })
        {
            list.push(d);
        }
    }
    list.truncate(3);
    list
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
        let found = bench.prism(lab, lump, own, partial);
        // A profile with a spline has no dimensions to give: as a section
        // held and scaled (`sweep.rs`) its chord and thickness are values.
        let found = match found {
            Some((Tool::Prism(p), measured)) if !partial => {
                super::freeform::section_for(bench, lab, lump, own, &p.profile)
                    .or(Some((Tool::Prism(p), measured)))
            }
            found => found,
        };
        Ok(found.map(|(tool, measured)| Proposal {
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
        let (mut uids, bodies) =
            b.prism(seat.label, seat.frame, self, shared, seat.first, seat.adds)?;
        // The roundings and chamfers of its edges go with it into the row.
        if let (false, Some(last)) = (bodies, uids.last().cloned()) {
            uids.extend(b.seed_fillets(seat, &last)?);
        }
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
        let sketch = if let Some(e) = whole_ellipse(&profile) {
            self.ellipse(name, &uid, e, shared)?
        } else if let Some(o) = obround(&profile) {
            // Where the solver refuses it, as any outline.
            let mark = self.lab.mark();
            let (used, before, log) = (self.names.used.clone(), shared.clone(), self.made.mark());
            match self.obround(name, &uid, &profile, o, shared) {
                Ok(sketch) => sketch,
                Err(_) => {
                    self.lab.back(mark)?;
                    self.names.used = used;
                    *shared = before;
                    self.made.back(log);
                    self.outline(name, &uid, &profile, [0.0, 0.0], shared)?
                }
            }
        } else {
            self.outline(name, &uid, &profile, [0.0, 0.0], shared)?
        };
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

/// The profile's one curve where that is an ellipse all the way round:
/// its centre, the end of its major axis and its minor radius.
fn whole_ellipse(profile: &Profile) -> Option<(P2, P2, f64)> {
    let [f] = &profile.free[..] else { return None };
    let FreeShape::Ellipse {
        center,
        major,
        minor,
    } = &f.shape
    else {
        return None;
    };
    let last = f.points.len() - 1;
    (profile.curves.is_empty() && dist(f.points[0], f.points[last]) < MERGE)
        .then_some((*center, *major, *minor))
}

/// A slot with round ends along one of the sketch's axes.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Obround {
    /// 0: its long walls run along the sketch's x; 1: along y.
    pub along: usize,
    pub center: P2,
    /// Over its round ends.
    pub length: f64,
    pub width: f64,
}

/// The profile as a slot with round ends, where it is one: two equal
/// walls along x or y and two half circles between their ends.
pub fn obround(profile: &Profile) -> Option<Obround> {
    if profile.curves.len() != 4 || !profile.free.is_empty() {
        return None;
    }
    let lines: Vec<&Segment> = profile
        .curves
        .iter()
        .filter(|c| c.curve == Curve::Line)
        .collect();
    let arcs: Vec<(P2, f64)> = profile
        .curves
        .iter()
        .filter_map(|c| match c.curve {
            Curve::Arc { center, radius } => Some((center, radius)),
            Curve::Line => None,
        })
        .collect();
    let ([a, b], [(c, r), (e, q)]) = (&lines[..], &arcs[..]) else {
        return None;
    };
    let along = (0..2).find(|&k| {
        [a, b]
            .iter()
            .all(|l| (l.a[1 - k] - l.b[1 - k]).abs() < MERGE)
    })?;
    let across = 1 - along;
    let width = (a.a[across] - b.a[across]).abs();
    let between = dist(*c, *e);
    let fits = (r - q).abs() < MERGE
        && (2.0 * r - width).abs() < MERGE
        && (c[across] - e[across]).abs() < MERGE
        && (c[across] - 0.5 * (a.a[across] + b.a[across])).abs() < MERGE
        && (a.length() - between).abs() < MERGE
        && (b.length() - between).abs() < MERGE
        && between > MERGE;
    fits.then(|| Obround {
        along,
        center: [0.5 * (c[0] + e[0]), 0.5 * (c[1] + e[1])],
        length: between + width,
        width,
    })
}

impl Builder<'_, '_> {
    /// A slot with round ends: its width, its length over the ends and
    /// where its middle is.
    fn obround(
        &mut self,
        name: &str,
        plane: &str,
        profile: &Profile,
        o: Obround,
        shared: &mut Vec<String>,
    ) -> Result<String, String> {
        let mut at = 0;
        let mut value = |b: &mut Self, name: String, v: f64, what: &str| {
            if at == shared.len() {
                shared.push(b.length(&name, v, what)?);
            }
            at += 1;
            Ok::<String, String>(shared[at - 1].clone())
        };
        let (mut list, ids, points) = entities(profile);
        let n = list.len();
        let (zero, far, level) = (
            format!("p{}", n + 1),
            format!("p{}", n + 2),
            format!("c{}", n + 3),
        );
        list.push(json!({"id": zero, "type": "point", "at": [0.0, 0.0], "fixed": true}));
        list.push(json!({"id": far, "type": "point", "at": [10.0, 0.0], "fixed": true}));
        list.push(
            json!({"id": level, "type": "line", "start": zero, "end": far, "construction": true}),
        );
        let (mut ks, mut ds) = (Vec::new(), Vec::new());
        let mut k = 0;
        let mut id = || {
            k += 1;
            format!("k{k}")
        };
        let width = value(self, format!("{name}_W"), o.width, "width")?;
        let length = value(
            self,
            format!("{name}_L"),
            o.length,
            "length over the round ends",
        )?;
        let (along, across) = (o.along, 1 - o.along);
        let kinds = ["horizontal_distance", "vertical_distance"];
        let level_kind = ["horizontal", "vertical"][along];
        let lines: Vec<usize> = (0..4)
            .filter(|&i| profile.curves[i].curve == Curve::Line)
            .collect();
        for &i in &lines {
            ks.push(json!({"id": id(), "type": level_kind, "line": ids[i].0}));
        }
        ds.push(
            json!({"id": id(), "type": "line_distance", "a": ids[lines[0]].0,
                       "b": ids[lines[1]].0, "value": width}),
        );
        // The middle, where it is not the origin's.
        let mut middle = [None, None];
        for (axis, what) in [(0, "CX"), (1, "CY")] {
            if tidy(o.center[axis]) != 0.0 {
                middle[axis] = Some(value(
                    self,
                    format!("{name}_{what}"),
                    o.center[axis],
                    "of its middle",
                )?);
            }
        }
        let mut first = true;
        for (i, c) in profile.curves.iter().enumerate() {
            let Curve::Arc { center, .. } = c.curve else {
                continue;
            };
            let cp = list
                .iter()
                .find(|e| e["id"] == json!(ids[i].0))
                .and_then(|e| e["center"].as_str())
                .unwrap_or_default()
                .to_owned();
            // Each end's centre half the straight part from the middle.
            let sign = if center[along] < o.center[along] {
                "-"
            } else {
                "+"
            };
            let half = format!("{sign} ({length} - {width}) / 2");
            let place = match &middle[along] {
                Some(m) => format!("{m} {half}"),
                None => half.trim_start_matches("+ ").to_owned(),
            };
            ds.push(json!({"id": id(), "type": kinds[along], "a": zero, "b": cp,
                           "value": place, "signed": true}));
            if std::mem::take(&mut first) {
                match &middle[across] {
                    Some(m) => ds.push(json!({"id": id(), "type": kinds[across], "a": zero,
                                              "b": cp, "value": m, "signed": true})),
                    None => {
                        let level = ["horizontal_points", "vertical_points"][along];
                        ks.push(json!({"id": id(), "type": level, "a": zero, "b": cp}));
                    }
                }
            }
            for &j in &lines {
                let l = &profile.curves[j];
                let Some(p) = [c.a, c.b]
                    .into_iter()
                    .find(|p| dist(*p, l.a) < MERGE || dist(*p, l.b) < MERGE)
                else {
                    continue;
                };
                let at = &points
                    .iter()
                    .find(|q| dist(q.1, p) < MERGE)
                    .ok_or("a corner is missing")?
                    .0;
                ks.push(
                    json!({"id": id(), "type": "tangent", "a": ids[j].0, "b": ids[i].0, "at": at}),
                );
            }
        }
        let uid = self.feature(
            &format!("{name} outline"),
            json!({"type": "sketch", "plane": plane, "entities": list,
                   "constraints": ks, "dimensions": ds}),
        )?;
        Ok(uid)
    }

    /// An elliptic outline: its centre from the origin, its two radii and
    /// the angle of its major axis.
    fn ellipse(
        &mut self,
        name: &str,
        plane: &str,
        (center, major, minor): (P2, P2, f64),
        shared: &mut Vec<String>,
    ) -> Result<String, String> {
        let mut at = 0;
        let mut value = |b: &mut Self, name: String, v: f64, angle: bool, what: &str| {
            if at == shared.len() {
                shared.push(if angle {
                    b.angle(&name, v, what)?
                } else {
                    b.length(&name, v, what)?
                });
            }
            at += 1;
            Ok::<String, String>(shared[at - 1].clone())
        };
        let tidy2 = |p: P2| [tidy(p[0]), tidy(p[1])];
        let entities = json!([
            {"id": "p1", "type": "point", "at": [0.0, 0.0], "fixed": true},
            {"id": "p2", "type": "point", "at": [10.0, 0.0], "fixed": true},
            {"id": "c3", "type": "line", "start": "p1", "end": "p2", "construction": true},
            {"id": "p4", "type": "point", "at": tidy2(center)},
            {"id": "p5", "type": "point", "at": tidy2(major)},
            {"id": "c6", "type": "ellipse", "center": "p4", "major": "p5", "minor_radius": tidy(minor)},
            {"id": "c7", "type": "line", "start": "p4", "end": "p5", "construction": true},
        ]);
        let (mut ks, mut ds) = (Vec::new(), Vec::new());
        for (axis, kind, same, what) in [
            (0, "horizontal_distance", "vertical_points", "CX"),
            (1, "vertical_distance", "horizontal_points", "CY"),
        ] {
            if center[axis].abs() < LINEAR {
                ks.push(
                    json!({"id": format!("k{}", axis + 5), "type": same, "a": "p1", "b": "p4"}),
                );
            } else {
                let v = value(
                    self,
                    format!("{name}_{what}"),
                    center[axis],
                    false,
                    "of the centre",
                )?;
                ds.push(
                    json!({"id": format!("k{}", axis + 5), "type": kind, "a": "p1", "b": "p4",
                               "value": v, "signed": true}),
                );
            }
        }
        let d = [major[0] - center[0], major[1] - center[1]];
        let a = dist(major, center);
        let v = value(self, format!("{name}_A"), a, false, "major radius")?;
        ds.push(json!({"id": "k2", "type": "major_radius", "ellipse": "c6", "value": v}));
        let v = value(self, format!("{name}_B"), minor, false, "minor radius")?;
        ds.push(json!({"id": "k3", "type": "minor_radius", "ellipse": "c6", "value": v}));
        if d[1].abs() < ANGULAR * a {
            ks.push(json!({"id": "k4", "type": "horizontal", "line": "c7"}));
        } else if d[0].abs() < ANGULAR * a {
            ks.push(json!({"id": "k4", "type": "vertical", "line": "c7"}));
        } else {
            let v = value(
                self,
                format!("{name}_Axis_Angle"),
                (d[0] / a).acos(),
                true,
                "of the major axis",
            )?;
            ds.push(json!({"id": "k4", "type": "angle", "a": "c3", "b": "c7", "value": v}));
        }
        self.feature(
            &format!("{name} outline"),
            json!({"type": "sketch", "plane": plane, "entities": entities,
                   "constraints": ks, "dimensions": ds}),
        )
    }
}

/// The ellipse the points of a closed curve lie on (within the tolerance
/// free curves are told apart by), all the way round; none for another
/// curve.
pub fn ellipse_through(points: &[P2]) -> Option<Free<P2>> {
    let n = points.len();
    if n < 12 || dist(points[0], points[n - 1]) > MERGE {
        return None;
    }
    // About their mean, in units of their size: the fit is well posed.
    let mean = points[..n - 1]
        .iter()
        .fold([0.0, 0.0], |m, p| [m[0] + p[0], m[1] + p[1]])
        .map(|v| v / (n - 1) as f64);
    let size = points.iter().map(|p| dist(*p, mean)).fold(0.0, f64::max);
    if size < 10.0 * MERGE {
        return None;
    }
    // A x2 + B xy + C y2 + D x + E y = 1, by least squares.
    let mut m = [[0.0f64; 6]; 5];
    for p in &points[..n - 1] {
        let (x, y) = ((p[0] - mean[0]) / size, (p[1] - mean[1]) / size);
        let row = [x * x, x * y, y * y, x, y];
        for i in 0..5 {
            for j in 0..5 {
                m[i][j] += row[i] * row[j];
            }
            m[i][5] += row[i];
        }
    }
    for i in 0..5 {
        let pivot = (i..5).max_by(|&a, &b| m[a][i].abs().total_cmp(&m[b][i].abs()))?;
        m.swap(i, pivot);
        if m[i][i].abs() < 1e-12 {
            return None;
        }
        for r in 0..5 {
            if r != i {
                let k = m[r][i] / m[i][i];
                #[allow(clippy::needless_range_loop)]
                for c in i..6 {
                    m[r][c] -= k * m[i][c];
                }
            }
        }
    }
    let [a, b, c, d, e] = std::array::from_fn(|i| m[i][5] / m[i][i]);
    let det = a * c - 0.25 * b * b;
    if det <= 1e-12 {
        return None;
    }
    // The centre, and the form about it: (x - c)' M (x - c) = k.
    let center = [
        -0.5 * (c * d - 0.5 * b * e) / det,
        -0.5 * (a * e - 0.5 * b * d) / det,
    ];
    let k = 1.0 - 0.5 * (d * center[0] + e * center[1]);
    let half = 0.5 * (a + c);
    let root = (0.25 * (a - c) * (a - c) + 0.25 * b * b).sqrt();
    let (small, large) = (half - root, half + root);
    if k <= 0.0 || small <= 0.0 {
        return None;
    }
    let (major, minor) = ((k / small).sqrt() * size, (k / large).sqrt() * size);
    // The direction of the major axis: the vector of the smaller value.
    let u = if root < 1e-12 {
        [1.0, 0.0]
    } else if b.abs() > 1e-12 {
        let v = [0.5 * b, small - a];
        let l = v[0].hypot(v[1]);
        [v[0] / l, v[1] / l]
    } else if a < c {
        [1.0, 0.0]
    } else {
        [0.0, 1.0]
    };
    let center = [mean[0] + center[0] * size, mean[1] + center[1] * size];
    let on = points.iter().all(|p| {
        let v = [p[0] - center[0], p[1] - center[1]];
        let (x, y) = (v[0] * u[0] + v[1] * u[1], v[1] * u[0] - v[0] * u[1]);
        // How far from the ellipse, nearly: along the line to the centre.
        let r = ((x / major).powi(2) + (y / minor).powi(2)).sqrt();
        (r - 1.0).abs() * x.hypot(y) < crate::curves::CHAIN
    });
    if !on {
        return None;
    }
    let at = |t: f64| {
        let (x, y) = (major * t.cos(), minor * t.sin());
        [
            center[0] + x * u[0] - y * u[1],
            center[1] + x * u[1] + y * u[0],
        ]
    };
    Some(Free {
        shape: FreeShape::Ellipse {
            center,
            major: at(0.0),
            minor,
        },
        points: (0..=128).map(|i| at(TAU * i as f64 / 128.0)).collect(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn two_walls_and_two_half_circles_are_a_slot() {
        let slot = |turned: bool| {
            let p = |x: f64, y: f64| if turned { [-y, x] } else { [x, y] };
            Profile {
                curves: vec![
                    Segment::line(p(24.0, -2.0), p(36.0, -2.0)),
                    Segment {
                        a: p(36.0, -2.0),
                        b: p(36.0, 2.0),
                        curve: Curve::Arc {
                            center: p(36.0, 0.0),
                            radius: 2.0,
                        },
                    },
                    Segment::line(p(36.0, 2.0), p(24.0, 2.0)),
                    Segment {
                        a: p(24.0, 2.0),
                        b: p(24.0, -2.0),
                        curve: Curve::Arc {
                            center: p(24.0, 0.0),
                            radius: 2.0,
                        },
                    },
                ],
                ..Profile::default()
            }
        };
        let o = obround(&slot(false)).expect("a slot");
        assert_eq!(o.along, 0);
        assert!((o.length - 16.0).abs() < 1e-9 && (o.width - 4.0).abs() < 1e-9);
        assert!(dist(o.center, [30.0, 0.0]) < 1e-9);
        let o = obround(&slot(true)).expect("a slot");
        assert_eq!(o.along, 1);
        assert!(dist(o.center, [0.0, 30.0]) < 1e-9);
        // Ends of another radius: a rounded rectangle, no slot.
        let mut other = slot(false);
        other.curves[1].curve = Curve::Arc {
            center: [34.0, 0.0],
            radius: 2.8284271247461903,
        };
        assert!(obround(&other).is_none());
    }

    #[test]
    fn points_of_an_ellipse_are_one() {
        let turn = 0.4f64;
        let at = |t: f64| {
            let (x, y) = (4.0 * t.cos(), 2.0 * t.sin());
            [
                30.0 + x * turn.cos() - y * turn.sin(),
                -7.0 + x * turn.sin() + y * turn.cos(),
            ]
        };
        let points: Vec<P2> = (0..=96).map(|i| at(0.3 + TAU * i as f64 / 96.0)).collect();
        let found = ellipse_through(&points).expect("an ellipse");
        let FreeShape::Ellipse {
            center,
            major,
            minor,
        } = found.shape
        else {
            panic!("no ellipse");
        };
        assert!(dist(center, [30.0, -7.0]) < 1e-9);
        assert!((minor - 2.0).abs() < 1e-9);
        assert!((dist(major, center) - 4.0).abs() < 1e-9);
        let d = [(major[0] - center[0]) / 4.0, (major[1] - center[1]) / 4.0];
        assert!((d[0] * turn.sin() - d[1] * turn.cos()).abs() < 1e-9);
        // A rounded square is none.
        let square: Vec<P2> = (0..=96)
            .map(|i| {
                let t = TAU * i as f64 / 96.0;
                let r = 1.0 / (t.cos().powi(4) + t.sin().powi(4)).powf(0.25);
                [r * t.cos(), r * t.sin()]
            })
            .collect();
        assert!(ellipse_through(&square).is_none());
        // An open arc is none.
        assert!(ellipse_through(&points[..60]).is_none());
    }
}
