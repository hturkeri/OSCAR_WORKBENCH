// SPDX-License-Identifier: MIT
//! Ruled Surface (mitcad#455): a strip `distance` wide hanging off a chain
//! of a body's edges, as a new surface body: along the normal of the face
//! beside each edge, continuing the face, at an angle from its normal (or
//! from a direction), or along a fixed direction; `flip` the other way.
//! Neighbouring strips meet at sharp corners mitred or by a round sector.
//! Faces `<feature>:ruled(<edge>)` and `<feature>:corner(<vertex>)`. The
//! body is not changed.
//!
//! With `distance_law` the width, and with `angle_law` the angle mode's
//! angle, change along each chain: given at positions from 0 to 1 of its
//! length, running with the face beside it on the left seen against that
//! face's normal (a closed chain from the start of its first edge), the
//! other way round with `reverse_laws`. With `both_sides` a second strip,
//! `<feature>:opposite(<edge>)`, lies opposite the first.

use serde::{Deserialize, Serialize};

use super::face_refs::{add_faces, kernel_error};
use super::mapping::map_params;
use super::sheet_edges::{self, OpeningEdgesRef};
use super::{
    BodyChange, ChangedBodies, CheckContext, EvalContext, Evaluate, FeatureInfo, FeatureOutput,
    References, is_false,
};
use crate::ids::BodyUid;
use crate::kernel::Kernel;
use crate::parameters::ParamId;
use crate::surface_laws::Law;
use crate::surface_modelling::{RuledCorners, RuledMode, RuledSpec};
use crate::topo::{EdgeName, FaceName};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuledSurfaceDef<P = ParamId> {
    pub body: BodyUid,
    /// Edges of the body that join into chains (with those of
    /// `openings`).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub edges: Vec<EdgeName>,
    /// Free edges of the body, of its openings.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub openings: Vec<OpeningEdgesRef>,
    /// The face beside the chain where an edge lies between two faces.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub face: Option<FaceName>,
    /// The strip's width (mm, more than 0); this or `distance_law`.
    #[serde(default = "Default::default", skip_serializing_if = "Option::is_none")]
    pub distance: Option<P>,
    #[serde(default, skip_serializing_if = "RuledMode::is_normal")]
    pub mode: RuledMode,
    /// The angle mode's angle (radians, from the normal or `direction`).
    #[serde(default = "Default::default", skip_serializing_if = "Option::is_none")]
    pub angle: Option<P>,
    /// The direction mode's direction, or the angle mode's reference.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub direction: Option<[f64; 3]>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub flip: bool,
    #[serde(default, skip_serializing_if = "RuledCorners::is_mitre")]
    pub corners: RuledCorners,
    /// The width along each chain (mm, more than 0 everywhere).
    #[serde(default = "Default::default", skip_serializing_if = "Option::is_none")]
    pub distance_law: Option<Law<P>>,
    /// The angle mode's angle along each chain, in place of `angle`.
    #[serde(default = "Default::default", skip_serializing_if = "Option::is_none")]
    pub angle_law: Option<Law<P>>,
    /// The laws' positions counted from the chain's other end.
    #[serde(default, skip_serializing_if = "is_false")]
    pub reverse_laws: bool,
    /// A second strip opposite the first.
    #[serde(default, skip_serializing_if = "is_false")]
    pub both_sides: bool,
}

fn map_distance_law<P, Q, E>(
    law: &Option<Law<P>>,
    f: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
) -> Result<Option<Law<Q>>, E> {
    law.as_ref()
        .map(|l| l.map_params("distance_law", f))
        .transpose()
}

fn map_angle_law<P, Q, E>(
    law: &Option<Law<P>>,
    f: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
) -> Result<Option<Law<Q>>, E> {
    law.as_ref()
        .map(|l| l.map_params("angle_law", f))
        .transpose()
}

/// A law with its values now.
pub(super) fn law_values<K: Kernel>(
    ctx: &mut EvalContext<'_, K>,
    law: &Option<Law<ParamId>>,
) -> Result<Option<Law<f64>>, String> {
    law.as_ref()
        .map(|l| l.map_params("", &mut |_, id: &ParamId| ctx.param(*id)))
        .transpose()
}

impl<P> RuledSurfaceDef<P> {
    pub const TYPE: &'static str = "ruled_surface";
    pub const BASE_NAME: &'static str = "RuledSurface";

    map_params! {
        RuledSurfaceDef {
            body: copy,
            edges: clone,
            openings: clone,
            face: clone,
            distance: option,
            mode: copy,
            angle: option,
            direction: copy,
            flip: copy,
            corners: copy,
            distance_law: with(map_distance_law),
            angle_law: with(map_angle_law),
            reverse_laws: copy,
            both_sides: copy,
        }
    }
}

/// The unit vector of a direction of some length.
fn unit(direction: [f64; 3]) -> Result<[f64; 3], String> {
    let length = direction.iter().map(|v| v * v).sum::<f64>().sqrt();
    if !length.is_finite() || length < 1e-12 {
        return Err(format!(
            "the direction must have some length, got {direction:?}"
        ));
    }
    Ok(direction.map(|v| v / length))
}

