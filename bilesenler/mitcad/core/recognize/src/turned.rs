// SPDX-License-Identifier: MIT
//! Which faces of a body are surfaces of revolution about an axis, and
//! their meridian curves in (position along the axis, radius).

use std::f64::consts::{PI, TAU};

use crate::arrangement::{P2, Segment, dist};
use crate::geom::{
    ANGULAR, Axis, Edge, Face, LINEAR, Shape, Surface, Vec3, add, any_normal, cross, dot, mul,
    norm, sub, turn, unit,
};

/// An axis and the direction its angles count from.
#[derive(Debug, Clone, Copy)]
pub struct Frame {
    pub axis: Axis,
    pub zero: Vec3,
}

impl Frame {
    /// Angles count from the side of the model axis the frame's own axis
    /// is away from, else from a coordinate direction.
    pub fn new(axis: Axis) -> Self {
        Self {
            axis,
            zero: any_normal(axis.dir),
        }
    }
    /// [`Frame::new`], turned away from the seams of the shape's faces
    /// about the axis where one lies in its zero plane: what is turned on
    /// that plane has its own seams there, and the kernel cannot cut one
    /// body from the other along a seam they share. Then the plane goes
    /// through the middle of the widest gap between the shape's corners
    /// (between two vanes, not through one's foot).
    pub fn clear_of_seams(axis: Axis, shape: &Shape) -> Self {
        let frame = Self::new(axis);
        let angle = |p: Vec3| (axis.distance(p) > LINEAR).then(|| frame.angle(p).rem_euclid(TAU));
        let at_zero = |a: f64| a.min(TAU - a) < 10.0 * ANGULAR;
        let on_plane = shape.edges.iter().filter(|e| e.seam()).any(|e| {
            let at: Vec<f64> = [e.start, e.point(0.5), e.end]
                .into_iter()
                .filter_map(angle)
                .collect();
            !at.is_empty() && at.iter().all(|&a| at_zero(a))
        });
        if !on_plane {
            return frame;
        }
        let mut corners: Vec<f64> = shape
            .edges
            .iter()
            .flat_map(|e| [e.start, e.end])
            .filter_map(angle)
            .collect();
        corners.sort_by(f64::total_cmp);
        let Some((&first, &last)) = corners.first().zip(corners.last()) else {
            return frame;
        };
        let mut widest = (first + TAU - last, last + 0.5 * (first + TAU - last));
        for w in corners.windows(2) {
            if w[1] - w[0] > widest.0 {
                widest = (w[1] - w[0], 0.5 * (w[0] + w[1]));
            }
        }
        frame.turned(widest.1)
    }
    pub fn side(&self) -> Vec3 {
        cross(self.axis.dir, self.zero)
    }
    pub fn angle(&self, p: Vec3) -> f64 {
        self.axis.angle(p, self.zero)
    }
    pub fn turned(&self, angle: f64) -> Self {
        Self {
            axis: self.axis,
            zero: turn(self.zero, self.axis.dir, angle),
        }
    }
}

/// Points along an edge, close enough together to give its extent.
pub fn samples(e: &Edge) -> Vec<Vec3> {
    if let Some(f) = &e.free {
        return f.points.clone();
    }
    let n = if e.circle.is_some() { 24 } else { 2 };
    (0..=n).map(|k| e.point(k as f64 / n as f64)).collect()
}

pub fn face_samples(shape: &Shape, f: &Face) -> Vec<Vec3> {
    f.edges
        .iter()
        .flat_map(|&e| samples(&shape.edges[e]))
        .collect()
}

/// The coaxial circle or arc edges of a face, as (position, radius).
fn rims(shape: &Shape, f: &Face, axis: &Axis) -> Vec<P2> {
    f.edges
        .iter()
        .filter_map(|&e| {
            let (c, r, n) = shape.edges[e].circle?;
            (axis.parallel(n) && axis.distance(c) < LINEAR).then(|| [axis.sr(c)[0], r])
        })
        .collect()
}

