// SPDX-License-Identifier: MIT
//! Free curves (ellipses, splines) of a sketch as points, and points as a
//! chain of lines and arcs.

use serde_json::Value;

use crate::arrangement::{P2, Segment, dist};

/// How far a chain of arcs may be from the curve it stands for, mm.
pub const CHAIN: f64 = 2e-5;

fn p2(v: &Value) -> Option<P2> {
    Some([v[0].as_f64()?, v[1].as_f64()?])
}

/// A free curve in coordinates `P` (of a plane, or of the model).
#[derive(Debug, Clone, PartialEq)]
pub enum Shape<P> {
    /// `major`: the end of the major axis.
    Ellipse { center: P, major: P, minor: f64 },
    Spline {
        control: Vec<P>,
        weights: Vec<f64>,
        knots: Vec<f64>,
        degree: usize,
    },
}

#[derive(Debug, Clone, PartialEq)]
pub struct Free<P> {
    pub shape: Shape<P>,
    /// Points along it, its ends the first and the last.
    pub points: Vec<P>,
}

impl<P: Copy> Free<P> {
    pub fn map<Q>(&self, f: &dyn Fn(P) -> Q) -> Free<Q> {
        Free {
            shape: match &self.shape {
                Shape::Ellipse {
                    center,
                    major,
                    minor,
                } => Shape::Ellipse {
                    center: f(*center),
                    major: f(*major),
                    minor: *minor,
                },
                Shape::Spline {
                    control,
                    weights,
                    knots,
                    degree,
                } => Shape::Spline {
                    control: control.iter().map(|p| f(*p)).collect(),
                    weights: weights.clone(),
                    knots: knots.clone(),
                    degree: *degree,
                },
            },
            points: self.points.iter().map(|p| f(*p)).collect(),
        }
    }
}

const POINTS: usize = 128;

/// An entity of the `sketch` query as a free curve.
pub fn free(entity: &Value) -> Option<Free<P2>> {
    let g = &entity["geometry"];
    match entity["type"].as_str()? {
        "elliptical_arc" | "ellipse" => {
            let center = p2(&g["center"])?;
            let (a, minor) = (g["major_radius"].as_f64()?, g["minor_radius"].as_f64()?);
            let turn = g["rotation"].as_f64().unwrap_or(0.0);
            let from = g["start_angle"].as_f64().unwrap_or(0.0);
            let mut to = g["end_angle"]
                .as_f64()
                .unwrap_or(from + std::f64::consts::TAU);
            if to <= from {
                to += std::f64::consts::TAU;
            }
            let at = |t: f64| {
                let (x, y) = (a * t.cos(), minor * t.sin());
                [
                    center[0] + x * turn.cos() - y * turn.sin(),
                    center[1] + x * turn.sin() + y * turn.cos(),
                ]
            };
            Some(Free {
                shape: Shape::Ellipse {
                    center,
                    major: at(0.0),
                    minor,
                },
                points: (0..=POINTS)
                    .map(|k| at(from + (to - from) * k as f64 / POINTS as f64))
                    .collect(),
            })
        }
        "spline" => {
            let control: Vec<P2> = g["control"].as_array()?.iter().filter_map(p2).collect();
            let list = |v: &Value| -> Vec<f64> {
                v.as_array()
                    .map(|l| l.iter().filter_map(Value::as_f64).collect())
                    .unwrap_or_default()
            };
            let (knots, mut weights) = (list(&g["knots"]), list(&g["weights"]));
            let degree = g["degree"].as_u64()? as usize;
            if weights.is_empty() {
                weights = vec![1.0; control.len()];
            }
            if knots.len() != control.len() + degree + 1 || weights.len() != control.len() {
                return None;
            }
            Some(splined(control, weights, knots, degree))
        }
        _ => None,
    }
}

fn splined(control: Vec<P2>, weights: Vec<f64>, knots: Vec<f64>, degree: usize) -> Free<P2> {
    let (from, to) = (knots[degree], knots[control.len()]);
    let points = (0..=POINTS)
        .map(|k| {
            spline(
                &control,
                &weights,
                &knots,
                degree,
                from + (to - from) * k as f64 / POINTS as f64,
            )
        })
        .collect();
    Free {
        shape: Shape::Spline {
            control,
            weights,
            knots,
            degree,
        },
        points,
    }
}

impl Free<P2> {
    /// How far along its points `p` lies, and how far from them.
    fn place(&self, p: P2) -> (f64, f64) {
        let mut best = (0.0, f64::INFINITY);
        for (k, w) in self.points.windows(2).enumerate() {
            let s = Segment::line(w[0], w[1]);
            let t = s.parameter(p).clamp(0.0, 1.0);
            let d = dist(s.at(t), p);
            if d < best.1 {
                best = (k as f64 + t, d);
            }
        }
        best
    }

