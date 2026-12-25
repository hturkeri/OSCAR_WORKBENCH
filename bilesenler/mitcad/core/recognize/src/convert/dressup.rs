// SPDX-License-Identifier: MIT
//! Fillets where the roundings were taken off.

use std::time::{Duration, Instant};

use serde_json::json;

use crate::geom::LINEAR;
use crate::lab::{BodyInfo, Lab};
use crate::plan::{self, Plan};

use super::report::{BodyReport, Dressup, Feature};
use super::trace;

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
    let mut radii: Vec<f64> = Vec::new();
    for x in &plan.roundings {
        if x.1 > LINEAR && !radii.iter().any(|q| (q - x.1).abs() < LINEAR) {
            radii.push(x.1);
        }
    }
    // The small ones first: they are the likelier and the quicker.
    radii.sort_by(f64::total_cmp);
    // Those of unknown radius at last, in one: its radius from the volume.
    let mut guesses: Vec<f64> = plan
        .roundings
        .iter()
        .map(|x| -x.1)
        .filter(|g| *g > LINEAR)
        .collect();
    guesses.sort_by(f64::total_cmp);
    if let Some(g) = guesses.get(guesses.len() / 2) {
        radii.push(-g);
    }
    let started = Instant::now();
    // The rounding faces of a radius (all of unknown radius are one).
    let faces = |own: f64| {
        plan.roundings
            .iter()
            .filter(|x| {
                if own < 0.0 {
                    x.1 < 0.0
                } else {
                    (x.1 - own).abs() < LINEAR
                }
            })
            .count()
    };
    for (k, own) in radii.iter().enumerate() {
        let radius = own.abs();
        // Fillets of a large body can take minutes each.
        if started.elapsed() > FILLETS || lab.out_of_time() {
            r.notes.push(format!(
                "roundings of {radius:.3} mm: not tried, the others took too long"
            ));
            r.dressups.push(Dressup {
                not_tried: true,
                ..dressup(radius, 0, faces(*own), ": the others took too long")
            });
            continue;
        }
        let shape = lab.shape(body)?;
        let mut edges: Vec<&str> = Vec::new();
        let same = |x: f64| {
            if *own < 0.0 {
                x < 0.0
            } else {
                (x - own).abs() < LINEAR
            }
        };
        for (_, _, lo, hi) in plan.roundings.iter().filter(|x| same(x.1)) {
            // The edge that goes where the strip goes.
            let off = |e: &crate::geom::Edge| {
                (0..3)
                    .map(|i| (e.min[i] - lo[i]).abs().max((e.max[i] - hi[i]).abs()))
                    .fold(0.0, f64::max)
            };
            let hit = shape
                .edges
                .iter()
                .filter(|e| !e.seam() && e.length > 2.0 * radius && off(e) < 2.5 * radius)
                .min_by(|a, b| off(a).total_cmp(&off(b)));
            if let Some(e) = hit
                && !edges.contains(&e.name.as_str())
            {
                edges.push(&e.name);
            }
        }
        // The same edges of all in a row.
        let keys: Vec<String> = edges.iter().map(|e| first_of_row(e)).collect();
        for e in &shape.edges {
            if !e.seam()
                && !edges.contains(&e.name.as_str())
                && keys.contains(&first_of_row(&e.name))
            {
                edges.push(&e.name);
            }
        }
        if edges.is_empty() {
            r.notes
                .push(format!("roundings of {radius:.3} mm: no edge found"));
            r.dressups
                .push(dressup(radius, 0, faces(*own), ": no edge found"));
            continue;
        }
        let sharp = lab.volume(body)?;
        let mark = lab.mark();
        let parameter = format!("{label}_Fillet{}", k + 1);
        let value = |lab: &mut Lab, radius: f64| {
            lab.run(json!({"cmd": "add_parameter", "name": parameter, "expression": format!("{} mm", plan::tidy(radius)),
                           "group": label, "comment": "radius of the fillets"}))
        };
        let fillet = |lab: &mut Lab, name: &str, edges: &[&str]| -> Result<f64, String> {
            lab.feature(
                &format!("{label} fillets {name}"),
                json!({"type": "fillet", "body": body, "edges": edges, "radius": parameter}),
            )?;
            lab.volume(body)
        };
        let nearer =
            |now: f64, before: f64| (now - info.volume).abs() < (before - info.volume).abs();
        let mut why = String::new();
        // Together where the body is small: fillets that meet need each other.
        let large = shape.edges.len() > LARGE;
        trace(&format!(
            "  fillets of {radius}: {} edges, the body has {}",
            edges.len(),
            shape.edges.len()
        ));
        if !large || *own < 0.0 {
            value(lab, radius)?;
            let mut made = fillet(lab, &format!("{}", k + 1), &edges);
            if *own < 0.0 {
                // What a rounding takes grows with the square of its radius.
                let wanted = info.volume - sharp;
                let mut radius = radius;
                for _ in 0..4 {
                    let Ok(v) = made else { break };
                    let step = (wanted / (v - sharp)).max(0.0).sqrt();
                    if !(0.05..20.0).contains(&step) || (step - 1.0).abs() < 1e-4 {
                        break;
                    }
                    radius *= step;
                    lab.back(mark)?;
                    value(lab, radius)?;
                    made = fillet(lab, &format!("{}", k + 1), &edges);
                }
            }
            match made {
                Ok(after) if nearer(after, sharp) => {
                    r.features.push(fillet_feature(&parameter, edges.len()));
                    r.dressups.push(dressup(radius, edges.len(), 0, ""));
                    continue;
                }
                Ok(_) => {}
                Err(e) => why = format!(": {e}"),
            }
            lab.back(mark)?;
        }
        if *own < 0.0 {
            r.notes
                .push(format!("roundings of about {radius:.3} mm stay sharp{why}"));
            r.dressups.push(dressup(radius, 0, edges.len(), &why));
            continue;
        }
        // One edge of each row first: where that takes no fillet, the
        // others of the row do not either, and many at once fail slowly.
        let mut rows: Vec<(String, Vec<&str>)> = Vec::new();
        for e in &edges {
            let key = first_of_row(e);
            match rows.iter_mut().find(|x| x.0 == key) {
                Some(x) => x.1.push(e),
                None => rows.push((key, vec![e])),
            }
        }
        let all = edges.len();
        value(lab, radius)?;
        let ready = lab.mark();
        let mut good = Vec::new();
        for (key, row) in rows {
            if started.elapsed() > FILLETS || lab.out_of_time() {
                why = ": the others took too long".to_owned();
                break;
            }
            // On a large body one by one: a failure of many edges takes it
            // minutes to explain.
            let tried = if large { row.len() } else { 1 };
            let mut can = Vec::new();
            for e in &row[..tried] {
                if started.elapsed() > FILLETS || lab.out_of_time() {
                    why = ": the others took too long".to_owned();
                    break;
                }
                let made = fillet(lab, "trial", &[e]);
                lab.back(ready)?;
                match made {
                    Ok(after) if nearer(after, sharp) => can.push(*e),
                    Ok(_) => {}
                    Err(e) => why = format!(": {e}"),
                }
                if can.is_empty() {
                    break;
                }
            }
            if !can.is_empty() {
                good.push((key, if large { can } else { row }));
            }
        }
        lab.back(mark)?;
        rows = good;
        edges = rows.iter().flat_map(|x| x.1.iter().copied()).collect();
        trace(&format!(
            "  fillets of {radius}: {} of {all} edges in {} rows can",
            edges.len(),
            rows.len()
        ));
        if edges.is_empty() {
            r.notes
                .push(format!("roundings of {radius:.3} mm stay sharp{why}"));
            r.dressups.push(dressup(radius, 0, all, &why));
            continue;
        }
        value(lab, radius)?;
        let (mut now, mut count) = (sharp, 0);
        for (n, (_, row)) in rows.iter().enumerate() {
            if started.elapsed() > FILLETS || lab.out_of_time() {
                why = ": the others took too long".to_owned();
                break;
            }
            let name = format!("{}.{}", k + 1, n + 1);
            let mark = lab.mark();
            match fillet(lab, &name, row) {
                Ok(after) if nearer(after, now) => (now, count) = (after, count + row.len()),
                other => {
                    lab.back(mark)?;
                    if let Err(e) = other {
                        why = format!(": {e}");
                    }
                }
            }
        }
        trace(&format!(
            "  fillets of {radius}: {count} of {} edges made",
            edges.len()
        ));
        if count > 0 {
            r.features.push(fillet_feature(&parameter, count));
            r.dressups.push(dressup(radius, count, all - count, &why));
            if count < all {
                let left = all - count;
                r.notes.push(format!(
                    "roundings of {radius:.3} mm: {left} edges stay sharp{why}"
                ));
            }
            continue;
        }
        lab.back(mark)?;
        r.notes
            .push(format!("roundings of {radius:.3} mm stay sharp{why}"));
        r.dressups.push(dressup(radius, 0, all, &why));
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

/// How long the fillets of a body may take before no more are tried.
pub const FILLETS: Duration = Duration::from_secs(150);
/// A body of more edges takes minutes to explain why many fillets fail.
pub const LARGE: usize = 200;

/// An edge's name without the places in a pattern: the same for the edges
/// of all in a row.
pub fn first_of_row(name: &str) -> String {
    let mut out = name.split('#').next().unwrap_or_default().to_owned();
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