/// The meridian curves of a face turned about the axis; none for another
/// face.
pub fn meridian(shape: &Shape, f: &Face, axis: &Axis) -> Option<Vec<Segment>> {
    let points: Vec<P2> = face_samples(shape, f).iter().map(|p| axis.sr(*p)).collect();
    let range = |k: usize| {
        points
            .iter()
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(lo, hi), p| {
                (lo.min(p[k]), hi.max(p[k]))
            })
    };
    match f.surface {
        Surface::Plane { origin, normal } if axis.parallel(normal) => {
            let s = axis.sr(origin)[0];
            let (mut lo, hi) = range(1);
            // Without a rim at its innermost point the face may reach the
            // axis (a disk with holes); a curve too many does no harm.
            if !rims(shape, f, axis)
                .iter()
                .any(|r| (r[1] - lo).abs() < LINEAR)
                || lo >= hi - LINEAR
            {
                lo = 0.0;
            }
            Some(vec![Segment::line([s, lo], [s, hi])])
        }
        Surface::Cylinder { axis: own, radius } if axis.same_line(own.origin, own.dir) => {
            let (lo, hi) = range(0);
            Some(vec![Segment::line([lo, radius], [hi, radius])])
        }
        Surface::Cone { axis: own, at, .. } if axis.same_line(own.origin, own.dir) => {
            let (lo, hi) = range(0);
            let ends = |s: f64| points.iter().copied().find(|p| (p[0] - s).abs() < LINEAR);
            let (mut a, mut b) = (ends(lo)?, ends(hi)?);
            if dist(a, b) < 10.0 * LINEAR {
                // One rim: up to the apex. The cone's own point gives the slope.
                let c = [axis.sr(at)[0], f64::NAN];
                let Surface::Cone {
                    radius, half_angle, ..
                } = f.surface
                else {
                    return None;
                };
                let slope = half_angle.tan().abs();
                let grows = if (c[0] - a[0]).abs() > LINEAR {
                    ((radius - a[1]) / (c[0] - a[0])).signum()
                } else {
                    1.0
                };
                b = [a[0] - grows * a[1] / slope, 0.0];
                if b[0] < a[0] {
                    std::mem::swap(&mut a, &mut b);
                }
            }
            Some(vec![Segment::line(a, b)])
        }
        Surface::Sphere { center, radius } if axis.distance(center) < LINEAR => {
            let c = [axis.sr(center)[0], 0.0];
            Some(vec![Segment::arc(c, radius, 0.0, PI)])
        }
        Surface::Torus {
            center,
            axis: own,
            major,
            minor,
        } if axis.same_line(own.origin, own.dir) && axis.distance(center) < LINEAR => {
            let c = [axis.sr(center)[0], major];
            let mut angles: Vec<f64> = points
                .iter()
                .map(|p| (p[1] - c[1]).atan2(p[0] - c[0]).rem_euclid(TAU))
                .collect();
            angles.sort_by(f64::total_cmp);
            // The arc is what the widest gap between the points leaves.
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
            // A ring that crosses its axis: the far side is one arc.
            let crossed = major < minor
                && points
                    .iter()
                    .any(|p| (dist(*p, c) - minor).abs() > 2.0 * LINEAR);
            if gap < PI - 0.05 || gap > TAU - 1e-4 || crossed {
                return Some(vec![Segment::arc(c, minor, 0.0, TAU)]);
            }
            let from = angles[(at + 1) % n];
            Some(vec![Segment::arc(c, minor, from, from + TAU - gap)])
        }
        Surface::Other => {
            // A free curve turned: one of its edges is the curve, in a
            // plane through the axis, and all others end on it.
            let own = f.edges.iter().map(|&e| &shape.edges[e]).find(|e| {
                (e.line || e.free.is_some())
                    && e.length > 10.0 * LINEAR
                    && in_meridian(&samples(e), axis)
            })?;
            let curve: Vec<P2> = samples(own).iter().map(|p| axis.sr(*p)).collect();
            let chain = crate::curves::chain(&curve, crate::curves::CHAIN);
            let near = |p: Vec3| {
                let q = axis.sr(p);
                chain.iter().any(|s| s.distance(q) < 2.0 * LINEAR)
            };
            f.edges
                .iter()
                .all(|&e| {
                    let e = &shape.edges[e];
                    near(e.start) && near(e.end) && near(e.point(0.5))
                })
                .then_some(chain)
        }
        _ => None,
    }
}

/// Whether the points lie in one plane through the axis, on one side.
pub fn in_meridian(points: &[Vec3], axis: &Axis) -> bool {
    let away = |p: Vec3| sub(p, axis.at(axis.sr(p)[0]));
    let Some(far) = points
        .iter()
        .map(|p| away(*p))
        .max_by(|a, b| norm(*a).total_cmp(&norm(*b)))
    else {
        return false;
    };
    if norm(far) < LINEAR {
        return false;
    }
    let far = unit(far);
    points.iter().all(|p| {
        let v = away(*p);
        norm(sub(v, mul(far, dot(v, far)))) < LINEAR && dot(v, far) > -LINEAR
    })
}

