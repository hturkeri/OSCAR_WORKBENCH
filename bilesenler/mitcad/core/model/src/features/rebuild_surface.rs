// SPDX-License-Identifier: MIT
//! Rebuild Surface: a face of a surface body refitted with chosen degrees
//! and patch counts. Raising degrees and splitting patches keeps the
//! surface exactly; anything else is a least-squares fit whose largest
//! distance from the face is told, and refused past `tolerance`. The
//! borders are kept on request. The face keeps its trims and its name, the
//! body its id ([`crate::surface_poles`]).

use serde::{Deserialize, Serialize};

use super::face_refs::{add_faces, check_faces, kernel_error};
use super::mapping::map_params;
use super::{
    BodyChange, CheckContext, EvalContext, Evaluate, FeatureInfo, FeatureOutput, References,
};
use crate::ids::BodyUid;
use crate::kernel::Kernel;
use crate::parameters::ParamId;
use crate::surface_poles::{BorderHold, NetFit};
use crate::topo::FaceName;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RebuildSurfaceDef<P = ParamId> {
    /// The surface body whose face is refitted.
    pub body: BodyUid,
    /// The face; none: the body's only face.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub face: Option<FaceName>,
    /// The degrees and patch counts, none keeping the face's own.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub u_degree: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub v_degree: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub u_patches: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub v_patches: Option<u32>,
    /// What every edge of the face keeps, its trims too.
    #[serde(default, skip_serializing_if = "is_free")]
    pub borders: BorderHold,
    /// The farthest the rebuilt face may lie from the face (mm, more than
    /// 0); none: any distance.
    #[serde(default = "none", skip_serializing_if = "Option::is_none")]
    pub tolerance: Option<P>,
}

/// (Spelled out so that `P` needs no default of its own.)
fn none<P>() -> Option<P> {
    None
}

fn is_free(hold: &BorderHold) -> bool {
    *hold == BorderHold::Free
}

impl<P> RebuildSurfaceDef<P> {
    pub const TYPE: &'static str = "rebuild_surface";
    pub const BASE_NAME: &'static str = "RebuildSurface";

    map_params! {
        RebuildSurfaceDef {
            body: copy,
            face: clone,
            u_degree: copy,
            v_degree: copy,
            u_patches: copy,
            v_patches: copy,
            borders: copy,
            tolerance: option,
        }
    }

    pub fn fit(&self) -> NetFit {
        NetFit {
            u_degree: self.u_degree,
            v_degree: self.v_degree,
            u_patches: self.u_patches,
            v_patches: self.v_patches,
        }
    }
}

impl FeatureInfo for RebuildSurfaceDef {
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
        self.fit().check()
    }

    fn check_values(&self, value: &dyn Fn(ParamId) -> f64) -> Result<(), String> {
        if let Some(tolerance) = self.tolerance.map(value)
            && !(tolerance > 0.0 && tolerance.is_finite())
        {
            return Err(format!(
                "the tolerance of the rebuilt face must be greater than zero, got {tolerance}"
            ));
        }
        Ok(())
    }
}

impl<K: Kernel> Evaluate<K> for RebuildSurfaceDef {
    fn evaluate(&self, ctx: &mut EvalContext<'_, K>) -> Result<FeatureOutput<K::Shape>, String> {
        let tolerance = match self.tolerance {
            Some(tolerance) => Some(ctx.positive(tolerance)?),
            None => None,
        };
        let shape = ctx.surface_body(self.body)?;
        let face = match &self.face {
            Some(face) => Some(ctx.face_on(self.body, &shape, face)?),
            None => None,
        };
        let rebuilt = ctx
            .kernel
            .rebuild_surface(&shape, face.as_ref(), self.fit(), self.borders, tolerance)
            .map_err(kernel_error)?;
        let [u, v] = rebuilt.net;
        ctx.inform(if rebuilt.exact && rebuilt.deviation > 0.0 {
            // An offset face, say, is no net of control points itself.
            format!(
                "the face has {u} by {v} control points and lies at most {} mm from the face \
                 as it was, which had to be turned into control points first",
                distance(rebuilt.deviation)
            )
        } else if rebuilt.exact {
            format!("the face is the same surface with {u} by {v} control points")
        } else {
            format!(
                "the face has {u} by {v} control points and lies at most {} mm from the face \
                 as it was",
                distance(rebuilt.deviation)
            )
        });
        Ok(FeatureOutput {
            changes: vec![BodyChange::Set(self.body, rebuilt.shape)],
            ..FeatureOutput::default()
        })
    }
}

/// A distance (mm) with three figures.
fn distance(value: f64) -> String {
    if value < 1e-6 {
        "0.000001".to_owned()
    } else {
        // Digits after the point for three figures, from the value's size.
        let digits = (2.0 - value.log10().floor()).clamp(0.0, 9.0);
        format!("{value:.*}", digits as usize)
    }
}

#[cfg(test)]
mod tests {
    use super::distance;

    #[test]
    fn distances_have_three_figures() {
        assert_eq!(distance(0.012_345), "0.0123");
        assert_eq!(distance(12.345), "12.3");
        assert_eq!(distance(0.0), "0.000001");
        assert_eq!(distance(1234.5), "1234");
    }
}
