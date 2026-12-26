// SPDX-License-Identifier: MIT
//! A row's seeds and patterns: one seed for each run of equal pitch.

use std::f64::consts::TAU;

use serde_json::json;

use crate::plan::rows::{GAPS, near};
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
                skipped,
                beside,
            } => {
                return self.field(
                    name, frame, row, angles, *rows, *pitch, *stagger, skipped, *beside,
                );
            }
            Places::Around {
                angles,
                axis,
                inner,
            } => return self.around(name, frame, row, angles, axis, inner),
            Places::Grid {
                u,
                v,
                nu,
                nv,
                missing,
                ..
            } => return self.grid(name, frame, row, *u, *v, *nu, *nv, missing),
        };
        let runs = placed(angles);
        for (k, span) in runs.iter().enumerate() {
            let label = if runs.len() == 1 {
                name.to_owned()
            } else {
                format!("{name}_{}", (b'a' + k as u8 % 26) as char)
            };
            let (first, count) = match span {
                Span::Turn { first, count, .. } | Span::Arc { first, count, .. } => {
                    (*first, *count)
                }
            };
            // The seed stays the first of a run that is not all there.
            let whole = matches!(span, Span::Turn { missing, .. } if missing.is_empty());
            let seat = Seat {
                name,
                label: &label,
                frame,
                first,
                count: if whole { count } else { 1 },
                adds: row.adds,
            };
            let from = self.made.parameters.len();
            let Seeds {
                uids: seeds,
                bodies,
            } = row.tool.kind().build(self, &seat, &mut shared)?;
            let mut pattern = None;
            if count > 1 {
                let n = if whole {
                    // A group does not follow its angle: it stays.
                    let angle = self
                        .angle_of(&label, from)
                        .filter(|_| !matches!(row.tool, crate::tools::Tool::Group(_)));
                    self.round_count(
                        &label,
                        frame,
                        count,
                        "how many round the axis",
                        angle.as_deref(),
                        false,
                    )?
                } else {
                    self.parameter(
                        &format!("{label}_N"),
                        format!("{count}"),
                        "how many round the axis",
                    )?
                };
                let objects = if bodies {
                    json!({"type": "bodies", "bodies": &seeds})
                } else {
                    json!({"type": "features", "features": &seeds})
                };
                let mut def = json!({"type": "circular_pattern", "objects": objects, "quantity": n, "angle": "360 deg",
                           "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}});
                match span {
                    Span::Turn { missing, .. } if !missing.is_empty() => {
                        def["suppressed_elements"] = json!(missing);
                    }
                    Span::Arc { pitch, .. } => {
                        let step = self.angle(
                            &format!("{label}_Pitch_Angle"),
                            *pitch,
                            "from one to the next about the axis",
                        )?;
                        def["angle"] = json!(format!("({n} - 1) * {step}"));
                    }
                    Span::Turn { .. } => {}
                }
                let uid = self.feature(&format!("{label} row"), def)?;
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
    /// The parameter of a seed's angle about the axis, among those made
    /// since `from`.
    fn angle_of(&self, label: &str, from: usize) -> Option<String> {
        let name = format!("{}_{label}_Angle", self.prefix);
        self.made.parameters[from..]
            .iter()
            .find(|p| **p == name)
            .cloned()
    }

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
        skipped: &[(usize, usize)],
        beside: (usize, f64),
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
            // The seed stays the first place where some are left out.
            count: if skipped.is_empty() { count } else { 1 },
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
        // One place round the axis (a row along a split line): no count
        // round it, the copies along the axis are the row.
        let n = if count > 1 {
            // Some left out: the seed stays where it is.
            let first = Some(angle.as_str()).filter(|_| skipped.is_empty());
            self.round_count(
                name,
                frame,
                count,
                "how many round the axis in a ring",
                first,
                (stagger - 0.5).abs() < 1e-6,
            )?
        } else {
            "1".to_owned()
        };
        // Rows side by side: a grid, its counts and pitches numbered. One
        // hole with others beside it: a row across the axis.
        let across = rows == 1 && beside.0 > 1;
        let (rows, pitch, beside) = if across {
            (beside.0, beside.1, (1, 0.0))
        } else {
            (rows, pitch, beside)
        };
        let side = || -> Result<crate::geom::Vec3, String> {
            let own = match &row.tool {
                crate::tools::Tool::Hole(h) => h.angle,
                crate::tools::Tool::Bore(b) => b.line.angle,
                _ => return Err("rows side by side of this kind of tool".to_owned()),
            };
            Ok(frame.turned(own + first).side())
        };
        let grid = beside.0 > 1;
        let rings = self.parameter(
            &format!("{name}_{}", if grid { "N1" } else { "Row_N" }),
            format!("{rows}"),
            if across {
                "how many in the row"
            } else {
                "how many along the axis"
            },
        )?;
        let step = self.length(
            &format!("{name}_{}", if grid { "Pitch1" } else { "Pitch" }),
            pitch,
            "from one to the next",
        )?;
        let axis = if across {
            json!({"origin": frame.axis.origin, "direction": side()?})
        } else {
            json!({"origin": frame.axis.origin, "direction": frame.axis.dir})
        };
        let second = if grid {
            let direction = side()?;
            let n = self.parameter(
                &format!("{name}_N2"),
                format!("{}", beside.0),
                "how many rows side by side",
            )?;
            let d = self.length(&format!("{name}_Pitch2"), beside.1, "from row to row")?;
            Some(
                json!({"axis": {"origin": frame.axis.origin, "direction": direction},
                        "quantity": n, "distance": d}),
            )
        } else {
            None
        };
        let along = |features: &[String], quantity: String, distance: String| {
            let mut def = json!({"type": "rectangular_pattern",
                   "objects": {"type": "features", "features": features},
                   "direction1": {"axis": axis, "quantity": quantity, "distance": distance},
                   "distance_type": "spacing"});
            if let Some(second) = &second {
                def["direction2"] = second.clone();
            }
            def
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
        if count == 1 && skipped.is_empty() {
            return Ok(());
        }
        let mut round = json!({"type": "circular_pattern",
            "objects": {"type": "features", "features": lines},
            "quantity": n, "angle": "360 deg", "axis": axis});
        if !skipped.is_empty() {
            // A copy's number: its ring first, then its place round the axis.
            let list: Vec<usize> = skipped.iter().map(|(r, e)| r + rows * e).collect();
            round["skipped_copies"] = json!(list);
        }
        self.feature(&format!("{name} row"), round)?;
        Ok(())
    }

    /// A grid: the seed and its copies two ways, to both sides of it. The
    /// counts are values where every place is there; where some are left
    /// out they are numbers, since the places left out are counted by them.
    #[allow(clippy::too_many_arguments)]
    fn grid(
        &mut self,
        name: &str,
        frame: &Frame,
        row: &Row,
        u: crate::geom::Vec3,
        v: crate::geom::Vec3,
        nu: usize,
        nv: usize,
        missing: &[usize],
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
            return Err("a grid of bodies".to_owned());
        }
        let way = |b: &mut Self, w: crate::geom::Vec3, n: usize, k: usize| {
            let step = b.length(
                &format!("{name}_Pitch{k}"),
                crate::geom::norm(w),
                "from one to the next",
            )?;
            let count = if missing.is_empty() {
                b.parameter(&format!("{name}_N{k}"), format!("{n}"), "how many that way")?
            } else {
                format!("{n}")
            };
            Ok::<_, String>(
                json!({"axis": {"origin": frame.axis.origin, "direction": crate::geom::unit(w)},
                   "quantity": count, "distance": step, "symmetric": true}),
            )
        };
        let (first, second) = (way(self, u, nu, 1)?, way(self, v, nv, 2)?);
        let mut def = json!({"type": "rectangular_pattern",
            "objects": {"type": "features", "features": seed.uids},
            "direction1": first, "direction2": second, "distance_type": "spacing"});
        if !missing.is_empty() {
            def["suppressed_elements"] = json!(missing);
        }
        self.feature(&format!("{name} grid"), def)?;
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
        let n = self.round_count(
            name,
            frame,
            angles.len(),
            "how many seats round the axis",
            None,
            false,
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

/// Places of a row that one seed and one pattern make.
#[derive(Debug, Clone, PartialEq)]
pub enum Span {
    /// `count` places round the whole turn from `first`; those of
    /// `missing` are not there (never the first). One alone has count 1.
    Turn {
        first: f64,
        count: usize,
        missing: Vec<usize>,
    },
    /// `count` places `pitch` apart from `first`, not round the whole turn.
    Arc {
        first: f64,
        count: usize,
        pitch: f64,
    },
}

/// The angles as spans, the one with the most places first: whole turns
/// of equal pitch, whole turns with at most [`GAPS`] of the places
/// missing, three or more equally far apart, and what is left one by one.
pub fn spans(angles: &[f64]) -> Vec<Span> {
    let mut left: Vec<f64> = Vec::new();
    for a in angles {
        if !left.iter().any(|b| near(*a, *b)) {
            left.push(*a);
        }
    }
    let mut out = Vec::new();
    while !left.is_empty() {
        let at = |a: f64| left.iter().position(|b| near(*b, a));
        let len = left.len();
        // (places there, kind: 2 a whole turn, 1 one with gaps, 0 an arc).
        let mut best: (usize, u8, Span, Vec<usize>) = (
            1,
            3,
            Span::Turn {
                first: left[0],
                count: 1,
                missing: Vec::new(),
            },
            vec![0],
        );
        let most = ((len as f64 / (1.0 - GAPS)).floor() as usize).min(720);
        for n in 2..=most.max(2) {
            for &first in &left {
                let hit: Vec<Option<usize>> = (0..n)
                    .map(|k| at(first + TAU * k as f64 / n as f64))
                    .collect();
                let there = hit.iter().flatten().count();
                let whole = there == n;
                if there < 2 || !whole && (there < 3 || (n - there) as f64 > GAPS * n as f64) {
                    continue;
                }
                let kind = if whole { 2 } else { 1 };
                if (there, kind) > (best.0, best.1) || best.1 == 3 {
                    let missing = (0..n).filter(|k| hit[*k].is_none()).collect();
                    best = (
                        there,
                        kind,
                        Span::Turn {
                            first,
                            count: n,
                            missing,
                        },
                        hit.iter().flatten().copied().collect(),
                    );
                }
            }
        }
        if len <= 400 {
            for i in 0..len {
                for j in 0..len {
                    let pitch = (left[j] - left[i]).rem_euclid(TAU);
                    if i == j || pitch > std::f64::consts::PI || at(left[i] - pitch).is_some() {
                        continue;
                    }
                    let mut hit = vec![i];
                    while let Some(k) = at(left[i] + pitch * hit.len() as f64) {
                        if hit.contains(&k) {
                            break;
                        }
                        hit.push(k);
                    }
                    if hit.len() >= 3 && (hit.len(), 0) > (best.0, best.1) {
                        best = (
                            hit.len(),
                            0,
                            Span::Arc {
                                first: left[i],
                                count: hit.len(),
                                pitch,
                            },
                            hit,
                        );
                    }
                }
            }
        }
        let (_, _, span, mut hit) = best;
        out.push(span);
        hit.sort_unstable();
        hit.dedup();
        for i in hit.into_iter().rev() {
            left.remove(i);
        }
    }
    out
}

/// The angles as the spans a row is built of: those of [`spans`], but
/// each place on its own, in rising order, where the spans tell less
/// than the angles do: more than half as many spans as places are equal
/// steps by chance (two of eight holes half a turn apart), and a row of
/// seeds with an angle each says what the row is.
pub fn placed(angles: &[f64]) -> Vec<Span> {
    let found = spans(angles);
    let places: usize = found
        .iter()
        .map(|s| match s {
            Span::Turn { count, missing, .. } => count - missing.len(),
            Span::Arc { count, .. } => *count,
        })
        .sum();
    if found.len() < 2 || 2 * found.len() <= places {
        return found;
    }
    let mut each: Vec<f64> = Vec::new();
    for a in angles {
        if !each.iter().any(|b| near(*a, *b)) {
            each.push(*a);
        }
    }
    each.sort_by(|a, b| a.rem_euclid(TAU).total_cmp(&b.rem_euclid(TAU)));
    each.into_iter()
        .map(|first| Span::Turn {
            first,
            count: 1,
            missing: Vec::new(),
        })
        .collect()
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

    #[test]
    fn spans_are_turns_with_gaps_arcs_and_single_places() {
        let deg = |d: f64| d.to_radians();
        // A bolt circle of 12 with one missing and one moved.
        let bolts: Vec<f64> = [0, 30, 60, 120, 150, 185, 210, 240, 270, 300, 330]
            .iter()
            .map(|d| deg(f64::from(*d)))
            .collect();
        let s = spans(&bolts);
        assert_eq!(
            s[0],
            Span::Turn {
                first: 0.0,
                count: 12,
                missing: vec![3, 6]
            }
        );
        assert_eq!(s.len(), 2);
        assert!(matches!(s[1], Span::Turn { count: 1, .. }));
        // A whole turn stays one, the longest first.
        let full: Vec<f64> = (0..32).map(|k| 0.1 + TAU * k as f64 / 32.0).collect();
        assert_eq!(spans(&full).len(), 1);
        // Five 7 degrees apart, and one elsewhere.
        let mut arc: Vec<f64> = (0..5).map(|k| deg(10.0 + 7.0 * f64::from(k))).collect();
        arc.push(deg(200.0));
        let s = spans(&arc);
        assert!(
            matches!(s[0], Span::Arc { count: 5, pitch, first } if (pitch - deg(7.0)).abs() < 1e-12 && (first - deg(10.0)).abs() < 1e-12)
        );
        assert_eq!(s.len(), 2);
        // Eight with nothing regular but by chance: eight seeds, in order.
        let odd8: Vec<f64> = [0.0, 25.0, 70.0, 110.0, 180.0, 200.0, 275.0, 330.0]
            .iter()
            .map(|d| deg(*d))
            .collect();
        let each = placed(&odd8);
        assert_eq!(each.len(), 8);
        assert!(
            each.iter()
                .all(|s| matches!(s, Span::Turn { count: 1, .. }))
        );
        assert!(matches!(each[2], Span::Turn { first, .. } if (first - deg(70.0)).abs() < 1e-12));
        // The bolt circle stays one ring and the moved one; a whole ring one.
        assert_eq!(placed(&bolts).len(), 2);
        assert_eq!(placed(&full).len(), 1);
        // Nothing regular: each on its own.
        let odd: Vec<f64> = [0.0, 25.0, 70.0, 110.0, 180.0, 200.0, 275.0, 330.0]
            .iter()
            .map(|d| deg(*d))
            .collect();
        assert_eq!(
            spans(&odd)
                .iter()
                .map(|s| match s {
                    Span::Turn { count, missing, .. } => count - missing.len(),
                    Span::Arc { count, .. } => *count,
                })
                .sum::<usize>(),
            8
        );
    }
}
