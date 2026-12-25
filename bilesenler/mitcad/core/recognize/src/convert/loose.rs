// SPDX-License-Identifier: MIT
//! What still differs from the imported body, kept as plain solids.

use serde_json::{Value, json};

use crate::lab::{BodyInfo, Lab};
use crate::plan::lumps::difference;

use super::report::{BodyReport, Loose};

/// What still differs, joined or cut as plain solids.
pub fn loose(
    lab: &mut Lab,
    made: &[String],
    info: &BodyInfo,
    label: &str,
    r: &mut BodyReport,
) -> Result<(), String> {
    let source = [info.uid.clone()];
    for (kind, targets, tools, operation) in [
        ("added", &source[..], made, "join"),
        ("removed", made, &source[..], "cut"),
    ] {
        let mark = lab.mark();
        let pieces = (|| -> Result<Vec<(Value, Loose)>, String> {
            let mut out = Vec::new();
            for l in difference(lab, targets, tools)? {
                // A film between surfaces a few micrometres apart is none.
                if l.volume > 1e-6 * info.volume && l.volume > 2e-4 * l.area {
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
        // All in one feature first, then halves: one boolean of many
        // solids takes a fraction of the time of one boolean each, and so
        // does every later recompute of the design.
        let mut waiting = vec![(0, pieces.len())];
        while let Some((from, to)) = waiting.pop() {
            let batch = &pieces[from..to];
            let (now, _) = alive(lab, made)?;
            let name = if batch.len() == 1 {
                format!("{label} plain {kind} {}", from + 1)
            } else {
                format!("{label} plain {kind} {} to {to}", from + 1)
            };
            let bodies: Vec<Value> = batch
                .iter()
                .map(|(brep, _)| json!({"name": format!("{label} plain {kind}"), "brep": brep}))
                .collect();
            let mark = lab.mark();
            let added = lab
                .feature(
                    &name,
                    json!({"type": "base", "source": info.name, "bodies": bodies,
                           "operation": operation, "participants": now}),
                )
                .and_then(|_| Ok(alive(lab, made)?.1));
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
                    continue;
                }
                Ok(after) => format!("it changes the volume by {:.4} mm3", after - volume),
                Err(e) => e,
            };
            lab.back(mark)?;
            if batch.len() > 1 {
                // The later half is done last, as one by one would.
                let middle = from + batch.len() / 2;
                waiting.push((middle, to));
                waiting.push((from, middle));
                continue;
            }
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
