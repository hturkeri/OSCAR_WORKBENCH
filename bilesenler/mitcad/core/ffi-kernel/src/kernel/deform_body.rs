// SPDX-License-Identifier: MIT
//! Deform Body: a body carried through a deformation of space
//! (`geometry/include/mitcad/geometry/deform_body.hpp`).

use mitcad_model::deform_body as spec;

#[cxx::bridge(namespace = "mitcad::bridge")]
pub mod ffi {
    /// [`mitcad_model::deform_body::DeformKind`].
    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    enum DeformKindData {
        Pull,
        Bend,
        Twist,
        Taper,
        Stretch,
    }

    /// [`mitcad_model::deform_body::PulledPoint`]; `falloff`: 0 smooth, 1
    /// round, 2 sharp.
    #[derive(Debug, Clone, Copy)]
    struct PulledPointData {
        point: [f64; 3],
        offset: [f64; 3],
        radius: f64,
        falloff: u8,
    }

    /// [`mitcad_model::deform_body::KeptBox`].
    #[derive(Debug, Clone, Copy)]
    struct KeptBoxData {
        low: [f64; 3],
        high: [f64; 3],
        transition: f64,
    }

    /// [`mitcad_model::deform_body::DeformSpec`]; `range` has two values or
    /// none, `toward` counts for a bend.
    #[derive(Debug, Clone)]
    struct DeformData {
        kind: DeformKindData,
        pulls: Vec<PulledPointData>,
        origin: [f64; 3],
        direction: [f64; 3],
        toward: [f64; 3],
        range: Vec<f64>,
        amount: f64,
        smooth: bool,
        kept: Vec<KeptBoxData>,
    }

    unsafe extern "C++" {
        include!("bridge/deform_body.hpp");
        include!("bridge/trycatch.hpp");

        #[namespace = "mitcad::geometry"]
        type Shape = crate::kernel::shape::ffi::Shape;

        /// geometry::deform_body.
        fn deform_body(body: &Shape, deformation: &DeformData) -> Result<SharedPtr<Shape>>;
    }
}

pub(super) fn data(deform: &spec::DeformSpec) -> ffi::DeformData {
    let mut out = ffi::DeformData {
        kind: ffi::DeformKindData::Pull,
        pulls: Vec::new(),
        origin: [0.0; 3],
        direction: [0.0, 0.0, 1.0],
        toward: [1.0, 0.0, 0.0],
        range: Vec::new(),
        amount: 0.0,
        smooth: false,
        kept: deform
            .kept
            .iter()
            .map(|kept| ffi::KeptBoxData {
                low: kept.low,
                high: kept.high,
                transition: kept.transition,
            })
            .collect(),
    };
    let (kind, along, amount) = match &deform.kind {
        spec::DeformKind::Pull(points) => {
            out.pulls = points
                .iter()
                .map(|p| ffi::PulledPointData {
                    point: p.point,
                    offset: p.offset,
                    radius: p.radius,
                    falloff: match p.falloff {
                        spec::PullFalloff::Smooth => 0,
                        spec::PullFalloff::Round => 1,
                        spec::PullFalloff::Sharp => 2,
                    },
                })
                .collect();
            return out;
        }
        spec::DeformKind::Bend {
            along,
            toward,
            angle,
        } => {
            out.toward = *toward;
            (ffi::DeformKindData::Bend, along, *angle)
        }
        spec::DeformKind::Twist { along, angle } => (ffi::DeformKindData::Twist, along, *angle),
        spec::DeformKind::Taper { along, scale } => (ffi::DeformKindData::Taper, along, *scale),
        spec::DeformKind::Stretch { along, scale } => (ffi::DeformKindData::Stretch, along, *scale),
    };
    out.kind = kind;
    out.amount = amount;
    out.origin = along.origin;
    out.direction = along.direction;
    out.range = along.range.into_iter().flatten().collect();
    out.smooth = along.smooth;
    out
}
