// SPDX-License-Identifier: MIT
//! A B-spline surface fitted to a free-form region of a scanned mesh, with
//! as many control points as it needs (Fit Surface's `bspline` with one of
//! its free-form settings; without them [`super::fit`] fits its small
//! surface over the mean plane as before).
//!
//! 1. The region is laid flat ([`map`]): over its mean plane, unrolled from
//!    a cylinder or a cone, or by its own triangles where it folds.
//! 2. A bicubic surface is fitted to the vertices at their places by least
//!    squares with a bending energy ([`net`]), each vertex weighed by the
//!    size of the triangles round it; the vertices then move to their nearest points of the
//!    surface and it is fitted again, until that no longer helps.
//! 3. Unless the control points are chosen, their number grows until every
//!    vertex lies within the tolerance. It stops earlier, and says so, when
//!    what is left is the mesh's noise: neighbouring vertices' distances no
//!    longer go together and more control points no longer make them less.
//! 4. On request the surface is trimmed to the region's border ([`border`]).
//! 5. What is kept is searched for places where it passes through itself or
//!    ripples ([`sound`]).
//!
//! Single vertices far out of the mesh round them are left out ([`stray`]).

mod band;
mod border;
mod map;
mod net;
mod sound;
mod stray;
#[cfg(test)]
mod tests;

use mitcad_vec3::{cross, dot, norm, sub};

use sound::Fault;

pub use net::Net;
pub use stray::Strays;

use super::{Point, TriangleMesh, area_normal};
use crate::boundary::{BoundaryBody, BoundaryCurve, BoundaryEdge, BoundaryFace, BoundarySurface};
use crate::sketch::bspline::DEGREE;

/// The fewest and the most control points each way.
pub const COUNTS: std::ops::RangeInclusive<usize> = DEGREE + 1..=64;

/// What the region is laid flat over.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum Base {
    #[default]
    Auto,
    Plane,
    Cylinder,
    Cone,
    /// The region's own triangles.
    Mesh,
}

/// How a free-form region is fitted.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Options {
    /// How far a vertex may lie from the surface (mm).
    pub tolerance: f64,
    /// The control points along u and v; none: as many as it takes.
    pub counts: Option<[usize; 2]>,
    /// More control points than `counts` until the tolerance holds.
    pub refine: bool,
    pub base: Base,
    /// The weight of the bending energy, 1 as a rule.
    pub smoothing: f64,
    /// Trimmed to the region's outer border.
    pub trim: bool,
}

/// What ended the fit.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Stop {
    /// Every vertex lies within the tolerance.
    Tolerance,
    /// The control points were chosen.
    Chosen,
    /// What is left is noise of about this size (RMS, mm).
    Noise(f64),
    /// The mesh has too few vertices for more control points.
    Points,
    /// The most control points are reached.
    Counts,
}

/// Distances of the mesh's points from the surface (mm).
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Deviation {
    pub largest: f64,
    pub mean: f64,
    pub rms: f64,
}

impl Deviation {
    fn of(distances: impl Iterator<Item = f64>) -> Self {
        let (mut out, mut count) = (Self::default(), 0usize);
        for d in distances {
            out.largest = out.largest.max(d);
            out.mean += d;
            out.rms += d * d;
            count += 1;
        }
        let count = count.max(1) as f64;
        out.mean /= count;
        out.rms = (out.rms / count).sqrt();
        out
    }
}

/// A fitted free-form surface.
#[derive(Debug, Clone, PartialEq)]
pub struct Freeform {
    pub net: Net,
    /// What it was laid flat over (never `Auto`).
    pub base: Base,
    pub deviation: Deviation,
    pub stop: Stop,
    pub border: Option<Border>,
    /// Holes of the region the surface bridges.
    pub holes: usize,
    /// Points of the mesh it was fitted without.
    pub strays: Strays,
    /// What else to know of it, in words: it ripples somewhere.
    pub caution: Option<String>,
}

/// The curve a surface is trimmed by.
#[derive(Debug, Clone, PartialEq)]
pub struct Border {
    body: BoundaryBody,
    /// The largest distance between it and the region's border, along the
    /// border's sides as at its vertices.
    pub farthest: f64,
    /// What the tolerance is for: that distance at the border's vertices,
    /// and between them what is more than a round line and a curved surface
    /// through the points leave the mesh's straight sides by.
    pub deviation: f64,
    miss: Miss,
}

