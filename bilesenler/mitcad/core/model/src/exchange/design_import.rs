// SPDX-License-Identifier: MIT
//! Documents of other CAD programs ([`ImportDesign`]; SpaceClaim's): their
//! components come in as a STEP assembly's do, their own bodies as a base
//! feature beside them, and their named groups of bodies and faces as
//! selection sets, which name the faces in STEP exports (`face_names`). One
//! undo step with the import.

use std::str::FromStr;

use super::{
    BaseInput, ImportAssembly, ImportDesign, ImportGroup, ImportWrapper, Imported, ImportedFile,
    file_name, invalid,
};
use crate::document::{Document, ModelError, SetMember};
use crate::features::OccurrencePath;
use crate::ids::{BodyUid, ComponentUid};
use crate::kernel::Kernel;
use crate::topo::FaceName;

/// Whether a component placed in the document has bodies.
fn places_bodies<S>(assembly: &ImportAssembly<S>) -> bool {
    let mut seen = vec![false; assembly.parts.len()];
    let mut next: Vec<usize> = assembly.roots.iter().map(|r| r.part).collect();
    while let Some(i) = next.pop() {
        let Some(part) = assembly.parts.get(i) else {
            continue;
        };
        if !part.bodies.is_empty() {
            return true;
        }
        if !std::mem::replace(&mut seen[i], true) {
            next.extend(part.instances.iter().map(|c| c.part));
        }
    }
    false
}

impl<K: Kernel> Document<K> {
    pub(super) fn import_design(
        &mut self,
        path: &str,
        design: ImportDesign<K::Shape>,
        name: Option<&str>,
        wrap: bool,
    ) -> Result<(ImportedFile, Option<ImportWrapper>), ModelError> {
        let depth = self.undo_depth();
        match self.place_design(path, design, name, wrap) {
            Ok(made) => {
                self.merge_undo(depth, &format!("Import {}", file_name(path)));
                Ok(made)
            }
            Err(e) => {
                self.undo_back_to(depth);
                Err(e)
            }
        }
    }

    fn place_design(
        &mut self,
        path: &str,
        design: ImportDesign<K::Shape>,
        name: Option<&str>,
        wrap: bool,
    ) -> Result<(ImportedFile, Option<ImportWrapper>), ModelError> {
        let ImportDesign {
            bodies,
            assembly,
            groups,
            warnings: mut notes,
        } = design;
        let in_components = places_bodies(&assembly);
        if bodies.is_empty() && !in_components {
            let why = if notes.is_empty() {
                String::new()
            } else {
                format!(": {}", notes.join("; "))
            };
            return Err(invalid(format!("{path} has no bodies{why}")));
        }
        if !in_components {
            let (mut imported, wrapper) = self.import_read_bodies(path, bodies, name, wrap)?;
            notes.extend(self.add_group_sets(&groups, Some(&imported), &[]));
            imported.warnings.splice(0..0, notes);
            return Ok((ImportedFile::Base(imported), wrapper));
        }
        let part_count = assembly.parts.len();
        let (file, wrapper, made_parts) = self.import_assembly(path, assembly, wrap)?;
        let ImportedFile::Components {
            components,
            warnings,
            ..
        } = file
        else {
            return Err(invalid("the import made no components"));
        };
        notes.extend(warnings);
        let loose = if bodies.is_empty() {
            None
        } else {
            let source = file_name(path);
            let base = BaseInput {
                name: name.map(str::to_owned),
                source: Some(source.clone()),
                component: wrapper.as_ref().map(|w| w.component),
                ..BaseInput::new(bodies)
            };
            let imported = self
                .add_base_features_with(&format!("Import {source}"), vec![base], true)?
                .remove(0);
            notes.extend(imported.warnings.iter().cloned());
            Some(imported)
        };
        // By part, what its component holds.
        let mut parts: Vec<Option<&Imported>> = vec![None; part_count];
        for (component, part) in components.iter().zip(made_parts) {
            parts[part] = component.feature.as_ref();
        }
        notes.extend(self.add_group_sets(&groups, loose.as_ref(), &parts));
        Ok((
            ImportedFile::Components {
                components,
                warnings: notes,
                loose,
            },
            wrapper,
        ))
    }

    /// Makes a selection set of each group; returns what could not be in
    /// one, in words. The members of a component placed more than once are
    /// those of its first occurrence.
    fn add_group_sets(
        &mut self,
        groups: &[ImportGroup],
        own: Option<&Imported>,
        parts: &[Option<&Imported>],
    ) -> Vec<String> {
        let mut warnings = Vec::new();
        for group in groups {
            let mut members = Vec::with_capacity(group.members.len());
            for m in &group.members {
                let imported = match m.part {
                    None => own,
                    Some(part) => parts.get(part).copied().flatten(),
                };
                let member = imported
                    .and_then(|i| i.bodies.get(m.body))
                    .and_then(|b| self.group_member(b.uid, m.face));
                members.extend(member);
            }
            let lost = group.members.len() - members.len();
            if members.is_empty() {
                warnings.push(format!(
                    "{}: nothing of this named selection was imported",
                    group.name
                ));
                continue;
            }
            let taken = |name: &str| self.selection_sets().iter().any(|s| s.name == name);
            let name = std::iter::once(group.name.clone())
                .chain((1..).map(|n| format!("{} ({n})", group.name)))
                .find(|n| !taken(n))
                .expect("a free name");
            if let Err(e) = self.add_selection_set(Some(&name), members) {
                warnings.push(format!("{}: {e}", group.name));
            } else if lost > 0 {
                warnings.push(format!(
                    "{}: {lost} of its bodies and faces were not imported",
                    group.name
                ));
            }
        }
        warnings
    }

    /// A body, or its face of this index in the kernel's order, as a member
    /// of a selection set.
    fn group_member(&self, body: BodyUid, face: Option<usize>) -> Option<SetMember> {
        let component = self.body_component(body)?;
        let occurrence = if component == ComponentUid::ROOT {
            OccurrencePath::default()
        } else {
            OccurrencePath(self.assembly().paths_to(component).into_iter().next()?)
        };
        let Some(face) = face else {
            return Some(SetMember::Body { body, occurrence });
        };
        let faces = self.kernel().faces(self.body_shape(body)?).ok()?;
        let face = faces
            .get(face)?
            .names
            .iter()
            .find_map(|n| FaceName::from_str(n).ok())?;
        Some(SetMember::Face {
            body,
            face,
            occurrence,
        })
    }
}