    /// The part between two places along it.
    fn part(&self, from: f64, to: f64) -> Option<Self> {
        let last = self.points.len() as f64 - 1.0;
        if from < 1e-3 && to > last - 1e-3 {
            return Some(self.clone());
        }
        match &self.shape {
            Shape::Ellipse { .. } => {
                let at = |t: f64| {
                    let k = (t.floor() as usize).min(self.points.len() - 2);
                    Segment::line(self.points[k], self.points[k + 1]).at(t - k as f64)
                };
                let mut points = vec![at(from)];
                points.extend((from.ceil() as usize..=to.floor() as usize).map(|k| self.points[k]));
                points.push(at(to));
                Some(Free {
                    shape: self.shape.clone(),
                    points,
                })
            }
            Shape::Spline {
                control,
                weights,
                knots,
                degree,
            } => {
                let (k0, k1) = (knots[*degree], knots[control.len()]);
                let t = |x: f64| k0 + (k1 - k0) * x / last;
                let (c, w, k) = cut(control, weights, knots, *degree, t(from), t(to))?;
                Some(splined(c, w, k, *degree))
            }
        }
    }
}

/// The spline between two parameters, by inserting knots there.
#[allow(clippy::type_complexity)]
fn cut(
    control: &[P2],
    weights: &[f64],
    knots: &[f64],
    degree: usize,
    from: f64,
    to: f64,
) -> Option<(Vec<P2>, Vec<f64>, Vec<f64>)> {
    let mut c: Vec<[f64; 3]> = control
        .iter()
        .zip(weights)
        .map(|(p, w)| [p[0] * w, p[1] * w, *w])
        .collect();
    let mut k = knots.to_vec();
    for t in [from, to] {
        while k.iter().filter(|x| **x == t).count() < degree {
            let span = (degree..c.len())
                .rev()
                .find(|&i| k[i] <= t && t < k[i + 1])?;
            let mut next = Vec::with_capacity(c.len() + 1);
            for i in 0..=c.len() {
                next.push(if i + degree <= span {
                    c[i]
                } else if i > span {
                    c[i - 1]
                } else {
                    let a = (t - k[i]) / (k[i + degree] - k[i]);
                    std::array::from_fn(|j| (1.0 - a) * c[i - 1][j] + a * c[i][j])
                });
            }
            c = next;
            k.insert(span + 1, t);
        }
    }
    let first = k.iter().rposition(|x| *x <= from)?;
    let end = k.iter().position(|x| *x >= to)?;
    let c = &c[first - degree..end];
    let mut out = vec![from; degree + 1];
    out.extend(&k[first + 1..end]);
    out.extend(vec![to; degree + 1]);
    (out.len() == c.len() + degree + 1).then(|| {
        (
            c.iter().map(|p| [p[0] / p[2], p[1] / p[2]]).collect(),
            c.iter().map(|p| p[2]).collect(),
            out,
        )
    })
}

/// Takes the pieces of chains that stand for free curves out of `curves`
/// and gives the curves themselves, cut where the pieces end.
pub fn exact(curves: &mut Vec<Segment>, known: &[Free<P2>]) -> Vec<Free<P2>> {
    let mut out = Vec::new();
    for f in known {
        let mut on: Vec<(f64, f64, usize)> = Vec::new();
        for (i, s) in curves.iter().enumerate() {
            let places = [s.a, s.at(0.5), s.b].map(|p| f.place(p));
            if places.iter().all(|p| p.1 < 10.0 * CHAIN) {
                let (a, b) = (places[0].0, places[2].0);
                on.push((a.min(b), a.max(b), i));
            }
        }
        on.sort_by(|a, b| a.0.total_cmp(&b.0));
        let mut runs: Vec<(f64, f64, Vec<usize>)> = Vec::new();
        for (a, b, i) in on {
            match runs.last_mut() {
                Some(r) if (a - r.1).abs() < 0.05 => {
                    r.1 = b;
                    r.2.push(i);
                }
                _ => runs.push((a, b, vec![i])),
            }
        }
        let mut gone = Vec::new();
        for (a, b, pieces) in runs {
            if let Some(mut part) = f.part(a, b) {
                // Its ends are the corners the other curves have.
                let corner = |p: P2| {
                    pieces
                        .iter()
                        .flat_map(|&i| [curves[i].a, curves[i].b])
                        .min_by(|x, y| dist(*x, p).total_cmp(&dist(*y, p)))
                };
                let n = part.points.len() - 1;
                if let (Some(p), Some(q)) = (corner(part.points[0]), corner(part.points[n])) {
                    (part.points[0], part.points[n]) = (p, q);
                }
                out.push(part);
                gone.extend(pieces);
            }
        }
        gone.sort_unstable();
        for i in gone.into_iter().rev() {
            curves.remove(i);
        }
    }
    out
}