/// The axes the body's cylinders, cones and rings turn about, the one with
/// the most area first.
pub fn axes(shape: &Shape) -> Vec<(Axis, f64)> {
    let mut list: Vec<(Axis, f64)> = Vec::new();
    for f in &shape.faces {
        let axis = match f.surface {
            Surface::Cylinder { axis, .. }
            | Surface::Cone { axis, .. }
            | Surface::Torus { axis, .. } => axis,
            _ => continue,
        };
        match list
            .iter_mut()
            .find(|(a, _)| a.same_line(axis.origin, axis.dir))
        {
            Some((_, area)) => *area += f.area,
            None => list.push((axis, f.area)),
        }
    }
    // Annular planes count for their axis.
    for f in &shape.faces {
        if let Surface::Plane { normal, .. } = f.surface {
            for (axis, area) in &mut list {
                if axis.parallel(normal) && !rims(shape, f, axis).is_empty() {
                    *area += f.area;
                }
            }
        }
    }
    list.sort_by(|a, b| b.1.total_cmp(&a.1));
    list
}

/// Whether a plane contains the axis.
pub fn through(axis: &Axis, origin: Vec3, normal: Vec3) -> bool {
    axis.square(normal) && dot(sub(axis.origin, origin), normal).abs() < LINEAR
}

/// The angles a sector starts and ends at; none for a full turn.
pub fn sector(shape: &Shape, frame: &Frame) -> Option<(f64, f64)> {
    let axis = &frame.axis;
    let (mut starts, mut ends) = (Vec::new(), Vec::new());
    for f in &shape.faces {
        let Surface::Plane { origin, normal } = f.surface else {
            continue;
        };
        if !through(axis, origin, normal) {
            continue;
        }
        let points = face_samples(shape, f);
        let far = points
            .iter()
            .copied()
            .max_by(|a, b| axis.distance(*a).total_cmp(&axis.distance(*b)))?;
        let angle = frame.angle(far);
        let forward = cross(axis.dir, unit(sub(far, axis.at(axis.sr(far)[0]))));
        if dot(normal, forward) < 0.0 {
            starts.push(angle)
        } else {
            ends.push(angle)
        }
    }
    // Every angle the body reaches.
    let mut reached: Vec<f64> = Vec::new();
    for e in &shape.edges {
        if let Some((c, r, n)) = e.circle
            && axis.parallel(n)
            && axis.distance(c) < LINEAR
        {
            let k = ((e.length / r) / 0.005).ceil().max(1.0) as usize;
            reached
                .extend((0..=k).map(|i| frame.angle(e.point(i as f64 / k as f64)).rem_euclid(TAU)));
        } else {
            reached.extend(
                samples(e)
                    .iter()
                    .filter(|p| axis.distance(**p) > 0.01)
                    .map(|p| frame.angle(*p).rem_euclid(TAU)),
            );
        }
    }
    for &end in &ends {
        for &start in &starts {
            let gap = (start - end).rem_euclid(TAU);
            if gap < 0.01 {
                continue;
            }
            let inside = reached.iter().any(|a| {
                let d = (a - end).rem_euclid(TAU);
                d > 1e-3 && d < gap - 1e-3
            });
            if !inside {
                let span = TAU - gap;
                let mut start = start;
                if start > PI - 1e-9 {
                    start -= TAU;
                }
                return Some((start, start + span));
            }
        }
    }
    None
}

/// Whether two cylinders, planes or rings of the kinds a rounding joins
/// touch it tangentially: `r` from the axis line of the rounding.
fn tangent(f: &Face, line: &Axis, r: f64) -> bool {
    match f.surface {
        Surface::Plane { origin, normal } => {
            line.square(normal)
                && (dot(sub(line.origin, origin), normal).abs() - r).abs() < 5.0 * LINEAR
        }
        Surface::Cylinder { axis, radius } => {
            axis.parallel(line.dir) && {
                // About another line: the other half of a hole's wall
                // is no neighbour a rounding joins.
                let d = axis.distance(line.origin);
                d > LINEAR
                    && ((d - (radius + r)).abs() < 5.0 * LINEAR
                        || (d - (radius - r).abs()).abs() < 5.0 * LINEAR)
            }
        }
        _ => false,
    }
}

/// Whether faces go all the way round an axis: a boss or an opening, not
/// the nose of a vane.
fn whole_ring(shape: &Shape, axis: &Axis) -> bool {
    let mut rings: Vec<(P2, f64)> = Vec::new();
    for e in &shape.edges {
        let Some((c, r, n)) = e.circle else { continue };
        if !axis.parallel(n) || axis.distance(c) > LINEAR {
            continue;
        }
        let at = [axis.sr(c)[0], r];
        match rings.iter_mut().find(|x| dist(x.0, at) < LINEAR) {
            Some(x) => x.1 += e.length,
            None => rings.push((at, e.length)),
        }
    }
    rings.iter().any(|(at, l)| *l > 0.9 * TAU * at[1])
}

/// How wide a strip is.
pub fn width(shape: &Shape, f: &Face) -> f64 {
    2.0 * f.area
        / f.edges
            .iter()
            .map(|&e| shape.edges[e].length)
            .sum::<f64>()
            .max(1e-9)
}

