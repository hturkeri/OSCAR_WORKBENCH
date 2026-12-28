// SPDX-License-Identifier: MIT
//! The whole design: which axis each body turns about, what each is called,
//! equal bodies made once, the check against the imported ones and what
//! happens to the material no feature was found for.

mod ahead;
mod dressup;
mod loose;
mod names;
mod report;

use std::time::Instant;

use serde_json::json;

use crate::arrangement::dist;
use crate::build::{Builder, Made, Names, runs};
use crate::geom::{Axis, LINEAR, Shape, norm, sub};
use crate::lab::{BodyInfo, CANCELLED, Cad, Lab, Progress};
use crate::plan::{self, Plan};
use crate::turned::{self, Frame};

use dressup::fillets;
use loose::loose;
use names::{body_label, row_labels};

pub use ahead::{Planned, plan_ahead};
pub use dressup::set_fillet_seconds;

/// The seconds the fillets of a body may take ([`set_fillet_seconds`]).
pub fn fillet_seconds() -> u64 {
    dressup::budget().as_secs()
}
pub use report::{BodyReport, Dressup, Fallback, Feature, GroupRow, GroupRows, Report};

#[derive(Debug, Clone, Default)]
pub struct Options {
    /// Leave the imported bodies in the design.
    pub keep_reference: bool,
    /// Only these bodies; all solids of the design when empty.
    pub bodies: Vec<String>,
    /// Seconds the whole conversion may take, 0: as long as it needs.
    /// Each body gets its share of what is left, by its faces; when that
    /// is over the body is ended with what was recognised (the rest as
    /// plain solids) or stays as imported, and the report says so.
    pub seconds: f64,
    /// Seconds one body may take at most, 0: its share of `seconds`.
    pub body_seconds: f64,
    /// Told where the conversion is; may stop it.
    pub progress: Option<Progress>,
    /// The name of the file the bodies were imported from, without its
    /// folder and ending: a file of one body that has no name of its own
    /// names it (`names::body_label`).
    pub file: Option<String>,
}

/// Material in only one of two bodies. Bodies whose volumes, areas and
/// centres agree are one body: no boolean of all their faces on one
/// another, which is slow and can fail.
pub fn unlike(lab: &mut Lab, a: &str, b: &str, known: bool) -> Result<f64, String> {
    unlike_sides(lab, a, b, known).map(|(off, _)| off)
}

/// [`unlike`], and where a boolean of the two told it, the material only
/// the first has and that only the second has.
pub fn unlike_sides(
    lab: &mut Lab,
    a: &str,
    b: &str,
    known: bool,
) -> Result<(f64, Option<[f64; 2]>), String> {
    unlike_whole(lab, a, b, known, true)
}

/// [`unlike_sides`]. `plain`: the plain common volume of the two is
/// asked before the booleans of the document ([`Lab::alike`]).
fn unlike_whole(
    lab: &mut Lab,
    a: &str,
    b: &str,
    known: bool,
    plain: bool,
) -> Result<(f64, Option<[f64; 2]>), String> {
    let near = if known { 1e-4 } else { 1e-5 };
    let list = lab.bodies()?;
    if let (Some(p), Some(q)) = (
        list.iter().find(|x| x.uid == a),
        list.iter().find(|x| x.uid == b),
    ) {
        let size = q.volume.cbrt();
        if (p.volume - q.volume).abs() < near * q.volume
            && (p.area - q.area).abs() < near * q.area
            && norm(sub(p.center, q.center)) < near * size
        {
            return Ok(((p.volume - q.volume).abs(), None));
        }
    }
    let (v, w) = (lab.volume(a)?, lab.volume(b)?);
    Ok(match lab.alike(a, b, plain) {
        Ok(o) => ((v + w - 2.0 * o).abs(), Some([v - o, w - o])),
        // Where no boolean of the two works, what is left to tell them
        // apart: the largest of the differences in volume, in area and in
        // where the centre is, each as a share. Equal volumes alone tell
        // nothing: a rounding left sharp here and a sliver missing there
        // cancel.
        Err(_) => {
            let list = lab.bodies()?;
            let share = match (
                list.iter().find(|x| x.uid == a),
                list.iter().find(|x| x.uid == b),
            ) {
                (Some(p), Some(q)) => ((p.volume - q.volume).abs() / q.volume)
                    .max((p.area - q.area).abs() / q.area)
                    .max(norm(sub(p.center, q.center)) / q.volume.cbrt()),
                _ => (v - w).abs() / w,
            };
            (share * w, None)
        }
    })
}

