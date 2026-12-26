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

/// A spline of the kernel's own poles and knots, with points along it.
pub fn splined(control: Vec<P2>, weights: Vec<f64>, knots: Vec<f64>, degree: usize) -> Free<P2> {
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

impl Free<P2> {
    /// The curve with `count + 1` points along it in place of the few it
    /// is read with (a spline; an ellipse keeps its own).
    pub fn dense(&self, count: usize) -> Self {
        let Shape::Spline {
            control,
            weights,
            knots,
            degree,
        } = &self.shape
        else {
            return self.clone();
        };
        let (from, to) = (knots[*degree], knots[control.len()]);
        let mut points: Vec<P2> = (0..=count)
            .map(|k| {
                let t = from + (to - from) * k as f64 / count as f64;
                spline(control, weights, knots, *degree, t)
            })
            .collect();
        // Its ends as they were read: curves meet there.
        points[0] = self.points[0];
        points[count] = self.points[self.points.len() - 1];
        Self {
            shape: self.shape.clone(),
            points,
        }
    }
}

/// The corners of a closed outline of points: where it turns at one
/// point, and not along a bend (a leading edge turns as much, but over
/// several points that each turn alike on both sides).
pub fn corners(ring: &[P2]) -> Vec<usize> {
    let n = ring.len();
    if n < 4 {
        return Vec::new();
    }
    let turn = |i: usize| {
        let (a, b, c) = (ring[(i + n - 1) % n], ring[i], ring[(i + 1) % n]);
        let (u, v) = ([b[0] - a[0], b[1] - a[1]], [c[0] - b[0], c[1] - b[1]]);
        (u[0] * v[1] - u[1] * v[0])
            .atan2(u[0] * v[0] + u[1] * v[1])
            .abs()
    };
    let turns: Vec<f64> = (0..n).map(turn).collect();
    (0..n)
        .filter(|&i| {
            // The next point may be a corner too (a blunt trailing edge).
            let beside = turns[(i + n - 1) % n].min(turns[(i + 1) % n]);
            turns[i] > 0.35 && turns[i] > 4.0 * beside
        })
        .collect()
}

/// A closed outline in pieces that outlines of the same kind share: it
/// runs counter-clockwise, is parted at its corners (without corners at
/// the two ends of its chord) and begins with its longest piece. Each
/// piece has both its ends.
pub fn pieces(ring: &[P2]) -> Vec<Vec<P2>> {
    let mut ring: Vec<P2> = ring.to_vec();
    let size = length(&ring).max(1e-12);
    ring.dedup_by(|a, b| dist(*a, *b) < 1e-5 * size);
    if ring.len() > 1 && dist(ring[0], ring[ring.len() - 1]) < 1e-5 * size {
        ring.pop();
    }
    if ring_measure(&ring).0 < 0.0 {
        ring.reverse();
    }
    let n = ring.len();
    let mut at = corners(&ring);
    if at.len() < 2 {
        let (a, b) = chord(&ring);
        let nearest = |p: P2| {
            (0..n)
                .min_by(|&i, &j| dist(ring[i], p).total_cmp(&dist(ring[j], p)))
                .unwrap_or(0)
        };
        at = vec![nearest(a), nearest(b)];
        at.sort_unstable();
        at.dedup();
        if at.len() < 2 {
            return Vec::new();
        }
    }
    let mut out: Vec<Vec<P2>> = (0..at.len())
        .map(|k| {
            let (from, to) = (at[k], at[(k + 1) % at.len()]);
            let count = (to + n - from - 1) % n + 1;
            (0..=count).map(|j| ring[(from + j) % n]).collect()
        })
        .collect();
    let longest = (0..out.len())
        .max_by(|&i, &j| length(&out[i]).total_cmp(&length(&out[j])))
        .unwrap_or(0);
    out.rotate_left(longest);
    out
}

/// Whether the points of a piece lie on the line between its ends.
pub fn straight(piece: &[P2]) -> bool {
    let (a, b) = (piece[0], piece[piece.len() - 1]);
    let l = dist(a, b);
    l > 0.0
        && piece.iter().all(|p| {
            ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])).abs() / l < 1e-6 * l
        })
}

