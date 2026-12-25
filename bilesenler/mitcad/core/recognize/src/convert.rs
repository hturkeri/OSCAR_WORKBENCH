// SPDX-License-Identifier: MIT
//! The whole design: which axis each body turns about, what each is called,
//! equal bodies made once, the check against the imported ones and what
//! happens to the material no feature was found for.

use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::{Value, json};

use crate::arrangement::dist;
use crate::build::{Builder, Names, runs};
use crate::geom::{Axis, LINEAR, Shape, Vec3, dot, mul, norm, sub};
use crate::lab::{BodyInfo, Cad, Lab};
use crate::plan::{self, Plan, Row, Tool};
use crate::turned::{self, Frame};

#[derive(Debug, Clone, Default)]
pub struct Options {
    /// Leave the imported bodies in the design.
    pub keep_reference: bool,
    /// Only these bodies; all solids of the design when empty.
    pub bodies: Vec<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Feature {
    pub name: String,
    pub kind: &'static str,
    /// How many round the whole axis.
    pub count: usize,
    pub diameter: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Loose {
    /// `"added"` or `"removed"` material kept as a plain solid.
    pub kind: &'static str,
    pub center: Vec3,
    pub volume: f64,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct BodyReport {
    /// The imported body and its name in the file.
    pub source: String,
    pub source_name: String,
    /// The new body and its name.
    pub body: String,
    pub name: String,
    /// `"parametric"`, `"mixed"` (some material is plain solids) or
    /// `"plain"` (the imported body stays).
    pub result: String,
    pub reason: String,
    pub copies: usize,
    pub features: Vec<Feature>,
    pub loose: Vec<Loose>,
    pub notes: Vec<String>,
    pub volume: f64,
    pub made_volume: f64,
    pub area: f64,
    pub made_area: f64,
    /// Material in only one of the two, as a share of the imported body.
    pub difference: f64,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct Report {
    pub bodies: Vec<BodyReport>,
    pub parameters: usize,
}

impl Report {
    pub fn text(&self) -> String {
        let mut out = String::new();
        let count = |r: &str| {
            self.bodies
                .iter()
                .filter(|b| b.result == r)
                .map(|b| b.copies)
                .sum::<usize>()
        };
        out += &format!(
            "{} parametric, {} partly plain, {} plain; {} parameters\n",
            count("parametric"),
            count("mixed"),
            count("plain"),
            self.parameters
        );
        for b in &self.bodies {
            let copies = if b.copies > 1 {
                format!(" x{}", b.copies)
            } else {
                String::new()
            };
            out += &format!("{}{copies} ({}): {}", b.name, b.source_name, b.result);
            if b.result != "plain" {
                out += &format!(
                    ", volume {:.4} of {:.4} mm3, difference {:.2e}",
                    b.made_volume, b.volume, b.difference
                );
            }
            out += "\n";
            if !b.reason.is_empty() {
                out += &format!("  {}\n", b.reason);
            }
            for f in &b.features {
                let d = f
                    .diameter
                    .map(|d| format!(", diameter {d:.4} mm"))
                    .unwrap_or_default();
                out += &format!("  {}: {} x{}{d}\n", f.name, f.kind, f.count);
            }
            for l in &b.loose {
                let c = l.center;
                out += &format!(
                    "  plain solid ({}): {:.4} mm3 at ({:.2}, {:.2}, {:.2})\n",
                    l.kind, l.volume, c[0], c[1], c[2]
                );
            }
            for n in &b.notes {
                out += &format!("  note: {n}\n");
            }
        }
        out
    }
}

/// Material in only one of two bodies. Bodies whose volumes, areas and
/// centres agree are one body: no boolean of all their faces on one
/// another, which is slow and can fail.
fn unlike(lab: &mut Lab, a: &str, b: &str, known: bool) -> Result<f64, String> {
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
fn retire(lab: &mut Lab, converted: &[String]) -> Result<(), String> {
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
fn engine_axis(shapes: &[Shape]) -> Option<Axis> {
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
fn equal_bodies(all: &[BodyInfo], shapes: &[Shape], axis: &Axis) -> Vec<Vec<(usize, f64)>> {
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

fn copies(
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
fn one(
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

/// Rounds the edges where the roundings were, those of one radius with one
/// parameter; kept where it brings the body nearer to the imported one.
fn fillets(
    lab: &mut Lab,
    body: &str,
    info: &BodyInfo,
    plan: &Plan,
    label: &str,
    r: &mut BodyReport,
) -> Result<(), String> {
    let mut radii: Vec<f64> = Vec::new();
    for x in &plan.roundings {
        if x.1 > LINEAR && !radii.iter().any(|q| (q - x.1).abs() < LINEAR) {
            radii.push(x.1);
        }
    }
    // The small ones first: they are the likelier and the quicker.
    radii.sort_by(f64::total_cmp);
    // Those of unknown radius at last, in one: its radius from the volume.
    let mut guesses: Vec<f64> = plan
        .roundings
        .iter()
        .map(|x| -x.1)
        .filter(|g| *g > LINEAR)
        .collect();
    guesses.sort_by(f64::total_cmp);
    if let Some(g) = guesses.get(guesses.len() / 2) {
        radii.push(-g);
    }
    let started = Instant::now();
    for (k, own) in radii.iter().enumerate() {
        let radius = own.abs();
        // Fillets of a large body can take minutes each.
        if started.elapsed() > FILLETS {
            r.notes.push(format!(
                "roundings of {radius:.3} mm: not tried, the others took too long"
            ));
            continue;
        }
        let shape = lab.shape(body)?;
        let mut edges: Vec<&str> = Vec::new();
        let same = |x: f64| {
            if *own < 0.0 {
                x < 0.0
            } else {
                (x - own).abs() < LINEAR
            }
        };
        for (_, _, lo, hi) in plan.roundings.iter().filter(|x| same(x.1)) {
            // The edge that goes where the strip goes.
            let off = |e: &crate::geom::Edge| {
                (0..3)
                    .map(|i| (e.min[i] - lo[i]).abs().max((e.max[i] - hi[i]).abs()))
                    .fold(0.0, f64::max)
            };
            let hit = shape
                .edges
                .iter()
                .filter(|e| !e.seam() && e.length > 2.0 * radius && off(e) < 2.5 * radius)
                .min_by(|a, b| off(a).total_cmp(&off(b)));
            if let Some(e) = hit
                && !edges.contains(&e.name.as_str())
            {
                edges.push(&e.name);
            }
        }
        // The same edges of all in a row.
        let keys: Vec<String> = edges.iter().map(|e| first_of_row(e)).collect();
        for e in &shape.edges {
            if !e.seam()
                && !edges.contains(&e.name.as_str())
                && keys.contains(&first_of_row(&e.name))
            {
                edges.push(&e.name);
            }
        }
        if edges.is_empty() {
            r.notes
                .push(format!("roundings of {radius:.3} mm: no edge found"));
            continue;
        }
        let sharp = lab.volume(body)?;
        let mark = lab.mark();
        let parameter = format!("{label}_Fillet{}", k + 1);
        let value = |lab: &mut Lab, radius: f64| {
            lab.run(json!({"cmd": "add_parameter", "name": parameter, "expression": format!("{} mm", plan::tidy(radius)),
                           "group": label, "comment": "radius of the fillets"}))
        };
        let fillet = |lab: &mut Lab, name: &str, edges: &[&str]| -> Result<f64, String> {
            lab.feature(
                &format!("{label} fillets {name}"),
                json!({"type": "fillet", "body": body, "edges": edges, "radius": parameter}),
            )?;
            lab.volume(body)
        };
        let nearer =
            |now: f64, before: f64| (now - info.volume).abs() < (before - info.volume).abs();
        let mut why = String::new();
        // Together where the body is small: fillets that meet need each other.
        let large = shape.edges.len() > LARGE;
        trace(&format!(
            "  fillets of {radius}: {} edges, the body has {}",
            edges.len(),
            shape.edges.len()
        ));
        if !large || *own < 0.0 {
            value(lab, radius)?;
            let mut made = fillet(lab, &format!("{}", k + 1), &edges);
            if *own < 0.0 {
                // What a rounding takes grows with the square of its radius.
                let wanted = info.volume - sharp;
                let mut radius = radius;
                for _ in 0..4 {
                    let Ok(v) = made else { break };
                    let step = (wanted / (v - sharp)).max(0.0).sqrt();
                    if !(0.05..20.0).contains(&step) || (step - 1.0).abs() < 1e-4 {
                        break;
                    }
                    radius *= step;
                    lab.back(mark)?;
                    value(lab, radius)?;
                    made = fillet(lab, &format!("{}", k + 1), &edges);
                }
            }
            match made {
                Ok(after) if nearer(after, sharp) => {
                    r.features.push(Feature {
                        name: parameter.clone(),
                        kind: "fillet",
                        count: edges.len(),
                        diameter: None,
                    });
                    continue;
                }
                Ok(_) => {}
                Err(e) => why = format!(": {e}"),
            }
            lab.back(mark)?;
        }
        if *own < 0.0 {
            r.notes
                .push(format!("roundings of about {radius:.3} mm stay sharp{why}"));
            continue;
        }
        // One edge of each row first: where that takes no fillet, the
        // others of the row do not either, and many at once fail slowly.
        let mut rows: Vec<(String, Vec<&str>)> = Vec::new();
        for e in &edges {
            let key = first_of_row(e);
            match rows.iter_mut().find(|x| x.0 == key) {
                Some(x) => x.1.push(e),
                None => rows.push((key, vec![e])),
            }
        }
        let all = edges.len();
        value(lab, radius)?;
        let ready = lab.mark();
        let mut good = Vec::new();
        for (key, row) in rows {
            if started.elapsed() > FILLETS {
                why = ": the others took too long".to_owned();
                break;
            }
            // On a large body one by one: a failure of many edges takes it
            // minutes to explain.
            let tried = if large { row.len() } else { 1 };
            let mut can = Vec::new();
            for e in &row[..tried] {
                if started.elapsed() > FILLETS {
                    why = ": the others took too long".to_owned();
                    break;
                }
                let made = fillet(lab, "trial", &[e]);
                lab.back(ready)?;
                match made {
                    Ok(after) if nearer(after, sharp) => can.push(*e),
                    Ok(_) => {}
                    Err(e) => why = format!(": {e}"),
                }
                if can.is_empty() {
                    break;
                }
            }
            if !can.is_empty() {
                good.push((key, if large { can } else { row }));
            }
        }
        lab.back(mark)?;
        rows = good;
        edges = rows.iter().flat_map(|x| x.1.iter().copied()).collect();
        trace(&format!(
            "  fillets of {radius}: {} of {all} edges in {} rows can",
            edges.len(),
            rows.len()
        ));
        if edges.is_empty() {
            r.notes
                .push(format!("roundings of {radius:.3} mm stay sharp{why}"));
            continue;
        }
        value(lab, radius)?;
        let (mut now, mut count) = (sharp, 0);
        for (n, (_, row)) in rows.iter().enumerate() {
            if started.elapsed() > FILLETS {
                why = ": the others took too long".to_owned();
                break;
            }
            let name = format!("{}.{}", k + 1, n + 1);
            let mark = lab.mark();
            match fillet(lab, &name, row) {
                Ok(after) if nearer(after, now) => (now, count) = (after, count + row.len()),
                other => {
                    lab.back(mark)?;
                    if let Err(e) = other {
                        why = format!(": {e}");
                    }
                }
            }
        }
        trace(&format!(
            "  fillets of {radius}: {count} of {} edges made",
            edges.len()
        ));
        if count > 0 {
            r.features.push(Feature {
                name: parameter.clone(),
                kind: "fillet",
                count,
                diameter: None,
            });
            if count < all {
                let left = all - count;
                r.notes.push(format!(
                    "roundings of {radius:.3} mm: {left} edges stay sharp{why}"
                ));
            }
            continue;
        }
        lab.back(mark)?;
        r.notes
            .push(format!("roundings of {radius:.3} mm stay sharp{why}"));
    }
    Ok(())
}

/// How long the fillets of a body may take before no more are tried.
const FILLETS: Duration = Duration::from_secs(150);
/// A body of more edges takes minutes to explain why many fillets fail.
const LARGE: usize = 200;

/// An edge's name without the places in a pattern: the same for the edges
/// of all in a row.
fn first_of_row(name: &str) -> String {
    let mut out = name.split('#').next().unwrap_or_default().to_owned();
    while let Some(at) = out.find(":inst") {
        let start = out[..at]
            .rfind(|c: char| !c.is_ascii_alphanumeric())
            .map_or(0, |i| i + 1);
        let Some(open) = out[at..].find('(').map(|i| i + at) else {
            break;
        };
        let mut depth = 0;
        let close = out[open..].char_indices().find(|(_, c)| {
            depth += i32::from(*c == '(') - i32::from(*c == ')');
            depth == 0
        });
        let Some((close, _)) = close else { break };
        out = format!(
            "{}{}{}",
            &out[..start],
            &out[open + 1..open + close],
            &out[open + close + 1..]
        );
    }
    // The two faces in one order.
    if let Some((a, b)) = out
        .strip_prefix("E{")
        .and_then(|x| x.strip_suffix('}'))
        .and_then(|x| x.split_once('|'))
        && a > b
    {
        out = format!("E{{{b}|{a}}}");
    }
    out
}

/// What still differs, joined or cut as plain solids.
fn loose(
    lab: &mut Lab,
    made: &[String],
    info: &BodyInfo,
    label: &str,
    r: &mut BodyReport,
) -> Result<(), String> {
    let source = [info.uid.clone()];
    for (kind, targets, tools, operation) in [
        ("added", &source[..], made, "join"),
        ("removed", made, &source[..], "cut"),
    ] {
        let mark = lab.mark();
        let pieces = (|| -> Result<Vec<(Value, Loose)>, String> {
            let mut out = Vec::new();
            for l in plan::difference(lab, targets, tools)? {
                // A film between surfaces a few micrometres apart is none.
                if l.volume > 1e-6 * info.volume && l.volume > 2e-4 * l.area {
                    out.push((
                        lab.freeze(&l.uid)?,
                        Loose {
                            kind,
                            center: l.center,
                            volume: l.volume,
                        },
                    ));
                }
            }
            Ok(out)
        })();
        lab.back(mark)?;
        for (n, (brep, piece)) in pieces?.into_iter().enumerate() {
            let left = lab.uids()?;
            let now: Vec<String> = made.iter().filter(|m| left.contains(m)).cloned().collect();
            let before = lab.volumes(&now)?;
            let mark = lab.mark();
            let added = lab
                .feature(
                    &format!("{label} plain {kind} {}", n + 1),
                    json!({"type": "base", "source": info.name, "bodies": [{"name": format!("{label} plain {kind}"), "brep": brep}],
                           "operation": operation, "participants": now}),
                )
                .and_then(|_| {
                    let left = lab.uids()?;
                    let now: Vec<String> = made.iter().filter(|m| left.contains(m)).cloned().collect();
                    lab.volumes(&now)
                });
            let why = match added {
                Ok(after)
                    if ((after - before).abs() - piece.volume).abs() < 0.01 * piece.volume =>
                {
                    r.loose.push(piece);
                    continue;
                }
                Ok(after) => format!("it changes the volume by {:.4} mm3", after - before),
                Err(e) => e,
            };
            lab.back(mark)?;
            r.notes.push(format!(
                "{:.4} mm3 {kind} at ({:.2}, {:.2}, {:.2}) is missing: {why}",
                piece.volume, piece.center[0], piece.center[1], piece.center[2]
            ));
        }
    }
    Ok(())
}

/// Letters, digits and underscores of a name from the file; none for what
/// systems call bodies on their own.
fn given_name(name: &str) -> Option<String> {
    let mut out = String::new();
    for c in name.trim().chars() {
        let c = match c {
            'ı' => 'i',
            'İ' => 'I',
            'ş' => 's',
            'Ş' => 'S',
            'ğ' => 'g',
            'Ğ' => 'G',
            'ü' => 'u',
            'Ü' => 'U',
            'ö' => 'o',
            'Ö' => 'O',
            'ç' => 'c',
            'Ç' => 'C',
            c if c.is_ascii_alphanumeric() => c,
            _ => '_',
        };
        if !(c == '_' && out.ends_with('_')) {
            out.push(c);
        }
    }
    let out = out.trim_matches('_').to_owned();
    let stem = out
        .trim_end_matches(|c: char| c.is_ascii_digit() || c == '_')
        .to_ascii_lowercase();
    let own = [
        "",
        "body",
        "solid",
        "part",
        "product",
        "open_cascade_step_translator",
        "manifold_solid_brep",
        "shape",
        "none",
        "compound",
        "import",
        "unnamed",
        "revolve",
        "extrude",
        "combine",
        "brep",
        "component",
        "volume",
        "noname",
    ];
    if own.contains(&stem.as_str()) || stem.starts_with("open_cascade") {
        return None;
    }
    Some(if out.starts_with(|c: char| c.is_ascii_digit()) {
        format!("B{out}")
    } else {
        out
    })
}

fn body_label(info: &BodyInfo, plan: &Plan, engine: Option<&Axis>, taken: &[String]) -> String {
    let label = given_name(&info.name).unwrap_or_else(|| guess(plan, engine).to_owned());
    let mut l = label.clone();
    let mut k = 2;
    while taken.contains(&l) {
        l = format!("{label}{k}");
        k += 1;
    }
    l
}

/// What a combustor part of this form is.
fn guess(plan: &Plan, engine: Option<&Axis>) -> &'static str {
    let vanes = plan
        .rows
        .iter()
        .any(|r| r.adds && matches!(r.tool, Tool::Prism(_)) && r.angles.len() > 2);
    let holes = plan
        .rows
        .iter()
        .filter(|r| !r.adds && matches!(r.tool, Tool::Hole(_)))
        .count();
    let on_engine = engine.is_some_and(|e| plan.frame.axis.same_line(e.origin, e.dir));
    let range = |k: usize| {
        plan.base
            .curves
            .iter()
            .flat_map(|c| [c.a[k], c.b[k]])
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), v| {
                (l.min(v), h.max(v))
            })
    };
    let ((s0, s1), (r0, r1)) = (range(0), range(1));
    let flat = s1 - s0 < 0.35 * (r1 - r0);
    match (on_engine, vanes, holes) {
        (_, true, 0) if on_engine && r0 > 0.4 * r1 => "Diffuser",
        (_, true, _) => "Swirler",
        (true, _, 2..) => "Liner",
        (false, ..) if flat => "Deflector",
        (true, ..) if flat => "Plate",
        (false, ..) => "Sleeve",
        _ => "Shell",
    }
}

/// `Outer_Hole2`, `Vane1`: by kind, the wall and the position along the axis.
fn row_labels(plan: &Plan) -> Vec<String> {
    let axis = &plan.frame.axis;
    let place = |r: &Row| -> [f64; 2] {
        match &r.tool {
            Tool::Hole(h) => h.at(0.5 * (h.from + h.to)),
            Tool::Prism(p) if p.along_axis => [0.5 * (p.from + p.to), 0.0],
            Tool::Prism(p) => [0.0, 0.5 * (p.from + p.to)],
            Tool::Turned(t) => {
                let o = t.frame.axis;
                let c = t.profile.inside.first().map_or(o.origin, |p| o.at(p[0]));
                let v = sub(c, axis.origin);
                let s = dot(v, axis.dir);
                [s, norm(sub(v, mul(axis.dir, s)))]
            }
        }
    };
    let kind = |r: &Row| match (&r.tool, r.adds) {
        (Tool::Hole(_), false) => "Hole",
        (Tool::Hole(_), true) => "Pin",
        (Tool::Prism(_), true) => "Vane",
        (Tool::Prism(_), false) => "Slot",
        (Tool::Turned(_), true) => "Boss",
        (Tool::Turned(_), false) => "Opening",
    };
    let mut out = vec![String::new(); plan.rows.len()];
    for k in ["Hole", "Pin", "Vane", "Slot", "Boss", "Opening"] {
        let mut own: Vec<usize> = (0..plan.rows.len())
            .filter(|&i| kind(&plan.rows[i]) == k)
            .collect();
        own.sort_by(|&a, &b| {
            let (p, q) = (place(&plan.rows[a]), place(&plan.rows[b]));
            p[0].total_cmp(&q[0]).then(p[1].total_cmp(&q[1]))
        });
        // Two walls of an annular liner: rows far apart in radius.
        let radial = |i: usize| matches!(&plan.rows[i].tool, Tool::Hole(h) if h.dir[1].abs() > 0.5);
        let mut radii: Vec<f64> = own
            .iter()
            .filter(|&&i| radial(i))
            .map(|&i| place(&plan.rows[i])[1])
            .collect();
        radii.sort_by(f64::total_cmp);
        let split = radii
            .windows(2)
            .map(|w| (w[1] - w[0], 0.5 * (w[0] + w[1])))
            .max_by(|a, b| a.0.total_cmp(&b.0))
            .filter(|g| k == "Hole" && g.0 > 0.15 * radii.last().copied().unwrap_or(0.0));
        let mut counts = std::collections::BTreeMap::new();
        for i in own {
            let wall = match split {
                Some((_, m)) if radial(i) => {
                    if place(&plan.rows[i])[1] > m {
                        "Outer_"
                    } else {
                        "Inner_"
                    }
                }
                _ => "",
            };
            let n = counts.entry(wall).or_insert(0);
            *n += 1;
            out[i] = format!("{wall}{k}{n}");
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_of_systems_are_no_names() {
        assert_eq!(given_name("Body12"), None);
        assert_eq!(given_name("Open CASCADE STEP translator 7.8 1"), None);
        assert_eq!(given_name("Dış liner-2").as_deref(), Some("Dis_liner_2"));
        assert_eq!(given_name("SW_Shroud").as_deref(), Some("SW_Shroud"));
    }

    #[test]
    fn an_edge_of_a_row_is_known_by_the_first() {
        let first = first_of_row("E{F10:side(c5[c3,c7])|F4:side(c3)}");
        assert_eq!(
            first_of_row("E{F11:inst3(F10:side(c5[c3,c7]))|F4:side(c3)}#1"),
            first
        );
        assert_ne!(
            first_of_row("E{F11:inst3(F10:side(c8[c3,c7]))|F4:side(c3)}"),
            first
        );
    }
}
