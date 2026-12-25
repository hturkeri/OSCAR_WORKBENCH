// SPDX-License-Identifier: MIT
//! The base of a body: what the rows of tools are added to and cut from.

use serde_json::{Value, json};

use crate::build::Builder;
use crate::geom::{Face, Shape};
use crate::lab::Lab;
use crate::turned::{Frame, meridian};

use super::profile::{Profile, plain_sketch};

/// What the rows of tools are added to and cut from.
#[derive(Debug, Clone)]
pub enum Base {
    /// A profile in the meridian plane of `frame`, turned about its axis;
    /// `sector`: where a sector of it starts and how far it goes.
    Turned {
        frame: Frame,
        sector: Option<(f64, f64)>,
        profile: Profile,
    },
}

impl Base {
    /// What it is called in the report.
    pub fn kind(&self) -> &'static str {
        match self {
            Base::Turned { .. } => "turned",
        }
    }
    /// The frame the places of the rows are told in.
    pub fn frame(&self) -> Frame {
        match self {
            Base::Turned { frame, .. } => *frame,
        }
    }
    /// How many areas its profile takes.
    pub fn areas(&self) -> usize {
        match self {
            Base::Turned { profile, .. } => profile.inside.len(),
        }
    }
    /// Whether a face of a body is one the base makes: a lump's other
    /// faces are its own, and tell its tool.
    pub fn explains(&self, shape: &Shape, face: &Face) -> bool {
        match self {
            Base::Turned { frame, .. } => meridian(shape, face, &frame.axis).is_some(),
        }
    }
    /// Its features, before the rows.
    pub fn build(&self, b: &mut Builder) -> Result<(), String> {
        match self {
            Base::Turned { frame, profile, .. } => b.base(frame, profile),
        }
    }
    /// What comes after the rows: a sector is cut last from the whole
    /// ring, so that a count or the sector's angle can be changed.
    pub fn finish(&self, b: &mut Builder) -> Result<(), String> {
        match self {
            Base::Turned {
                frame,
                sector: Some((from, to)),
                profile,
            } => {
                b.sector(frame, profile, *from, *to)?;
                b.gather()
            }
            Base::Turned { sector: None, .. } => Ok(()),
        }
    }
}

pub fn revolve(regions: Vec<Value>, frame: &Frame, angle: Option<f64>) -> Value {
    let extent = match angle {
        Some(a) => json!({"type": "angle", "angle": a}),
        None => json!({"type": "full"}),
    };
    json!({"type": "revolve", "profiles": regions, "extent": extent, "operation": "new_body",
           "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}})
}

pub fn turned_body(
    lab: &mut Lab,
    frame: &Frame,
    profile: &Profile,
    angle: Option<f64>,
) -> Result<Vec<String>, String> {
    let sketch = plain_sketch(lab, &frame.meridian_plane(), profile)?;
    let regions = lab.regions(&sketch, &profile.inside)?;
    let uid = lab.feature("", revolve(regions, frame, angle))?;
    if profile.inside.len() == 1 {
        Ok(vec![format!("{uid}.b0")])
    } else {
        lab.made(&uid)
    }
}