/// `count + 1` points along a piece, its ends among them, at equal steps
/// of its length: pieces of the same form, whatever their size and
/// place, get their points at the same places. (Steps by how much the
/// piece turns would put more points on a bend, but where it runs nearly
/// straight they slide along it from one outline to the next.)
pub fn resample(piece: &[P2], count: usize) -> Vec<P2> {
    let n = piece.len();
    let mut way = vec![0.0; n];
    for i in 1..n {
        way[i] = way[i - 1] + dist(piece[i - 1], piece[i]);
    }
    let whole = way[n - 1];
    let mut out = Vec::with_capacity(count + 1);
    let mut i = 0;
    for k in 0..=count {
        let w = whole * k as f64 / count as f64;
        while i + 2 < n && way[i + 1] < w {
            i += 1;
        }
        let (a, b) = (way[i], way[i + 1]);
        let f = if b > a {
            ((w - a) / (b - a)).clamp(0.0, 1.0)
        } else {
            0.0
        };
        out.push([
            piece[i][0] + (piece[i + 1][0] - piece[i][0]) * f,
            piece[i][1] + (piece[i + 1][1] - piece[i][1]) * f,
        ]);
    }
    out[0] = piece[0];
    out[count] = piece[n - 1];
    out
}

/// The cubic spline through points (four or more) at equal steps of its
/// parameter: the same knots for as many points, so that splines through
/// points that match are curves that match.
pub fn through_points(points: &[P2]) -> Option<Free<P2>> {
    let n = points.len();
    if n < 4 {
        return None;
    }
    const P: usize = 3;
    let at = |k: usize| k as f64 / (n - 1) as f64;
    let mut knots = vec![0.0; P + 1];
    for j in 1..n - P {
        knots.push((j..j + P).map(at).sum::<f64>() / P as f64);
    }
    knots.extend([1.0; P + 1]);
    // What each control point adds at each point.
    let mut rows: Vec<Vec<f64>> = (0..n)
        .map(|k| (0..n).map(|i| basis(i, P, &knots, at(k))).collect())
        .collect();
    let mut right: Vec<P2> = points.to_vec();
    for c in 0..n {
        let pivot = (c..n).max_by(|&a, &b| rows[a][c].abs().total_cmp(&rows[b][c].abs()))?;
        if rows[pivot][c].abs() < 1e-12 {
            return None;
        }
        rows.swap(c, pivot);
        right.swap(c, pivot);
        for r in 0..n {
            if r == c || rows[r][c] == 0.0 {
                continue;
            }
            let f = rows[r][c] / rows[c][c];
            let (head, tail) = if r < c {
                let (a, b) = rows.split_at_mut(c);
                (&mut a[r], &b[0])
            } else {
                let (a, b) = rows.split_at_mut(r);
                (&mut b[0], &a[c])
            };
            for (x, y) in head.iter_mut().zip(tail) {
                *x -= f * y;
            }
            right[r] = [right[r][0] - f * right[c][0], right[r][1] - f * right[c][1]];
        }
    }
    let mut control: Vec<P2> = (0..n)
        .map(|i| [right[i][0] / rows[i][i], right[i][1] / rows[i][i]])
        .collect();
    control[0] = points[0];
    control[n - 1] = points[n - 1];
    Some(Free {
        shape: Shape::Spline {
            weights: vec![1.0; n],
            control,
            knots,
            degree: P,
        },
        points: points.to_vec(),
    })
}

/// A B-spline's basis function (Cox and de Boor); the last one is 1 at
/// the end of the knots.
fn basis(i: usize, p: usize, knots: &[f64], t: f64) -> f64 {
    if p == 0 {
        let last = knots.len() - 1;
        let end = t >= knots[last] && knots[i] < knots[i + 1] && knots[i + 1] >= knots[last];
        return if (knots[i] <= t && t < knots[i + 1]) || end {
            1.0
        } else {
            0.0
        };
    }
    let mut v = 0.0;
    let d = knots[i + p] - knots[i];
    if d > 0.0 {
        v += (t - knots[i]) / d * basis(i, p - 1, knots, t);
    }
    let d = knots[i + p + 1] - knots[i + 1];
    if d > 0.0 {
        v += (knots[i + p + 1] - t) / d * basis(i + 1, p - 1, knots, t);
    }
    v
}

/// The closed outlines the curves of a section make, each as points in
/// order: the pieces are joined where their ends meet within `join`.
/// Pieces that close nothing are left out.
pub fn loops(curves: &[Segment], free: &[Free<P2>], join: f64) -> Vec<Vec<P2>> {
    let mut pieces: Vec<Vec<P2>> = Vec::new();
    for c in curves {
        let n = match c.curve {
            crate::arrangement::Curve::Line => 1,
            crate::arrangement::Curve::Arc { .. } => 32,
        };
        pieces.push((0..=n).map(|k| c.at(k as f64 / n as f64)).collect());
    }
    pieces.extend(free.iter().map(|f| f.points.clone()));
    pieces.retain(|p| p.len() >= 2);
    let mut out = Vec::new();
    while let Some(mut ring) = pieces.pop() {
        loop {
            let (first, last) = (ring[0], ring[ring.len() - 1]);
            if ring.len() > 2 && dist(first, last) < join {
                ring.pop();
                out.push(ring);
                break;
            }
            let next = pieces
                .iter()
                .position(|p| dist(p[0], last) < join || dist(p[p.len() - 1], last) < join);
            let Some(next) = next else { break };
            let mut piece = pieces.swap_remove(next);
            if dist(piece[0], last) >= join {
                piece.reverse();
            }
            ring.extend(piece.into_iter().skip(1));
        }
    }
    out
}

