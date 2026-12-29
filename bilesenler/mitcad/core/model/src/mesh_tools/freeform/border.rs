// SPDX-License-Identifier: MIT
//! The border a free-form surface is trimmed to: the region's outer border
//! as smooth curves on the surface, whole between its corners, closed
//! where it has none.

use mitcad_vec3::{add_scaled, norm, sub};

use super::super::{Point, solve};
use super::band::Lower;
use super::map::{Outline, Sheet, crosses_itself, turn};
use super::net::{Net, basis};
use super::{Border, Miss, rounded};
use crate::boundary::{BoundaryBody, BoundaryCurve, BoundaryEdge, BoundaryFace};
use crate::sketch::bspline::{DEGREE, knot_vector};

type Flat = [f64; 2];

/// A cubic curve in the parameters over [0, 1]: from corner to corner, or
/// closed (uniform, its poles going round).
struct Curve {
    closed: bool,
    knots: Vec<f64>,
    poles: Vec<Flat>,
}

impl Curve {
    fn functions(closed: bool, knots: &[f64], count: usize, t: f64) -> [(usize, f64); 4] {
        if closed {
            let x = t.rem_euclid(1.0) * count as f64;
            let i = (x as usize).min(count - 1);
            let f = x - i as f64;
            let g = 1.0 - f;
            let values = [
                g * g * g / 6.0,
                (3.0 * f * f * f - 6.0 * f * f + 4.0) / 6.0,
                (3.0 * g * g * g - 6.0 * g * g + 4.0) / 6.0,
                f * f * f / 6.0,
            ];
            std::array::from_fn(|k| ((i + k) % count, values[k]))
        } else {
            let (first, values) = basis(knots, count, t);
            std::array::from_fn(|k| (first + k, values[0][k]))
        }
    }

    fn at(&self, t: f64) -> Flat {
        let mut out = [0.0; 2];
        for (i, w) in Self::functions(self.closed, &self.knots, self.poles.len(), t) {
            out[0] += w * self.poles[i][0];
            out[1] += w * self.poles[i][1];
        }
        out
    }

    /// Fitted to the points at `at`, by least squares with a little
    /// smoothing; an open one from the first to the last.
    fn fit(points: &[Flat], at: &[f64], count: usize, closed: bool) -> Option<Self> {
        let knots = if closed {
            Vec::new()
        } else {
            knot_vector(count)
        };
        let mut a = vec![0.0; count * count];
        let mut b = [vec![0.0; count], vec![0.0; count]];
        for (p, t) in points.iter().zip(at) {
            let terms = Self::functions(closed, &knots, count, *t);
            for (i, w) in terms {
                for (j, x) in terms {
                    a[i * count + j] += w * x;
                }
                b[0][i] += w * p[0];
                b[1][i] += w * p[1];
            }
        }
        let weight = 1e-4 * points.len() as f64 / count as f64;
        for i in 0..if closed { count } else { count - 2 } {
            let of = [i, (i + 1) % count, (i + 2) % count];
            let w = [1.0, -2.0, 1.0];
            for x in 0..3 {
                for y in 0..3 {
                    a[of[x] * count + of[y]] += weight * w[x] * w[y];
                }
            }
        }
        if !closed {
            for (row, p) in [(0, points[0]), (count - 1, points[points.len() - 1])] {
                a[row * count..(row + 1) * count].fill(0.0);
                a[row * count + row] = 1.0;
                b[0][row] = p[0];
                b[1][row] = p[1];
            }
        }
        let [bx, by] = b;
        let (x, y) = (solve(a.clone(), bx)?, solve(a, by)?);
        Some(Self {
            closed,
            knots,
            poles: x.into_iter().zip(y).map(|(x, y)| [x, y]).collect(),
        })
    }
}

/// How one length in the parameters is measured on the surface at a point:
/// the dot products of its derivatives.
struct Metric([f64; 3]);

impl Metric {
    fn at(net: &Net, uv: Flat, size: Flat) -> Self {
        let [_, du, dv] = net.at(uv);
        let (du, dv) = (du.map(|v| v / size[0]), dv.map(|v| v / size[1]));
        let dot = mitcad_vec3::dot;
        Self([dot(du, du), dot(du, dv), dot(dv, dv)])
    }