/// What keeps a border's curve from its farthest vertex.
#[derive(Debug, Clone, Copy, PartialEq)]
enum Miss {
    /// The surface lies as far from the mesh.
    Surface,
    /// The vertices lie to either side of it, one after the other.
    Jagged,
    /// It does not follow the border as tightly as that turns.
    Curve,
}

/// A region laid flat: a place in the plane (mm) for each vertex.
struct Laid {
    base: Base,
    flat: Vec<[f64; 2]>,
}

/// The state of a fit: the surface, each vertex's parameters on it and its
/// distance from it, signed along the surface's normal.
#[derive(Clone)]
struct State {
    net: Net,
    uv: Vec<[f64; 2]>,
    /// The parameters to fit the next surface at.
    next: Vec<[f64; 2]>,
    signed: Vec<f64>,
    largest: f64,
}

/// The vertices to fit and how they lie together.
struct Cloud<'a> {
    points: &'a [Point],
    weights: Vec<f64>,
    edges: Vec<[u32; 2]>,
    triangles: &'a [[u32; 3]],
    /// The triangles' area.
    area: f64,
    /// The border's vertices along the least or the greatest u or v that a
    /// vertex starts at: the vertex, 0 for u or 1 for v, and that value.
    ends: Vec<(u32, usize, f64)>,
    /// The least and the greatest u, and v.
    range: [[f64; 2]; 2],
    smoothing: f64,
    /// Whether the region has holes.
    holes: bool,
}

const NOT_FITTED: &str = "no B-spline surface fits the region";

/// Knot spans along the longer side, level by level.
const LEVELS: [usize; 13] = [1, 2, 3, 4, 6, 8, 11, 16, 22, 30, 40, 50, 61];

impl Cloud<'_> {
    /// The surface of `counts` control points, fitted and the vertices
    /// moved to their nearest points until that no longer helps.
    fn settle(
        &self,
        mut uv: Vec<[f64; 2]>,
        counts: [usize; 2],
        tolerance: f64,
        rounds: usize,
    ) -> Option<State> {
        let mut best: Option<State> = None;
        let mut before = f64::INFINITY;
        let mut calm = f64::INFINITY;
        for _ in 0..rounds {
            let net = net::fit(self.points, &uv, &self.weights, counts, self.smoothing)?;
            // Vertices far from a surface with too few control points one
            // way slide sideways to their nearest points, more than the
            // control points the other way lie apart: the next surface
            // follows them in ripples. The one before is the better one.
            let spread = self.spread(&net, &uv);
            if spread > 1.01 * calm.max(self.area) {
                break;
            }
            calm = calm.min(spread);
            let mut largest: f64 = 0.0;
            let mut at = uv.clone();
            let signed: Vec<f64> = self
                .points
                .iter()
                .zip(&mut at)
                .map(|(p, t)| {
                    let (to, distance) = net.nearest(*p, *t, 4);
                    *t = to;
                    largest = largest.max(distance);
                    let side = net
                        .normal(to)
                        .map_or(1.0, |n| dot(n, sub(*p, net.at(to)[0])));
                    distance.copysign(side)
                })
                .collect();
            let sum: f64 = signed.iter().map(|d| d * d).sum();
            // Where the vertices go for the next surface, which is to end
            // where the region does: those along an end of the parameters
            // stay there and move along it, others do not reach it. Near
            // an end they slide the less the nearer they are to it, or they
            // would crowd at the ones that stay, and the surface ripple.
            for k in 0..2 {
                let slid: f64 = uv
                    .iter()
                    .zip(&at)
                    .map(|(t, to)| (to[k] - t[k]).powi(2))
                    .sum();
                let reach = 12.0 * (slid / uv.len() as f64).sqrt();
                let [low, high] = self.range[k];
                for (t, to) in uv.iter_mut().zip(&at) {
                    let room = (t[k] - low).min(high - t[k]).max(0.0);
                    let share = if room < reach { room / reach } else { 1.0 };
                    let to = t[k] + share * (to[k] - t[k]);
                    if low < to && to < high {
                        t[k] = to;
                    }
                }
            }
            for (v, k, end) in &self.ends {
                uv[*v as usize][*k] = *end;
            }
            if best.as_ref().is_none_or(|b| largest < b.largest) {
                best = Some(State {
                    net: net.clone(),
                    uv: at,
                    next: uv.clone(),
                    signed,
                    largest,
                });
            }
            // A hundredth less (RMS) is worth another round.
            if largest <= tolerance || sum > 0.98 * before {
                break;
            }
            before = sum;
        }
        best
    }

    /// The surface's area under the triangles.
    fn spread(&self, net: &Net, uv: &[[f64; 2]]) -> f64 {
        self.triangles
            .iter()
            .map(|t| {
                let [a, b, c] = t.map(|v| uv[v as usize]);
                let double = map::turn([b[0] - a[0], b[1] - a[1]], [c[0] - a[0], c[1] - a[1]]);
                let [_, du, dv] = net.at([0, 1].map(|k| (a[k] + b[k] + c[k]) / 3.0));
                0.5 * double.abs() * norm(cross(du, dv))
            })
            .sum()
    }

    /// The control points the vertices hold (those of the knot spans that
    /// have vertices).
    fn held(&self, state: &State) -> f64 {
        let spans = state.net.counts.map(|c| c - DEGREE);
        let mut hit = vec![false; spans[0] * spans[1]];
        for t in &state.uv {
            let [i, j] = [0, 1].map(|k| ((t[k] * spans[k] as f64) as usize).min(spans[k] - 1));
            hit[i * spans[1] + j] = true;
        }
        let share = hit.iter().filter(|h| **h).count() as f64 / hit.len() as f64;
        share * (state.net.counts[0] * state.net.counts[1]) as f64
    }

    /// The size of what is left (RMS, the freedom of the control points
    /// taken off) and how far neighbours' distances go together (1: the
    /// same; 0: by chance).
    fn left(&self, state: &State) -> (f64, f64) {
        let n = state.signed.len() as f64;
        let sum: f64 = state.signed.iter().map(|d| d * d).sum();
        let size = (sum / (n - self.held(state)).max(1.0)).sqrt();
        let (mut both, mut each) = (0.0, 0.0);
        for [a, b] in &self.edges {
            let (a, b) = (state.signed[*a as usize], state.signed[*b as usize]);
            both += a * b;
            each += 0.5 * (a * a + b * b);
        }
        (size, both / each.max(1e-300))
    }
}

