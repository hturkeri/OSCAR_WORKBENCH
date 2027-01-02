// SPDX-License-Identifier: MIT
//! Highlight lines, section curvature and surface deviation
//! (`geometry/include/mitcad/geometry/highlight_lines.hpp`,
//! `section_curvature.hpp`, `surface_deviation.hpp`).

use mitcad_model::KernelError;
use mitcad_model::datum::Vec3;
use mitcad_model::kernel::ContinuityClass;
use mitcad_model::surface_inspection as model;
use mitcad_model::surface_quality::SurfaceSamples;

use super::failed;

#[cxx::bridge(namespace = "mitcad::bridge")]
pub mod ffi {
    /// `mitcad_model::surface_inspection::LightRow`.
    struct LightRowInfo {
        center: [f64; 3],
        along: [f64; 3],
        across: [f64; 3],
        count: u32,
        spacing: f64,
    }

    /// A highlight curve: x, y, z triples.
    struct HighlightCurveInfo {
        line: u32,
        face: u32,
        closed: bool,
        points: Vec<f64>,
        normals: Vec<f64>,
    }

    struct HighlightInfo {
        curves: Vec<HighlightCurveInfo>,
        vertices: Vec<f64>,
        normals: Vec<f64>,
        triangles: Vec<u32>,
        face_triangles: Vec<u32>,
    }

    /// `reached`: 0 a corner (G0), 1 G1, 2 G2.
    struct CutJointInfo {
        at: [f64; 3],
        angle: f64,
        curvature: f64,
        share: f64,
        reached: u8,
    }

    struct CutCurveInfo {
        plane: u32,
        closed: bool,
        points: Vec<f64>,
        normals: Vec<f64>,
        curvatures: Vec<f64>,
        length: f64,
        measured: bool,
        largest: f64,
        largest_at: [f64; 3],
        inflections: Vec<f64>,
        joints: Vec<CutJointInfo>,
    }

    struct DeviationExtremeInfo {
        found: bool,
        value: f64,
        at: [f64; 3],
        nearest: [f64; 3],
        face: String,
    }

    /// `spacing` 0: automatic; `placement` the rows of a 3 by 4 matrix.
    struct DeviationParams {
        placement: [f64; 12],
        spacing: f64,
        accuracy: f64,
        max_points: u32,
    }

    /// `past` 1 for a point past an open border of the reference.
    struct DeviationInfo {
        points: Vec<f64>,
        values: Vec<f64>,
        past: Vec<u8>,
        triangles: Vec<u32>,
        face_triangles: Vec<u32>,
        area: f64,
        past_area: f64,
        mean: f64,
        mean_magnitude: f64,
        rms: f64,
        largest: DeviationExtremeInfo,
        smallest: DeviationExtremeInfo,
        spacing: f64,
        resolved: f64,
        complete: bool,
    }

    unsafe extern "C++" {
        include!("bridge/surface_inspection.hpp");
        include!("bridge/trycatch.hpp");

        #[namespace = "mitcad::geometry"]
        type Shape = crate::kernel::shape::ffi::Shape;

        /// geometry::highlight_lines of the faces named (every face when
        /// none is named).
        fn highlight_lines(
            shape: &Shape,
            faces: &[String],
            row: &LightRowInfo,
            deviation: f64,
        ) -> Result<HighlightInfo>;

        /// geometry::section_curvature; `planes` a point and a normal
        /// each, six numbers.
        fn section_curvature(
            shape: &Shape,
            faces: &[String],
            planes: &[f64],
            deviation: f64,
        ) -> Result<Vec<CutCurveInfo>>;

        /// geometry::surface_deviation.
        fn surface_deviation(
            shape: &Shape,
            faces: &[String],
            reference: &Shape,
            reference_faces: &[String],
            params: &DeviationParams,
        ) -> Result<DeviationInfo>;
    }
}

fn triples(flat: &[f64]) -> Vec<Vec3> {
    flat.as_chunks::<3>().0.to_vec()
}

