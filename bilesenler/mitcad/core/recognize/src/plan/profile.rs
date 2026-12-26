// SPDX-License-Identifier: MIT
//! Sketch planes and profiles: the curves of a sketch and a point in each
//! area it takes, and the entities MitCad makes of them.

use serde_json::{Value, json};

use crate::arrangement::{Arrangement, P2, Segment, dist};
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
