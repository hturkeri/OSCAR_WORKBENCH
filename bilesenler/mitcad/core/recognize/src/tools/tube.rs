// SPDX-License-Identifier: MIT
//! Tubes: a round section, hollow or not, along a path of straight legs
//! and bends in space (a fuel manifold's pigtails). Such a body has no
//! turned base; it is read whole from its cylinders and tori, made as a
//! 3D sketch with rounded corners and a pipe along it, and counts when
//! the pipe's volume, area and centre are the body's.

use serde_json::json;

use crate::build::{Builder, Names};
use crate::convert::{BodyReport, Feature, unlike};
use crate::geom::{ANGULAR, LINEAR, Shape, Surface, Vec3, add, cross, dot, mul, norm, sub, unit};
use crate::lab::{BodyInfo, Lab};
use crate::plan::profile::tidy;

/// A tube along straight legs with rounded corners.
#[derive(Debug, Clone, PartialEq)]
pub struct Tube {
    /// Where it starts, its corners (where the legs' lines meet) and
    /// where it ends.
    pub points: Vec<Vec3>,
    /// The radius of the bend at each corner.
    pub bends: Vec<f64>,
    /// The diameter outside, and inside where it is hollow.
    pub outer: f64,
    pub inner: Option<f64>,
}

/// A piece of the path: a straight leg or a bend, from end to end.
#[derive(Debug, Clone, Copy)]
struct Piece {
    a: Vec3,
    b: Vec3,
    /// A bend's radius.
    bend: Option<f64>,
}

fn same(a: Vec3, b: Vec3) -> bool {
    norm(sub(a, b)) < 5.0 * LINEAR
}

/// Where two lines meet, if they do: `p` along `u` and `q` along `v`.
pub fn meeting(p: Vec3, u: Vec3, q: Vec3, v: Vec3) -> Option<Vec3> {
    let n = cross(u, v);
    let d = dot(n, n);
    if d < ANGULAR * ANGULAR {
        return None;
    }
    let w = sub(q, p);
    let t = dot(cross(w, v), n) / d;
    let s = dot(cross(w, u), n) / d;
    let (x, y) = (add(p, mul(u, t)), add(q, mul(v, s)));
    same(x, y).then_some(x)
}

/// The pieces in order from one free end to the other, each turned to
/// start where the one before it ends.
fn chain(mut pieces: Vec<Piece>) -> Option<Vec<Piece>> {
    let free = |pieces: &[Piece], p: Vec3| {
        pieces
            .iter()
            .filter(|x| same(x.a, p) || same(x.b, p))
            .count()
            == 1
    };
    let first = pieces
        .iter()
        .position(|x| x.bend.is_none() && (free(&pieces, x.a) || free(&pieces, x.b)))?;
    let mut start = pieces.swap_remove(first);
    // Its free end first.
    if pieces
        .iter()
        .any(|x| same(x.a, start.a) || same(x.b, start.a))
    {
        std::mem::swap(&mut start.a, &mut start.b);
    }
    let mut out = vec![start];
    while !pieces.is_empty() {
        let end = out[out.len() - 1].b;
        let next = pieces
            .iter()
            .position(|x| same(x.a, end) || same(x.b, end))?;
        let mut piece = pieces.swap_remove(next);
        if !same(piece.a, end) {
            std::mem::swap(&mut piece.a, &mut piece.b);
        }
        out.push(piece);
    }
    Some(out)
}

/// The path of pieces as corners: legs and bends must take turns, a leg
/// first and last.
fn corners(pieces: &[Piece]) -> Option<(Vec<Vec3>, Vec<f64>)> {
    if pieces.len() < 3 || pieces.len().is_multiple_of(2) {
        return None;
    }
    let mut points = vec![pieces[0].a];
    let mut bends = Vec::new();
    for k in (1..pieces.len()).step_by(2) {
        let (before, bend, after) = (pieces[k - 1], pieces[k], pieces[k + 1]);
        if before.bend.is_some() || after.bend.is_some() {
            return None;
        }
        bends.push(bend.bend?);
        points.push(meeting(
            before.b,
            unit(sub(before.b, before.a)),
            after.a,
            unit(sub(after.a, after.b)),
        )?);
    }
    points.push(pieces[pieces.len() - 1].b);
    Some((points, bends))
}

