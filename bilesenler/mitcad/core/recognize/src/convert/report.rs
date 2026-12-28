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

/// The rows of a turned group, which is one feature of its body: the
/// vanes and openings about the group's own axis.
#[derive(Debug, Clone, Serialize)]
pub struct GroupRows {
    /// The group's feature, as in `features`: `CC_Group1`.
    pub feature: String,
    pub rows: Vec<GroupRow>,
}

/// A row of a turned group: the same tool at places about the group's
/// own axis.
#[derive(Debug, Clone, Serialize)]
pub struct GroupRow {
    /// As its features and parameters are named: `CC_Group1_Vane1`.
    pub name: String,
    pub kind: &'static str,
    /// How many about the group's axis, in each of the group's places.
    pub count: usize,
    pub diameter: Option<f64>,
    pub tier: &'static str,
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
    /// The rows of each turned group among the features.
    pub groups: Vec<GroupRows>,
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

impl BodyReport {
    /// What became of the roundings, a note for each kind and size: how
    /// many edges took the fillet (chamfer, bead) again and how many stay
    /// sharp, summed over all that was tried for that size. The other
    /// notes tell why; these tell how many.
    pub fn dressup_notes(&self) -> Vec<String> {
        // (kind, size, made, left, not tried) in the order they came.
        let mut sums: Vec<(&str, f64, usize, usize, usize)> = Vec::new();
        for d in &self.dressups {
            let late = if d.not_tried { d.left } else { 0 };
            match sums
                .iter_mut()
                .find(|s| s.0 == d.kind && (s.1 - d.size).abs() < 5e-4)
            {
                Some(s) => {
                    s.2 += d.made;
                    s.3 += d.left;
                    s.4 += late;
                }
                None => sums.push((d.kind, d.size, d.made, d.left, late)),
            }
        }
        sums.iter()
            .map(|&(kind, size, made, left, late)| {
                let mut note = format!(
                    "{kind}s of {size:.3} mm: {made} of {} edges came back, {left} stay sharp",
                    made + left
                );
                if late > 0 {
                    note += &format!(" ({late} of them not tried)");
                }
                note
            })
            .collect()
    }
}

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
                // A group's rows, each as often as told in every place
                // of the group.
                let rows = b.groups.iter().filter(|g| g.feature == f.name);
                for row in rows.flat_map(|g| &g.rows) {
                    let d = row
                        .diameter
                        .map(|d| format!(", diameter {d:.4} mm"))
                        .unwrap_or_default();
                    out += &format!(
                        "    {}: {} x{}{d} [{}]\n",
                        row.name, row.kind, row.count, row.tier
                    );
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
    use super::{BodyReport, Dressup, Fallback, Feature, GroupRow, GroupRows, Loose, Report};

    #[test]
    fn a_groups_rows_are_listed_under_it() {
        let report = Report {
            bodies: vec![BodyReport {
                name: "CC".to_owned(),
                source_name: "cc".to_owned(),
                result: "parametric".to_owned(),
                copies: 1,
                features: vec![Feature {
                    name: "CC_Group1".to_owned(),
                    kind: "turned group",
                    count: 8,
                    diameter: None,
                    tier: "exact",
                    parameters: Vec::new(),
                    features: Vec::new(),
                    miss: 0.0,
                    verified: "trial",
                }],
                groups: vec![GroupRows {
                    feature: "CC_Group1".to_owned(),
                    rows: vec![
                        GroupRow {
                            name: "CC_Group1_Vane1".to_owned(),
                            kind: "vane",
                            count: 8,
                            diameter: None,
                            tier: "exact",
                        },
                        GroupRow {
                            name: "CC_Group1_Hole1".to_owned(),
                            kind: "round hole",
                            count: 1,
                            diameter: Some(2.5),
                            tier: "exact",
                        },
                    ],
                }],
                ..BodyReport::default()
            }],
            ..Report::default()
        };
        let text = report.text();
        assert!(text.contains(
            "  CC_Group1: turned group x8 [exact]\n\
             \x20   CC_Group1_Vane1: vane x8 [exact]\n\
             \x20   CC_Group1_Hole1: round hole x1, diameter 2.5000 mm [exact]\n"
        ));
        let json = serde_json::to_value(&report).unwrap();
        assert_eq!(json["bodies"][0]["groups"][0]["feature"], "CC_Group1");
        let rows = &json["bodies"][0]["groups"][0]["rows"];
        assert_eq!(rows[0]["name"], "CC_Group1_Vane1");
        assert_eq!(rows[0]["count"], 8);
        assert_eq!(rows[1]["diameter"], 2.5);
    }

    #[test]
    fn dressups_are_summed_by_kind_and_size() {
        let dressup = |kind, size, made, left, not_tried| Dressup {
            kind,
            size,
            made,
            left,
            not_tried,
            reason: String::new(),
        };
        let body = BodyReport {
            dressups: vec![
                dressup("fillet", 0.3, 16, 0, false),
                dressup("fillet", 0.3, 0, 43, false),
                dressup("fillet", 0.3, 0, 17, true),
                dressup("fillet", 2.0, 0, 3, false),
                dressup("chamfer", 0.3, 4, 0, false),
            ],
            ..BodyReport::default()
        };
        assert_eq!(
            body.dressup_notes(),
            [
                "fillets of 0.300 mm: 16 of 76 edges came back, 60 stay sharp (17 of them not tried)",
                "fillets of 2.000 mm: 0 of 3 edges came back, 3 stay sharp",
                "chamfers of 0.300 mm: 4 of 4 edges came back, 0 stay sharp",
            ]
        );
        assert!(BodyReport::default().dressup_notes().is_empty());
    }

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
}
