// SPDX-License-Identifier: MIT
//! The document the conversion works in: commands and queries as JSON,
//! trial features that are undone, and the measurements of their bodies.

use std::time::Instant;

use serde::Serialize;
use serde_json::{Value, json};

use crate::arrangement::{P2, Segment};
use crate::curves::Free;
use crate::geom::{Axis, LINEAR, Shape, Surface, Vec3, add, cross, mul, sub, unit};
use crate::plan::Plane;

/// A MitCad document: the model in this process or a server's.
pub trait Cad {
    /// Runs a JSON command (`{"cmd": …}`) and gives its result.
    fn command(&mut self, command: &Value) -> Result<Value, String>;
    /// Answers a JSON query (`{"query": …}`).
    fn query(&mut self, query: &Value) -> Result<Value, String>;
    /// A body as it is: the bytes of a BRep file.
    fn brep(&mut self, body: &str) -> Result<Vec<u8>, String>;
}

#[derive(Debug, Clone)]
pub struct BodyInfo {
    pub uid: String,
    pub name: String,
    pub volume: f64,
    pub area: f64,
    pub center: Vec3,
    pub solid: bool,
}

/// The document, with its calls counted and timed.
pub struct Meter<'a> {
    inner: &'a mut dyn Cad,
    pub calls: usize,
    pub seconds: f64,
}

impl Meter<'_> {
    fn timed<T>(&mut self, call: impl FnOnce(&mut dyn Cad) -> T) -> T {
        let start = Instant::now();
        let out = call(self.inner);
        self.calls += 1;
        self.seconds += start.elapsed().as_secs_f64();
        out
    }
    pub fn command(&mut self, command: &Value) -> Result<Value, String> {
        self.timed(|c| c.command(command))
    }
    pub fn query(&mut self, query: &Value) -> Result<Value, String> {
        self.timed(|c| c.query(query))
    }
    pub fn brep(&mut self, body: &str) -> Result<Vec<u8>, String> {
        self.timed(|c| c.brep(body))
    }
}

/// How long a phase of the conversion took, all its runs together and
/// with the phases inside it (`plan` holds `plan.shares`).
#[derive(Debug, Clone, Default, Serialize)]
pub struct Phase {
    pub name: String,
    /// Wall clock, seconds.
    pub seconds: f64,
    /// Commands and queries of the document, and the seconds they took.
    pub calls: usize,
    pub cad_seconds: f64,
}

/// What a plane cuts of a body, in the plane's coordinates.
#[derive(Debug, Clone, Default)]
pub struct Section {
    /// Lines, arcs and whole circles.
    pub curves: Vec<Segment>,
    /// Ellipses and splines, exact.
    pub free: Vec<Free<P2>>,
    /// The areas the curves enclose, as the sketch parts them: an area
    /// inside another is one of its own and a hole in the other. Whether
    /// an area is material the section does not tell.
    pub regions: Vec<Region>,
}

/// An area of a section.
#[derive(Debug, Clone, Copy)]
pub struct Region {
    pub area: f64,
    /// Its centre of area; outside it where it is a ring.
    pub center: P2,
    /// Its outline and the outlines of its holes.
    pub loops: usize,
}

pub struct Lab<'a> {
    pub cad: Meter<'a>,
    /// Commands since the document was handed over, to undo trials.
    depth: usize,
    phases: Vec<Phase>,
}

fn vec3(v: &Value) -> Vec3 {
    let g = |i: usize| v[i].as_f64().unwrap_or(0.0);
    [g(0), g(1), g(2)]
}

fn base64(bytes: &[u8]) -> String {
    const DIGITS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for c in bytes.chunks(3) {
        let n = (u32::from(c[0]) << 16)
            | (u32::from(*c.get(1).unwrap_or(&0)) << 8)
            | u32::from(*c.get(2).unwrap_or(&0));
        for k in 0..4 {
            out.push(if k <= c.len() {
                DIGITS[(n >> (18 - 6 * k)) as usize & 63] as char
            } else {
                '='
            });
        }
    }
    out
}

