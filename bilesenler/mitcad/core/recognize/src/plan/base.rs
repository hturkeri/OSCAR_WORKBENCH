// SPDX-License-Identifier: MIT
//! The base of a body: what the rows of tools are added to and cut from.

use serde_json::{Value, json};

use crate::lab::Lab;
use crate::turned::Frame;

use super::profile::{Profile, plain_sketch};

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
