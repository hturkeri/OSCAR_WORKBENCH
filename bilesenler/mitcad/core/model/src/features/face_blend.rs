// SPDX-License-Identifier: MIT
//! Face Blend: the sheet a ball sweeps rolling between two faces, or two
//! chains of faces, that need not share an edge, of one or two bodies: of
//! constant radius, by a radius law along the ball's path, or with conic
//! sections. A new surface body of faces `<feature>:blend`; with `trim` the
//! faces are cut along the blend, with `stitch` all becomes the first body
//! (the second is consumed). The blend ends where the ball runs off the
//! faces ([`crate::face_blend`]).

use serde::{Deserialize, Serialize};

use super::face_refs::{add_faces, check_faces, kernel_error};
use super::mapping::map_params;
use super::{
    BodyChange, ChangedBodies, CheckContext, EvalContext, Evaluate, FeatureInfo, FeatureOutput,
    References, is_false,
};
use crate::face_blend::{BallSide, BlendFaces, FaceBlendSpec};
use crate::ids::BodyUid;
use crate::kernel::Kernel;
use crate::parameters::ParamId;
use crate::topo::FaceName;

/// The faces on one side of the blend.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BlendFacesRef {
    pub body: BodyUid,
    /// One face, or faces beside each other that are tangent where the
    /// ball passes.
    pub faces: Vec<FaceName>,
    #[serde(default, skip_serializing_if = "BallSide::is_auto")]
    pub side: BallSide,
}

/// The radius at a position of a law.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RadiusAt<P = ParamId> {
    /// The share (0 to 1) of the length of the ball's path.
    pub position: f64,
    pub radius: P,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FaceBlendDef<P = ParamId> {
    pub first: BlendFacesRef,
    pub second: BlendFacesRef,
    /// The ball's radius (mm); none with a `law`.
    #[serde(default = "none", skip_serializing_if = "Option::is_none")]
    pub radius: Option<P>,
    /// Two radii or more at rising positions instead of one.
    #[serde(default = "Vec::new", skip_serializing_if = "Vec::is_empty")]
    pub law: Vec<RadiusAt<P>>,
    /// The law's radius runs softly between two positions, level at each,
    /// instead of evenly.
    #[serde(default, skip_serializing_if = "is_false")]
    pub smooth: bool,
    /// The law's positions count from the other end of the path.
    #[serde(default, skip_serializing_if = "is_false")]
    pub reverse: bool,
    /// Sections are conics with this rho (between 0 and 1) from contact to
    /// contact instead of arcs.
    #[serde(default = "none", skip_serializing_if = "Option::is_none")]
    pub rho: Option<P>,
    /// The faces are cut along the blend; what lies past it goes.
    #[serde(default, skip_serializing_if = "is_false")]
    pub trim: bool,
    /// The cut faces and the blend become one body, the first.
    #[serde(default, skip_serializing_if = "is_false")]
    pub stitch: bool,
}

/// (Spelled out so that `P` needs no default of its own.)
fn none<P>() -> Option<P> {
    None
}

fn map_law<P, Q, E>(
    law: &[RadiusAt<P>],
    f: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
) -> Result<Vec<RadiusAt<Q>>, E> {
    law.iter()
        .enumerate()
        .map(|(i, at)| {
            Ok(RadiusAt {
                position: at.position,
                radius: f(&format!("law[{i}].radius"), &at.radius)?,
            })
        })
        .collect()
}

impl<P> FaceBlendDef<P> {
    pub const TYPE: &'static str = "face_blend";
    pub const BASE_NAME: &'static str = "FaceBlend";

    map_params! {
        FaceBlendDef {
            first: clone,
            second: clone,
            radius: option,
            law: with(map_law),
            smooth: copy,
            reverse: copy,
            rho: option,
            trim: copy,
            stitch: copy,
        }
    }
}

impl FeatureInfo for FaceBlendDef {
    fn references(&self) -> References {
        let mut references = References::default();
        for side in [&self.first, &self.second] {
            references.body(side.body);
            add_faces(&mut references, &side.faces);
        }
        references
    }