    fn dot(&self, a: Flat, b: Flat) -> f64 {
        let [e, f, g] = self.0;
        e * a[0] * b[0] + f * (a[0] * b[1] + a[1] * b[0]) + g * a[1] * b[1]
    }
}

/// The curve through a stretch of the border, within `tolerance` where a
/// smooth curve can be; and how far the points lie from it, each `off` the
/// surface itself already.
fn smooth(
    points: &[Flat],
    metrics: &[Metric],
    off: &[f64],
    closed: bool,
    tolerance: f64,
) -> Option<(Curve, f64, Miss)> {
    let mut start = vec![0.0];
    let n = points.len();
    for i in 1..n + usize::from(closed) {
        let (p, q) = (points[i - 1], points[i % n]);
        start.push(start[i - 1] + (q[0] - p[0]).hypot(q[1] - p[1]));
    }
    let total = start[start.len() - 1];
    let start: Vec<f64> = start.iter().take(n).map(|s| s / total).collect();
    let mut best: Option<(Curve, f64, f64, Miss)> = None;
    for count in [4, 6, 8, 11, 16, 22, 32, 45, 64, 90, 128] {
        if count > 4 && 2 * count > n {
            break;
        }
        let count = if closed { count.max(6) } else { count };
        let mut at = start.clone();
        let mut fitted = None;
        let mut signed = vec![0.0; n];
        for _ in 0..4 {
            let curve = Curve::fit(points, &at, count, closed)?;
            let samples = 24 * count;
            let line: Vec<Flat> = (0..=samples)
                .map(|i| curve.at(i as f64 / samples as f64))
                .collect();
            let mut largest: f64 = off.iter().copied().fold(0.0, f64::max);
            let mut within = true;
            for (k, p) in points.iter().enumerate() {
                // The nearest side of the sampled curve, near where the
                // point was.
                let middle = (at[k] * samples as f64) as i64;
                let mut near = (f64::INFINITY, at[k], 0.0);
                let reach = (samples / 6).max(24) as i64;
                for i in middle - reach..=middle + reach {
                    let i = if closed {
                        i.rem_euclid(samples as i64)
                    } else if (0..samples as i64).contains(&i) {
                        i
                    } else {
                        continue;
                    } as usize;
                    let (a, b) = (line[i], line[i + 1]);
                    let (d, r) = ([b[0] - a[0], b[1] - a[1]], [p[0] - a[0], p[1] - a[1]]);
                    let m = &metrics[k];
                    let s = (m.dot(d, r) / m.dot(d, d).max(1e-300)).clamp(0.0, 1.0);
                    let e = [r[0] - s * d[0], r[1] - s * d[1]];
                    let far = m.dot(e, e).max(0.0).sqrt();
                    if far < near.0 {
                        near = (far, (i as f64 + s) / samples as f64, turn(d, r));
                    }
                }
                if closed || (k > 0 && k + 1 < n) {
                    at[k] = near.1;
                    signed[k] = near.0.copysign(near.2);
                    largest = largest.max(near.0.hypot(off[k]));
                    // What the surface leaves of the tolerance.
                    let left = (tolerance.powi(2) - off[k].powi(2)).max(0.0).sqrt();
                    // Where that is nothing, more control points do not help.
                    let least = if off[k] < tolerance { 0.0 } else { 0.3 };
                    within &= near.0 <= left.max(least * tolerance);
                }
            }
            fitted = Some((curve, largest, within));
        }
        let (curve, largest, within) = fitted?;
        let sum: f64 = signed.iter().map(|d| d * d).sum();
        let rms = (sum / (n as f64 - count as f64).max(1.0)).sqrt();
        let both: f64 = signed.windows(2).map(|w| w[0] * w[1]).sum();
        let rough = both < 0.25 * sum
            && best
                .as_ref()
                .is_some_and(|(_, _, before, _)| rms > 0.85 * before);
        if best
            .as_ref()
            .is_none_or(|(_, before, ..)| largest <= *before)
        {
            let farthest = off.iter().copied().fold(0.0, f64::max);
            let miss = if farthest.powi(2) > 0.5 * largest.powi(2) {
                Miss::Surface
            } else if both < 0.25 * sum {
                Miss::Jagged
            } else {
                Miss::Curve
            };
            best = Some((curve, largest, rms, miss));
        }
        if within || rough {
            break;
        }
    }
    best.map(|(curve, largest, _, miss)| (curve, largest, miss))
}

