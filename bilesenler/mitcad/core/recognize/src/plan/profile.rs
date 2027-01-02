// SPDX-License-Identifier: MIT
//! Sketch planes and profiles: the curves of a sketch and a point in each
//! area it takes, and the entities MitCad makes of them.

use serde_json::{Value, json};

use crate::arrangement::{Arrangement, MERGE, P2, Segment, dist};
use crate::curves::{Free, Shape as FreeShape};
use crate::geom::{Vec3, cross, dot, sub};
use crate::lab::Lab;
use crate::turned::Frame;

/// A sketch plane: its origin and axes.
#[derive(Debug, Clone, Copy)]
pub struct Plane {
    pub origin: Vec3,
    pub x: Vec3,
    pub y: Vec3,
}

impl Plane {
    pub fn normal(&self) -> Vec3 {
        cross(self.x, self.y)
    }
    pub fn to(&self, p: Vec3) -> P2 {
        let v = sub(p, self.origin);
        [dot(v, self.x), dot(v, self.y)]
    }
    pub fn fixed(&self) -> Value {
        json!({"type": "construction_plane",
               "definition": {"type": "fixed", "origin": self.origin, "x_axis": self.x, "y_axis": self.y}})
    }
}

impl Frame {
    /// (position along the axis, radius) as sketch coordinates.
    pub fn meridian_plane(&self) -> Plane {
        Plane {
            origin: self.axis.origin,
            x: self.axis.dir,
            y: self.zero,
        }
    }
    /// The plane square to the axis at its origin.
    pub fn cross_plane(&self) -> Plane {
        Plane {
            origin: self.axis.origin,
            x: self.zero,
            y: self.side(),
        }
    }
}

/// A profile: the curves of a sketch and a point in each area it takes.
#[derive(Debug, Clone, Default)]
pub struct Profile {
    pub curves: Vec<Segment>,
    /// Ellipses and splines of the outline.
    pub free: Vec<Free<P2>>,
    pub inside: Vec<P2>,
}

impl Profile {
    pub fn of(a: &Arrangement, areas: &[usize], known: &[Free<P2>]) -> Self {
        let mut curves = a.boundary(areas);
        let free = crate::curves::exact(&mut curves, known);
        Self {
            curves,
            free,
            inside: areas.iter().map(|&i| a.areas[i].inside).collect(),
        }
    }
    /// Through a map that turns and moves but does not mirror.
    pub fn moved(&self, map: &dyn Fn(P2) -> P2) -> Self {
        Self {
            curves: self.curves.iter().map(|c| c.moved(map)).collect(),
            free: self.free.iter().map(|f| f.map(map)).collect(),
            inside: self.inside.iter().map(|p| map(*p)).collect(),
        }
    }
    /// Its outline `d` further out (or in), of lines and arcs alone: a trial
    /// body whose faces do not lie on the body's own.
    pub fn grown(&self, d: f64) -> Option<Self> {
        let curves = crate::arrangement::offset(&self.curves, d)?;
        Some(Self {
            curves,
            free: Vec::new(),
            inside: self.inside.clone(),
        })
    }
    pub fn len(&self) -> usize {
        self.curves.len() + self.free.len()
    }
    /// The areas of its own curves it takes.
    fn taken(&self) -> (Arrangement, Vec<usize>) {
        let a = Arrangement::new(self.curves.clone());
        let areas = (0..a.areas.len())
            .filter(|&i| self.inside.iter().any(|p| a.contains(i, *p)))
            .collect();
        (a, areas)
    }
    /// The areas of it that hold one of `points`, where those are fewer
    /// than all it takes: a ring of several areas apart kept to the ones
    /// a lump lies in. None where it is one area, where every area holds
    /// a point or none does, and for a profile with free curves.
    pub fn part(&self, points: &[P2]) -> Option<Self> {
        if !self.free.is_empty() {
            return None;
        }
        let (all, taken) = self.taken();
        let kept: Vec<usize> = taken
            .iter()
            .copied()
            .filter(|&i| points.iter().any(|p| all.contains(i, *p)))
            .collect();
        if kept.is_empty() || kept.len() == taken.len() {
            return None;
        }
        Some(Self {
            curves: all.boundary(&kept),
            free: Vec::new(),
            inside: kept.iter().map(|&i| all.areas[i].inside).collect(),
        })
    }
    /// What of it lies in none of `takes`, profiles in the same plane's
    /// coordinates; all of lines and arcs alone. Its own corners stay
    /// corners: a line of the result that runs on through one is two
    /// lines there, so that the part it had before is drawn at the values
    /// it had before. None where nothing is left.
    pub fn without(&self, takes: &[Profile]) -> Option<Self> {
        if !self.free.is_empty() || takes.iter().any(|t| !t.free.is_empty()) {
            return None;
        }
        let own = self.taken();
        let others: Vec<(Arrangement, Vec<usize>)> = takes.iter().map(Profile::taken).collect();
        let within = |r: &(Arrangement, Vec<usize>), p: P2| r.1.iter().any(|&i| r.0.contains(i, p));
        let mut curves = self.curves.clone();
        curves.extend(takes.iter().flat_map(|t| t.curves.iter().copied()));
        let all = Arrangement::new(curves);
        let kept: Vec<usize> = (0..all.areas.len())
            .filter(|&i| {
                let p = all.areas[i].inside;
                within(&own, p) && !others.iter().any(|o| within(o, p))
            })
            .collect();
        if kept.is_empty() {
            return None;
        }
        let corners: Vec<P2> = self.curves.iter().flat_map(|c| [c.a, c.b]).collect();
        let mut out = Vec::new();
        for c in all.boundary(&kept) {
            if c.curve != crate::arrangement::Curve::Line {
                out.push(c);
                continue;
            }
            let eps = MERGE / c.length().max(MERGE);
            let mut cuts: Vec<f64> = corners
                .iter()
                .filter(|p| c.distance(**p) < MERGE)
                .map(|p| c.parameter(*p))
                .filter(|t| *t > eps && *t < 1.0 - eps)
                .collect();
            cuts.sort_by(f64::total_cmp);
            cuts.dedup_by(|a, b| (*a - *b).abs() < eps);
            let mut from = c.a;
            for t in cuts {
                // The corner itself, not its foot on the line.
                let at = c.at(t);
                let at = corners
                    .iter()
                    .copied()
                    .find(|p| dist(*p, at) < MERGE)
                    .unwrap_or(at);
                out.push(Segment::line(from, at));
                from = at;
            }
            out.push(Segment::line(from, c.b));
        }
        Some(Self {
            curves: out,
            free: Vec::new(),
            inside: kept.iter().map(|&i| all.areas[i].inside).collect(),
        })
    }
}