/// Equal bodies: their indices and their angles from the first.
type Group = Vec<(usize, f64)>;

pub fn trace(text: &str) {
    if std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_some() {
        eprintln!("{text}");
    }
}

pub fn convert(cad: &mut dyn Cad, options: &Options) -> Result<Report, String> {
    convert_planned(cad, options, Vec::new())
}

/// The conversion with the plans of some bodies made ahead in other
/// documents of the same design ([`plan_ahead`]): `planned[k]` is that
/// of the k-th body, equal bodies counted once.
pub fn convert_planned(
    cad: &mut dyn Cad,
    options: &Options,
    mut planned: Vec<Option<Planned>>,
) -> Result<Report, String> {
    let started = Instant::now();
    let mut lab = Lab::new(cad);
    lab.watch(options.seconds, options.progress.clone());
    let mut report = Report {
        version: report::VERSION,
        budget: options.seconds.max(0.0),
        jobs: 1,
        ..Report::default()
    };
    let start = lab.mark();
    let solids: Vec<BodyInfo> = lab.bodies()?.into_iter().filter(|b| b.solid).collect();
    if solids.len() == 1 {
        lab.file = options.file.as_deref().and_then(names::given_name);
    }
    let all: Vec<BodyInfo> = solids
        .into_iter()
        .filter(|b| options.bodies.is_empty() || options.bodies.contains(&b.uid))
        .collect();
    if all.is_empty() {
        return Err("the design has no solid bodies to convert".to_owned());
    }
    let shapes = lab.phase("read", |lab| {
        all.iter()
            .map(|b| lab.shape(&b.uid))
            .collect::<Result<Vec<Shape>, String>>()
    })?;
    report.phases = lab.take_phases();
    // The features that stay go before the bodies they are read from.
    let uids: Vec<String> = all.iter().map(|b| b.uid.clone()).collect();
    lab.ahead_of(&uids)?;
    let engine = engine_axis(&shapes);
    let engine = engine.map(|e| arranged_axis(&all, &shapes, &e).unwrap_or(e));
    let mut names = Names::new(&mut lab);
    let groups = match &engine {
        Some(axis) => equal_bodies(&all, &shapes, axis),
        None => (0..all.len()).map(|i| vec![(i, 0.0)]).collect(),
    };
    let mut labels: Vec<String> = Vec::new();
    let mut converted = Vec::new();
    // A body's share of the time left: by its faces among those to come.
    let weight = |g: &Group| 50.0 + shapes[g[0].0].faces.len() as f64;
    let mut waiting: f64 = groups.iter().map(weight).sum();
    // Each with the number it had when plans were made ahead; bodies whose
    // copies could not be made come back alone, without one.
    let mut groups: std::collections::VecDeque<(Option<usize>, Group)> = groups
        .into_iter()
        .enumerate()
        .map(|(k, g)| (Some(k), g))
        .collect();
    let mut number = 0;
    while let Some((k, group)) = groups.pop_front() {
        let group = &group;
        number += 1;
        let total = number + groups.len();
        let info = &all[group[0].0];
        let mark = lab.mark();
        let body_started = Instant::now();
        let share = weight(group) / waiting;
        waiting -= weight(group);
        let seconds = match lab.run_left() {
            Some(left) if options.body_seconds > 0.0 => (left * share).min(options.body_seconds),
            Some(left) => left * share,
            None => options.body_seconds,
        };
        let late = lab.run_over();
        lab.body(&info.name, number, total, seconds.max(0.0));
        if lab.cancelled() {
            lab.back(start)?;
            return Err(CANCELLED.to_owned());
        }
        let mut r = BodyReport {
            source: info.uid.clone(),
            source_name: info.name.clone(),
            copies: group.len(),
            volume: info.volume,
            area: info.area,
            base: "none",
            ..BodyReport::default()
        };
        let ahead = k.and_then(|k| planned.get_mut(k)).and_then(Option::take);
        let (ahead, ahead_seconds, ahead_phases) = match ahead {
            Some(p) => (Some(p.plan), p.seconds, p.phases),
            None => (None, 0.0, Vec::new()),
        };
        let made = if late {
            Err(format!("not tried: {}", lab.time_message()))
        } else {
            body(
                &mut lab,
                &mut names,
                &mut labels,
                info,
                &shapes[group[0].0],
                engine.as_ref(),
                &mut r,
                ahead,
            )
        };
        r.budget = seconds.max(0.0);
        r.out_of_time = late || lab.out_of_time();
        match made {
            Ok(body) => {
                r.body = body;
                // How many edges took their rounding again, by size: told
                // last, the notes before these are read by the check.
                let sums = r.dressup_notes();
                r.notes.extend(sums);
                if group.len() > 1
                    && let Some(axis) = &engine
                    && let Err(e) = lab.built(|lab| copies(lab, &r, group, &all, axis))
                {
                    r.notes.push(format!("the copies were not made: {e}"));
                    // The others are converted one by one.
                    r.copies = 1;
                    converted.push(info.uid.clone());
                    for g in group[1..].iter().rev() {
                        let alone = vec![(g.0, 0.0)];
                        waiting += weight(&alone);
                        groups.push_front((None, alone));
                    }
                } else if r.difference > 1e-4 {
                    // Nothing of the file is lost.
                    r.notes
                        .push("the imported body stays beside it, for what is missing".to_owned());
                } else {
                    converted.extend(group.iter().map(|g| all[g.0].uid.clone()));
                }
            }
            Err(e) => {
                lab.back(mark)?;
                if lab.cancelled() {
                    lab.back(start)?;
                    return Err(CANCELLED.to_owned());
                }
                r.result = "plain".to_owned();
                r.name = info.name.clone();
                r.body = info.uid.clone();
                // What went wrong may be only that commands were given up.
                let time = lab.time_message();
                r.reason = if r.out_of_time && !late && !e.contains(&time) {
                    format!("{e} ({time})")
                } else {
                    e
                };
                r.features.clear();
                r.loose.clear();
                r.dressups.clear();
                r.groups.clear();
                r.fallbacks.clear();
                r.base = "none";
                lab.take_shortfalls();
            }
        }
        for (what, to, why) in lab.take_shortfalls() {
            r.fallbacks.push(Fallback { what, to, why });
        }
        let lost: f64 = r.loose.iter().map(|l| l.volume).sum();
        r.parametric_share = if r.result == "plain" || info.volume <= 0.0 {
            0.0
        } else {
            (1.0 - lost / info.volume).max(0.0)
        };
        r.seconds = ahead_seconds + body_started.elapsed().as_secs_f64();
        r.phases = ahead_phases;
        r.phases.extend(lab.take_phases());
        if std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_some() {
            trace(&format!("{}: {:.2} s", info.name, r.seconds));
            for p in &r.phases {
                trace(&format!(
                    "  {:16} {:8.2} s, {:6} calls, {:8.2} s in them",
                    p.name, p.seconds, p.calls, p.cad_seconds
                ));
            }
        }
        report.bodies.push(r);
    }
    lab.bodies_done();
    report.imported = if options.keep_reference || converted.is_empty() {
        "kept"
    } else {
        // What the bodies' features took to make, they take again where
        // they come after the imported bodies in the timeline.
        let again: f64 = if lab.late() == Some(0) {
            0.0
        } else {
            report
                .bodies
                .iter()
                .filter(|r| r.result != "plain")
                .flat_map(|r| &r.phases)
                .filter(|p| ["build", "loose", "fillets"].contains(&p.name.as_str()))
                .map(|p| p.seconds)
                .sum()
        };
        lab.phase("retire", |lab| retire(lab, &converted, again))?
    };
    // Only now: the imported bodies had the names.
    for r in report.bodies.iter().filter(|r| r.result != "plain") {
        for name in [r.name.clone(), format!("{}_Features", r.name)] {
            let mark = lab.mark();
            if lab
                .run(json!({"cmd": "rename_body", "uid": r.body, "name": name}))
                .is_ok()
            {
                break;
            }
            lab.back(mark)?;
        }
    }
    let list = lab.cad.query(&json!({"query": "parameters"}))?;
    let list = list
        .as_array()
        .or_else(|| list["parameters"].as_array())
        .cloned()
        .unwrap_or_default();
    report.parameters = list.iter().filter(|p| p["kind"] == "user").count();
    report.phases.extend(lab.take_phases());
    report.seconds = started.elapsed().as_secs_f64();
    Ok(report)
}