/// The free-form surface fitted to the region.
pub fn fit_freeform(mesh: &TriangleMesh, options: &Options) -> Result<Freeform, String> {
    let sheet = map::Sheet::of(mesh)?;
    if options.trim && sheet.pieces > 1 {
        return Err(map::in_pieces(sheet.pieces));
    }
    let mut points = sheet.points(mesh);
    let strays = stray::put_back(&sheet, &mut points, 3.0 * options.tolerance);
    let mut even;
    let mut mesh = mesh;
    if !strays.vertices.is_empty() {
        even = mesh.clone();
        for &v in &strays.vertices {
            even.vertices[sheet.vertex[v as usize] as usize] = points[v as usize];
        }
        mesh = &even;
    }
    let laid = map::lay_flat(mesh, &sheet, options.base)?;
    let mut low = [f64::INFINITY; 2];
    let mut high = [f64::NEG_INFINITY; 2];
    for p in &laid.flat {
        for k in 0..2 {
            low[k] = low[k].min(p[k]);
            high[k] = high[k].max(p[k]);
        }
    }
    let mut size = [high[0] - low[0], high[1] - low[1]];
    let long = size[0].max(size[1]);
    if !(size[0].min(size[1]) > 1e-6 * long && long.is_finite() && long > 1e-9) {
        return Err("the region has no extent to fit a B-spline surface over".to_owned());
    }
    // Room for the border's curve round the region.
    if options.trim {
        for k in 0..2 {
            let room = (0.03 * size[k])
                .max(2.0 * options.tolerance)
                .min(0.25 * size[k]);
            low[k] -= room;
            size[k] += 2.0 * room;
        }
    }
    let uv: Vec<[f64; 2]> = laid
        .flat
        .iter()
        .map(|p| [0, 1].map(|k| (p[k] - low[k]) / size[k]))
        .collect();

    // Each vertex weighed by the size of the triangles round it, within
    // limits: one on the border as one inside.
    let mut weights = vec![0.0; points.len()];
    let mut round = vec![0.0f64; points.len()];
    for tri in &sheet.triangles {
        let a = norm(area_normal(&tri.map(|v| points[v as usize])));
        for v in tri {
            weights[*v as usize] += a;
            round[*v as usize] += 1.0;
        }
    }
    for (w, n) in weights.iter_mut().zip(&round) {
        *w /= n.max(1.0);
    }
    let mean = weights.iter().sum::<f64>() / weights.len() as f64;
    for w in &mut weights {
        *w = (*w / mean).clamp(0.1, 10.0);
    }
    let edges = map::neighbours(points.len(), &sheet.triangles)
        .iter()
        .enumerate()
        .flat_map(|(a, list)| {
            list.iter()
                .filter(move |b| **b > a as u32)
                .map(move |b| [a as u32, *b])
        })
        .collect();
    let mut ends = Vec::new();
    let mut range = [[0.0; 2]; 2];
    for k in 0..2 {
        let low = uv.iter().map(|t| t[k]).fold(f64::INFINITY, f64::min);
        let high = uv.iter().map(|t| t[k]).fold(f64::NEG_INFINITY, f64::max);
        range[k] = [low, high];
        // A straight end is a little uneven in a scan.
        let near = 5e-3 * (high - low);
        for v in sheet.loops.iter().flatten() {
            let t = uv[*v as usize][k];
            if t - low <= near || high - t <= near {
                ends.push((*v, k, t));
            }
        }
    }
    let cloud = Cloud {
        points: &points,
        weights,
        edges,
        triangles: &sheet.triangles,
        area: sheet
            .triangles
            .iter()
            .map(|t| super::area(&t.map(|v| points[v as usize])))
            .sum(),
        ends,
        range,
        smoothing: options.smoothing,
        holes: sheet.loops.len() > 1,
    };

    let (mut state, stop) = match options.counts {
        Some(counts) if !options.refine => (
            cloud.settle(uv, counts, 0.0, 40).ok_or(NOT_FITTED)?,
            Stop::Chosen,
        ),
        from => refined(&cloud, uv, size, from, options.tolerance)?,
    };
    if turns_over(&state, &sheet, &points) {
        return Err(
            "the fitted surface folds over itself between the mesh's points; use fewer control \
             points or more smoothing"
                .to_owned(),
        );
    }
    // The distances themselves, each vertex at its nearest point.
    let mut distances = Vec::with_capacity(points.len());
    for (v, (p, t)) in points.iter().zip(&mut state.uv).enumerate() {
        let (to, d) = state.net.nearest(*p, *t, 25);
        *t = to;
        if strays.vertices.binary_search(&(v as u32)).is_err() {
            distances.push(d);
        }
    }
    let (border, outline) = if options.trim {
        let (border, outline) = border::trimmed(
            &state.net,
            &sheet,
            &points,
            &state.uv,
            size,
            options.tolerance,
        )?;
        (Some(border), Some(outline))
    } else {
        (None, None)
    };
    let mut caution = None;
    if let Some(fault) = Fault::of(&state.net, outline.as_ref(), mesh) {
        // Trimming is advised where it helps.
        let trimmed = Options {
            trim: true,
            ..*options
        };
        let trim = !options.trim
            && fit_freeform(mesh, &trimmed)
                .is_ok_and(|f| fault == Fault::Crosses || f.caution.is_none());
        let chosen = options.counts.is_some();
        let words = fault.describe(trim, laid.base == Base::Mesh, chosen, mesh);
        if fault.refused() {
            return Err(words);
        }
        caution = Some(words);
    }
    Ok(Freeform {
        net: state.net,
        base: laid.base,
        deviation: Deviation::of(distances.into_iter()),
        stop,
        border,
        holes: sheet.loops.len().saturating_sub(1),
        strays,
        caution,
    })
}

