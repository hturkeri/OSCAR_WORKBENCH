// SPDX-License-Identifier: MIT
//! The `surface_poles` query (see `mihad-additions.md`, "Edit Surface and Refit
//! Surface"): the control net of a face of a surface body, its degrees,
//! knots, weights and control points, with a rebuild, moves and locks as
//! Edit Surface has them, or those of an Edit Surface. The points are in
//! the body's own coordinates, as the moves are. Nothing in the design
//! changes.

use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::ApiError;
use mitcad_model::Document;
use mitcad_model::features::FeatureDef;
use mitcad_model::features::edit_surface::check_edit;
use mitcad_model::ids::{BodyUid, FeatureUid};
use mitcad_model::kernel::Kernel;
use mitcad_model::surface_poles::{BorderLocks, NetFit, PoleMove, SurfaceEdit, SurfacePoles};
use mitcad_model::topo::FaceName;

/// The query: an Edit Surface's uid, or a body with the fields an Edit
/// Surface has; `before` reads the body as it was before that feature.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PolesQuery {
    #[serde(default)]
    feature: Option<FeatureUid>,
    #[serde(default)]
    body: Option<BodyUid>,
    #[serde(default)]
    face: Option<FaceName>,
    #[serde(default)]
    rebuild: Option<NetFit>,
    #[serde(default)]
    net: Option<[u32; 2]>,
    #[serde(default)]
    degree: Option<[u32; 2]>,
    #[serde(default)]
    patches: Option<[u32; 2]>,
    #[serde(default)]
    moves: Vec<PoleMove>,
    #[serde(default)]
    locks: BorderLocks,
    #[serde(default)]
    before: Option<FeatureUid>,
}

/// Rows of the net, one for each u.
fn rows<T: serde::Serialize>(values: &[T], v_count: u32) -> Value {
    let v_count = usize::try_from(v_count).unwrap_or(usize::MAX).max(1);
    values.chunks(v_count).map(|row| json!(row)).collect()
}

fn poles_json(body: BodyUid, face: Option<&FaceName>, net: &SurfacePoles, moved: bool) -> Value {
    let mut out = Map::new();
    out.insert("body".to_owned(), json!(body));
    if let Some(face) = face {
        out.insert("face".to_owned(), json!(face));
    }
    let fields = [
        ("degree", json!([net.u_degree, net.v_degree])),
        ("net", json!([net.u_count, net.v_count])),
        (
            "patches",
            json!([
                net.u_knots.len().saturating_sub(1),
                net.v_knots.len().saturating_sub(1)
            ]),
        ),
        ("closed", json!([net.u_closed, net.v_closed])),
        ("rational", json!(net.rational)),
        ("trimmed", json!(net.trimmed)),
        ("knots", json!([net.u_knots, net.v_knots])),
        (
            "multiplicities",
            json!([net.u_multiplicities, net.v_multiplicities]),
        ),
        ("poles", rows(&net.poles, net.v_count)),
        ("weights", rows(&net.weights, net.v_count)),
        ("locked", rows(&net.locked, net.v_count)),
        ("deviation", json!(net.deviation)),
    ];
    for (name, value) in fields {
        out.insert(name.to_owned(), value);
    }
    if moved {
        out.insert("moved".to_owned(), rows(&net.moved, net.v_count));
    }
    Value::Object(out)
}

/// Answers the query; `moved` is there when there are moves.
pub(crate) fn query<K: Kernel>(doc: &Document<K>, query: &PolesQuery) -> Result<Value, ApiError> {
    if let Some(uid) = query.feature {
        if query.body.is_some()
            || query.face.is_some()
            || query.rebuild.is_some()
            || query.net.is_some()
            || query.degree.is_some()
            || query.patches.is_some()
            || !query.moves.is_empty()
            || !query.locks.is_none()
            || query.before.is_some()
        {
            return Err(ApiError(
                "a feature brings its own body, face, net, moves and locks; give it alone"
                    .to_owned(),
            ));
        }
        let entry = doc
            .feature(uid)
            .ok_or_else(|| ApiError(format!("feature {uid} does not exist")))?;
        let FeatureDef::EditSurface(def) = &entry.def else {
            return Err(ApiError(format!(
                "feature {} is no Edit Surface; name a body to read a face's control points",
                entry.name
            )));
        };
        return answer(doc, def.body, def.face.as_ref(), &def.edit(), Some(uid));
    }
    let body = query.body.ok_or_else(|| {
        ApiError("body names the surface body whose control points are read".to_owned())
    })?;
    if !query.moves.is_empty() && query.net.is_none() {
        return Err(ApiError(
            "net gives the control points in u and in v the moves were made on".to_owned(),
        ));
    }
    let edit = SurfaceEdit {
        rebuild: query.rebuild,
        net: query.net.unwrap_or_default(),
        degree: query.degree,
        patches: query.patches,
        moves: &query.moves,
        locks: query.locks,
    };
    answer(doc, body, query.face.as_ref(), &edit, query.before)
}

fn answer<K: Kernel>(
    doc: &Document<K>,
    body: BodyUid,
    face: Option<&FaceName>,
    edit: &SurfaceEdit<'_>,
    before: Option<FeatureUid>,
) -> Result<Value, ApiError> {
    check_edit(edit).map_err(ApiError)?;
    let shape = match before {
        Some(uid) => doc.body_before(uid, body),
        None => doc.body_shape(body),
    }
    .ok_or_else(|| ApiError(format!("body {body} does not exist")))?;
    let net = doc
        .kernel()
        .surface_poles(shape, face, edit)
        .map_err(|e| ApiError(e.to_string()))?;
    Ok(poles_json(body, face, &net, !edit.moves.is_empty()))
}
