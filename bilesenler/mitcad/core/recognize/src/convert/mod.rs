// SPDX-License-Identifier: MIT
//! The whole design: which axis each body turns about, what each is called,
//! equal bodies made once, the check against the imported ones and what
//! happens to the material no feature was found for.

mod dressup;
mod loose;
mod names;
mod report;

use serde_json::json;

use crate::arrangement::dist;
use crate::build::{Builder, Names, runs};
use crate::geom::{Axis, LINEAR, Shape, norm, sub};
use crate::lab::{BodyInfo, Cad, Lab};
use crate::plan::{self, Plan};
use crate::tools::Tool;
use crate::turned::{self, Frame};

use dressup::fillets;
use loose::loose;
use names::{body_label, row_labels};

pub use report::{BodyReport, Feature, Report};

#[derive(Debug, Clone, Default)]
pub struct Options {
    /// Leave the imported bodies in the design.
    pub keep_reference: bool,
    /// Only these bodies; all solids of the design when empty.
    pub bodies: Vec<String>,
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
    let mut lab = Lab::new(cad);
    let all: Vec<BodyInfo> = lab
        .bodies()?
        .into_iter()
        .filter(|b| b.solid && (options.bodies.is_empty() || options.bodies.contains(&b.uid)))
        .collect();
    if all.is_empty() {
        return Err("the design has no solid bodies to convert".to_owned());
    }
    let mut shapes = Vec::new();
    for b in &all {
        shapes.push(lab.shape(&b.uid)?);
    }
    let engine = engine_axis(&shapes);
    let mut names = Names::new(&mut lab);
    let mut report = Report::default();
    let groups = match &engine {
        Some(axis) => equal_bodies(&all, &shapes, axis),
        None => (0..all.len()).map(|i| vec![(i, 0.0)]).collect(),
    };
    let mut labels: Vec<String> = Vec::new();
    let mut converted = Vec::new();
    for group in groups {
        let info = &all[group[0].0];
        let mark = lab.mark();
        let mut r = BodyReport {
            source: info.uid.clone(),
            source_name: info.name.clone(),
            copies: group.len(),
            volume: info.volume,
            area: info.area,
            ..BodyReport::default()
        };
        match one(
            &mut lab,
            &mut names,
            &mut labels,
            info,
            &shapes[group[0].0],
            engine.as_ref(),
            &mut r,
        ) {
            Ok(body) => {
                r.body = body;
                if group.len() > 1
                    && let Some(axis) = &engine
                    && let Err(e) = copies(&mut lab, &r, &group, axis)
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
                r.result = "plain".to_owned();
                r.name = info.name.clone();
                r.body = info.uid.clone();
                r.reason = e;
                r.features.clear();
                r.loose.clear();
            }
        }
        report.bodies.push(r);
    }
    if !options.keep_reference && !converted.is_empty() {
        retire(&mut lab, &converted)?;
    }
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
    Ok(report)
}

/// Takes the converted bodies out: their base feature when nothing else of
/// it stays, else the bodies one by one.
pub fn retire(lab: &mut Lab, converted: &[String]) -> Result<(), String> {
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
        if stays || lab.run(json!({"cmd": "delete_feature", "uid": f})).is_err() {
            remove.extend(converted.iter().filter(|b| own(b)));
        }
    }
    if !remove.is_empty() {
        lab.feature(
            "Imported bodies out",
            json!({"type": "remove_body", "bodies": remove}),
        )?;
    }
    Ok(())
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
    for axis in axes {
        match plan::plan(lab, &info.uid, axis) {
            Ok(p) => {
                trace(&format!(
                    "{}: axis {:?} {:?}: {} areas, {} rows, {} left of {} mm3",
                    info.name,
                    axis.origin,
                    axis.dir,
                    p.base.inside.len(),
                    p.rows.len(),
                    p.unrecognised(),
                    p.volume
                ));
                let good = p.unrecognised() < 0.05 * p.volume;
                if best.as_ref().is_none_or(|b| p.better(b)) {
                    best = Some(p);
                }
                if good {
                    break;
                }
            }
            Err(e) => reason = e,
        }
    }
    let plan = best.ok_or(reason)?;
    if plan.unrecognised() > 0.5 * plan.volume {
        return Err("most of its material is no turned body, hole or vane".to_owned());
    }
    let label = body_label(info, &plan, engine, labels);
    labels.push(label.clone());
    r.name = label.clone();
    let rows = row_labels(&plan);
    let mut builder = Builder::new(lab, names, label.clone());
    let (mut pieces, failed) = builder.body(&plan, &rows)?;
    r.notes.extend(failed);
    for (row, name) in plan.rows.iter().zip(&rows) {
        r.features.push(Feature {
            name: format!("{label}_{name}"),
            kind: match (&row.tool, row.adds) {
                (Tool::Hole(_), false) => "round hole",
                (Tool::Hole(_), true) => "round pin",
                (Tool::Prism(_), true) => "vane",
                (Tool::Prism(_), false) => "slot",
                (Tool::Turned(_), true) => "turned boss",
                (Tool::Turned(_), false) => "turned opening",
            },
            count: row.angles.len(),
            diameter: match &row.tool {
                Tool::Hole(h) => Some(h.diameter),
                _ => None,
            },
        });
    }
    if pieces.len() > 1 {
        // What holds them together was not recognised.
        loose(lab, &pieces, info, &label, r)?;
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
    fillets(lab, &body, info, &plan, &label, r)?;
    // Every face explained: what is left are the tolerances of free forms.
    let known = plan.unrecognised() < 1e-6 * plan.volume && r.notes.is_empty();
    let mut off = unlike(lab, &body, &info.uid, known)?;
    if off > if known { 1e-4 } else { 2e-5 } * info.volume {
        let mark = lab.mark();
        match loose(lab, std::slice::from_ref(&body), info, &label, r) {
            Ok(()) => off = unlike(lab, &body, &info.uid, false)?,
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
