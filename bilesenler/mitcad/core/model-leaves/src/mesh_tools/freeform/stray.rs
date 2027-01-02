// SPDX-License-Identifier: MIT
//! Single vertices that stand far out of the mesh round them (a scanner's
//! stray points): found before the fit, put back among their neighbours for
//! it and told.

use mitcad_vec3::{add_scaled, dot, norm, sub, unit};

use super::super::{Point, scatter, symmetric_eigen};
use super::map::{Sheet, neighbours};

/// The vertices left out of a fit.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Strays {
    pub vertices: Vec<u32>,
    /// How far the farthest lies out of the mesh round it (mm).
    pub farthest: f64,
}

/// How many times farther from the plane of the vertices round it than
/// those lie themselves a stray one is.
const FAR: f64 = 8.0;

/// The plane nearest to the points: a point and the normal; None for points
/// along a line.
fn plane(points: &[Point]) -> Option<(Point, Point)> {
    let (mean, m) = scatter(points);
    let (values, vectors) = symmetric_eigen(m);
    (values[1] > 1e-3 * values[2]).then_some((mean, vectors[0]))
}

/// Finds the vertices farther out than `least` (mm) and moves them to where
/// their neighbours tell the mesh is. None when they are more than stray
/// ones.
pub(super) fn put_back(sheet: &Sheet, points: &mut [Point], least: f64) -> Strays {
    let mut out = Strays::default();
    if points.len() < 25 {
        return out;
    }
    let around = neighbours(points.len(), &sheet.triangles);
    let mut looked: Vec<(u32, f64, f64)> = Vec::new();
    for v in 0..points.len() {
        // Cheap first: a vertex within reach of its neighbours' middle is
        // none.
        let mut middle = [0.0; 3];
        for &w in &around[v] {
            middle = add_scaled(middle, points[w as usize], 1.0 / around[v].len() as f64);
        }
        if norm(sub(points[v], middle)) <= least {
            continue;
        }
        let mut ring = vec![v as u32];
        let mut from = 0;
        for round in 0..3 {
            if round == 2 && ring.len() > 8 {
                break;
            }
            let to = ring.len();
            for k in from..to {
                for &w in &around[ring[k] as usize] {
                    if !ring.contains(&w) {
                        ring.push(w);
                    }
                }
            }
            from = to;
        }
        if ring.len() < 8 {
            continue;
        }
        // Another stray one near by does not hide it: the vertices round it
        // without the one farthest from their plane, or from their middle
        // when that one tilts the plane.
        let places: Vec<Point> = ring[1..].iter().map(|&w| points[w as usize]).collect();
        let Some((mean, normal)) = plane(&places) else {
            continue;
        };
        let median: Point = std::array::from_fn(|k| {
            let mut along: Vec<f64> = places.iter().map(|p| p[k]).collect();
            along.sort_by(f64::total_cmp);
            along[along.len() / 2]
        });
        let farthest = |off: &dyn Fn(Point) -> f64| {
            (0..places.len()).max_by(|&a, &b| off(places[a]).total_cmp(&off(places[b])))
        };
        let candidates = [
            farthest(&|p| dot(sub(p, mean), normal).abs()),
            farthest(&|p| norm(sub(p, median))),
        ];
        let found = candidates
            .iter()
            .flatten()
            .filter_map(|&left_out| {
                let mut rest = places.clone();
                rest.swap_remove(left_out);
                let (mean, normal) = plane(&rest)?;
                let off = |p: Point| dot(sub(p, mean), normal).abs();
                let sum: f64 = rest.iter().map(|p| off(*p).powi(2)).sum();
                Some(((sum / rest.len() as f64).sqrt(), off(points[v])))
            })
            .min_by(|a, b| a.0.total_cmp(&b.0));
        if let Some((varies, far)) = found {
            looked.push((v as u32, varies, far));
        }
    }
    // Among a noisy mesh's many vertices some stand far out of the few round
    // them by chance: also far for what the mesh varies by elsewhere.
    let mut all: Vec<f64> = looked.iter().map(|l| l.1).collect();
    all.sort_by(f64::total_cmp);
    let usual = all.get(all.len() / 2).copied().unwrap_or(0.0);
    for (v, varies, far) in looked {
        if far > least && far > FAR * varies.max(usual) {
            out.vertices.push(v);
            out.farthest = out.farthest.max(far);
        }
    }
    if 50 * out.vertices.len() > points.len() {
        return Strays::default();
    }
    let mut next = vec![None; points.len()];
    let mut last = vec![None; points.len()];
    for lp in &sheet.loops {
        for (i, &v) in lp.iter().enumerate() {
            let w = lp[(i + 1) % lp.len()];
            next[v as usize] = Some(w);
            last[w as usize] = Some(v);
        }
    }
    // Again and again, for stray ones next to each other.
    for &v in std::iter::repeat_n(&out.vertices, 20).flatten() {
        let v = v as usize;
        let middle = |of: &[u32]| {
            of.iter().fold([0.0; 3], |sum, &w| {
                add_scaled(sum, points[w as usize], 1.0 / of.len() as f64)
            })
        };
        let place = if let (Some(a), Some(b)) = (last[v], next[v]) {
            // On the border: between its neighbours along it, or, where the
            // border turns a corner, across from the vertex inside.
            let mut inner: Vec<u32> = around[v]
                .iter()
                .copied()
                .filter(|w| ![a, b].contains(w))
                .collect();
            if inner.is_empty() {
                inner = around[a as usize]
                    .iter()
                    .copied()
                    .filter(|w| *w as usize != v && around[b as usize].contains(w))
                    .collect();
            }
            let straight = middle(&[a, b]);
            let along = |from: u32, to: u32| {
                unit(sub(points[to as usize], points[from as usize])).unwrap_or([0.0; 3])
            };
            let before = last[a as usize].map_or([0.0; 3], |w| along(w, a));
            let after = next[b as usize].map_or([0.0; 3], |w| along(b, w));
            if inner.is_empty() || dot(before, after) > 0.7 {
                straight
            } else {
                sub(add_scaled(straight, straight, 1.0), middle(&inner))
            }
        } else {
            middle(&around[v])
        };
        points[v] = place;
    }
    out
}

impl Strays {
    /// What was left out, in words; None when nothing was.
    pub fn describe(&self) -> Option<String> {
        let farthest = super::rounded(self.farthest);
        match self.vertices.len() {
            0 => None,
            1 => Some(format!(
                "1 point of the mesh stands {farthest} mm out of the mesh round it; the surface \
                 is fitted without it"
            )),
            count => Some(format!(
                "{count} single points of the mesh stand up to {farthest} mm out of the mesh round \
                 them; the surface is fitted without them"
            )),
        }
    }
}
