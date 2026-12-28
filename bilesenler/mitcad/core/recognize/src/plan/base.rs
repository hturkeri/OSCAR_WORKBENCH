// SPDX-License-Identifier: MIT
//! The base of a body: what the rows of tools are added to and cut from.

use std::f64::consts::TAU;

use serde_json::{Value, json};

use crate::arrangement::{Arrangement, P2, Segment, dist};
use crate::build::Builder;
use crate::curves::Free;
use crate::geom::{
    ANGULAR, Axis, Face, LINEAR, Shape, Surface, Vec3, add, cross, dot, mul, norm, sub, unit,
};
use crate::lab::Lab;
use crate::turned::{Frame, face_samples, meridian};

use super::bench::CLEAR;
use super::profile::{Plane, Profile, plain_sketch};

/// What the rows of tools are added to and cut from.
#[derive(Debug, Clone)]
pub enum Base {
    /// A profile in the meridian plane of `frame`, turned about its axis;
    /// `sector`: where a sector of it starts and how far it goes.
    Turned {
        frame: Frame,
        sector: Option<(f64, f64)>,
        profile: Profile,
    },
    /// A profile in the cross plane of `frame`, pushed along its axis
    /// between the positions `from` and `to`: a bracket, a clip, a plate.
    /// The frame's axis is no axis of the body: it stands at the corner of
    /// the profile's box and only tells where the rows are.
    Extruded {
        frame: Frame,
        profile: Profile,
        from: f64,
        to: f64,
    },
}

impl Base {
    /// What it is called in the report.
    pub fn kind(&self) -> &'static str {
        match self {
            Base::Turned { .. } => "turned",
            Base::Extruded { .. } => "extruded",
        }
    }
    /// The frame the places of the rows are told in.
    pub fn frame(&self) -> Frame {
        match self {
            Base::Turned { frame, .. } | Base::Extruded { frame, .. } => *frame,
        }
    }
    /// How many areas its profile takes.
    pub fn areas(&self) -> usize {
        match self {
            Base::Turned { profile, .. } | Base::Extruded { profile, .. } => profile.inside.len(),
        }
    }
    /// Whether a face of a body is one the base makes: a lump's other
    /// faces are its own, and tell its tool.
    pub fn explains(&self, shape: &Shape, face: &Face) -> bool {
        match self {
            Base::Turned { frame, .. } => meridian(shape, face, &frame.axis).is_some(),
            Base::Extruded {
                frame,
                profile,
                from,
                to,
            } => pushed_explains(&frame.cross_plane(), profile, *from, *to, shape, face),
        }
    }
    /// Its features, before the rows.
    pub fn build(&self, b: &mut Builder) -> Result<(), String> {
        match self {
            Base::Turned { frame, profile, .. } => b.base(frame, profile),
            Base::Extruded {
                frame,
                profile,
                from,
                to,
            } => b.extruded(frame, profile, *from, *to),
        }
    }
    /// What comes after the rows: a sector is cut last from the whole
    /// ring, so that a count or the sector's angle can be changed.
    pub fn finish(&self, b: &mut Builder) -> Result<(), String> {
        match self {
            Base::Turned {
                frame,
                sector: Some((from, to)),
                profile,
            } => {
                b.sector(frame, profile, *from, *to)?;
                b.gather()
            }
            Base::Turned { sector: None, .. } | Base::Extruded { .. } => Ok(()),
        }
    }
}

