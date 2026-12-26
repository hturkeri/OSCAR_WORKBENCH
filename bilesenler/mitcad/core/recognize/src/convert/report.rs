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

/// A row of a feature that is itself made of rows (a turned group).
#[derive(Debug, Clone, Serialize)]
pub struct Part {
    /// The feature it is a row of, and its own name.
    pub of: String,
    pub name: String,
    pub kind: &'static str,
    /// How many in each one of the feature.
    pub count: usize,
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
    /// `"fillet"`, `"chamfer"` or `"bead"`.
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
    /// The rows of the features that are made of rows (turned groups).
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub parts: Vec<Part>,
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
    /// What became of the imported bodies that were converted:
    /// `"deleted"` with their feature, `"removed"` by a feature at the end
    /// of the timeline (bodies of the same file stay, or there was no
    /// time to compute the design again), `"kept"` (asked for, or nothing
    /// was converted).
    pub imported: &'static str,
    /// The seconds the conversion was given (0: no limit).
    pub budget: f64,
    /// How many documents planned the bodies side by side (1: one, which
    /// also built them). With more, the bodies' seconds add up to more
    /// than the conversion took.
    pub jobs: usize,
}

/// Plain solids of a kind listed one by one in the text; more are summed.
const LISTED: usize = 4;

