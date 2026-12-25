// SPDX-License-Identifier: MIT
//! Where the tools of a row are: angles about the axis.

use std::f64::consts::TAU;

use super::Plan;

/// Where the tools of a row are.
#[derive(Debug, Clone)]
pub enum Places {
    /// At angles about the base's axis, from the tool's own place.
    Ring { angles: Vec<f64> },
}

impl Places {
    /// How many places.
    pub fn count(&self) -> usize {
        match self {
            Places::Ring { angles } => angles.len(),
        }
    }
}

/// Rows that belong together as one: fields of rows, patterns of patterns,
/// grids. Compares tools that were already accepted, so it costs no trial;
/// the check of the whole body covers it. Nothing is merged yet.
pub fn merge(_plan: &mut Plan) {}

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
        if r.adds != bench.adds {
            return false;
        }
        let Places::Ring { angles } = &r.places;
        let mut angles = angles.clone();
        whole_turn(&mut angles, span.map(|(a, b)| b - a));
        let n = angles.len();
        n >= 2 && r.tool.kind().reaches(radius)
    })
}