/// Takes the converted bodies out: their base feature when nothing else of
/// it stays, else the bodies one by one. Deleting the feature computes all
/// that follows it again, about `again` seconds: when the conversion has
/// not that much time left (or the delete is given up) the bodies are
/// removed at the end of the timeline instead, which computes nothing
/// again but keeps the file's data in the design. Tells which:
/// `"deleted"` or `"removed"`.
pub fn retire(lab: &mut Lab, converted: &[String], again: f64) -> Result<&'static str, String> {
    let mut features: Vec<&str> = converted
        .iter()
        .filter_map(|b| b.split('.').next())
        .collect();
    features.sort_unstable();
    features.dedup();
    let left = lab.uids()?;
    let mut remove: Vec<&String> = Vec::new();
    for f in features {
        let own = |b: &str| b.split('.').next() == Some(f);
        let stays = left.iter().any(|b| own(b) && !converted.contains(b));
        let short = lab.run_over() || lab.time_left().is_some_and(|left| left < again);
        if stays || short || lab.run(json!({"cmd": "delete_feature", "uid": f})).is_err() {
            remove.extend(converted.iter().filter(|b| own(b)));
        }
    }
    if remove.is_empty() {
        return Ok("deleted");
    }
    lab.feature(
        "Imported bodies out",
        json!({"type": "remove_body", "bodies": remove}),
    )?;
    Ok("removed")
}