/// More control points level by level until the tolerance holds, or until
/// more would not help.
fn refined(
    cloud: &Cloud<'_>,
    mut uv: Vec<[f64; 2]>,
    size: [f64; 2],
    from: Option<[usize; 2]>,
    tolerance: f64,
) -> Result<(State, Stop), String> {
    let most = *COUNTS.end() - DEGREE;
    let levels: Vec<[usize; 2]> = match from {
        // From the chosen counts on, both growing alike.
        Some(counts) => {
            let spans = counts.map(|c| c - DEGREE);
            let mut out = vec![spans];
            while let Some(last) = out.last()
                && last.iter().any(|s| *s < most)
            {
                let next = last.map(|s| (s + 1).max((s as f64 * 1.4).round() as usize).min(most));
                out.push(next);
            }
            out
        }
        None => {
            let long = size[0].max(size[1]);
            LEVELS
                .iter()
                .map(|l| size.map(|s| ((*l as f64 * s / long).round() as usize).clamp(1, most)))
                .collect()
        }
    };
    let mut before: Option<(State, f64, f64)> = None;
    for spans in levels {
        let counts = spans.map(|s| s + DEGREE);
        // No more freedom than half the vertices give.
        if let Some((last, ..)) = &before {
            let share = cloud.held(last) / (last.net.counts[0] * last.net.counts[1]) as f64;
            if share * (counts[0] * counts[1]) as f64 > 0.5 * cloud.points.len() as f64 {
                return before.map(|b| (b.0, Stop::Points)).ok_or(NOT_FITTED.into());
            }
        }
        let state = cloud
            .settle(uv.clone(), counts, tolerance, 8)
            .ok_or(NOT_FITTED)?;
        if state.largest <= tolerance {
            return Ok((state, Stop::Tolerance));
        }
        let (left, together) = cloud.left(&state);
        // What goes together by chance is less the more pairs there are.
        let chance = (3.0 / (cloud.edges.len() as f64).sqrt()).max(0.06);
        if let Some((last, last_left, last_together)) = before
            && together < chance
            && left > 0.95 * last_left
        {
            // Noise: the smaller surface when it was as good.
            return Ok(if last_together < chance && last_left <= 1.01 * left {
                (last, Stop::Noise(last_left))
            } else {
                (state, Stop::Noise(left))
            });
        }
        // Each level starts from the region as it was laid flat: vertices
        // moved over and over crowd at the border. Round a hole the flat
        // region is squeezed, which the coarse surfaces even out.
        if cloud.holes {
            uv.clone_from(&state.next);
        }
        before = Some((state, left, together));
    }
    before.map(|b| (b.0, Stop::Counts)).ok_or(NOT_FITTED.into())
}

