// SPDX-License-Identifier: MIT
//! Edit Surface: control points of a face of a surface body moved by
//! stored offsets, single ones or whole rows, the points round them
//! following within a radius. The offsets are of the face's control net at
//! this place of the timeline, first rebuilt with chosen degrees and patch
//! counts when `rebuild` says so; when what comes before changes the
//! face's shape the offsets are applied to its new net, when it changes
//! the net's size, or the degrees and patches saved with the moves, the
//! feature fails and says so. Sides and trimmed edges may be locked. The
//! face keeps its trims and its name, the body its id
//! ([`crate::surface_poles`]).

use std::marker::PhantomData;

use serde::{Deserialize, Serialize};

use super::face_refs::{add_faces, check_faces, kernel_error};
use super::mapping::map_params;
use super::{
    BodyChange, ChangedBodies, CheckContext, EvalContext, Evaluate, FeatureInfo, FeatureOutput,
    References,
};
use crate::ids::BodyUid;
use crate::kernel::Kernel;
use crate::parameters::ParamId;
use crate::surface_poles::{BorderLocks, NetFit, PoleMove, SurfaceEdit};
use crate::topo::FaceName;

/// Has no values; `P` only matches the other feature types.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EditSurfaceDef<P = ParamId> {
    /// The surface body whose face is edited.
    pub body: BodyUid,
    /// The face; none: the body's only face.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub face: Option<FaceName>,
    /// The net is rebuilt before the moves, its borders kept.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub rebuild: Option<NetFit>,
    /// The net the moves were made on: its control points in u and in v.
    pub net: [u32; 2],
    /// Its degrees and its patches in u and in v: a net of the same size
    /// with others has its control points in other places. None (designs
    /// saved before): not compared.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub degree: Option<[u32; 2]>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub patches: Option<[u32; 2]>,
    pub moves: Vec<PoleMove>,
    #[serde(default, skip_serializing_if = "BorderLocks::is_none")]
    pub locks: BorderLocks,
    #[serde(skip)]
    pub values: PhantomData<P>,
}

impl<P> EditSurfaceDef<P> {
    pub const TYPE: &'static str = "edit_surface";
    pub const BASE_NAME: &'static str = "EditSurface";

    map_params! {
        EditSurfaceDef {
            body: copy,
            face: clone,
            rebuild: copy,
            net: copy,
            degree: copy,
            patches: copy,
            moves: clone,
            locks: copy,
            values: phantom,
        }
    }

    /// What the kernel is given.
    pub fn edit(&self) -> SurfaceEdit<'_> {
        SurfaceEdit {
            rebuild: self.rebuild,
            net: self.net,
            degree: self.degree,
            patches: self.patches,
            moves: &self.moves,
            locks: self.locks,
        }
    }
}

/// Why the edit cannot be used, whatever the face is.
pub fn check_edit(edit: &SurfaceEdit<'_>) -> Result<(), String> {
    if let Some(fit) = &edit.rebuild {
        fit.check()?;
    }
    for item in edit.moves {
        if item.u.is_none() && item.v.is_none() {
            return Err(
                "a move names the control point's u and v, or one of them for a row".to_owned(),
            );
        }
        for (index, count, way) in [(item.u, edit.net[0], "U"), (item.v, edit.net[1], "V")] {
            if let Some(index) = index
                && index >= count
            {
                return Err(format!(
                    "the net has {count} control points in {way}, numbered from 0; there is \
                     none numbered {index}"
                ));
            }
        }
        if !item.offset.iter().all(|c| c.is_finite()) {
            return Err("the offset of a control point must be finite".to_owned());
        }
        if !(item.radius >= 0.0 && item.radius.is_finite()) {
            return Err(format!(
                "the radius the points round a moved one follow within is 0 or more, got {}",
                item.radius
            ));
        }
    }
    Ok(())
}

impl FeatureInfo for EditSurfaceDef {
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
        if self.moves.is_empty() {
            return Err("no control point is moved".to_owned());
        }
        check_edit(&self.edit())
    }

    fn changed_bodies(&self) -> ChangedBodies {
        ChangedBodies::these([self.body])
    }

    fn stored(&self) -> bool {
        true
    }
}

impl<K: Kernel> Evaluate<K> for EditSurfaceDef {
    fn evaluate(&self, ctx: &mut EvalContext<'_, K>) -> Result<FeatureOutput<K::Shape>, String> {
        let shape = ctx.surface_body(self.body)?;
        let face = match &self.face {
            Some(face) => Some(ctx.face_on(self.body, &shape, face)?),
            None => None,
        };
        let edited = ctx
            .kernel
            .edit_surface(&shape, face.as_ref(), &self.edit())
            .map_err(kernel_error)?;
        Ok(FeatureOutput {
            changes: vec![BodyChange::Set(self.body, edited)],
            ..FeatureOutput::default()
        })
    }
}
