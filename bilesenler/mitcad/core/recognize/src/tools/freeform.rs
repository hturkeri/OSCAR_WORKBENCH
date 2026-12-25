// SPDX-License-Identifier: MIT
//! Lumps with free-form walls: vanes, struts and slots that are no prism
//! of lines and arcs. The lump is made again to be looked at (sections,
//! its stored form), and the tiers are tried from the most parametric to
//! the stored solid.

use std::sync::Arc;

use crate::arrangement::dist;
use crate::geom::{LINEAR, Surface, norm, sub};
use crate::lab::Lab;
use crate::plan::bench::Bench;
use crate::plan::lumps::{Lump, difference};

use super::frozen::Frozen;
use super::{Proposal, Recogniser, Tool};

/// A lump made again, alive until the caller's mark is undone.
pub struct Alive {
    pub uid: String,
    /// How many lumps like it there are at its place along and off the
    /// axis: the row it is the seed of.
    pub equal: usize,
}

/// Makes the lumps of the bench again and finds the one asked for.
pub fn revive(bench: &Bench, lab: &mut Lab, lump: &Lump) -> Result<Alive, String> {
    let lumps = if bench.adds {
        difference(lab, &bench.body, &bench.base)?
    } else {
        difference(lab, &bench.base, &bench.body)?
    };
    let axis = &bench.frame.axis;
    let like = |l: &Lump| {
        (l.volume - lump.volume).abs() < 2e-4 * lump.volume
            && (l.area - lump.area).abs() < 5e-4 * lump.area
            && dist(axis.sr(l.center), axis.sr(lump.center)) < 5.0 * LINEAR
    };
    let equal = lumps.iter().filter(|l| like(l)).count();
    let uid = lumps
        .iter()
        .filter(|l| like(l))
        .min_by(|a, b| {
            norm(sub(a.center, lump.center)).total_cmp(&norm(sub(b.center, lump.center)))
        })
        .filter(|l| norm(sub(l.center, lump.center)) < 5.0 * LINEAR)
        .map(|l| l.uid.clone())
        .ok_or("the lump did not come again")?;
    Ok(Alive { uid, equal })
}

/// The lump as a stored solid: the seed of a row of at least two.
fn frozen(bench: &Bench, lab: &mut Lab, lump: &Lump, alive: &Alive) -> Option<(Tool, f64)> {
    if alive.equal < 2 {
        return None;
    }
    let brep = lab.freeze(&alive.uid).ok()?;
    let tool = Tool::Frozen(Box::new(Frozen {
        brep: Arc::new(brep),
        center: lump.center,
        faces: lump.shape.faces.len(),
    }));
    let miss = bench.miss(lab, &tool, lump.volume).ok()?;
    crate::convert::trace(&format!("  stored solid: misses {miss:.6}"));
    (miss < 0.01).then_some((tool, miss))
}

/// Lumps with free-form walls.
pub struct FreeForms;

impl Recogniser for FreeForms {
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Result<Option<Proposal>, String> {
        let free = own
            .iter()
            .any(|&i| lump.shape.faces[i].surface == Surface::Other);
        if partial || !free {
            return Ok(None);
        }
        let mark = lab.mark();
        let found = revive(bench, lab, lump).ok().and_then(|alive| {
            super::sweep::strut(bench, lab, lump, own, &alive)
                .or_else(|| frozen(bench, lab, lump, &alive))
        });
        lab.back(mark)?;
        Ok(found.map(|(tool, measured)| Proposal {
            tools: vec![tool],
            miss: 0.0,
            measured,
        }))
    }
}
