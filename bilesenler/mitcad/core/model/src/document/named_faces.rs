// SPDX-License-Identifier: MIT
//! Named faces: the faces that selection sets hold, seen as names of faces
//! (a mesher's boundary names, `exchange/face_names.rs`).
//!
//! Designs and scripts of MitCad 0.81 with the named faces patch keep a list
//! `named_faces` (a name and the faces it names) and the commands
//! `name_faces`, `rename_named_face`, `delete_named_face` and
//! `clear_named_faces`. Here a named face is a selection set with face
//! members: the design file's list becomes selection sets when it is read
//! (`DocState::adopt_named_faces`) and is written beside them, for scripts
//! that read the file; the commands change selection sets, and
//! [`Document::named_face_report`] says how each name finds its faces now.
//!
//! One rule goes further than a selection set's: a face has one name.
//! [`Document::name_faces`] takes the faces out of the other sets, and where
//! two sets reach the same face, the one that finds it by its own name comes
//! before one that finds it renamed, then the first in order.

use std::collections::{BTreeMap, BTreeSet};
use std::str::FromStr;

use serde::{Deserialize, Serialize};

use super::bodies::faces_label;
use super::selection_sets::{SelectionSet, SetMember};
use super::{DocState, Document, ModelError, invalid};
use crate::assembly::Assembly;
use crate::features::OccurrencePath;
use crate::features::renamed::faces_found;
use crate::ids::{BodyUid, ComponentUid};
use crate::kernel::Kernel;
use crate::topo::FaceName;

/// The most characters a name may have.
pub const NAMED_FACE_NAME_LIMIT: usize = 255;

/// A named face of a design file.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct NamedFaceFile {
    pub name: String,
    #[serde(default)]
    pub faces: Vec<NamedFaceMemberFile>,
}

/// A face of a [`NamedFaceFile`].
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct NamedFaceMemberFile {
    pub body: BodyUid,
    pub face: FaceName,
}

/// How a named face's member finds its face.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NamedFaceMemberStatus {
    /// By its own name.
    Ok,
    /// The one face most like it: a later change renamed it.
    Renamed,
    /// Several faces are equally like it: none is named.
    Ambiguous,
    /// No face.
    Lost,
    /// Its body is not at the timeline marker.
    NoBody,
    /// Another named face has the face (`taken_by`).
    Conflict,
}

/// How a named face finds its faces.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NamedFaceStatus {
    Ok,
    /// All found, some under another name.
    Renamed,
    /// Some found.
    Partial,
    /// None found.
    Lost,
    /// It has no members.
    Empty,
}

/// A member of a named face as it is now.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct NamedFaceMemberState {
    pub body: BodyUid,
    pub body_name: String,
    pub face: String,
    pub status: NamedFaceMemberStatus,
    /// The names of the faces found.
    pub found: Vec<String>,
    /// The named face that has the face, in a conflict.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub taken_by: Option<String>,
    /// The faces equally like it, when ambiguous.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub candidates: Vec<String>,
}

/// A named face as it is now: `faces` counts the faces that get the name.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct NamedFaceState {
    pub name: String,
    pub status: NamedFaceStatus,
    pub faces: usize,
    pub members: Vec<NamedFaceMemberState>,
}

/// The names STEP writes on a body's faces, and what it does not write.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub(crate) struct WrittenFaceNames {
    /// By the face's index in the kernel's face order.
    pub faces: BTreeMap<usize, String>,
    pub warnings: Vec<String>,
}

/// A member with the faces it finds.
struct Resolved {
    state: NamedFaceMemberState,
    /// The faces' indices in the kernel's face order.
    indices: Vec<usize>,
    /// Whether they are found by the member's own name.
    exact: bool,
}

/// The faces a member finds.
struct Found {
    status: NamedFaceMemberStatus,
    indices: Vec<usize>,
    names: Vec<String>,
    candidates: Vec<String>,
}

impl Found {
    fn none(status: NamedFaceMemberStatus) -> Self {
        Self {
            status,
            indices: Vec::new(),
            names: Vec::new(),
            candidates: Vec::new(),
        }
    }
}

