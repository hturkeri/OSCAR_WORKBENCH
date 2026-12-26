// SPDX-License-Identifier: MIT
//! Dimensioned sketches: a turned profile from an origin, and a vane's or
//! slot's outline with its walls held as whole lines.

use std::f64::consts::{FRAC_PI_2, PI, TAU};

use serde_json::{Value, json};

use crate::arrangement::{Curve, MERGE, P2, Segment, dist};
use crate::geom::{ANGULAR, LINEAR};
use crate::plan::{Profile, entities, tidy};

use crate::plan::Plan;
use crate::plan::dressup_off::{
    NOT_THERE, Rounding, alike, bevel_def, doubt, even, references, restored, stands,
};
use crate::tools::Seat;
use crate::turned::Frame;

use super::{Builder, Labels};

/// What the roundings that were taken off ask of the build.
#[derive(Debug, Clone, Default)]
pub struct Dressing {
    /// Where about the axis the base's faces close on themselves: an
    /// angle no rounding lies at. A fillet over that line fails.
    pub seam: Option<f64>,
    /// The roundings: a row rounds its own seed.
    pub roundings: Vec<Rounding>,
    /// The base's dimensions: which way (0 along, 1 away, 2 a radius),
    /// the value and its parameter. A sketch that follows the base's
    /// outline takes them.
    pub known: Vec<(usize, f64, String)>,
    pub share: Share,
}

/// Whether a sketch gives its dimensions' parameters to later ones, or
/// takes those of equal value.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub enum Share {
    #[default]
    None,
    Give,
    Take,
}

impl Dressing {
    pub fn of(plan: &Plan) -> Self {
        let frame = plan.base.frame();
        let spans: Vec<(f64, f64)> = plan
            .roundings
            .iter()
            .flat_map(|r| &r.sharp)
            .filter_map(|s| {
                // The angles its box reaches, from that of its middle.
                let mid: [f64; 3] = std::array::from_fn(|i| 0.5 * (s.min[i] + s.max[i]));
                if frame.axis.distance(mid) < LINEAR {
                    return None;
                }
                let at = frame.angle(mid);
                let (mut lo, mut hi) = (0.0_f64, 0.0_f64);
                for k in 0..8 {
                    let p: [f64; 3] =
                        std::array::from_fn(|i| if k >> i & 1 == 0 { s.min[i] } else { s.max[i] });
                    if frame.axis.distance(p) < LINEAR {
                        return Some((0.0, TAU));
                    }
                    let d = (frame.angle(p) - at + PI).rem_euclid(TAU) - PI;
                    lo = lo.min(d);
                    hi = hi.max(d);
                }
                Some((at + lo, at + hi))
            })
            .collect();
        Self {
            seam: free_angle(&spans),
            roundings: plan.roundings.clone(),
            ..Self::default()
        }
    }
}

/// Which of the places, in rising order, lie a small step after the one
/// before that repeats among them: the step, for those. Small is a
/// quarter of what the places span: steps as large are places of their
/// own, alike by chance.
pub fn repeated_steps(places: &[f64]) -> Vec<Option<f64>> {
    let n = places.len();
    let mut out = vec![None; n];
    if n < 3 {
        return out;
    }
    let span = places[n - 1] - places[0];
    let step = |j: usize| tidy(places[j] - places[j - 1]);
    #[allow(clippy::needless_range_loop)]
    for j in 1..n {
        let s = step(j);
        if s > 0.0 && s <= 0.25 * span && (1..n).filter(|&k| step(k) == s).count() >= 2 {
            out[j] = Some(s);
        }
    }
    out
}