/// The radius of a rounding whose surface does not tell it, from the
/// curves across its ends; 0 where there are none.
fn strip_radius(shape: &Shape, f: &Face, longest: f64) -> f64 {
    let mut radii: Vec<f64> = f
        .edges
        .iter()
        .map(|&e| &shape.edges[e])
        .filter(|e| !e.line && e.length < longest && e.length > 10.0 * LINEAR)
        .filter_map(|e| {
            if let Some((_, r, _)) = e.circle {
                return Some(r);
            }
            // The circle through three of its points.
            let p = samples(e);
            let (a, b, c) = (p[0], p[p.len() / 2], p[p.len() - 1]);
            let (u, v, w) = (sub(b, a), sub(c, a), sub(c, b));
            let twice = norm(cross(u, v));
            (p.len() > 4 && twice > 1e-9).then(|| norm(u) * norm(v) * norm(w) / (2.0 * twice))
        })
        .collect();
    radii.sort_by(f64::total_cmp);
    radii.first().copied().unwrap_or(0.0)
}

/// A strip whose long edges both lead to one same face: the blunt trailing
/// edge of a vane whose wall goes round it, not a rounding between two
/// walls.
fn blunt_end(shape: &Shape, f: &Face) -> bool {
    let longest = f
        .edges
        .iter()
        .map(|&e| shape.edges[e].length)
        .fold(0.0, f64::max);
    let mut beside = f
        .edges
        .iter()
        .map(|&e| &shape.edges[e])
        .filter(|e| e.length > 0.5 * longest && !e.seam())
        .flat_map(|e| e.faces.iter().copied().filter(|&o| o != f.index));
    match beside.next() {
        Some(first) => {
            let rest: Vec<usize> = beside.collect();
            !rest.is_empty() && rest.iter().all(|&o| o == first)
        }
        None => false,
    }
}

/// The roundings that are not turned about the axis: narrow tangent
/// cylinders, rings and balls, and free-form faces among them. Each with
/// its radius (0 where the surface does not tell).
/// Whether the edges of a face other than its straight seam are as large
/// as one another, by their boxes: the two rims of a wall pushed along the
/// seam. The rims of a chamfer round a hole differ by its width, which is
/// what its seam is long.
fn same_rims(shape: &Shape, f: &Face, seam: f64) -> bool {
    let sizes: Vec<Vec3> = f
        .edges
        .iter()
        .map(|&e| &shape.edges[e])
        .filter(|e| !e.line)
        .map(|e| sub(e.max, e.min))
        .collect();
    sizes.len() >= 2
        && sizes
            .iter()
            .all(|b| (0..3).all(|i| (b[i] - sizes[0][i]).abs() < 0.25 * seam))
}