impl Report {
    /// The report in words: a line for all, then every body with its
    /// features (and their tier), what fell back and why, the plain
    /// solids, the notes, the difference in volume and the seconds.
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
            "{} parametric, {} partly plain, {} plain; {} parameters; {} features, {} plain solids; {:.1} s",
            count("parametric"),
            count("mixed"),
            count("plain"),
            self.parameters,
            self.bodies.iter().map(|b| b.features.len()).sum::<usize>(),
            self.bodies.iter().map(|b| b.loose.len()).sum::<usize>(),
            self.seconds
        );
        if self.budget > 0.0 {
            out += &format!(" of {:.0} s", self.budget);
        }
        let late = self.bodies.iter().filter(|b| b.out_of_time).count();
        if late > 0 {
            out += &format!("; the time was not enough for {late} bodies");
        }
        out += "\n";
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
            out += &format!(", {:.1} s\n", b.seconds);
            if !b.reason.is_empty() {
                out += &format!("  {}\n", b.reason);
            }
            for f in &b.features {
                let d = f
                    .diameter
                    .map(|d| format!(", diameter {d:.4} mm"))
                    .unwrap_or_default();
                let tier = if f.tier.is_empty() {
                    String::new()
                } else {
                    format!(" [{}]", f.tier)
                };
                out += &format!("  {}: {} x{}{d}{tier}\n", f.name, f.kind, f.count);
                for p in b.parts.iter().filter(|p| p.of == f.name) {
                    out += &format!("    {}: {} x{} in each\n", p.name, p.kind, p.count);
                }
            }
            for f in &b.fallbacks {
                out += &format!("  fell back: {} -> {}: {}\n", f.what, f.to, f.why);
            }
            for kind in ["added", "removed"] {
                let of: Vec<&Loose> = b.loose.iter().filter(|l| l.kind == kind).collect();
                let listed = if of.len() > LISTED + 1 {
                    LISTED
                } else {
                    of.len()
                };
                for l in &of[..listed] {
                    let c = l.center;
                    out += &format!(
                        "  plain solid ({}): {:.4} mm3 at ({:.2}, {:.2}, {:.2})\n",
                        l.kind, l.volume, c[0], c[1], c[2]
                    );
                }
                if of.len() > listed {
                    out += &format!(
                        "  plain solids ({kind}): {} more, {:.4} mm3 together\n",
                        of.len() - listed,
                        of[listed..].iter().map(|l| l.volume).sum::<f64>()
                    );
                }
            }
            for n in &b.notes {
                out += &format!("  note: {n}\n");
            }
            if b.out_of_time && b.budget > 0.0 {
                out += &format!(
                    "  time: its {:.0} s were not enough, {:.0} % of it is features\n",
                    b.budget,
                    100.0 * b.parametric_share
                );
            }
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::{BodyReport, Fallback, Feature, Loose, Report};

    #[test]
    fn text_tells_tiers_fallbacks_and_time() {
        let loose = |k: usize| Loose {
            kind: "removed",
            center: [k as f64, 0.0, 0.0],
            volume: 0.25,
        };
        let report = Report {
            parameters: 7,
            seconds: 12.34,
            budget: 10.0,
            bodies: vec![
                BodyReport {
                    name: "Liner".to_owned(),
                    source_name: "liner".to_owned(),
                    result: "mixed".to_owned(),
                    copies: 1,
                    features: vec![Feature {
                        name: "Liner_Hole1".to_owned(),
                        kind: "round hole",
                        count: 24,
                        diameter: Some(5.0),
                        tier: "exact",
                        parameters: Vec::new(),
                        features: Vec::new(),
                        miss: 0.0,
                        verified: "trial",
                    }],
                    fallbacks: vec![Fallback {
                        what: "6 removed lumps not looked at".to_owned(),
                        to: "plain solid",
                        why: "the body's 6 s were not enough".to_owned(),
                    }],
                    loose: (0..6).map(loose).collect(),
                    volume: 100.0,
                    made_volume: 100.0,
                    parametric_share: 0.985,
                    seconds: 9.87,
                    budget: 6.0,
                    out_of_time: true,
                    ..BodyReport::default()
                },
                BodyReport {
                    name: "block".to_owned(),
                    source_name: "block".to_owned(),
                    result: "plain".to_owned(),
                    reason: "no face is turned about an axis".to_owned(),
                    copies: 2,
                    ..BodyReport::default()
                },
            ],
            ..Report::default()
        };
        assert_eq!(
            report.text(),
            "0 parametric, 1 partly plain, 2 plain; 7 parameters; 1 features, 6 plain solids; \
             12.3 s of 10 s; the time was not enough for 1 bodies\n\
             Liner (liner): mixed, volume 100.0000 of 100.0000 mm3, difference 0.00e0, 9.9 s\n\
             \x20 Liner_Hole1: round hole x24, diameter 5.0000 mm [exact]\n\
             \x20 fell back: 6 removed lumps not looked at -> plain solid: the body's 6 s were not enough\n\
             \x20 plain solid (removed): 0.2500 mm3 at (0.00, 0.00, 0.00)\n\
             \x20 plain solid (removed): 0.2500 mm3 at (1.00, 0.00, 0.00)\n\
             \x20 plain solid (removed): 0.2500 mm3 at (2.00, 0.00, 0.00)\n\
             \x20 plain solid (removed): 0.2500 mm3 at (3.00, 0.00, 0.00)\n\
             \x20 plain solids (removed): 2 more, 0.5000 mm3 together\n\
             \x20 time: its 6 s were not enough, 98 % of it is features\n\
             block x2 (block): plain, 0.0 s\n\
             \x20 no face is turned about an axis\n"
        );
    }

    #[test]
    fn a_group_shows_its_rows_under_it() {
        let report = Report {
            bodies: vec![BodyReport {
                name: "Air".to_owned(),
                source_name: "air".to_owned(),
                result: "parametric".to_owned(),
                copies: 1,
                features: vec![Feature {
                    name: "Air_Group1".to_owned(),
                    kind: "turned group",
                    count: 8,
                    diameter: None,
                    tier: "exact",
                    parameters: Vec::new(),
                    features: Vec::new(),
                    miss: 0.0,
                    verified: "trial",
                }],
                parts: vec![super::Part {
                    of: "Air_Group1".to_owned(),
                    name: "Air_Group1_Slot1".to_owned(),
                    kind: "slot",
                    count: 10,
                }],
                ..BodyReport::default()
            }],
            ..Report::default()
        };
        let text = report.text();
        assert!(text.contains(
            "\x20 Air_Group1: turned group x8 [exact]\n\x20   Air_Group1_Slot1: slot x10 in each\n"
        ));
    }
}
