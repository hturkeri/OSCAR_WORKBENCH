// SPDX-License-Identifier: MIT
//! Face Blend: a ball rolled between two sets of faces
//! (`geometry/include/mitcad/geometry/face_blend.hpp`).

use mitcad_model::face_blend as spec;

#[cxx::bridge(namespace = "mitcad::bridge")]
pub mod ffi {
    /// [`mitcad_model::face_blend::FaceBlendSpec`] without its bodies.
    /// `*_side`: 0 found, 1 front, 2 back; `radii`: a position and a radius
    /// after each other; `rho` has one value or none.
    #[derive(Debug, Clone)]
    struct FaceBlendData {
        first_faces: Vec<String>,
        first_side: u8,
        second_faces: Vec<String>,
        second_side: u8,
        radii: Vec<f64>,
        smooth: bool,
        reverse: bool,
        rho: Vec<f64>,
        trim: bool,
        stitch: bool,
    }

    unsafe extern "C++" {
        include!("bridge/face_blend.hpp");
        include!("bridge/trycatch.hpp");

        #[namespace = "mitcad::geometry"]
        type Shape = crate::kernel::shape::ffi::Shape;

        /// geometry::face_blend; one body is given as both. What is not
        /// made stays null.
        fn face_blend(
            feature: &str,
            first: &Shape,
            second: &Shape,
            blend: &FaceBlendData,
            made_blend: &mut SharedPtr<Shape>,
            made_first: &mut SharedPtr<Shape>,
            made_second: &mut SharedPtr<Shape>,
        ) -> Result<()>;
    }
}

fn side(side: spec::BallSide) -> u8 {
    match side {
        spec::BallSide::Auto => 0,
        spec::BallSide::Front => 1,
        spec::BallSide::Back => 2,
    }
}

pub(super) fn data<S>(blend: &spec::FaceBlendSpec<'_, S>) -> ffi::FaceBlendData {
    let names = |faces: &[mitcad_model::FaceName]| faces.iter().map(ToString::to_string).collect();
    ffi::FaceBlendData {
        first_faces: names(blend.first.faces),
        first_side: side(blend.first.side),
        second_faces: names(blend.second.faces),
        second_side: side(blend.second.side),
        radii: blend.radii.iter().flat_map(|(at, r)| [*at, *r]).collect(),
        smooth: blend.smooth,
        reverse: blend.reverse,
        rho: blend.rho.into_iter().collect(),
        trim: blend.trim,
        stitch: blend.stitch,
    }
}