pub fn roundings(shape: &Shape, axis: &Axis) -> Vec<(usize, f64)> {
    let mut found: Vec<(usize, f64)> = Vec::new();
    // What much of the body turns about is no rounding.
    let all: f64 = shape.faces.iter().map(|f| f.area).sum();
    let main: Vec<Axis> = axes(shape)
        .into_iter()
        .filter(|a| a.1 > 0.1 * all)
        .map(|a| a.0)
        .collect();
    for f in &shape.faces {
        match f.surface {
            Surface::Torus {
                minor, axis: own, ..
            } if !axis.same_line(own.origin, own.dir)
                && !main.iter().any(|m| m.same_line(own.origin, own.dir))
                && !whole_ring(shape, &own) =>
            {
                found.push((f.index, minor));
            }
            Surface::Cylinder { axis: own, radius } if !axis.same_line(own.origin, own.dir) => {
                // Two long straight edges to tangent neighbours.
                let sides: Vec<usize> = f
                    .edges
                    .iter()
                    .filter(|&&e| shape.edges[e].line && !shape.edges[e].seam())
                    .flat_map(|&e| {
                        shape.edges[e]
                            .faces
                            .iter()
                            .copied()
                            .filter(|&o| o != f.index)
                    })
                    .collect();
                // Half a turn or more between its two neighbours is no
                // rounding of an edge: a full round, the end of a wall as
                // thick as the cylinder. It is an arc of the wall's
                // outline, and taken off it could not be healed.
                let along = f
                    .edges
                    .iter()
                    .map(|&e| &shape.edges[e])
                    .filter(|e| e.line && !e.seam())
                    .map(|e| e.length)
                    .fold(0.0, f64::max);
                let turn = f.area / (radius * along).max(1e-12);
                if sides.len() >= 2
                    && turn < 0.95 * PI
                    && sides
                        .iter()
                        .all(|&o| tangent(&shape.faces[o], &own, radius))
                {
                    found.push((f.index, radius));
                }
            }
            Surface::Sphere { center, radius } if axis.distance(center) > LINEAR => {
                found.push((f.index, radius));
            }
            _ => {}
        }
    }
    // Narrow free-form strips: roundings along edges that curve. Rings
    // about the axis are roundings too where they go on from one.
    let (lo, hi) = shape.bounds();
    let narrow = 0.03 * norm(sub(hi, lo));
    let width = |f: &Face| width(shape, f);
    for f in &shape.faces {
        // Closed along a straight seam: the wall of a hole or a pin that
        // is no circle (an ellipse), not a rounding.
        let tube = f
            .edges
            .iter()
            .map(|&e| &shape.edges[e])
            .find(|e| e.line && e.seam())
            .is_some_and(|seam| same_rims(shape, f, seam.length));
        if f.surface == Surface::Other
            && width(f) < narrow
            && f.edges.len() >= 3
            && !tube
            && !blunt_end(shape, f)
        {
            found.push((f.index, strip_radius(shape, f, 2.5 * width(f))));
        }
    }
    // Free-form faces between roundings are roundings (edges that curve).
    loop {
        let more: Vec<(usize, f64)> = shape
            .faces
            .iter()
            .filter(|f| {
                let mut edges = f.edges.iter().map(|&e| &shape.edges[e]);
                (match f.surface {
                    Surface::Other => true,
                    // About the axis: a rounding only where it is narrow too.
                    Surface::Torus {
                        minor, axis: own, ..
                    } if own.same_line(axis.origin, axis.dir) => {
                        minor < narrow && width(f) < narrow && edges.all(|e| !e.full_circle())
                    }
                    Surface::Torus { minor, .. } => {
                        minor < 3.0 * narrow && edges.all(|e| !e.full_circle())
                    }
                    _ => false,
                }) && !found.iter().any(|x| x.0 == f.index)
            })
            .filter(|f| {
                f.edges.iter().any(|&e| {
                    shape.edges[e]
                        .faces
                        .iter()
                        .any(|o| *o != f.index && found.iter().any(|x| x.0 == *o))
                })
            })
            .map(|f| match f.surface {
                Surface::Torus { minor, .. } => (f.index, minor),
                _ => (f.index, strip_radius(shape, f, 2.5 * width(f))),
            })
            .collect();
        if more.is_empty() {
            return found;
        }
        found.extend(more);
    }
}

/// The strips that may be chamfers, each with its width: narrow flat
/// faces and parts of cones with two long edges to two walls and short
/// ends. Not a cone about the axis (a line of the turned outline), not a
/// cone that goes all the way
/// round its own line (a countersink, the bevelled rim of a pin: a line of
/// that tool's outline), not a flat strip square to a flat wall beside it
/// (a step), between two parallel ones (the end of a sheet) or tangent to
/// a cylinder beside it (the flat of a wall with a round end).
pub fn chamfers(shape: &Shape, axis: &Axis) -> Vec<(usize, f64)> {
    let (lo, hi) = shape.bounds();
    let narrow = 0.03 * norm(sub(hi, lo));
    let mut found = Vec::new();
    for f in &shape.faces {
        let w = width(shape, f);
        if w >= narrow || f.edges.len() < 3 {
            continue;
        }
        let edges = || f.edges.iter().map(|&e| &shape.edges[e]);
        let flat = match f.surface {
            Surface::Plane { normal, .. } => Some(normal),
            Surface::Cone { axis: own, .. }
                if !axis.same_line(own.origin, own.dir)
                    && !edges().any(|e| e.seam() || e.full_circle()) =>
            {
                None
            }
            _ => continue,
        };
        let longest = edges().map(|e| e.length).fold(0.0, f64::max);
        let long: Vec<&Edge> = edges().filter(|e| e.length > 0.5 * longest).collect();
        // Its ends are short beside them.
        let ends: f64 = edges()
            .filter(|e| e.length <= 0.5 * longest)
            .map(|e| e.length)
            .sum();
        if long.len() != 2 || ends > 0.5 * (long[0].length + long[1].length) {
            continue;
        }
        let beside: Vec<usize> = long
            .iter()
            .flat_map(|e| e.faces.iter().copied().filter(|&o| o != f.index))
            .collect();
        if beside.len() != 2 || beside[0] == beside[1] {
            continue;
        }
        if let Some(normal) = flat {
            let walls: Vec<Vec3> = beside
                .iter()
                .filter_map(|&o| match shape.faces[o].surface {
                    Surface::Plane { normal, .. } => Some(normal),
                    _ => None,
                })
                .collect();
            // Square to a wall or level with it: a step, a part of it.
            if walls.iter().any(|n| {
                let c = dot(normal, *n).abs();
                !(0.05..0.9986).contains(&c)
            }) {
                continue;
            }
            if walls.len() == 2 && norm(cross(walls[0], walls[1])) < 5.0 * ANGULAR {
                continue;
            }
            // The same of round walls, where the strip meets them: the
            // side of a slot through a turned wall, the end of a slit in
            // a sheet that is a cone, are no chamfers.
            let round: Vec<Option<Vec3>> = long
                .iter()
                .zip(&beside)
                .map(|(e, &o)| normal_on(shape, &shape.faces[o], e))
                .collect();
            if round.iter().flatten().any(|n| {
                let c = dot(normal, *n).abs();
                !(0.05..0.9986).contains(&c)
            }) {
                continue;
            }
            let at = |k: usize| match shape.faces[beside[k]].surface {
                Surface::Plane { normal, .. } => Some(normal),
                _ => round[k],
            };
            if let (Some(a), Some(b)) = (at(0), at(1))
                && norm(cross(a, b)) < 5.0 * ANGULAR
            {
                continue;
            }
            // Going on smoothly into a round wall: a wall's flat part.
            if long.iter().zip(&beside).any(|(e, &o)| {
                e.line
                    && match shape.faces[o].surface {
                        Surface::Cylinder { axis: own, radius } => {
                            own.square(normal)
                                && (dot(sub(own.origin, e.start), normal).abs() - radius).abs()
                                    < 5.0 * LINEAR
                        }
                        _ => false,
                    }
            }) {
                continue;
            }
        }
        found.push((f.index, w));
    }
    found
}