fn checked_name(name: &str) -> Result<String, String> {
    let name = name.trim();
    if name.is_empty() {
        return Err("the named face needs a name".to_owned());
    }
    if name.chars().any(char::is_control) {
        return Err("the name of a named face has a control character".to_owned());
    }
    if name.chars().count() > NAMED_FACE_NAME_LIMIT {
        return Err(format!(
            "the name of a named face is longer than {NAMED_FACE_NAME_LIMIT} characters"
        ));
    }
    Ok(name.to_owned())
}

/// `1 face` or `3 faces`.
fn count_faces(count: usize) -> String {
    if count == 1 {
        "1 face".to_owned()
    } else {
        format!("{count} faces")
    }
}

/// The occurrence that shows a body of a component: the component's first
/// placement (empty for the root's own bodies).
fn first_occurrence(assembly: &Assembly, component: ComponentUid) -> OccurrencePath {
    OccurrencePath(
        assembly
            .paths_to(component)
            .into_iter()
            .next()
            .unwrap_or_default(),
    )
}

/// A set's face members with their body and face.
fn face_members(set: &SelectionSet) -> impl Iterator<Item = (BodyUid, &FaceName)> {
    set.members.iter().filter_map(|member| match member {
        SetMember::Face { body, face, .. } => Some((*body, face)),
        _ => None,
    })
}

/// Whether a set names faces: it has face members, or no members at all (a
/// named face whose faces' features are deleted).
fn names_faces(set: &SelectionSet) -> bool {
    set.members.is_empty() || face_members(set).next().is_some()
}

/// The faces a reference finds among a body's (each face's names).
fn resolve_member(reference: &FaceName, faces: Option<&[Vec<FaceName>]>) -> Found {
    let Some(faces) = faces else {
        return Found::none(NamedFaceMemberStatus::NoBody);
    };
    let found = faces_found(faces, reference);
    if found.is_empty() {
        return Found::none(NamedFaceMemberStatus::Lost);
    }
    let exact = found.iter().all(|(_, name)| name.matches(reference));
    if !exact {
        // The pieces of one face are one candidate.
        let mut bases: Vec<String> = found
            .iter()
            .map(|(_, name)| {
                let mut base = (*name).clone();
                base.split.truncate(reference.split.len());
                base.to_string()
            })
            .collect();
        bases.sort();
        bases.dedup();
        if bases.len() > 1 {
            return Found {
                candidates: bases,
                ..Found::none(NamedFaceMemberStatus::Ambiguous)
            };
        }
    }
    Found {
        status: if exact {
            NamedFaceMemberStatus::Ok
        } else {
            NamedFaceMemberStatus::Renamed
        },
        indices: found.iter().map(|(i, _)| *i).collect(),
        names: found.iter().map(|(_, name)| name.to_string()).collect(),
        candidates: Vec::new(),
    }
}

impl NamedFaceFile {
    /// The entry with its name trimmed; an error for a name that is none.
    pub(crate) fn checked(mut self) -> Result<Self, String> {
        self.name = checked_name(&self.name)?;
        Ok(self)
    }
}

impl DocState {
    /// The selection sets' faces as the design file's `named_faces`: each
    /// set with faces, each of its faces once.
    pub(crate) fn named_faces_file(&self) -> Vec<NamedFaceFile> {
        self.selection_sets
            .iter()
            .filter_map(|set| {
                let mut faces: Vec<NamedFaceMemberFile> = Vec::new();
                let mut listed: BTreeSet<(BodyUid, String)> = BTreeSet::new();
                for (body, face) in face_members(set) {
                    if listed.insert((body, face.to_string())) {
                        faces.push(NamedFaceMemberFile {
                            body,
                            face: face.clone(),
                        });
                    }
                }
                (!faces.is_empty()).then(|| NamedFaceFile {
                    name: set.name.clone(),
                    faces,
                })
            })
            .collect()
    }

