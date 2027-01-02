// SPDX-License-Identifier: MIT
//! `document.xml`: the parts, components, captions, colours and named
//! selections, by the ids of their elements.

use std::collections::{HashMap, HashSet};

use roxmltree::{Document as Xml, Node};

use crate::bodies::Found;
use crate::{Body, Design, Instance, Member, Part, Result, ScdocError, Selection};

pub(crate) const DOCUMENT: &str = "SpaceClaim/document.xml";
pub(crate) const VERSIONS: &str = "SpaceClaim/versions.xml";

type Color = [f64; 3];

#[derive(Default)]
struct PartDef {
    id: String,
    /// The profile of beams: not a part of the design.
    profile: bool,
    bodies: Vec<BodyDef>,
    components: Vec<ComponentDef>,
}

struct BodyDef {
    id: String,
    color: Option<Color>,
}

struct ComponentDef {
    id: String,
    /// The id of the part; `None` when it is of another document.
    source: Option<String>,
    rotation: [[f64; 3]; 3],
    translation: [f64; 3],
}

#[derive(Default)]
pub(crate) struct Document {
    parts: Vec<PartDef>,
    root: Option<String>,
    captions: HashMap<String, String>,
    face_colors: HashMap<String, Color>,
    /// The selections' names and the ids of their objects.
    selections: Vec<(String, Vec<Option<String>>)>,
}

/// The first child element of this name.
fn child<'a>(node: Node<'a, 'a>, name: &str) -> Option<Node<'a, 'a>> {
    node.children().find(|c| c.tag_name().name() == name)
}

fn child_text<'a>(node: Node<'a, 'a>, name: &str) -> Option<&'a str> {
    child(node, name)?.text().map(str::trim)
}

/// `r, g, b` in bytes.
fn color(text: &str) -> Option<Color> {
    let mut parts = text.split(',').map(|p| p.trim().parse::<f64>());
    let mut next = || Some((parts.next()?.ok()? / 255.0).clamp(0.0, 1.0));
    Some([next()?, next()?, next()?])
}

fn id_of(node: Node) -> String {
    node.attribute("Id").unwrap_or_default().to_owned()
}

/// The rotation and the translation (mm) of the 16 numbers, by row, of a
/// placement in metres.
fn placement(text: &str) -> Option<([[f64; 3]; 3], [f64; 3])> {
    let n: Vec<f64> = text
        .split_whitespace()
        .map(str::parse)
        .collect::<std::result::Result<_, _>>()
        .ok()?;
    if n.len() != 16 || n.iter().any(|v| !v.is_finite()) || n[15] != 1.0 {
        return None;
    }
    Some((
        std::array::from_fn(|r| std::array::from_fn(|c| n[4 * r + c])),
        std::array::from_fn(|r| n[4 * r + 3] * 1000.0),
    ))
}

impl Document {
    pub(crate) fn parse(document: &str, versions: &str) -> Result<Document> {
        let xml = Xml::parse(document).map_err(|e| ScdocError(format!("{DOCUMENT}: {e}")))?;
        // A reference is `<guid>:<number>`, an id `<index>:<number>` with
        // the index of the guid in the document's versions.
        let versions: HashMap<String, usize> = Xml::parse(versions)
            .map(|xml| {
                xml.descendants()
                    .filter(|n| n.tag_name().name() == "guid")
                    .enumerate()
                    .filter_map(|(i, n)| Some((n.text()?.trim().to_ascii_lowercase(), i)))
                    .collect()
            })
            .unwrap_or_default();
        let referred = |node: Node| {
            let (guid, number) = node.attribute("refId")?.split_once(':')?;
            let index = versions.get(&guid.to_ascii_lowercase())?;
            Some(format!("{index}:{number}"))
        };
        let mut out = Document::default();
        let mut layers = HashMap::new();
        for node in xml.descendants() {
            match node.tag_name().name() {
                "LayerDef" => {
                    if let Some(c) = child_text(node, "color").and_then(color) {
                        layers.insert(id_of(node), c);
                    }
                }
                "RootCaptionDef" | "CaptionDef" => {
                    let Some(subject) = child_text(node, "subjectId") else {
                        continue;
                    };
                    if node.tag_name().name() == "RootCaptionDef" {
                        out.root = Some(subject.to_owned());
                    }
                    if let Some(name) = child_text(node, "name").filter(|n| !n.is_empty()) {
                        out.captions.insert(subject.to_owned(), name.to_owned());
                    }
                }
                "FaceColorDef" => {
                    if let (Some(face), Some(c)) = (
                        child_text(node, "subjectId"),
                        child_text(node, "color").and_then(color),
                    ) {
                        out.face_colors.insert(face.to_owned(), c);
                    }
                }
                _ => {}
            }
        }
        for node in xml.descendants() {
            match node.tag_name().name() {
                "PartDef" => {
                    let mut part = PartDef {
                        id: id_of(node),
                        profile: child_text(node, "type") == Some("BeamProfile"),
                        ..PartDef::default()
                    };
                    for c in node.children() {
                        match c.tag_name().name() {
                            "NominalBodyDef" => part.bodies.push(BodyDef {
                                id: id_of(c),
                                color: child_text(c, "color")
                                    .and_then(color)
                                    .or_else(|| layers.get(child_text(c, "layerId")?).copied()),
                            }),
                            "ComponentDef" => {
                                let (rotation, translation) = child_text(c, "trans")
                                    .and_then(placement)
                                    .ok_or_else(|| {
                                        ScdocError(format!(
                                            "component {} has no placement",
                                            id_of(c)
                                        ))
                                    })?;
                                part.components.push(ComponentDef {
                                    id: id_of(c),
                                    source: child(c, "source").and_then(referred),
                                    rotation,
                                    translation,
                                });
                            }
                            _ => {}
                        }
                    }
                    out.parts.push(part);
                }
                "NamedSelectionDef" => {
                    let Some(name) = child_text(node, "name").filter(|n| !n.is_empty()) else {
                        continue;
                    };
                    let objects = child(node, "objects")
                        .into_iter()
                        .flat_map(|o| o.descendants())
                        .filter(|n| n.has_attribute("refId"))
                        .map(referred)
                        .collect();
                    out.selections.push((name.to_owned(), objects));
                }
                _ => {}
            }
        }
        if out.parts.is_empty() {
            return Err(ScdocError(format!("{DOCUMENT} has no parts")));
        }
        Ok(out)
    }

