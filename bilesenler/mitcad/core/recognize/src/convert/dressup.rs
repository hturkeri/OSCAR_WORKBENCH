// SPDX-License-Identifier: MIT
//! Fillets where the roundings were taken off: on the edges that stand
//! where each rounding was, between the same two walls.

use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

use serde_json::json;

use crate::geom::{LINEAR, Shape};
use crate::lab::{BodyInfo, Lab};
use crate::plan::dressup_off::{Sharp, alike, outside, references, standing, whole};
use crate::plan::{self, Plan};

use super::report::{BodyReport, Dressup, Feature};
use super::trace;

/// The roundings of one radius: the sharp edges where they were.
struct Group<'p> {
    /// The radius; less than 0: a guess.
    own: f64,
    sharp: Vec<&'p Sharp>,
    /// Rounding faces of the radius without any sharp edge.
    bare: usize,
}

impl Group<'_> {
    fn is(&self, radius: f64) -> bool {
        if self.own < 0.0 {
            radius < 0.0 && (radius - self.own).abs() < 0.02 * self.own.abs()
        } else {
            (radius - self.own).abs() < LINEAR
        }
    }
    /// The edges of the body to round, how many of the sharp edges have
    /// none, and how many are rounded already (a row's own fillet).
    fn edges(&self, shape: &Shape) -> (Vec<usize>, usize, usize) {
        let (mut edges, mut none, mut done) = (Vec::new(), 0, 0);
        let same = |a: &Sharp, b: &Sharp| {
            (alike(&a.sides[0], &b.sides[0]) && alike(&a.sides[1], &b.sides[1]))
                || (alike(&a.sides[0], &b.sides[1]) && alike(&a.sides[1], &b.sides[0]))
        };
        for s in &self.sharp {
            // The body's edge may be parted otherwise than the file's:
            // all the sharp edges between the same two walls are one.
            let mut all = (*s).clone();
            for t in self.sharp.iter().filter(|t| same(s, t)) {
                for i in 0..3 {
                    all.min[i] = all.min[i].min(t.min[i]);
                    all.max[i] = all.max[i].max(t.max[i]);
                }
            }
            let hit: Vec<usize> = standing(shape, &all)
                .into_iter()
                .filter(|&e| {
                    let e = &shape.edges[e];
                    (0..3).all(|i| e.min[i] < s.max[i] + 0.05 && s.min[i] < e.max[i] + 0.05)
                })
                .collect();
            if hit.is_empty() {
                if rounded(shape, s, self.own.abs()) {
                    done += 1;
                } else {
                    none += 1;
                }
            }
            for e in hit {
                if !edges.contains(&e) {
                    edges.push(e);
                }
            }
        }
        (edges, none, done)
    }
}

/// Whether a fillet's face is where the sharp edge was.
fn rounded(shape: &Shape, s: &Sharp, radius: f64) -> bool {
    let m = 1.5 * radius + 0.05;
    let (lo, hi) = (s.min.map(|v| v - m), s.max.map(|v| v + m));
    shape.faces.iter().any(|f| {
        f.name.contains(":fillet(")
            && outside(f.min, f.max, lo, hi) <= 0.0
            && outside(s.min, s.max, f.min.map(|v| v - m), f.max.map(|v| v + m)) <= 0.0
    })
}

