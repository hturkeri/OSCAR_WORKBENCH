// SPDX-License-Identifier: MIT
//! Section Surface: one surface whose sections square to a spine are
//! lines, arcs, conics or cubics between guides, as a new surface body.
//! The spine and the guides are each a chain of sketch curves or of a
//! body's edges ([`BoundaryCurveRef`]); every guide must cross each plane
//! square to the spine. The sections run from `start` to `end`:
//! - `line`: straight;
//! - `arc`: through `middle` too, or with `radius` (`flip` the other side);
//! - `conic`: by two of `apex` (where its end tangents meet), `shoulder`
//!   (a guide it runs through) and `rho`;
//! - `cubic`: leaving `start` and `end`, chains of edges, tangent to the
//!   faces beside them.
//!
//! The surface's faces are `<feature>:section`. The bodies are not
//! changed.

use serde::{Deserialize, Serialize};

use super::boundary_surface::{BoundaryCurveRef, Role, curves_of, openings_of, read};
use super::face_refs::kernel_error;
use super::mapping::map_params;
use super::sheet_edges;
use super::{
    BodyChange, ChangedBodies, CheckContext, EvalContext, Evaluate, FeatureInfo, FeatureOutput,
    References, is_false,
};
use crate::kernel::Kernel;
use crate::parameters::ParamId;
use crate::surface_laws::{SectionShape, SectionSpec};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SectionSurfaceDef<P = ParamId> {
    pub shape: SectionShape,
    /// The curve the sections' planes are square to.
    pub spine: BoundaryCurveRef,
    pub start: BoundaryCurveRef,
    pub end: BoundaryCurveRef,
    /// An arc's third guide, between its ends.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub middle: Option<BoundaryCurveRef>,
    /// Or an arc's radius (mm, more than 0): the shorter arc.
    #[serde(default = "Default::default", skip_serializing_if = "Option::is_none")]
    pub radius: Option<P>,
    /// The arc of the radius that bulges to the other side.
    #[serde(default, skip_serializing_if = "is_false")]
    pub flip: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub apex: Option<BoundaryCurveRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub shoulder: Option<BoundaryCurveRef>,
    /// More than 0, less than 1: less than a half an ellipse, a half a
    /// parabola, more a hyperbola.
    #[serde(default = "Default::default", skip_serializing_if = "Option::is_none")]
    pub rho: Option<P>,
}

impl<P> SectionSurfaceDef<P> {
    pub const TYPE: &'static str = "section_surface";
    pub const BASE_NAME: &'static str = "SectionSurface";

    map_params! {
        SectionSurfaceDef {
            shape: copy,
            spine: clone,
            start: clone,
            end: clone,
            middle: clone,
            radius: option,
            flip: copy,
            apex: clone,
            shoulder: clone,
            rho: option,
        }
    }

    /// The spine and the guides there are, each with what it is.
    fn chains(&self) -> impl Iterator<Item = (&'static str, &BoundaryCurveRef)> {
        [
            ("spine", Some(&self.spine)),
            ("start guide", Some(&self.start)),
            ("end guide", Some(&self.end)),
            ("middle guide", self.middle.as_ref()),
            ("apex guide", self.apex.as_ref()),
            ("shoulder guide", self.shoulder.as_ref()),
        ]
        .into_iter()
        .filter_map(|(what, curve)| curve.map(|curve| (what, curve)))
    }

    /// The same chains to change.
    pub(crate) fn chains_mut(&mut self) -> impl Iterator<Item = &mut BoundaryCurveRef> {
        [&mut self.spine, &mut self.start, &mut self.end]
            .into_iter()
            .chain(&mut self.middle)
            .chain(&mut self.apex)
            .chain(&mut self.shoulder)
    }

