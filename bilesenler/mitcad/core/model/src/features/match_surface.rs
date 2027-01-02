// SPDX-License-Identifier: MIT
//! Match Surface (mitcad#455): a face of a surface body rebuilt against
//! another body: the side of the face nearest a chain of the target's
//! edges (named, or free edges of openings) moves onto that chain and
//! meets the target's face beside it through the edges (G0), tangent (G1)
//! or also curved as it (G2, or G3 with the curvature changing alike),
//! while the opposite side stays where it was. `face_edges` and
//! `face_openings` choose another chain of the face's edges (a hole's rim,
//! a trim), `range` a part of it. The face is the body's only one unless
//! `face` names it; it may be trimmed and have holes, which keep their
//! place in its parameters. The body keeps its id and the face its name.

use std::marker::PhantomData;

use serde::{Deserialize, Serialize};

use super::face_refs::{add_faces, check_faces, kernel_error};
use super::mapping::map_params;
use super::sheet_edges::{self, OpeningEdgesRef};
use super::{
    BodyChange, ChangedBodies, CheckContext, EvalContext, Evaluate, FeatureInfo, FeatureOutput,
    References,
};
use crate::exchange::BodyKind;
use crate::ids::BodyUid;
use crate::kernel::Kernel;
use crate::parameters::ParamId;
use crate::surface_modelling::{BodyEdges, MatchEdges};
use crate::surfaces::PatchContinuity;
use crate::topo::{EdgeName, FaceName};

/// Has no values; `P` only matches the other feature types.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MatchSurfaceDef<P = ParamId> {
    /// The surface body whose face is rebuilt.
    pub body: BodyUid,
    /// The face; none: the body's only face.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub face: Option<FaceName>,
    /// The body matched to.
    pub target: BodyUid,
    /// Named edges of the target's chain (with those of `openings`).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub edges: Vec<EdgeName>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub openings: Vec<OpeningEdgesRef>,
    /// The target's face beside the chain where an edge lies between two.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_face: Option<FaceName>,
    #[serde(default = "curvature", skip_serializing_if = "is_curvature")]
    pub continuity: PatchContinuity,
    /// Named edges of the face that are moved onto the chain (with those of
    /// `face_openings`), one chain; none: the side nearest the target.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub face_edges: Vec<EdgeName>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub face_openings: Vec<OpeningEdgesRef>,
    /// The part of the face's chain that is matched, from and to a share of
    /// its length, counted along the face's boundary (the face on the left
    /// seen against its normal); none: all of it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub range: Option<[f64; 2]>,
    /// The part of the target's chain it meets, counted the same way along;
    /// none: the same shares as `range`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_range: Option<[f64; 2]>,
    /// A version flag: whether a face that does not meet the target as
    /// asked, or comes apart from its neighbours, is refused. Matches saved
    /// without it (designs made before the result was measured) keep such a
    /// face with a warning until they are edited; adding or editing a match
    /// sets it where it is left out (`Document::resolve`). An explicit
    /// `false`, which the script exported from such a design adds it with,
    /// stays until it is edited.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub measured: Option<bool>,
    #[serde(skip)]
    pub values: PhantomData<P>,
}

fn curvature() -> PatchContinuity {
    PatchContinuity::G2
}

fn is_curvature(value: &PatchContinuity) -> bool {
    *value == PatchContinuity::G2
}

/// The least share of a chain a match takes.
const LEAST_RANGE: f64 = 0.01;

impl<P> MatchSurfaceDef<P> {
    pub const TYPE: &'static str = "match_surface";
    pub const BASE_NAME: &'static str = "MatchSurface";

    map_params! {
        MatchSurfaceDef {
            body: copy,
            face: clone,
            target: copy,
            edges: clone,
            openings: clone,
            target_face: clone,
            continuity: copy,
            face_edges: clone,
            face_openings: clone,
            range: copy,
            target_range: copy,
            measured: copy,
            values: phantom,
        }
    }
}

impl FeatureInfo for MatchSurfaceDef {
    fn references(&self) -> References {
        let mut references = References::default();
        references.body(self.body);
        add_faces(&mut references, &self.face);
        sheet_edges::add_chain_references(
            &mut references,
            self.target,
            &self.edges,
            &self.openings,
            &self.target_face,
        );
        references.edges(&self.face_edges);
        sheet_edges::add_references(&mut references, &self.face_openings);
        references
    }

    fn check(&self, ctx: &CheckContext<'_>) -> Result<(), String> {
        ctx.body(self.body)?;
        if let Some(face) = &self.face {
            check_faces(ctx, std::slice::from_ref(face), "face")?;
        }
        if self.target == self.body {
            return Err(format!("body {} cannot be matched to itself", self.body));
        }
        if !self.face_edges.is_empty() {
            ctx.edges(&self.face_edges)?;
        }
        sheet_edges::check(ctx, &self.face_openings)?;
        for (range, which) in [
            (self.range, "the face's edges"),
            (self.target_range, "the target's edges"),
        ] {
            if let Some([from, to]) = range
                && !(from >= 0.0 && to <= 1.0 && to - from >= LEAST_RANGE)
            {
                return Err(format!(
                    "the matched part of {which} runs from a smaller to a larger share of their \
                     length, both between 0 and 1, at least {LEAST_RANGE} apart; got {from} to {to}"
                ));
            }
        }
        sheet_edges::check_chain(
            ctx,
            self.target,
            &self.edges,
            &self.openings,
            &self.target_face,
        )
    }

    fn changed_bodies(&self) -> ChangedBodies {
        ChangedBodies::these([self.body]).using([self.target])
    }

    fn stored(&self) -> bool {
        true
    }
}

impl<K: Kernel> Evaluate<K> for MatchSurfaceDef {
    fn evaluate(&self, ctx: &mut EvalContext<'_, K>) -> Result<FeatureOutput<K::Shape>, String> {
        let shape = ctx.surface_body(self.body)?;
        if matches!(ctx.kernel.body_kind(&shape), Ok(BodyKind::Solid)) {
            return Err(format!(
                "body {} (from {}) is a solid; Match Surface rebuilds a face of a surface body",
                self.body,
                ctx.feature_name(self.body.feature)
            ));
        }
        let face = match &self.face {
            Some(face) => Some(ctx.face_on(self.body, &shape, face)?),
            None => None,
        };
        let face_edges = if self.face_edges.is_empty() {
            Vec::new()
        } else {
            ctx.require_edges(self.body, &shape, &self.face_edges)?
        };
        let resolved = sheet_edges::resolve(ctx, self.body, &shape, &self.face_openings)?;
        let face_openings = sheet_edges::kernel_openings(&resolved);
        let part = MatchEdges {
            edges: &face_edges,
            openings: &face_openings,
            range: self.range,
            target_range: self.target_range,
            keep_unmet: self.measured != Some(true),
        };
        let target = sheet_edges::resolve_chain(
            ctx,
            self.target,
            &self.edges,
            &self.openings,
            &self.target_face,
        )?;
        let openings = target.opening_edges();
        let edges = BodyEdges {
            body: &target.shape,
            edges: &target.edges,
            openings: &openings,
            face: target.face.as_ref(),
        };
        let matched = ctx
            .kernel
            .match_surface(&shape, face.as_ref(), &edges, self.continuity, &part)
            .map_err(kernel_error)?;
        ctx.warn_notes(&matched);
        Ok(FeatureOutput {
            changes: vec![BodyChange::Set(self.body, matched)],
            ..FeatureOutput::default()
        })
    }
}