/// The axis most of the turned area of all bodies is about.
pub fn engine_axis(shapes: &[Shape]) -> Option<Axis> {
    let mut list: Vec<(Axis, f64)> = Vec::new();
    for s in shapes {
        for (axis, area) in turned::axes(s) {
            match list
                .iter_mut()
                .find(|(a, _)| a.same_line(axis.origin, axis.dir))
            {
                Some(x) => x.1 += area,
                None => list.push((axis, area)),
            }
        }
    }
    list.into_iter()
        .max_by(|a, b| a.1.total_cmp(&b.1))
        .map(|(a, _)| Axis::new(a.origin, turned::positive(a.dir)))
}

/// Bodies that are one another turned about the axis: indices and angles
/// from the first.
pub fn equal_bodies(all: &[BodyInfo], shapes: &[Shape], axis: &Axis) -> Vec<Vec<(usize, f64)>> {
    let frame = Frame::new(*axis);
    let mut groups: Vec<Vec<(usize, f64)>> = Vec::new();
    for (i, b) in all.iter().enumerate() {
        let place = axis.sr(b.center);
        let same = groups.iter_mut().find(|g| {
            let o = &all[g[0].0];
            place[1] > 10.0 * LINEAR
                && (o.volume - b.volume).abs() < 1e-5 * o.volume
                && (o.area - b.area).abs() < 1e-5 * o.area
                && shapes[i].faces.len() == shapes[g[0].0].faces.len()
                && dist(place, axis.sr(o.center)) < 2.0 * LINEAR
        });
        let angle = frame.angle(b.center);
        match same {
            Some(g) => {
                let first = frame.angle(all[g[0].0].center);
                g.push((i, angle - first));
            }
            None => groups.push(vec![(i, 0.0)]),
        }
    }
    groups
}

