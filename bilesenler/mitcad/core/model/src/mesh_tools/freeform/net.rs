// SPDX-License-Identifier: MIT
//! The bicubic surface of a free-form fit: its control points on uniform
//! clamped knots over [0, 1] both ways, its values and derivatives, the
//! nearest point, and the least-squares fit with its smoothing.

use mitcad_vec3::{add_scaled, cross, dot, norm, sub, unit};

use super::super::Point;
use super::band::Lower;
use crate::sketch::bspline::{DEGREE, knot_vector};

/// The four basis functions that are not zero at `t`: the first one's
/// number, and their values and first two derivatives.
pub(super) fn basis(knots: &[f64], poles: usize, t: f64) -> (usize, [[f64; 4]; 3]) {
    let t = t.clamp(0.0, 1.0);
    let mut span = DEGREE;
    while span + 1 < poles && knots[span + 1] <= t {
        span += 1;
    }
    let first = span - DEGREE;
    // values[p]: the functions of degree p, number `first + k` at k.
    let mut values = [[0.0f64; 5]; 4];
    values[0][DEGREE] = 1.0;
    for p in 1..=DEGREE {
        for k in 0..=DEGREE {
            let i = first + k;
            let ratio = |a: f64, b: f64| if b > 0.0 { a / b } else { 0.0 };
            values[p][k] = ratio(t - knots[i], knots[i + p] - knots[i]) * values[p - 1][k];
            if k < DEGREE {
                values[p][k] += ratio(knots[i + p + 1] - t, knots[i + p + 1] - knots[i + 1])
                    * values[p - 1][k + 1];
            }
        }
    }
    let mut out = [[0.0; 4]; 3];
    out[0].copy_from_slice(&values[3][..4]);
    // A function's derivative from the two of one degree less.
    let lower = |of: &[f64; 5], p: usize, k: usize| {
        let i = first + k;
        let part = |a: f64, i: usize| {
            let width = knots[i + p] - knots[i];
            if width > 0.0 { a / width } else { 0.0 }
        };
        let mut d = part(of[k], i);
        if k < DEGREE {
            d -= part(of[k + 1], i + 1);
        }
        p as f64 * d
    };
    let mut quadratic = [0.0; 5];
    for k in 0..4 {
        out[1][k] = lower(&values[2], 3, k);
        quadratic[k] = lower(&values[1], 2, k);
    }
    out[2] = std::array::from_fn(|k| lower(&quadratic, 3, k));
    (first, out)
}

/// A bicubic surface; poles in rows along u, each row along v.
#[derive(Debug, Clone, PartialEq)]
pub struct Net {
    pub counts: [usize; 2],
    pub knots: [Vec<f64>; 2],
    pub poles: Vec<Point>,
}

impl Net {
    /// The point at `uv` and the derivatives along u and along v.
    pub fn at(&self, uv: [f64; 2]) -> [Point; 3] {
        let (iu, bu) = basis(&self.knots[0], self.counts[0], uv[0]);
        let (iv, bv) = basis(&self.knots[1], self.counts[1], uv[1]);
        let mut out = [[0.0; 3]; 3];
        for a in 0..4 {
            let row = &self.poles[(iu + a) * self.counts[1] + iv..][..4];
            let (mut value, mut along) = ([0.0; 3], [0.0; 3]);
            for (b, pole) in row.iter().enumerate() {
                value = add_scaled(value, *pole, bv[0][b]);
                along = add_scaled(along, *pole, bv[1][b]);
            }
            out[0] = add_scaled(out[0], value, bu[0][a]);
            out[1] = add_scaled(out[1], value, bu[1][a]);
            out[2] = add_scaled(out[2], along, bu[0][a]);
        }
        out
    }

    /// The unit normal at `uv`; None where the surface has none.
    pub fn normal(&self, uv: [f64; 2]) -> Option<Point> {
        let [_, du, dv] = self.at(uv);
        unit(cross(du, dv))
    }