    /// The design with the bodies `found` by their ids.
    pub(crate) fn assemble(
        self,
        mut found: HashMap<String, Found>,
        mut warnings: Vec<String>,
    ) -> Design {
        let index: HashMap<&str, usize> = self
            .parts
            .iter()
            .enumerate()
            .map(|(i, p)| (p.id.as_str(), i))
            .collect();
        let caption = |id: &str| self.captions.get(id).cloned();
        // The document's part is the one captioned as its root, else the
        // first one that no component places.
        let placed: HashSet<&str> = self
            .parts
            .iter()
            .flat_map(|p| &p.components)
            .filter_map(|c| c.source.as_deref())
            .collect();
        let root = self
            .root
            .as_deref()
            .and_then(|id| index.get(id).copied())
            .or_else(|| {
                self.parts
                    .iter()
                    .position(|p| !placed.contains(p.id.as_str()))
            })
            .unwrap_or(0);
        let mut members: HashMap<String, Member> = HashMap::new();
        let mut parts = Vec::with_capacity(self.parts.len());
        let (mut missing, mut elsewhere) = (0usize, 0usize);
        for (p, def) in self.parts.iter().enumerate() {
            let mut part = Part {
                name: caption(&def.id),
                ..Part::default()
            };
            for b in def.bodies.iter().filter(|_| !def.profile) {
                let Some(body) = found.remove(&b.id) else {
                    missing += 1;
                    continue;
                };
                let at = part.bodies.len();
                members.insert(
                    b.id.clone(),
                    Member {
                        part: p,
                        body: at,
                        face: None,
                    },
                );
                let mut face_colors = Vec::new();
                for (id, face) in body.faces {
                    if let Some(c) = self.face_colors.get(&id) {
                        face_colors.push((face, *c));
                    }
                    members.insert(
                        id,
                        Member {
                            part: p,
                            body: at,
                            face: Some(face),
                        },
                    );
                }
                face_colors.sort_unstable_by_key(|(face, _)| *face);
                part.bodies.push(Body {
                    name: caption(&b.id),
                    color: b.color,
                    face_colors,
                    brep: body.brep,
                });
            }
            for c in &def.components {
                match c.source.as_deref().and_then(|s| index.get(s)) {
                    Some(&source) if self.parts[source].profile => {}
                    Some(&source) => part.instances.push(Instance {
                        part: source,
                        name: caption(&c.id),
                        rotation: c.rotation,
                        translation: c.translation,
                    }),
                    None => elsewhere += 1,
                }
            }
            parts.push(part);
        }
        if missing > 0 {
            warnings.push(match missing {
                1 => "1 body has no geometry that can be read: left out".to_owned(),
                n => format!("{n} bodies have no geometry that can be read: left out"),
            });
        }
        if elsewhere > 0 {
            warnings.push(format!(
                "components kept in other documents are not read: {elsewhere}"
            ));
        }
        let selections = self
            .selections
            .into_iter()
            .map(|(name, objects)| {
                let count = objects.len();
                let mut held: Vec<Member> = Vec::new();
                for member in objects
                    .into_iter()
                    .flatten()
                    .filter_map(|o| members.get(&o))
                {
                    if !held.contains(member) {
                        held.push(*member);
                    }
                }
                Selection {
                    name,
                    others: count - held.len(),
                    members: held,
                }
            })
            .collect();
        Design {
            parts,
            root,
            selections,
            warnings,
            details: Vec::new(),
        }
    }
}