pub fn revolve(regions: Vec<Value>, frame: &Frame, angle: Option<f64>) -> Value {
    let extent = match angle {
        Some(a) => json!({"type": "angle", "angle": a}),
        None => json!({"type": "full"}),
    };
    json!({"type": "revolve", "profiles": regions, "extent": extent, "operation": "new_body",
           "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}})
}

pub fn turned_body(
    lab: &mut Lab,
    frame: &Frame,
    profile: &Profile,
    angle: Option<f64>,
) -> Result<Vec<String>, String> {
    let sketch = plain_sketch(lab, &frame.meridian_plane(), profile)?;
    let regions = lab.regions(&sketch, &profile.inside)?;
    let uid = lab.feature("", revolve(regions, frame, angle))?;
    if profile.inside.len() == 1 {
        Ok(vec![format!("{uid}.b0")])
    } else {
        lab.made(&uid)
    }
}

/// Whether a face of a lump lies on a profile pushed along its plane's
/// normal: on one of its two ends, or on a wall of its outline.
pub fn pushed_explains(
    plane: &Plane,
    profile: &Profile,
    from: f64,
    to: f64,
    shape: &Shape,
    face: &Face,
) -> bool {
    let d = plane.normal();
    match face.surface {
        Surface::Plane { origin, normal } if norm(cross(normal, d)) < ANGULAR => {
            let t = dot(sub(origin, plane.origin), d);
            (t - from).abs() < LINEAR || (t - to).abs() < LINEAR
        }
        Surface::Plane { .. } | Surface::Cylinder { .. } | Surface::Other
            if runs_along(shape, face, d) =>
        {
            face_samples(shape, face).iter().all(|p| {
                let q = plane.to(*p);
                profile.curves.iter().any(|c| c.distance(q) < 2.0 * LINEAR)
                    || profile.free.iter().any(|f| {
                        f.points
                            .windows(2)
                            .any(|w| Segment::line(w[0], w[1]).distance(q) < 5.0 * LINEAR)
                    })
            })
        }
        _ => false,
    }
}

/// A profile in a plane pushed along the plane's normal, as a trial body.
pub fn extruded_body(
    lab: &mut Lab,
    plane: &Plane,
    profile: &Profile,
    from: f64,
    to: f64,
) -> Result<Vec<String>, String> {
    let sketch = plain_sketch(lab, plane, profile)?;
    let regions = lab.regions(&sketch, &profile.inside)?;
    let uid = lab.feature(
        "",
        json!({"type": "extrude", "profiles": regions, "operation": "new_body",
               "start": {"type": "offset", "offset": from},
               "extent": {"type": "distance", "distance": to - from}}),
    )?;
    if profile.inside.len() == 1 {
        Ok(vec![format!("{uid}.b0")])
    } else {
        lab.made(&uid)
    }
}

/// Whether a face runs along a direction: a plane that holds it, a
/// cylinder about a line along it, a free form with straight sides along
/// it.
pub fn runs_along(shape: &Shape, f: &Face, d: Vec3) -> bool {
    match f.surface {
        Surface::Plane { normal, .. } => dot(normal, d).abs() < 5.0 * ANGULAR,
        Surface::Cylinder { axis, .. } => axis.parallel(d),
        Surface::Other => {
            let lines: Vec<&crate::geom::Edge> = f
                .edges
                .iter()
                .map(|&e| &shape.edges[e])
                .filter(|e| e.line)
                .collect();
            !lines.is_empty()
                && lines
                    .iter()
                    .all(|g| norm(cross(unit(sub(g.end, g.start)), d)) < 5.0 * ANGULAR)
        }
        _ => false,
    }
}

/// The directions a body may be pushed along, by measured area: for each
/// normal of a plane and each axis of a cylinder, the share of the body's
/// area that is square to it (ends) or runs along it (walls). The largest
/// share first; a bent sheet scores highest along its bend lines, a plate
/// along its thickness.
pub fn directions(shape: &Shape) -> Vec<(Vec3, f64)> {
    let mut list: Vec<Vec3> = Vec::new();
    for f in &shape.faces {
        let d = match f.surface {
            Surface::Plane { normal, .. } => normal,
            Surface::Cylinder { axis, .. } => axis.dir,
            _ => continue,
        };
        if !list.iter().any(|o| norm(cross(*o, d)) < ANGULAR) {
            list.push(crate::turned::positive(unit(d)));
        }
    }
    let all: f64 = shape.faces.iter().map(|f| f.area).sum();
    let mut scored: Vec<(Vec3, f64)> = list
        .into_iter()
        .map(|d| {
            let area: f64 = shape
                .faces
                .iter()
                .filter(|f| {
                    matches!(f.surface, Surface::Plane { normal, .. } if norm(cross(normal, d)) < ANGULAR)
                        || runs_along(shape, f, d)
                })
                .map(|f| f.area)
                .sum();
            (d, area / all.max(1e-12))
        })
        .collect();
    scored.sort_by(|a, b| b.1.total_cmp(&a.1));
    scored
}

/// What the walls of a body along `d` look like seen along it: lines for
/// planes, arcs for cylinders, the end curve of a free form (and the
/// curve itself, for the sketch). None where a free-form wall has no end
/// across the direction.
pub fn shadow(shape: &Shape, plane: &Plane, d: Vec3) -> Option<(Vec<Segment>, Vec<Free<P2>>)> {
    let mut curves = Vec::new();
    let mut known = Vec::new();
    for f in &shape.faces {
        if !runs_along(shape, f, d) {
            continue;
        }
        let points: Vec<P2> = face_samples(shape, f)
            .iter()
            .map(|p| plane.to(*p))
            .collect();
        match f.surface {
            Surface::Plane { .. } => {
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
            Surface::Cylinder { axis: own, radius } => {
                let c = plane.to(own.origin);
                curves.push(arc_through(c, radius, &points)?);
            }
            Surface::Other => {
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
    Some((curves, known))
}

/// The arc of a circle that points on it span: what the widest gap
/// between them leaves; the whole circle where they go all round.
pub fn arc_through(center: P2, radius: f64, points: &[P2]) -> Option<Segment> {
    let mut angles: Vec<f64> = points
        .iter()
        .map(|p| (p[1] - center[1]).atan2(p[0] - center[0]).rem_euclid(TAU))
        .collect();
    angles.sort_by(f64::total_cmp);
    let n = angles.len();
    let (gap, at) = (0..n)
        .map(|i| {
            let next = if i + 1 < n {
                angles[i + 1]
            } else {
                angles[0] + TAU
            };
            (next - angles[i], i)
        })
        .max_by(|a, b| a.0.total_cmp(&b.0))?;
    let from = angles[(at + 1) % n];
    Some(if gap < TAU / 20.0 {
        Segment::arc(center, radius, 0.0, TAU)
    } else {
        Segment::arc(center, radius, from, from + TAU - gap)
    })
}

/// The frame of a body pushed along `d`: its axis along `d` through the
/// corner of the shadow's box, at the body's lower end; angles count from
/// the direction of the longest straight wall. With it the shadow in the
/// frame's cross plane, and how far the body goes along the axis.
#[allow(clippy::type_complexity)]
pub fn extruded_frame(
    shape: &Shape,
    d: Vec3,
) -> Option<(Frame, Vec<Segment>, Vec<Free<P2>>, (f64, f64))> {
    let d = unit(d);
    let points: Vec<Vec3> = shape
        .faces
        .iter()
        .flat_map(|f| face_samples(shape, f))
        .collect();
    let start = *points.first()?;
    // The longest straight wall gives the sketch's x.
    let mut x = crate::geom::any_normal(d);
    let mut longest = 0.0;
    for f in &shape.faces {
        if let Surface::Plane { normal, .. } = f.surface
            && dot(normal, d).abs() < 5.0 * ANGULAR
        {
            let along = unit(cross(d, normal));
            let (lo, hi) = face_samples(shape, f)
                .iter()
                .map(|p| dot(*p, along))
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                    (l.min(t), h.max(t))
                });
            if hi - lo > longest + LINEAR {
                longest = hi - lo;
                x = crate::turned::positive(along);
            }
        }
    }
    let y = cross(d, x);
    let range = |v: Vec3| {
        points
            .iter()
            .map(|p| dot(sub(*p, start), v))
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                (l.min(t), h.max(t))
            })
    };
    let ((x0, _), (y0, _), (t0, t1)) = (range(x), range(y), range(d));
    let frame = Frame {
        axis: Axis::new(add(start, add(mul(x, x0), mul(y, y0))), d),
        zero: x,
    };
    // The axis' origin is its point nearest the model's.
    let s = dot(sub(start, frame.axis.origin), d);
    let (curves, known) = shadow(shape, &frame.cross_plane(), d)?;
    Some((frame, curves, known, (s + t0, s + t1)))
}

/// Where the flat faces of a body square to a frame's axis stand along
/// it, those of at least `least` area, in order.
pub fn levels(shape: &Shape, frame: &Frame, least: f64) -> Vec<f64> {
    let d = frame.axis.dir;
    let mut out: Vec<f64> = shape
        .faces
        .iter()
        .filter(|f| f.area >= least)
        .filter_map(|f| match f.surface {
            Surface::Plane { origin, normal } if norm(cross(normal, d)) < ANGULAR => {
                Some(dot(sub(origin, frame.axis.origin), d))
            }
            _ => None,
        })
        .collect();
    out.sort_by(f64::total_cmp);
    out.dedup_by(|a, b| (*a - *b).abs() < 10.0 * LINEAR);
    out
}

/// The stretch of the direction a footprint is pushed along that is the
/// base's. `cuts` part the body's length (flat faces across the
/// direction), `filled[k]` is the share of material in the footprint's
/// widest area between `cuts[k]` and `cuts[k + 1]`. The base goes from
/// the first part that is mostly material to the last, by the limit an
/// area across the direction is the base's by, where that is not the
/// whole length and is itself mostly material: a duct that goes on as a
/// narrower pipe and has a wall across it is the duct from its first
/// end to its last, the pipe a feature on its end and the wall one
/// taken out of it.
pub fn stretch(cuts: &[f64], filled: &[f64]) -> Option<(f64, f64)> {
    if cuts.len() != filled.len() + 1 {
        return None;
    }
    let first = filled.iter().position(|f| *f >= 0.5)?;
    let last = filled.iter().rposition(|f| *f >= 0.5)?;
    if first == 0 && last + 1 == filled.len() {
        return None;
    }
    let (lo, hi) = (cuts[first], cuts[last + 1]);
    let material: f64 = (first..=last)
        .map(|k| filled[k] * (cuts[k + 1] - cuts[k]))
        .sum();
    (material >= 0.5 * (hi - lo)).then_some((lo, hi))
}

/// The shares of material in the areas of a shadow, each pushed along the
/// frame's axis as far as the body goes.
pub fn extruded_shares(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    (from, to): (f64, f64),
    arrangement: &Arrangement,
    known: &[Free<P2>],
) -> Result<Vec<f64>, String> {
    let mut out = Vec::new();
    for (i, area) in arrangement.areas.iter().enumerate() {
        if area.area <= 0.0 {
            out.push(0.0);
            continue;
        }
        out.push(extruded_share(
            lab,
            body,
            frame,
            (from, to),
            arrangement,
            known,
            i,
        )?);
    }
    Ok(out)
}

/// The share of material in one area of a shadow pushed from `from` to
/// `to` along the frame's axis.
pub fn extruded_share(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    (from, to): (f64, f64),
    arrangement: &Arrangement,
    known: &[Free<P2>],
    i: usize,
) -> Result<f64, String> {
    let plane = frame.cross_plane();
    let all: f64 = arrangement.areas.iter().map(|a| a.area.max(0.0)).sum();
    let area = &arrangement.areas[i];
    let mark = lab.mark();
    // A little inside the area and its ends: no faces on the body's.
    let clear = Profile::of(arrangement, &[i], &[]).grown(-CLEAR);
    let share = clear
        .ok_or_else(|| "too narrow".to_owned())
        .and_then(|p| extruded_body(lab, &plane, &p, from + CLEAR, to - CLEAR))
        .and_then(|t| {
            let whole = lab.volumes(&t)?;
            let mut shared = lab.interference(&t, body)?;
            // Nothing in a large area may be the kernel finding nothing
            // between walls a hair apart (a plate round pins of a
            // free-form section, which the area's holes follow as chains
            // of arcs): there the booleans tell.
            if shared <= 0.0 && area.area > 0.05 * all {
                shared = lab.overlaps(&t, &[body.to_owned()]).unwrap_or(0.0);
            }
            Ok(shared / whole)
        });
    lab.back(mark)?;
    let share = share.or_else(|_| {
        let mark = lab.mark();
        let profile = Profile::of(arrangement, &[i], known);
        let share = extruded_body(lab, &plane, &profile, from, to).and_then(|t| {
            let whole = lab.volumes(&t)?;
            Ok(lab.overlaps(&t, &[body.to_owned()])? / whole)
        });
        lab.back(mark)?;
        share
    });
    Ok(share.unwrap_or(0.0))
}

/// A block with its sides along the axes, for tests.
#[cfg(test)]
pub(crate) fn block(lo: Vec3, hi: Vec3) -> Shape {
    use crate::geom::Edge;
    let corner =
        |k: usize| -> Vec3 { std::array::from_fn(|i| if k >> i & 1 == 0 { lo[i] } else { hi[i] }) };
    let mut shape = Shape::default();
    // Twelve edges: two corners that differ in one coordinate.
    let mut ends = Vec::new();
    for a in 0..8usize {
        for i in 0..3 {
            let b = a | 1 << i;
            if b != a {
                ends.push((a, b));
                let (p, q) = (corner(a), corner(b));
                shape.edges.push(Edge {
                    name: String::new(),
                    line: true,
                    circle: None,
                    start: p,
                    end: q,
                    min: p,
                    max: q,
                    length: norm(sub(q, p)),
                    faces: Vec::new(),
                    free: None,
                });
            }
        }
    }
    for i in 0..3 {
        for side in 0..2usize {
            let mut normal = [0.0; 3];
            normal[i] = if side == 0 { -1.0 } else { 1.0 };
            let edges: Vec<usize> = (0..ends.len())
                .filter(|&e| ends[e].0 >> i & 1 == side && ends[e].1 >> i & 1 == side)
                .collect();
            let (j, k) = ((i + 1) % 3, (i + 2) % 3);
            let index = shape.faces.len();
            shape.faces.push(Face {
                index,
                name: String::new(),
                surface: Surface::Plane {
                    origin: if side == 0 { lo } else { hi },
                    normal,
                },
                area: (hi[j] - lo[j]) * (hi[k] - lo[k]),
                min: lo,
                max: hi,
                edges,
            });
        }
    }
    shape
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_stretch_is_the_base_where_the_footprint_is_material() {
        // A pipe, a duct, a wall across it, the duct again.
        let cuts = [-230.0, -150.0, 0.0, 6.0, 90.0];
        assert_eq!(stretch(&cuts, &[0.1, 1.0, 0.0, 1.0]), Some((-150.0, 90.0)));
        // A plate under its pins.
        assert_eq!(stretch(&[0.0, 2.0, 12.0], &[1.0, 0.0]), Some((0.0, 2.0)));
        // Material all along, or none: no stretch of its own.
        assert_eq!(stretch(&[0.0, 5.0, 9.0], &[0.9, 0.8]), None);
        assert_eq!(stretch(&[0.0, 5.0, 9.0], &[0.2, 0.3]), None);
        // Two thin plates far apart are no base between them.
        assert_eq!(
            stretch(&[-5.0, 0.0, 1.0, 100.0, 101.0], &[0.0, 1.0, 0.0, 1.0]),
            None
        );
        assert_eq!(stretch(&[0.0, 1.0], &[1.0, 1.0]), None);
    }

    #[test]
    fn levels_are_where_the_large_flat_faces_across_the_axis_stand() {
        let shape = block([0.0; 3], [10.0, 8.0, 3.0]);
        let frame = Frame::new(Axis::new([0.0; 3], [0.0, 0.0, 1.0]));
        assert_eq!(levels(&shape, &frame, 50.0), vec![0.0, 3.0]);
        assert!(levels(&shape, &frame, 100.0).is_empty());
    }

    #[test]
    fn a_plate_is_pushed_along_any_of_its_sides() {
        // Every face of a block is an end across a side or a wall along it.
        let d = directions(&block([0.0; 3], [10.0, 8.0, 1.0]));
        assert_eq!(d.len(), 3);
        assert!(d.iter().all(|x| (x.1 - 1.0).abs() < 1e-12));
    }

    #[test]
    fn a_block_s_shadow_along_a_side_is_a_rectangle() {
        let shape = block([0.0; 3], [10.0, 8.0, 1.0]);
        let (frame, curves, known, (from, to)) =
            extruded_frame(&shape, [0.0, 0.0, 1.0]).expect("a block has walls");
        assert!(known.is_empty());
        assert!((to - from - 1.0).abs() < 1e-9);
        assert!(frame.axis.parallel([0.0, 0.0, 1.0]));
        let a = Arrangement::closed(curves, 1.0);
        assert_eq!(a.areas.iter().filter(|x| x.area > 0.0).count(), 1);
        let area = a.areas.iter().map(|x| x.area).fold(0.0, f64::max);
        assert!((area - 80.0).abs() < 1e-6);
        // The ends are the base's, the walls lie on its outline.
        let base = Base::Extruded {
            frame,
            profile: Profile::of(&a, &[0], &[]),
            from,
            to,
        };
        assert!(shape.faces.iter().all(|f| base.explains(&shape, f)));
    }

    #[test]
    fn an_arc_is_what_the_widest_gap_leaves() {
        let on = |a: f64| [2.0 + 3.0 * a.cos(), 1.0 + 3.0 * a.sin()];
        let quarter: Vec<P2> = (0..=6)
            .map(|k| on(0.5 + 0.25 * TAU * k as f64 / 6.0))
            .collect();
        let arc = arc_through([2.0, 1.0], 3.0, &quarter).unwrap();
        assert!(dist(arc.a, on(0.5)) < 1e-9 && dist(arc.b, on(0.5 + 0.25 * TAU)) < 1e-9);
        let round: Vec<P2> = (0..24).map(|k| on(TAU * k as f64 / 24.0)).collect();
        let whole = arc_through([2.0, 1.0], 3.0, &round).unwrap();
        assert!(dist(whole.a, whole.b) < 1e-9);
    }
}