/// Whether the surface faces against the triangles that lie on it, in more
/// than a hundredth of its knot spans.
fn turns_over(state: &State, sheet: &map::Sheet, points: &[Point]) -> bool {
    let spans = state.net.counts.map(|c| c - DEGREE);
    let mut facing = vec![[0.0; 3]; spans[0] * spans[1]];
    for tri in &sheet.triangles {
        let n = area_normal(&tri.map(|v| points[v as usize]));
        for v in tri {
            let t = state.uv[*v as usize];
            let [i, j] = [0, 1].map(|k| ((t[k] * spans[k] as f64) as usize).min(spans[k] - 1));
            let sum = &mut facing[i * spans[1] + j];
            *sum = mitcad_vec3::add(*sum, n);
        }
    }
    let (mut wrong, mut all) = (0usize, 0usize);
    for i in 0..spans[0] {
        for j in 0..spans[1] {
            let n = facing[i * spans[1] + j];
            if norm(n) == 0.0 {
                continue;
            }
            all += 1;
            let at = [
                (i as f64 + 0.5) / spans[0] as f64,
                (j as f64 + 0.5) / spans[1] as f64,
            ];
            if state.net.normal(at).is_none_or(|m| dot(m, n) <= 0.0) {
                wrong += 1;
            }
        }
    }
    100 * wrong > all
}

