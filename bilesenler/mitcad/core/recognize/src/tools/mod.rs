// SPDX-License-Identifier: MIT
//! The tools that make lumps: one kind per file.
//!
//! A kind is a struct that implements [`ToolKind`] (what the plan, the
//! builder and the report ask of a tool) and a [`Recogniser`] that proposes
//! it for a lump. Adding one is a file of its own (and its `pub mod` line)
//! and three lines here, each appended: a variant of [`Tool`], its arm in
//! [`Tool::kind`], and its recogniser in [`RECOGNISERS`].

pub mod bore;
pub mod freeform;
pub mod frozen;
pub mod group;
pub mod helix;
pub mod hole;
pub mod loft;
pub mod prism;
pub mod sweep;
pub mod tube;
pub mod turned;

use crate::arrangement::P2;
use crate::build::Builder;
use crate::geom::Axis;
use crate::lab::Lab;
use crate::plan::Base;
use crate::plan::bench::Bench;
use crate::plan::lumps::Lump;
use crate::turned::Frame;

pub use hole::Hole;
pub use prism::Prism;
pub use turned::Turned;

#[derive(Debug, Clone)]
pub enum Tool {
    Hole(Hole),
    Prism(Box<Prism>),
    Turned(Box<Turned>),
    Bore(Box<bore::Bore>),
    Frozen(Box<frozen::Frozen>),
    Strut(Box<sweep::Strut>),
    Helix(Box<helix::Helix>),
    Loft(Box<loft::Loft>),
    Group(Box<group::Group>),
}

impl Tool {
    pub fn kind(&self) -> &dyn ToolKind {
        match self {
            Tool::Hole(h) => h,
            Tool::Prism(p) => &**p,
            Tool::Turned(t) => &**t,
            Tool::Bore(b) => &**b,
            Tool::Frozen(f) => &**f,
            Tool::Strut(s) => &**s,
            Tool::Helix(h) => &**h,
            Tool::Loft(l) => &**l,
            Tool::Group(g) => &**g,
        }
    }
}

/// Where the seed of a run of a row is built.
pub struct Seat<'s> {
    /// The row's name, `Hole2`: what the values all its runs share are
    /// named after.
    pub name: &'s str,
    /// The run's name: the row's, or `Hole2_a`, `Hole2_b` where the row is
    /// several runs of equal pitch.
    pub label: &'s str,
    /// The base's frame.
    pub frame: &'s Frame,
    /// The angle of the run's first place from the tool's own.
    pub first: f64,
    /// How many places the run has.
    pub count: usize,
    pub adds: bool,
}

/// The seed features of a run, or (`bodies`) the tool bodies they made: a
/// pattern takes the one or the other, and bodies are joined or cut in one
/// boolean after it.
pub struct Seeds {
    pub uids: Vec<String>,
    pub bodies: bool,
}

/// What the report tells of a tool.
#[derive(Debug, Clone, Default)]
pub struct Facts {
    pub diameter: Option<f64>,
}

/// What the plan, the builder and the report ask of a tool.
pub trait ToolKind {
    /// What it is called in the report and in names, as it adds material
    /// or removes it: `("round hole", "Hole")`. Rows are numbered by the
    /// second.
    fn stems(&self, adds: bool) -> (&'static str, &'static str);
    /// How much there is to draw: of two plans that explain as much, the
    /// one that costs less is taken.
    fn cost(&self) -> usize;
    /// The tool as a trial body of its own, in the base's frame. The
    /// caller undoes it.
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String>;
    /// Where it is along and off the base's axis: rows of a kind are
    /// numbered in this order.
    fn place(&self, axis: &Axis) -> P2;
    /// Another tool that is this one at another angle about the axis (a
    /// hole cut by a sector's plane, or the wall's other side): this tool
    /// made to reach as far as both, and the angle from it to the other.
    /// The other's places then join this one's row.
    fn absorb(&self, _other: &Tool) -> Option<(Tool, f64)> {
        None
    }
    /// Whether a row of it, continued round the axis, can be what a lump
    /// at (position, radius) that a sector's plane cut belongs to.
    fn reaches(&self, _at: P2) -> bool {
        true
    }
    /// Goes through a wall across the axis: rows far apart in radius are
    /// named after their wall (`Outer_Hole1`, `Inner_Hole1`).
    fn walls(&self, _adds: bool) -> bool {
        false
    }
    /// The seed of a run. `shared` holds the parameters the runs of a row
    /// share; the first run fills it.
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        shared: &mut Vec<String>,
    ) -> Result<Seeds, String>;
    fn facts(&self) -> Facts {
        Facts::default()
    }
    /// The trial body on a base of any kind. A kind that only needs the
    /// base's frame implements [`ToolKind::trial`]; one that asks more of
    /// the base (its direction, its profile) implements this.
    fn trial_on(&self, lab: &mut Lab, base: &Base) -> Result<Vec<String>, String> {
        self.trial(lab, &base.frame())
    }

    /// How much of it is parametric, for the report: `"exact"` (drawn and
    /// named values), `"approximate"` (drawn, near the lump within the
    /// trial's miss) or `"frozen"` (a stored solid; only its count is a
    /// parameter).
    fn tier(&self) -> &'static str {
        "exact"
    }

    /// The rows a tool is itself made of (a group's), for the report:
    /// the end of each one's name, what it is called and how many.
    fn parts(&self) -> Vec<(String, &'static str, usize)> {
        Vec::new()
    }
}

/// Tools that make a lump.
pub struct Proposal {
    pub tools: Vec<Tool>,
    /// The share of the lump the tools leave unexplained: 0 for tools that
    /// make it, more for a tool that is kept although it misses some (what
    /// it misses stays plain).
    pub miss: f64,
    /// The miss the trial measured, where one tool was tried against the
    /// whole lump.
    pub measured: f64,
}

/// Proposes tools of one kind for a lump.
pub trait Recogniser: Sync {
    /// `own`: the lump's faces the base does not explain. `partial`: a
    /// sector's plane cut the lump. An error ends the search for this lump.
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Result<Option<Proposal>, String>;
}

/// In the order they are asked. The first proposal that makes the lump
/// (`miss` 0) is taken; else the one that misses least.
pub static RECOGNISERS: &[&dyn Recogniser] = &[
    &hole::Holes,
    &bore::Bores,
    &bore::Meetings,
    &turned::Turnings,
    &prism::Prisms,
    &freeform::FreeForms,
    &group::Groups,
];
