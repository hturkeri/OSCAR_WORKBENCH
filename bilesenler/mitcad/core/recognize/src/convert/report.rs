// SPDX-License-Identifier: MIT
//! What the conversion made of each body.

use serde::Serialize;

use crate::geom::Vec3;
use crate::lab::Phase;

/// The report's form: 2 since features tell their tier and bodies their
/// base, fallbacks, dress-ups and times. Fields are only added.
pub const VERSION: u32 = 2;

#[derive(Debug, Clone, Serialize)]
pub struct Feature {
    pub name: String,
    pub kind: &'static str,
    /// How many round the whole axis.
    pub count: usize,
    pub diameter: Option<f64>,
    /// `"exact"`: dimensioned sketches and named values;
    /// `"undimensioned"`: a sketch of it was made without its dimensions,
    /// the solver refused them. (`"approximate"` and `"frozen"` are kept
    /// for tools that are near the lump, or a stored solid as the seed.)
    pub tier: &'static str,
    /// The parameters it made.
    pub parameters: Vec<String>,
    /// The kinds of the features it made, in the timeline's order.
    pub features: Vec<String>,
    /// The share of a lump the tool's trial missed; 0 where none measured.
    pub miss: f64,
    /// `"trial"`: the tool made its lump in a trial; `"body"`: kept
    /// because it brought the whole body nearer to the imported one.
    pub verified: &'static str,
}

/// Something that was not made as it should be.
#[derive(Debug, Clone, Serialize)]
pub struct Fallback {
    /// What: lumps, a row, a sketch.
    pub what: String,
    /// What became of it: `"plain solid"`, `"left out"`, `"undimensioned"`.
    pub to: &'static str,
    pub why: String,
}

/// Roundings of one size and what became of them.
#[derive(Debug, Clone, Serialize)]
pub struct Dressup {
    /// `"fillet"`.
    pub kind: &'static str,
    /// The radius, mm; a guess where the faces do not tell it.
    pub size: f64,
    /// Edges that took it, and edges (where none was found: faces) left
    /// sharp.
    pub made: usize,
    pub left: usize,
    /// The time for dress-ups was over before these.
    pub not_tried: bool,
    pub reason: String,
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
    /// `"turned"`, or `"none"` where no base was found.
    pub base: &'static str,
    /// What fell back to something lesser, and why.
    pub fallbacks: Vec<Fallback>,
    pub dressups: Vec<Dressup>,
    /// The share of the body its features make: 1 less the plain solids.
    pub parametric_share: f64,
    /// How long the body took, and where.
    pub seconds: f64,
    pub phases: Vec<Phase>,
    /// The seconds it was given (0: no limit), and whether they were over
    /// before it was done: `fallbacks` and `dressups` then tell what it
    /// did not get, `reason` why it stays as imported.
    pub budget: f64,
    pub out_of_time: bool,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct Report {
    pub bodies: Vec<BodyReport>,
    pub parameters: usize,
    pub version: u32,
    pub seconds: f64,
    /// What was done for all bodies together: reading them, taking the
    /// imported ones out.
    pub phases: Vec<Phase>,
    /// The seconds the conversion was given (0: no limit).
    pub budget: f64,
    /// How many documents planned the bodies side by side (1: one, which
    /// also built them). With more, the bodies' seconds add up to more
    /// than the conversion took.
    pub jobs: usize,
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
