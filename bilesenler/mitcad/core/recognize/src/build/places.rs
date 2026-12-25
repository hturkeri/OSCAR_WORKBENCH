// SPDX-License-Identifier: MIT
//! A row's seeds and patterns: one seed for each run of equal pitch.

use std::f64::consts::TAU;

use serde_json::json;

use crate::plan::Row;
use crate::plan::rows::near;
use crate::tools::{Hole, Tool};
use crate::turned::Frame;

use super::{Builder, positive_angle};

impl Builder<'_, '_> {
    /// A row: one seed for each run of equal pitch, and its pattern.
    pub fn row(&mut self, name: &str, frame: &Frame, row: &Row) -> Result<(), String> {
        let mut shared = Vec::new();
        let runs = runs(&row.angles);
        for (k, (first, count)) in runs.iter().enumerate() {
            let label = if runs.len() == 1 {
                name.to_owned()
            } else {
                format!("{name}_{}", (b'a' + k as u8 % 26) as char)
            };
            let (seeds, bodies) = match &row.tool {
                Tool::Hole(h) => {
                    let a = positive_angle(h.angle + first);
                    let pitch = TAU / *count as f64;
                    let a = if *count > 1 { a.rem_euclid(pitch) } else { a };
                    let a = if (a - pitch).abs() < 1e-6 { 0.0 } else { a };
                    let angle = self.angle(
                        &format!("{label}_Angle"),
                        a,
                        "of the first one about the axis",
                    )?;
                    let hole = Hole { angle: a, ..*h };
                    (
                        self.hole(name, frame, &hole, &mut shared, &angle, row.adds)?,
                        false,
                    )
                }
                Tool::Turned(t) => (self.turned(&label, frame, t, *first, row.adds)?, false),
                Tool::Prism(p) => self.prism(&label, frame, p, &mut shared, *first, row.adds)?,
            };
            let mut pattern = None;
            if *count > 1 {
                let n = self.parameter(
                    &format!("{label}_N"),
                    format!("{count}"),
                    "how many round the axis",
                )?;
                let objects = if bodies {
                    json!({"type": "bodies", "bodies": &seeds})
                } else {
                    json!({"type": "features", "features": &seeds})
                };
                let uid = self.feature(
                    &format!("{label} row"),
                    json!({"type": "circular_pattern", "objects": objects, "quantity": n, "angle": "360 deg",
                           "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
                )?;
                pattern = Some(uid);
            }
            if bodies {
                // One boolean for the row; every piece of the body takes part.
                let (target, rest) = self.pieces.split_first().ok_or("no body")?;
                let (target, mut tools) = (target.clone(), seeds);
                if row.adds {
                    tools.extend(rest.iter().cloned());
                }
                let title = format!("{label} {}", if row.adds { "join" } else { "cut" });
                let def = |tools: &[String]| {
                    json!({"type": "combine", "target": target, "tools": tools,
                           "operation": if row.adds { "join" } else { "cut" }})
                };
                let Some(pattern) = pattern else {
                    self.feature(&title, def(&tools))?;
                    continue;
                };
                // The copies through their pattern: the boolean follows its
                // quantity. MitCad before 0.86 takes them one by one only.
                let mut follows = def(&tools);
                follows["tool_features"] = json!([pattern]);
                let mark = self.lab.mark();
                if self.feature(&title, follows).is_err() {
                    self.lab.back(mark)?;
                    tools.extend(self.lab.made(&pattern)?);
                    self.feature(&title, def(&tools))?;
                }
            }
        }
        Ok(())
    }
}

/// The angles as runs of equal pitch round the whole turn, the longest
/// first: where each starts and how many it has.
pub fn runs(angles: &[f64]) -> Vec<(f64, usize)> {
    let mut left: Vec<f64> = angles.to_vec();
    let mut out = Vec::new();
    while !left.is_empty() {
        let mut best = (left[0], 1, vec![0]);
        'count: for n in (2..=left.len()).rev() {
            for &first in &left {
                let hit: Option<Vec<usize>> = (0..n)
                    .map(|k| {
                        left.iter()
                            .position(|a| near(*a, first + TAU * k as f64 / n as f64))
                    })
                    .collect();
                if let Some(hit) = hit {
                    best = (first, n, hit);
                    break 'count;
                }
            }
        }
        let (first, n, mut hit) = best;
        out.push((first, n));
        hit.sort_unstable();
        for i in hit.into_iter().rev() {
            left.remove(i);
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_row_with_a_hole_missing_is_two_runs() {
        let angles: Vec<f64> = (0..8)
            .filter(|k| *k != 3)
            .map(|k| TAU * k as f64 / 8.0)
            .collect();
        let r = runs(&angles);
        assert_eq!(r.iter().map(|x| x.1).sum::<usize>(), 7);
        assert_eq!(r[0].1, 4);
        let full: Vec<f64> = (0..32).map(|k| 0.1 + TAU * k as f64 / 32.0).collect();
        assert_eq!(runs(&full).len(), 1);
    }
}