    fn check(&self, ctx: &CheckContext<'_>) -> Result<(), String> {
        for (side, which) in [(&self.first, "first"), (&self.second, "second")] {
            ctx.body(side.body)?;
            check_faces(ctx, &side.faces, "face").map_err(|e| format!("the {which} side: {e}"))?;
        }
        if self.first.body == self.second.body
            && let Some(face) = self
                .first
                .faces
                .iter()
                .find(|f| self.second.faces.contains(f))
        {
            return Err(crate::notice::placed(
                "a face is selected on both sides of the blend",
                crate::notice::NoticePlace::face(face.to_string()),
                format!("face {face} is on both sides"),
            ));
        }
        match (self.radius.is_some(), self.law.len()) {
            (true, 0) | (false, 2..) => {}
            (false, 0) => return Err("the blend has no radius".to_owned()),
            (false, 1) => return Err("a radius law needs two radii or more".to_owned()),
            (true, _) => {
                return Err("the blend has one radius or a law of radii, not both".to_owned());
            }
        }
        if let Some(at) = self
            .law
            .iter()
            .find(|at| !(0.0..=1.0).contains(&at.position))
        {
            return Err(format!(
                "a position of the radius law lies between 0 and 1, got {}",
                at.position
            ));
        }
        if let Some(pair) = self
            .law
            .windows(2)
            .find(|pair| pair[1].position <= pair[0].position)
        {
            return Err(format!(
                "the positions of the radius law must rise, got {} after {}",
                pair[1].position, pair[0].position
            ));
        }
        if self.stitch && !self.trim {
            return Err("the faces must be trimmed to be stitched to the blend".to_owned());
        }
        Ok(())
    }

    fn check_values(&self, value: &dyn Fn(ParamId) -> f64) -> Result<(), String> {
        for id in self
            .radius
            .iter()
            .chain(self.law.iter().map(|at| &at.radius))
        {
            let radius = value(*id);
            if !(radius > 0.0 && radius.is_finite()) {
                return Err(format!(
                    "a radius of the blend must be greater than zero, got {radius}"
                ));
            }
        }
        match self.rho.map(value) {
            Some(rho) => check_rho(rho),
            None => Ok(()),
        }
    }

    fn creates_bodies(&self) -> bool {
        !self.stitch
    }

    fn changed_bodies(&self) -> ChangedBodies {
        if self.trim {
            ChangedBodies::these([self.first.body, self.second.body])
        } else {
            ChangedBodies::none()
        }
    }

    fn stored(&self) -> bool {
        true
    }
}

fn check_rho(rho: f64) -> Result<(), String> {
    if rho > 0.0 && rho < 1.0 {
        Ok(())
    } else {
        Err(format!(
            "rho must lie between 0 and 1, both left out, got {rho}"
        ))
    }
}

impl<K: Kernel> Evaluate<K> for FaceBlendDef {
    fn evaluate(&self, ctx: &mut EvalContext<'_, K>) -> Result<FeatureOutput<K::Shape>, String> {
        let mut radii = Vec::new();
        if let Some(radius) = self.radius {
            radii.push((0.0, ctx.positive(radius)?));
        }
        for at in &self.law {
            radii.push((at.position, ctx.positive(at.radius)?));
        }
        let rho = match self.rho {
            Some(rho) => {
                let rho = ctx.param(rho)?;
                check_rho(rho)?;
                Some(rho)
            }
            None => None,
        };
        let first = ctx.surface_body(self.first.body)?;
        let second = ctx.surface_body(self.second.body)?;
        let first_faces = ctx.faces_on(self.first.body, &first, &self.first.faces)?;
        let second_faces = ctx.faces_on(self.second.body, &second, &self.second.faces)?;
        let one_body = self.first.body == self.second.body;
        let made = ctx
            .kernel
            .face_blend(&FaceBlendSpec {
                feature: ctx.uid,
                first: BlendFaces {
                    body: &first,
                    faces: &first_faces,
                    side: self.first.side,
                },
                second: BlendFaces {
                    body: &second,
                    faces: &second_faces,
                    side: self.second.side,
                },
                one_body,
                radii: &radii,
                smooth: self.smooth,
                reverse: self.reverse,
                rho,
                trim: self.trim,
                stitch: self.stitch,
            })
            .map_err(kernel_error)?;
        let mut output = FeatureOutput::default();
        if let Some(shape) = made.first {
            output.changes.push(BodyChange::Set(self.first.body, shape));
        }
        if !one_body {
            if let Some(shape) = made.second {
                output
                    .changes
                    .push(BodyChange::Set(self.second.body, shape));
            } else if self.stitch {
                output.changes.push(BodyChange::Remove(self.second.body));
            }
        }
        if let Some(blend) = made.blend {
            output.tool = Some(blend.clone());
            output.changes.push(BodyChange::Set(ctx.new_body(), blend));
        }
        Ok(output)
    }
}
