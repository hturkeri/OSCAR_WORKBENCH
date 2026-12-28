// SPDX-License-Identifier: MIT
//! Seeds made along the model's axes and moved into place. A body's
//! `scale` takes values along the model's axes only, and a sketch has no
//! dimension that scales a held spline: so a free-form section whose
//! chord and thickness are to be values is drawn with its chord along
//! the model's X at the origin, scaled there, turned there, and then put
//! where it belongs by one fixed move and the named ones after it.

use serde_json::{Value, json};

use crate::arrangement::P2;
use crate::build::Builder;
use crate::geom::Vec3;
use crate::lab::Lab;
use crate::plan::profile::{Plane, Profile};

use super::sweep::held;

/// What makes features: a trial (nameless, undone by its caller) or the
/// build (named, counted for the report).
pub trait Shop {
    fn add(&mut self, name: &str, def: Value) -> Result<String, String>;
    fn ask(&mut self, query: Value) -> Result<Value, String>;
}

impl Shop for Lab<'_> {
    fn add(&mut self, _name: &str, def: Value) -> Result<String, String> {
        self.feature("", def)
    }
    fn ask(&mut self, query: Value) -> Result<Value, String> {
        self.cad.query(&query)
    }
}

impl Shop for Builder<'_, '_> {
    fn add(&mut self, name: &str, def: Value) -> Result<String, String> {
        self.feature(name, def)
    }
    fn ask(&mut self, query: Value) -> Result<Value, String> {
        self.lab.cad.query(&query)
    }
}

/// The model's own plane through its origin, X and Y its directions.
pub const MODEL: Plane = Plane {
    origin: [0.0; 3],
    x: [1.0, 0.0, 0.0],
    y: [0.0, 1.0, 0.0],
};
pub const Z: [f64; 3] = [0.0, 0.0, 1.0];

/// The region of a sketch at a point.
pub fn region(shop: &mut dyn Shop, sketch: &str, at: P2) -> Result<Value, String> {
    let r = shop.ask(json!({"query": "profiles", "sketch": sketch, "point": at}))?;
    let list = r.as_array().or_else(|| r["profiles"].as_array());
    list.and_then(|l| l.iter().find(|x| x["region"].is_string()))
        .map(|x| json!({"sketch": sketch, "region": x["region"]}))
        .ok_or_else(|| format!("{sketch} has no area at the point"))
}

/// A profile held as drawn on the model's plane, and its region.
pub fn seed_sketch(
    shop: &mut dyn Shop,
    name: &str,
    profile: &Profile,
) -> Result<(String, Value), String> {
    let plane = shop.add(&format!("{name} seed plane"), MODEL.fixed())?;
    let sketch = shop.add(
        &format!("{name} section"),
        json!({"type": "sketch", "plane": plane, "entities": held(profile)}),
    )?;
    let region = region(shop, &sketch, profile.inside[0])?;
    Ok((sketch, region))
}

/// The name of the flat face of a body that faces down the model's Z.
pub fn floor(shop: &mut dyn Shop, body: &str) -> Result<String, String> {
    let faces = shop.ask(json!({"query": "faces", "body": body, "geometry": true}))?;
    let list = faces.as_array().or_else(|| faces["faces"].as_array());
    list.and_then(|l| {
        l.iter().find(|f| {
            f["surface"] == "plane" && f["normal"][2].as_f64().is_some_and(|z| z < -0.999)
        })
    })
    .and_then(|f| f["names"][0].as_str())
    .map(str::to_owned)
    .ok_or_else(|| format!("{body} has no face on the model's plane"))
}

/// A body scaled along the model's X and Y about the origin.
pub fn scale(body: &str, x: &str, y: &str) -> Value {
    json!({"type": "scale", "bodies": [body], "point": "origin",
           "scale": {"type": "non_uniform", "x": x, "y": y, "z": 1}})
}

/// A body turned about a line.
pub fn turn(body: &str, origin: Vec3, direction: Vec3, angle: &str) -> Value {
    json!({"type": "move", "bodies": [body], "copy": false,
           "transform": {"type": "rotate", "axis": {"origin": origin, "direction": direction},
                         "angle": angle}})
}

/// A body moved along the model's axes.
pub fn shift(body: &str, copy: bool, x: &str, y: &str, z: &str) -> Value {
    json!({"type": "move", "bodies": [body], "copy": copy,
           "transform": {"type": "translate_xyz", "x": x, "y": y, "z": z}})
}

/// A body taken from the model's axes to a frame: the model's X, Y and Z
/// to the frame's, its origin to the frame's. A move that is fixed.
pub fn put(body: &str, origin: Vec3, x: Vec3, y: Vec3, z: Vec3) -> Value {
    let row = |i: usize| [x[i], y[i], z[i], origin[i]];
    json!({"type": "move", "bodies": [body], "copy": false,
           "transform": {"type": "free", "matrix": [row(0), row(1), row(2)]}})
}

/// A number written so that it is read back as it is.
pub fn exact(v: f64) -> String {
    let text = format!("{v:.12}");
    text.trim_end_matches('0').trim_end_matches('.').to_owned()
}
