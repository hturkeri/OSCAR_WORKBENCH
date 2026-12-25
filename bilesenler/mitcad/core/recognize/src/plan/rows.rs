// SPDX-License-Identifier: MIT
//! Where the tools of a row are: angles about the axis.

use std::f64::consts::TAU;

use crate::geom::LINEAR;
use crate::tools::Tool;

use super::Plan;
use super::bench::Bench;
use super::lumps::Lump;

/// Angles about the axis in a full turn from those in a sector.
pub fn whole_turn(angles: &mut Vec<f64>, span: Option<f64>) {
    let Some(span) = span else { return };
    let n = (TAU / span).round();
    if (TAU / span - n).abs() > 1e-3 {
        return;
    }
    let first = angles.clone();
    for k in 1..n as usize {
        for a in &first {
            let b = a + span * k as f64;
            let near = angles.iter().any(|c| {
                let d = (c - b).rem_euclid(TAU);
                d < 1e-3 || d > TAU - 1e-3
            });
            if !near {
                angles.push(b);
            }
        }
    }
}

pub fn near(a: f64, b: f64) -> bool {
    let d = (a - b).rem_euclid(TAU);
    d < 1e-3 || d > TAU - 1e-3
}

/// Whether a row of vanes or slots, continued round the axis, has an
/// element within the pitch of a lump cut by a sector's plane.
pub fn covered(plan: &Plan, bench: &Bench, lump: &Lump, span: Option<(f64, f64)>) -> bool {
    let radius = bench.frame.axis.sr(lump.center);
    plan.rows.iter().any(|r| {
        if r.adds != bench.adds || matches!(r.tool, Tool::Hole(_)) {
            return false;
        }
        let mut angles = r.angles.clone();
        whole_turn(&mut angles, span.map(|(a, b)| b - a));
        let n = angles.len();
        // Its own ring: the lump lies in the tool's reach along the axis.
        let reach = match &r.tool {
            Tool::Prism(p) if p.along_axis => {
                p.from - LINEAR <= radius[0] && radius[0] <= p.to + LINEAR
            }
            _ => true,
        };
        n >= 2 && reach
    })
}