/// The corners of the border: where its direction turns sharply. First the
/// clean ones, whatever the border's length: a sharp turn between stretches
/// that do not turn back, as a tooth does. Then those of a rough border,
/// its direction taken over a stretch longer than its teeth.
fn corners(points: &[Flat]) -> Vec<usize> {
    let n = points.len();
    let mut along = vec![0.0; n + 1];
    for i in 0..n {
        let (p, q) = (points[i], points[(i + 1) % n]);
        along[i + 1] = along[i] + (q[0] - p[0]).hypot(q[1] - p[1]);
    }
    let total = along[n];
    let reach = (5.0 * total / n as f64).max(0.02 * total).min(total / 10.0);
    // The place a stretch along the border from vertex i.
    let place = |i: usize, by: f64| -> Flat {
        let s = (along[i] + by).rem_euclid(total);
        let k = along.partition_point(|a| *a <= s).clamp(1, n) - 1;
        let f = (s - along[k]) / (along[k + 1] - along[k]).max(1e-300);
        let (p, q) = (points[k], points[(k + 1) % n]);
        [p[0] + f * (q[0] - p[0]), p[1] + f * (q[1] - p[1])]
    };
    // How far the direction turns at each vertex, over a stretch either way.
    let turning = |reach: f64| -> Vec<f64> {
        (0..n)
            .map(|i| {
                let (p, a, b) = (points[i], place(i, -reach), place(i, reach));
                let (d, e) = ([p[0] - a[0], p[1] - a[1]], [b[0] - p[0], b[1] - p[1]]);
                turn(d, e).atan2(d[0] * e[0] + d[1] * e[1])
            })
            .collect()
    };
    let apart = |i: usize, j: usize| {
        let d = (along[i] - along[j]).abs();
        d.min(total - d)
    };
    let sharp = 45f64.to_radians();
    // From one vertex to the next a blunt corner stands out as well: the
    // obtuse ones of a leaning strip.
    let mut least_turn = 12f64.to_radians();
    let mut out: Vec<usize> = Vec::new();
    let mut short = 0.8 * total / n as f64;
    while short < reach {
        let turns = turning(short);
        // Whether a stretch from corner i goes on without turning back, up
        // to the next corner that turns the same way.
        let clean = |i: usize, step: usize| -> bool {
            let sense = turns[i].signum();
            let mut least = turns[i].abs();
            let mut j = i;
            for _ in 1..n {
                j = (j + step) % n;
                if apart(i, j) > reach {
                    break;
                }
                let t = sense * turns[j];
                if t < -0.25 * turns[i].abs() {
                    return false;
                }
                if t >= 0.5 * turns[i].abs() && apart(i, j) > short {
                    // The next corner; a round border turns all along.
                    return least < 0.25 * turns[i].abs() || turns[i].abs() > 1.3 * sharp;
                }
                least = least.min(t.abs());
            }
            least < 0.25 * turns[i].abs()
        };
        for i in 0..n {
            let size = turns[i].abs();
            // The sharpest within reach, the first of equals.
            let leads = |step: usize| {
                let mut j = i;
                for _ in 1..n {
                    j = (j + step) % n;
                    if apart(i, j) > short {
                        break;
                    }
                    let other = turns[j].abs();
                    if other > size + 1e-9 || (other >= size - 1e-9 && j < i) {
                        return false;
                    }
                }
                true
            };
            if size >= least_turn
                && out.iter().all(|&j| apart(i, j) > short)
                && leads(1)
                && leads(n - 1)
                && clean(i, 1)
                && clean(i, n - 1)
            {
                out.push(i);
            }
        }
        short *= 1.6;
        least_turn = sharp;
    }
    let turns = turning(reach);
    let mut order: Vec<usize> = (0..n).collect();
    order.sort_by(|&i, &j| turns[j].abs().total_cmp(&turns[i].abs()).then(i.cmp(&j)));
    for i in order {
        if turns[i].abs() < sharp {
            break;
        }
        if out.iter().all(|&j| apart(i, j) > 1.5 * reach) {
            out.push(i);
        }
    }
    out.sort_unstable();
    out
}