/// The middle of the widest gap the spans of angles leave round the turn;
/// none where they leave less than a twentieth of it, or where 0 is as
/// free as any.
pub fn free_angle(spans: &[(f64, f64)]) -> Option<f64> {
    if spans.is_empty() {
        return None;
    }
    let clear = |a: f64, by: f64| {
        spans.iter().all(|(lo, hi)| {
            let w = hi - lo + 2.0 * by;
            w < TAU && (a - (lo - by)).rem_euclid(TAU) > w
        })
    };
    if clear(0.0, 0.3) {
        return None;
    }
    // The ends of the spans are where gaps start.
    let mut best: Option<(f64, f64)> = None;
    for (_, hi) in spans {
        let gap = spans
            .iter()
            .map(|(lo, h)| {
                if (hi - lo).rem_euclid(TAU) < h - lo - 1e-9 {
                    0.0
                } else {
                    (lo - hi).rem_euclid(TAU)
                }
            })
            .fold(TAU, f64::min);
        if best.is_none_or(|b| gap > b.1) {
            best = Some((hi + 0.5 * gap, gap));
        }
    }
    best.filter(|b| b.1 > TAU / 20.0)
        .map(|b| (b.0 + PI).rem_euclid(TAU) - PI)
}

impl Builder<'_, '_> {
    /// Rounds the edges of a row's seed where roundings were taken off the
    /// imported body: the fillets, to go into the row's pattern with the
    /// feature that made the edges. A new place in the row then has its
    /// rounding too. None where the row's pattern does not take them.
    pub fn seed_fillets(&mut self, seat: &Seat, feature: &str) -> Result<Vec<String>, String> {
        if self.dress.roundings.is_empty() {
            return Ok(Vec::new());
        }
        let own = format!("{feature}:");
        let mut out = Vec::new();
        for body in self.pieces.clone() {
            let Ok(shape) = self.lab.shape(&body) else {
                continue;
            };
            if !shape.faces.iter().any(|f| f.name.starts_with(&own)) {
                continue;
            }
            // The edges of the seed's own faces where a sharp edge was,
            // by radius, or by a chamfer's two distances: each edge with
            // a chamfer's distances on its two faces.
            #[allow(clippy::type_complexity)]
            let mut sets: Vec<(
                f64,
                Option<[f64; 2]>,
                Vec<(usize, [f64; 2])>,
                Vec<usize>,
            )> = Vec::new();
            for (k, r) in self.dress.roundings.iter().enumerate() {
                // A radius that changes along the edge is put back at the
                // end: which end is which is told by the whole body.
                if r.radius < LINEAR || r.varied.is_some() || r.bead {
                    continue;
                }
                for s in &r.sharp {
                    let all = self.dress.roundings.iter().flat_map(|r| &r.sharp);
                    let hit: Vec<usize> = stands(&shape, s, all)
                        .into_iter()
                        .filter(|&e| {
                            shape.edges[e]
                                .faces
                                .iter()
                                .any(|&f| shape.faces[f].name.starts_with(&own))
                        })
                        .collect();
                    if hit.is_empty() {
                        continue;
                    }
                    let same = |x: &(f64, Option<[f64; 2]>, _, _)| match (x.1, r.bevel) {
                        (Some(a), Some(b)) => even([a[0], b[0]]) && even([a[1], b[1]]),
                        (None, None) => (x.0 - r.radius).abs() < LINEAR,
                        _ => false,
                    };
                    let at = match sets.iter().position(same) {
                        Some(at) => at,
                        None => {
                            sets.push((r.radius, r.bevel, Vec::new(), Vec::new()));
                            sets.len() - 1
                        }
                    };
                    for e in hit {
                        if !sets[at].2.iter().any(|x| x.0 == e) {
                            let first = &shape.faces[shape.edges[e].faces[0]].surface;
                            let d = s.bevel.unwrap_or_default();
                            let d = if alike(first, &s.sides[0]) {
                                d
                            } else {
                                [d[1], d[0]]
                            };
                            sets[at].2.push((e, d));
                        }
                    }
                    if !sets[at].3.contains(&k) {
                        sets[at].3.push(k);
                    }
                }
            }
            for (radius, bevel, edges, from) in sets {
                let mark = self.lab.mark();
                let used = self.names.used.clone();
                let log = self.made.mark();
                let made = (|| -> Result<String, String> {
                    let uid = match bevel {
                        None => {
                            let p = self.length(
                                &format!("{}_Fillet", seat.name),
                                radius,
                                "radius of the rounding at its foot",
                            )?;
                            let ids: Vec<usize> = edges.iter().map(|x| x.0).collect();
                            self.feature(
                                &format!("{} fillet", seat.label),
                                json!({"type": "fillet", "body": body, "edges": references(&shape, &ids), "radius": p}),
                            )?
                        }
                        Some(d) => {
                            let p = self.length(
                                &format!("{}_Chamfer", seat.name),
                                d[0],
                                "distance of the chamfer of its edges",
                            )?;
                            let q = if even(d) {
                                p.clone()
                            } else {
                                self.length(
                                    &format!("{}_Chamfer_D2", seat.name),
                                    d[1],
                                    "the larger distance of the chamfer of its edges",
                                )?
                            };
                            self.feature(
                                &format!("{} chamfer", seat.label),
                                bevel_def(&shape, &body, &edges, [json!(p), json!(q)]),
                            )?
                        }
                    };
                    let after = self.lab.shape(&body)?;
                    let were: Vec<&Rounding> =
                        from.iter().map(|&k| &self.dress.roundings[k]).collect();
                    if let Some(warning) = doubt(self.lab, &uid)? {
                        return Err(warning);
                    }
                    if !restored(&after, &uid, &were, &self.dress.roundings) {
                        return Err(NOT_THERE.to_owned());
                    }
                    // The row's pattern must take it: tried here, where a
                    // failure costs the fillet and not the row.
                    if seat.count > 1 {
                        let mut all = vec![feature.to_owned()];
                        all.extend(out.iter().cloned());
                        all.push(uid.clone());
                        let axis = &seat.frame.axis;
                        // The next place alone first: where the kernel
                        // refuses the fillet in a copy it does so there,
                        // in a fraction of the whole row's time.
                        let step = 360.0 / seat.count as f64;
                        let mut tries = vec![(seat.count, "360 deg".to_owned())];
                        if seat.count > 3 {
                            tries.insert(0, (2, format!("{step} deg")));
                        }
                        for (quantity, angle) in tries {
                            let trial = self.lab.mark();
                            let pattern = self.lab.feature(
                                "",
                                json!({"type": "circular_pattern", "objects": {"type": "features", "features": all},
                                       "quantity": quantity, "angle": angle,
                                       "axis": {"origin": axis.origin, "direction": axis.dir}}),
                            );
                            self.lab.back(trial)?;
                            pattern?;
                        }
                    }
                    Ok(uid)
                })();
                match made {
                    Ok(uid) => out.push(uid),
                    Err(e) => {
                        if std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_some() {
                            eprintln!("{}: no fillet on the seed: {e}", seat.label);
                        }
                        self.lab.back(mark)?;
                        self.names.used = used;
                        self.made.back(log);
                    }
                }
            }
        }
        Ok(out)
    }