/// The area a closed outline encloses (positive counter-clockwise) and its
/// centre of area.
pub fn ring_measure(ring: &[P2]) -> (f64, P2) {
    let n = ring.len();
    let (mut a, mut cx, mut cy) = (0.0, 0.0, 0.0);
    for i in 0..n {
        let (p, q) = (ring[i], ring[(i + 1) % n]);
        let w = p[0] * q[1] - q[0] * p[1];
        a += w;
        cx += (p[0] + q[0]) * w;
        cy += (p[1] + q[1]) * w;
    }
    if a.abs() < 1e-12 {
        return (0.0, ring.first().copied().unwrap_or([0.0, 0.0]));
    }
    (0.5 * a, [cx / (3.0 * a), cy / (3.0 * a)])
}

/// A point well inside a closed outline: the middle of the widest
/// crossing of a few levels. A bent vane's centre of area can lie beside
/// it.
pub fn inside_point(ring: &[P2]) -> P2 {
    let lo = ring.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
    let hi = ring.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
    let mut best = (0.0, ring[0]);
    for k in 1..32 {
        let y = lo + (hi - lo) * (k as f64 + 0.137) / 32.3;
        let mut xs = Vec::new();
        for i in 0..ring.len() {
            let (a, b) = (ring[i], ring[(i + 1) % ring.len()]);
            if (a[1] > y) != (b[1] > y) {
                xs.push((b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]);
            }
        }
        xs.sort_by(f64::total_cmp);
        for w in xs.as_chunks::<2>().0 {
            let room = (w[1] - w[0]).min(4.0 * (y - lo).min(hi - y));
            if room > best.0 {
                best = (room, [(w[0] + w[1]) / 2.0, y]);
            }
        }
    }
    best.1
}

/// The two points of an outline farthest apart: a vane section's chord.
pub fn chord(ring: &[P2]) -> (P2, P2) {
    let mut best = (0.0, ring[0], ring[0]);
    for (i, a) in ring.iter().enumerate() {
        for b in &ring[i + 1..] {
            let d = dist(*a, *b);
            if d > best.0 {
                best = (d, *a, *b);
            }
        }
    }
    // A blunt end has two corners as far away: the chord ends between
    // them.
    let (d, mut a, mut b) = best;
    let other = |from: P2, end: P2| {
        ring.iter()
            .filter(|p| dist(from, **p) > (1.0 - 1e-6) * d && dist(end, **p) > 1e-3 * d)
            .max_by(|p, q| dist(end, **p).total_cmp(&dist(end, **q)))
            .map(|p| [0.5 * (p[0] + end[0]), 0.5 * (p[1] + end[1])])
    };
    let (a2, b2) = (other(b, a), other(a, b));
    if let Some(p) = b2 {
        b = p;
    } else if let Some(p) = a2 {
        a = p;
    }
    (a, b)
}

/// The angle of a chord from the first coordinate's direction, in
/// (-90°, 90°]: a chord has no front.
pub fn chord_angle(chord: (P2, P2)) -> f64 {
    use std::f64::consts::{FRAC_PI_2, PI};
    let a = (chord.1[1] - chord.0[1]).atan2(chord.1[0] - chord.0[0]);
    let a = (a + FRAC_PI_2).rem_euclid(PI) - FRAC_PI_2;
    if a <= -FRAC_PI_2 + 1e-12 {
        FRAC_PI_2
    } else {
        a
    }
}