    /// Whether the fields are the ones the shape is made from.
    fn check_shape(&self) -> Result<(), String> {
        let arc = self.middle.is_some() || self.radius.is_some() || self.flip;
        let conic = [
            self.apex.is_some(),
            self.shoulder.is_some(),
            self.rho.is_some(),
        ]
        .into_iter()
        .filter(|given| *given)
        .count();
        if arc && self.shape != SectionShape::Arc {
            return Err("a middle guide, a radius and flip are for arc sections".to_owned());
        }
        if conic > 0 && self.shape != SectionShape::Conic {
            return Err("an apex, a shoulder and rho are for conic sections".to_owned());
        }
        match self.shape {
            SectionShape::Arc if self.middle.is_some() == self.radius.is_some() => {
                Err("arc sections need a middle guide or a radius, one of them".to_owned())
            }
            SectionShape::Arc if self.flip && self.radius.is_none() => Err(
                "flip chooses between the arcs of a radius; a middle guide gives the side"
                    .to_owned(),
            ),
            SectionShape::Conic if conic != 2 => {
                Err("conic sections need two of an apex guide, a shoulder guide and rho".to_owned())
            }
            SectionShape::Cubic if self.start.body.is_none() || self.end.body.is_none() => Err(
                "cubic sections leave faces: choose edges of a body as their start and end"
                    .to_owned(),
            ),
            _ => Ok(()),
        }
    }
}

fn check_radius(radius: f64) -> Result<f64, String> {
    if radius > 0.0 && radius.is_finite() {
        Ok(radius)
    } else {
        Err(format!(
            "the radius of arc sections must be greater than zero, got {radius}"
        ))
    }
}

fn check_rho(rho: f64) -> Result<f64, String> {
    if rho > 0.0 && rho < 1.0 {
        Ok(rho)
    } else {
        Err(format!(
            "rho lies between 0 and 1 (a half is a parabola), got {rho}"
        ))
    }
}

impl FeatureInfo for SectionSurfaceDef {
    fn references(&self) -> References {
        let mut references = References::default();
        for (_, curve) in self.chains() {
            if let Some(sketch) = curve.sketch {
                references.features.insert(sketch);
            }
            if let Some(feature) = curve.feature {
                references.features.insert(feature);
            }
            if let Some(body) = curve.body {
                sheet_edges::add_chain_references(
                    &mut references,
                    body,
                    &curve.edges,
                    &curve.openings,
                    &curve.face,
                );
            }
        }
        references
    }

    fn check(&self, ctx: &CheckContext<'_>) -> Result<(), String> {
        self.check_shape()?;
        for (what, curve) in self.chains() {
            if curve.to_face.is_some() || curve.normal_to.is_some() {
                return Err(format!("the {what} meets no face"));
            }
            if curve.point.is_some() {
                return Err(format!("the {what} is curves or edges, not a point"));
            }
            if !curve.continuity.is_g0() {
                return Err(format!(
                    "the {what} has no continuity: cubic sections are tangent to the faces beside \
                     their ends"
                ));
            }
            if !curve.portions.is_empty() {
                return Err(format!("the {what} is taken whole: it keeps no portions"));
            }
            curve
                .check(ctx, Role::Network)
                .map_err(|error| format!("the {what}: {error}"))?;
        }
        Ok(())
    }

    fn check_values(&self, value: &dyn Fn(ParamId) -> f64) -> Result<(), String> {
        if let Some(radius) = self.radius {
            check_radius(value(radius))?;
        }
        if let Some(rho) = self.rho {
            check_rho(value(rho))?;
        }
        Ok(())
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

impl<K: Kernel> Evaluate<K> for SectionSurfaceDef {
    fn evaluate(&self, ctx: &mut EvalContext<'_, K>) -> Result<FeatureOutput<K::Shape>, String> {
        let radius = match self.radius {
            Some(id) => Some(check_radius(ctx.param(id)?)?),
            None => None,
        };
        let rho = match self.rho {
            Some(id) => Some(check_rho(ctx.param(id)?)?),
            None => None,
        };
        let read = self
            .chains()
            .map(|(_, curve)| read(ctx, curve, Role::Network))
            .collect::<Result<Vec<_>, _>>()?;
        let openings = openings_of(&read);
        let curves = curves_of(&read, &openings);
        let at = |wanted: &str| {
            self.chains()
                .position(|(what, _)| what == wanted)
                .map(|i| &curves[i])
        };
        let spec = SectionSpec {
            feature: ctx.uid,
            shape: self.shape,
            spine: &curves[0],
            start: &curves[1],
            end: &curves[2],
            middle: at("middle guide"),
            radius,
            flip: self.flip,
            apex: at("apex guide"),
            shoulder: at("shoulder guide"),
            rho,
        };
        let surface = ctx.kernel.section_surface(&spec).map_err(kernel_error)?;
        let mut output = FeatureOutput {
            tool: Some(surface.clone()),
            ..FeatureOutput::default()
        };
        output
            .changes
            .push(BodyChange::Set(ctx.new_body(), surface));
        Ok(output)
    }
}
