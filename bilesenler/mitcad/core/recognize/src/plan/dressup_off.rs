// SPDX-License-Identifier: MIT
//! Roundings and chamfers taken off the body before it is read: the walls
//! then meet in the edges of the features that made them. What stands
//! where each was, the sharp edge between its two walls, is kept with it:
//! the edge the fillet or the chamfer goes back on.

use std::time::{Duration, Instant};

use serde_json::json;

use crate::geom::{ANGULAR, Axis, Edge, LINEAR, Shape, Surface, Vec3, cross, dot, norm, sub};
use crate::lab::Lab;
use crate::turned;

/// How a face that was taken off comes back.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Dress {
    /// A rounding of one radius (less than 0: a guess from its width).
    Fillet,
    /// A rounding whose radius goes from one value to another along it.
    Variable { start: f64, end: f64 },
    /// A bevel: how far it reaches on each of its two walls, in the order
    /// of the sharp edge's `sides`.
    Chamfer { first: f64, second: f64 },
}

/// The edge two walls meet in where a rounding or chamfer was.
#[derive(Debug, Clone)]
pub struct Sharp {
    pub min: Vec3,
    pub max: Vec3,
    pub start: Vec3,
    pub end: Vec3,
    pub length: f64,
    /// The surfaces of the two walls.
    pub sides: [Surface; 2],
}

/// A rounding or chamfer taken off: the face of the body, its size, the
/// corners of its box and the sharp edges that stand where it was.
#[derive(Debug, Clone)]
pub struct Rounding {
    pub face: String,
    /// The radius of a rounding (less than 0: a guess from its width),
    /// the width of a chamfer.
    pub radius: f64,
    pub min: Vec3,
    pub max: Vec3,
    pub surface: Surface,
    pub dress: Dress,
    pub sharp: Vec<Sharp>,
}

/// How long taking the roundings off group by group may take once all at
/// once has failed.
pub const OFF: Duration = Duration::from_secs(40);

/// Whether two surfaces are one: the same plane, the same cylinder. Free
/// forms tell nothing and count as alike.
pub fn alike(a: &Surface, b: &Surface) -> bool {
    let near = |p: f64, q: f64| (p - q).abs() < 5.0 * LINEAR;
    match (*a, *b) {
        (
            Surface::Plane { origin, normal },
            Surface::Plane {
                origin: o,
                normal: n,
            },
        ) => {
            norm(cross(normal, n)) < 5.0 * ANGULAR
                && dot(sub(o, origin), normal).abs() < 5.0 * LINEAR
        }
        (Surface::Cylinder { axis, radius }, Surface::Cylinder { axis: o, radius: r }) => {
            axis.same_line(o.origin, o.dir) && near(radius, r)
        }
        (
            Surface::Cone {
                axis,
                at,
                radius,
                half_angle,
            },
            Surface::Cone {
                axis: o,
                at: p,
                radius: r,
                half_angle: h,
            },
        ) => {
            // The radius of each where the other has its own.
            let along = axis.sr(p)[0] - axis.sr(at)[0];
            axis.same_line(o.origin, o.dir)
                && (half_angle.abs() - h.abs()).abs() < 5.0 * ANGULAR
                && (near(radius + along * half_angle.tan(), r)
                    || near(radius - along * half_angle.tan(), r))
        }
        (
            Surface::Sphere { center, radius },
            Surface::Sphere {
                center: c,
                radius: r,
            },
        ) => norm(sub(center, c)) < 5.0 * LINEAR && near(radius, r),
        (
            Surface::Torus {
                center,
                axis,
                major,
                minor,
            },
            Surface::Torus {
                center: c,
                axis: o,
                major: m,
                minor: n,
            },
        ) => {
            norm(sub(center, c)) < 5.0 * LINEAR
                && axis.parallel(o.dir)
                && near(major, m)
                && near(minor, n)
        }
        (Surface::Other, Surface::Other) => true,
        _ => false,
    }
}

