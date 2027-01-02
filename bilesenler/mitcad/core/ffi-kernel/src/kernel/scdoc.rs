// SPDX-License-Identifier: MIT
//! SpaceClaim documents (.scdoc, .scdocx, .dsco): `mitcad_scdoc` reads the
//! package, OCCT builds its bodies (`build_brep_body`), as the bodies of
//! the .f3d and .3dm imports.
//!
//! The file is untrusted: the readers check every length and count, and a
//! panic in them is taken as the file not being read.

use std::panic::{AssertUnwindSafe, catch_unwind};

use cxx::SharedPtr;
use mitcad_model::exchange::{
    FaceColor, ImportAssembly, ImportBody, ImportDesign, ImportGroup, ImportInstance, ImportMember,
    ImportPart,
};
use mitcad_model::kernel::KernelError;
use mitcad_model::{Kernel, Transform};
use mitcad_scdoc::{Body, Design};

use super::exchange::ffi::{build_brep_body, catch_occt_crashes};
use super::shape::ffi::new_shape_list;
use super::{OcctKernel, Shape};
use crate::brep_import::{Source, to_ffi};

type Bodies = Vec<ImportBody<SharedPtr<Shape>>>;

/// A body of the document as the import has it.
struct Made {
    /// Its index among the bodies built.
    index: usize,
    /// The faces of the shape by those of the document's body; empty when
    /// OCCT split or left out faces.
    faces: Vec<Option<usize>>,
}

/// Builds a body; why not in words when it cannot be.
fn build(
    body: &Body,
    warnings: &mut Vec<String>,
) -> Result<(SharedPtr<Shape>, Vec<Option<usize>>), String> {
    let name = body.name.as_deref().unwrap_or("body");
    if body.brep.body.faces.is_empty() {
        return Err("it has no faces".into());
    }
    let source = Source {
        document: "",
        blob: name,
        asm_version: "",
        history: false,
        history_step: 0,
    };
    let data = to_ffi(&source, &body.brep);
    let mut list = new_shape_list();
    let built = build_brep_body(&data, list.pin_mut());
    if !built.built {
        return Err(built.error.to_string());
    }
    if built.faces == 0 {
        return Err("none of its faces could be built".into());
    }
    let count = body.brep.body.faces.len();
    let left_out = body.brep.skipped_faces;
    for issue in &body.brep.issues {
        eprintln!("import: SpaceClaim: {name}: {issue}");
    }
    if left_out > 0 {
        warnings.push(format!(
            "{name}: {left_out} of {count} faces could not be read: left out"
        ));
    }
    if !built.valid {
        warnings.push(format!("{name}: the geometry kernel finds faults in it"));
    }
    // The shape's faces are in the order of the shells' faces unless
    // healing split some or some were left out.
    let mut faces = Vec::new();
    if usize::try_from(built.faces) == Ok(data.shell_faces.len()) {
        faces.resize(count, None);
        for (at, face) in data.shell_faces.iter().enumerate() {
            if let Some(slot) = faces.get_mut(*face as usize) {
                *slot = Some(at);
            }
        }
    } else if !body.face_colors.is_empty() {
        warnings.push(format!(
            "{name}: its faces were split or left out: the colors of its faces are lost"
        ));
    }
    Ok((list.at(list.size() - 1), faces))
}

/// Builds a part's bodies.
fn part_bodies(bodies: &[Body], warnings: &mut Vec<String>) -> (Bodies, Vec<Option<Made>>) {
    let mut out: Bodies = Vec::new();
    let mut made = Vec::with_capacity(bodies.len());
    for body in bodies {
        match build(body, warnings) {
            Ok((shape, faces)) => {
                let face_colors = body
                    .face_colors
                    .iter()
                    .filter_map(|(face, color)| {
                        Some(FaceColor {
                            face: faces.get(*face).copied().flatten()?,
                            color: *color,
                        })
                    })
                    .collect();
                made.push(Some(Made {
                    index: out.len(),
                    faces,
                }));
                out.push(ImportBody {
                    name: body.name.clone(),
                    color: body.color,
                    shape,
                    face_colors,
                    face_names: Vec::new(),
                });
            }
            Err(e) => {
                let name = body.name.as_deref().unwrap_or("a body");
                eprintln!("import: SpaceClaim: {name} not built: {e}");
                warnings.push(format!("{name} could not be built: left out"));
                made.push(None);
            }
        }
    }
    (out, made)
}