/// Emits a sketch with plain curves (no dimensions) on a fixed plane.
pub fn plain_sketch(lab: &mut Lab, plane: &Plane, profile: &Profile) -> Result<String, String> {
    let p = lab.feature("", plane.fixed())?;
    lab.feature(
        "",
        json!({"type": "sketch", "plane": p, "entities": entities(profile).0}),
    )
}

/// A sketch's entities, each curve's id and end points, and the points.
pub type Entities = (Vec<Value>, Vec<(String, String, String)>, Vec<(String, P2)>);

/// The points and curves of a sketch, and each curve's id and end points.
pub fn entities(profile: &Profile) -> Entities {
    let mut out = Vec::new();
    let mut points: Vec<(String, P2)> = Vec::new();
    let mut ids = Vec::new();
    let mut n = 0;
    let mut point = |p: P2, own: bool, out: &mut Vec<Value>, n: &mut usize| -> String {
        if !own
            && let Some((id, _)) = points
                .iter()
                .find(|(_, q)| dist(*q, p) < crate::arrangement::MERGE)
        {
            return id.clone();
        }
        *n += 1;
        let id = format!("p{n}");
        out.push(json!({"id": id, "type": "point", "at": [tidy(p[0]), tidy(p[1])]}));
        points.push((id.clone(), p));
        id
    };
    for s in &profile.curves {
        if let crate::arrangement::Curve::Arc { center, radius } = s.curve
            && dist(s.a, s.b) < crate::arrangement::MERGE
        {
            let c = point(center, true, &mut out, &mut n);
            n += 1;
            out.push(json!({"id": format!("c{n}"), "type": "circle", "center": c, "radius": tidy(radius)}));
            ids.push((format!("c{n}"), c.clone(), c));
            continue;
        }
        let (a, b) = (
            point(s.a, false, &mut out, &mut n),
            point(s.b, false, &mut out, &mut n),
        );
        match s.curve {
            crate::arrangement::Curve::Line => {
                n += 1;
                out.push(json!({"id": format!("c{n}"), "type": "line", "start": a, "end": b}));
            }
            crate::arrangement::Curve::Arc { center, .. } => {
                let c = point(center, true, &mut out, &mut n);
                n += 1;
                out.push(json!({"id": format!("c{n}"), "type": "arc", "center": c, "start": a, "end": b}));
            }
        }
        ids.push((format!("c{n}"), a, b));
    }
    for f in &profile.free {
        let last = f.points.len() - 1;
        if let FreeShape::Ellipse {
            center,
            major,
            minor,
        } = &f.shape
            && dist(f.points[0], f.points[last]) < crate::arrangement::MERGE
        {
            // All the way round: an ellipse, not an arc of one.
            let c = point(*center, true, &mut out, &mut n);
            let m = point(*major, true, &mut out, &mut n);
            n += 1;
            out.push(
                json!({"id": format!("c{n}"), "type": "ellipse", "center": c, "major": m,
                            "minor_radius": minor}),
            );
            continue;
        }
        let (mut a, mut b) = (
            point(f.points[0], false, &mut out, &mut n),
            point(f.points[last], false, &mut out, &mut n),
        );
        match &f.shape {
            FreeShape::Ellipse {
                center,
                major,
                minor,
            } => {
                // It runs counter-clockwise.
                let (u, v) = (f.points[0], f.points[last / 8 + 1]);
                let ccw = (u[0] - center[0]) * (v[1] - center[1])
                    - (u[1] - center[1]) * (v[0] - center[0])
                    > 0.0;
                if !ccw {
                    std::mem::swap(&mut a, &mut b);
                }
                let c = point(*center, true, &mut out, &mut n);
                let m = point(*major, true, &mut out, &mut n);
                n += 1;
                out.push(
                    json!({"id": format!("c{n}"), "type": "elliptical_arc", "center": c, "major": m,
                                "minor_radius": minor, "start": a, "end": b}),
                );
            }
            FreeShape::Spline {
                control,
                weights,
                knots,
                degree,
            } => {
                let mut ids = vec![a];
                for p in &control[1..control.len() - 1] {
                    ids.push(point(*p, true, &mut out, &mut n));
                }
                ids.push(b);
                n += 1;
                let mut spline = json!({"id": format!("c{n}"), "type": "spline", "control": ids,
                                        "degree": degree, "knots": knots});
                if weights.iter().any(|w| (w - weights[0]).abs() > 1e-12) {
                    spline["weights"] = json!(weights);
                }
                out.push(spline);
            }
        }
    }
    (out, ids, points)
}