/// The copies of a converted body at the places of the bodies equal to
/// it: one pattern round the axis for each run of equal pitch, the seed of
/// a run that does not start at the body a copy of it turned there. Each
/// copy is measured against the imported body at its place.
pub fn copies(
    lab: &mut Lab,
    r: &BodyReport,
    group: &[(usize, f64)],
    all: &[BodyInfo],
    axis: &Axis,
) -> Result<(), String> {
    let mark = lab.mark();
    let angles: Vec<f64> = group.iter().map(|g| g.1).collect();
    let line = json!({"origin": axis.origin, "direction": axis.dir});
    let result = (|| {
        let runs = runs(&angles);
        let mut made: Vec<String> = Vec::new();
        for (k, (first, n)) in runs.iter().enumerate() {
            let tag = if runs.len() == 1 {
                String::new()
            } else {
                format!("{}", k + 1)
            };
            let seed = if crate::plan::rows::near(*first, 0.0) {
                r.body.clone()
            } else {
                let a = format!("{}_Angle{tag}", r.name);
                lab.run(json!({"cmd": "add_parameter", "name": a,
                    "expression": format!("{} deg", plan::tidy(first.rem_euclid(std::f64::consts::TAU).to_degrees())),
                    "group": r.name, "comment": "where a run of the bodies starts"}))?;
                let uid = lab.feature(
                    &format!("{} place{tag}", r.name),
                    json!({"type": "circular_pattern", "objects": {"type": "bodies", "bodies": [r.body]},
                           "axis": line, "quantity": 2, "angle": a}),
                )?;
                let copy = lab.made(&uid)?;
                let one = copy.first().cloned().ok_or("no copy was made")?;
                made.push(one.clone());
                one
            };
            if *n > 1 {
                let count = format!("{}_Count{tag}", r.name);
                lab.run(
                    json!({"cmd": "add_parameter", "name": count, "expression": format!("{n}"),
                           "group": r.name, "comment": "bodies round the axis"}),
                )?;
                let uid = lab.feature(
                    &format!("{} row{tag}", r.name),
                    json!({"type": "circular_pattern", "objects": {"type": "bodies", "bodies": [seed]},
                           "axis": line, "quantity": count, "angle": "360 deg"}),
                )?;
                made.extend(lab.made(&uid)?);
            }
        }
        // Equal in volume, area and place is not yet the body turned:
        // each copy lies in the imported one.
        let list = lab.bodies()?;
        let mut left: Vec<&BodyInfo> = group[1..].iter().map(|g| &all[g.0]).collect();
        for m in &made {
            let Some(copy) = list.iter().find(|b| &b.uid == m) else {
                return Err("a copy has no body".to_owned());
            };
            let size = copy.volume.cbrt();
            let at = left
                .iter()
                .position(|b| norm(sub(b.center, copy.center)) < 1e-4 * size)
                .ok_or("a copy is at no imported body's place")?;
            let shared = lab.overlap(m, &left[at].uid)?;
            if (shared - copy.volume).abs() > 1e-4 * copy.volume {
                return Err("a copy is not the imported body at its place".to_owned());
            }
            left.remove(at);
        }
        if !left.is_empty() {
            return Err("not every equal body has a copy".to_owned());
        }
        Ok(())
    })();
    if result.is_err() {
        lab.back(mark)?;
    }
    result
}

/// The line the bodies are arranged about, where that is no body's own
/// axis (bolts round an engine that is not in the file): along what their
/// own axes share, through the middle of their places. Taken when more
/// bodies are one another turned about it than about `axis`.
pub fn arranged_axis(all: &[BodyInfo], shapes: &[Shape], axis: &Axis) -> Option<Axis> {
    if all.len() < 3 {
        return None;
    }
    let dir = axis.dir;
    let parallel = shapes
        .iter()
        .all(|s| turned::axes(s).first().is_none_or(|(a, _)| a.parallel(dir)));
    if !parallel {
        return None;
    }
    let n = all.len() as f64;
    let middle = all.iter().fold([0.0; 3], |m, b| {
        crate::geom::add(m, crate::geom::mul(b.center, 1.0 / n))
    });
    let other = Axis::new(middle, dir);
    if other.same_line(axis.origin, axis.dir) {
        return None;
    }
    let groups = |a: &Axis| equal_bodies(all, shapes, a).len();
    (groups(&other) < groups(axis)).then_some(other)
}

