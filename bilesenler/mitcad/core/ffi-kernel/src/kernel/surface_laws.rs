// SPDX-License-Identifier: MIT
//! Variable Offset and Section Surface
//! (`geometry/include/mitcad/geometry/variable_offset.hpp` and
//! `section_surface.hpp`).

#[cxx::bridge(namespace = "mitcad::bridge")]
pub mod ffi {
    /// The distances over a face: four at the corners of its range (least
    /// u and v, greatest u, greatest v, greatest both), `smooth` between
    /// them, or none and `law` along U, or V with `along_v`.
    struct VariableOffsetData {
        corners: Vec<f64>,
        smooth: bool,
        law: LawData,
        along_v: bool,
    }

    /// Sections: `shape` 0 line, 1 arc, 2 conic, 3 cubic; `middle`, `apex`
    /// and `shoulder` one guide or none, `radius` and `rho` one value or
    /// none.
    struct SectionData {
        shape: u8,
        spine: Vec<BoundaryData>,
        start: Vec<BoundaryData>,
        end: Vec<BoundaryData>,
        middle: Vec<BoundaryData>,
        apex: Vec<BoundaryData>,
        shoulder: Vec<BoundaryData>,
        radius: Vec<f64>,
        flip: bool,
        rho: Vec<f64>,
    }

    unsafe extern "C++" {
        include!("bridge/surface_laws.hpp");
        include!("bridge/trycatch.hpp");

        #[namespace = "mitcad::geometry"]
        type Shape = crate::kernel::shape::ffi::Shape;
        type ShapeList = crate::kernel::shape::ffi::ShapeList;
        type SweepCurve = crate::kernel::sweeps::ffi::SweepCurve;
        type LawData = crate::kernel::surface_offsets::ffi::LawData;
        type BoundaryData = crate::kernel::surface_fills::ffi::BoundaryData;

        /// The body's face (its only one when `face` is empty) offset by a
        /// distance that changes over it.
        fn variable_offset(
            feature: &str,
            body: &Shape,
            face: &str,
            distances: &VariableOffsetData,
        ) -> Result<SharedPtr<Shape>>;
        /// A surface by its sections square to a spine; the chains' curves
        /// are in `curves`, their bodies in `bodies`.
        fn section_surface(
            feature: &str,
            bodies: &ShapeList,
            curves: &[SweepCurve],
            section: &SectionData,
        ) -> Result<SharedPtr<Shape>>;
    }
}

use mitcad_model::BoundaryCurve;
use mitcad_model::surface_laws::{LawBetween, OffsetDistances, SectionShape, SectionSpec};

/// The bridge's form of the distances over a face.
pub(crate) fn distances(distances: &OffsetDistances<'_>) -> ffi::VariableOffsetData {
    match distances {
        OffsetDistances::Corners { distances, between } => ffi::VariableOffsetData {
            corners: distances.to_vec(),
            smooth: *between == LawBetween::Smooth,
            law: super::surface_offsets::law(None),
            along_v: false,
        },
        OffsetDistances::Along { law, v } => ffi::VariableOffsetData {
            corners: Vec::new(),
            smooth: false,
            law: super::surface_offsets::law(Some(law)),
            along_v: *v,
        },
    }
}

/// The bridge's form of sections: their curves appended to `pieces`, the
/// bodies of their edges to `bodies`.
pub(crate) fn section<'a, S>(
    spec: &SectionSpec<'a, S>,
    bodies: &mut Vec<&'a S>,
    pieces: &mut Vec<crate::kernel::sweeps::ffi::SweepCurve>,
) -> ffi::SectionData {
    let mut chain = |curve: Option<&'a BoundaryCurve<'a, S>>| {
        curve.map_or_else(Vec::new, |curve| {
            super::surface_fills::boundary_data(std::slice::from_ref(curve), bodies, pieces)
        })
    };
    ffi::SectionData {
        shape: match spec.shape {
            SectionShape::Line => 0,
            SectionShape::Arc => 1,
            SectionShape::Conic => 2,
            SectionShape::Cubic => 3,
        },
        spine: chain(Some(spec.spine)),
        start: chain(Some(spec.start)),
        end: chain(Some(spec.end)),
        middle: chain(spec.middle),
        apex: chain(spec.apex),
        shoulder: chain(spec.shoulder),
        radius: spec.radius.into_iter().collect(),
        flip: spec.flip,
        rho: spec.rho.into_iter().collect(),
    }
}
