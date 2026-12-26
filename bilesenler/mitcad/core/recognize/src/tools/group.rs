// SPDX-License-Identifier: MIT
//! A lump that is a body of its own: a profile turned about the lump's
//! own axis with rows of tools about that axis (a swirler's passage in a
//! flow volume: an annular passage from which a row of vanes is missing,
//! or a ring with a row of slots). It is made as a body beside the base,
//! its rows cut from it and joined to it, and that body is joined to the
//! base or cut from it as one tool.

use serde_json::json;

use crate::arrangement::P2;
use crate::build::sketch::Share;
use crate::build::{Builder, Labels, Names, degrees};
use crate::geom::{Axis, LINEAR, dot, mul, norm, sub};
use crate::lab::Lab;
use crate::plan::bench::Bench;
use crate::plan::lumps::Lump;
use crate::plan::{Base, Plan, Profile};
use crate::turned::Frame;

use super::{Proposal, Recogniser, Seat, Seeds, ToolKind, Turned};

/// A turned base about an axis of its own and the rows about it.
#[derive(Debug, Clone)]
pub struct Group {
    /// The plan of the lump as a body: `Base::Turned` about its own axis.
    pub plan: Plan,
    /// The areas of the parent's meridian plane it is kept to, where it
    /// would reach past them: a group that is taken away takes nothing
    /// outside the areas its lump lies in.
    pub clip: Option<Profile>,
}

/// The tiers from the most parametric to the least.
const TIERS: [&str; 5] = ["exact", "section", "undimensioned", "approximate", "frozen"];

/// The worst of the tiers.
pub fn worst<'t>(tiers: impl Iterator<Item = &'t str>) -> &'static str {
    let k = tiers
        .filter_map(|t| TIERS.iter().position(|x| *x == t))
        .max()
        .unwrap_or(0);
    TIERS[k]
}

impl Group {
    /// The names of the rows: by kind, numbered along the group's axis.
    pub fn labels(&self) -> Vec<String> {
        let axis = self.plan.base.frame().axis;
        let rows = &self.plan.rows;
        let stem = |i: usize| rows[i].tool.kind().stems(rows[i].adds).1;
        let mut order: Vec<usize> = (0..rows.len()).collect();
        order.sort_by(|&a, &b| {
            let (p, q) = (
                rows[a].tool.kind().place(&axis),
                rows[b].tool.kind().place(&axis),
            );
            p[0].total_cmp(&q[0]).then(p[1].total_cmp(&q[1]))
        });
        let mut out = vec![String::new(); rows.len()];
        for (k, &i) in order.iter().enumerate() {
            let n = order[..k].iter().filter(|&&j| stem(j) == stem(i)).count() + 1;
            out[i] = format!("{}{n}", stem(i));
        }
        out
    }

