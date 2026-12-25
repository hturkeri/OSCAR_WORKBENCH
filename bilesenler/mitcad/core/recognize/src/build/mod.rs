// SPDX-License-Identifier: MIT
//! Makes the features of a plan: dimensioned sketches, construction planes
//! at an angle about the axis, pipes, extrusions and circular patterns,
//! their values named parameters.

pub mod places;
pub mod sketch;

use std::collections::BTreeSet;
use std::f64::consts::{PI, TAU};

use serde_json::{Value, json};

use crate::arrangement::Segment;
use crate::geom::{Vec3, dot};
use crate::lab::Lab;
use crate::plan::{Plan, Plane, Profile, entities, tidy};
use crate::turned::Frame;

pub use places::runs;

/// Names in use and the parameter group they go into.
pub struct Names {
    pub used: BTreeSet<String>,
}

impl Names {
    pub fn new(lab: &mut Lab) -> Self {
        let list = lab
            .cad
            .query(&json!({"query": "parameters"}))
            .unwrap_or(Value::Null);
        let list = list
            .as_array()
            .or_else(|| list["parameters"].as_array())
            .cloned()
            .unwrap_or_default();
        Self {
            used: list
                .iter()
                .filter_map(|p| p["name"].as_str().map(str::to_owned))
                .collect(),
        }
    }
    pub fn free(&mut self, name: &str) -> String {
        // R1 goes on to R2, another name to name_2.
        let stem = name.trim_end_matches(|c: char| c.is_ascii_digit());
        let (stem, mut k) = match name[stem.len()..].parse::<usize>() {
            Ok(k) => (stem.to_owned(), k),
            Err(_) => (format!("{name}_"), 1),
        };
        let mut n = name.to_owned();
        while !self.used.insert(n.clone()) {
            k += 1;
            n = format!("{stem}{k}");
        }
        n
    }
}

/// Degrees to the nearest ten thousandth where that is the angle.
pub fn degrees(a: f64) -> f64 {
    let d = a.to_degrees();
    let r = (d * 1e4).round() / 1e4;
    if (r - d).abs() < 2e-5 {
        r
    } else {
        (d * 1e8).round() / 1e8
    }
}

pub struct Builder<'l, 'a> {
    pub lab: &'l mut Lab<'a>,
    pub names: &'l mut Names,
    /// Goes before every name: `Liner`.
    pub prefix: String,
    /// The axis' fixed plane and its cross plane, made once.
    pub meridian: Option<String>,
    /// The bodies the features so far have made, one in the end.
    pub pieces: Vec<String>,
    pub before: Vec<String>,
}

/// How a sketch's values are named.
pub struct Labels<'s> {
    pub along: &'s str,
    pub away: &'s str,
    pub radius: &'s str,
}

impl<'l, 'a> Builder<'l, 'a> {
    pub fn new(lab: &'l mut Lab<'a>, names: &'l mut Names, prefix: String) -> Self {
        Self {
            lab,
            names,
            prefix,
            meridian: None,
            pieces: Vec::new(),
            before: Vec::new(),
        }
    }

    pub fn parameter(
        &mut self,
        name: &str,
        value: String,
        comment: &str,
    ) -> Result<String, String> {
        let name = self.names.free(&format!("{}_{name}", self.prefix));
        self.lab.run(
            json!({"cmd": "add_parameter", "name": name, "expression": value,
                            "group": self.prefix, "comment": comment}),
        )?;
        Ok(name)
    }
    pub fn length(&mut self, name: &str, value: f64, comment: &str) -> Result<String, String> {
        self.parameter(name, format!("{} mm", tidy(value)), comment)
    }
    pub fn angle(&mut self, name: &str, value: f64, comment: &str) -> Result<String, String> {
        self.parameter(name, format!("{} deg", degrees(value)), comment)
    }
    pub fn feature(&mut self, name: &str, def: Value) -> Result<String, String> {
        let name = format!("{} {name}", self.prefix);
        self.lab.feature(&name, def)
    }

    /// The plane through the axis that angles count from.
    pub fn meridian(&mut self, frame: &Frame) -> Result<String, String> {
        if let Some(p) = &self.meridian {
            return Ok(p.clone());
        }
        let p = self.feature("meridian plane", frame.meridian_plane().fixed())?;
        self.meridian = Some(p.clone());
        Ok(p)
    }