/// A file's 26.999999999912 is 27.
pub fn tidy(v: f64) -> f64 {
    let r = (v * 1e6).round() / 1e6;
    let c = (v * 1e3).round() / 1e3;
    let v = if (v - c).abs() < 2e-5 { c } else { r };
    if v == 0.0 { 0.0 } else { v }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rect(a: P2, b: P2) -> Profile {
        let (c, d) = ([b[0], a[1]], [a[0], b[1]]);
        Profile {
            curves: vec![
                Segment::line(a, c),
                Segment::line(c, b),
                Segment::line(b, d),
                Segment::line(d, a),
            ],
            free: Vec::new(),
            inside: vec![[0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])]],
        }
    }

    #[test]
    fn a_ring_is_kept_to_the_areas_a_lump_lies_in() {
        // Two areas apart.
        let mut ring = rect([0.0, 10.0], [4.0, 20.0]);
        let far = rect([8.0, 5.0], [12.0, 20.0]);
        ring.curves.extend(far.curves);
        ring.inside.extend(far.inside);
        let near = ring.part(&[[2.0, 12.0], [3.0, 30.0]]).unwrap();
        assert_eq!(near.curves.len(), 4);
        assert_eq!(near.inside.len(), 1);
        assert!(near.curves.iter().all(|c| c.a[0] <= 4.0 && c.b[0] <= 4.0));
        // In both, in none, and a ring of one area: the ring as it is.
        assert!(ring.part(&[[2.0, 12.0], [10.0, 6.0]]).is_none());
        assert!(ring.part(&[[6.0, 12.0]]).is_none());
        assert!(rect([0.0, 0.0], [1.0, 1.0]).part(&[[0.5, 0.5]]).is_none());
    }

    #[test]
    fn a_profile_without_another_keeps_its_own_corners() {
        // An L: a wide low part and a narrow high one on its right.
        let mut own = rect([0.0, 0.0], [10.0, 4.0]);
        let high = rect([6.0, 4.0], [10.0, 9.0]);
        own.curves.extend(high.curves);
        own.inside.extend(high.inside);
        // Taken: all left of x = 6 above y = 2, whose right side runs on
        // the high part's left side and on down into the low part.
        let left = own.without(&[rect([-1.0, 2.0], [6.0, 12.0])]).unwrap();
        let area: f64 = {
            let a = Arrangement::new(left.curves.clone());
            a.areas.iter().map(|x| x.area).sum()
        };
        assert!((area - (10.0 * 2.0 + 4.0 * 2.0 + 4.0 * 5.0)).abs() < 1e-9);
        // The line x = 6 from y = 2 to y = 9 is two: the corner the
        // profile had at (6, 4) is still one.
        let on_six: Vec<&Segment> = left
            .curves
            .iter()
            .filter(|c| (c.a[0] - 6.0).abs() < 1e-9 && (c.b[0] - 6.0).abs() < 1e-9)
            .collect();
        assert_eq!(on_six.len(), 2);
        assert!(
            on_six
                .iter()
                .all(|c| c.a == [6.0, 4.0] || c.b == [6.0, 4.0])
        );
        assert!(own.without(&[rect([-1.0, -1.0], [11.0, 10.0])]).is_none());
    }
}