/// Rounds the edges where the roundings were, those of one radius with one
/// parameter; kept where it brings the body nearer to the imported one.
pub fn fillets(
    lab: &mut Lab,
    body: &str,
    info: &BodyInfo,
    plan: &Plan,
    label: &str,
    r: &mut BodyReport,
) -> Result<(), String> {
    let mut groups: Vec<Group> = Vec::new();
    for x in &plan.roundings {
        let at = match groups.iter().position(|g| g.is(x.radius)) {
            Some(at) => at,
            None => {
                groups.push(Group {
                    own: x.radius,
                    sharp: Vec::new(),
                    bare: 0,
                });
                groups.len() - 1
            }
        };
        groups[at].sharp.extend(&x.sharp);
        groups[at].bare += usize::from(x.sharp.is_empty());
    }
    // The small ones first: they are the likelier and the quicker. Those
    // of unknown radius at last: their radii from the volume.
    groups.sort_by(|a, b| {
        (a.own < 0.0)
            .cmp(&(b.own < 0.0))
            .then(a.own.abs().total_cmp(&b.own.abs()))
    });
    let started = Instant::now();
    let budget = budget();
    let nearer = |now: f64, before: f64| (now - info.volume).abs() < (before - info.volume).abs();
    let mut guessed: Vec<(usize, String)> = Vec::new();
    let mut number = 0;
    for (k, group) in groups.iter().enumerate() {
        let radius = plan::tidy(group.own.abs());
        if group.sharp.is_empty() {
            // Corners between roundings come back with them; alone they
            // have no edge to go on.
            if groups.iter().all(|g| g.sharp.is_empty()) {
                r.notes
                    .push(format!("roundings of {radius:.3} mm: no edge found"));
                r.dressups
                    .push(dressup(radius, 0, group.bare, ": no edge found"));
            }
            continue;
        }
        // Fillets of a large body can take minutes each.
        if started.elapsed() > budget {
            r.notes.push(format!(
                "roundings of {radius:.3} mm: not tried, the others took too long"
            ));
            r.dressups.push(Dressup {
                not_tried: true,
                ..dressup(radius, 0, group.sharp.len(), ": the others took too long")
            });
            continue;
        }
        let shape = lab.shape(body)?;
        let (edges, none, done) = group.edges(&shape);
        trace(&format!(
            "  fillets of {radius}: {} sharp edges, {} edges stand there, {none} have none, {done} are rounded; the body has {}",
            group.sharp.len(),
            edges.len(),
            shape.edges.len()
        ));
        if edges.is_empty() {
            if none > 0 {
                r.notes
                    .push(format!("roundings of {radius:.3} mm: no edge found"));
            }
            if none + done > 0 {
                r.dressups.push(dressup(
                    radius,
                    done,
                    none,
                    if none > 0 { ": no edge found" } else { "" },
                ));
            }
            continue;
        }
        number += 1;
        let parameter = format!("{label}_Fillet{number}");
        if group.own < 0.0 {
            guessed.push((k, parameter));
            continue;
        }
        let sharp = lab.volume(body)?;
        let mark = lab.mark();
        lab.run(
            json!({"cmd": "add_parameter", "name": parameter, "expression": format!("{radius} mm"),
                       "group": label, "comment": "radius of the fillets"}),
        )?;
        let fillet = |lab: &mut Lab, name: &str, edges: &[usize]| -> Result<f64, String> {
            lab.feature(
                &format!("{label} fillets {name}"),
                json!({"type": "fillet", "body": body, "edges": references(&shape, edges), "radius": parameter}),
            )?;
            lab.volume(body)
        };
        let mut why = String::new();
        // All in one where that works: fillets that meet need each other.
        match fillet(lab, &format!("{number}"), &edges) {
            Ok(after) if nearer(after, sharp) => {
                r.features.push(fillet_feature(&parameter, edges.len()));
                r.dressups
                    .push(dressup(radius, edges.len() + done, none, ""));
                if none > 0 {
                    r.notes.push(format!(
                        "roundings of {radius:.3} mm: {none} edges stay sharp: no edge found"
                    ));
                }
                continue;
            }
            Ok(_) => lab.back(mark + 1)?,
            Err(e) => why = format!(": {e}"),
        }
        // Else the same edge of all in a row together, row after row.
        let mut rows: Vec<(String, Vec<usize>)> = Vec::new();
        for &e in &edges {
            let key = first_of_row(&shape.edges[e].name);
            match rows.iter_mut().find(|x| x.0 == key) {
                Some(x) => x.1.push(e),
                None => rows.push((key, vec![e])),
            }
        }
        let (mut now, mut count) = (sharp, 0);
        if rows.len() > 1 {
            for (n, (_, row)) in rows.iter().enumerate() {
                if started.elapsed() > budget {
                    why = ": the others took too long".to_owned();
                    break;
                }
                let mark = lab.mark();
                match fillet(lab, &format!("{number}.{}", n + 1), row) {
                    Ok(after) if nearer(after, now) => (now, count) = (after, count + row.len()),
                    Ok(_) => lab.back(mark)?,
                    Err(e) => why = format!(": {e}"),
                }
            }
        }
        trace(&format!(
            "  fillets of {radius}: {count} of {} edges made in {} rows",
            edges.len(),
            rows.len()
        ));
        let left = edges.len() - count + none;
        if count > 0 {
            r.features.push(fillet_feature(&parameter, count));
            r.dressups.push(dressup(radius, count + done, left, &why));
            if left > 0 {
                r.notes.push(format!(
                    "roundings of {radius:.3} mm: {left} edges stay sharp{why}"
                ));
            }
            continue;
        }
        lab.back(mark)?;
        number -= 1;
        r.notes
            .push(format!("roundings of {radius:.3} mm stay sharp{why}"));
        r.dressups.push(dressup(radius, done, left, &why));
    }
    if guessed.is_empty() {
        return Ok(());
    }
    // Radii the faces did not tell: the guesses, all larger or smaller by
    // one factor until the volume is the imported body's. What a rounding
    // takes grows with the square of its radius.
    let shape = lab.shape(body)?;
    let sharp = lab.volume(body)?;
    let wanted = info.volume - sharp;
    let mark = lab.mark();
    let mut factor = 1.0;
    let mut out: Vec<usize> = Vec::new();
    let mut why = String::new();
    let mut last = None;
    for _ in 0..6 {
        if started.elapsed() > budget {
            why = ": the others took too long".to_owned();
            break;
        }
        lab.back(mark)?;
        let mut failed = false;
        for (k, parameter) in &guessed {
            if out.contains(k) {
                continue;
            }
            let group = &groups[*k];
            let (edges, _, _) = group.edges(&shape);
            let radius = plan::tidy(group.own.abs() * factor);
            let at = lab.mark();
            lab.run(json!({"cmd": "add_parameter", "name": parameter, "expression": format!("{radius} mm"),
                           "group": label, "comment": "radius of the fillets, from the volume"}))?;
            if let Err(e) = lab.feature(
                &format!("{label} fillets {}", parameter.rsplit("Fillet").next().unwrap_or_default()),
                json!({"type": "fillet", "body": body, "edges": references(&shape, &edges), "radius": parameter}),
            ) {
                lab.back(at)?;
                why = format!(": {e}");
                // Without it from the start: the others' share changes.
                if last.is_some() || factor == 1.0 {
                    out.push(*k);
                }
                failed = true;
                break;
            }
        }
        if failed {
            if factor != 1.0 {
                // The step went too far for one of them: keep the last.
                factor = last.unwrap_or(1.0);
                last = None;
                if out.len() == guessed.len() {
                    break;
                }
            }
            continue;
        }
        let v = lab.volume(body)?;
        let step = (wanted / (v - sharp)).max(0.0).sqrt();
        trace(&format!(
            "  fillets of unknown radius: factor {factor:.5}, volume {v:.4}, step {step:.5}"
        ));
        if last == Some(factor) || !(0.05..20.0).contains(&step) || (step - 1.0).abs() < 1e-4 {
            last = Some(factor);
            break;
        }
        last = Some(factor);
        factor *= step;
    }
    let made = last.is_some() && lab.volume(body).is_ok_and(|v| nearer(v, sharp));
    if !made {
        lab.back(mark)?;
    }
    for (k, parameter) in &guessed {
        let group = &groups[*k];
        let (edges, none, done) = group.edges(&shape);
        let radius = plan::tidy(group.own.abs() * factor);
        if made && !out.contains(k) {
            r.features.push(fillet_feature(parameter, edges.len()));
            r.dressups
                .push(dressup(radius, edges.len() + done, none, ""));
        } else {
            r.notes
                .push(format!("roundings of about {radius:.3} mm stay sharp{why}"));
            r.dressups
                .push(dressup(radius, done, edges.len() + none, &why));
        }
    }
    Ok(())
}

