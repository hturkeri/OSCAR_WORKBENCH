// SPDX-License-Identifier: MIT
//! The bodies of a geometry entry with the ids the document calls them and
//! their faces by.

use std::collections::HashMap;

use mitcad_asm::asm::{AsmFile, Token};
use mitcad_asm::convert::{self, ConvertedBody, Options};

use crate::{Result, ScdocError};

/// The name of the attribute that holds an entity's id in ACIS files.
const ID_ATTRIBUTE: &str = "ATTRIB_XACIS_NAME";

pub(crate) struct Found {
    pub id: Option<String>,
    /// The ids of the body's faces.
    pub faces: HashMap<String, usize>,
    pub brep: ConvertedBody,
}

/// Whether `text` is an id: `<version>:<number>`.
fn is_id(text: &str) -> bool {
    let number = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
    text.split_once(':')
        .is_some_and(|(version, n)| number(version) && number(n))
}

/// Whether [`read`] knows the kind of a geometry entry.
pub(crate) fn known(name: &str) -> bool {
    let name = name.to_ascii_lowercase();
    name.ends_with(".sab") || name.ends_with(".x_b")
}

pub(crate) fn read(name: &str, data: &[u8]) -> Result<Vec<Found>> {
    let extension = name.rsplit('.').next().unwrap_or_default();
    let (bodies, ids) = match extension.to_ascii_lowercase().as_str() {
        "sab" => {
            let file = AsmFile::parse(data).map_err(|e| ScdocError(e.to_string()))?;
            if let Some(e) = &file.truncated {
                return Err(ScdocError(e.to_string()));
            }
            // The header has the millimetres of a unit (1000: metres).
            let units = file.header.units;
            let options = Options {
                scale: if units > 0.0 { units } else { 1000.0 },
                ..Options::default()
            };
            let mut bodies = convert::convert_file(&file, &options);
            bodies.retain(|b| b.top_level);
            (bodies, acis_ids(&file))
        }
        "x_b" => {
            let file =
                mitcad_scxt::file::File::parse(data).map_err(|e| ScdocError(e.to_string()))?;
            let mut ids = HashMap::new();
            for (node, texts) in mitcad_scxt::convert::texts(&file) {
                if let Some(id) = texts.into_iter().find(|t| is_id(t)) {
                    ids.insert(node as usize, id);
                }
            }
            (mitcad_scxt::convert::convert_file(&file), ids)
        }
        _ => return Err(ScdocError("geometry of an unknown kind".into())),
    };
    Ok(bodies
        .into_iter()
        .map(|brep| Found {
            id: ids.get(&brep.record).cloned(),
            faces: brep
                .face_records
                .iter()
                .enumerate()
                .filter_map(|(i, record)| Some((ids.get(record)?.clone(), i)))
                .collect(),
            brep,
        })
        .collect())
}

/// The ids of the entities of an ACIS file, by record. An attribute's
/// fields: its own attribute, its history id, the next and the previous
/// attribute, its owner, a number, its name and its value.
fn acis_ids(file: &AsmFile) -> HashMap<usize, String> {
    let mut out = HashMap::new();
    for (i, record) in file.records.iter().enumerate() {
        if !record.type_name.ends_with("name_attrib-gen-attrib") {
            continue;
        }
        if let [
            _,
            _,
            _,
            _,
            Token::Ptr(owner),
            _,
            Token::Str(name),
            Token::Str(value),
            ..,
        ] = file.fields(i)
            && name.as_str() == ID_ATTRIBUTE
            && is_id(value)
            && let Some(owner) = file.record_of(*owner)
        {
            out.insert(owner, value.clone());
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_are_two_numbers() {
        assert!(is_id("0:35") && is_id("15:4"));
        assert!(!is_id("0:") && !is_id("35") && !is_id("a:1") && !is_id("0:1:2"));
    }
}
