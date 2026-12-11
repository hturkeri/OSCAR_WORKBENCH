// SPDX-License-Identifier: MIT
//! Faces named in STEP files by face selection sets.
//!
//! A selection set that holds faces (`SetMember::Face`) names them: STEP
//! export writes the set's name on each of its faces (the face's
//! `ADVANCED_FACE`), the name meshers read as the boundary's (patch's) name
//! (polyMesher, Gmsh, Fluent Meshing, STAR-CCM+). A member keeps its face by
//! its topological name, so the name follows the face through later
//! features as a face appearance does: [`faces_found`] finds every face
//! the name stands for now (each piece of a face a later feature split,
//! the face most like it where its name changed). A face in several sets
//! gets the first set's name (the order of the Browser's Selection Sets).
//! The faces are named in the body's shape, so every placement of the
//! body (each occurrence of its component) carries the names.

use std::collections::BTreeMap;
use std::str::FromStr;

use super::FaceLabel;
use crate::document::{Document, SetMember};
use crate::features::renamed::faces_found;
use crate::ids::BodyUid;
use crate::kernel::Kernel;
use crate::topo::FaceName;

impl<K: Kernel> Document<K> {
    /// The faces of a body that face selection sets name, by their index
    /// in the kernel's face order, each with its set's name (the first
    /// set's for a face in several); none when no set holds a face of it.
    pub(crate) fn face_labels(&self, uid: BodyUid) -> Vec<FaceLabel> {
        let wanted: Vec<(&str, &FaceName)> = self
            .selection_sets()
            .iter()
            .flat_map(|set| {
                set.members.iter().filter_map(move |member| match member {
                    SetMember::Face { body, face, .. } if *body == uid => {
                        Some((set.name.as_str(), face))
                    }
                    _ => None,
                })
            })
            .collect();
        if wanted.is_empty() {
            return Vec::new();
        }
        let Some(shape) = self.body_shape(uid) else {
            return Vec::new();
        };
        let faces: Vec<Vec<FaceName>> = self
            .kernel()
            .faces(shape)
            .unwrap_or_default()
            .into_iter()
            .map(|face| {
                face.names
                    .iter()
                    .filter_map(|n| FaceName::from_str(n).ok())
                    .collect()
            })
            .collect();
        let mut named: BTreeMap<usize, String> = BTreeMap::new();
        for (name, face) in wanted {
            for (index, _) in faces_found(&faces, face) {
                named.entry(index).or_insert_with(|| name.to_owned());
            }
        }
        named
            .into_iter()
            .map(|(face, name)| FaceLabel { face, name })
            .collect()
    }
}