/// How wide an outline is across its chord: a vane section's thickness.
pub fn thickness(ring: &[P2], chord: (P2, P2)) -> f64 {
    let l = dist(chord.0, chord.1);
    if l <= 0.0 {
        return 0.0;
    }
    let n = [
        -(chord.1[1] - chord.0[1]) / l,
        (chord.1[0] - chord.0[0]) / l,
    ];
    let (lo, hi) = ring
        .iter()
        .map(|p| (p[0] - chord.0[0]) * n[0] + (p[1] - chord.0[1]) * n[1])
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
            (l.min(t), h.max(t))
        });
    hi - lo
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_outline_is_parted_at_its_corners_and_not_at_its_bend() {
        // Half a circle of radius 1 closed by its diameter: two corners,
        // although the bend turns as much.
        let mut ring: Vec<P2> = (0..=64)
            .map(|k| {
                let a = std::f64::consts::PI * k as f64 / 64.0;
                [a.cos(), a.sin()]
            })
            .collect();
        assert_eq!(corners(&ring), vec![0, 64]);
        // The other way round and begun elsewhere: the same pieces.
        ring.reverse();
        ring.rotate_left(20);
        let parts = pieces(&ring);
        assert_eq!(parts.len(), 2);
        assert!(!straight(&parts[0]) && straight(&parts[1]));
        assert_eq!(parts[0].len(), 65);
        assert!(dist(parts[0][0], [1.0, 0.0]) < 1e-12);
        assert!(dist(parts[1][0], [-1.0, 0.0]) < 1e-12);
    }

    #[test]
    fn pieces_of_one_form_get_their_points_at_the_same_places() {
        let arc = |r: f64, n: usize| -> Vec<P2> {
            (0..=n)
                .map(|k| {
                    let a = 2.0 * k as f64 / n as f64;
                    [r * a.cos(), r * a.sin()]
                })
                .collect()
        };
        // The same arc twice as large and sampled otherwise.
        let (a, b) = (resample(&arc(1.0, 200), 16), resample(&arc(2.0, 331), 16));
        for (p, q) in a.iter().zip(&b) {
            assert!(dist([2.0 * p[0], 2.0 * p[1]], *q) < 1e-3);
        }
        assert_eq!(a.len(), 17);
    }

    #[test]
    fn the_spline_through_points_goes_through_them() {
        let points: Vec<P2> = (0..=12)
            .map(|k| {
                let a = 0.2 * k as f64;
                [3.0 * a.cos(), 2.0 * a.sin()]
            })
            .collect();
        let f = through_points(&points).unwrap();
        let Shape::Spline {
            control,
            weights,
            knots,
            degree,
        } = &f.shape
        else {
            panic!("no spline");
        };
        for (k, p) in points.iter().enumerate() {
            let q = spline(control, weights, knots, *degree, k as f64 / 12.0);
            assert!(dist(*p, q) < 1e-9, "{k}: {p:?} {q:?}");
        }
        // Between them it stays on the ellipse within the step's fourth power.
        let q = spline(control, weights, knots, *degree, 0.5 / 12.0 + 0.5);
        assert!(((q[0] / 3.0).powi(2) + (q[1] / 2.0).powi(2) - 1.0).abs() < 1e-3);
        assert!(through_points(&points[..3]).is_none());
    }

    use serde_json::json;
    use std::f64::consts::{FRAC_PI_2, PI};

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

    #[test]
    fn section_pieces_join_into_one_outline() {
        // A rounded slot given as two lines and two arcs in any order and
        // direction.
        let pieces = vec![
            Segment::line([5.0, 1.0], [-5.0, 1.0]),
            Segment::arc([5.0, 0.0], 1.0, -FRAC_PI_2, FRAC_PI_2),
            Segment::line([-5.0, -1.0], [5.0, -1.0]),
            Segment::arc([-5.0, 0.0], 1.0, FRAC_PI_2, 3.0 * FRAC_PI_2),
        ];
        let rings = loops(&pieces, &[], 1e-6);
        assert_eq!(rings.len(), 1);
        let (area, center) = ring_measure(&rings[0]);
        assert!((area.abs() - (20.0 + PI)).abs() < 0.01, "{area}");
        assert!(center[0].abs() < 1e-9 && center[1].abs() < 1e-9);
        let c = chord(&rings[0]);
        assert!((dist(c.0, c.1) - 12.0).abs() < 1e-9);
        assert!(chord_angle(c).abs() < 1e-9);
        assert!((thickness(&rings[0], c) - 2.0).abs() < 1e-9);
        // An open piece closes nothing.
        assert!(loops(&pieces[..3], &[], 1e-6).is_empty());
    }

    #[test]
    fn a_point_inside_a_bent_outline() {
        // An L: its centre of area is inside, a crescent's is not; the
        // point found is inside either.
        let l = [
            [0.0, 0.0],
            [10.0, 0.0],
            [10.0, 1.0],
            [1.0, 1.0],
            [1.0, 10.0],
            [0.0, 10.0],
        ];
        let p = inside_point(&l);
        assert!(crate::arrangement::contains(&l, p), "{p:?}");
        let (_, c) = ring_measure(&l);
        assert!(!crate::arrangement::contains(&l, c));
    }

    #[test]
    fn a_chord_has_no_front() {
        let a = chord_angle(([0.0, 0.0], [1.0, 1.0]));
        let b = chord_angle(([1.0, 1.0], [0.0, 0.0]));
        assert!((a - b).abs() < 1e-12 && (a - PI / 4.0).abs() < 1e-12);
    }
}
