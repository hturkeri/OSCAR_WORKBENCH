// SPDX-License-Identifier: MIT
//! Edit Surface and Rebuild Surface: a face's control net read, moved and
//! refitted (`geometry/include/mitcad/geometry/surface_poles.hpp`).

use mitcad_model::surface_poles as spec;

#[cxx::bridge(namespace = "mitcad::bridge")]
pub mod ffi {
    /// [`mitcad_model::surface_poles::NetFit`]: 0 keeps the net's own.
    #[derive(Debug, Clone, Copy, Default)]
    struct NetFitData {
        u_degree: u32,
        v_degree: u32,
        u_spans: u32,
        v_spans: u32,
    }

    /// [`mitcad_model::surface_poles::PoleMove`]: -1 for no index.
    #[derive(Debug, Clone, Copy)]
    struct PoleMoveData {
        u: i32,
        v: i32,
        offset: [f64; 3],
        radius: f64,
        linear: bool,
    }

    /// [`mitcad_model::surface_poles::SurfaceEdit`]. `locks`: u start, u
    /// end, v start, v end, each 0 (free) or 1 to 3 (G0 to G2). `degree`
    /// and `patches`: 0 where not known.
    #[derive(Debug, Clone)]
    struct SurfaceEditData {
        has_rebuild: bool,
        rebuild: NetFitData,
        u_count: u32,
        v_count: u32,
        degree: [u32; 2],
        patches: [u32; 2],
        moves: Vec<PoleMoveData>,
        locks: [u8; 4],
        lock_trims: bool,
    }

    /// [`mitcad_model::surface_poles::SurfacePoles`]; the points as x, y, z
    /// after each other.
    #[derive(Debug, Clone, Default)]
    struct SurfacePolesData {
        u_degree: u32,
        v_degree: u32,
        u_count: u32,
        v_count: u32,
        u_closed: bool,
        v_closed: bool,
        rational: bool,
        trimmed: bool,
        u_knots: Vec<f64>,
        v_knots: Vec<f64>,
        u_multiplicities: Vec<u32>,
        v_multiplicities: Vec<u32>,
        poles: Vec<f64>,
        moved: Vec<f64>,
        weights: Vec<f64>,
        locked: Vec<bool>,
        deviation: f64,
    }

    /// What was measured of a rebuilt face.
    #[derive(Debug, Clone, Copy, Default)]
    struct RebuiltData {
        deviation: f64,
        exact: bool,
        u_count: u32,
        v_count: u32,
    }

    unsafe extern "C++" {
        include!("bridge/surface_poles.hpp");
        include!("bridge/trycatch.hpp");

        #[namespace = "mitcad::geometry"]
        type Shape = crate::kernel::shape::ffi::Shape;

        /// geometry::surface_poles; an empty `face` is the body's only one.
        fn surface_poles(
            body: &Shape,
            face: &str,
            edit: &SurfaceEditData,
        ) -> Result<SurfacePolesData>;

        /// geometry::edit_surface.
        fn edit_surface(
            body: &Shape,
            face: &str,
            edit: &SurfaceEditData,
        ) -> Result<SharedPtr<Shape>>;

        /// geometry::rebuild_surface; `tolerance` has one value or none.
        fn rebuild_surface(
            body: &Shape,
            face: &str,
            fit: &NetFitData,
            borders: u8,
            tolerance: &[f64],
            measured: &mut RebuiltData,
        ) -> Result<SharedPtr<Shape>>;
    }
}

pub(super) fn hold(hold: spec::BorderHold) -> u8 {
    match hold {
        spec::BorderHold::Free => 0,
        spec::BorderHold::G0 => 1,
        spec::BorderHold::G1 => 2,
        spec::BorderHold::G2 => 3,
    }
}

pub(super) fn fit(fit: spec::NetFit) -> ffi::NetFitData {
    ffi::NetFitData {
        u_degree: fit.u_degree.unwrap_or(0),
        v_degree: fit.v_degree.unwrap_or(0),
        u_spans: fit.u_patches.unwrap_or(0),
        v_spans: fit.v_patches.unwrap_or(0),
    }
}

/// An index of a net; one past the numbers of C++ is past every net.
fn index(index: Option<u32>) -> i32 {
    index.map_or(-1, |i| i32::try_from(i).unwrap_or(i32::MAX))
}

pub(super) fn edit(edit: &spec::SurfaceEdit<'_>) -> ffi::SurfaceEditData {
    ffi::SurfaceEditData {
        has_rebuild: edit.rebuild.is_some(),
        rebuild: edit.rebuild.map(fit).unwrap_or_default(),
        u_count: edit.net[0],
        v_count: edit.net[1],
        degree: edit.degree.unwrap_or_default(),
        patches: edit.patches.unwrap_or_default(),
        moves: edit
            .moves
            .iter()
            .map(|m| ffi::PoleMoveData {
                u: index(m.u),
                v: index(m.v),
                offset: m.offset,
                radius: m.radius,
                linear: m.falloff == spec::Falloff::Linear,
            })
            .collect(),
        locks: edit.locks.sides().map(hold),
        lock_trims: edit.locks.trims,
    }
}

fn points(values: &[f64]) -> Vec<[f64; 3]> {
    values.chunks_exact(3).map(|p| [p[0], p[1], p[2]]).collect()
}

pub(super) fn poles(data: ffi::SurfacePolesData) -> spec::SurfacePoles {
    spec::SurfacePoles {
        u_degree: data.u_degree,
        v_degree: data.v_degree,
        u_count: data.u_count,
        v_count: data.v_count,
        u_closed: data.u_closed,
        v_closed: data.v_closed,
        rational: data.rational,
        trimmed: data.trimmed,
        poles: points(&data.poles),
        moved: points(&data.moved),
        u_knots: data.u_knots,
        v_knots: data.v_knots,
        u_multiplicities: data.u_multiplicities,
        v_multiplicities: data.v_multiplicities,
        weights: data.weights,
        locked: data.locked,
        deviation: data.deviation,
    }
}