impl<'a> Lab<'a> {
    pub fn new(cad: &'a mut dyn Cad) -> Self {
        Self {
            cad: Meter {
                inner: cad,
                calls: 0,
                seconds: 0.0,
            },
            depth: 0,
            phases: Vec::new(),
        }
    }
    /// Runs a part of the conversion and adds its time to the phase of
    /// that name. Phases may lie in one another; name the inner ones after
    /// the outer (`plan.shares`).
    pub fn phase<T>(&mut self, name: &str, run: impl FnOnce(&mut Self) -> T) -> T {
        let (start, calls, seconds) = (Instant::now(), self.cad.calls, self.cad.seconds);
        let out = run(self);
        let at = match self.phases.iter().position(|p| p.name == name) {
            Some(at) => at,
            None => {
                self.phases.push(Phase {
                    name: name.to_owned(),
                    ..Phase::default()
                });
                self.phases.len() - 1
            }
        };
        let p = &mut self.phases[at];
        p.seconds += start.elapsed().as_secs_f64();
        p.calls += self.cad.calls - calls;
        p.cad_seconds += self.cad.seconds - seconds;
        out
    }
    /// The phases since the last call, in the order they first ended.
    pub fn take_phases(&mut self) -> Vec<Phase> {
        std::mem::take(&mut self.phases)
    }
    pub fn mark(&self) -> usize {
        self.depth
    }
    /// Undoes everything since the mark.
    pub fn back(&mut self, mark: usize) -> Result<(), String> {
        while self.depth > mark {
            self.cad.command(&json!({"cmd": "undo"}))?;
            self.depth -= 1;
        }
        Ok(())
    }
    /// Runs a command that makes one undo step.
    pub fn run(&mut self, command: Value) -> Result<Value, String> {
        let result = self.cad.command(&command)?;
        self.depth += 1;
        Ok(result)
    }
    /// Adds a feature; one that fails is undone and is an error.
    pub fn feature(&mut self, name: &str, def: Value) -> Result<String, String> {
        let mut command = json!({"cmd": "add_feature", "def": def});
        if !name.is_empty() {
            command["name"] = json!(name);
        }
        let result = self.run(command)?;
        let uid = result["uid"].as_str().unwrap_or_default().to_owned();
        if let Some(e) = result["error"].as_str() {
            let e = e.to_owned();
            self.back(self.depth - 1)?;
            return Err(e);
        }
        Ok(uid)
    }
    pub fn bodies(&mut self) -> Result<Vec<BodyInfo>, String> {
        let answer = self
            .cad
            .query(&json!({"query": "bodies", "properties": true}))?;
        let list = answer
            .as_array()
            .or_else(|| answer["bodies"].as_array())
            .cloned()
            .unwrap_or_default();
        Ok(list
            .iter()
            .map(|b| BodyInfo {
                uid: b["uid"].as_str().unwrap_or_default().to_owned(),
                name: b["name"].as_str().unwrap_or_default().to_owned(),
                volume: b["volume"].as_f64().unwrap_or(0.0),
                area: b["area"].as_f64().unwrap_or(0.0),
                center: vec3(if b["center"].is_array() {
                    &b["center"]
                } else {
                    &b["center_of_mass"]
                }),
                solid: b["kind"].as_str() == Some("solid"),
            })
            .collect())
    }
    /// A body as it is, as the `brep` of a base feature.
    pub fn freeze(&mut self, body: &str) -> Result<Value, String> {
        let bytes = self.cad.brep(body)?;
        Ok(
            json!({"format": "occt", "compression": "none", "size": bytes.len(), "data": base64(&bytes)}),
        )
    }
    pub fn volume(&mut self, body: &str) -> Result<f64, String> {
        let m = self
            .cad
            .query(&json!({"query": "measure", "a": {"body": body}}))?;
        m["a"]["volume"]
            .as_f64()
            .ok_or_else(|| format!("{body} has no volume"))
    }
    /// The bodies a feature made.
    pub fn made(&mut self, feature: &str) -> Result<Vec<String>, String> {
        let own = format!("{feature}.");
        Ok(self
            .uids()?
            .into_iter()
            .filter(|u| u.starts_with(&own))
            .collect())
    }
    /// The bodies there are, without their properties.
    pub fn uids(&mut self) -> Result<Vec<String>, String> {
        Ok(self.boxes()?.into_iter().map(|b| b.0).collect())
    }
    fn boxes(&mut self) -> Result<Vec<(String, Vec3, Vec3)>, String> {
        let answer = self.cad.query(&json!({"query": "bodies", "bbox": true}))?;
        let list = answer
            .as_array()
            .or_else(|| answer["bodies"].as_array())
            .cloned()
            .unwrap_or_default();
        Ok(list
            .iter()
            .map(|b| {
                (
                    b["uid"].as_str().unwrap_or_default().to_owned(),
                    vec3(&b["bbox"]["min"]),
                    vec3(&b["bbox"]["max"]),
                )
            })
            .collect())
    }
    pub fn volumes(&mut self, bodies: &[String]) -> Result<f64, String> {
        bodies.iter().map(|b| self.volume(b)).sum()
    }
    /// The volume the bodies of one list share with those of another.
    pub fn overlaps(&mut self, a: &[String], b: &[String]) -> Result<f64, String> {
        let mut sum = 0.0;
        for x in a {
            for y in b {
                sum += self.overlap(x, y)?;
            }
        }
        Ok(sum)
    }
    /// The volume bodies share with another whose faces lie on none of
    /// theirs.
    pub fn interference(&mut self, a: &[String], b: &str) -> Result<f64, String> {
        let mut sum = 0.0;
        for x in a {
            let r = self
                .cad
                .query(&json!({"query": "interference", "bodies": [x, b], "min_volume": 1e-9}))?;
            sum += r["pairs"].as_array().map_or(0.0, |p| {
                p.iter().filter_map(|x| x["volume"].as_f64()).sum::<f64>()
            });
        }
        Ok(sum)
    }
    /// The volume two bodies share.
    pub fn overlap(&mut self, a: &str, b: &str) -> Result<f64, String> {
        let r = self
            .cad
            .query(&json!({"query": "interference", "bodies": [a, b], "min_volume": 1e-9}));
        let shared: f64 = r
            .ok()
            .and_then(|r| {
                r["pairs"]
                    .as_array()
                    .map(|p| p.iter().filter_map(|x| x["volume"].as_f64()).sum())
            })
            .unwrap_or(0.0);
        if shared > 0.0 {
            return Ok(shared);
        }
        // Bodies with faces that lie on one another can come out as apart,
        // or as no result: then what one leaves of the other tells.
        let list = self.boxes()?;
        let (Some(p), Some(q)) = (
            list.iter().find(|x| x.0 == a),
            list.iter().find(|x| x.0 == b),
        ) else {
            return Err("no such body".to_owned());
        };
        if (0..3).any(|i| p.1[i] > q.2[i] || q.1[i] > p.2[i]) {
            return Ok(0.0);
        }
        let v = self.volume(a)?;
        let mark = self.mark();
        let cut = self.feature(
            "",
            json!({"type": "combine", "target": a, "tools": [b], "operation": "cut", "keep_tools": true}),
        );
        let left = match cut {
            Ok(uid) => {
                let own = format!("{uid}.");
                let left: Vec<String> = self
                    .uids()?
                    .into_iter()
                    .filter(|x| x == a || x.starts_with(&own))
                    .collect();
                self.volumes(&left)
            }
            Err(e) => Err(e),
        };
        self.back(mark)?;
        let left = left?;
        Ok((v - left).max(0.0))
    }
    pub fn shape(&mut self, body: &str) -> Result<Shape, String> {
        let mut read = |what: &str| -> Result<Value, String> {
            let mut all = Vec::new();
            loop {
                let page = self.cad.query(&json!({
                    "query": what, "body": body, "geometry": true, "offset": all.len(), "limit": 400
                }))?;
                let list = page[what].as_array().cloned().unwrap_or_default();
                let total = page["total"].as_u64().unwrap_or(0) as usize;
                if list.is_empty() {
                    break;
                }
                all.extend(list);
                if all.len() >= total {
                    break;
                }
            }
            Ok(Value::Array(all))
        };
        let faces = read("faces")?;
        let edges = read("edges")?;
        Ok(Shape::read(&faces, &edges))
    }
    /// Fills in the free curves of a body's free-form faces that lie in a
    /// plane through the axis or square to it.
    pub fn trace(&mut self, body: &str, shape: &mut Shape, axis: &Axis) -> Result<(), String> {
        let mark = self.mark();
        let mut wanted: Vec<(usize, Plane)> = Vec::new();
        for (i, e) in shape.edges.iter().enumerate() {
            if e.line
                || e.circle.is_some()
                || !e
                    .faces
                    .iter()
                    .any(|&f| shape.faces[f].surface == Surface::Other)
            {
                continue;
            }
            let (p, q) = (axis.sr(e.start), axis.sr(e.end));
            let far = if p[1] > q[1] { e.start } else { e.end };
            if axis.distance(far) < LINEAR {
                continue;
            }
            let out = unit(sub(far, axis.at(axis.sr(far)[0])));
            let plane = Plane {
                origin: axis.origin,
                x: axis.dir,
                y: out,
            };
            if crate::turned::in_meridian(&[e.start, e.end], axis) {
                wanted.push((i, plane));
            } else if (p[0] - q[0]).abs() < LINEAR {
                wanted.push((
                    i,
                    Plane {
                        origin: axis.at(p[0]),
                        x: out,
                        y: cross(axis.dir, out),
                    },
                ));
            }
        }
        for (i, plane) in wanted.into_iter().take(400) {
            let points = (|| -> Result<Free<P2>, String> {
                let p = self.feature("", plane.fixed())?;
                let s = self.feature("", json!({"type": "sketch", "plane": p, "entities": []}))?;
                self.run(json!({"cmd": "sketch.project", "sketch": s, "source": shape.edges[i].name, "body": body}))?;
                let sketch = self.cad.query(&json!({"query": "sketch", "uid": s}))?;
                sketch["entities"]
                    .as_array()
                    .and_then(|l| l.iter().find_map(crate::curves::free))
                    .ok_or_else(|| "no free curve".to_owned())
            })();
            self.back(mark)?;
            let Ok(free) = points else { continue };
            // In the plane, else it would be shorter there.
            let e = &mut shape.edges[i];
            if (crate::curves::length(&free.points) - e.length).abs() < 1e-3 * e.length {
                e.free =
                    Some(free.map(&|p: P2| {
                        add(plane.origin, add(mul(plane.x, p[0]), mul(plane.y, p[1])))
                    }));
            }
        }
        Ok(())
    }
    /// The curves where a plane cuts a body: the only way to the form of a
    /// free-form face. Works on any body there is, trial bodies too; all
    /// it makes is undone. A plane that misses the body gives an empty
    /// section.
    pub fn section(&mut self, body: &str, plane: &Plane) -> Result<Section, String> {
        let mark = self.mark();
        let read = (|| -> Result<Value, String> {
            let p = self.feature("", plane.fixed())?;
            let s = self.feature("", json!({"type": "sketch", "plane": p, "entities": []}))?;
            self.run(json!({"cmd": "sketch.project", "sketch": s, "body": body, "section": true}))?;
            self.cad.query(&json!({"query": "sketch", "uid": s}))
        })();
        self.back(mark)?;
        let sketch = match read {
            Ok(sketch) => sketch,
            Err(e) if e.contains("does not cut") => return Ok(Section::default()),
            Err(e) => return Err(e),
        };
        let mut section = Section::default();
        let p2 = |v: &Value| -> Option<P2> { Some([v[0].as_f64()?, v[1].as_f64()?]) };
        for e in sketch["entities"].as_array().into_iter().flatten() {
            let g = &e["geometry"];
            match e["type"].as_str() {
                Some("line") => {
                    if let (Some(a), Some(b)) = (p2(&g["start"]), p2(&g["end"])) {
                        section.curves.push(Segment::line(a, b));
                    }
                }
                Some("arc") => {
                    // Counter-clockwise from its start to its end, as the
                    // sketch has them.
                    if let (Some(center), Some(a), Some(b), Some(radius)) = (
                        p2(&g["center"]),
                        p2(&g["start"]),
                        p2(&g["end"]),
                        g["radius"].as_f64(),
                    ) {
                        section.curves.push(Segment {
                            a,
                            b,
                            curve: crate::arrangement::Curve::Arc { center, radius },
                        });
                    }
                }
                Some("circle") => {
                    if let (Some(center), Some(radius)) = (p2(&g["center"]), g["radius"].as_f64()) {
                        section.curves.push(Segment::arc(
                            center,
                            radius,
                            0.0,
                            std::f64::consts::TAU,
                        ));
                    }
                }
                _ => section.free.extend(crate::curves::free(e)),
            }
        }
        for r in sketch["regions"].as_array().into_iter().flatten() {
            if let (Some(area), Some(center)) = (r["area"].as_f64(), p2(&r["centroid"])) {
                section.regions.push(Region {
                    area,
                    center,
                    loops: r["loops"].as_array().map_or(1, Vec::len),
                });
            }
        }
        Ok(section)
    }
    /// The keys of the sketch's regions that hold the points.
    pub fn regions(&mut self, sketch: &str, points: &[P2]) -> Result<Vec<Value>, String> {
        let mut keys: Vec<Value> = Vec::new();
        for p in points {
            let r = self
                .cad
                .query(&json!({"query": "profiles", "sketch": sketch, "point": p}))?;
            let list = r
                .as_array()
                .or_else(|| r["profiles"].as_array())
                .cloned()
                .unwrap_or_default();
            for x in list {
                let key = json!({"sketch": sketch, "region": x["region"]});
                if x["region"].is_string() && !keys.contains(&key) {
                    keys.push(key);
                }
            }
        }
        if keys.is_empty() {
            return Err(format!("{sketch} has no area at the points"));
        }
        Ok(keys)
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn base64_pads_its_end() {
        for (text, code) in [
            ("", ""),
            ("f", "Zg=="),
            ("fo", "Zm8="),
            ("foo", "Zm9v"),
            ("foob", "Zm9vYg=="),
        ] {
            assert_eq!(super::base64(text.as_bytes()), code);
        }
    }
}
