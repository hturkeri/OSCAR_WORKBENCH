// SPDX-License-Identifier: MIT
//! Variable Offset: a face of a body moved along its normals by a
//! distance that changes over it, as a new surface body: given at the four
//! corners of the face's range in U and V, or as a law along U or along V.
//! Its trims stay. The face `<feature>:offset(<face>)`; the body is not
//! changed.

use serde::{Deserialize, Serialize};

use super::face_refs::{add_faces, check_faces, kernel_error};
use super::mapping::map_params;
use super::ruled_surface::law_values;
use super::{
    BodyChange, ChangedBodies, CheckContext, EvalContext, Evaluate, FeatureInfo, FeatureOutput,
    References,
};
use crate::ids::BodyUid;
use crate::kernel::Kernel;
use crate::parameters::ParamId;
use crate::surface_laws::{Law, LawBetween, OffsetDistances, VariableOffsetSpec};
use crate::topo::FaceName;

/// The distances at the corners of the face's range (mm, along the normal;
/// against it when negative).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CornerDistances<P> {
    /// Least u, least v.
    pub u0v0: P,
    /// Greatest u, least v.
    pub u1v0: P,
    /// Least u, greatest v.
    pub u0v1: P,
    /// Greatest u, greatest v.
    pub u1v1: P,
    #[serde(default, skip_serializing_if = "LawBetween::is_linear")]
    pub between: LawBetween,
}

/// Which way a law runs over a face.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OffsetAlong {
    #[default]
    U,
    V,
}

impl OffsetAlong {
    fn is_u(&self) -> bool {
        *self == Self::U
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableOffsetDef<P = ParamId> {
    pub body: BodyUid,
    /// The face; none: the body's only face.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub face: Option<FaceName>,
    /// Either the distances at the corners,
    #[serde(default = "Default::default", skip_serializing_if = "Option::is_none")]
    pub corners: Option<CornerDistances<P>>,
    /// or a law, its positions shares of the face's range,
    #[serde(default = "Default::default", skip_serializing_if = "Option::is_none")]
    pub law: Option<Law<P>>,
    /// along U or V.
    #[serde(default, skip_serializing_if = "OffsetAlong::is_u")]
    pub along: OffsetAlong,
}

fn map_corners<P, Q, E>(
    corners: &Option<CornerDistances<P>>,
    f: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
) -> Result<Option<CornerDistances<Q>>, E> {
    corners
        .as_ref()
        .map(|c| {
            Ok(CornerDistances {
                u0v0: f("corners.u0v0", &c.u0v0)?,
                u1v0: f("corners.u1v0", &c.u1v0)?,
                u0v1: f("corners.u0v1", &c.u0v1)?,
                u1v1: f("corners.u1v1", &c.u1v1)?,
                between: c.between,
            })
        })
        .transpose()
}

fn map_law<P, Q, E>(
    law: &Option<Law<P>>,
    f: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
) -> Result<Option<Law<Q>>, E> {
    law.as_ref().map(|l| l.map_params("law", f)).transpose()
}

impl<P> VariableOffsetDef<P> {
    pub const TYPE: &'static str = "variable_offset";
    pub const BASE_NAME: &'static str = "VariableOffset";

    map_params! {
        VariableOffsetDef {
            body: copy,
            face: clone,
            corners: with(map_corners),
            law: with(map_law),
            along: copy,
        }
    }
}

impl FeatureInfo for VariableOffsetDef {
    fn references(&self) -> References {
        let mut references = References::default();
        references.body(self.body);
        add_faces(&mut references, &self.face);
        references
    }

    fn check(&self, ctx: &CheckContext<'_>) -> Result<(), String> {
        ctx.body(self.body)?;
        if let Some(face) = &self.face {
            check_faces(ctx, std::slice::from_ref(face), "face")?;
        }
        match (&self.corners, &self.law) {
            (Some(_), None) if self.along == OffsetAlong::V => {
                Err("distances at the corners run both ways; along is for a law".to_owned())
            }
            (Some(_), None) => Ok(()),
            (None, Some(law)) => law.check("the distance"),
            _ => Err(
                "a variable offset needs the distances at the face's four corners or a law along \
                 U or V, one of them"
                    .to_owned(),
            ),
        }
    }

    fn check_values(&self, value: &dyn Fn(ParamId) -> f64) -> Result<(), String> {
        let mut finite = true;
        self.map_params::<(), ()>(&mut |_, id| {
            finite &= value(*id).is_finite();
            Ok(())
        })
        .ok();
        if finite {
            Ok(())
        } else {
            Err("the distances of a variable offset must be numbers".to_owned())
        }
    }

    fn creates_bodies(&self) -> bool {
        true
    }

    fn changed_bodies(&self) -> ChangedBodies {
        ChangedBodies::none()
    }

    fn stored(&self) -> bool {
        true
    }
}

impl<K: Kernel> Evaluate<K> for VariableOffsetDef {
    fn evaluate(&self, ctx: &mut EvalContext<'_, K>) -> Result<FeatureOutput<K::Shape>, String> {
        let law = law_values(ctx, &self.law)?;
        let distances = match (&self.corners, &law) {
            (Some(c), None) => OffsetDistances::Corners {
                distances: [
                    ctx.param(c.u0v0)?,
                    ctx.param(c.u1v0)?,
                    ctx.param(c.u0v1)?,
                    ctx.param(c.u1v1)?,
                ],
                between: c.between,
            },
            (None, Some(law)) => OffsetDistances::Along {
                law,
                v: self.along == OffsetAlong::V,
            },
            _ => return Err("a variable offset needs its distances".to_owned()),
        };
        let shape = ctx.surface_body(self.body)?;
        let face = match &self.face {
            Some(face) => Some(ctx.face_on(self.body, &shape, face)?),
            None => None,
        };
        let sheet = ctx
            .kernel
            .variable_offset(&VariableOffsetSpec {
                feature: ctx.uid,
                body: &shape,
                face: face.as_ref(),
                distances,
            })
            .map_err(kernel_error)?;
        let mut output = FeatureOutput {
            tool: Some(sheet.clone()),
            ..FeatureOutput::default()
        };
        output.changes.push(BodyChange::Set(ctx.new_body(), sheet));
        Ok(output)
    }
}