/// The part `from` to `to` of a curve on the surface as a curve in space,
/// within a hundred-thousandth of a millimetre where 400 control points
/// allow.
fn in_space(net: &Net, curve: &Curve, size: Flat, from: f64, to: f64) -> Option<BoundaryCurve> {
    let place = |t: f64| -> Point {
        let q = curve.at(from + t * (to - from));
        net.at([q[0] / size[0], q[1] / size[1]])[0]
    };
    let mut made = None;
    for poles in [8usize, 16, 32, 64, 128, 256, 400] {
        let knots = knot_vector(poles);
        let samples = 4 * poles;
        let first = (0..poles).map(|i| i.saturating_sub(DEGREE)).collect();
        let mut a = Lower::new(first);
        let mut b = [vec![0.0; poles], vec![0.0; poles], vec![0.0; poles]];
        let ends = [place(0.0), place(1.0)];
        let end = |i: usize| (i == 0 || i == poles - 1).then(|| ends[usize::from(i != 0)]);
        for i in [0, poles - 1] {
            a.add(i, i, 1.0);
            let place = end(i)?;
            for (of, value) in b.iter_mut().zip(place) {
                of[i] = value;
            }
        }
        for s in 0..=samples {
            let t = s as f64 / samples as f64;
            let (first, values) = basis(&knots, poles, t);
            let mut p = place(t);
            for (k, value) in values[0].iter().enumerate() {
                if let Some(e) = end(first + k) {
                    p = add_scaled(p, e, -value);
                }
            }
            for k in 0..4 {
                let i = first + k;
                if end(i).is_some() {
                    continue;
                }
                for (d, of) in b.iter_mut().enumerate() {
                    of[i] += values[0][k] * p[d];
                }
                for l in 0..=k {
                    if end(first + l).is_none() {
                        a.add(i, first + l, values[0][k] * values[0][l]);
                    }
                }
            }
        }
        let factor = a.factor()?;
        let [x, y, z] = b.map(|of| factor.solve(of));
        let points: Vec<Point> = (0..poles).map(|i| [x[i], y[i], z[i]]).collect();
        let error = (0..2 * samples)
            .map(|s| {
                let t = (s as f64 + 0.5) / (2 * samples) as f64;
                let (first, values) = basis(&knots, poles, t);
                let mut q = [0.0; 3];
                for k in 0..4 {
                    q = add_scaled(q, points[first + k], values[0][k]);
                }
                norm(sub(q, place(t)))
            })
            .fold(0.0, f64::max);
        let distinct = knots[DEGREE..knots.len() - DEGREE].to_vec();
        let mut multiplicities = vec![1; distinct.len()];
        multiplicities[0] = DEGREE as u32 + 1;
        multiplicities[distinct.len() - 1] = DEGREE as u32 + 1;
        made = Some(BoundaryCurve::BSpline {
            degree: DEGREE as u32,
            knots: distinct,
            multiplicities,
            poles: points,
            weights: Vec::new(),
        });
        if error <= 1e-5 {
            break;
        }
    }
    made
}

