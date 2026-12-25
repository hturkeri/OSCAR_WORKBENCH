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
        for (n, (brep, piece)) in pieces?.into_iter().enumerate() {
            let left = lab.uids()?;
            let now: Vec<String> = made.iter().filter(|m| left.contains(m)).cloned().collect();
            let before = lab.volumes(&now)?;
            let mark = lab.mark();
            let added = lab
                .feature(
                    &format!("{label} plain {kind} {}", n + 1),
                    json!({"type": "base", "source": info.name, "bodies": [{"name": format!("{label} plain {kind}"), "brep": brep}],
                           "operation": operation, "participants": now}),
                )
                .and_then(|_| {
                    let left = lab.uids()?;
                    let now: Vec<String> = made.iter().filter(|m| left.contains(m)).cloned().collect();
                    lab.volumes(&now)
                });
            let why = match added {
                Ok(after)
                    if ((after - before).abs() - piece.volume).abs() < 0.01 * piece.volume =>
                {
                    r.loose.push(piece);
                    continue;
                }
                Ok(after) => format!("it changes the volume by {:.4} mm3", after - before),
                Err(e) => e,
            };
            lab.back(mark)?;
            r.notes.push(format!(
                "{:.4} mm3 {kind} at ({:.2}, {:.2}, {:.2}) is missing: {why}",
                piece.volume, piece.center[0], piece.center[1], piece.center[2]
            ));
        }
    }
    Ok(())
}