/// The normal of a round face in the middle of one of its edges; none for
/// a flat or a free-form one, on the axis, or for a cone whose corners do
/// not tell which way it opens.
fn normal_on(shape: &Shape, face: &Face, e: &Edge) -> Option<Vec3> {
    let surface = &face.surface;
    let p = e.point(0.5);
    let out = |axis: &Axis, p: Vec3| {
        let v = sub(p, axis.origin);
        let v = sub(v, mul(axis.dir, dot(v, axis.dir)));
        (norm(v) > LINEAR).then(|| unit(v))
    };
    match surface {
        Surface::Cylinder { axis, .. } => out(axis, p),
        Surface::Sphere { center, radius } => {
            (*radius > LINEAR && norm(sub(p, *center)) > LINEAR).then(|| unit(sub(p, *center)))
        }
        Surface::Torus {
            center,
            axis,
            major,
            ..
        } => {
            let ring = add(*center, mul(out(axis, p)?, *major));
            (norm(sub(p, ring)) > LINEAR).then(|| unit(sub(p, ring)))
        }
        Surface::Cone {
            axis,
            at,
            radius,
            half_angle,
        } => {
            // Whether the radius grows along the axis, by its corners.
            let slope = half_angle.tan().abs();
            let miss = |sign: f64| -> f64 {
                face.edges
                    .iter()
                    .flat_map(|&k| [shape.edges[k].start, shape.edges[k].end])
                    .map(|q| {
                        let along = dot(sub(q, *at), axis.dir);
                        (axis.distance(q) - (radius + sign * along * slope)).abs()
                    })
                    .fold(0.0, f64::max)
            };
            let (up, down) = (miss(1.0), miss(-1.0));
            if (up - down).abs() < 10.0 * LINEAR {
                return None;
            }
            let sign = if up < down { 1.0 } else { -1.0 };
            Some(unit(sub(out(axis, p)?, mul(axis.dir, sign * slope))))
        }
        Surface::Plane { .. } | Surface::Other => None,
    }
}

/// The free-form strips that may be roundings whose radius changes along
/// the edge: two ends that are arcs of unlike radii, each with its centre
/// and radius, and long edges to two walls between them.
pub fn tapered(shape: &Shape) -> Vec<(usize, [(Vec3, f64); 2])> {
    let mut found = Vec::new();
    for f in &shape.faces {
        if f.surface != Surface::Other {
            continue;
        }
        let edges = || f.edges.iter().map(|&e| &shape.edges[e]);
        let ends: Vec<(Vec3, f64)> = edges()
            .filter(|e| !e.full_circle() && !e.seam())
            .filter_map(|e| e.circle.map(|(c, r, _)| (c, r)))
            .collect();
        if ends.len() != 2 || (ends[0].1 - ends[1].1).abs() < 1e-3 * ends[0].1.max(ends[1].1) {
            continue;
        }
        // The edges between the ends lead to two walls.
        let mut walls: Vec<usize> = edges()
            .filter(|e| e.circle.is_none())
            .flat_map(|e| e.faces.iter().copied().filter(|&o| o != f.index))
            .collect();
        walls.sort_unstable();
        walls.dedup();
        if walls.len() != 2 {
            continue;
        }
        found.push((f.index, [ends[0], ends[1]]));
    }
    found
}