fn open(path: &str) -> Result<Design, KernelError> {
    let read = catch_unwind(AssertUnwindSafe(|| {
        Design::open(std::path::Path::new(path))
    }));
    match read {
        Ok(Ok(design)) => Ok(design),
        Ok(Err(e)) => Err(KernelError::Failed(format!("{path}: {e}"))),
        Err(_) => Err(KernelError::Failed(format!("{path} is damaged"))),
    }
}

/// The document with its components.
pub(super) fn read_design(path: &str) -> Result<ImportDesign<SharedPtr<Shape>>, KernelError> {
    let design = open(path)?;
    catch_occt_crashes();
    let mut warnings = design.warnings;
    for detail in &design.details {
        eprintln!("import: SpaceClaim: {path}: {detail}");
    }
    let mut parts = Vec::with_capacity(design.parts.len());
    let mut made = Vec::with_capacity(design.parts.len());
    for part in &design.parts {
        let (bodies, built) = part_bodies(&part.bodies, &mut warnings);
        made.push(built);
        parts.push(ImportPart {
            name: part.name.clone(),
            bodies,
            instances: part
                .instances
                .iter()
                .map(|i| ImportInstance {
                    part: i.part,
                    name: i.name.clone(),
                    transform: Transform {
                        linear: i.rotation,
                        translation: i.translation,
                    },
                })
                .collect(),
        });
    }
    let mut groups = Vec::new();
    for selection in design.selections {
        // (A selection of edges, points or beams alone makes no group.)
        if selection.members.is_empty() {
            warnings.push(format!(
                "{}: a named selection without bodies or faces: left out",
                selection.name
            ));
            continue;
        }
        let total = selection.members.len();
        let members: Vec<ImportMember> = selection
            .members
            .into_iter()
            .filter_map(|m| {
                let body = made.get(m.part)?.get(m.body)?.as_ref()?;
                let face = match m.face {
                    Some(face) => Some(body.faces.get(face).copied().flatten()?),
                    None => None,
                };
                Some(ImportMember {
                    part: (m.part != design.root).then_some(m.part),
                    body: body.index,
                    face,
                })
            })
            .collect();
        if members.len() < total {
            warnings.push(format!(
                "{}: {} of its bodies and faces were not built",
                selection.name,
                total - members.len()
            ));
        }
        if !members.is_empty() {
            groups.push(ImportGroup {
                name: selection.name,
                members,
            });
        }
    }
    let root = parts.get_mut(design.root);
    let (bodies, roots) = root.map_or_else(Default::default, |root| {
        (
            std::mem::take(&mut root.bodies),
            std::mem::take(&mut root.instances),
        )
    });
    Ok(ImportDesign {
        bodies,
        assembly: ImportAssembly { parts, roots },
        groups,
        warnings,
    })
}

/// The most bodies the copies of components make.
const MAX_BODIES: usize = 100_000;

/// The document's bodies where its components place them.
pub(super) fn read_bodies(kernel: &OcctKernel, path: &str) -> Result<Bodies, KernelError> {
    let design = read_design(path)?;
    let mut out = design.bodies;
    let parts = &design.assembly.parts;
    // What is still to place, with its depth.
    let mut pending: Vec<(usize, Transform, usize)> = design
        .assembly
        .roots
        .iter()
        .rev()
        .map(|i| (i.part, i.transform, 0))
        .collect();
    while let Some((part, at, depth)) = pending.pop() {
        let Some(part) = parts.get(part) else {
            continue;
        };
        for body in &part.bodies {
            if out.len() >= MAX_BODIES {
                return Err(KernelError::Failed(format!("{path} has too many bodies")));
            }
            out.push(ImportBody {
                shape: if at == Transform::IDENTITY {
                    body.shape.clone()
                } else {
                    kernel.move_shape(&body.shape, &at, None)?
                },
                ..body.clone()
            });
        }
        if depth < 64 {
            for i in part.instances.iter().rev() {
                pending.push((i.part, at.after(&i.transform), depth + 1));
            }
        }
    }
    Ok(out)
}