/// How far a box is from lying in another, in the worst coordinate.
pub fn outside(min: Vec3, max: Vec3, lo: Vec3, hi: Vec3) -> f64 {
    (0..3)
        .map(|i| (lo[i] - min[i]).max(max[i] - hi[i]))
        .fold(0.0, f64::max)
}

/// How far two boxes are from being one.
fn apart(min: Vec3, max: Vec3, lo: Vec3, hi: Vec3) -> f64 {
    (0..3)
        .map(|i| (min[i] - lo[i]).abs().max((max[i] - hi[i]).abs()))
        .fold(0.0, f64::max)
}

fn same_edge(a: &Edge, b: &Edge) -> bool {
    let near = |p: Vec3, q: Vec3| norm(sub(p, q)) < LINEAR;
    (a.length - b.length).abs() < LINEAR
        && ((near(a.start, b.start) && near(a.end, b.end))
            || (near(a.start, b.end) && near(a.end, b.start)))
        && apart(a.min, a.max, b.min, b.max) < LINEAR
}

/// Faces that share an edge, in groups.
pub fn connected(shape: &Shape, faces: &[(usize, f64)]) -> Vec<Vec<(usize, f64)>> {
    let mut left = faces.to_vec();
    let mut out = Vec::new();
    while let Some(first) = left.pop() {
        let mut group = vec![first];
        let mut k = 0;
        while k < group.len() {
            let near: Vec<usize> = shape.faces[group[k].0]
                .edges
                .iter()
                .flat_map(|&e| shape.edges[e].faces.iter().copied())
                .collect();
            let (hit, rest): (Vec<_>, Vec<_>) = left.into_iter().partition(|f| near.contains(&f.0));
            group.extend(hit);
            left = rest;
            k += 1;
        }
        out.push(group);
    }
    out
}

/// Groups that are one another at other places round the axis: as many
/// faces of as much area, at one position along the axis and one distance
/// from it. Vanes' roots, the feet of a row of bosses.
pub fn classes(
    shape: &Shape,
    axis: &Axis,
    groups: Vec<Vec<(usize, f64)>>,
) -> Vec<Vec<Vec<(usize, f64)>>> {
    let key = |g: &[(usize, f64)]| {
        let area: f64 = g.iter().map(|x| shape.faces[x.0].area).sum();
        let (mut lo, mut hi) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
        for x in g {
            let f = &shape.faces[x.0];
            for i in 0..3 {
                lo[i] = lo[i].min(f.min[i]);
                hi[i] = hi[i].max(f.max[i]);
            }
        }
        let mid = [
            0.5 * (lo[0] + hi[0]),
            0.5 * (lo[1] + hi[1]),
            0.5 * (lo[2] + hi[2]),
        ];
        (g.len(), area, axis.sr(mid))
    };
    let mut out: Vec<((usize, f64, [f64; 2]), Vec<Vec<(usize, f64)>>)> = Vec::new();
    for g in groups {
        let k = key(&g);
        let same = out.iter_mut().find(|(o, _)| {
            o.0 == k.0
                && (o.1 - k.1).abs() < 1e-3 * k.1.max(1e-9)
                && (o.2[0] - k.2[0]).abs() < 0.05
                && (o.2[1] - k.2[1]).abs() < 0.05
        });
        match same {
            Some(x) => x.1.push(g),
            None => out.push((k, vec![g])),
        }
    }
    out.into_iter().map(|x| x.1).collect()
}

