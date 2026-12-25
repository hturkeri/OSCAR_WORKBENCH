// SPDX-License-Identifier: MIT
//! What the conversion made of each body.

use serde::Serialize;

use crate::geom::Vec3;

#[derive(Debug, Clone, Serialize)]
pub struct Feature {
    pub name: String,
    pub kind: &'static str,
    /// How many round the whole axis.
    pub count: usize,
    pub diameter: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Loose {
    /// `"added"` or `"removed"` material kept as a plain solid.
    pub kind: &'static str,
    pub center: Vec3,
    pub volume: f64,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct BodyReport {
    /// The imported body and its name in the file.
    pub source: String,
    pub source_name: String,
    /// The new body and its name.
    pub body: String,
    pub name: String,
    /// `"parametric"`, `"mixed"` (some material is plain solids) or
    /// `"plain"` (the imported body stays).
    pub result: String,
    pub reason: String,
    pub copies: usize,
    pub features: Vec<Feature>,
    pub loose: Vec<Loose>,
    pub notes: Vec<String>,
    pub volume: f64,
    pub made_volume: f64,
    pub area: f64,
    pub made_area: f64,
    /// Material in only one of the two, as a share of the imported body.
    pub difference: f64,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct Report {
    pub bodies: Vec<BodyReport>,
    pub parameters: usize,
}

impl Report {
    pub fn text(&self) -> String {
        let mut out = String::new();
        let count = |r: &str| {
            self.bodies
                .iter()
                .filter(|b| b.result == r)
                .map(|b| b.copies)
                .sum::<usize>()
        };
        out += &format!(
            "{} parametric, {} partly plain, {} plain; {} parameters\n",
            count("parametric"),
            count("mixed"),
            count("plain"),
            self.parameters
        );
        for b in &self.bodies {
            let copies = if b.copies > 1 {
                format!(" x{}", b.copies)
            } else {
                String::new()
            };
            out += &format!("{}{copies} ({}): {}", b.name, b.source_name, b.result);
            if b.result != "plain" {
                out += &format!(
                    ", volume {:.4} of {:.4} mm3, difference {:.2e}",
                    b.made_volume, b.volume, b.difference
                );
            }
            out += "\n";
            if !b.reason.is_empty() {
                out += &format!("  {}\n", b.reason);
            }
            for f in &b.features {
                let d = f
                    .diameter
                    .map(|d| format!(", diameter {d:.4} mm"))
                    .unwrap_or_default();
                out += &format!("  {}: {} x{}{d}\n", f.name, f.kind, f.count);
            }
            for l in &b.loose {
                let c = l.center;
                out += &format!(
                    "  plain solid ({}): {:.4} mm3 at ({:.2}, {:.2}, {:.2})\n",
                    l.kind, l.volume, c[0], c[1], c[2]
                );
            }
            for n in &b.notes {
                out += &format!("  note: {n}\n");
            }
        }
        out
    }
}
