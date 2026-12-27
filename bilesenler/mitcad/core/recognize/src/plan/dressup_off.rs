// SPDX-License-Identifier: MIT
//! Roundings and chamfers taken off the body before it is read: the walls
//! then meet in the edges of the features that made them. What stands
//! where each was, the sharp edge between its two walls, is kept with it:
//! the edge the fillet or the chamfer goes back on.

use std::f64::consts::TAU;
use std::time::{Duration, Instant};

use serde_json::json;

use crate::geom::{ANGULAR, Axis, Edge, LINEAR, Shape, Surface, Vec3, cross, dot, norm, sub, unit};
use crate::lab::Lab;
use crate::turned;

/// The edge two walls meet in where a rounding or chamfer was.
#[derive(Debug, Clone)]
pub struct Sharp {
    pub min: Vec3,
    pub max: Vec3,
    /// The surfaces of the two walls.
    pub sides: [Surface; 2],
    /// Where a chamfer was: how far from the edge it reached on each of
    /// the two walls.
    pub bevel: Option<[f64; 2]>,
}

/// A rounding or chamfer taken off: the face of the body, its size, the
/// corners of its box and the sharp edges that stand where it was.
#[derive(Debug, Clone)]
pub struct Rounding {
    /// The radius of a rounding (less than 0: a guess from its width),
    /// the width of a chamfer.
    pub radius: f64,
    pub min: Vec3,
    pub max: Vec3,
    /// The surface its face lay on.
    pub surface: Surface,
    pub sharp: Vec<Sharp>,
    /// The roundings it hangs together with share this number: a fillet
    /// along an edge, its corners and where it runs out.
    pub cluster: usize,
    /// A chamfer: its two distances, the smaller first.
    pub bevel: Option<[f64; 2]>,
    /// A rounding whose radius changes along its edge.
    pub varied: Option<Varied>,
    /// No rounding but a bead laid along the edge: a round tube about it,
    /// `radius` its own.
    pub bead: bool,
}

/// A rounding whose radius changes along its edge: the arc at each of its
/// ends, by centre and radius.
#[derive(Debug, Clone, Copy)]
pub struct Varied {
    pub ends: [(Vec3, f64); 2],
}

impl Varied {
    /// The fillet feature of the edges with the two radii (values or
    /// parameters), the first at the edge's start as the kernel has it or
    /// at its end.
    pub fn def(
        body: &str,
        edges: &[String],
        radii: &[serde_json::Value; 2],
        turned: bool,
    ) -> serde_json::Value {
        let (start, end) = if turned {
            (&radii[1], &radii[0])
        } else {
            (&radii[0], &radii[1])
        };
        json!({"type": "fillet", "body": body, "sets": [
            {"edges": edges, "size": {"type": "variable", "start": start, "end": end}}]})
    }
    /// Whether the faces a feature made end in the arcs the rounding
    /// ended in: each arc again, at its centre with its radius.
    pub fn again(&self, shape: &Shape, feature: &str) -> bool {
        let own = format!("{feature}:");
        self.ends.iter().all(|(center, radius)| {
            shape.edges.iter().any(|e| {
                e.faces
                    .iter()
                    .any(|&f| shape.faces[f].name.starts_with(&own))
                    && e.circle.is_some_and(|(c, r, _)| {
                        (r - radius).abs() < 0.01 * radius && norm(sub(c, *center)) < 0.01 * radius
                    })
            })
        })
    }
}

/// What stood between two walls: the edge of the healed body, its two
/// walls as faces of the body before, and the face that went.
#[derive(Debug, Clone)]
pub struct Stood {
    /// The face that went from between the walls, the nearest to the
    /// edge where several did.
    pub face: usize,
    /// The others of them the edge runs beside: one edge stands for
    /// all the faces of a fillet that something else parts (the two
    /// halves of a dome's fillet on either side of a swirler).
    pub along: Vec<usize>,
    pub edge: usize,
    pub walls: [usize; 2],
    pub sharp: Sharp,
}

/// Why a fillet that was made is undone again.
pub const NOT_THERE: &str = "the fillet is not where the rounding was";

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

