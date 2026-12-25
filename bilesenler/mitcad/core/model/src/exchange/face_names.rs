// SPDX-License-Identifier: MIT
//! Faces named in STEP files by face selection sets.
//!
//! A selection set that holds faces (`SetMember::Face`) names them: STEP
//! export writes the set's name on each of its faces (the face's
//! `ADVANCED_FACE`), the name meshers read as the boundary's (patch's) name
//! (polyMesher, Gmsh, Fluent Meshing, STAR-CCM+). A member keeps its face by
//! its topological name, so the name follows the face through later
//! features: every face the name stands for now (each piece of a face a
//! later feature split, the one face most like it where its name changed)
//! gets it, by the rules of `document/named_faces.rs`. A face in several
//! sets gets one name (there too).
//! The import reads the names back into selection sets
//! ([`Document::name_imported_faces`]).
//! The faces are named in the body's shape, so every placement of the
//! body (each occurrence of its component) carries the names.

use super::FaceLabel;
use crate::document::Document;
use crate::ids::BodyUid;
use crate::kernel::Kernel;

/// The most different face names of an imported body that become selection
/// sets.
const MOST_IMPORTED_NAMES: usize = 200;

impl<K: Kernel> Document<K> {
    /// The faces of a body that face selection sets name, by their index
    /// in the kernel's face order, each with its set's name; none when no
    /// set holds a face of it. With it a warning for each name that does not
    /// reach a face it is meant for.
    pub(crate) fn face_labels(&self, uid: BodyUid) -> (Vec<FaceLabel>, Vec<String>) {
        let written = self.written_face_names(uid);
        let labels = written
            .faces
            .into_iter()
            .map(|(face, name)| FaceLabel { face, name })
            .collect();
        (labels, written.warnings)
    }

    /// Names an imported body's faces as its file does: each name's
    /// selection set takes its faces. Returns what could not be named. A file
    /// that names nearly every face apart (some CAD systems number them)
    /// names no boundaries: its names are left out.
    pub(crate) fn name_imported_faces(&mut self, uid: BodyUid, faces: &[FaceLabel]) -> Vec<String> {
        let Some(shape) = self.body_shape(uid) else {
            return Vec::new();
        };
        let label = self.body_name(uid);
        let names: Vec<Option<String>> = match self.kernel().faces(shape) {
            Ok(faces) => faces
                .into_iter()
                .map(|f| f.names.into_iter().next())
                .collect(),
            Err(e) => return vec![format!("{label}: the names of its faces: {e}")],
        };
        let mut groups: Vec<(&str, Vec<String>)> = Vec::new();
        let mut lost = 0;
        for face in faces {
            let Some(found) = names.get(face.face).cloned().flatten() else {
                lost += 1;
                continue;
            };
            let name = face.name.trim();
            match groups.iter_mut().find(|(n, _)| *n == name) {
                Some((_, faces)) => faces.push(found),
                None => groups.push((name, vec![found])),
            }
        }
        let mut warnings = Vec::new();
        if groups.len() > MOST_IMPORTED_NAMES {
            return vec![format!(
                "{label}: its faces have {} different names: left unnamed",
                groups.len()
            )];
        }
        for (name, faces) in groups {
            if let Err(e) = self.name_faces(uid, &faces, Some(name)) {
                warnings.push(format!("{label}: face name {name:?} refused: {e}"));
            }
        }
        if lost > 0 {
            warnings.push(format!(
                "{label}: {lost} named faces not found in the body: left unnamed"
            ));
        }
        warnings
    }
}
