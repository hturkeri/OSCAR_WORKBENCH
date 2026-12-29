// SPDX-License-Identifier: MIT
//! Edit Surface and Rebuild Surface: what the kernel is given to move the
//! control points of a face or to refit it, and the control net it reads
//! ([`crate::kernel::Kernel::surface_poles`],
//! [`crate::kernel::Kernel::edit_surface`],
//! [`crate::kernel::Kernel::rebuild_surface`]). The geometry is
//! `geometry/include/mitcad/geometry/surface_poles.hpp`.

use serde::{Deserialize, Serialize};

use crate::datum::Vec3;

/// The highest degree a rebuilt face may have each way.
pub const MOST_DEGREE: u32 = 9;
/// The most patches a rebuilt face may have each way.
pub const MOST_PATCHES: u32 = 100;

/// What a side of a face keeps.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BorderHold {
    /// Nothing.
    #[default]
    Free,
    /// Its border curve.
    G0,
    /// Also its tangent planes there.
    G1,
    /// Also its curvature across the border.
    G2,
}

impl BorderHold {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Free => "free",
            Self::G0 => "g0",
            Self::G1 => "g1",
            Self::G2 => "g2",
        }
    }
}

fn is_free(hold: &BorderHold) -> bool {
    *hold == BorderHold::Free
}

fn is_false(value: &bool) -> bool {
    !*value
}

/// The locked sides of a net: at each the rows of control points that stay
/// (one for G0, two for G1, three for G2). A side the face has no edge at,
/// being trimmed inside its surface, is refused by the kernel.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BorderLocks {
    #[serde(default, skip_serializing_if = "is_free")]
    pub u_start: BorderHold,
    #[serde(default, skip_serializing_if = "is_free")]
    pub u_end: BorderHold,
    #[serde(default, skip_serializing_if = "is_free")]
    pub v_start: BorderHold,
    #[serde(default, skip_serializing_if = "is_free")]
    pub v_end: BorderHold,
    /// The face's trimmed edges inside the net stay, with their tangents
    /// and curvature: every control point that shapes the face there.
    #[serde(default, skip_serializing_if = "is_false")]
    pub trims: bool,
}

impl BorderLocks {
    /// The sides in the kernel's order: u start, u end, v start, v end.
    pub fn sides(&self) -> [BorderHold; 4] {
        [self.u_start, self.u_end, self.v_start, self.v_end]
    }

    pub fn is_none(&self) -> bool {
        *self == Self::default()
    }
}

/// The degrees and patch counts of a rebuilt net; none keeps the face's
/// own.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NetFit {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub u_degree: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub v_degree: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub u_patches: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub v_patches: Option<u32>,
}

impl NetFit {
    /// Why the counts cannot be used.
    pub fn check(&self) -> Result<(), String> {
        for (value, what) in [(self.u_degree, "U"), (self.v_degree, "V")] {
            if let Some(degree) = value
                && !(1..=MOST_DEGREE).contains(&degree)
            {
                return Err(format!(
                    "the {what} degree is a whole number from 1 to {MOST_DEGREE}, got {degree}"
                ));
            }
        }
        for (value, what) in [(self.u_patches, "U"), (self.v_patches, "V")] {
            if let Some(patches) = value
                && !(1..=MOST_PATCHES).contains(&patches)
            {
                return Err(format!(
                    "the {what} patches are a whole number from 1 to {MOST_PATCHES}, got {patches}"
                ));
            }
        }
        Ok(())
    }

    /// Nothing is asked for: the net stays the face's own.
    pub fn is_none(&self) -> bool {
        *self == Self::default()
    }
}

/// How the points round moved control points follow them.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Falloff {
    /// Level at the moved point and at the radius.
    #[default]
    Smooth,
    /// In proportion to the distance.
    Linear,
}

fn is_smooth(falloff: &Falloff) -> bool {
    *falloff == Falloff::Smooth
}

fn is_zero(value: &f64) -> bool {
    *value == 0.0
}

/// Control points moved by an offset: the one at `u` and `v` (counted from
/// 0), or the row of one `u` or of one `v`.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PoleMove {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub u: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub v: Option<u32>,
    /// In the body's coordinates (mm).
    pub offset: Vec3,
    /// The points within this distance (mm) of the moved ones, on the net
    /// before any move, follow by a share that ends there; 0: none.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub radius: f64,
    #[serde(default, skip_serializing_if = "is_smooth")]
    pub falloff: Falloff,
}

/// Input of [`crate::kernel::Kernel::edit_surface`] and
/// [`crate::kernel::Kernel::surface_poles`].
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct SurfaceEdit<'a> {
    /// The net the moves are made on is rebuilt first, its borders kept.
    pub rebuild: Option<NetFit>,
    /// The net the moves were made on: its control points in u and in v.
    pub net: [u32; 2],
    /// That net's degrees and patches, in u and in v; none: not known, not
    /// compared.
    pub degree: Option<[u32; 2]>,
    pub patches: Option<[u32; 2]>,
    pub moves: &'a [PoleMove],
    pub locks: BorderLocks,
}

/// A face's control net ([`crate::kernel::Kernel::surface_poles`]). The
/// points and weights run through v for each u.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct SurfacePoles {
    pub u_degree: u32,
    pub v_degree: u32,
    pub u_count: u32,
    pub v_count: u32,
    /// The face closes on itself in u (in v): the net has no border there.
    pub u_closed: bool,
    pub v_closed: bool,
    pub rational: bool,
    /// The face is trimmed inside its surface, which the net covers.
    pub trimmed: bool,
    pub u_knots: Vec<f64>,
    pub v_knots: Vec<f64>,
    pub u_multiplicities: Vec<u32>,
    pub v_multiplicities: Vec<u32>,
    /// Before the moves and after them.
    pub poles: Vec<Vec3>,
    pub moved: Vec<Vec3>,
    pub weights: Vec<f64>,
    pub locked: Vec<bool>,
    /// The largest distance (mm) of the net's surface before the moves
    /// from the face: 0 unless a rebuild is a fit.
    pub deviation: f64,
}

/// What [`crate::kernel::Kernel::rebuild_surface`] made.
#[derive(Debug, Clone, PartialEq)]
pub struct RebuiltSurface<S> {
    pub shape: S,
    /// The largest distance of the rebuilt face, and of its edges, from
    /// the face's (mm).
    pub deviation: f64,
    /// Only degrees raised or patches split: the same surface, within
    /// `deviation` where the face's own had to be turned into a net.
    pub exact: bool,
    /// The new net's control points in u and in v.
    pub net: [u32; 2],
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn defaults_are_not_written() {
        let text = serde_json::to_string(&PoleMove {
            u: Some(1),
            v: None,
            offset: [0.0, 0.0, 2.5],
            radius: 0.0,
            falloff: Falloff::Smooth,
        })
        .unwrap();
        assert_eq!(text, r#"{"u":1,"offset":[0.0,0.0,2.5]}"#);
        assert_eq!(
            serde_json::to_string(&BorderLocks::default()).unwrap(),
            "{}"
        );
        assert_eq!(serde_json::to_string(&NetFit::default()).unwrap(), "{}");
    }

    #[test]
    fn counts_out_of_range_are_refused_in_words() {
        let fit = |u_degree, v_patches| NetFit {
            u_degree,
            v_patches,
            ..NetFit::default()
        };
        assert!(fit(Some(9), Some(100)).check().is_ok());
        assert!(
            fit(Some(10), None)
                .check()
                .unwrap_err()
                .contains("U degree")
        );
        assert!(
            fit(None, Some(0))
                .check()
                .unwrap_err()
                .contains("V patches")
        );
    }
}