    /// The plane of the base's profile: the meridian plane, or one through
    /// the axis at the angle the roundings leave free.
    pub fn base_plane(&mut self, frame: &Frame) -> Result<String, String> {
        // The base's sketch comes next.
        self.dress.share = Share::Give;
        match self.dress.seam {
            None => self.meridian(frame),
            Some(a) => self.feature("profile plane", frame.turned(a).meridian_plane().fixed()),
        }
    }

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
        let dimensioned = self.dimensions(curves, &ids, &points, &zero, origin, labels, None);
        self.dress.share = Share::None;
        let made = dimensioned.and_then(|(k, d)| {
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

    /// The sketch of a profile turned about an axis that lies tilted in
    /// the sketch's plane: the axis a line through `at`, placed from
    /// `zero` by named distances, at a named angle to the level; the
    /// profile's lines along it and square to it, its points at named
    /// distances from it and from the line square to it through `at`.
    /// The sketch and the axis' line in it.
    #[allow(clippy::too_many_arguments)]
    pub fn canted_sketch(
        &mut self,
        name: &str,
        plane: &str,
        profile: &Profile,
        zero: P2,
        at: P2,
        dir: P2,
        labels: &Labels,
    ) -> Result<(String, String), String> {
        let (mut list, ids, points) = entities(profile);
        let n = list.len();
        let p = |k: usize| format!("p{}", n + k);
        let c = |k: usize| format!("c{}", n + k);
        let far = |d: P2| [at[0] + 10.0 * d[0], at[1] + 10.0 * d[1]];
        let square = [-dir[1], dir[0]];
        let line = |id: String, a: String, b: String| json!({"id": id, "type": "line", "start": a, "end": b, "construction": true});
        list.push(json!({"id": p(1), "type": "point", "at": zero, "fixed": true}));
        list.push(
            json!({"id": p(2), "type": "point", "at": [zero[0] + 10.0, zero[1]], "fixed": true}),
        );
        list.push(line(c(3), p(1), p(2)));
        list.push(json!({"id": p(4), "type": "point", "at": at}));
        list.push(json!({"id": p(5), "type": "point", "at": far(dir)}));
        list.push(line(c(6), p(4), p(5)));
        list.push(json!({"id": p(7), "type": "point", "at": far(square)}));
        list.push(line(c(8), p(4), p(7)));
        let plain = json!({"type": "sketch", "plane": plane, "entities": list});
        let mark = self.lab.mark();
        let used = self.names.used.clone();
        let log = self.made.mark();
        // The points as the axis sees them.
        let own: Vec<(String, P2)> = points
            .iter()
            .map(|(id, q)| {
                let v = [q[0] - at[0], q[1] - at[1]];
                let along = v[0] * dir[0] + v[1] * dir[1];
                (id.clone(), [along, v[0] * square[0] + v[1] * square[1]])
            })
            .collect();
        let made = (|| -> Result<String, String> {
            let (axis, cross) = (c(6), c(8));
            let (mut ks, mut ds) = self.dimensions(
                &profile.curves,
                &ids,
                &own,
                "",
                [0.0, 0.0],
                labels,
                Some((&axis, &cross)),
            )?;
            let mut k = 1000;
            let mut id = || {
                k += 1;
                format!("k{k}")
            };
            for (kind, flat, v, label, what) in [
                (
                    "horizontal_distance",
                    "vertical_points",
                    at[0] - zero[0],
                    labels.along,
                    "of its axis along the body's",
                ),
                (
                    "vertical_distance",
                    "horizontal_points",
                    at[1] - zero[1],
                    labels.away,
                    "of its axis from the body's",
                ),
            ] {
                if tidy(v) == 0.0 {
                    ks.push(json!({"id": id(), "type": flat, "a": p(1), "b": p(4)}));
                } else {
                    let v =
                        self.parameter(label, format!("{} mm", (v * 1e9).round() / 1e9), what)?;
                    ds.push(json!({"id": id(), "type": kind, "a": p(1), "b": p(4), "value": v, "signed": true}));
                }
            }
            // To the ninth decimal, as the place of its axis: a hole about
            // the same axis is placed on its own, and where a rounder
            // value leaves the two walls a hair apart, its cut fails.
            let cant = self.parameter(
                &format!("{name}_Cant"),
                format!(
                    "{} deg",
                    (dir[0].clamp(-1.0, 1.0).acos().to_degrees() * 1e9).round() / 1e9
                ),
                "of its axis to the body's",
            )?;
            ds.push(json!({"id": id(), "type": "angle", "a": c(3), "b": axis, "value": cant}));
            ks.push(json!({"id": id(), "type": "perpendicular", "a": cross, "b": axis}));
            for end in [p(5), p(7)] {
                ds.push(
                    json!({"id": id(), "type": "distance", "a": p(4), "b": end, "value": "10 mm"}),
                );
            }
            let mut def = plain.clone();
            def["constraints"] = json!(ks);
            def["dimensions"] = json!(ds);
            self.feature(&format!("{name} sketch"), def)
        })();
        let uid = match made {
            Ok(uid) => uid,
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
                self.feature(&format!("{name} sketch"), plain)?
            }
        };
        Ok((uid, c(6)))
    }

    /// A length's parameter: the base's of that value where the sketch
    /// takes them, else a new one.
    pub(super) fn shared_length(
        &mut self,
        way: usize,
        v: f64,
        name: &str,
        what: &str,
    ) -> Result<String, String> {
        self.shared(way, v, name, what)
    }

    fn shared(&mut self, way: usize, v: f64, name: &str, what: &str) -> Result<String, String> {
        if self.dress.share == Share::Take
            && let Some((_, _, p)) = self
                .dress
                .known
                .iter()
                .find(|(w, u, _)| *w == way && *u == tidy(v))
        {
            return Ok(p.clone());
        }
        let p = self.length(name, v, what)?;
        if self.dress.share == Share::Give {
            self.dress.known.push((way, tidy(v), p.clone()));
        }
        Ok(p)
    }

    #[allow(clippy::type_complexity, clippy::too_many_arguments)]
    pub fn dimensions(
        &mut self,
        curves: &[Segment],
        ids: &[(String, String, String)],
        points: &[(String, P2)],
        zero: &str,
        origin: P2,
        labels: &Labels,
        tilt: Option<(&str, &str)>,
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
                    constraints.push(match tilt {
                        None => json!({"id": id(), "type": kind, "line": cid}),
                        Some((line, _)) => {
                            let kind = if axis == 0 {
                                "perpendicular"
                            } else {
                                "parallel"
                            };
                            json!({"id": id(), "type": kind, "a": cid, "b": line})
                        }
                    });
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
            // Small steps that repeat from one place to the next are one
            // value: the width of equal grooves, the thickness of a sheet,
            // the pieces of a row of teeth. Not where the sketch takes the
            // base's values, which are places.
            let places: Vec<f64> = firsts.iter().map(|&i| points[i].1[axis]).collect();
            let steps = if tilt.is_none() && self.dress.share != Share::Take {
                repeated_steps(&places)
            } else {
                vec![None; places.len()]
            };
            let mut widths: Vec<(f64, String)> = Vec::new();
            let mut stepped = false;
            for (j, &i) in firsts.iter().enumerate() {
                let v = tidy(points[i].1[axis] - origin[axis]);
                // About a tilted axis: from its line, and from the line
                // square to it.
                if let Some((line, cross)) = tilt {
                    let from = if axis == 0 { cross } else { line };
                    if v == 0.0 {
                        constraints.push(json!({"id": id(), "type": "coincident",
                                                "point": points[i].0, "entity": from}));
                        continue;
                    }
                    let what = if axis == 0 {
                        "position along its axis"
                    } else {
                        "distance from its axis"
                    };
                    let p = match last {
                        Some((u, p)) if u == v => p,
                        _ => self.length(&format!("{name}1"), v.abs(), what)?,
                    };
                    last = Some((v, p.clone()));
                    dimensions.push(json!({"id": id(), "type": "point_line_distance",
                                           "point": points[i].0, "line": from, "value": p}));
                    continue;
                }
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
                if let Some(step) = steps[j] {
                    let p = match widths.iter().find(|w| w.0 == step) {
                        Some(w) => w.1.clone(),
                        None => {
                            let stem = name.trim_end_matches(['X', 'R']);
                            let (letter, what) = if axis == 0 {
                                ("W", "a width that repeats along the axis")
                            } else {
                                ("T", "a thickness that repeats")
                            };
                            let p = self.length(&format!("{stem}{letter}1"), step, what)?;
                            widths.push((step, p.clone()));
                            p
                        }
                    };
                    dimensions.push(
                        json!({"id": id(), "type": kind, "a": points[firsts[j - 1]].0,
                                           "b": points[i].0, "value": p, "signed": true}),
                    );
                    last = None;
                    stepped = true;
                    continue;
                }
                // At the place of one a step led to: held there with it.
                if stepped && j > 0 && tidy(places[j] - places[j - 1]) == 0.0 {
                    let kind = if axis == 0 {
                        "vertical_points"
                    } else {
                        "horizontal_points"
                    };
                    constraints.push(json!({"id": id(), "type": kind,
                                            "a": points[firsts[j - 1]].0, "b": points[i].0}));
                    continue;
                }
                stepped = false;
                let what = if axis == 0 {
                    "position along the axis"
                } else {
                    "distance from the axis"
                };
                let p = match last {
                    Some((u, p)) if u == v => p,
                    _ => self.shared(axis, v, &format!("{name}1"), what)?,
                };
                last = Some((v, p.clone()));
                dimensions.push(
                    json!({"id": id(), "type": kind, "a": zero, "b": points[i].0,
                                       "value": p, "signed": true}),
                );
            }
        }
        // Arcs of one radius are rounded with one value.
        let mut radii: Vec<(f64, String)> = Vec::new();
        for (cid, center, radius, i, j) in arcs {
            let chord = dist(points[i].1, points[j].1);
            let whole = i == j;
            if !whole && (chord - 2.0 * radius).abs() <= 1e-3 * radius {
                // A half circle: its ends give the radius, but the centre
                // is free along the line square to them unless it is held
                // between them. Its point is the one made just before the
                // arc (`profile::entities`).
                let centre = cid[1..]
                    .parse::<usize>()
                    .ok()
                    .map(|n| format!("p{}", n.saturating_sub(1)))
                    .filter(|c| {
                        points
                            .iter()
                            .any(|(p, q)| p == c && dist(*q, center) < MERGE)
                    });
                if let (Some(centre), None) = (centre, tilt) {
                    let (p, q) = (points[i].1, points[j].1);
                    for (axis, kind) in [(0, "vertical_points"), (1, "horizontal_points")] {
                        if tidy(p[axis]) == tidy(q[axis]) {
                            constraints.push(json!({"id": id(), "type": kind,
                                                    "a": points[i].0, "b": centre}));
                        }
                    }
                }
                continue;
            }
            let p = match radii.iter().find(|r| r.0 == tidy(radius)) {
                Some(r) => r.1.clone(),
                None => {
                    let what = if whole {
                        "radius"
                    } else {
                        "radius of a rounding"
                    };
                    let p = self.shared(2, radius, &format!("{}1", labels.radius), what)?;
                    radii.push((tidy(radius), p.clone()));
                    p
                }
            };
            dimensions.push(json!({"id": id(), "type": "radius", "curve": cid, "value": p}));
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
                // Between two parallel walls it is their full round: its
                // radius is half their distance, and what is left to say
                // is where along them it lies.
                let between = touched.len() == 2
                    && touched.iter().all(|&j| curves[j].curve == Curve::Line)
                    && {
                        let (d, e) = (direction(touched[0]), direction(touched[1]));
                        (d[0] * e[1] - d[1] * e[0]).abs() < 2.0 * ANGULAR
                    };
                if between {
                    if dist(center, origin) < LINEAR {
                        ks.push(
                            json!({"id": id(), "type": "coincident", "point": cp, "entity": zero}),
                        );
                    } else {
                        let v = value(
                            self,
                            format!("{name}_End_R"),
                            dist(center, origin),
                            false,
                            "of the round end's centre from the axis",
                        )?;
                        ds.push(
                            json!({"id": id(), "type": "distance", "a": zero, "b": cp, "value": v}),
                        );
                    }
                    continue;
                }
                let v = value(self, format!("{name}_R"), radius, false, "radius")?;
                ds.push(json!({"id": id(), "type": "radius", "curve": ids[i].0, "value": v}));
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn equal_small_steps_are_one_value() {
        // Two grooves 3 wide at 8 and 19 of a sleeve 30 long: the widths
        // repeat, the lands between are as large as places.
        let steps = repeated_steps(&[8.0, 11.0, 19.0, 22.0, 30.0]);
        assert_eq!(steps, vec![None, Some(3.0), None, Some(3.0), None]);
        // A sheet 0.8 thick at two radii.
        let steps = repeated_steps(&[60.0, 60.8, 66.0, 66.8]);
        assert_eq!(steps, vec![None, Some(0.8), None, Some(0.8)]);
        // Three places at equal steps are places.
        assert_eq!(repeated_steps(&[20.0, 40.0, 60.0]), vec![None; 3]);
        assert_eq!(repeated_steps(&[1.0, 2.0]), vec![None; 2]);
    }

    #[test]
    fn the_seam_goes_where_no_rounding_is() {
        // Nothing at 0: the seam stays.
        assert_eq!(free_angle(&[(1.0, 1.2), (3.0, 3.3)]), None);
        assert_eq!(free_angle(&[]), None);
        // A boss' foot over 0: the middle of what is free.
        let a = free_angle(&[(-0.1, 0.1)]).unwrap();
        assert!((a.abs() - PI).abs() < 1e-9);
        // Feet at 0 and at half a turn: a quarter turn.
        let a = free_angle(&[(-0.1, 0.1), (PI - 0.1, PI + 0.1)]).unwrap();
        assert!((a.abs() - FRAC_PI_2).abs() < 1e-9);
        // All round: nowhere.
        assert_eq!(free_angle(&[(0.0, TAU)]), None);
    }
}