/// How far a point is off a surface; none for a free-form one.
pub fn off(surface: &Surface, p: Vec3) -> Option<f64> {
    match surface {
        Surface::Plane { origin, normal } => Some(dot(sub(p, *origin), *normal).abs()),
        Surface::Cylinder { axis, radius } => Some((axis.distance(p) - radius).abs()),
        Surface::Sphere { center, radius } => Some((norm(sub(p, *center)) - radius).abs()),
        _ => None,
    }
}

/// The free-form strips that may be a bead laid along an edge (a weld
/// seam): a round tube about the edge two walls meet in. Its strips hang
/// together at arcs of one radius, the tube's, whose centres are on both
/// walls, where a fillet's are the radius off them; the other edges lead
/// to the two walls. Each bead with its faces and its radius.
pub fn beads(shape: &Shape) -> Vec<(Vec<usize>, f64)> {
    // The arcs a free-form face ends in at another, or at itself.
    let free = |f: usize| shape.faces[f].surface == Surface::Other;
    let arcs = |f: &Face| -> Vec<(usize, Vec3, f64)> {
        f.edges
            .iter()
            .filter_map(|&e| {
                let edge = &shape.edges[e];
                let (c, r, _) = edge.circle?;
                (!edge.full_circle() && edge.faces.iter().all(|&o| free(o))).then_some((e, c, r))
            })
            .collect()
    };
    let mut found: Vec<(Vec<usize>, f64)> = Vec::new();
    let mut seen = vec![false; shape.faces.len()];
    for f in &shape.faces {
        if seen[f.index] || !free(f.index) || arcs(f).is_empty() {
            continue;
        }
        // All that hangs together at such arcs.
        let (mut group, mut next) = (vec![f.index], 0);
        seen[f.index] = true;
        while next < group.len() {
            for (e, _, _) in arcs(&shape.faces[group[next]]) {
                for &o in &shape.edges[e].faces {
                    if !seen[o] {
                        seen[o] = true;
                        group.push(o);
                    }
                }
            }
            next += 1;
        }
        let ends: Vec<(Vec3, f64)> = group
            .iter()
            .flat_map(|&g| arcs(&shape.faces[g]))
            .map(|(_, c, r)| (c, r))
            .collect();
        let radius = ends[0].1;
        if ends.iter().any(|x| (x.1 - radius).abs() > 1e-3 * radius) {
            continue;
        }
        let mut walls: Vec<usize> = group
            .iter()
            .flat_map(|&g| &shape.faces[g].edges)
            .flat_map(|&e| shape.edges[e].faces.iter().copied())
            .filter(|o| !group.contains(o))
            .collect();
        walls.sort_unstable();
        walls.dedup();
        let on_walls = ends.iter().all(|(c, _)| {
            walls
                .iter()
                .all(|&w| off(&shape.faces[w].surface, *c).is_none_or(|d| d < 0.01 * radius))
        });
        if walls.len() == 2 && on_walls {
            group.sort_unstable();
            found.push((group, radius));
        }
    }
    found
}

/// The direction all the faces run along (planes and cylinders contain
/// it), the axis' own first.
pub fn common_direction(shape: &Shape, faces: &[usize], axis: &Axis) -> Option<Vec3> {
    let along = |f: &Face, d: Vec3| -> bool {
        match f.surface {
            Surface::Plane { normal, .. } => dot(normal, d).abs() < 5.0 * ANGULAR,
            Surface::Cylinder { axis, .. } => axis.parallel(d),
            Surface::Other => {
                // Straight sides along it and the same rise everywhere.
                let lines = f
                    .edges
                    .iter()
                    .filter(|&&e| shape.edges[e].line)
                    .collect::<Vec<_>>();
                lines.len() >= 2
                    && lines.iter().all(|&&e| {
                        let g = &shape.edges[e];
                        norm(cross(unit(sub(g.end, g.start)), d)) < 5.0 * ANGULAR
                    })
            }
            _ => false,
        }
    };
    let mut candidates = vec![axis.dir];
    for &i in faces {
        let f = &shape.faces[i];
        if let Surface::Cylinder { axis, .. } = f.surface {
            candidates.push(axis.dir);
        }
        if let Surface::Plane { normal, .. } = f.surface {
            candidates.push(cross(axis.dir, normal));
            for &j in faces {
                if let Surface::Plane { normal: other, .. } = shape.faces[j].surface {
                    candidates.push(cross(normal, other));
                }
            }
        }
        for &e in &f.edges {
            let g = &shape.edges[e];
            if g.line {
                candidates.push(sub(g.end, g.start));
            }
        }
    }
    // A sliver tells nothing: what a face of next to no area runs along
    // is not what the others were made along.
    let faces: Vec<usize> = faces
        .iter()
        .copied()
        .filter(|&i| !sliver(shape, i))
        .collect();
    candidates
        .into_iter()
        .filter(|d| norm(*d) > 1e-6)
        .map(unit)
        .find(|d| {
            // A cap square to it may be the body's own.
            faces.iter().all(|&i| {
                let f = &shape.faces[i];
                along(f, *d) || matches!(f.surface, Surface::Plane { normal, .. } if norm(cross(normal, *d)) < ANGULAR)
            }) && faces.iter().filter(|&&i| along(&shape.faces[i], *d)).count() >= 2.min(faces.len())
                && faces.iter().any(|&i| along(&shape.faces[i], *d))
        })
}