/// The edges of the body after the faces went that it did not have
/// before, each with the face that went from between its two walls.
pub fn sharp_edges(before: &Shape, after: &Shape, off: &[usize]) -> Vec<(usize, Sharp)> {
    // Healing may part a wall into pieces (`F1:import(0)#1`): the wall it
    // was before.
    let piece = |name: &str| -> String {
        match name.rfind('#') {
            Some(at) if name[at + 1..].chars().all(|c| c.is_ascii_digit()) => name[..at].to_owned(),
            _ => name.to_owned(),
        }
    };
    let index = |name: &str| {
        before
            .faces
            .iter()
            .position(|f| f.name == name)
            .or_else(|| before.faces.iter().position(|f| f.name == piece(name)))
    };
    let touches = |f: usize, wall: usize| {
        before.faces[f]
            .edges
            .iter()
            .any(|&e| before.edges[e].faces.contains(&wall))
    };
    let mut out = Vec::new();
    for e in &after.edges {
        if e.seam() || e.faces.len() != 2 || before.edges.iter().any(|o| same_edge(e, o)) {
            continue;
        }
        let (Some(a), Some(b)) = (
            index(&after.faces[e.faces[0]].name),
            index(&after.faces[e.faces[1]].name),
        ) else {
            continue;
        };
        // The face that lay between the two walls, the nearest where
        // several did.
        let from = off
            .iter()
            .copied()
            .filter(|&f| touches(f, a) && touches(f, b))
            .min_by(|&p, &q| {
                let d = |f: usize| {
                    let f = &before.faces[f];
                    outside(e.min, e.max, f.min, f.max)
                };
                d(p).total_cmp(&d(q))
            });
        if let Some(f) = from {
            out.push((
                f,
                Sharp {
                    min: e.min,
                    max: e.max,
                    start: e.start,
                    end: e.end,
                    length: e.length,
                    sides: [
                        after.faces[e.faces[0]].surface,
                        after.faces[e.faces[1]].surface,
                    ],
                },
            ));
        }
    }
    out
}

/// The edges of a body that stand where a sharp edge was: between two
/// walls on the same surfaces, within its box.
pub fn standing(shape: &Shape, s: &Sharp) -> Vec<usize> {
    // Free forms tell nothing: the box alone must do.
    let free = s.sides.contains(&Surface::Other);
    let tol = if free { 0.01 } else { 0.05 };
    shape
        .edges
        .iter()
        .enumerate()
        .filter(|(_, e)| {
            if e.seam() || e.faces.len() != 2 {
                return false;
            }
            let (a, b) = (
                &shape.faces[e.faces[0]].surface,
                &shape.faces[e.faces[1]].surface,
            );
            ((alike(a, &s.sides[0]) && alike(b, &s.sides[1]))
                || (alike(a, &s.sides[1]) && alike(b, &s.sides[0])))
                && outside(e.min, e.max, s.min, s.max) < tol
        })
        .map(|(i, _)| i)
        .collect()
}

/// A sharp edge with all that lie between the same two walls as one: the
/// body's edge may be parted otherwise than the file's.
pub fn joined<'s>(s: &Sharp, all: impl Iterator<Item = &'s Sharp>) -> Sharp {
    let same = |a: &Sharp, b: &Sharp| {
        (alike(&a.sides[0], &b.sides[0]) && alike(&a.sides[1], &b.sides[1]))
            || (alike(&a.sides[0], &b.sides[1]) && alike(&a.sides[1], &b.sides[0]))
    };
    let mut out = s.clone();
    for t in all.filter(|t| same(s, t)) {
        for i in 0..3 {
            out.min[i] = out.min[i].min(t.min[i]);
            out.max[i] = out.max[i].max(t.max[i]);
        }
    }
    out
}

/// The edges of a body where a sharp edge was, parted as they may be:
/// those of `standing` for all the sharp edges between its two walls
/// that reach into its own box.
pub fn stands<'s>(shape: &Shape, s: &Sharp, all: impl Iterator<Item = &'s Sharp>) -> Vec<usize> {
    standing(shape, &joined(s, all))
        .into_iter()
        .filter(|&e| {
            let e = &shape.edges[e];
            (0..3).all(|i| e.min[i] < s.max[i] + 0.05 && s.min[i] < e.max[i] + 0.05)
        })
        .collect()
}

/// An edge's name without the number of its piece: all the pieces a seam
/// or a cut parts the edge into, however many there are after a change.
pub fn whole(name: &str) -> &str {
    match name.rfind('}') {
        Some(at)
            if name[at + 1..].starts_with('#')
                && name[at + 2..].chars().all(|c| c.is_ascii_digit()) =>
        {
            &name[..=at]
        }
        _ => name,
    }
}

