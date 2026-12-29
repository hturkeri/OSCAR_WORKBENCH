// SPDX-License-Identifier: MIT
//! Whether what is kept of a fitted surface is a sheet to build on: it does
//! not pass through itself, and it does not ripple where the mesh's points
//! do not hold it.

use mitcad_vec3::{dot, norm};

use super::super::{TriangleMesh, area_normal, check, corners, edge_triangles};
use super::map::Outline;
use super::net::Net;
use crate::sketch::bspline::DEGREE;

/// The surface cut into triangles, four steps to a knot span: all of it, or
/// what lies within `outline`, in the parameters.
fn cut(net: &Net, outline: Option<&Outline>) -> TriangleMesh {
    let steps = net.counts.map(|c| (4 * (c - DEGREE)).max(48));
    let mut mesh = TriangleMesh::default();
    let mut within = Vec::with_capacity((steps[0] + 1) * (steps[1] + 1));
    for i in 0..=steps[0] {
        for j in 0..=steps[1] {
            let at = [i as f64 / steps[0] as f64, j as f64 / steps[1] as f64];
            mesh.vertices.push(net.at(at)[0]);
            within.push(outline.is_none_or(|o| o.holds(at)));
        }
    }
    let number = |i: usize, j: usize| i * (steps[1] + 1) + j;
    for i in 0..steps[0] {
        for j in 0..steps[1] {
            let (a, c) = (number(i, j), number(i + 1, j + 1));
            for t in [[a, number(i + 1, j), c], [a, c, number(i, j + 1)]] {
                if t.iter().all(|&v| within[v]) {
                    mesh.triangles.push(t.map(|v| v as u32));
                }
            }
        }
    }
    mesh
}

/// The sharpest turn between two triangles side by side, in degrees.
fn sharpest(mesh: &TriangleMesh) -> f64 {
    let mut least: f64 = 1.0;
    for pair in edge_triangles(&mesh.triangles).values() {
        if let [a, b] = pair[..] {
            let [a, b] = [a, b].map(|t| area_normal(&corners(mesh, t)));
            let size = norm(a) * norm(b);
            if size > 0.0 {
                least = least.min(dot(a, b) / size);
            }
        }
    }
    least.clamp(-1.0, 1.0).acos().to_degrees()
}

/// What is wrong with a surface.
#[derive(Debug, Clone, Copy, PartialEq)]
pub(super) enum Fault {
    /// It passes through itself.
    Crosses,
    /// It turns this much (degrees) from one place to the next, where the
    /// mesh does not.
    Ripples(f64),
}

/// The least turn, beyond the mesh's own sharpest, that is a ripple, and
/// the one that makes the surface useless. Fits that follow their mesh turn
/// by less than 10 degrees from step to step.
const RIPPLE: f64 = 15.0;
const FOLD: f64 = 60.0;

impl Fault {
    /// The fault of the surface, or of what lies within `outline`.
    pub(super) fn of(net: &Net, outline: Option<&Outline>, region: &TriangleMesh) -> Option<Self> {
        let mesh = cut(net, outline);
        if check::crossings(&mesh).pairs > 0 {
            return Some(Self::Crosses);
        }
        let turn = sharpest(&mesh);
        (turn > RIPPLE && turn > RIPPLE + sharpest(region)).then_some(Self::Ripples(turn))
    }

    /// Whether nothing can be built on it.
    pub(super) fn refused(self) -> bool {
        match self {
            Self::Crosses => true,
            Self::Ripples(turn) => turn > FOLD,
        }
    }

    /// The fault in words; `trim`: the part within the region's border has
    /// none; `spread`: the region was laid flat by its own triangles;
    /// `chosen`: the control points were.
    pub(super) fn describe(
        self,
        trim: bool,
        spread: bool,
        chosen: bool,
        region: &TriangleMesh,
    ) -> String {
        match self {
            Self::Crosses if trim && spread => {
                "the fitted surface passes through itself where it goes on past the region; trim \
                 it to the region's border"
            }
            Self::Crosses if trim => {
                "the fitted surface passes through itself where it goes on past the region; trim \
                 it to the region's border, or lay the region flat over its own triangles"
            }
            Self::Crosses if check::crossings(region).pairs > 0 => {
                "the region passes through itself, and so would the fitted surface; repair the \
                 mesh or segment it into smaller regions first"
            }
            Self::Crosses => {
                "the fitted surface passes through itself; use a smaller tolerance, or segment the \
                 region into smaller ones"
            }
            Self::Ripples(turn) => {
                let turn = turn.round();
                let place = if trim {
                    "where it goes on past the region"
                } else {
                    "between the mesh's points"
                };
                let help = match (trim, chosen) {
                    (true, true) => {
                        "trim it to the region's border, or choose numbers of control points \
                         nearer each other"
                    }
                    (true, false) => "trim it to the region's border",
                    (false, true) => "choose fewer control points, or numbers nearer each other",
                    (false, false) => "smooth it more, or segment the region into smaller ones",
                };
                return format!(
                    "the fitted surface ripples {place} (it turns by up to {turn} degrees at \
                     once); {help}"
                );
            }
        }
        .to_owned()
    }
}