impl Tube {
    /// The tube a body's faces tell: cylinders and tori of one radius
    /// (and of one more inside), from end to end.
    pub fn read(shape: &Shape) -> Option<Self> {
        let mut radii: Vec<f64> = Vec::new();
        for f in &shape.faces {
            let r = match f.surface {
                Surface::Cylinder { radius, .. } => radius,
                Surface::Torus { minor, .. } => minor,
                Surface::Plane { .. } => continue,
                _ => return None,
            };
            if !radii.iter().any(|o| (o - r).abs() < LINEAR) {
                radii.push(r);
            }
        }
        radii.sort_by(f64::total_cmp);
        let (outer, inner) = match radii[..] {
            [r] => (r, None),
            [i, r] => (r, Some(i)),
            _ => {
                crate::convert::trace(&format!("  tube: radii {radii:?}"));
                return None;
            }
        };
        // The centres of the circles of the tube's own radius at a face's
        // ends, on the path.
        let ends = |f: &crate::geom::Face, on: &dyn Fn(Vec3) -> bool| -> Vec<Vec3> {
            let mut out: Vec<Vec3> = Vec::new();
            for &e in &f.edges {
                if let Some((c, r, _)) = shape.edges[e].circle
                    && (r - outer).abs() < LINEAR
                    && on(c)
                    && !out.iter().any(|o| same(*o, c))
                {
                    out.push(c);
                }
            }
            out
        };
        let mut pieces: Vec<Piece> = Vec::new();
        for f in &shape.faces {
            let (found, bend) = match f.surface {
                Surface::Cylinder { axis, radius } if (radius - outer).abs() < LINEAR => {
                    (ends(f, &|c| axis.distance(c) < LINEAR), None)
                }
                Surface::Torus {
                    center,
                    axis,
                    major,
                    minor,
                } if (minor - outer).abs() < LINEAR => (
                    ends(f, &|c| {
                        let v = sub(c, center);
                        (norm(v) - major).abs() < LINEAR && dot(v, axis.dir).abs() < LINEAR
                    }),
                    Some(major),
                ),
                _ => continue,
            };
            let [a, b] = found[..] else {
                crate::convert::trace(&format!("  tube: face {:?} has ends {found:?}", f.surface));
                return None;
            };
            // A face in two halves is one piece.
            if !pieces
                .iter()
                .any(|p| (same(p.a, a) && same(p.b, b)) || (same(p.a, b) && same(p.b, a)))
            {
                pieces.push(Piece { a, b, bend });
            }
        }
        let (points, bends) = corners(&chain(pieces)?)?;
        Some(Self {
            points,
            bends,
            outer: 2.0 * outer,
            inner: inner.map(|r| 2.0 * r),
        })
    }
}