/// A name without the numbers of any pieces: the edge between two walls,
/// into however many pieces holes and seams part the walls and it.
pub fn unparted(name: &str) -> String {
    let mut out = String::with_capacity(name.len());
    let mut chars = name.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '#' && chars.peek().is_some_and(char::is_ascii_digit) {
            while chars.peek().is_some_and(char::is_ascii_digit) {
                chars.next();
            }
        } else {
            out.push(c);
        }
    }
    out
}

/// The names to round or bevel the edges by. Where all the edges between
/// two walls are among them, the name without the pieces' numbers: it
/// holds when a count or an angle changes and the pieces with it. Else
/// the edge with all its own pieces, else the one piece.
pub fn references(shape: &Shape, edges: &[usize]) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for &i in edges {
        let name = &shape.edges[i].name;
        let complete = |key: &dyn Fn(&str) -> String| {
            let own = key(name);
            shape
                .edges
                .iter()
                .enumerate()
                .filter(|(_, e)| key(&e.name) == own)
                .all(|(k, _)| edges.contains(&k))
        };
        let name = if complete(&unparted) {
            unparted(name)
        } else if complete(&|n| whole(n).to_owned()) {
            whole(name).to_owned()
        } else {
            name.clone()
        };
        if !out.contains(&name) {
            out.push(name);
        }
    }
    out
}

/// Whether the faces a feature made lie where the roundings were: the
/// box of all of them is the box of all the roundings, within a twentieth
/// of a millimetre and a tenth of the radius.
pub fn restored(shape: &Shape, feature: &str, roundings: &[&Rounding]) -> bool {
    let own = format!("{feature}:");
    let join = |boxes: &mut dyn Iterator<Item = (Vec3, Vec3)>| {
        boxes.fold(
            ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]),
            |(mut lo, mut hi), (a, b)| {
                for i in 0..3 {
                    lo[i] = lo[i].min(a[i]);
                    hi[i] = hi[i].max(b[i]);
                }
                (lo, hi)
            },
        )
    };
    let made = join(
        &mut shape
            .faces
            .iter()
            .filter(|f| f.name.starts_with(&own))
            .map(|f| (f.min, f.max)),
    );
    let were = join(&mut roundings.iter().map(|r| (r.min, r.max)));
    let radius = roundings.iter().map(|r| r.radius.abs()).fold(0.0, f64::max);
    made.0[0].is_finite()
        && were.0[0].is_finite()
        && apart(made.0, made.1, were.0, were.1) < 0.05 + 0.1 * radius
}

