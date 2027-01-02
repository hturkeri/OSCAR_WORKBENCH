// SPDX-License-Identifier: MIT
//! Named faces (`mihad-additions.md`, "Named faces"): the commands `name_faces`,
//! `rename_named_face`, `delete_named_face` and `clear_named_faces` of MitCad
//! 0.81 with the named faces patch, run on the selection sets that hold faces
//! (`mitcad_model`'s `document/named_faces.rs`), the `named_faces` query and
//! the names in the report and in an export's result.

use serde::Deserialize;
use serde_json::{Value, json};

use super::ApiError;
use super::dispatch::named_enum;
use mitcad_model::Document;
use mitcad_model::ids::BodyUid;
use mitcad_model::kernel::Kernel;

named_enum! {
    #[derive(Debug, Deserialize)]
    #[serde(tag = "cmd", rename_all = "snake_case", deny_unknown_fields)]
    pub(crate) enum NamedFaceCommand {
        "name_faces" => Name {
            uid: BodyUid,
            faces: Vec<String>,
            /// Left out or null: the faces lose their names.
            #[serde(default)]
            name: Option<String>,
        },
        "rename_named_face" => Rename { name: String, new_name: String },
        "delete_named_face" => Delete { name: String },
        "clear_named_faces" => Clear { uid: BodyUid },
    }
}

fn failed(error: mitcad_model::ModelError) -> ApiError {
    ApiError(error.to_string())
}

pub(crate) fn run<K: Kernel>(
    doc: &mut Document<K>,
    command: NamedFaceCommand,
) -> Result<Value, ApiError> {
    Ok(match command {
        NamedFaceCommand::Name { uid, faces, name } => {
            let count = doc
                .name_faces(uid, &faces, name.as_deref())
                .map_err(failed)?;
            json!({"name": name.as_deref().map(str::trim), "faces": count})
        }
        NamedFaceCommand::Rename { name, new_name } => {
            doc.rename_selection_set(&name, &new_name).map_err(failed)?;
            json!({"name": new_name.trim()})
        }
        NamedFaceCommand::Delete { name } => {
            doc.delete_selection_set(&name).map_err(failed)?;
            json!({"name": name.trim()})
        }
        NamedFaceCommand::Clear { uid } => {
            json!({"cleared": doc.clear_named_faces(uid).map_err(failed)?})
        }
    })
}

/// The `named_faces` query: every selection set that names faces, with how
/// it finds them now; with a body, only the members on it.
pub(crate) fn named_faces_json<K: Kernel>(doc: &Document<K>, body: Option<BodyUid>) -> Value {
    let mut report = doc.named_face_report();
    if let Some(body) = body {
        for named in &mut report {
            named.members.retain(|m| m.body == body);
        }
    }
    json!({"named_faces": report})
}

/// The report's `named_faces`; none when no selection set holds a face.
pub(crate) fn report_json<K: Kernel>(doc: &Document<K>) -> Option<Value> {
    doc.has_named_faces()
        .then(|| json!(doc.named_face_report()))
}

/// The names a STEP export wrote.
pub(crate) fn exported_json(named: &[(String, BodyUid, usize)]) -> Value {
    named
        .iter()
        .map(|(name, body, faces)| json!({"name": name, "body": body, "faces": faces}))
        .collect()
}