    /// The group as bodies of its own: the turned base, then its rows.
    /// `first`: the angle about the parent's axis it is turned to.
    fn make(
        &self,
        b: &mut Builder,
        label: &str,
        parent: &Frame,
        first: f64,
    ) -> Result<Vec<String>, String> {
        let Base::Turned { frame, profile, .. } = &self.plan.base else {
            return Err("a group without a turned base".to_owned());
        };
        let before = b.lab.uids()?;
        let hull = Turned {
            frame: *frame,
            profile: profile.clone(),
            clip: None,
        };
        b.turned(label, parent, &hull, 0.0, None)?;
        let own = |b: &mut Builder| -> Result<Vec<String>, String> {
            Ok(b.lab
                .uids()?
                .into_iter()
                .filter(|u| !before.contains(u))
                .collect())
        };
        // Kept to the base's areas first, as it was read: its rows are
        // those of what is left of it there.
        if let Some(clip) = &self.clip {
            let pieces = own(b)?;
            // Its lines at the base's own values.
            let labels = [format!("{label}_Clip_X"), format!("{label}_Clip_R")];
            let labels = Labels {
                along: &labels[0],
                away: &labels[1],
                radius: "Round",
            };
            // Drawn on the far side of the parent's axis: the turned
            // faces close on themselves where they are drawn, and a face
            // of the group across that line measures wrongly.
            let out = sub(frame.axis.origin, parent.axis.origin);
            let out = sub(out, mul(parent.axis.dir, dot(out, parent.axis.dir)));
            let plane = if norm(out) > LINEAR {
                let far = crate::plan::profile::Plane {
                    origin: parent.axis.origin,
                    x: parent.axis.dir,
                    y: mul(out, -1.0 / norm(out)),
                };
                b.feature(&format!("{label} ends plane"), far.fixed())?
            } else {
                b.meridian(parent)?
            };
            b.dress.share = Share::Take;
            let sketch = b.profile_sketch(
                &format!("{label} ends"),
                &plane,
                clip,
                [0.0, 0.0],
                &labels,
                false,
            );
            b.dress.share = Share::None;
            let regions = b.lab.regions(&sketch?, &clip.inside)?;
            b.feature(
                &format!("{label} ends"),
                json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"},
                           "axis": {"origin": parent.axis.origin, "direction": parent.axis.dir},
                           "operation": "intersect", "participants": pieces}),
            )?;
            if own(b)?.is_empty() {
                return Err("nothing of the group is in the areas it is kept to".to_owned());
            }
        }
        // The rows are built as those of a body: about the group's own
        // axis, on the group's bodies, named after the group.
        let pieces = own(b)?;
        let prefix = format!("{}_{label}", b.prefix);
        let saved = (
            std::mem::replace(&mut b.pieces, pieces),
            b.meridian.take(),
            std::mem::replace(&mut b.prefix, prefix),
            std::mem::take(&mut b.dress),
        );
        let mut result = Ok(());
        for (row, name) in self.plan.rows.iter().zip(self.labels()) {
            result = b.row(&name, frame, row).and_then(|()| {
                b.pieces = own(b)?;
                Ok(())
            });
            if result.is_err() {
                break;
            }
        }
        let pieces = std::mem::replace(&mut b.pieces, saved.0);
        b.meridian = saved.1;
        b.prefix = saved.2;
        b.dress = saved.3;
        result?;
        if pieces.is_empty() {
            return Err("nothing is left of the group".to_owned());
        }
        if first.abs() > 1e-9 {
            // The run starts at another place than the lump that was read.
            b.feature(
                &format!("{label} place"),
                json!({"type": "move", "bodies": pieces, "copy": false,
                       "transform": {"type": "rotate",
                                     "axis": {"origin": parent.axis.origin, "direction": parent.axis.dir},
                                     "angle": format!("{} deg", degrees(first))}}),
            )?;
        }
        Ok(pieces)
    }
}

impl ToolKind for Group {
    fn stems(&self, _adds: bool) -> (&'static str, &'static str) {
        ("turned group", "Group")
    }
    fn cost(&self) -> usize {
        let base = match &self.plan.base {
            Base::Turned { profile, .. } | Base::Extruded { profile, .. } => profile.len(),
        };
        base + self.plan.cost()
    }
    /// Made by the builder itself, as it is made in the end: the rows may
    /// be fields or patterns of patterns, which only it makes.
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String> {
        let mut names = Names::new(lab);
        let mut b = Builder::new(lab, &mut names, "Trial".to_owned());
        self.make(&mut b, "Group", frame, 0.0)
    }
    fn place(&self, axis: &Axis) -> P2 {
        let o = self.plan.base.frame().axis;
        let c = match &self.plan.base {
            Base::Turned { profile, .. } | Base::Extruded { profile, .. } => {
                profile.inside.first().map_or(o.origin, |p| o.at(p[0]))
            }
        };
        let v = sub(c, axis.origin);
        let s = dot(v, axis.dir);
        [s, norm(sub(v, mul(axis.dir, s)))]
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        _shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        let uids = self.make(b, seat.label, seat.frame, seat.first)?;
        Ok(Seeds { uids, bodies: true })
    }
    fn tier(&self) -> &'static str {
        worst(self.plan.rows.iter().map(|r| r.tool.kind().tier()))
    }
}

/// Lumps that are bodies of their own about an axis of their own.
pub struct Groups;

impl Recogniser for Groups {
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        _partial: bool,
    ) -> Result<Option<Proposal>, String> {
        // One a sector's plane cut is made whole: the sector is cut last.
        Ok(bench
            .composed(lab, lump, own)
            .map(|(tool, measured)| Proposal {
                tools: vec![tool],
                miss: if measured < 0.01 { 0.0 } else { measured },
                measured,
            }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_worst_tier_of_a_groups_rows_is_its_own() {
        assert_eq!(worst(["exact", "section"].into_iter()), "section");
        assert_eq!(worst(["frozen", "exact"].into_iter()), "frozen");
        assert_eq!(worst(std::iter::empty()), "exact");
    }
}
