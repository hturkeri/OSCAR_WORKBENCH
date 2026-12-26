// SPDX-License-Identifier: MIT
//! Dimensioned sketches: a turned profile from an origin, and a vane's or
//! slot's outline with its walls held as whole lines.

use std::f64::consts::FRAC_PI_2;

use serde_json::{Value, json};

use crate::arrangement::{Curve, MERGE, P2, Segment, dist};
use crate::geom::{ANGULAR, LINEAR};
use crate::plan::{Profile, entities, tidy};

use super::{Builder, Labels};

impl Builder<'_, '_> {
    /// A sketch whose upright and level lines, corners and arcs are
    /// dimensioned from an origin by named parameters. One the solver
    /// refuses is made without.
    pub fn profile_sketch(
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
        let log = self.made.mark();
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
                self.made.back(log);
                self.made
                    .undimensioned
                    .push((format!("{} {name} sketch", self.prefix), e));
                self.feature(&format!("{name} sketch"), plain)
            }
        }
    }

    #[allow(clippy::type_complexity)]
    pub fn dimensions(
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
}

impl Builder<'_, '_> {
    /// A vane's or slot's outline: its straight walls and arcs held as
    /// whole lines and circles, the corners where they meet.
    pub fn outline(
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
        let log = self.made.mark();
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
                let mut touched: Vec<usize> = Vec::new();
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
                        touched.push(j);
                    }
                }
                if free == 0 {
                    // Between two parallel walls it can still slide along
                    // them: how far it is along is a value of its own.
                    if let [j, k] = touched[..]
                        && curves[j].curve == Curve::Line
                        && curves[k].curve == Curve::Line
                    {
                        let (d, e) = (direction(j), direction(k));
                        if (d[0] * e[1] - d[1] * e[0]).abs() < 2.0 * ANGULAR {
                            let (axis, kind, what) = if d[0].abs() >= d[1].abs() {
                                (0, "horizontal_distance", "CX")
                            } else {
                                (1, "vertical_distance", "CY")
                            };
                            let v = value(
                                self,
                                format!("{name}_{what}"),
                                center[axis] - origin[axis],
                                false,
                                "of the round end's centre",
                            )?;
                            ds.push(json!({"id": id(), "type": kind, "a": zero, "b": cp, "value": v, "signed": true}));
                        }
                    }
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
                self.made.back(log);
                self.made
                    .undimensioned
                    .push((format!("{} {name} outline", self.prefix), e));
                self.feature(&format!("{name} outline"), plain)
            }
        }
    }
}

pub fn tangent(a: &Segment, b: &Segment, at: P2) -> bool {
    let along = |s: &Segment| match s.curve {
        Curve::Line => (s.b[1] - s.a[1]).atan2(s.b[0] - s.a[0]),
        Curve::Arc { center, .. } => (at[1] - center[1]).atan2(at[0] - center[0]) + FRAC_PI_2,
    };
    (along(a) - along(b)).sin().abs() < 2e-3
}