/// Takes the roundings that are not turned about the axis off the body,
/// all at once, else group by group; reads the shape again when some
/// went.
pub fn take_off(
    lab: &mut Lab,
    body: &str,
    shape: &mut Shape,
    axis: &Axis,
) -> Result<Vec<Rounding>, String> {
    let axis = *axis;
    let mut found = turned::roundings(shape, &axis);
    if found.is_empty() {
        return Ok(Vec::new());
    }
    // A radius the surface does not tell: that of the roundings it hangs
    // together with, else one from its width, as a guess (less than 0).
    let groups = connected(shape, &found);
    for group in &groups {
        let known = group.iter().map(|x| x.1).find(|r| *r > LINEAR);
        for x in found
            .iter_mut()
            .filter(|x| x.1 < LINEAR && group.iter().any(|g| g.0 == x.0))
        {
            x.1 = known.unwrap_or_else(|| -0.64 * turned::width(shape, &shape.faces[x.0]));
        }
    }
    let groups = connected(shape, &found);
    let mut delete = |lab: &mut Lab, faces: &[(usize, f64)]| {
        let names: Vec<&str> = faces
            .iter()
            .map(|(i, _)| shape.faces[*i].name.as_str())
            .collect();
        lab.feature(
            "",
            json!({"type": "delete_face", "body": body, "faces": names}),
        )
        .is_ok()
    };
    // All at once; else the groups that are one another round the axis
    // together, a kind after the other; else each group alone. One that
    // cannot be healed (a blend that swallowed a face) then keeps only
    // its own group on the body.
    let mut off: Vec<(usize, f64)> = Vec::new();
    if delete(lab, &found) {
        off = found.clone();
    } else if groups.len() > 1 {
        let started = Instant::now();
        for class in classes(shape, &axis, groups) {
            if started.elapsed() > OFF {
                break;
            }
            let all: Vec<(usize, f64)> = class.iter().flatten().copied().collect();
            if delete(lab, &all) {
                off.extend(all);
            } else if class.len() > 1 {
                for group in &class {
                    if started.elapsed() > OFF {
                        break;
                    }
                    if delete(lab, group) {
                        off.extend(group.iter().copied());
                    }
                }
            }
        }
    }
    crate::convert::trace(&format!("  {} of {} roundings off", off.len(), found.len()));
    if off.is_empty() {
        return Ok(Vec::new());
    }
    let before = std::mem::replace(shape, lab.shape(body)?);
    let mut roundings: Vec<Rounding> = off
        .iter()
        .map(|(i, r)| {
            let f = &before.faces[*i];
            Rounding {
                face: f.name.clone(),
                radius: *r,
                min: f.min,
                max: f.max,
                surface: f.surface,
                dress: Dress::Fillet,
                sharp: Vec::new(),
            }
        })
        .collect();
    let faces: Vec<usize> = off.iter().map(|x| x.0).collect();
    for (f, sharp) in sharp_edges(&before, shape, &faces) {
        if let Some(at) = faces.iter().position(|x| *x == f) {
            roundings[at].sharp.push(sharp);
        }
    }
    crate::convert::trace(&format!(
        "  {} sharp edges where they were",
        roundings.iter().map(|r| r.sharp.len()).sum::<usize>()
    ));
    Ok(roundings)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn plane(z: f64) -> Surface {
        Surface::Plane {
            origin: [0.0, 0.0, z],
            normal: [0.0, 0.0, 1.0],
        }
    }

    #[test]
    fn a_surface_is_known_again() {
        let flipped = Surface::Plane {
            origin: [5.0, 1.0, 2.0],
            normal: [0.0, 0.0, -1.0],
        };
        assert!(alike(&plane(2.0), &flipped));
        assert!(!alike(&plane(2.0), &plane(2.1)));
        let axis = Axis::new([0.0; 3], [1.0, 0.0, 0.0]);
        let cone = |at: f64, radius: f64| Surface::Cone {
            axis,
            at: [at, 0.0, 0.0],
            radius,
            half_angle: 0.5_f64.atan(),
        };
        // The same cone told from two of its circles.
        assert!(alike(&cone(0.0, 10.0), &cone(4.0, 12.0)));
        assert!(!alike(&cone(0.0, 10.0), &cone(4.0, 10.0)));
        assert!(!alike(
            &plane(0.0),
            &Surface::Cylinder { axis, radius: 1.0 }
        ));
    }

    #[test]
    fn an_edge_is_named_with_all_its_pieces() {
        assert_eq!(
            whole("E{F4:side(c5)#1|F7:side(c3)}#1"),
            "E{F4:side(c5)#1|F7:side(c3)}"
        );
        assert_eq!(
            whole("E{F4:side(c5)#1|F7:side(c3)}"),
            "E{F4:side(c5)#1|F7:side(c3)}"
        );
    }

    #[test]
    fn an_edge_is_named_without_its_walls_pieces() {
        assert_eq!(
            unparted("E{F4:side(c3[c22,c20])#1#1#2|F12:inst1(F11:side(c3))}#0"),
            "E{F4:side(c3[c22,c20])|F12:inst1(F11:side(c3))}"
        );
    }

    #[test]
    fn a_box_in_a_box() {
        assert_eq!(outside([1.0; 3], [2.0; 3], [0.0; 3], [3.0; 3]), 0.0);
        assert!((outside([1.0; 3], [3.5, 2.0, 2.0], [0.0; 3], [3.0; 3]) - 0.5).abs() < 1e-12);
    }
}