/// The share of a shape's area below which one of its faces is a sliver:
/// a face a modeller left where two features met a hair apart.
pub const SLIVER: f64 = 1e-4;

/// Whether face `i` of a shape is a sliver: less than [`SLIVER`] of the
/// area of all its faces.
pub fn sliver(shape: &Shape, i: usize) -> bool {
    let all: f64 = shape.faces.iter().map(|f| f.area).sum();
    shape.faces[i].area < SLIVER * all
}

/// The direction seen so that it points to the larger coordinates.
pub fn positive(d: Vec3) -> Vec3 {
    let k = (0..3)
        .max_by(|&a, &b| d[a].abs().total_cmp(&d[b].abs()))
        .unwrap();
    if d[k] < 0.0 { mul(d, -1.0) } else { d }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn line(start: Vec3, end: Vec3, faces: Vec<usize>) -> Edge {
        Edge {
            name: String::new(),
            line: true,
            circle: None,
            start,
            end,
            min: std::array::from_fn(|i| start[i].min(end[i])),
            max: std::array::from_fn(|i| start[i].max(end[i])),
            length: norm(sub(end, start)),
            faces,
            free: None,
        }
    }

    #[test]
    fn a_sliver_does_not_tell_the_direction_of_a_slot() {
        // A slot's two walls along x, and a free-form face of next to no
        // area where they meet a cone.
        let wall = |index: usize, y: f64, area: f64| Face {
            index,
            name: String::new(),
            surface: Surface::Plane {
                origin: [0.0, y, 0.0],
                normal: [0.0, 1.0, 0.0],
            },
            area,
            min: [0.0; 3],
            max: [0.0; 3],
            edges: Vec::new(),
        };
        let mut shape = Shape {
            faces: vec![wall(0, 0.0, 40.0), wall(1, 4.0, 35.0)],
            edges: Vec::new(),
        };
        shape.faces.push(Face {
            index: 2,
            surface: Surface::Other,
            area: 0.005,
            ..wall(2, 0.0, 0.0)
        });
        let axis = Axis::new([0.0; 3], [1.0, 0.0, 0.0]);
        assert!(sliver(&shape, 2) && !sliver(&shape, 1));
        let d = common_direction(&shape, &[0, 1, 2], &axis).unwrap();
        assert!(norm(cross(d, axis.dir)) < 1e-12);
        // A free-form wall of some area is one the direction must hold.
        shape.faces[2].area = 5.0;
        assert!(!sliver(&shape, 2));
        assert!(common_direction(&shape, &[0, 1, 2], &axis).is_none());
    }

    #[test]
    fn a_frame_turns_away_from_a_seam_in_its_zero_plane() {
        let axis = Axis::new([0.0; 3], [1.0, 0.0, 0.0]);
        let zero = Frame::new(axis).zero;
        let at = |angle: f64, x: f64| add([x, 0.0, 0.0], mul(turn(zero, axis.dir, angle), 5.0));
        // Corners at a quarter and at three quarters of a turn, no seam:
        // the frame as it is.
        let corners = vec![
            line(at(0.25 * TAU, 0.0), at(0.25 * TAU, 1.0), vec![0, 1]),
            line(at(0.75 * TAU, 0.0), at(0.75 * TAU, 1.0), vec![0, 1]),
        ];
        let plain = Shape {
            faces: Vec::new(),
            edges: corners.clone(),
        };
        assert!(norm(sub(Frame::clear_of_seams(axis, &plain).zero, zero)) < 1e-12);
        // A seam at angle 0: through the middle of the widest gap between
        // the corners, the seam's own among them: half a turn on.
        let mut edges = corners;
        edges.push(line(at(0.0, 0.0), at(0.0, 1.0), vec![2, 2]));
        let seamed = Shape {
            faces: Vec::new(),
            edges,
        };
        let frame = Frame::clear_of_seams(axis, &seamed);
        let turned = Frame::new(axis)
            .angle(add(axis.origin, frame.zero))
            .rem_euclid(TAU);
        assert!((turned - 0.5 * TAU).abs() < 1e-9, "{turned}");
    }
}