/// De Boor's algorithm.
fn spline(control: &[P2], weights: &[f64], knots: &[f64], degree: usize, t: f64) -> P2 {
    let last = control.len() - 1;
    let span = (degree..=last)
        .rev()
        .find(|&i| knots[i] <= t && knots[i] < knots[i + 1])
        .unwrap_or(degree);
    let mut d: Vec<[f64; 3]> = (0..=degree)
        .map(|j| {
            let i = j + span - degree;
            [
                control[i][0] * weights[i],
                control[i][1] * weights[i],
                weights[i],
            ]
        })
        .collect();
    for r in 1..=degree {
        for j in (r..=degree).rev() {
            let (lo, hi) = (knots[j + span - degree], knots[j + 1 + span - r]);
            let a = if hi > lo { (t - lo) / (hi - lo) } else { 0.0 };
            let before = d[j - 1];
            for (x, y) in d[j].iter_mut().zip(before) {
                *x = (1.0 - a) * y + a * *x;
            }
        }
    }
    [d[degree][0] / d[degree][2], d[degree][1] / d[degree][2]]
}

pub fn length(points: &[P2]) -> f64 {
    points.windows(2).map(|w| dist(w[0], w[1])).sum()
}

fn through(a: P2, b: P2, c: P2) -> Option<(P2, f64)> {
    let (x1, y1, x2, y2) = (b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]);
    let d = 2.0 * (x1 * y2 - y1 * x2);
    if d.abs() < 1e-12 {
        return None;
    }
    let (s1, s2) = (x1 * x1 + y1 * y1, x2 * x2 + y2 * y2);
    let u = [(y2 * s1 - y1 * s2) / d, (x1 * s2 - x2 * s1) / d];
    let r = u[0].hypot(u[1]);
    (r < 1e5).then_some(([a[0] + u[0], a[1] + u[1]], r))
}

/// The points as few lines and arcs, each within `tolerance` of them.
pub fn chain(points: &[P2], tolerance: f64) -> Vec<Segment> {
    let mut out = Vec::new();
    let mut i = 0;
    let fit = |i: usize, j: usize| -> Option<Segment> {
        let (a, b) = (points[i], points[j]);
        let straight = Segment::line(a, b);
        if (i..=j).all(|k| straight.distance(points[k]) < tolerance) {
            return Some(straight);
        }
        let (c, r) = through(a, points[(i + j) / 2], b)?;
        if !(i..=j).all(|k| (dist(points[k], c) - r).abs() < tolerance) {
            return None;
        }
        let angle = |p: P2| (p[1] - c[1]).atan2(p[0] - c[0]);
        let m = points[(i + j) / 2];
        let left = (b[0] - a[0]) * (m[1] - a[1]) - (b[1] - a[1]) * (m[0] - a[0]) < 0.0;
        // Counter-clockwise from the start where the middle is on the right.
        let (from, to) = if left { (a, b) } else { (b, a) };
        let mut s = Segment::arc(c, r, angle(from), angle(to));
        (s.a, s.b) = (from, to);
        Some(s)
    };
    while i + 1 < points.len() {
        let mut j = i + 1;
        let mut best = Segment::line(points[i], points[j]);
        for k in i + 2..points.len() {
            match fit(i, k) {
                Some(s) => (j, best) = (k, s),
                None => break,
            }
        }
        out.push(best);
        i = j;
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn a_quarter_ellipse_is_a_few_arcs() {
        let e = json!({"type": "elliptical_arc", "geometry": {"center": [8.5, 6.5], "major_radius": 5.0,
            "minor_radius": 1.0, "rotation": 0.0, "start_angle": std::f64::consts::PI,
            "end_angle": 1.5 * std::f64::consts::PI}});
        let f = free(&e).unwrap();
        let p = f.points.clone();
        assert!(dist(p[0], [3.5, 6.5]) < 1e-9 && dist(p[128], [8.5, 5.5]) < 1e-9);
        let c = chain(&p, CHAIN);
        assert!(c.len() < 64, "{}", c.len());
        for q in &p {
            assert!(c.iter().map(|s| s.distance(*q)).fold(1.0, f64::min) < CHAIN);
        }
        let mut all = c.clone();
        all.push(Segment::line([0.0, 0.0], [3.5, 0.0]));
        let whole = exact(&mut all, std::slice::from_ref(&f));
        assert_eq!((all.len(), whole.len()), (1, 1));
        assert_eq!(whole[0].shape, f.shape);
    }

    #[test]
    fn a_spline_goes_through_its_ends() {
        let e = json!({"type": "spline", "geometry": {"control": [[0, 0], [1, 2], [3, 2], [4, 0]], "degree": 3,
            "knots": [0, 0, 0, 0, 1, 1, 1, 1], "weights": []}});
        let f = free(&e).unwrap();
        let p = f.points.clone();
        assert!(dist(p[0], [0.0, 0.0]) < 1e-9 && dist(p[128], [4.0, 0.0]) < 1e-9);
        assert!(dist(p[64], [2.0, 1.5]) < 1e-9);
        let part = f.part(32.0, 96.0).unwrap();
        assert!(dist(part.points[0], p[32]) < 1e-9 && dist(part.points[128], p[96]) < 1e-9);
        assert!(dist(part.points[64], p[64]) < 1e-9);
    }
}
