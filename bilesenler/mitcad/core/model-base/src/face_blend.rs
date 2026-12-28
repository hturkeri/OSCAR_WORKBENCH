// SPDX-License-Identifier: MIT
//! Face Blend: what the kernel is given to roll a ball between two faces
//! or chains of faces that need not share an edge, and what it makes
//! ([`crate::kernel::Kernel::face_blend`]). The geometry is
//! `geometry/include/mitcad/geometry/face_blend.hpp`.

use serde::{Deserialize, Serialize};

use crate::ids::FeatureUid;
use crate::topo::FaceName;

/// The side of a set of faces the ball rolls on.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BallSide {
    /// The one most of the other set's faces lie on.
    #[default]
    Auto,
    /// The one the faces' normals point to.
    Front,
    Back,
}

impl BallSide {
    pub fn is_auto(&self) -> bool {
        *self == Self::Auto
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Auto => "auto",
            Self::Front => "front",
            Self::Back => "back",
        }
    }
}

/// One of the two sets of faces of a body.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BlendFaces<'a, S> {
    pub body: &'a S,
    pub faces: &'a [FaceName],
    pub side: BallSide,
}

/// Input of [`crate::kernel::Kernel::face_blend`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct FaceBlendSpec<'a, S> {
    pub feature: FeatureUid,
    pub first: BlendFaces<'a, S>,
    pub second: BlendFaces<'a, S>,
    /// Both sets are of one body ([`Self::second`]'s body is the first's).
    pub one_body: bool,
    /// Radii (mm) at rising shares (0 to 1) of the ball's path; one:
    /// constant.
    pub radii: &'a [(f64, f64)],
    /// The radius runs softly between two of them, level at each.
    pub smooth: bool,
    /// The path is counted from its other end.
    pub reverse: bool,
    /// Conic sections with this rho (0 to 1) instead of arcs.
    pub rho: Option<f64>,
    /// The faces are cut along the blend.
    pub trim: bool,
    /// All one body (with `trim`).
    pub stitch: bool,
}

/// What [`crate::kernel::Kernel::face_blend`] made.
#[derive(Debug, Clone, PartialEq)]
pub struct FaceBlendShapes<S> {
    /// The blend alone; none when it is stitched to the faces.
    pub blend: Option<S>,
    /// With `trim`: the first body cut, or all in one.
    pub first: Option<S>,
    /// The second body cut, where it is another one and not stitched.
    pub second: Option<S>,
}