    /// Takes the faces of a design file's `named_faces` into the selection
    /// sets, each into the set of its name (made when there is none). The
    /// list decides which faces are named, since scripts edit it: a set's
    /// face the list does not have leaves the set, and a set of nothing but
    /// such faces goes. Returns what was left out, as load warnings.
    pub(crate) fn adopt_named_faces(&mut self, named: Vec<NamedFaceFile>) -> Vec<String> {
        let mut warnings = Vec::new();
        self.selection_sets.retain_mut(|set| {
            let listed: BTreeSet<(BodyUid, String)> = named
                .iter()
                .filter(|n| n.name == set.name)
                .flat_map(|n| n.faces.iter().map(|m| (m.body, m.face.to_string())))
                .collect();
            let before = set.members.len();
            set.members.retain(|m| match m {
                SetMember::Face { body, face, .. } => listed.contains(&(*body, face.to_string())),
                _ => true,
            });
            before == 0 || !set.members.is_empty() || named.iter().any(|n| n.name == set.name)
        });
        for NamedFaceFile { name, faces } in named {
            let i = self
                .selection_sets
                .iter()
                .position(|s| s.name == name)
                .unwrap_or_else(|| {
                    self.selection_sets.push(SelectionSet {
                        name: name.clone(),
                        members: Vec::new(),
                    });
                    self.selection_sets.len() - 1
                });
            let mut has: BTreeSet<(BodyUid, String)> = face_members(&self.selection_sets[i])
                .map(|(body, face)| (body, face.to_string()))
                .collect();
            let mut lost = 0;
            for NamedFaceMemberFile { body, face } in faces {
                let Some(component) = self.entry(body.feature).map(|entry| entry.component) else {
                    lost += 1;
                    continue;
                };
                if has.insert((body, face.to_string())) {
                    let occurrence = first_occurrence(&self.assembly, component);
                    self.selection_sets[i].members.push(SetMember::Face {
                        body,
                        face,
                        occurrence,
                    });
                }
            }
            if lost > 0 {
                warnings.push(format!(
                    "Named face {name}: {} of bodies the design does not have left out",
                    count_faces(lost)
                ));
            }
        }
        warnings
    }
}

impl<K: Kernel> Document<K> {
    /// Whether a selection set holds faces.
    pub fn has_named_faces(&self) -> bool {
        self.selection_sets()
            .iter()
            .any(|set| face_members(set).next().is_some())
    }

    /// The canonical names of faces of a body at the marker, each checked
    /// to find a face there.
    fn checked_faces(&self, uid: BodyUid, faces: &[String]) -> Result<Vec<String>, ModelError> {
        if faces.is_empty() {
            return Err(invalid("no faces are given"));
        }
        let shape = self
            .body_shape(uid)
            .ok_or_else(|| invalid(format!("body {uid} does not exist at the timeline marker")))?;
        let mut names = Vec::with_capacity(faces.len());
        for face in faces {
            let name = FaceName::from_str(face.trim())
                .map_err(|e| invalid(format!("{face} is no face name: {e}")))?;
            match self.kernel().count_faces(shape, &name) {
                Ok(0) => {
                    return Err(invalid(format!(
                        "{} has no face {name} at the timeline marker",
                        self.body_name(uid)
                    )));
                }
                Ok(_) | Err(crate::kernel::KernelError::Unsupported(_)) => {}
                Err(e) => return Err(invalid(e.to_string())),
            }
            names.push(name.to_string());
        }
        Ok(names)
    }