    /// The parameters of the surface's point nearest to `p`, searched from
    /// `uv`, and the distance there. Never farther than at `uv`.
    pub fn nearest(&self, p: Point, uv: [f64; 2], steps: usize) -> ([f64; 2], f64) {
        let mut best = uv.map(|t| t.clamp(0.0, 1.0));
        let mut here = self.at(best);
        let mut distance = norm(sub(p, here[0]));
        for _ in 0..steps {
            let [at, du, dv] = here;
            let r = sub(p, at);
            let (a, b, c) = (dot(du, du), dot(du, dv), dot(dv, dv));
            let (e, f) = (dot(du, r), dot(dv, r));
            // On a border the way out is closed: along it only.
            let held = |t: f64, g: f64| (t <= 0.0 && g < 0.0) || (t >= 1.0 && g > 0.0);
            let (hold_u, hold_v) = (held(best[0], e), held(best[1], f));
            let det = a * c - b * b;
            let step = match (hold_u, hold_v) {
                (true, true) => break,
                (true, false) if c > 0.0 => [0.0, f / c],
                (false, true) if a > 0.0 => [e / a, 0.0],
                (false, false) if det > 1e-14 * a * c => {
                    [(c * e - b * f) / det, (a * f - b * e) / det]
                }
                _ => break,
            };
            let mut length = 1.0;
            let mut moved = false;
            for _ in 0..5 {
                let trial = [0, 1].map(|k| (best[k] + length * step[k]).clamp(0.0, 1.0));
                let there = self.at(trial);
                let d = norm(sub(p, there[0]));
                if d < distance {
                    moved = distance - d > 1e-10 * distance;
                    (best, here, distance) = (trial, there, d);
                    break;
                }
                length *= 0.3;
            }
            if !moved {
                break;
            }
        }
        (best, distance)
    }
}

impl Net {
    /// The parameters of `p` whose nearest point is at `uv`: beyond a border
    /// where it lies past the surface's end, as far as the surface would go
    /// on there.
    pub(super) fn past_the_end(&self, p: Point, uv: [f64; 2]) -> [f64; 2] {
        if uv.iter().all(|t| (1e-12..=1.0 - 1e-12).contains(t)) {
            return uv;
        }
        let [at, du, dv] = self.at(uv);
        let r = sub(p, at);
        let mut out = uv;
        for (t, along) in out.iter_mut().zip([du, dv]) {
            let by = dot(r, along) / dot(along, along).max(1e-300);
            if (*t <= 1e-12 && by < 0.0) || (*t >= 1.0 - 1e-12 && by > 0.0) {
                *t += by.clamp(-0.05, 0.05);
            }
        }
        out
    }
}

/// The integrals over [0, 1] of products of two functions, of their first
/// and of their second derivatives, by how far apart their numbers are; one
/// knot span as the unit of length.
fn products(knots: &[f64], poles: usize) -> [Vec<[f64; 4]>; 3] {
    // Four Gauss points are exact for the products' degree 6.
    const GAUSS: [(f64, f64); 4] = [
        (-0.861_136_311_594_052_6, 0.347_854_845_137_453_85),
        (-0.339_981_043_584_856_26, 0.652_145_154_862_546_1),
        (0.339_981_043_584_856_26, 0.652_145_154_862_546_1),
        (0.861_136_311_594_052_6, 0.347_854_845_137_453_85),
    ];
    let spans = poles - DEGREE;
    let mut out = [
        vec![[0.0; 4]; poles],
        vec![[0.0; 4]; poles],
        vec![[0.0; 4]; poles],
    ];
    for s in 0..spans {
        for (x, w) in GAUSS {
            let t = (s as f64 + 0.5 + 0.5 * x) / spans as f64;
            let (first, values) = basis(knots, poles, t);
            for (d, of) in out.iter_mut().enumerate() {
                let unit = (spans as f64).powi(-2 * d as i32) * 0.5 * w;
                for a in 0..4 {
                    for b in 0..=a {
                        of[first + a][a - b] += unit * values[d][a] * values[d][b];
                    }
                }
            }
        }
    }
    out
}

