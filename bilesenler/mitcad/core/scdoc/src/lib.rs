// SPDX-License-Identifier: MIT
//! Reader for SpaceClaim documents: `.scdoc` (bodies as ACIS SAB),
//! `.scdocx` and Discovery's `.dsco` (bodies as XT), without SpaceClaim.
//!
//! [`Design::open`] gives the document's parts, the components that place
//! them, and the bodies as the neutral B-rep model of `mitcad-asm` in
//! millimetres, with their names, their colours and the named selections
//! that hold them or their faces.
//!
//! SpaceClaim models directly: its files have no features or history.
//! Sketch curves, beams, dimensions, mates and materials are not read.
//! `core/scdoc/README.md` describes the format.

mod bodies;
mod document;
pub mod testfile;

use std::collections::HashMap;
use std::fmt;
use std::path::Path;

use mitcad_asm::convert::ConvertedBody;
use mitcad_zip::Archive;

/// The most bytes read of one entry.
const MAX_ENTRY: u64 = 4 << 30;

/// Why a file could not be read.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ScdocError(pub String);

impl fmt::Display for ScdocError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for ScdocError {}

pub(crate) type Result<T> = std::result::Result<T, ScdocError>;

/// A document.
#[derive(Clone, Debug, Default)]
pub struct Design {
    pub parts: Vec<Part>,
    /// The index of the document's own part, which no component places.
    pub root: usize,
    pub selections: Vec<Selection>,
    /// What was not read, in words.
    pub warnings: Vec<String>,
    /// The entries behind them and why, for the log.
    pub details: Vec<String>,
}

#[derive(Clone, Debug, Default)]
pub struct Part {
    pub name: Option<String>,
    pub bodies: Vec<Body>,
    pub instances: Vec<Instance>,
}

#[derive(Clone, Debug)]
pub struct Body {
    pub name: Option<String>,
    /// sRGB in [0, 1]: the body's own colour, else its layer's.
    pub color: Option<[f64; 3]>,
    /// Faces of a colour of their own, by their index in the body.
    pub face_colors: Vec<(usize, [f64; 3])>,
    pub brep: ConvertedBody,
}

/// A component: a part placed in another.
#[derive(Clone, Debug, PartialEq)]
pub struct Instance {
    /// Index in [`Design::parts`].
    pub part: usize,
    pub name: Option<String>,
    /// The rows of the rotation.
    pub rotation: [[f64; 3]; 3],
    /// Millimetres.
    pub translation: [f64; 3],
}

/// A named selection (a group): the bodies and faces it holds.
#[derive(Clone, Debug, PartialEq)]
pub struct Selection {
    pub name: String,
    pub members: Vec<Member>,
    /// How many of its objects are none of those (edges, vertices, beams,
    /// curves).
    pub others: usize,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Member {
    pub part: usize,
    /// Index in the part's bodies.
    pub body: usize,
    /// The face's index in the body; `None` for the body itself.
    pub face: Option<usize>,
}

/// Whether a path ends as a SpaceClaim document's does.
pub fn is_scdoc_path(path: &str) -> bool {
    Path::new(path)
        .extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| {
            ["scdoc", "scdocx", "dsco"]
                .iter()
                .any(|known| e.eq_ignore_ascii_case(known))
        })
}

impl Design {
    pub fn open(path: &Path) -> Result<Design> {
        let archive = Archive::open(path).map_err(|e| ScdocError(e.to_string()))?;
        Design::read(&archive)
    }

    pub fn read(archive: &Archive) -> Result<Design> {
        let entry = |name: &str| {
            archive
                .read_by_name_with_limit(name, MAX_ENTRY)
                .map_err(|e| ScdocError(e.to_string()))
        };
        if archive.find(document::DOCUMENT).is_none() {
            return Err(ScdocError("not a SpaceClaim document".into()));
        }
        let text = |name: &str| {
            let data = entry(name)?;
            let data = data.strip_prefix(b"\xef\xbb\xbf").unwrap_or(&data);
            String::from_utf8(data.to_vec()).map_err(|_| ScdocError(format!("{name} is not UTF-8")))
        };
        let document = document::Document::parse(
            &text(document::DOCUMENT)?,
            &text(document::VERSIONS).unwrap_or_default(),
        )?;
        let mut warnings = Vec::new();
        let mut details = Vec::new();
        let mut lightweight = false;
        let mut found: HashMap<String, bodies::Found> = HashMap::new();
        let mut geometry: Vec<&str> = archive
            .entries()
            .iter()
            .map(|e| e.name.as_str())
            .filter(|n| n.starts_with("SpaceClaim/Geometry/"))
            .collect();
        geometry.sort_unstable();
        for name in geometry {
            if !bodies::known(name) {
                lightweight = true;
                details.push(format!("{name}: geometry of an unknown kind"));
                continue;
            }
            match entry(name).and_then(|data| bodies::read(name, &data)) {
                Ok(bodies) => {
                    for body in bodies {
                        match &body.id {
                            Some(id) => {
                                found.entry(id.clone()).or_insert(body);
                            }
                            None => details.push(format!("{name}: a body without an id")),
                        }
                    }
                }
                Err(e) => details.push(format!("{name}: {e}")),
            }
        }
        if lightweight {
            warnings.push(
                "bodies kept in the lightweight form only are not read: load them in full in \
                 SpaceClaim and save the document again"
                    .to_owned(),
            );
        }
        let mut design = document.assemble(found, warnings);
        design.details = details;
        Ok(design)
    }
}