/// How far, in radii, the edge two walls meet in may lie from the box of
/// the rounding between them: walls at 30 degrees to each other meet 3.7
/// radii from where the rounding touches them.
pub const REACH: f64 = 4.0;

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
    #[allow(clippy::type_complexity)]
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
///
/// `off`: the faces with their radii (less than 0: a guess). An edge that
/// reaches far past all the faces that lay between its two walls, or that
/// holds an edge its two walls met in before, is an old edge grown longer
/// at its end (a sector's side where a ring ended on it), not the edge of
/// a rounding.
pub fn sharp_edges(before: &Shape, after: &Shape, off: &[(usize, f64)]) -> Vec<Stood> {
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
    // A wall is all the faces on its surface: healing names a face it
    // made anew after one of them (the liner of a flow volume on either
    // side of its dome is two faces of one cylinder, and the healed one
    // on the far side is called a piece of the near one).
    let same_wall = |o: usize, wall: usize| {
        let of = &before.faces[wall].surface;
        o == wall
            || (*of != Surface::Other
                && before.faces[o].surface != Surface::Other
                && alike(&before.faces[o].surface, of))
    };
    let touches = |f: usize, wall: usize| {
        before.faces[f].edges.iter().any(|&e| {
            before.edges[e]
                .faces
                .iter()
                .any(|&o| o != f && same_wall(o, wall))
        })
    };
    let mut out = Vec::new();
    for (at, e) in after.edges.iter().enumerate() {
        if e.seam() || e.faces.len() != 2 || before.edges.iter().any(|o| same_edge(e, o)) {
            continue;
        }
        let (Some(a), Some(b)) = (
            index(&after.faces[e.faces[0]].name),
            index(&after.faces[e.faces[1]].name),
        ) else {
            crate::convert::trace(&format!(
                "  new edge {} of {:.3} mm: a wall the body had not",
                e.name, e.length
            ));
            continue;
        };
        // The face that lay between the two walls, the nearest where
        // several did.
        let between: Vec<(usize, f64)> = off
            .iter()
            .copied()
            .filter(|&(f, _)| touches(f, a) && touches(f, b))
            .collect();
        let (mut lo, mut hi) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
        for &(f, _) in &between {
            for i in 0..3 {
                lo[i] = lo[i].min(before.faces[f].min[i]);
                hi[i] = hi[i].max(before.faces[f].max[i]);
            }
        }
        let reach = between.iter().map(|x| x.1.abs()).fold(0.0, f64::max);
        if between.is_empty() {
            crate::convert::trace(&format!(
                "  new edge {} of {:.3} mm: nothing went from between its walls",
                e.name, e.length
            ));
            continue;
        }
        // What went beside them on one of the two walls went from the
        // edge's way too: where a fillet ran on over another rounding
        // that is gone as well (an arc of an outline under it), the walls
        // now meet all along both.
        let mut chain: Vec<usize> = between.iter().map(|x| x.0).collect();
        loop {
            let next = off.iter().map(|x| x.0).find(|&f| {
                !chain.contains(&f)
                    && (touches(f, a) || touches(f, b))
                    && chain.iter().any(|&c| touches(f, c))
            });
            let Some(f) = next else { break };
            chain.push(f);
            for i in 0..3 {
                lo[i] = lo[i].min(before.faces[f].min[i]);
                hi[i] = hi[i].max(before.faces[f].max[i]);
            }
        }
        if outside(e.min, e.max, lo, hi) > REACH * reach + 0.05 {
            crate::convert::trace(&format!(
                "  new edge {} of {:.3} mm: reaches {:.3} mm past what went",
                e.name,
                e.length,
                outside(e.min, e.max, lo, hi)
            ));
            continue;
        }
        // The two walls met here before, in an edge that is in this one:
        // it grew at its end, where a rounding ended on it.
        if before.edges.iter().any(|o| {
            o.faces.len() == 2
                && ((same_wall(o.faces[0], a) && same_wall(o.faces[1], b))
                    || (same_wall(o.faces[0], b) && same_wall(o.faces[1], a)))
                && o.length > 10.0 * LINEAR
                && outside(o.min, o.max, e.min, e.max) < 5.0 * LINEAR
        }) {
            crate::convert::trace(&format!(
                "  new edge {} of {:.3} mm: an old edge grown",
                e.name, e.length
            ));
            continue;
        }
        // Or in an edge that ends where this one begins, this one no
        // longer than a rounding is wide: the piece the old edge grew by
        // where a rounding of other walls ran across its end (a fin's
        // edge that ends on the fillet round the fin's foot).
        let near = |p: Vec3, q: Vec3| norm(sub(p, q)) < 5.0 * LINEAR;
        if e.length < 1.5 * reach
            && before.edges.iter().any(|o| {
                o.faces.len() == 2
                    && ((same_wall(o.faces[0], a) && same_wall(o.faces[1], b))
                        || (same_wall(o.faces[0], b) && same_wall(o.faces[1], a)))
                    && o.length > 10.0 * LINEAR
                    && [o.start, o.end]
                        .iter()
                        .any(|&p| near(p, e.start) || near(p, e.end))
            })
        {
            continue;
        }
        let from = between.iter().map(|x| x.0).min_by(|&p, &q| {
            let d = |f: usize| {
                let f = &before.faces[f];
                outside(e.min, e.max, f.min, f.max)
            };
            d(p).total_cmp(&d(q))
        });
        if let Some(f) = from {
            let along = between
                .iter()
                .filter(|x| x.0 != f)
                .filter(|x| {
                    let (o, m) = (&before.faces[x.0], x.1.abs() + 0.05);
                    (0..3).all(|i| e.min[i] < o.max[i] + m && o.min[i] < e.max[i] + m)
                })
                .map(|x| x.0)
                .collect();
            out.push(Stood {
                face: f,
                along,
                edge: at,
                walls: [a, b],
                sharp: Sharp {
                    min: e.min,
                    max: e.max,
                    sides: [
                        after.faces[e.faces[0]].surface,
                        after.faces[e.faces[1]].surface,
                    ],
                    bevel: None,
                },
            });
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

/// The box of boxes.
fn join(boxes: &mut dyn Iterator<Item = (Vec3, Vec3)>) -> (Vec3, Vec3) {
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
}

/// Whether a box made lies where roundings were: it holds the box of
/// those along the rounded edges (`were`) and lies in that of them with
/// what hung on them (`whole`: their corners and ends), each within a
/// twentieth of a millimetre and a tenth of the radius. Where nothing
/// hung on them the two boxes are one and the box made must be it.
pub fn covers(made: (Vec3, Vec3), were: (Vec3, Vec3), whole: (Vec3, Vec3), radius: f64) -> bool {
    let tol = 0.05 + 0.1 * radius;
    made.0[0].is_finite()
        && were.0[0].is_finite()
        && outside(were.0, were.1, made.0, made.1) < tol
        && outside(made.0, made.1, whole.0, whole.1) < tol
}

/// Whether the faces a feature made lie where the roundings were
/// ([`covers`]). `roundings`: those between the walls of the rounded
/// edges; `all`: every rounding of the body. The roundings without an
/// edge of their own that hang together with the rounded ones (corners
/// between fillets, a fillet's end that runs up a neighbour) come back
/// with them and count as theirs.
pub fn restored(shape: &Shape, feature: &str, roundings: &[&Rounding], all: &[Rounding]) -> bool {
    restored_by(shape, &[feature.to_owned()], roundings, all, true)
}

/// [`restored`] of several features together: the fillets of the rows of
/// one rounding, whose faces in the file run on from row to row. Without
/// `whole`, only that what they made lies where the roundings were, not
/// that it is all of them: one row of several.
pub fn restored_by(
    shape: &Shape,
    features: &[String],
    roundings: &[&Rounding],
    all: &[Rounding],
    whole_of_them: bool,
) -> bool {
    let own: Vec<String> = features.iter().map(|f| format!("{f}:")).collect();
    let feature = features.join(", ");
    let made = join(
        &mut shape
            .faces
            .iter()
            .filter(|f| own.iter().any(|o| f.name.starts_with(o)))
            .map(|f| (f.min, f.max)),
    );
    // What the feature must bring back: the roundings of its edges and
    // those of their size that hang on them without an edge of their
    // own (where the file's fillet ran on over a neighbour).
    let were = join(
        &mut roundings.iter().map(|r| (r.min, r.max)).chain(
            all.iter()
                .filter(|r| {
                    r.sharp.is_empty()
                        && roundings
                            .iter()
                            .any(|m| m.cluster == r.cluster && (m.radius - r.radius).abs() < LINEAR)
                })
                .map(|r| (r.min, r.max)),
        ),
    );
    let whole = join(
        &mut roundings.iter().map(|r| (r.min, r.max)).chain(
            all.iter()
                .filter(|r| r.sharp.is_empty() && roundings.iter().any(|m| m.cluster == r.cluster))
                .map(|r| (r.min, r.max)),
        ),
    );
    let radius = roundings.iter().map(|r| r.radius.abs()).fold(0.0, f64::max);
    let there = covers(made, if whole_of_them { were } else { made }, whole, radius);
    if !there {
        crate::convert::trace(&format!(
            "    {feature} made {made:.3?}, the roundings were {were:.3?}, with what hung on them {whole:.3?}"
        ));
    }
    there
}

/// What the document warns of about a feature it made; none where the
/// feature is sound. A fillet or chamfer the kernel itself doubts (one
/// that hangs past the faces beside it) is not taken for a rounding.
pub fn doubt(lab: &mut Lab, feature: &str) -> Result<Option<String>, String> {
    let f = lab
        .cad
        .query(&json!({"query": "feature", "uid": feature}))?;
    if f["status"].as_str().is_none_or(|s| s == "ok") {
        return Ok(None);
    }
    let text = f["warnings"]
        .as_array()
        .and_then(|w| w.first())
        .and_then(|w| w.as_str())
        .or_else(|| f["error"].as_str())
        .unwrap_or("the feature has a warning");
    Ok(Some(text.to_owned()))
}

/// Whether the faces of one ring together have a circle about the axis
/// that spans the angle: the pieces of the faces' edges at one place
/// along and off the axis, together.
fn all_round(shape: &Shape, faces: &[&crate::geom::Face], axis: &Axis, span: f64) -> bool {
    let mut rings: Vec<([f64; 2], f64)> = Vec::new();
    let mut edges: Vec<usize> = faces.iter().flat_map(|f| f.edges.iter().copied()).collect();
    edges.sort_unstable();
    edges.dedup();
    for e in edges.iter().map(|&e| &shape.edges[e]) {
        let Some((c, r, n)) = e.circle else { continue };
        if !axis.parallel(n) || axis.distance(c) > LINEAR {
            continue;
        }
        let at = [axis.sr(c)[0], r];
        match rings
            .iter_mut()
            .find(|x| (x.0[0] - at[0]).abs() < LINEAR && (x.0[1] - at[1]).abs() < LINEAR)
        {
            Some(x) => x.1 += e.length,
            None => rings.push((at, e.length)),
        }
    }
    rings.iter().any(|(at, l)| *l > 0.98 * span * at[1])
}

/// Whether a face is a ring about the axis: an arc of a turned outline.
fn ring(shape: &Shape, axis: &Axis, face: usize) -> bool {
    matches!(shape.faces[face].surface,
        Surface::Torus { axis: own, .. } if axis.same_line(own.origin, own.dir))
}

/// Takes the roundings that are not turned about the axis and the
/// chamfers off the body; reads the shape again when some went.
pub fn take_off(
    lab: &mut Lab,
    body: &str,
    shape: &mut Shape,
    axis: &Axis,
) -> Result<Vec<Rounding>, String> {
    // The beads first: a bead's strips are taken for roundings else.
    let beads = beads_off(lab, body, shape)?;
    let mut out = rounds_off(lab, body, shape, axis)?;
    let first = out.iter().map(|r| r.cluster + 1).max().unwrap_or(0);
    out.extend(beads.into_iter().map(|mut b| {
        b.cluster += first;
        b
    }));
    let first = out.iter().map(|r| r.cluster + 1).max().unwrap_or(0);
    let bevels = bevels_off(lab, body, shape, axis, first)?;
    if !bevels.is_empty() {
        out.extend(bevels);
        grown(shape, &mut out);
    }
    let first = out.iter().map(|r| r.cluster + 1).max().unwrap_or(0);
    out.extend(varied_off(lab, body, shape, first)?);
    Ok(out)
}

/// The edges by their own names, piece by piece: a path is told edge by
/// edge.
pub fn pieces(shape: &Shape, edges: &[usize]) -> Vec<String> {
    edges.iter().map(|&e| shape.edges[e].name.clone()).collect()
}

/// The feature of a bead along edges of the body: a round pipe about
/// them, joined to the body; its diameter a value or a parameter.
pub fn bead_def(body: &str, edges: &[String], diameter: serde_json::Value) -> serde_json::Value {
    json!({"type": "pipe", "path": {"body": body, "edges": edges}, "section": "circular",
           "size": diameter, "operation": "join", "participants": [body]})
}

/// Whether fillets on the edges that stand where the roundings were give
/// the healed body the volume it had with them: tried and undone.
fn over_rings(
    lab: &mut Lab,
    body: &str,
    before: &Shape,
    healed: &Shape,
    off: &[(usize, f64)],
    volume: f64,
) -> Result<bool, String> {
    let without = lab.volume(body)?;
    let mut sets: Vec<(f64, Vec<usize>)> = Vec::new();
    for stood in sharp_edges(before, healed, off) {
        let Some(radius) = off.iter().find(|x| x.0 == stood.face).map(|x| x.1) else {
            continue;
        };
        if radius < LINEAR {
            return Ok(false);
        }
        let at = match sets.iter().position(|x| (x.0 - radius).abs() < LINEAR) {
            Some(at) => at,
            None => {
                sets.push((radius, Vec::new()));
                sets.len() - 1
            }
        };
        if !sets[at].1.contains(&stood.edge) {
            sets[at].1.push(stood.edge);
        }
    }
    if sets.is_empty() {
        return Ok(false);
    }
    let sets: Vec<serde_json::Value> = sets
        .iter()
        .map(|(radius, edges)| {
            json!({"edges": references(healed, edges),
                   "size": {"type": "constant", "radius": radius}})
        })
        .collect();
    let trial = lab.mark();
    let good = match lab.feature("", json!({"type": "fillet", "body": body, "sets": sets})) {
        Ok(uid) => {
            let again = lab.volume(body)?;
            let warning = doubt(lab, &uid)?;
            crate::convert::trace(&format!(
                "  the fillets over the rings: volume {volume:.4}, healed {without:.4}, rounded again {again:.4}{}",
                warning
                    .as_deref()
                    .map_or(String::new(), |w| format!("; {w}"))
            ));
            warning.is_none()
                && (again - volume).abs() < 0.01 * (without - volume).abs() + 1e-9 * volume
        }
        Err(e) => {
            crate::convert::trace(&format!("  no fillets over the rings: {e}"));
            false
        }
    };
    lab.back(trial)?;
    Ok(good)
}

/// Takes the beads off that were laid along an edge: free-form strips
/// that may be a tube about the edge of two walls are one where the body
/// heals without them and a round pipe of their radius along the edge
/// that then stands there gives the body its volume back.
fn beads_off(lab: &mut Lab, body: &str, shape: &mut Shape) -> Result<Vec<Rounding>, String> {
    let started = Instant::now();
    let mut out: Vec<Rounding> = Vec::new();
    let found: Vec<(Vec<String>, f64)> = turned::beads(shape)
        .into_iter()
        .map(|(faces, r)| {
            let names = faces.iter().map(|&f| shape.faces[f].name.clone()).collect();
            (names, r)
        })
        .collect();
    for (names, radius) in found {
        if started.elapsed() > OFF || lab.out_of_time() {
            break;
        }
        let faces: Vec<usize> = names
            .iter()
            .filter_map(|n| shape.faces.iter().position(|f| &f.name == n))
            .collect();
        if faces.len() != names.len() {
            continue;
        }
        let volume = lab.volume(body)?;
        let mark = lab.mark();
        let tried = (|| -> Result<Option<(Shape, Vec<Rounding>)>, String> {
            if lab
                .feature(
                    "",
                    json!({"type": "delete_face", "body": body, "faces": names}),
                )
                .is_err()
            {
                return Ok(None);
            }
            let after = lab.shape(body)?;
            let healed = lab.volume(body)?;
            let off: Vec<(usize, f64)> = faces.iter().map(|&f| (f, radius)).collect();
            let stood = sharp_edges(shape, &after, &off);
            if stood.is_empty() {
                return Ok(None);
            }
            let mut edges: Vec<usize> = stood.iter().map(|s| s.edge).collect();
            edges.sort_unstable();
            edges.dedup();
            let trial = lab.mark();
            let def = bead_def(body, &pieces(&after, &edges), json!(2.0 * radius));
            let good = match lab.feature("", def) {
                Ok(uid) => {
                    let again = lab.volume(body)?;
                    crate::convert::trace(&format!(
                        "  a bead of radius {radius}: volume {volume:.4}, healed {healed:.4}, laid again {again:.4}"
                    ));
                    doubt(lab, &uid)?.is_none()
                        && (again - volume).abs() < 0.01 * (healed - volume).abs() + 1e-9 * volume
                }
                Err(e) => {
                    crate::convert::trace(&format!("  no bead of radius {radius}: {e}"));
                    false
                }
            };
            lab.back(trial)?;
            if !good {
                return Ok(None);
            }
            let cluster = 0;
            let made = faces
                .iter()
                .map(|&face| {
                    let f = &shape.faces[face];
                    Rounding {
                        radius,
                        min: f.min,
                        max: f.max,
                        surface: f.surface,
                        sharp: stood
                            .iter()
                            .filter(|s| s.face == face)
                            .map(|s| s.sharp.clone())
                            .collect(),
                        cluster,
                        bevel: None,
                        varied: None,
                        bead: true,
                    }
                })
                .collect();
            Ok(Some((after, made)))
        })();
        match tried? {
            Some((after, made)) => {
                // One cluster a bead; `out.len()` grows by its faces.
                let cluster = out.iter().map(|r| r.cluster + 1).max().unwrap_or(0);
                out.extend(made.into_iter().map(|mut r| {
                    r.cluster = cluster;
                    r
                }));
                *shape = after;
            }
            None => lab.back(mark)?,
        }
    }
    if !out.is_empty() {
        crate::convert::trace(&format!("  {} strips of beads off", out.len()));
    }
    Ok(out)
}

/// Takes the roundings off whose radius changes along the edge: a
/// free-form strip that ends in two arcs of unlike radii is one where the
/// body heals without it and a fillet from the one radius to the other on
/// the edge that then stands there gives the body its volume and the
/// strip's two end arcs back.
fn varied_off(
    lab: &mut Lab,
    body: &str,
    shape: &mut Shape,
    mut cluster: usize,
) -> Result<Vec<Rounding>, String> {
    let started = Instant::now();
    let mut out = Vec::new();
    let names: Vec<(String, [(Vec3, f64); 2])> = turned::tapered(shape)
        .into_iter()
        .map(|(f, ends)| (shape.faces[f].name.clone(), ends))
        .collect();
    for (name, ends) in names {
        if started.elapsed() > OFF || lab.out_of_time() {
            break;
        }
        let Some(face) = shape.faces.iter().position(|f| f.name == name) else {
            continue;
        };
        let volume = lab.volume(body)?;
        let mark = lab.mark();
        let tried = (|| -> Result<Option<(Shape, Rounding)>, String> {
            if lab
                .feature(
                    "",
                    json!({"type": "delete_face", "body": body, "faces": [name]}),
                )
                .is_err()
            {
                return Ok(None);
            }
            let after = lab.shape(body)?;
            let healed = lab.volume(body)?;
            let larger = ends[0].1.max(ends[1].1);
            let stood = sharp_edges(shape, &after, &[(face, larger)]);
            if stood.is_empty() {
                return Ok(None);
            }
            let edges: Vec<usize> = stood.iter().map(|s| s.edge).collect();
            let varied = Varied { ends };
            let radii = [json!(ends[0].1), json!(ends[1].1)];
            let mut made = false;
            for turned in [false, true] {
                let trial = lab.mark();
                let def = Varied::def(body, &references(&after, &edges), &radii, turned);
                let good = match lab.feature("", def) {
                    Ok(uid) => {
                        let again = lab.volume(body)?;
                        crate::convert::trace(&format!(
                            "  a rounding from {} to {}: volume {volume:.4}, healed {healed:.4}, rounded again {again:.4}",
                            ends[0].1, ends[1].1
                        ));
                        doubt(lab, &uid)?.is_none()
                            && (again - volume).abs()
                                < 0.01 * (healed - volume).abs() + 1e-9 * volume
                            && varied.again(&lab.shape(body)?, &uid)
                    }
                    Err(_) => false,
                };
                lab.back(trial)?;
                if good {
                    made = true;
                    break;
                }
            }
            if !made {
                return Ok(None);
            }
            let f = &shape.faces[face];
            Ok(Some((
                after,
                Rounding {
                    radius: larger,
                    min: f.min,
                    max: f.max,
                    surface: f.surface,
                    sharp: stood.into_iter().map(|s| s.sharp).collect(),
                    cluster,
                    bevel: None,
                    varied: Some(varied),
                    bead: false,
                },
            )))
        })();
        match tried? {
            Some((after, rounding)) => {
                cluster += 1;
                out.push(rounding);
                *shape = after;
            }
            None => lab.back(mark)?,
        }
    }
    if !out.is_empty() {
        crate::convert::trace(&format!("  {} roundings of changing radius off", out.len()));
    }
    Ok(out)
}

/// The sharp edges as long as they are on the body now: an edge that
/// stood where a rounding or chamfer was grows when what it ended on
/// goes too (a flat chamfer that ran on past the end of a conical one).
/// It is the edge between the same two walls whose box holds its own.
fn grown(shape: &Shape, roundings: &mut [Rounding]) {
    for s in roundings.iter_mut().flat_map(|r| r.sharp.iter_mut()) {
        let now = shape.edges.iter().find(|e| {
            if e.seam() || e.faces.len() != 2 {
                return false;
            }
            let (a, b) = (
                &shape.faces[e.faces[0]].surface,
                &shape.faces[e.faces[1]].surface,
            );
            ((alike(a, &s.sides[0]) && alike(b, &s.sides[1]))
                || (alike(a, &s.sides[1]) && alike(b, &s.sides[0])))
                && outside(s.min, s.max, e.min, e.max) < 5.0 * LINEAR
        });
        if let Some(e) = now {
            (s.min, s.max) = (e.min, e.max);
        }
    }
}

/// How far an edge runs beside another: two lines, two arcs about one
/// line, or curves whose points are known. None where it cannot be told,
/// or where they do not keep their distance.
pub fn beside(e: &Edge, o: &Edge) -> Option<f64> {
    if e.line && o.line {
        let d = unit(sub(o.end, o.start));
        if norm(cross(unit(sub(e.end, e.start)), d)) > 5.0 * ANGULAR {
            return None;
        }
        let v = sub(e.point(0.5), o.start);
        return Some(norm(sub(v, crate::geom::mul(d, dot(v, d)))));
    }
    if let (Some((c, r, n)), Some((oc, or, on))) = (e.circle, o.circle) {
        let between = sub(oc, c);
        let along = dot(between, n);
        if norm(cross(n, on)) > 5.0 * ANGULAR
            || norm(sub(between, crate::geom::mul(n, along))) > 5.0 * LINEAR
        {
            return None;
        }
        return Some(along.hypot(or - r));
    }
    // Free curves: every point of the one as far from the other.
    let (p, q) = (turned::samples(e), turned::samples(o));
    if p.len() < 5 || q.len() < 5 {
        return None;
    }
    let to = |x: Vec3| {
        q.windows(2)
            .map(|w| {
                let d = sub(w[1], w[0]);
                let t = (dot(sub(x, w[0]), d) / dot(d, d).max(1e-18)).clamp(0.0, 1.0);
                norm(sub(x, crate::geom::add(w[0], crate::geom::mul(d, t))))
            })
            .fold(f64::INFINITY, f64::min)
    };
    let all: Vec<f64> = p[1..p.len() - 1].iter().map(|&x| to(x)).collect();
    let (lo, hi) = all.iter().fold((f64::INFINITY, 0.0_f64), |(lo, hi), &d| {
        (lo.min(d), hi.max(d))
    });
    (hi - lo < 0.02 * hi.max(LINEAR)).then_some(0.5 * (lo + hi))
}

/// The chamfer feature of edges of a body, each with its distances on the
/// two faces its name lists (`shape.edges[e].faces`, in that order).
/// `sizes`: the smaller and the larger distance, as values or parameters.
/// Equal distances are one set; unequal ones a set for each face the
/// smaller distance is measured on. Only these edges are bevelled, not
/// those that go on from them.
pub fn bevel_def(
    shape: &Shape,
    body: &str,
    edges: &[(usize, [f64; 2])],
    sizes: [serde_json::Value; 2],
) -> serde_json::Value {
    let equal = edges.iter().all(|(_, d)| even(*d));
    if equal {
        let ids: Vec<usize> = edges.iter().map(|x| x.0).collect();
        return json!({"type": "chamfer", "body": body, "sets": [
            {"edges": references(shape, &ids), "tangent_chain": false,
             "size": {"type": "equal_distance", "distance": sizes[0]}}]});
    }
    let mut sets: Vec<(String, Vec<usize>)> = Vec::new();
    for (e, d) in edges {
        let faces = &shape.edges[*e].faces;
        let on = &shape.faces[faces[usize::from(d[1] < d[0])]].name;
        match sets.iter_mut().find(|x| &x.0 == on) {
            Some(x) => x.1.push(*e),
            None => sets.push((on.clone(), vec![*e])),
        }
    }
    let sets: Vec<serde_json::Value> = sets
        .iter()
        .map(|(on, ids)| {
            json!({"edges": references(shape, ids), "reference_face": on, "tangent_chain": false,
                   "size": {"type": "two_distances", "distance1": sizes[0], "distance2": sizes[1]}})
        })
        .collect();
    json!({"type": "chamfer", "body": body, "sets": sets})
}

/// Whether a chamfer's two distances are one.
pub fn even(d: [f64; 2]) -> bool {
    (d[0] - d[1]).abs() < 1e-3 * d[0].abs().max(d[1].abs()).max(1.0)
}

/// Takes the chamfers off the body: narrow flat and conical strips
/// between two walls, the narrowest first (the wall between two chamfers
/// is as much a strip between two slanted faces as they are, until they
/// are gone). A strip is a chamfer where the body heals without it and a
/// chamfer feature on the edge that then stands there, with the two
/// distances the strip had from it, gives the body its volume back; else
/// it stays on the body.
fn bevels_off(
    lab: &mut Lab,
    body: &str,
    shape: &mut Shape,
    axis: &Axis,
    mut cluster: usize,
) -> Result<Vec<Rounding>, String> {
    let started = Instant::now();
    let mut out = Vec::new();
    // The names of strips that are no chamfers.
    let mut refused: Vec<String> = Vec::new();
    let mut whole: Option<f64> = None;
    let mut stay = 0;
    loop {
        let found: Vec<(usize, f64)> = turned::chamfers(shape, axis)
            .into_iter()
            .filter(|x| !refused.contains(&shape.faces[x.0].name))
            .collect();
        let Some(least) = found.iter().map(|x| x.1).min_by(f64::total_cmp) else {
            break;
        };
        if started.elapsed() > OFF || lab.out_of_time() {
            break;
        }
        // Those of one width together.
        let class: Vec<(usize, f64)> = found
            .iter()
            .copied()
            .filter(|x| x.1 - least < 1e-3 * least.max(1.0))
            .collect();
        let names: Vec<String> = class
            .iter()
            .map(|x| shape.faces[x.0].name.clone())
            .collect();
        // A cone that goes on in a face that does not come off with these
        // is a wall, cut in pieces by what crosses it (a dome's cone between
        // the fillets of its vanes): its narrow pieces are no chamfers, and
        // a body healed over one of them is another body.
        let wall = class.iter().any(|x| {
            let own = &shape.faces[x.0].surface;
            matches!(own, Surface::Cone { .. })
                && shape
                    .faces
                    .iter()
                    .enumerate()
                    .any(|(i, f)| !class.iter().any(|c| c.0 == i) && alike(own, &f.surface))
        });
        if wall {
            crate::convert::trace(&format!(
                "  {} strips {least:.4} wide stay: pieces of a cone that goes on beside them",
                class.len()
            ));
            stay = class.len().max(stay);
            refused.extend(names);
            continue;
        }
        let volume = match whole {
            Some(v) => v,
            None => lab.volume(body)?,
        };
        whole = Some(volume);
        let mark = lab.mark();
        let tried = (|| -> Result<Option<(Shape, Vec<Rounding>)>, String> {
            if let Err(e) = lab.feature(
                "",
                json!({"type": "delete_face", "body": body, "faces": names}),
            ) {
                crate::convert::trace(&format!(
                    "  {} strips {least:.4} wide stay: {}",
                    class.len(),
                    e.chars().take(120).collect::<String>()
                ));
                return Ok(None);
            }
            let after = lab.shape(body)?;
            let healed = lab.volume(body)?;
            let groups = connected(shape, &class);
            let mut made: Vec<Rounding> = class
                .iter()
                .map(|(i, w)| {
                    let f = &shape.faces[*i];
                    Rounding {
                        radius: *w,
                        min: f.min,
                        max: f.max,
                        surface: f.surface,
                        sharp: Vec::new(),
                        cluster: cluster
                            + groups
                                .iter()
                                .position(|c| c.iter().any(|x| x.0 == *i))
                                .unwrap_or(0),
                        bevel: None,
                        varied: None,
                        bead: false,
                    }
                })
                .collect();
            // The edges where they were, and how far each strip reached
            // from its edge on either wall.
            let mut edges: Vec<(usize, [f64; 2])> = Vec::new();
            for mut stood in sharp_edges(shape, &after, &class) {
                let rim = |wall: usize| {
                    shape.faces[stood.face]
                        .edges
                        .iter()
                        .map(|&k| &shape.edges[k])
                        .filter(|o| o.faces.contains(&wall))
                        .max_by(|a, b| a.length.total_cmp(&b.length))
                };
                let e = &after.edges[stood.edge];
                // An edge that does not run beside the strip's two rims is
                // none of its own: the end of a neighbour that grew.
                let (Some(a), Some(b)) = (
                    rim(stood.walls[0]).and_then(|o| beside(e, o)),
                    rim(stood.walls[1]).and_then(|o| beside(e, o)),
                ) else {
                    continue;
                };
                let d = [crate::plan::tidy(a), crate::plan::tidy(b)];
                if d[0] < LINEAR || d[1] < LINEAR {
                    continue;
                }
                stood.sharp.bevel = Some(d);
                edges.push((stood.edge, d));
                let Some(at) = class.iter().position(|x| x.0 == stood.face) else {
                    continue;
                };
                let sorted = [d[0].min(d[1]), d[0].max(d[1])];
                // One strip is one chamfer: the same distances all along.
                if made[at]
                    .bevel
                    .is_some_and(|o| !even([o[0], sorted[0]]) || !even([o[1], sorted[1]]))
                {
                    return Ok(None);
                }
                made[at].bevel = Some(sorted);
                made[at].sharp.push(stood.sharp);
            }
            if made.iter().any(|r| r.sharp.is_empty()) {
                crate::convert::trace(&format!(
                    "  {} strips {least:.4} wide: {} have no edge where they were",
                    class.len(),
                    made.iter().filter(|r| r.sharp.is_empty()).count()
                ));
                return Ok(None);
            }
            // The chamfers again, each size as one feature: the volume
            // must be the body's.
            let trial = lab.mark();
            let mut sizes: Vec<[f64; 2]> = Vec::new();
            for r in &made {
                let d = r.bevel.unwrap_or_default();
                if !sizes
                    .iter()
                    .any(|o| even([o[0], d[0]]) && even([o[1], d[1]]))
                {
                    sizes.push(d);
                }
            }
            let mut sound = true;
            for size in &sizes {
                let own: Vec<(usize, [f64; 2])> = edges
                    .iter()
                    .copied()
                    .filter(|(_, d)| {
                        even([size[0], d[0].min(d[1])]) && even([size[1], d[0].max(d[1])])
                    })
                    .collect();
                let def = bevel_def(&after, body, &own, [json!(size[0]), json!(size[1])]);
                sound = match lab.feature("", def) {
                    Ok(uid) => doubt(lab, &uid)?.is_none(),
                    Err(_) => false,
                };
                if !sound {
                    break;
                }
            }
            let again = if sound { lab.volume(body)? } else { healed };
            lab.back(trial)?;
            crate::convert::trace(&format!(
                "  {} strips {least:.4} wide: sizes {sizes:?}, volume {volume:.4}, healed {healed:.4}, bevelled again {again:.4}",
                class.len()
            ));
            if !sound || (again - volume).abs() > 0.01 * (healed - volume).abs() + 1e-9 * volume {
                return Ok(None);
            }
            Ok(Some((after, made)))
        })();
        match tried? {
            Some((after, made)) => {
                cluster = made.iter().map(|r| r.cluster + 1).max().unwrap_or(cluster);
                out.extend(made);
                *shape = after;
                // The body is another now: its volume is the healed one's,
                // and strips that could not go may go now (a flat chamfer
                // that ran on into a conical one).
                whole = None;
                refused.clear();
            }
            None => {
                lab.back(mark)?;
                refused.extend(names);
                stay = class.len().max(stay);
            }
        }
    }
    if !out.is_empty() || stay > 0 {
        crate::convert::trace(&format!(
            "  {} chamfers off, {} strips stay",
            out.len(),
            refused.len()
        ));
    }
    Ok(out)
}

/// Takes the roundings that are not turned about the axis off the body,
/// all at once, else group by group; reads the shape again when some
/// went.
fn rounds_off(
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
    let delete = |lab: &mut Lab, faces: &[(usize, f64)]| {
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
    // The time runs from the first try: where that alone took it all (the
    // faces of twisted vanes, taken for roundings), no part is tried.
    let started = Instant::now();
    // Rings about the axis that go on from a rounding are arcs of the
    // turned outline that another rounding ran over: they stay on the
    // body where it heals without them, and the fillet that ran over them
    // finds them again when it comes back.
    #[allow(clippy::type_complexity)]
    let (rings, others): (Vec<(usize, f64)>, Vec<(usize, f64)>) =
        found.iter().partition(|x| ring(shape, &axis, x.0));
    let mark = lab.mark();
    // Tried only where most of each ring is there: a failed try takes as
    // long as the one after it.
    let span = turned::sector(shape, &turned::Frame::new(axis)).map_or(TAU, |s| s.1 - s.0);
    let mostly = rings.iter().all(|x| {
        let pieces: Vec<&crate::geom::Face> = rings
            .iter()
            .map(|r| &shape.faces[r.0])
            .filter(|f| alike(&f.surface, &shape.faces[x.0].surface))
            .collect();
        all_round(shape, &pieces, &axis, 0.5 * span)
    });
    // And they stay only where the fillets that ran over them come back:
    // of each kind of rounding that touches a ring one is taken off
    // alone, and a fillet on the edge that then stands there must give
    // the body its volume back. A fillet the kernel does not make over
    // the arc as the file has it would leave a sliver no feature and no
    // boolean brings back.
    let mut over = !rings.is_empty() && !others.is_empty() && mostly;
    if !rings.is_empty() {
        crate::convert::trace(&format!(
            "  {} rings a rounding ran over, {} other roundings; most of each ring is there: {mostly}",
            rings.len(),
            others.len()
        ));
    }
    if over {
        let volume = lab.volume(body)?;
        let touches = |group: &[(usize, f64)]| {
            group.iter().any(|x| {
                shape.faces[x.0].edges.iter().any(|&e| {
                    shape.edges[e]
                        .faces
                        .iter()
                        .any(|f| rings.iter().any(|r| r.0 == *f))
                })
            })
        };
        for class in classes(shape, &axis, connected(shape, &others)) {
            let Some(one) = class.iter().find(|g| touches(g)) else {
                continue;
            };
            let good = delete(lab, one) && {
                let healed = lab.shape(body)?;
                over_rings(lab, body, shape, &healed, one, volume)?
            };
            lab.back(mark)?;
            if !good {
                over = false;
                break;
            }
        }
    }
    let kept = over && delete(lab, &others) && {
        // Arcs of the outline they are where each now goes all the way
        // round, or from one side of the sector to the other; the
        // rounding at the end of a vane's foot does not.
        let healed = lab.shape(body)?;
        let whole = rings.iter().all(|x| {
            let pieces: Vec<&crate::geom::Face> = healed
                .faces
                .iter()
                .filter(|f| alike(&f.surface, &shape.faces[x.0].surface))
                .collect();
            all_round(&healed, &pieces, &axis, span)
        });
        crate::convert::trace(&format!(
            "  {} rings about the axis, over {span:.4} rad: {}",
            rings.len(),
            if whole {
                "arcs of the outline"
            } else {
                "roundings"
            }
        ));
        if !whole {
            lab.back(mark)?;
        }
        whole
    };
    if kept {
        off = others;
    } else if delete(lab, &found) {
        off = found.clone();
    } else if groups.len() > 1 {
        for class in classes(shape, &axis, groups) {
            if started.elapsed() > OFF || lab.out_of_time() {
                break;
            }
            let all: Vec<(usize, f64)> = class.iter().flatten().copied().collect();
            if delete(lab, &all) {
                off.extend(all);
            } else if class.len() > 1 {
                for group in &class {
                    if started.elapsed() > OFF || lab.out_of_time() {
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
    let clusters = connected(&before, &off);
    let mut roundings: Vec<Rounding> = off
        .iter()
        .map(|(i, r)| {
            let f = &before.faces[*i];
            Rounding {
                radius: *r,
                min: f.min,
                max: f.max,
                surface: f.surface,
                sharp: Vec::new(),
                cluster: clusters
                    .iter()
                    .position(|c| c.iter().any(|x| x.0 == *i))
                    .unwrap_or(0),
                bevel: None,
                varied: None,
                bead: false,
            }
        })
        .collect();
    let faces: Vec<usize> = off.iter().map(|x| x.0).collect();
    for (i, r) in &off {
        let f = &before.faces[*i];
        crate::convert::trace(&format!(
            "  off: {} radius {r:.4} area {:.3} box {:.2?} {:.2?}",
            f.name, f.area, f.min, f.max
        ));
    }
    for stood in sharp_edges(&before, shape, &off) {
        crate::convert::trace(&format!(
            "  stood: {} for {} along {:?} between {} and {}",
            shape.edges[stood.edge].name,
            before.faces[stood.face].name,
            stood
                .along
                .iter()
                .map(|f| before.faces[*f].name.as_str())
                .collect::<Vec<_>>(),
            before.faces[stood.walls[0]].name,
            before.faces[stood.walls[1]].name
        ));
        for f in &stood.along {
            if let Some(at) = faces.iter().position(|x| x == f) {
                roundings[at].sharp.push(stood.sharp.clone());
            }
        }
        if let Some(at) = faces.iter().position(|x| *x == stood.face) {
            roundings[at].sharp.push(stood.sharp);
        }
    }
    crate::convert::trace(&format!(
        "  {} sharp edges where they were, each counted with every face it stands for",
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

    fn line(a: Vec3, b: Vec3) -> Edge {
        Edge {
            name: String::new(),
            line: true,
            circle: None,
            start: a,
            end: b,
            min: [a[0].min(b[0]), a[1].min(b[1]), a[2].min(b[2])],
            max: [a[0].max(b[0]), a[1].max(b[1]), a[2].max(b[2])],
            length: norm(sub(b, a)),
            faces: Vec::new(),
            free: None,
        }
    }

    fn arc(center: Vec3, radius: f64) -> Edge {
        Edge {
            name: String::new(),
            line: false,
            circle: Some((center, radius, [1.0, 0.0, 0.0])),
            start: [center[0], center[1] + radius, center[2]],
            end: [center[0], center[1] - radius, center[2]],
            min: [0.0; 3],
            max: [0.0; 3],
            length: std::f64::consts::PI * radius,
            faces: Vec::new(),
            free: None,
        }
    }

    #[test]
    fn a_chamfers_distances_are_how_far_its_rims_run_beside_the_edge() {
        // Two lines side by side, whatever their lengths.
        let edge = line([0.0, 0.0, 0.0], [10.0, 0.0, 0.0]);
        let d = beside(&edge, &line([2.0, 0.0, 1.5], [8.0, 0.0, 1.5])).unwrap();
        assert!((d - 1.5).abs() < 1e-12);
        assert!(beside(&edge, &line([0.0, 0.0, 1.0], [10.0, 0.0, 2.0])).is_none());
        // Arcs about one line: along it, off it, and both.
        let rim = arc([0.0, 76.0, 0.0], 7.0);
        let d = beside(&rim, &arc([1.0, 76.0, 0.0], 7.0)).unwrap();
        assert!((d - 1.0).abs() < 1e-12);
        let d = beside(&rim, &arc([0.0, 76.0, 0.0], 6.0)).unwrap();
        assert!((d - 1.0).abs() < 1e-12);
        let d = beside(&rim, &arc([3.0, 76.0, 0.0], 3.0)).unwrap();
        assert!((d - 5.0).abs() < 1e-12);
        assert!(beside(&rim, &arc([0.0, 70.0, 0.0], 7.0)).is_none());
        // A line and an arc keep no distance.
        assert!(beside(&edge, &rim).is_none());
        assert!(even([1.0, 1.0004]));
        assert!(!even([1.0, 2.0]));
    }

    #[test]
    fn a_fillet_is_where_the_roundings_and_what_hung_on_them_were() {
        let b = |lo: f64, hi: f64| ([lo; 3], [hi; 3]);
        // Nothing hung on them: the box made is theirs.
        assert!(covers(b(0.0, 10.0), b(0.0, 10.0), b(0.0, 10.0), 1.0));
        assert!(!covers(b(0.0, 12.0), b(0.0, 10.0), b(0.0, 10.0), 1.0));
        assert!(!covers(b(0.0, 8.0), b(0.0, 10.0), b(0.0, 10.0), 1.0));
        // With a corner beside them it may reach as far as the corner did,
        // and must still hold the roundings themselves.
        assert!(covers(b(0.0, 12.0), b(0.0, 10.0), b(0.0, 12.0), 1.0));
        assert!(covers(b(0.0, 10.0), b(0.0, 10.0), b(0.0, 12.0), 1.0));
        assert!(!covers(b(0.0, 13.0), b(0.0, 10.0), b(0.0, 12.0), 1.0));
        assert!(!covers(b(2.0, 12.0), b(0.0, 10.0), b(0.0, 12.0), 1.0));
        // No faces made at all.
        let none = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
        assert!(!covers(none, b(0.0, 10.0), b(0.0, 10.0), 1.0));
    }

    #[test]
    fn a_box_in_a_box() {
        assert_eq!(outside([1.0; 3], [2.0; 3], [0.0; 3], [3.0; 3]), 0.0);
        assert!((outside([1.0; 3], [3.5, 2.0, 2.0], [0.0; 3], [3.0; 3]) - 0.5).abs() < 1e-12);
    }

    #[test]
    fn a_beads_arcs_are_centred_on_its_walls() {
        // The tube of a bead is about the edge of its two walls: its end
        // arcs' centres are on both; a fillet's are its radius off them.
        let wall = Surface::Cylinder {
            axis: Axis::new([0.0; 3], [1.0, 0.0, 0.0]),
            radius: 60.0,
        };
        assert!(turned::off(&wall, [5.0, 60.0, 0.0]).unwrap() < 1e-12);
        assert!((turned::off(&wall, [5.0, 0.0, 61.5]).unwrap() - 1.5).abs() < 1e-12);
        assert!((turned::off(&plane(2.0), [7.0, 1.0, 3.0]).unwrap() - 1.0).abs() < 1e-12);
        assert!(turned::off(&Surface::Other, [0.0; 3]).is_none());
    }

    #[test]
    fn a_bead_is_a_round_pipe_joined_to_its_own_body() {
        let def = bead_def("F4.b0", &["E{a|b}#0".to_owned()], json!("Liner_Bead1_D"));
        assert_eq!(def["type"], "pipe");
        assert_eq!(def["path"]["edges"][0], "E{a|b}#0");
        assert_eq!(def["size"], "Liner_Bead1_D");
        // Not to the imported body beside it.
        assert_eq!(def["participants"], json!(["F4.b0"]));
    }
}