    /// Names faces of a body at the timeline marker: the set of the name
    /// takes them, after its other members, and every other set loses them.
    /// Without a name they only leave their sets. One undo step that
    /// recomputes nothing, none when nothing changes. Returns the number of
    /// faces the set has, without a name the number taken out.
    pub fn name_faces(
        &mut self,
        uid: BodyUid,
        faces: &[String],
        name: Option<&str>,
    ) -> Result<usize, ModelError> {
        if faces.is_empty() {
            return Err(invalid("no faces are given"));
        }
        let name = name.map(|n| checked_name(n).map_err(invalid)).transpose()?;
        let shape = self
            .body_shape(uid)
            .ok_or_else(|| invalid(format!("body {uid} does not exist at the timeline marker")))?;
        if crate::features::surface_bodies::is_mesh(self.kernel(), shape) {
            return Err(invalid(format!(
                "{} is a mesh body: it has no faces to name",
                self.body_name(uid)
            )));
        }
        let mut canonical: Vec<FaceName> = Vec::with_capacity(faces.len());
        for face in self.checked_faces(uid, faces)? {
            let face = FaceName::from_str(&face).map_err(|e| invalid(e.to_string()))?;
            if !canonical.contains(&face) {
                canonical.push(face);
            }
        }
        let component = self.body_component(uid).unwrap_or(ComponentUid::ROOT);
        let occurrence = first_occurrence(self.assembly(), component);
        let mut next = self.state.selection_sets.clone();
        let mut cleared = 0;
        for set in &mut next {
            let before = set.members.len();
            set.members.retain(|m| {
                !matches!(m, SetMember::Face { body, face, .. }
                    if *body == uid && canonical.contains(face))
            });
            cleared += before - set.members.len();
        }
        let count = match &name {
            Some(name) => {
                let i = next
                    .iter()
                    .position(|s| &s.name == name)
                    .unwrap_or_else(|| {
                        next.push(SelectionSet {
                            name: name.clone(),
                            members: Vec::new(),
                        });
                        next.len() - 1
                    });
                next[i]
                    .members
                    .extend(canonical.iter().map(|face| SetMember::Face {
                        body: uid,
                        face: face.clone(),
                        occurrence: occurrence.clone(),
                    }));
                face_members(&next[i]).count()
            }
            None => cleared,
        };
        if next == self.state.selection_sets {
            return Ok(count);
        }
        let label = format!(
            "{} {} of {}",
            if name.is_some() {
                "Name"
            } else {
                "Clear Name of"
            },
            faces_label(canonical.len()),
            self.body_name(uid)
        );
        self.apply_with(|state| {
            state.selection_sets = next;
            Ok((label, (), false))
        })?;
        Ok(count)
    }

    /// Takes every face of a body out of the selection sets: one undo step,
    /// none when no set has one. Returns the number taken out.
    pub fn clear_named_faces(&mut self, uid: BodyUid) -> Result<usize, ModelError> {
        let count = self
            .selection_sets()
            .iter()
            .flat_map(face_members)
            .filter(|(body, _)| *body == uid)
            .count();
        if count == 0 {
            if self.body_shape(uid).is_none() {
                return Err(invalid(format!(
                    "body {uid} does not exist at the timeline marker"
                )));
            }
            return Ok(0);
        }
        let label = format!("Clear Named Faces of {}", self.body_name(uid));
        self.apply_with(|state| {
            for set in &mut state.selection_sets {
                set.members
                    .retain(|m| !matches!(m, SetMember::Face { body, .. } if *body == uid));
            }
            Ok((label, (), false))
        })?;
        Ok(count)
    }

    /// Per selection set, its face members on the wanted bodies with the
    /// faces they get.
    fn resolve_named_faces(&self, wanted: &dyn Fn(BodyUid) -> bool) -> Vec<Vec<Resolved>> {
        let mut faces: BTreeMap<BodyUid, Option<Vec<Vec<FaceName>>>> = BTreeMap::new();
        let mut resolved: Vec<Vec<Resolved>> = Vec::new();
        for set in self.selection_sets() {
            let mut members = Vec::new();
            for (body, face) in face_members(set).filter(|(body, _)| wanted(*body)) {
                let listed = faces.entry(body).or_insert_with(|| {
                    let shape = self.body_shape(body)?;
                    Some(
                        self.kernel()
                            .faces(shape)
                            .unwrap_or_default()
                            .into_iter()
                            .map(|face| {
                                face.names
                                    .iter()
                                    .filter_map(|n| FaceName::from_str(n).ok())
                                    .collect()
                            })
                            .collect(),
                    )
                });
                let found = resolve_member(face, listed.as_deref());
                members.push(Resolved {
                    exact: found.status == NamedFaceMemberStatus::Ok,
                    indices: found.indices,
                    state: NamedFaceMemberState {
                        body,
                        body_name: self.body_name(body),
                        face: face.to_string(),
                        status: found.status,
                        found: found.names,
                        taken_by: None,
                        candidates: found.candidates,
                    },
                });
            }
            resolved.push(members);
        }
        // A face has one name: the set that finds it by its own name, then
        // the first.
        let mut winners: BTreeMap<(BodyUid, usize), (bool, usize)> = BTreeMap::new();
        for (n, members) in resolved.iter().enumerate() {
            for member in members {
                for &i in &member.indices {
                    let claim = (!member.exact, n);
                    winners
                        .entry((member.state.body, i))
                        .and_modify(|w| *w = (*w).min(claim))
                        .or_insert(claim);
                }
            }
        }
        for (n, members) in resolved.iter_mut().enumerate() {
            for member in members {
                let body = member.state.body;
                let lost_to = member
                    .indices
                    .iter()
                    .map(|&i| winners[&(body, i)].1)
                    .find(|&w| w != n);
                if let Some(w) = lost_to {
                    member.state.status = NamedFaceMemberStatus::Conflict;
                    member.state.taken_by = Some(self.selection_sets()[w].name.clone());
                    member.indices.retain(|&i| winners[&(body, i)].1 == n);
                }
            }
        }
        resolved
    }

