// SPDX-License-Identifier: MIT
//! What still differs from the imported body, kept as plain solids.

use std::time::Instant;

use serde_json::{Value, json};

use crate::lab::{BodyInfo, Lab};
use crate::plan::lumps::difference;

use super::report::{BodyReport, Loose};

/// Several leftovers in one feature may take this many times as long as
/// one by one before no more are put together.
const SLOWER: f64 = 1.5;

/// The least share of the body's volume a piece has to be kept.
const LEAST: f64 = 1e-6;

/// The share of the body's volume under which a side of the difference
/// has no piece: pieces are kept from 1e-6 of it.
const NONE: f64 = 2e-7;

/// What still differs, joined or cut as plain solids. `sides`: the
/// material only the made body has and that only the imported one has,
/// where the check measured them: a side that has none is not looked for
/// (each is a boolean of the two whole bodies).
pub fn loose(
    lab: &mut Lab,
    made: &[String],
    info: &BodyInfo,
    label: &str,
    r: &mut BodyReport,
    sides: Option<[f64; 2]>,
) -> Result<(), String> {
    let source = [info.uid.clone()];
    // A sector is cut last from the whole ring, after the plain solids
    // too: one that lies on the sector's planes is a boolean of faces on
    // faces after it, which the kernel tries again and again (a hundred
    // times the time), and none before it.
    let mut sector = lab.feature_named(&format!("{label} sector plane"))?;
    for (kind, targets, tools, operation) in [
        ("added", &source[..], made, "join"),
        ("removed", made, &source[..], "cut"),
    ] {
        // Less than a fifth of the least a piece must have to be kept:
        // there is none on this side.
        let side = sides.map(|s| if kind == "added" { s[1] } else { s[0] });
        if side.is_some_and(|v| v < NONE * info.volume) {
            crate::convert::trace(&format!("  nothing {kind}: no boolean"));
            continue;
        }
        let mark = lab.mark();
        let pieces = (|| -> Result<Vec<(Value, Loose)>, String> {
            let mut out = Vec::new();
            for l in difference(lab, targets, tools)? {
                // A film between surfaces a few micrometres apart is none.
                if l.volume > LEAST * info.volume && l.volume > 2e-4 * l.area {
                    out.push((
                        lab.freeze(&l.uid)?,
                        Loose {
                            kind,
                            center: l.center,
                            volume: l.volume,
                        },
                    ));
                }
            }
            Ok(out)
        })();
        lab.back(mark)?;
        let pieces = pieces?;
        if pieces.is_empty() {
            continue;
        }
        let mut volume = alive(lab, made)?.1;
        // Several in one feature: one boolean of many solids mostly takes
        // a fraction of the time of one boolean each, and so does every
        // later recompute of the design. Mostly: so one alone first, then
        // twice as many each time while that is no slower than one by one,
        // and one by one from where it is, or where several fail.
        let (mut at, mut size) = (0, 1);
        let (mut alone, mut singly) = (f64::INFINITY, 0);
        while at < pieces.len() {
            let to = pieces.len().min(at + if at < singly { 1 } else { size });
            let batch = &pieces[at..to];
            let (now, _) = alive(lab, made)?;
            let name = if batch.len() == 1 {
                format!("{label} plain {kind} {}", at + 1)
            } else {
                format!("{label} plain {kind} {} to {to}", at + 1)
            };
            let bodies: Vec<Value> = batch
                .iter()
                .map(|(brep, _)| json!({"name": format!("{label} plain {kind}"), "brep": brep}))
                .collect();
            let (mark, started) = (lab.mark(), Instant::now());
            let def = json!({"type": "base", "source": info.name, "bodies": bodies,
                             "operation": operation, "participants": now});
            let added = match &sector {
                Some(uid) => lab.feature_before(&name, def, uid),
                None => lab.feature(&name, def),
            }
            .and_then(|_| Ok(alive(lab, made)?.1));
            let took = started.elapsed().as_secs_f64();
            let sum: f64 = batch.iter().map(|p| p.1.volume).sum();
            // Each piece must change the volume by its own within 1 %:
            // several at once are held to the smallest of them.
            let least = batch
                .iter()
                .map(|p| p.1.volume)
                .fold(f64::INFINITY, f64::min);
            let why = match added {
                Ok(after) if ((after - volume).abs() - sum).abs() < 0.01 * least => {
                    volume = after;
                    r.loose.extend(batch.iter().map(|p| p.1.clone()));
                    at = to;
                    if batch.len() == 1 {
                        alone = alone.min(took);
                        size = size.max(2);
                    } else if took <= SLOWER * alone * batch.len() as f64 {
                        size = 2 * batch.len();
                    } else {
                        singly = pieces.len();
                    }
                    continue;
                }
                Ok(after) => format!("it changes the volume by {:.4} mm3", after - volume),
                Err(e) => e,
            };
            lab.back(mark)?;
            if sector.take().is_some() {
                // Not before the sector: after it then, as ever.
                continue;
            }
            if batch.len() > 1 {
                // One of them does not go in: these one by one, to know
                // which.
                singly = singly.max(to);
                size = 2;
                continue;
            }
            at = to;
            let piece = &batch[0].1;
            r.notes.push(format!(
                "{:.4} mm3 {kind} at ({:.2}, {:.2}, {:.2}) is missing: {why}",
                piece.volume, piece.center[0], piece.center[1], piece.center[2]
            ));
        }
    }
    Ok(())
}

/// Those of the bodies that are still there, and their volume.
fn alive(lab: &mut Lab, made: &[String]) -> Result<(Vec<String>, f64), String> {
    let left = lab.uids()?;
    let now: Vec<String> = made.iter().filter(|m| left.contains(m)).cloned().collect();
    let volume = lab.volumes(&now)?;
    Ok((now, volume))
}