/// What a body is made of: the best plan over its bases. The axes its
/// faces turn about first, the engine's before the body's own; then, where
/// none of them explains it, the directions most of its area runs along,
/// as a profile pushed along one.
pub fn best_plan(
    lab: &mut Lab,
    info: &BodyInfo,
    shape: &Shape,
    engine: Option<&Axis>,
) -> Result<Plan, String> {
    let mut axes: Vec<Axis> = Vec::new();
    let mut own = turned::axes(shape);
    own.truncate(3);
    // The engine's axis first where the body turns about it.
    if let Some(e) = engine
        && own.iter().any(|(a, _)| a.same_line(e.origin, e.dir))
    {
        axes.push(*e);
    }
    for (a, _) in &own {
        if !axes.iter().any(|b| b.same_line(a.origin, a.dir)) {
            axes.push(Axis::new(a.origin, turned::positive(a.dir)));
        }
    }
    let mut best: Option<Plan> = None;
    let mut reason =
        "no face is turned about an axis and no walls run along a direction".to_owned();
    let all: f64 = shape.faces.iter().map(|f| f.area).sum();
    // By measured area: a body little of which turns about an axis and
    // most of which runs along a direction is tried as a pushed profile
    // first, and that is all where it explains the body.
    let directions = plan::base::directions(shape);
    let most = directions.first().map_or(0.0, |d| d.1);
    let pushed_first = own.first().is_none_or(|(_, area)| *area < 0.5 * all) && most >= 0.5;
    let mut good =
        pushed_first && pushed(lab, info, shape, &directions, &own, &mut best, &mut reason);
    if !good {
        for axis in axes {
            match lab.phase("plan", |lab| plan::plan(lab, &info.uid, axis, false)) {
                Ok(p) => {
                    trace(&format!(
                        "{}: axis {:?} {:?}: {} areas, {} rows, {} left of {} mm3",
                        info.name,
                        axis.origin,
                        axis.dir,
                        p.base.areas(),
                        p.rows.len(),
                        p.unrecognised(),
                        p.volume
                    ));
                    good = p.unrecognised() < 0.05 * p.volume;
                    if best.as_ref().is_none_or(|b| p.better(b)) {
                        best = Some(p);
                    }
                    if good || lab.out_of_time() {
                        break;
                    }
                }
                Err(e) => {
                    if best.is_none() {
                        reason = e;
                    }
                    if lab.out_of_time() {
                        break;
                    }
                }
            }
        }
    }
    if !good && !pushed_first {
        pushed(lab, info, shape, &directions, &own, &mut best, &mut reason);
    }
    let plan = best.ok_or(reason)?;
    if plan.unrecognised() > 0.5 * plan.volume {
        return Err("most of its material is no turned or pushed body, hole or vane".to_owned());
    }
    Ok(plan)
}

/// The plans of a body as a profile pushed along a direction: every
/// direction as much of its area runs along as along the first, but none
/// along an axis half of the body turns about (that is the turned base
/// again). The best goes into `best`; whether one explains all of the body.
#[allow(clippy::too_many_arguments)]
fn pushed(
    lab: &mut Lab,
    info: &BodyInfo,
    shape: &Shape,
    directions: &[(crate::geom::Vec3, f64)],
    turned: &[(Axis, f64)],
    best: &mut Option<Plan>,
    reason: &mut String,
) -> bool {
    let all: f64 = shape.faces.iter().map(|f| f.area).sum();
    let most = directions.first().map_or(0.0, |d| d.1);
    let mut any = false;
    for &(d, share) in directions.iter().take(3) {
        if share < 0.5
            || share < most - 0.1
            || turned
                .iter()
                .any(|(a, area)| *area > 0.5 * all && a.parallel(d))
        {
            continue;
        }
        // First with its roundings on, as arcs of the outline; then, where
        // that leaves some of the body, with them off.
        for on in [true, false] {
            // A plan that explains the whole body is there: one along
            // another direction is only taken if it does so with less
            // ([`Plan::better`]), so its reading ends once it leaves
            // more or its tools cost as much.
            let whole = best
                .as_ref()
                .filter(|b| b.unrecognised() < 1e-4 * b.volume)
                .map(|b| (b.unrecognised() + 1e-3 * b.volume, b.cost()));
            let read = |lab: &mut Lab| match whole {
                Some((left, cost)) => {
                    lab.only_cheaper(left, cost, |lab| plan::plan_along(lab, &info.uid, d, on))
                }
                None => plan::plan_along(lab, &info.uid, d, on),
            };
            match lab.phase("plan", read) {
                Ok(p) => {
                    trace(&format!(
                        "{}: along {d:?} ({share:.2} of its area): {} areas, {} rows, {} left of {} mm3",
                        info.name,
                        p.base.areas(),
                        p.rows.len(),
                        p.unrecognised(),
                        p.volume
                    ));
                    let good = p.unrecognised() < 1e-4 * p.volume;
                    any |= good;
                    if best.as_ref().is_none_or(|b| p.better(b)) {
                        *best = Some(p);
                    }
                    if good {
                        break;
                    }
                }
                Err(e) => {
                    trace(&format!(
                        "{}: along {d:?} ({share:.2} of its area): {e}",
                        info.name
                    ));
                    if best.is_none() && e != plan::AS_KEPT {
                        *reason = e;
                    }
                }
            }
        }
    }
    any
}