fn fillet_feature(parameter: &str, count: usize) -> Feature {
    Feature {
        name: parameter.to_owned(),
        kind: "fillet",
        count,
        diameter: None,
        tier: "exact",
        parameters: vec![parameter.to_owned()],
        features: vec!["fillet".to_owned()],
        miss: 0.0,
        verified: "body",
    }
}

/// `why` as the notes have it, after a colon.
fn dressup(radius: f64, made: usize, left: usize, why: &str) -> Dressup {
    Dressup {
        kind: "fillet",
        size: radius,
        made,
        left,
        not_tried: false,
        reason: why.trim_start_matches(": ").to_owned(),
    }
}

/// How long the fillets of a body may take before no more are tried,
/// where nothing else is asked for.
pub const FILLETS: u64 = 150;

static SECONDS: AtomicU64 = AtomicU64::new(FILLETS);

/// Sets how long the fillets of a body may take (seconds).
pub fn set_fillet_seconds(seconds: u64) {
    SECONDS.store(seconds, Ordering::Relaxed);
}

/// The time the fillets of a body may take: what was set, else the
/// environment's `MITCAD_RECOGNIZE_FILLET_SECONDS`, else 150 s.
pub fn budget() -> Duration {
    let set = SECONDS.load(Ordering::Relaxed);
    let asked = std::env::var("MITCAD_RECOGNIZE_FILLET_SECONDS")
        .ok()
        .and_then(|v| v.parse::<u64>().ok());
    Duration::from_secs(if set != FILLETS {
        set
    } else {
        asked.unwrap_or(set)
    })
}

/// An edge's name without the places in a pattern: the same for the edges
/// of all in a row.
pub fn first_of_row(name: &str) -> String {
    let mut out = whole(name).to_owned();
    while let Some(at) = out.find(":inst") {
        let start = out[..at]
            .rfind(|c: char| !c.is_ascii_alphanumeric())
            .map_or(0, |i| i + 1);
        let Some(open) = out[at..].find('(').map(|i| i + at) else {
            break;
        };
        let mut depth = 0;
        let close = out[open..].char_indices().find(|(_, c)| {
            depth += i32::from(*c == '(') - i32::from(*c == ')');
            depth == 0
        });
        let Some((close, _)) = close else { break };
        out = format!(
            "{}{}{}",
            &out[..start],
            &out[open + 1..open + close],
            &out[open + close + 1..]
        );
    }
    // The two faces in one order.
    if let Some((a, b)) = out
        .strip_prefix("E{")
        .and_then(|x| x.strip_suffix('}'))
        .and_then(|x| x.split_once('|'))
        && a > b
    {
        out = format!("E{{{b}|{a}}}");
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_edge_of_a_row_is_known_by_the_first() {
        let first = first_of_row("E{F10:side(c5[c3,c7])|F4:side(c3)}");
        assert_eq!(
            first_of_row("E{F11:inst3(F10:side(c5[c3,c7]))|F4:side(c3)}#1"),
            first
        );
        assert_ne!(
            first_of_row("E{F11:inst3(F10:side(c8[c3,c7]))|F4:side(c3)}"),
            first
        );
    }
}