/// A body that is a tube, made as a pipe along a 3D sketch. None where it
/// is none or the pipe is not the body; all that was tried is undone.
pub fn body(
    lab: &mut Lab,
    names: &mut Names,
    labels: &mut Vec<String>,
    label: &str,
    info: &BodyInfo,
    shape: &Shape,
    r: &mut BodyReport,
) -> Option<String> {
    let mut label = label.to_owned();
    let mut k = 2;
    while labels.contains(&label) {
        label = format!(
            "{}{k}",
            label.trim_end_matches(|c: char| c.is_ascii_digit())
        );
        k += 1;
    }
    let Some(tube) = Tube::read(shape) else {
        // No tube: one free-form solid, a loft through its own sections.
        let (body, feature, off) = super::loft::solid(lab, names, &label, info, shape)?;
        labels.push(label.clone());
        r.name = label;
        r.base = "sections";
        r.features.push(feature);
        r.difference = off;
        r.made_volume = lab.volume(&body).unwrap_or(0.0);
        r.made_area = lab
            .bodies()
            .ok()
            .and_then(|l| l.into_iter().find(|x| x.uid == body))
            .map_or(0.0, |x| x.area);
        r.result = "parametric".to_owned();
        return Some(body);
    };
    let mark = lab.mark();
    let used = names.used.clone();
    let made = (|| -> Result<(String, Feature, f64), String> {
        let mut b = Builder::new(lab, names, label.clone());
        let sketch = b
            .lab
            .run(json!({"cmd": "sketch3d.create", "name": format!("{label} path")}))?;
        let sketch = sketch["uid"].as_str().ok_or("no 3D sketch")?.to_owned();
        let mut points: Vec<String> = Vec::new();
        for w in tube.points.windows(2) {
            let start = match points.last() {
                Some(p) => json!(p),
                None => json!(w[0].map(tidy)),
            };
            let line = b
                .lab
                .run(json!({"cmd": "sketch3d.add_line", "sketch": sketch,
                                        "start": start, "end": w[1].map(tidy)}))?;
            let id = |k: &str| line[k].as_str().map(str::to_owned).ok_or("no line");
            if points.is_empty() {
                points.push(id("start")?);
            }
            points.push(id("end")?);
        }
        b.lab
            .run(json!({"cmd": "sketch3d.fix", "sketch": sketch, "points": points}))?;
        // Bends of one radius share its value.
        let mut radii: Vec<(f64, String)> = Vec::new();
        for (k, radius) in tube.bends.iter().enumerate() {
            let corner = &points[k + 1];
            let value = match radii.iter().find(|x| (x.0 - radius).abs() < LINEAR) {
                Some(x) => x.1.clone(),
                None => {
                    let name = if radii.is_empty() {
                        "Bend_R".to_owned()
                    } else {
                        format!("Bend_R{}", radii.len() + 1)
                    };
                    let v = b.length(&name, *radius, "the radius of the path's bends")?;
                    radii.push((*radius, v.clone()));
                    v
                }
            };
            let rounded = b
                .lab
                .run(json!({"cmd": "sketch3d.fillet", "sketch": sketch,
                                           "points": [corner], "radius": tidy(*radius)}))?;
            let dimension = rounded["dimension"]
                .as_str()
                .ok_or("the corner took no bend")?;
            b.lab
                .run(json!({"cmd": "sketch3d.set_dimension", "sketch": sketch,
                             "dimension": dimension, "value": value}))?;
        }
        let state = b
            .lab
            .cad
            .query(&json!({"query": "sketch3d", "uid": sketch}))?;
        let path = state["chains"][0]["curves"].clone();
        if state["chains"].as_array().map_or(0, Vec::len) != 1 || !path.is_array() {
            return Err("the path is not one chain".to_owned());
        }
        b.made.features.push("spatial_sketch".to_owned());
        let size = b.length("D", tube.outer, "the tube's diameter outside")?;
        let mut def = json!({"type": "pipe", "path": {"spatial_sketch": sketch, "curves": path},
                             "size": size, "operation": "new_body"});
        if let Some(inner) = tube.inner {
            def["thickness"] =
                json!(b.length("T", 0.5 * (tube.outer - inner), "the tube's wall thickness")?);
        }
        let body = format!("{}.b0", b.feature("tube", def)?);
        let made = std::mem::take(&mut b.made);
        let off = unlike(lab, &body, &info.uid, true)? / info.volume;
        Ok((
            body,
            Feature {
                name: format!("{label}_Tube"),
                kind: "tube",
                count: 1,
                diameter: Some(tube.outer),
                tier: "exact",
                parameters: made.parameters,
                features: made.features,
                miss: off,
                verified: "body",
            },
            off,
        ))
    })();
    match made {
        Ok((body, feature, off)) if off < 1e-4 => {
            labels.push(label.clone());
            r.name = label;
            r.base = "path";
            r.features.push(feature);
            r.difference = off;
            r.made_volume = lab.volume(&body).unwrap_or(0.0);
            r.made_area = lab
                .bodies()
                .ok()
                .and_then(|l| l.into_iter().find(|x| x.uid == body))
                .map_or(0.0, |x| x.area);
            r.result = "parametric".to_owned();
            Some(body)
        }
        other => {
            if let Ok((_, _, off)) = &other {
                crate::convert::trace(&format!("  {label}: a tube differs by {off:.3e}"));
            } else if let Err(e) = &other {
                crate::convert::trace(&format!("  {label}: no tube: {e}"));
            }
            lab.back(mark).ok()?;
            names.used = used;
            None
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn legs_and_bends_in_any_order_are_one_path() {
        // An L in space with one bend of radius 5 at the corner (10, 0, 0),
        // the pieces given out of order and the wrong way round.
        let pieces = vec![
            Piece {
                a: [10.0, 0.0, 20.0],
                b: [10.0, 0.0, 5.0],
                bend: None,
            },
            Piece {
                a: [5.0, 0.0, 0.0],
                b: [10.0, 0.0, 5.0],
                bend: Some(5.0),
            },
            Piece {
                a: [5.0, 0.0, 0.0],
                b: [-8.0, 0.0, 0.0],
                bend: None,
            },
        ];
        let ordered = chain(pieces).unwrap();
        let (points, bends) = corners(&ordered).unwrap();
        assert_eq!(bends, vec![5.0]);
        assert_eq!(points.len(), 3);
        assert!(same(points[1], [10.0, 0.0, 0.0]), "{points:?}");
        let ends = [points[0], points[2]];
        assert!(ends.iter().any(|p| same(*p, [-8.0, 0.0, 0.0])));
        assert!(ends.iter().any(|p| same(*p, [10.0, 0.0, 20.0])));
    }

    #[test]
    fn lines_that_pass_each_other_do_not_meet() {
        let x = [1.0, 0.0, 0.0];
        let y = [0.0, 1.0, 0.0];
        assert!(meeting([0.0; 3], x, [3.0, -2.0, 0.0], y).is_some());
        assert!(meeting([0.0; 3], x, [3.0, -2.0, 1.0], y).is_none());
        assert!(meeting([0.0; 3], x, [0.0, 1.0, 0.0], x).is_none());
    }
}