impl FeatureInfo for RuledSurfaceDef {
    fn references(&self) -> References {
        let mut references = References::default();
        references.body(self.body);
        references.edges(&self.edges);
        sheet_edges::add_references(&mut references, &self.openings);
        add_faces(&mut references, &self.face);
        references
    }

    fn check(&self, ctx: &CheckContext<'_>) -> Result<(), String> {
        ctx.body(self.body)?;
        if self.edges.is_empty() && self.openings.is_empty() {
            return Err("no edges selected".to_owned());
        }
        if !self.edges.is_empty() {
            ctx.edges(&self.edges)?;
        }
        sheet_edges::check(ctx, &self.openings)?;
        if let Some(face) = &self.face {
            super::face_refs::check_faces(ctx, std::slice::from_ref(face), "face")?;
        }
        match self.mode {
            RuledMode::Direction if self.direction.is_none() => {
                return Err("a ruled surface along a direction needs the direction".to_owned());
            }
            RuledMode::Angle if self.angle.is_none() && self.angle_law.is_none() => {
                return Err("a ruled surface at an angle needs the angle".to_owned());
            }
            _ => {}
        }
        match (&self.distance, &self.distance_law) {
            (None, None) => {
                return Err(
                    "a ruled surface needs its distance or a distance along the edges".to_owned(),
                );
            }
            (Some(_), Some(_)) => {
                return Err(
                    "a ruled surface has one distance or one that changes along the edges, not both"
                        .to_owned(),
                );
            }
            (None, Some(law)) => law.check("the ruled surface's distance")?,
            _ => {}
        }
        if let Some(law) = &self.angle_law {
            if self.mode != RuledMode::Angle {
                return Err(
                    "an angle that changes along the edges is for a ruled surface at an angle"
                        .to_owned(),
                );
            }
            if self.angle.is_some() {
                return Err(
                    "a ruled surface has one angle or one that changes along the edges, not both"
                        .to_owned(),
                );
            }
            law.check("the ruled surface's angle")?;
        }
        if self.reverse_laws && self.distance_law.is_none() && self.angle_law.is_none() {
            return Err(
                "reverse_laws is for a distance or an angle that changes along the edges"
                    .to_owned(),
            );
        }
        if let Some(direction) = self.direction {
            unit(direction)?;
        }
        Ok(())
    }

    fn check_values(&self, value: &dyn Fn(ParamId) -> f64) -> Result<(), String> {
        let widths = self.distance.iter().chain(
            self.distance_law
                .iter()
                .flat_map(|law| law.points.iter().map(|p| &p.value)),
        );
        for id in widths {
            let distance = value(*id);
            if !(distance > 0.0 && distance.is_finite()) {
                return Err(format!(
                    "the ruled surface's distance must be greater than zero, got {distance}"
                ));
            }
        }
        let mut angles = self.angle.iter().chain(
            self.angle_law
                .iter()
                .flat_map(|law| law.points.iter().map(|p| &p.value)),
        );
        if !angles.all(|id| value(*id).is_finite()) {
            return Err("the ruled surface's angle must be a number".to_owned());
        }
        Ok(())
    }

    fn creates_bodies(&self) -> bool {
        true
    }

    fn changed_bodies(&self) -> ChangedBodies {
        ChangedBodies::uses([self.body])
    }

    fn stored(&self) -> bool {
        true
    }
}

impl<K: Kernel> Evaluate<K> for RuledSurfaceDef {
    fn evaluate(&self, ctx: &mut EvalContext<'_, K>) -> Result<FeatureOutput<K::Shape>, String> {
        let distance = match self.distance {
            Some(id) => ctx.positive(id)?,
            None => 0.0,
        };
        for point in self.distance_law.iter().flat_map(|law| &law.points) {
            ctx.positive(point.value)?;
        }
        let distance_law = law_values(ctx, &self.distance_law)?;
        let angle_law = law_values(ctx, &self.angle_law)?;
        let angle = match self.angle {
            Some(id) => ctx.param(id)?,
            None => 0.0,
        };
        let shape = ctx.surface_body(self.body)?;
        let edges = if self.edges.is_empty() {
            Vec::new()
        } else {
            ctx.require_edges(self.body, &shape, &self.edges)?
        };
        let resolved = sheet_edges::resolve(ctx, self.body, &shape, &self.openings)?;
        let openings = sheet_edges::kernel_openings(&resolved);
        let face = match &self.face {
            Some(face) => Some(ctx.face_on(self.body, &shape, face)?),
            None => None,
        };
        let spec = RuledSpec {
            feature: ctx.uid,
            body: &shape,
            edges: &edges,
            openings: &openings,
            face: face.as_ref(),
            distance,
            mode: self.mode,
            angle,
            direction: self.direction.map(unit).transpose()?,
            flip: self.flip,
            corners: self.corners,
            distance_law: distance_law.as_ref(),
            angle_law: angle_law.as_ref(),
            reverse_laws: self.reverse_laws,
            both_sides: self.both_sides,
        };
        let strip = ctx.kernel.ruled_surface(&spec).map_err(kernel_error)?;
        let mut output = FeatureOutput {
            tool: Some(strip.clone()),
            ..FeatureOutput::default()
        };
        output.changes.push(BodyChange::Set(ctx.new_body(), strip));
        Ok(output)
    }
}
