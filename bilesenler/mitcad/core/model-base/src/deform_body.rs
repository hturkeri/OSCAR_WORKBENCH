// SPDX-License-Identifier: MIT
//! Deform Body: what the kernel is given to carry a surface or solid body
//! through a deformation of space ([`crate::kernel::Kernel::deform_body`]).
//! The geometry is `geometry/include/mitcad/geometry/deform_body.hpp`.

use serde::{Deserialize, Serialize};

use crate::datum::Vec3;

/// How the offset of a pulled point fades over its radius: level at the
/// point, gone at the radius, curvature continuous.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PullFalloff {
    /// Evenly: half of it at half the radius.
    #[default]
    Smooth,
    /// Most of it kept until near the radius.
    Round,
    /// Gone soon beside the point.
    Sharp,
}

impl PullFalloff {
    pub fn is_smooth(&self) -> bool {
        *self == Self::Smooth
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Smooth => "smooth",
            Self::Round => "round",
            Self::Sharp => "sharp",
        }
    }
}

/// A point pulled by an offset, what lies within the radius following.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PulledPoint {
    pub point: Vec3,
    pub offset: Vec3,
    pub radius: f64,
    pub falloff: PullFalloff,
}

/// The kinds of deformation.
#[derive(Debug, Clone, PartialEq)]
pub enum DeformKind {
    Pull(Vec<PulledPoint>),
    /// By `angle` (radians) toward a direction across the axis.
    Bend {
        along: DeformRange,
        toward: Vec3,
        angle: f64,
    },
    /// By `angle` (radians) about the axis.
    Twist {
        along: DeformRange,
        angle: f64,
    },
    /// The size across the axis grows by `scale` at the range's end.
    Taper {
        along: DeformRange,
        scale: f64,
    },
    /// The range grows to `scale` times its length.
    Stretch {
        along: DeformRange,
        scale: f64,
    },
}

/// The axis of a deformation and the part of it that is deformed.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DeformRange {
    pub origin: Vec3,
    pub direction: Vec3,
    /// Positions along the axis from its point (mm); none: the body's
    /// extent.
    pub range: Option<[f64; 2]>,
    /// Set in and out softly instead of evenly.
    pub smooth: bool,
}

/// A box along the axes in which nothing moves; the deformation sets in
/// over `transition` (mm) round it.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct KeptBox {
    pub low: Vec3,
    pub high: Vec3,
    pub transition: f64,
}

/// Input of [`crate::kernel::Kernel::deform_body`].
#[derive(Debug, Clone, PartialEq)]
pub struct DeformSpec {
    pub kind: DeformKind,
    pub kept: Vec<KeptBox>,
}