/// The face of the surface within the region's outer border, and that
/// border in the surface's parameters.
pub(super) fn trimmed(
    net: &Net,
    sheet: &Sheet,
    points: &[Point],
    uv: &[Flat],
    size: Flat,
    tolerance: f64,
) -> Result<(Border, Outline), String> {
    const FAILED: &str = "no smooth curve follows the region's border; fit the surface without \
                          trimming it, or repair the mesh's border first";
    // The outer border: the one round the largest area.
    let outline = |lp: &[u32]| -> Vec<Flat> {
        lp.iter()
            .map(|&v| [0, 1].map(|k| uv[v as usize][k] * size[k]))
            .collect()
    };
    let enclosed = |p: &[Flat]| -> f64 {
        (0..p.len())
            .map(|i| 0.5 * turn(p[i], p[(i + 1) % p.len()]))
            .sum()
    };
    let (outer, mut flat) = sheet
        .loops
        .iter()
        .map(|lp| (lp, outline(lp)))
        .max_by(|a, b| enclosed(&a.1).total_cmp(&enclosed(&b.1)))
        .ok_or("the region is closed: it has no border to trim to")?;
    let mut outer = outer.clone();
    // Vertices on one place count once.
    let mut last = flat[flat.len() - 1];
    let long = size[0].max(size[1]);
    let keep: Vec<bool> = flat
        .iter()
        .map(|p| {
            let apart = (p[0] - last[0]).hypot(p[1] - last[1]) > 1e-9 * long;
            if apart {
                last = *p;
            }
            apart
        })
        .collect();
    let mut kept = keep.iter();
    flat.retain(|_| *kept.next().unwrap_or(&true));
    let mut kept = keep.iter();
    outer.retain(|_| *kept.next().unwrap_or(&true));
    if flat.len() < 3 {
        return Err(FAILED.to_owned());
    }
    let found = corners(&flat);
    if let Some(&first) = found.first() {
        flat.rotate_left(first);
        outer.rotate_left(first);
    }
    let found: Vec<usize> = found.iter().map(|i| i - found[0]).collect();
    let n = flat.len();
    let mut curves: Vec<(Curve, f64, f64)> = Vec::new();
    let mut deviation: f64 = 0.0;
    let mut miss = Miss::Curve;
    let mut stretch = |from: usize, to: usize, closed: bool| -> Option<Curve> {
        let part: Vec<Flat> = (from..to).map(|i| flat[i % n]).collect();
        let metrics: Vec<Metric> = part
            .iter()
            .map(|q| Metric::at(net, [q[0] / size[0], q[1] / size[1]], size))
            .collect();
        let off: Vec<f64> = (from..to)
            .map(|i| {
                let v = outer[i % n] as usize;
                norm(sub(points[v], net.at(uv[v])[0]))
            })
            .collect();
        let (curve, largest, why) = smooth(&part, &metrics, &off, closed, tolerance)?;
        if largest > deviation {
            (deviation, miss) = (largest, why);
        }
        Some(curve)
    };
    if found.is_empty() {
        for (from, to) in [(0.0, 0.5), (0.5, 1.0)] {
            curves.push((stretch(0, n, true).ok_or(FAILED)?, from, to));
        }
    } else {
        for (k, from) in found.iter().enumerate() {
            let to = found.get(k + 1).copied().unwrap_or(n);
            let curve = stretch(*from, to + 1, false).ok_or(FAILED)?;
            if found.len() == 1 {
                // One corner: the way round in two edges.
                let again = Curve {
                    closed: false,
                    knots: curve.knots.clone(),
                    poles: curve.poles.clone(),
                };
                curves.push((curve, 0.0, 0.5));
                curves.push((again, 0.5, 1.0));
            } else {
                curves.push((curve, 0.0, 1.0));
            }
        }
    }
    let mut drawn: Vec<Flat> = Vec::new();
    for (curve, from, to) in &curves {
        let steps = 8 * curve.poles.len();
        drawn.extend((0..steps).map(|i| curve.at(from + (to - from) * i as f64 / steps as f64)));
    }
    if crosses_itself(&drawn, 1) {
        return Err(
            "the smooth curve along the region's border crosses itself; fit the surface without \
             trimming it, or repair the mesh's border first"
                .to_owned(),
        );
    }
    let mut body = BoundaryBody::default();
    let count = curves.len();
    for (curve, from, _) in &curves {
        let q = curve.at(*from);
        body.vertices
            .push(net.at([q[0] / size[0], q[1] / size[1]])[0]);
    }
    for (k, (curve, from, to)) in curves.iter().enumerate() {
        body.curves
            .push(in_space(net, curve, size, *from, *to).ok_or(FAILED)?);
        body.edges.push(BoundaryEdge {
            curve: k,
            range: [0.0, 1.0],
            vertices: [k, (k + 1) % count],
        });
    }
    body.faces.push(BoundaryFace {
        surface: 0,
        reversed: false,
        loops: vec![(0..count).map(|k| (k, true)).collect()],
    });
    let outline = Outline::new(
        drawn
            .iter()
            .map(|p| [p[0] / size[0], p[1] / size[1]])
            .collect(),
    );
    let border = Border {
        body,
        deviation,
        miss,
    };
    Ok((border, outline))
}

impl Border {
    /// Why the trimmed border lies farther from the mesh's than the
    /// tolerance; None when it does not.
    pub fn beyond(&self, tolerance: f64) -> Option<String> {
        (self.deviation > tolerance).then(|| {
            let deviation = rounded(self.deviation);
            let why = match self.miss {
                Miss::Surface => "most of that is the surface's own distance from the mesh",
                Miss::Jagged => "the mesh's border is too jagged for a smooth curve",
                Miss::Curve => {
                    "the border turns too tightly there, or has too few points, for a smooth curve"
                }
            };
            format!(
                "the trimmed border lies up to {deviation} mm from the mesh's, more than the \
                 tolerance {tolerance} mm: {why}"
            )
        })
    }
}