/// The share of the bending that smoothing 1 weighs: waves shorter than
/// about half the distance of two control points are flattened, longer ones
/// hardly touched (`(1 / 4π)⁴`).
const BENDING: f64 = 4.0e-5;

/// The surface of `counts` control points nearest to the points at their
/// parameters, by weighted least squares with the bending energy weighed by
/// `smoothing`.
pub(super) fn fit(
    points: &[Point],
    uv: &[[f64; 2]],
    weights: &[f64],
    counts: [usize; 2],
    smoothing: f64,
) -> Option<Net> {
    let knots = counts.map(knot_vector);
    // The shorter way inside: the narrower band.
    let swap = counts[1] > counts[0];
    let (inner, outer) = if swap { (0, 1) } else { (1, 0) };
    let ni = counts[inner];
    let unknowns = counts[0] * counts[1];
    let number = |o: usize, i: usize| o * ni + i;
    let first = (0..unknowns)
        .map(|k| {
            let (o, i) = (k / ni, k % ni);
            number(o.saturating_sub(DEGREE), i.saturating_sub(DEGREE))
        })
        .collect();
    let mut a = Lower::new(first);
    let mut b = [
        vec![0.0; unknowns],
        vec![0.0; unknowns],
        vec![0.0; unknowns],
    ];
    let cells = ((counts[0] - DEGREE) * (counts[1] - DEGREE)) as f64;
    let total: f64 = weights.iter().sum();
    let share = cells / total.max(1e-300);
    for ((p, t), w) in points.iter().zip(uv).zip(weights) {
        let (fi, bi) = basis(&knots[inner], counts[inner], t[inner]);
        let (fo, bo) = basis(&knots[outer], counts[outer], t[outer]);
        let w = w * share;
        for o in 0..4 {
            for i in 0..4 {
                let k = number(fo + o, fi + i);
                let wk = w * bo[0][o] * bi[0][i];
                for (d, of) in b.iter_mut().enumerate() {
                    of[k] += wk * p[d];
                }
                for (o2, along) in bo[0].iter().enumerate().take(o + 1) {
                    for (i2, across) in bi[0].iter().enumerate() {
                        let l = number(fo + o2, fi + i2);
                        if l <= k {
                            a.add(k, l, wk * along * across);
                        }
                    }
                }
            }
        }
    }
    let (gi, go) = (
        products(&knots[inner], counts[inner]),
        products(&knots[outer], counts[outer]),
    );
    let weight = BENDING * smoothing;
    for o in 0..counts[outer] {
        for i in 0..ni {
            let k = number(o, i);
            for back in 0..=DEGREE.min(o) {
                for i2 in i.saturating_sub(DEGREE)..=(i + DEGREE).min(ni - 1) {
                    let l = number(o - back, i2);
                    if l > k {
                        continue;
                    }
                    let along = |d: usize| gi[d][i.max(i2)][i.abs_diff(i2)];
                    let energy = go[2][o][back] * along(0)
                        + 2.0 * go[1][o][back] * along(1)
                        + go[0][o][back] * along(2);
                    a.add(k, l, weight * energy);
                }
            }
        }
    }
    let factor = a.factor()?;
    let solved = b.map(|of| factor.solve(of));
    let poles = (0..unknowns)
        .map(|k| {
            let (u, v) = (k / counts[1], k % counts[1]);
            let at = if swap { number(v, u) } else { k };
            [solved[0][at], solved[1][at], solved[2][at]]
        })
        .collect::<Vec<Point>>();
    poles
        .iter()
        .flatten()
        .all(|v| v.is_finite())
        .then_some(Net {
            counts,
            knots,
            poles,
        })
}
