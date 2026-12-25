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
pub use report::{BodyReport, Dressup, Fallback, Feature, Report};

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
}

/// Material in only one of two bodies. Bodies whose volumes, areas and
/// centres agree are one body: no boolean of all their faces on one
/// another, which is slow and can fail.
pub fn unlike(lab: &mut Lab, a: &str, b: &str, known: bool) -> Result<f64, String> {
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
            return Ok((p.volume - q.volume).abs());
        }
    }
    let (v, w) = (lab.volume(a)?, lab.volume(b)?);
    // Where no boolean of the two works, their volumes tell.
    Ok(lab
        .overlap(a, b)
        .map_or((v - w).abs(), |o| (v + w - 2.0 * o).abs()))
}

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
    let all: Vec<BodyInfo> = lab
        .bodies()?
        .into_iter()
        .filter(|b| b.solid && (options.bodies.is_empty() || options.bodies.contains(&b.uid)))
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
    let engine = engine_axis(&shapes);
    let mut names = Names::new(&mut lab);
    let groups = match &engine {
        Some(axis) => equal_bodies(&all, &shapes, axis),
        None => (0..all.len()).map(|i| vec![(i, 0.0)]).collect(),
    };
    let mut labels: Vec<String> = Vec::new();
    let mut converted = Vec::new();
    // A body's share of the time left: by its faces among those to come.
    let weight = |g: &Vec<(usize, f64)>| 50.0 + shapes[g[0].0].faces.len() as f64;
    let mut waiting: f64 = groups.iter().map(weight).sum();
    for (k, group) in groups.iter().enumerate() {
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
        lab.body(&info.name, k + 1, groups.len(), seconds.max(0.0));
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
        let ahead = planned.get_mut(k).and_then(Option::take);
        let (ahead, ahead_seconds, ahead_phases) = match ahead {
            Some(p) => (Some(p.plan), p.seconds, p.phases),
            None => (None, 0.0, Vec::new()),
        };
        let made = if late {
            Err(format!("not tried: {}", lab.time_message()))
        } else {
            one(
                &mut lab,
                &mut names,
                &mut labels,
                info,
                &shapes[group[0].0],
                engine.as_ref(),
                &mut r,
                ahead,
                None,
            )
        };
        r.budget = seconds.max(0.0);
        r.out_of_time = late || lab.out_of_time();
        match made {
            Ok(body) => {
                r.body = body;
                if group.len() > 1
                    && let Some(axis) = &engine
                    && let Err(e) = copies(&mut lab, &r, group, axis)
                {
                    r.notes.push(format!("the copies were not made: {e}"));
                    // The others stay as imported.
                    converted.push(info.uid.clone());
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
        // What the bodies' features took to make, they take again.
        let again: f64 = report
            .bodies
            .iter()
            .filter(|r| r.result != "plain")
            .flat_map(|r| &r.phases)
            .filter(|p| ["build", "loose", "fillets"].contains(&p.name.as_str()))
            .map(|p| p.seconds)
            .sum();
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

pub fn copies(
    lab: &mut Lab,
    r: &BodyReport,
    group: &[(usize, f64)],
    axis: &Axis,
) -> Result<(), String> {
    let mark = lab.mark();
    let angles: Vec<f64> = group.iter().map(|g| g.1).collect();
    let line = json!({"origin": axis.origin, "direction": axis.dir});
    let result = (|| {
        let runs = runs(&angles);
        if runs.len() > 1 {
            return Err("not at one pitch round the axis".to_owned());
        }
        let n = format!("{}_Count", r.name);
        lab.run(
            json!({"cmd": "add_parameter", "name": n, "expression": format!("{}", runs[0].1),
                       "group": r.name, "comment": "bodies round the axis"}),
        )?;
        lab.feature(
            &format!("{} row", r.name),
            json!({"type": "circular_pattern", "objects": {"type": "bodies", "bodies": [r.body]},
                   "axis": line, "quantity": n, "angle": "360 deg"}),
        )
    })();
    if result.is_err() {
        lab.back(mark)?;
    }
    result.map(|_| ())
}

/// One body: the best plan over the axes, its features, the check.
pub fn one(
    lab: &mut Lab,
    names: &mut Names,
    labels: &mut Vec<String>,
    info: &BodyInfo,
    shape: &Shape,
    engine: Option<&Axis>,
    r: &mut BodyReport,
    // The plan made ahead, or why there is none; and where to leave the
    // plan when only that is wanted.
    ahead: Option<Result<Plan, String>>,
    only_plan: Option<&mut Option<Plan>>,
) -> Result<String, String> {
    let mut axes: Vec<Axis> = Vec::new();
    let mut own = turned::axes(shape);
    own.truncate(3);
    // The engine's axis first where the body turns about it.
    if let Some(e) = engine
        && own.iter().any(|(a, _)| a.same_line(e.origin, e.dir))
    {
        axes.push(*e);
    }
    for (a, _) in own {
        if !axes.iter().any(|b| b.same_line(a.origin, a.dir)) {
            axes.push(Axis::new(a.origin, turned::positive(a.dir)));
        }
    }
    if axes.is_empty() {
        return Err("no face is turned about an axis".to_owned());
    }
    let mut best: Option<Plan> = None;
    let mut reason = String::new();
    if let Some(ahead) = ahead {
        axes.clear();
        match ahead {
            Ok(plan) => best = Some(plan),
            Err(e) => reason = e,
        }
    }
    for axis in axes {
        match lab.phase("plan", |lab| plan::plan(lab, &info.uid, axis)) {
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
                let good = p.unrecognised() < 0.05 * p.volume;
                if best.as_ref().is_none_or(|b| p.better(b)) {
                    best = Some(p);
                }
                if good || lab.out_of_time() {
                    break;
                }
            }
            Err(e) => {
                reason = e;
                if lab.out_of_time() {
                    break;
                }
            }
        }
    }
    let plan = best.ok_or(reason)?;
    if plan.unrecognised() > 0.5 * plan.volume {
        return Err("most of its material is no turned body, hole or vane".to_owned());
    }
    if let Some(keep) = only_plan {
        *keep = Some(plan);
        return Ok(String::new());
    }
    let label = body_label(info, &plan, engine, labels);
    labels.push(label.clone());
    r.name = label.clone();
    let rows = row_labels(&plan);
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
        Builder::new(lab, names, label.clone()).body(&plan, &rows)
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
    for ((row, name), made) in plan.rows.iter().zip(&rows).zip(built.rows) {
        let made = made.unwrap_or_default();
        undimensioned(&made, &mut r.fallbacks);
        r.features.push(Feature {
            name: format!("{label}_{name}"),
            kind: row.tool.kind().stems(row.adds).0,
            count: row.places.count(),
            diameter: row.tool.kind().facts().diameter,
            tier: if made.undimensioned.is_empty() {
                "exact"
            } else {
                "undimensioned"
            },
            parameters: made.parameters,
            features: made.features,
            miss: row.miss,
            verified: "trial",
        });
    }
    if pieces.len() > 1 {
        // What holds them together was not recognised.
        lab.phase("loose", |lab| loose(lab, &pieces, info, &label, r))?;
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
    lab.phase("fillets", |lab| fillets(lab, &body, info, &plan, &label, r))?;
    // Every face explained: what is left are the tolerances of free forms.
    let known = plan.unrecognised() < 1e-6 * plan.volume && r.notes.is_empty();
    let checking = Instant::now();
    let mut off = lab.phase("check", |lab| unlike(lab, &body, &info.uid, known))?;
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
            loose(lab, std::slice::from_ref(&body), info, &label, r)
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