/// One body: its plan, its features, the check. Turned base, pushed
/// base, then a tube along a path: where no plan explains the body, a
/// pipe that measures as the body is taken (a bracket is no chain of
/// cylinders and bends, so it is no tube; a bent tube is not left as a
/// poor pushed base).
///
/// A body is read once. (Reading it again with its roundings left on,
/// for the tools to hold them in their profiles, made no body of the
/// corpus parametric once the fillets stand where the roundings were,
/// and planned every such body twice.)
#[allow(clippy::too_many_arguments)]
pub fn body(
    lab: &mut Lab,
    names: &mut Names,
    labels: &mut Vec<String>,
    info: &BodyInfo,
    shape: &Shape,
    engine: Option<&Axis>,
    r: &mut BodyReport,
    // The plan made ahead ([`plan_ahead`]), or why there is none.
    ahead: Option<Result<Plan, String>>,
) -> Result<String, String> {
    let first = match ahead {
        Some(plan) => plan,
        None => best_plan(lab, info, shape, engine),
    };
    // From here on the features stay.
    lab.built(|lab| {
        if first
            .as_ref()
            .map_or(true, |p| p.unrecognised() > 1e-4 * p.volume)
            && !lab.out_of_time()
        {
            let label = names::given_name(&info.name)
                .or_else(|| lab.file.clone())
                .unwrap_or_else(|| "Tube".to_owned());
            if let Some(uid) = crate::tools::tube::body(lab, names, labels, &label, info, shape, r)
            {
                return Ok(uid);
            }
        }
        one(lab, names, labels, info, &first?, engine, r)
    })
}