pub(super) fn highlight_lines(
    shape: &ffi::Shape,
    faces: &[String],
    row: &model::LightRow,
    deviation: f64,
) -> Result<model::HighlightLines, KernelError> {
    let row = ffi::LightRowInfo {
        center: row.center,
        along: row.along,
        across: row.across,
        count: row.count,
        spacing: row.spacing,
    };
    let found = ffi::highlight_lines(shape, faces, &row, deviation).map_err(failed)?;
    let curves = found
        .curves
        .into_iter()
        .map(|curve| model::HighlightCurve {
            line: curve.line,
            face: curve.face,
            closed: curve.closed,
            points: triples(&curve.points),
            normals: triples(&curve.normals),
        })
        .collect();
    let vertices = triples(&found.vertices);
    Ok(model::HighlightLines {
        curves,
        samples: SurfaceSamples {
            curvatures: vec![[f64::NAN; 2]; vertices.len()],
            vertices,
            normals: triples(&found.normals),
            triangles: found.triangles.as_chunks::<3>().0.to_vec(),
            face_triangles: found.face_triangles,
        },
    })
}

pub(super) fn section_curvature(
    shape: &ffi::Shape,
    faces: &[String],
    planes: &[(Vec3, Vec3)],
    deviation: f64,
) -> Result<Vec<model::CutCurve>, KernelError> {
    let flat: Vec<f64> = planes
        .iter()
        .flat_map(|(origin, normal)| origin.iter().chain(normal))
        .copied()
        .collect();
    let found = ffi::section_curvature(shape, faces, &flat, deviation).map_err(failed)?;
    Ok(found
        .into_iter()
        .map(|curve| model::CutCurve {
            plane: curve.plane,
            closed: curve.closed,
            points: triples(&curve.points),
            normals: triples(&curve.normals),
            curvatures: curve.curvatures,
            length: curve.length,
            largest: curve.measured.then_some((curve.largest, curve.largest_at)),
            inflections: triples(&curve.inflections),
            joints: curve
                .joints
                .into_iter()
                .map(|joint| model::CutJoint {
                    at: joint.at,
                    angle: joint.angle,
                    curvature: joint.curvature,
                    share: joint.share,
                    reached: match joint.reached {
                        0 => ContinuityClass::G0,
                        1 => ContinuityClass::G1,
                        _ => ContinuityClass::G2,
                    },
                })
                .collect(),
        })
        .collect())
}

fn extreme(info: ffi::DeviationExtremeInfo) -> Option<model::DeviationExtreme> {
    info.found.then_some(model::DeviationExtreme {
        value: info.value,
        at: info.at,
        nearest: info.nearest,
        face: info.face,
    })
}

pub(super) fn surface_deviation(
    shape: &ffi::Shape,
    faces: &[String],
    reference: &ffi::Shape,
    reference_faces: &[String],
    spec: &model::DeviationSpec<'_>,
) -> Result<model::SurfaceDeviation, KernelError> {
    let params = ffi::DeviationParams {
        placement: super::motion_contact::rows(&spec.placement),
        spacing: spec.spacing.unwrap_or(0.0),
        accuracy: spec.accuracy,
        max_points: spec.max_points,
    };
    let found = ffi::surface_deviation(shape, faces, reference, reference_faces, &params)
        .map_err(failed)?;
    Ok(model::SurfaceDeviation {
        points: triples(&found.points),
        values: found
            .values
            .iter()
            .zip(&found.past)
            .map(|(value, past)| (*past == 0).then_some(*value))
            .collect(),
        triangles: found.triangles.as_chunks::<3>().0.to_vec(),
        face_triangles: found.face_triangles,
        area: found.area,
        past_area: found.past_area,
        mean: found.mean,
        mean_magnitude: found.mean_magnitude,
        rms: found.rms,
        largest: extreme(found.largest),
        smallest: extreme(found.smallest),
        spacing: found.spacing,
        resolved: found.resolved,
        complete: found.complete,
    })
}
