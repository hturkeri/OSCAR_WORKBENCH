// SPDX-License-Identifier: MIT
//! Highlight lines, section curvature and surface deviation: what the
//! kernel measures on a body's faces for these three analyses
//! ([`crate::kernel::Kernel::highlight_lines`],
//! [`crate::kernel::Kernel::section_curvature`],
//! [`crate::kernel::Kernel::surface_deviation`]).

use crate::datum::Vec3;
use crate::kernel::ContinuityClass;
use crate::surface_quality::SurfaceSamples;
use crate::topo::FaceName;
use crate::transform::Transform;

/// A row of parallel light lines, in the shape's coordinates: `count` of
/// them along `along`, `spacing` mm apart along `across` (both unit, square
/// to each other), their middle at `center`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct LightRow {
    pub center: Vec3,
    pub along: Vec3,
    pub across: Vec3,
    pub count: u32,
    pub spacing: f64,
}

/// One piece of a light line's highlight on one face: the points whose
/// normal line meets the light line, with the normals there.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct HighlightCurve {
    /// The light line, 0 to `count` - 1.
    pub line: u32,
    /// The face's index in the order the faces were asked.
    pub face: u32,
    pub closed: bool,
    pub points: Vec<Vec3>,
    pub normals: Vec<Vec3>,
}

/// The highlight lines of a row, and the faces' triangles fine enough to
/// draw bands of it on (their curvatures are left out).
#[derive(Debug, Clone, Default, PartialEq)]
pub struct HighlightLines {
    pub curves: Vec<HighlightCurve>,
    pub samples: SurfaceSamples,
}

/// Where a cut curve passes from one face to the next: the angle between
/// its two directions (radians), the difference of its curvatures (1/mm)
/// and that over the larger one, and how smoothly it runs on (`g0`, a
/// corner, `g1` or `g2`).
#[derive(Debug, Clone, PartialEq)]
pub struct CutJoint {
    pub at: Vec3,
    pub angle: f64,
    pub curvature: f64,
    pub share: f64,
    pub reached: ContinuityClass,
}

/// The curve a plane cuts out of faces, joined across them: points with
/// the unit normal in the plane out of the material and the curvature
/// (1/mm, positive where the curve bulges out of the material, NaN where
/// there is none). At a joint both faces' points are kept.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct CutCurve {
    /// The plane's index in the order asked.
    pub plane: u32,
    pub closed: bool,
    pub points: Vec<Vec3>,
    pub normals: Vec<Vec3>,
    pub curvatures: Vec<f64>,
    pub length: f64,
    /// The largest curvature either way (its sign kept) and where it is.
    pub largest: Option<(f64, Vec3)>,
    pub inflections: Vec<Vec3>,
    pub joints: Vec<CutJoint>,
}

/// What the faces are measured against and how finely. `placement` puts
/// the reference into the measured shape's coordinates.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DeviationSpec<'a> {
    pub reference_faces: &'a [FaceName],
    pub placement: Transform,
    /// The longest distance between points (mm); None: a fortieth of the
    /// faces' extent.
    pub spacing: Option<f64>,
    /// How well the distance is resolved between the points (mm).
    pub accuracy: f64,
    pub max_points: u32,
}

/// The largest or smallest signed distance: where it is on the measured
/// face and the reference's nearest point.
#[derive(Debug, Clone, PartialEq)]
pub struct DeviationExtreme {
    pub value: f64,
    pub at: Vec3,
    pub nearest: Vec3,
    /// The measured face's name, empty when it has none.
    pub face: String,
}

/// Signed distances (mm) from faces to another body, positive outside its
/// material, at points of triangles over the faces.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct SurfaceDeviation {
    pub points: Vec<Vec3>,
    /// None where the point is past an open border of the reference.
    pub values: Vec<Option<f64>>,
    pub triangles: Vec<[u32; 3]>,
    pub face_triangles: Vec<u32>,
    /// The area with a deviation and the area past open borders (mm²).
    pub area: f64,
    pub past_area: f64,
    /// Weighted by area.
    pub mean: f64,
    pub mean_magnitude: f64,
    pub rms: f64,
    pub largest: Option<DeviationExtreme>,
    pub smallest: Option<DeviationExtreme>,
    /// The longest distance between points used.
    pub spacing: f64,
    /// The largest difference left between a measured distance and the
    /// mean of its two neighbours'.
    pub resolved: f64,
    /// False when the points ran out before the accuracy was reached.
    pub complete: bool,
}
