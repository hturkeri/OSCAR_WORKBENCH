// SPDX-License-Identifier: MIT
//! A row's seeds and patterns: one seed for each run of equal pitch.

use std::f64::consts::TAU;

use serde_json::json;

use crate::plan::rows::near;
use crate::plan::{Places, Row};
use crate::tools::{Seat, Seeds};
use crate::turned::Frame;

use super::Builder;

impl Builder<'_, '_> {
    /// A row: one seed for each run of equal pitch, and its pattern.
    pub fn row(&mut self, name: &str, frame: &Frame, row: &Row) -> Result<(), String> {
        let mut shared = Vec::new();
        let angles = match &row.places {
            Places::Ring { angles } => angles,
            Places::Field {
                angles,
                rows,
                pitch,
                stagger,
            } => return self.field(name, frame, row, angles, *rows, *pitch, *stagger),
            Places::Around {
                angles,
                axis,
                inner,
            } => return self.around(name, frame, row, angles, axis, inner),
        };
        let runs = runs(angles);
        for (k, (first, count)) in runs.iter().enumerate() {
            let label = if runs.len() == 1 {
                name.to_owned()
            } else {
                format!("{name}_{}", (b'a' + k as u8 % 26) as char)
            };
            let seat = Seat {
                name,
                label: &label,
                frame,
                first: *first,
                count: *count,
                adds: row.adds,
            };
            let Seeds {
                uids: seeds,
                bodies,
            } = row.tool.kind().build(self, &seat, &mut shared)?;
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

impl Builder<'_, '_> {
    /// A field: the seed, its copies along the axis and all of them round
    /// it. With a stagger a second seed one pitch on, turned by the share
    /// of the angle between two places, and each seed's copies two pitches
    /// apart.
    #[allow(clippy::too_many_arguments)]
    fn field(
        &mut self,
        name: &str,
        frame: &Frame,
        row: &Row,
        angles: &[f64],
        rows: usize,
        pitch: f64,
        stagger: f64,
    ) -> Result<(), String> {
        let (first, count) = match runs(angles)[..] {
            [run] => run,
            _ => return Err("a field whose rings are not of one pitch".to_owned()),
        };
        let mut shared = Vec::new();
        let seat = Seat {
            name,
            label: name,
            frame,
            first,
            count,
            adds: row.adds,
        };
        let from = self.made.parameters.len();
        let seed = row.tool.kind().build(self, &seat, &mut shared)?;
        if seed.bodies || shared.len() < 2 {
            return Err("a field of this kind of tool".to_owned());
        }
        let angle = self.made.parameters[from..]
            .iter()
            .find(|p| p.ends_with("_Angle"))
            .cloned()
            .ok_or("the seed has no angle")?;
        let n = self.parameter(
            &format!("{name}_N"),
            format!("{count}"),
            "how many round the axis in a ring",
        )?;
        let rings = self.parameter(
            &format!("{name}_Rows"),
            format!("{rows}"),
            "how many rings along the axis",
        )?;
        let step = self.length(
            &format!("{name}_Pitch"),
            pitch,
            "from ring to ring along the axis",
        )?;
        let axis = json!({"origin": frame.axis.origin, "direction": frame.axis.dir});
        let along = |features: &[String], quantity: String, distance: String| {
            json!({"type": "rectangular_pattern",
                   "objects": {"type": "features", "features": features},
                   "direction1": {"axis": axis, "quantity": quantity, "distance": distance},
                   "distance_type": "spacing"})
        };
        let mut lines = Vec::new();
        if stagger == 0.0 {
            lines.push(self.feature(
                &format!("{name} rings"),
                along(&seed.uids, rings.clone(), step.clone()),
            )?);
        } else {
            let share = self.parameter(
                &format!("{name}_Stagger"),
                format!("{}", (stagger * 1e6).round() / 1e6),
                "the share of the angle between two places every other ring is turned on by",
            )?;
            lines.push(self.feature(
                &format!("{name} rings"),
                along(
                    &seed.uids,
                    format!("ceil({rings} / 2)"),
                    format!("2 * {step}"),
                ),
            )?);
            // The ring between: the same values, one pitch on.
            let mut second = shared.clone();
            second[1] = format!("({} + {step})", shared[1]);
            let label = format!("{name}_Odd");
            let seat = Seat {
                label: &label,
                first: first + stagger * TAU / count as f64,
                ..seat
            };
            let from = self.made.parameters.len();
            let odd = row.tool.kind().build(self, &seat, &mut second)?;
            let turned = self.made.parameters[from..]
                .iter()
                .find(|p| p.ends_with("_Angle"))
                .cloned()
                .ok_or("the seed has no angle")?;
            self.lab.run(json!({"cmd": "set_parameter", "name": turned,
                "expression": format!("{angle} + {share} * 360 deg / {n}")}))?;
            lines.push(self.feature(
                &format!("{name} rings between"),
                along(
                    &odd.uids,
                    format!("floor({rings} / 2)"),
                    format!("2 * {step}"),
                ),
            )?);
        }
        self.feature(
            &format!("{name} row"),
            json!({"type": "circular_pattern", "objects": {"type": "features", "features": lines},
                   "quantity": n, "angle": "360 deg", "axis": axis}),
        )?;
        Ok(())
    }

    /// A pattern of a pattern: the seed round the seat's axis, and that
    /// round the base's.
    fn around(
        &mut self,
        name: &str,
        frame: &Frame,
        row: &Row,
        angles: &[f64],
        axis: &crate::geom::Axis,
        inner: &[f64],
    ) -> Result<(), String> {
        let mut shared = Vec::new();
        let seat = Seat {
            name,
            label: name,
            frame,
            first: 0.0,
            count: 1,
            adds: row.adds,
        };
        let seed = row.tool.kind().build(self, &seat, &mut shared)?;
        if seed.bodies {
            return Err("a pattern of a pattern of bodies".to_owned());
        }
        let m = self.parameter(
            &format!("{name}_Ring_N"),
            format!("{}", inner.len()),
            "how many round each seat",
        )?;
        let n = self.parameter(
            &format!("{name}_N"),
            format!("{}", angles.len()),
            "how many seats round the axis",
        )?;
        let ring = self.feature(
            &format!("{name} ring"),
            json!({"type": "circular_pattern",
                   "objects": {"type": "features", "features": seed.uids},
                   "quantity": m, "angle": "360 deg",
                   "axis": {"origin": axis.origin, "direction": axis.dir}}),
        )?;
        self.feature(
            &format!("{name} row"),
            json!({"type": "circular_pattern", "objects": {"type": "features", "features": [ring]},
                   "quantity": n, "angle": "360 deg",
                   "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
        )?;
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
