// SPDX-License-Identifier: MIT
//! Makes the features of a plan: dimensioned sketches, construction planes
//! at an angle about the axis, pipes, extrusions and circular patterns,
//! their values named parameters.

use std::collections::BTreeSet;
use std::f64::consts::{FRAC_PI_2, PI, TAU};

use serde_json::{Value, json};

use crate::arrangement::{Curve, MERGE, P2, Segment, dist};
use crate::geom::{ANGULAR, Axis, LINEAR, Vec3, cross, dot, norm, sub};
use crate::lab::Lab;
use crate::plan::{Hole, Plan, Plane, Prism, Profile, Row, Tool, Turned, entities, near, tidy};
use crate::turned::Frame;

/// Names in use and the parameter group they go into.
pub struct Names {
    used: BTreeSet<String>,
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
    fn free(&mut self, name: &str) -> String {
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
fn degrees(a: f64) -> f64 {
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
    meridian: Option<String>,
    /// The bodies the features so far have made, one in the end.
    pieces: Vec<String>,
    before: Vec<String>,
}

/// How a sketch's values are named.
struct Labels<'s> {
    along: &'s str,
    away: &'s str,
    radius: &'s str,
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

    fn parameter(&mut self, name: &str, value: String, comment: &str) -> Result<String, String> {
        let name = self.names.free(&format!("{}_{name}", self.prefix));
        self.lab.run(
            json!({"cmd": "add_parameter", "name": name, "expression": value,
                            "group": self.prefix, "comment": comment}),
        )?;
        Ok(name)
    }
    fn length(&mut self, name: &str, value: f64, comment: &str) -> Result<String, String> {
        self.parameter(name, format!("{} mm", tidy(value)), comment)
    }
    fn angle(&mut self, name: &str, value: f64, comment: &str) -> Result<String, String> {
        self.parameter(name, format!("{} deg", degrees(value)), comment)
    }
    fn feature(&mut self, name: &str, def: Value) -> Result<String, String> {
        let name = format!("{} {name}", self.prefix);
        self.lab.feature(&name, def)
    }

    /// The plane through the axis that angles count from.
    fn meridian(&mut self, frame: &Frame) -> Result<String, String> {
        if let Some(p) = &self.meridian {
            return Ok(p.clone());
        }
        let p = self.feature("meridian plane", frame.meridian_plane().fixed())?;
        self.meridian = Some(p.clone());
        Ok(p)
    }

    /// The meridian plane turned about the axis by a value; with a value
    /// beside it, moved along its normal.
    fn turned_plane(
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

    fn datum(&mut self, uid: &str) -> Result<Plane, String> {
        let d = self.lab.cad.query(&json!({"query": "datum", "uid": uid}))?;
        let v = |k: &str| -> Vec3 { std::array::from_fn(|i| d[k][i].as_f64().unwrap_or(0.0)) };
        Ok(Plane {
            origin: v("origin"),
            x: v("x_axis"),
            y: v("y_axis"),
        })
    }

    /// A sketch whose upright and level lines, corners and arcs are
    /// dimensioned from an origin by named parameters. One the solver
    /// refuses is made without.
    fn profile_sketch(
        &mut self,
        name: &str,
        plane: &str,
        profile: &Profile,
        origin: P2,
        labels: &Labels,
        axis_line: bool,
    ) -> Result<String, String> {
        let curves = &profile.curves[..];
        let (mut list, ids, points) = entities(profile);
        let mut next = list.len() + 1;
        let zero = format!("p{next}");
        list.push(json!({"id": zero, "type": "point", "at": origin, "fixed": true}));
        next += 1;
        if axis_line {
            list.push(json!({"id": format!("p{next}"), "type": "point", "at": [origin[0] + 10.0, origin[1]], "fixed": true}));
            list.push(
                json!({"id": format!("c{}", next + 1), "type": "line", "start": zero,
                             "end": format!("p{next}"), "construction": true}),
            );
        }
        let plain = json!({"type": "sketch", "plane": plane, "entities": list});
        let mark = self.lab.mark();
        let used = self.names.used.clone();
        let made = self
            .dimensions(curves, &ids, &points, &zero, origin, labels)
            .and_then(|(k, d)| {
                let mut def = plain.clone();
                def["constraints"] = json!(k);
                def["dimensions"] = json!(d);
                self.feature(&format!("{name} sketch"), def)
            });
        match made {
            Ok(uid) => Ok(uid),
            Err(e) => {
                if std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_some() {
                    eprintln!("{name}: undimensioned: {e}");
                }
                self.lab.back(mark)?;
                self.names.used = used;
                self.feature(&format!("{name} sketch"), plain)
            }
        }
    }

    #[allow(clippy::type_complexity)]
    fn dimensions(
        &mut self,
        curves: &[Segment],
        ids: &[(String, String, String)],
        points: &[(String, P2)],
        zero: &str,
        origin: P2,
        labels: &Labels,
    ) -> Result<(Vec<Value>, Vec<Value>), String> {
        let (mut constraints, mut dimensions) = (Vec::new(), Vec::new());
        let mut k = 0;
        let mut id = || {
            k += 1;
            format!("k{k}")
        };
        // Points one upright line joins have one position along, those a
        // level line joins one distance away.
        let find = |of: &str| points.iter().position(|(p, _)| p == of).unwrap();
        let mut class: [Vec<usize>; 2] = [(0..points.len()).collect(), (0..points.len()).collect()];
        let mut arcs = Vec::new();
        for (c, (cid, a, b)) in curves.iter().zip(ids) {
            let (i, j) = (find(a), find(b));
            if let Curve::Arc { center, radius, .. } = c.curve {
                arcs.push((cid.clone(), center, radius, i, j));
                continue;
            }
            let (p, q) = (points[i].1, points[j].1);
            for (axis, kind) in [(0, "vertical"), (1, "horizontal")] {
                if tidy(p[axis]) == tidy(q[axis]) {
                    constraints.push(json!({"id": id(), "type": kind, "line": cid}));
                    let (from, to) = (class[axis][j], class[axis][i]);
                    class[axis]
                        .iter_mut()
                        .filter(|x| **x == from)
                        .for_each(|x| *x = to);
                }
            }
        }
        let on_curve = |i: usize| ids.iter().any(|(_, a, b)| find(a) == i || find(b) == i);
        for (axis, kind, name) in [
            (0, "horizontal_distance", labels.along),
            (1, "vertical_distance", labels.away),
        ] {
            let mut firsts: Vec<usize> = (0..points.len())
                .filter(|&i| class[axis][i] == i && on_curve(i))
                .collect();
            firsts.sort_by(|&a, &b| points[a].1[axis].total_cmp(&points[b].1[axis]));
            // Lines at one place share its parameter, as an outer radius of
            // several rings.
            let mut last: Option<(f64, String)> = None;
            for i in firsts {
                let v = tidy(points[i].1[axis] - origin[axis]);
                if v == 0.0 {
                    let kind = if axis == 0 {
                        "vertical_points"
                    } else {
                        "horizontal_points"
                    };
                    constraints
                        .push(json!({"id": id(), "type": kind, "a": zero, "b": points[i].0}));
                    continue;
                }
                let what = if axis == 0 {
                    "position along the axis"
                } else {
                    "distance from the axis"
                };
                let p = match last {
                    Some((u, p)) if u == v => p,
                    _ => self.length(&format!("{name}1"), v, what)?,
                };
                last = Some((v, p.clone()));
                dimensions.push(
                    json!({"id": id(), "type": kind, "a": zero, "b": points[i].0,
                                       "value": p, "signed": true}),
                );
            }
        }
        for (cid, _, radius, i, j) in arcs {
            let chord = dist(points[i].1, points[j].1);
            if i == j {
                let p = self.length(&format!("{}1", labels.radius), radius, "radius")?;
                dimensions.push(json!({"id": id(), "type": "radius", "curve": cid, "value": p}));
            } else if (chord - 2.0 * radius).abs() > 1e-3 * radius {
                let p = self.length(
                    &format!("{}1", labels.radius),
                    radius,
                    "radius of a rounding",
                )?;
                dimensions.push(json!({"id": id(), "type": "radius", "curve": cid, "value": p}));
            }
        }
        Ok((constraints, dimensions))
    }

    /// The body turned about the axis: its name.
    fn base(&mut self, frame: &Frame, profile: &Profile) -> Result<(), String> {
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

    fn gather(&mut self) -> Result<(), String> {
        let list = self.lab.uids()?;
        self.pieces = list
            .into_iter()
            .filter(|u| !self.before.contains(u))
            .collect();
        Ok(())
    }

    fn hole(
        &mut self,
        name: &str,
        frame: &Frame,
        h: &Hole,
        shared: &mut Vec<String>,
        angle: &str,
        adds: bool,
    ) -> Result<Vec<String>, String> {
        let middle = h.at(0.5 * (h.from + h.to));
        let axial = h.dir[1].abs() < ANGULAR;
        if shared.is_empty() {
            shared.push(self.length(&format!("{name}_D"), h.diameter, "diameter")?);
            if axial {
                shared.push(self.length(
                    &format!("{name}_R"),
                    h.foot[1],
                    "distance from the axis",
                )?);
            } else {
                shared.push(self.length(
                    &format!("{name}_X"),
                    middle[0],
                    "position along the axis at the wall",
                )?);
            }
            if h.offset.abs() > LINEAR {
                shared.push(self.length(&format!("{name}_Offset"), h.offset, "beside the axis")?);
            } else {
                shared.push(String::new());
            }
            let tilt = h.dir[0].atan2(h.dir[1]);
            if !axial && tilt.abs() > ANGULAR {
                shared.push(self.angle(
                    &format!("{name}_Tilt"),
                    tilt,
                    "from square to the axis",
                )?);
            } else {
                shared.push(String::new());
            }
        }
        let offset = (!shared[2].is_empty()).then(|| shared[2].clone());
        // The plane's normal is the frame's axis × side: minus the side.
        let (uid, plane) = self.turned_plane(name, frame, angle, None)?;
        let (uid, plane) = match offset {
            None => (uid, plane),
            Some(o) => {
                let side = frame.turned(h.angle).side();
                let sign = if dot(plane.normal(), side) < 0.0 {
                    "-"
                } else {
                    ""
                };
                let uid = self.feature(
                    &format!("{name} offset plane"),
                    json!({"type": "construction_plane", "definition": {
                        "type": "offset", "plane": uid, "distance": format!("{sign}{o}")}}),
                )?;
                let plane = self.datum(&uid)?;
                (uid, plane)
            }
        };
        let place = h.plane(frame);
        let of = |p: P2| -> P2 {
            let q =
                std::array::from_fn(|i| place.origin[i] + place.x[i] * p[0] + place.y[i] * p[1]);
            plane.to(q)
        };
        let (a, b) = (of(h.at(h.from)), of(h.at(h.to)));
        let zero = of([0.0, 0.0]);
        let mut dims = Vec::new();
        let mut dim = |kind: &str, point: &str, value: String| {
            dims.push(
                json!({"id": format!("k{}", dims.len() + 1), "type": kind, "a": "p1", "b": point,
                             "value": value, "signed": true}),
            );
        };
        let mm = |v: f64| format!("{} mm", tidy(v));
        // The plane keeps the axis as its own x.
        if axial {
            dim("horizontal_distance", "p2", mm(a[0] - zero[0]));
            dim("horizontal_distance", "p3", mm(b[0] - zero[0]));
            dim("vertical_distance", "p2", shared[1].clone());
            dim("vertical_distance", "p3", shared[1].clone());
        } else {
            let x = &shared[1];
            for (p, q) in [("p2", a), ("p3", b)] {
                let along = if shared[3].is_empty() {
                    x.clone()
                } else {
                    format!(
                        "{x} + ({}) * tan({})",
                        mm(q[1] - zero[1] - middle[1]),
                        shared[3]
                    )
                };
                dim("horizontal_distance", p, along);
                dim("vertical_distance", p, mm(q[1] - zero[1]));
            }
        }
        let sketch = self.feature(
            &format!("{name} line"),
            json!({"type": "sketch", "plane": uid, "entities": [
                {"id": "p1", "type": "point", "at": zero, "fixed": true},
                {"id": "p2", "type": "point", "at": a}, {"id": "p3", "type": "point", "at": b},
                {"id": "c4", "type": "line", "start": "p2", "end": "p3"}], "dimensions": dims}),
        )?;
        let pipe = self.feature(
            name,
            json!({"type": "pipe", "path": {"sketch": sketch, "curves": ["c4"]}, "size": shared[0],
                   "operation": if adds { "join" } else { "cut" }, "participants": self.pieces}),
        )?;
        Ok(vec![pipe])
    }

    fn turned(
        &mut self,
        name: &str,
        frame: &Frame,
        t: &Turned,
        angle: f64,
        adds: bool,
    ) -> Result<Vec<String>, String> {
        let own = turn_axis(&t.frame.axis, frame, angle);
        let labels = [
            format!("{name}_X"),
            format!("{name}_R"),
            format!("{name}_Round"),
        ];
        let labels = Labels {
            along: &labels[0],
            away: &labels[1],
            radius: &labels[2],
        };
        // In the plane through both axes where there is one.
        let out = sub(own.origin, frame.axis.origin);
        let normal = cross(frame.axis.dir, own.dir);
        let radial = {
            let along = dot(out, frame.axis.dir);
            sub(out, crate::geom::mul(frame.axis.dir, along))
        };
        let parallel = norm(normal) < ANGULAR;
        let square = dot(frame.axis.dir, own.dir).abs() < ANGULAR;
        let meets = !parallel && (dot(out, normal) / norm(normal)).abs() < LINEAR;
        let (uid, plane, origin) = if (parallel && norm(radial) > LINEAR) || (square && meets) {
            let toward = if parallel {
                crate::geom::add(frame.axis.origin, radial)
            } else {
                crate::geom::add(frame.axis.origin, own.dir)
            };
            let a = self.angle(
                &format!("{name}_Angle"),
                positive_angle(frame.angle(toward)),
                "about the axis",
            )?;
            let (uid, plane) = self.turned_plane(name, frame, &a, None)?;
            let o = plane.to(if parallel {
                frame.axis.origin
            } else {
                own.origin
            });
            (
                uid,
                plane,
                if parallel {
                    [0.0, plane.to(own.origin)[1]]
                } else {
                    [o[0], 0.0]
                },
            )
        } else {
            let fixed = Plane {
                origin: own.origin,
                x: own.dir,
                y: Frame::new(own).zero,
            };
            (
                self.feature(&format!("{name} plane"), fixed.fixed())?,
                fixed,
                [0.0, 0.0],
            )
        };
        // The profile's own coordinates to the sketch's.
        let d3 = own.dir;
        let dir = [dot(d3, plane.x), dot(d3, plane.y)];
        let o = plane.to(own.origin);
        let map = |p: P2| {
            [
                o[0] + p[0] * dir[0] - p[1] * dir[1],
                o[1] + p[0] * dir[1] + p[1] * dir[0],
            ]
        };
        let profile = t.profile.moved(&map);
        let sketch = self.profile_sketch(name, &uid, &profile, origin, &labels, false)?;
        let regions = self.lab.regions(&sketch, &profile.inside)?;
        let uid = self.feature(
            name,
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"},
                   "axis": {"origin": own.origin, "direction": own.dir},
                   "operation": if adds { "join" } else { "cut" }, "participants": self.pieces}),
        )?;
        Ok(vec![uid])
    }

    /// A vane's or slot's outline: its straight walls and arcs held as
    /// whole lines and circles, the corners where they meet.
    fn outline(
        &mut self,
        name: &str,
        plane: &str,
        profile: &Profile,
        origin: P2,
        shared: &mut Vec<String>,
    ) -> Result<String, String> {
        let curves = &profile.curves[..];
        let (mut list, ids, points) = entities(profile);
        let n = list.len();
        let (zero, far, level) = (
            format!("p{}", n + 1),
            format!("p{}", n + 2),
            format!("c{}", n + 3),
        );
        list.push(json!({"id": zero, "type": "point", "at": origin, "fixed": true}));
        list.push(
            json!({"id": far, "type": "point", "at": [origin[0] + 10.0, origin[1]], "fixed": true}),
        );
        list.push(
            json!({"id": level, "type": "line", "start": zero, "end": far, "construction": true}),
        );
        let plain = json!({"type": "sketch", "plane": plane, "entities": list});
        let mark = self.lab.mark();
        let (used, before) = (self.names.used.clone(), shared.clone());
        let mut attempt = || -> Result<String, String> {
            let (mut ks, mut ds) = (Vec::new(), Vec::new());
            let mut k = 0;
            let mut id = || {
                k += 1;
                format!("k{k}")
            };
            let mut at = 0;
            let mut value = |b: &mut Self,
                             name: String,
                             v: f64,
                             angle: bool,
                             what: &str|
             -> Result<String, String> {
                if at == shared.len() {
                    shared.push(if angle {
                        b.angle(&name, v, what)?
                    } else {
                        b.length(&name, v, what)?
                    });
                }
                at += 1;
                Ok(shared[at - 1].clone())
            };
            let lines: Vec<usize> = {
                let mut l: Vec<usize> = (0..curves.len())
                    .filter(|&i| curves[i].curve == Curve::Line)
                    .collect();
                l.sort_by(|&a, &b| curves[b].length().total_cmp(&curves[a].length()));
                l
            };
            let direction = |i: usize| {
                let (a, b) = (curves[i].a, curves[i].b);
                let l = dist(a, b);
                [(b[0] - a[0]) / l, (b[1] - a[1]) / l]
            };
            // Lines already held, one for each direction.
            let mut held: Vec<usize> = Vec::new();
            for &i in &lines {
                let d = direction(i);
                let same = held.iter().copied().find(|&j| {
                    let e = direction(j);
                    (d[0] * e[1] - d[1] * e[0]).abs() < 2.0 * ANGULAR
                });
                if let Some(j) = same {
                    ks.push(json!({"id": id(), "type": "parallel", "a": ids[j].0, "b": ids[i].0}));
                    let (p, q) = (curves[j].a, curves[i].a);
                    let e = direction(j);
                    let gap = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]).abs();
                    let v = value(self, format!("{name}_T"), gap, false, "between the walls")?;
                    ds.push(json!({"id": id(), "type": "line_distance", "a": ids[j].0, "b": ids[i].0, "value": v}));
                    continue;
                }
                held.push(i);
                if d[1].abs() < ANGULAR {
                    ks.push(json!({"id": id(), "type": "horizontal", "line": ids[i].0}));
                } else if d[0].abs() < ANGULAR {
                    ks.push(json!({"id": id(), "type": "vertical", "line": ids[i].0}));
                } else {
                    let v = value(
                        self,
                        format!("{name}_Wall_Angle"),
                        d[0].acos(),
                        true,
                        "of the wall",
                    )?;
                    ds.push(
                        json!({"id": id(), "type": "angle", "a": level, "b": ids[i].0, "value": v}),
                    );
                }
                let v = ((origin[0] - curves[i].a[0]) * d[1] - (origin[1] - curves[i].a[1]) * d[0])
                    .abs();
                if v < LINEAR {
                    ks.push(json!({"id": id(), "type": "coincident", "point": zero, "entity": ids[i].0}));
                } else {
                    let v = value(
                        self,
                        format!("{name}_Shift"),
                        v,
                        false,
                        "of the wall from the axis",
                    )?;
                    ds.push(json!({"id": id(), "type": "point_line_distance", "point": zero, "line": ids[i].0, "value": v}));
                }
            }
            for (i, c) in curves.iter().enumerate() {
                let Curve::Arc { center, radius, .. } = c.curve else {
                    continue;
                };
                let cp = list
                    .iter()
                    .find(|e| e["id"] == json!(ids[i].0))
                    .and_then(|e| e["center"].as_str())
                    .unwrap_or_default()
                    .to_owned();
                let v = value(self, format!("{name}_R"), radius, false, "radius")?;
                ds.push(json!({"id": id(), "type": "radius", "curve": ids[i].0, "value": v}));
                // Tangent to its neighbours: they place it.
                let mut free = 2;
                for (j, o) in curves.iter().enumerate() {
                    if i == j || free == 0 {
                        continue;
                    }
                    let shared_end = [c.a, c.b]
                        .into_iter()
                        .find(|p| dist(*p, o.a) < MERGE || dist(*p, o.b) < MERGE);
                    let Some(p) = shared_end else { continue };
                    if tangent(c, o, p) && (o.curve == Curve::Line || j < i) {
                        let at = &points.iter().find(|q| dist(q.1, p) < MERGE).unwrap().0;
                        ks.push(json!({"id": id(), "type": "tangent", "a": ids[j].0, "b": ids[i].0, "at": at}));
                        free -= 1;
                    }
                }
                if free == 0 {
                    continue;
                }
                if dist(center, origin) < LINEAR {
                    ks.push(json!({"id": id(), "type": "coincident", "point": cp, "entity": zero}));
                    continue;
                }
                for (axis, kind, what) in [
                    (0, "horizontal_distance", "CX"),
                    (1, "vertical_distance", "CY"),
                ]
                .into_iter()
                .take(free)
                {
                    let v = value(
                        self,
                        format!("{name}_{what}"),
                        center[axis] - origin[axis],
                        false,
                        "of the arc's centre",
                    )?;
                    ds.push(json!({"id": id(), "type": kind, "a": zero, "b": cp, "value": v, "signed": true}));
                }
            }
            let mut def = plain.clone();
            def["constraints"] = json!(ks);
            def["dimensions"] = json!(ds);
            self.feature(&format!("{name} outline"), def)
        };
        match attempt() {
            Ok(uid) => Ok(uid),
            Err(e) => {
                if std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_some() {
                    eprintln!("{name}: undimensioned: {e}");
                }
                self.lab.back(mark)?;
                self.names.used = used;
                *shared = before;
                self.feature(&format!("{name} outline"), plain)
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn prism(
        &mut self,
        name: &str,
        frame: &Frame,
        p: &Prism,
        shared: &mut Vec<String>,
        turn: f64,
        adds: bool,
    ) -> Result<(Vec<String>, bool), String> {
        let d = p.plane.normal();
        let axis = &frame.axis;
        // Where the direction is square to the axis, on the plane turned to
        // it; a pushed direction along the axis, on the cross plane.
        let square = dot(axis.dir, d).abs() < ANGULAR;
        let (uid, plane) = if p.along_axis {
            let f = frame.turned(turn);
            let fixed = Plane {
                origin: f.axis.origin,
                x: f.zero,
                y: f.side(),
            };
            let mut uid = self.feature(&format!("{name} cross plane"), fixed.fixed())?;
            let x = self.length(
                &format!("{name}_X"),
                p.from,
                "where it starts along the axis",
            )?;
            uid = self.feature(
                &format!("{name} plane"),
                json!({"type": "construction_plane", "definition": {"type": "offset", "plane": uid, "distance": x}}),
            )?;
            (uid, fixed)
        } else if square {
            let a = frame.angle(crate::geom::add(axis.origin, d)) + turn;
            let base = Plane {
                origin: axis.origin,
                x: axis.dir,
                y: cross(frame.zero, axis.dir),
            };
            let base = self.feature(&format!("{name} zero plane"), base.fixed())?;
            let v = self.angle(
                &format!("{name}_Angle"),
                positive_angle(a),
                "about the axis",
            )?;
            let uid = self.feature(
                &format!("{name} plane"),
                json!({"type": "construction_plane", "definition": {"type": "angle", "plane": base, "angle": v,
                    "line": {"origin": axis.origin, "direction": axis.dir}}}),
            )?;
            let plane = self.datum(&uid)?;
            (uid, plane)
        } else {
            let r = |v: Vec3| crate::geom::turn(v, axis.dir, turn);
            let fixed = Plane {
                origin: axis.origin,
                x: r(p.plane.x),
                y: r(p.plane.y),
            };
            (
                self.feature(&format!("{name} plane"), fixed.fixed())?,
                fixed,
            )
        };
        // The profile turned with the seed.
        let place = Plane {
            origin: p.plane.origin,
            x: crate::geom::turn(p.plane.x, axis.dir, turn),
            y: crate::geom::turn(p.plane.y, axis.dir, turn),
        };
        let x = [dot(place.x, plane.x), dot(place.x, plane.y)];
        let map = |q: P2| [q[0] * x[0] - q[1] * x[1], q[0] * x[1] + q[1] * x[0]];
        let profile = p.profile.moved(&map);
        let sketch = self.outline(name, &uid, &profile, [0.0, 0.0], shared)?;
        let regions = self.lab.regions(&sketch, &profile.inside)?;
        let deep = self.length(&format!("{name}_H"), p.to - p.from, "how deep it goes")?;
        let start = if p.along_axis {
            json!({"type": "plane"})
        } else {
            let s = self.length(
                &format!("{name}_From"),
                p.from,
                "where it starts from the axis",
            )?;
            json!({"type": "offset", "offset": s})
        };
        let mut def = json!({"type": "extrude", "profiles": regions, "start": start,
                             "extent": {"type": "distance", "distance": deep}});
        if p.along_axis {
            def.as_object_mut().unwrap().remove("start");
        }
        let Some(clip) = &p.clip else {
            def["operation"] = json!(if adds { "join" } else { "cut" });
            def["participants"] = json!(self.pieces);
            return Ok((vec![self.feature(name, def)?], false));
        };
        // Its ends lie on turned faces: kept to the ring between them.
        def["operation"] = json!("new_body");
        let tool = format!("{}.b0", self.feature(name, def)?);
        let meridian = self.meridian(frame)?;
        let names = [
            format!("{name}_Ring_X"),
            format!("{name}_Ring_R"),
            format!("{name}_Ring_Round"),
        ];
        let labels = Labels {
            along: &names[0],
            away: &names[1],
            radius: &names[2],
        };
        let sketch = self.profile_sketch(
            &format!("{name} ring"),
            &meridian,
            clip,
            [0.0, 0.0],
            &labels,
            false,
        )?;
        let regions = self.lab.regions(&sketch, &clip.inside)?;
        self.feature(
            &format!("{name} ends"),
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"}, "operation": "intersect",
                   "participants": [tool],
                   "axis": {"origin": axis.origin, "direction": axis.dir}}),
        )?;
        Ok((vec![tool], true))
    }