/// One body: the features of its plan, the check.
pub fn one(
    lab: &mut Lab,
    names: &mut Names,
    labels: &mut Vec<String>,
    info: &BodyInfo,
    plan: &Plan,
    engine: Option<&Axis>,
    r: &mut BodyReport,
) -> Result<String, String> {
    let label = body_label(info, plan, engine, labels, lab.file.as_deref());
    labels.push(label.clone());
    r.name = label.clone();
    let rows = row_labels(plan);
    r.base = plan.base.kind();
    for adds in [true, false] {
        let rest: Vec<&plan::Rest> = plan.rest.iter().filter(|x| x.adds == adds).collect();
        if !rest.is_empty() {
            r.fallbacks.push(Fallback {
                what: format!(
                    "{} {} lumps, {:.4} mm3",
                    rest.len(),
                    if adds { "added" } else { "removed" },
                    rest.iter().map(|x| x.volume).sum::<f64>()
                ),
                to: "plain solid",
                why: "no tool makes them".to_owned(),
            });
        }
    }
    let built = lab.phase("build", |lab| {
        Builder::new(lab, names, label.clone()).body(plan, &rows)
    })?;
    let mut pieces = built.pieces;
    for f in &built.failed {
        let (what, why) = f.split_once(": ").unwrap_or((f.as_str(), ""));
        r.fallbacks.push(Fallback {
            what: format!("{label}_{what}"),
            to: "left out",
            why: why.to_owned(),
        });
    }
    r.notes.extend(built.failed);
    let undimensioned = |made: &Made, out: &mut Vec<Fallback>| {
        for (sketch, why) in &made.undimensioned {
            out.push(Fallback {
                what: sketch.clone(),
                to: "undimensioned",
                why: why.clone(),
            });
        }
    };
    undimensioned(&built.base, &mut r.fallbacks);
    // Counted motifs of the base's outline: teeth, ribs, grooves.
    for c in built.counted {
        r.features.push(Feature {
            name: format!("{label}_{}", c.name),
            kind: c.kind,
            count: c.count,
            diameter: None,
            tier: "exact",
            parameters: c.parameters,
            features: c.features,
            miss: 0.0,
            verified: "body",
        });
    }
    for ((row, name), made) in plan.rows.iter().zip(&rows).zip(built.rows) {
        let made = made.unwrap_or_default();
        undimensioned(&made, &mut r.fallbacks);
        r.features.push(Feature {
            name: format!("{label}_{name}"),
            kind: names::stems(plan, row).0,
            count: row.places.count(),
            diameter: row.tool.kind().facts().diameter,
            tier: if made.undimensioned.is_empty() {
                row.tool.kind().tier()
            } else {
                "undimensioned"
            },
            parameters: made.parameters,
            features: made.features,
            miss: row.miss,
            verified: "trial",
        });
        // A group is one feature: its rows are told beside it, named as
        // the builder names their features and parameters.
        if let crate::tools::Tool::Group(g) = &row.tool {
            let rows = g.plan.rows.iter().zip(g.labels());
            r.groups.push(GroupRows {
                feature: format!("{label}_{name}"),
                rows: rows
                    .map(|(inner, of)| GroupRow {
                        name: format!("{label}_{name}_{of}"),
                        kind: inner.tool.kind().stems(inner.adds).0,
                        count: inner.places.count(),
                        diameter: inner.tool.kind().facts().diameter,
                        tier: inner.tool.kind().tier(),
                    })
                    .collect(),
            });
        }
    }
    if pieces.len() > 1 {
        // What holds them together was not recognised.
        lab.phase("loose", |lab| loose(lab, &pieces, info, &label, r, None))?;
        let left = lab.uids()?;
        pieces.retain(|p| left.contains(p));
        if pieces.len() > 1 {
            r.notes.push(format!(
                "the features give {} separate bodies",
                pieces.len()
            ));
            return Err(r.notes.join("; "));
        }
    }
    let body = pieces
        .first()
        .cloned()
        .ok_or("the features leave no body")?;
    lab.phase("fillets", |lab| {
        lab.until(Instant::now() + dressup::budget(), |lab| {
            fillets(lab, &body, info, plan, &label, r)
        })
    })?;
    // Every face explained: what is left are the tolerances of free forms.
    // A turned group is taken by volume, area and centre where no boolean
    // measures it ([`crate::plan::bench::Bench::composed`]): a body with
    // one is never known, the booleans of the whole body tell.
    let group = plan
        .rows
        .iter()
        .any(|row| matches!(row.tool, crate::tools::Tool::Group(_)));
    let known = plan.unrecognised() < 1e-6 * plan.volume && r.notes.is_empty() && !group;
    let checking = Instant::now();
    // A group is made of its lump's own faces, so the body with it lies
    // on the imported one all over: the plain common volume of two such
    // finds nothing (and takes a boolean of the two to do so).
    let (mut off, sides) = lab.phase("check", |lab| {
        unlike_whole(lab, &body, &info.uid, known, !group)
    })?;
    // The leftovers take several booleans of the two whole bodies, of
    // which the check was one or two.
    let needed = 4.0 * checking.elapsed().as_secs_f64();
    if off > if known { 1e-4 } else { 2e-5 } * info.volume
        && lab.time_left().is_some_and(|left| left < needed)
    {
        // No time for them: the imported body stays for what is missing.
        lab.shortfall(
            format!("{off:.4} mm3 that differ from the imported body"),
            "left out",
        );
        r.notes.push(format!(
            "what differs was not kept as plain solids: {}",
            lab.time_message()
        ));
    } else if off > if known { 1e-4 } else { 2e-5 } * info.volume {
        let mark = lab.mark();
        match lab.phase("loose", |lab| {
            loose(lab, std::slice::from_ref(&body), info, &label, r, sides)
        }) {
            Ok(()) => off = lab.phase("check", |lab| unlike(lab, &body, &info.uid, false))?,
            Err(e) => {
                lab.back(mark)?;
                r.loose.clear();
                r.notes.push(format!(
                    "what differs could not be kept as plain solids: {e}"
                ));
            }
        }
    }
    r.difference = off / info.volume;
    r.made_volume = lab.volume(&body)?;
    r.made_area = lab
        .bodies()?
        .iter()
        .find(|b| b.uid == body)
        .map_or(0.0, |b| b.area);
    if r.difference > 0.01 {
        return Err(format!(
            "the features give another body: {:.2} % of the material differs",
            100.0 * r.difference
        ));
    }
    r.result = if r.loose.is_empty() && r.difference < 1e-4 {
        "parametric"
    } else {
        "mixed"
    }
    .to_owned();
    Ok(body)
}