    /// The meridian plane turned about the axis by a value; with a value
    /// beside it, moved along its normal.
    pub fn turned_plane(
        &mut self,
        name: &str,
        frame: &Frame,
        angle: &str,
        offset: Option<&str>,
    ) -> Result<(String, Plane), String> {
        let base = self.meridian(frame)?;
        let mut uid = self.feature(
            &format!("{name} plane"),
            json!({"type": "construction_plane", "definition": {
                "type": "angle", "plane": base, "angle": angle,
                "line": {"origin": frame.axis.origin, "direction": frame.axis.dir}}}),
        )?;
        if let Some(o) = offset {
            uid = self.feature(
                &format!("{name} offset plane"),
                json!({"type": "construction_plane", "definition": {"type": "offset", "plane": uid, "distance": o}}),
            )?;
        }
        let plane = self.datum(&uid)?;
        Ok((uid, plane))
    }

    pub fn datum(&mut self, uid: &str) -> Result<Plane, String> {
        let d = self.lab.cad.query(&json!({"query": "datum", "uid": uid}))?;
        let v = |k: &str| -> Vec3 { std::array::from_fn(|i| d[k][i].as_f64().unwrap_or(0.0)) };
        Ok(Plane {
            origin: v("origin"),
            x: v("x_axis"),
            y: v("y_axis"),
        })
    }
}

impl Builder<'_, '_> {
    /// The body turned about the axis: its name.
    pub fn base(&mut self, frame: &Frame, profile: &Profile) -> Result<(), String> {
        let plane = self.meridian(frame)?;
        let labels = Labels {
            along: "X",
            away: "R",
            radius: "Round",
        };
        let sketch = self.profile_sketch("profile", &plane, profile, [0.0, 0.0], &labels, false)?;
        let regions = self.lab.regions(&sketch, &profile.inside)?;
        let uid = self.feature(
            "body",
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"}, "operation": "new_body",
                   "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
        )?;
        let _ = uid;
        self.gather()
    }

    pub fn gather(&mut self) -> Result<(), String> {
        let list = self.lab.uids()?;
        self.pieces = list
            .into_iter()
            .filter(|u| !self.before.contains(u))
            .collect();
        Ok(())
    }
}

impl Builder<'_, '_> {
    /// The whole body; the rows that could not be made are told.
    pub fn body(
        &mut self,
        plan: &Plan,
        labels: &[String],
    ) -> Result<(Vec<String>, Vec<String>), String> {
        let frame = plan.frame;
        self.before = self.lab.uids()?;
        self.base(&frame, &plan.base)?;
        let mut failed = Vec::new();
        for (row, name) in plan.rows.iter().zip(labels) {
            let mark = self.lab.mark();
            let used = self.names.used.clone();
            if let Err(e) = self.row(name, &frame, row) {
                failed.push(format!("{name}: {e}"));
                self.lab.back(mark)?;
                self.names.used = used;
            }
            self.gather()?;
        }
        if let Some((from, to)) = plan.sector {
            self.sector(&frame, plan, from, to)?;
            self.gather()?;
        }
        Ok((self.pieces.clone(), failed))
    }

    pub fn sector(&mut self, frame: &Frame, plan: &Plan, from: f64, to: f64) -> Result<(), String> {
        let ends = |k: usize| {
            plan.base
                .curves
                .iter()
                .flat_map(|c| [c.a[k], c.b[k], c.at(0.5)[k]])
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), v| {
                    (l.min(v), h.max(v))
                })
        };
        let ((s0, s1), (_, r1)) = (ends(0), ends(1));
        let m = (0.5 * r1).max(5.0).ceil();
        let (s0, s1, r1) = ((s0 - m).floor(), (s1 + m).ceil(), (r1 + m).ceil());
        let start = self.angle("Sector_Start", from, "where the sector starts")?;
        let span = self.angle("Sector_Angle", to - from, "how far the sector goes")?;
        let (uid, plane) = self.turned_plane("sector", frame, &start, None)?;
        let up = dot(plane.y, frame.turned(from).zero).signum();
        let (a, b, c, d) = ([s0, 0.0], [s1, 0.0], [s1, up * r1], [s0, up * r1]);
        let curves = [
            Segment::line(a, b),
            Segment::line(b, c),
            Segment::line(c, d),
            Segment::line(d, a),
        ];
        let sketch = self.feature("sector sketch", json!({"type": "sketch", "plane": uid, "entities": entities(&Profile { curves: curves.to_vec(), ..Profile::default() }).0}))?;
        let regions = self
            .lab
            .regions(&sketch, &[[0.5 * (s0 + s1), 0.5 * up * r1]])?;
        self.feature(
            "sector",
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "angle", "angle": span},
                   "operation": "intersect", "participants": self.pieces,
                   "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
        )?;
        Ok(())
    }
}

/// In (-180°, 180°].
pub fn positive_angle(a: f64) -> f64 {
    let a = a.rem_euclid(TAU);
    let a = if a > PI + 1e-9 { a - TAU } else { a };
    if a.abs() < 1e-9 { 0.0 } else { a }
}