    /// A row: one seed for each run of equal pitch, and its pattern.
    fn row(&mut self, name: &str, frame: &Frame, row: &Row) -> Result<(), String> {
        let mut shared = Vec::new();
        let runs = runs(&row.angles);
        for (k, (first, count)) in runs.iter().enumerate() {
            let label = if runs.len() == 1 {
                name.to_owned()
            } else {
                format!("{name}_{}", (b'a' + k as u8 % 26) as char)
            };
            let (seeds, bodies) = match &row.tool {
                Tool::Hole(h) => {
                    let a = positive_angle(h.angle + first);
                    let pitch = TAU / *count as f64;
                    let a = if *count > 1 { a.rem_euclid(pitch) } else { a };
                    let a = if (a - pitch).abs() < 1e-6 { 0.0 } else { a };
                    let angle = self.angle(
                        &format!("{label}_Angle"),
                        a,
                        "of the first one about the axis",
                    )?;
                    let hole = Hole { angle: a, ..*h };
                    (
                        self.hole(name, frame, &hole, &mut shared, &angle, row.adds)?,
                        false,
                    )
                }
                Tool::Turned(t) => (self.turned(&label, frame, t, *first, row.adds)?, false),
                Tool::Prism(p) => self.prism(&label, frame, p, &mut shared, *first, row.adds)?,
            };
            let mut pattern = None;
            if *count > 1 {
                let n = self.parameter(
                    &format!("{label}_N"),
                    format!("{count}"),
                    "how many round the axis",
                )?;
                let objects = if bodies {
                    json!({"type": "bodies", "bodies": &seeds})
                } else {
                    json!({"type": "features", "features": &seeds})
                };
                let uid = self.feature(
                    &format!("{label} row"),
                    json!({"type": "circular_pattern", "objects": objects, "quantity": n, "angle": "360 deg",
                           "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
                )?;
                pattern = Some(uid);
            }
            if bodies {
                // One boolean for the row; every piece of the body takes part.
                let (target, rest) = self.pieces.split_first().ok_or("no body")?;
                let (target, mut tools) = (target.clone(), seeds);
                if row.adds {
                    tools.extend(rest.iter().cloned());
                }
                let title = format!("{label} {}", if row.adds { "join" } else { "cut" });
                let def = |tools: &[String]| {
                    json!({"type": "combine", "target": target, "tools": tools,
                           "operation": if row.adds { "join" } else { "cut" }})
                };
                let Some(pattern) = pattern else {
                    self.feature(&title, def(&tools))?;
                    continue;
                };
                // The copies through their pattern: the boolean follows its
                // quantity. MitCad before 0.86 takes them one by one only.
                let mut follows = def(&tools);
                follows["tool_features"] = json!([pattern]);
                let mark = self.lab.mark();
                if self.feature(&title, follows).is_err() {
                    self.lab.back(mark)?;
                    tools.extend(self.lab.made(&pattern)?);
                    self.feature(&title, def(&tools))?;
                }
            }
        }
        Ok(())
    }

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

    fn sector(&mut self, frame: &Frame, plan: &Plan, from: f64, to: f64) -> Result<(), String> {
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

fn turn_axis(own: &Axis, frame: &Frame, angle: f64) -> Axis {
    let a = &frame.axis;
    let turn = |v: Vec3| crate::geom::turn(v, a.dir, angle);
    let mut t = *own;
    t.origin = crate::geom::add(a.origin, turn(sub(own.origin, a.origin)));
    t.dir = turn(own.dir);
    t
}

/// In (-180°, 180°].
pub fn positive_angle(a: f64) -> f64 {
    let a = a.rem_euclid(TAU);
    let a = if a > PI + 1e-9 { a - TAU } else { a };
    if a.abs() < 1e-9 { 0.0 } else { a }
}

fn tangent(a: &Segment, b: &Segment, at: P2) -> bool {
    let along = |s: &Segment| match s.curve {
        Curve::Line => (s.b[1] - s.a[1]).atan2(s.b[0] - s.a[0]),
        Curve::Arc { center, .. } => (at[1] - center[1]).atan2(at[0] - center[0]) + FRAC_PI_2,
    };
    (along(a) - along(b)).sin().abs() < 2e-3
}

/// The angles as runs of equal pitch round the whole turn, the longest
/// first: where each starts and how many it has.
pub fn runs(angles: &[f64]) -> Vec<(f64, usize)> {
    let mut left: Vec<f64> = angles.to_vec();
    let mut out = Vec::new();
    while !left.is_empty() {
        let mut best = (left[0], 1, vec![0]);
        'count: for n in (2..=left.len()).rev() {
            for &first in &left {
                let hit: Option<Vec<usize>> = (0..n)
                    .map(|k| {
                        left.iter()
                            .position(|a| near(*a, first + TAU * k as f64 / n as f64))
                    })
                    .collect();
                if let Some(hit) = hit {
                    best = (first, n, hit);
                    break 'count;
                }
            }
        }
        let (first, n, mut hit) = best;
        out.push((first, n));
        hit.sort_unstable();
        for i in hit.into_iter().rev() {
            left.remove(i);
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_row_with_a_hole_missing_is_two_runs() {
        let angles: Vec<f64> = (0..8)
            .filter(|k| *k != 3)
            .map(|k| TAU * k as f64 / 8.0)
            .collect();
        let r = runs(&angles);
        assert_eq!(r.iter().map(|x| x.1).sum::<usize>(), 7);
        assert_eq!(r[0].1, 4);
        let full: Vec<f64> = (0..32).map(|k| 0.1 + TAU * k as f64 / 32.0).collect();
        assert_eq!(runs(&full).len(), 1);
    }
}