impl Freeform {
    /// The surface body's boundary: one face, the whole surface or trimmed
    /// to the region's border.
    pub fn boundary(&self) -> Result<BoundaryBody, String> {
        let distinct = |k: usize| -> (Vec<f64>, Vec<u32>) {
            let full = &self.net.knots[k];
            let inner = &full[DEGREE..full.len() - DEGREE];
            let mut multiplicities = vec![1; inner.len()];
            multiplicities[0] = DEGREE as u32 + 1;
            multiplicities[inner.len() - 1] = DEGREE as u32 + 1;
            (inner.to_vec(), multiplicities)
        };
        let (u_knots, u_multiplicities) = distinct(0);
        let (v_knots, v_multiplicities) = distinct(1);
        let mut body = match &self.border {
            Some(border) => border.body.clone(),
            // The surface's own four borders: a face without edges would
            // count as closed.
            None => {
                let [nu, nv] = self.net.counts;
                let along_u = |j: usize| (0..nu).map(|i| i * nv + j).collect::<Vec<_>>();
                let along_v = |i: usize| (0..nv).map(|j| i * nv + j).collect::<Vec<_>>();
                let sides = [
                    (along_u(0), [0, 1], &u_knots, &u_multiplicities),
                    (along_v(nu - 1), [1, 2], &v_knots, &v_multiplicities),
                    (along_u(nv - 1), [3, 2], &u_knots, &u_multiplicities),
                    (along_v(0), [0, 3], &v_knots, &v_multiplicities),
                ];
                let pole = |k: usize| self.net.poles[k];
                BoundaryBody {
                    vertices: [0, (nu - 1) * nv, nu * nv - 1, nv - 1].map(pole).to_vec(),
                    curves: sides
                        .iter()
                        .map(|(poles, _, knots, multiplicities)| BoundaryCurve::BSpline {
                            degree: DEGREE as u32,
                            knots: (*knots).clone(),
                            multiplicities: (*multiplicities).clone(),
                            poles: poles.iter().map(|k| pole(*k)).collect(),
                            weights: Vec::new(),
                        })
                        .collect(),
                    edges: sides
                        .iter()
                        .enumerate()
                        .map(|(curve, (_, vertices, ..))| BoundaryEdge {
                            curve,
                            range: [0.0, 1.0],
                            vertices: *vertices,
                        })
                        .collect(),
                    faces: vec![BoundaryFace {
                        surface: 0,
                        reversed: false,
                        loops: vec![vec![(0, true), (1, true), (2, false), (3, false)]],
                    }],
                    ..BoundaryBody::default()
                }
            }
        };
        body.surfaces = vec![BoundarySurface::BSpline {
            u_degree: DEGREE as u32,
            v_degree: DEGREE as u32,
            u_knots,
            u_multiplicities,
            v_knots,
            v_multiplicities,
            poles: self
                .net
                .poles
                .chunks(self.net.counts[1])
                .map(<[Point]>::to_vec)
                .collect(),
            weights: Vec::new(),
        }];
        body.shells = vec![vec![0]];
        body.check()?;
        Ok(body)
    }

    /// What was fitted, in words: the control points, what it was laid flat
    /// over, and how far the mesh's points lie from it.
    pub fn describe(&self) -> String {
        let [u, v] = self.net.counts;
        let [largest, mean, rms] = [
            self.deviation.largest,
            self.deviation.mean,
            self.deviation.rms,
        ]
        .map(rounded);
        match self.base {
            Base::Auto | Base::Plane => format!(
                "Fitted a B-spline surface of {u} by {v} control points over the region's mean \
                 plane; the mesh's points lie up to {largest} mm from it, {mean} mm on average \
                 (RMS {rms} mm)"
            ),
            Base::Cylinder => format!(
                "Fitted a B-spline surface of {u} by {v} control points over a cylinder; the \
                 mesh's points lie up to {largest} mm from it, {mean} mm on average (RMS {rms} mm)"
            ),
            Base::Cone => format!(
                "Fitted a B-spline surface of {u} by {v} control points over a cone; the mesh's \
                 points lie up to {largest} mm from it, {mean} mm on average (RMS {rms} mm)"
            ),
            Base::Mesh => format!(
                "Fitted a B-spline surface of {u} by {v} control points over the region laid flat \
                 by its triangles; the mesh's points lie up to {largest} mm from it, {mean} mm on \
                 average (RMS {rms} mm)"
            ),
        }
    }

    /// Why the surface lies farther from the mesh than the tolerance; None
    /// when it does not.
    pub fn beyond(&self, tolerance: f64) -> Option<String> {
        if self.deviation.largest <= tolerance {
            return None;
        }
        let largest = rounded(self.deviation.largest);
        Some(match self.stop {
            Stop::Noise(size) => {
                let size = rounded(size);
                format!(
                    "the fitted B-spline surface lies up to {largest} mm from the mesh, more than \
                     the tolerance {tolerance} mm: what is left is the mesh's own noise, about \
                     {size} mm (RMS), which more control points would only follow"
                )
            }
            Stop::Points => format!(
                "the fitted B-spline surface lies up to {largest} mm from the mesh, more than the \
                 tolerance {tolerance} mm: the mesh has too few points for more control points"
            ),
            Stop::Counts => format!(
                "the fitted B-spline surface lies up to {largest} mm from the mesh, more than the \
                 tolerance {tolerance} mm, with the most control points it can have; segment the \
                 region into smaller ones"
            ),
            Stop::Chosen | Stop::Tolerance => format!(
                "the fitted B-spline surface lies up to {largest} mm from the mesh, more than the \
                 tolerance {tolerance} mm; more control points or less smoothing bring it nearer"
            ),
        })
    }
}

/// Millimetres for a message: four decimals, more for less than that.
pub fn rounded(value: f64) -> f64 {
    let f = if value < 0.001 { 1e7 } else { 1e4 };
    (value * f).round() / f
}