    /// The selection sets that name faces, in order, each with how its
    /// members find their faces now.
    pub fn named_face_report(&self) -> Vec<NamedFaceState> {
        self.selection_sets()
            .iter()
            .zip(self.resolve_named_faces(&|_| true))
            .filter(|(set, _)| names_faces(set))
            .map(|(set, members)| {
                let mut written: Vec<(BodyUid, usize)> = members
                    .iter()
                    .flat_map(|m| m.indices.iter().map(|&i| (m.state.body, i)))
                    .collect();
                written.sort_unstable();
                written.dedup();
                let all = |test: &dyn Fn(NamedFaceMemberStatus) -> bool| {
                    members.iter().all(|m| test(m.state.status))
                };
                let status = if members.is_empty() {
                    NamedFaceStatus::Empty
                } else if written.is_empty() {
                    NamedFaceStatus::Lost
                } else if all(&|s| s == NamedFaceMemberStatus::Ok) {
                    NamedFaceStatus::Ok
                } else if all(&|s| {
                    matches!(
                        s,
                        NamedFaceMemberStatus::Ok | NamedFaceMemberStatus::Renamed
                    )
                }) {
                    NamedFaceStatus::Renamed
                } else {
                    NamedFaceStatus::Partial
                };
                NamedFaceState {
                    name: set.name.clone(),
                    status,
                    faces: written.len(),
                    members: members.into_iter().map(|m| m.state).collect(),
                }
            })
            .collect()
    }

    /// The names STEP writes on a body's faces, with a warning for each
    /// name that does not reach a face it is meant for.
    pub(crate) fn written_face_names(&self, uid: BodyUid) -> WrittenFaceNames {
        let mut written = WrittenFaceNames::default();
        if !self
            .selection_sets()
            .iter()
            .flat_map(face_members)
            .any(|(body, _)| body == uid)
        {
            return written;
        }
        let resolved = self.resolve_named_faces(&|body| body == uid);
        for (set, members) in self.selection_sets().iter().zip(&resolved) {
            let name = &set.name;
            let mut lost = 0;
            for member in members {
                for &i in &member.indices {
                    written.faces.entry(i).or_insert_with(|| name.clone());
                }
                let body = &member.state.body_name;
                match member.state.status {
                    NamedFaceMemberStatus::Lost | NamedFaceMemberStatus::NoBody => lost += 1,
                    NamedFaceMemberStatus::Ambiguous => written.warnings.push(format!(
                        "{name}: ambiguous on {body} ({}): not written",
                        member.state.candidates.join(", ")
                    )),
                    NamedFaceMemberStatus::Conflict => {
                        let by = member.state.taken_by.as_deref().unwrap_or_default();
                        written.warnings.push(format!(
                            "{name}: a face of {body} is also {by}'s: written as {by}"
                        ));
                    }
                    NamedFaceMemberStatus::Ok | NamedFaceMemberStatus::Renamed => {}
                }
            }
            if lost > 0 {
                written.warnings.push(format!(
                    "{name}: {} lost on {}: not written",
                    count_faces(lost),
                    self.body_name(uid)
                ));
            }
        }
        written
    }
}
