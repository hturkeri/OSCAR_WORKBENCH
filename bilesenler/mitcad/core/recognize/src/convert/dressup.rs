// SPDX-License-Identifier: MIT
//! Fillets where the roundings were taken off: on the edges that stand
//! where each rounding was, between the same two walls.

use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

use serde_json::json;

use crate::geom::{LINEAR, Shape};
use crate::lab::{BodyInfo, Lab};
use crate::plan::dressup_off::{
    NOT_THERE, Rounding, Sharp, Varied, alike, bead_def, bevel_def, covers, doubt, even, outside,
    pieces, references, restored, restored_by, stands, whole,
};
use crate::plan::{self, Plan};

use super::report::{BodyReport, Dressup, Feature};
use super::trace;

/// An edge of the body to round or bevel: the rounding faces that were
/// there, and for a chamfer its distances on the edge's two faces, in the
/// order the edge lists them.
#[derive(Debug, Clone)]
struct Hit {
    edge: usize,
    faces: Vec<usize>,
    bevel: Option<[f64; 2]>,
}

/// The roundings of one radius, or the chamfers of one size: the sharp
/// edges where they were.
struct Group<'p> {
    /// The radius; less than 0: a guess. The width of a chamfer.
    own: f64,
    /// A chamfer's two distances, the smaller first.
    bevel: Option<[f64; 2]>,
    /// A rounding whose radius changes along its edge: a group of its own.
    varied: Option<Varied>,
    /// Beads laid along edges, `own` the radius of their tube.
    bead: bool,
    /// Each with the place of its rounding face in `faces`.
    sharp: Vec<(&'p Sharp, usize)>,
    /// The rounding faces that have sharp edges.
    faces: Vec<&'p Rounding>,
    /// Rounding faces of the radius without any sharp edge.
    bare: usize,
}

impl Group<'_> {
    fn is(&self, x: &Rounding) -> bool {
        if self.varied.is_some() || x.varied.is_some() || self.bead != x.bead {
            return false;
        }
        match (self.bevel, x.bevel) {
            (Some(a), Some(b)) => even([a[0], b[0]]) && even([a[1], b[1]]),
            (None, None) if self.own < 0.0 => {
                // A guess is no measure: those a few hundredths apart are
                // one size, and the volume tells it.
                x.radius < 0.0 && (x.radius - self.own).abs() < 0.08 * self.own.abs()
            }
            (None, None) => (x.radius - self.own).abs() < LINEAR,
            _ => false,
        }
    }
    /// What the faces of the feature that brings them back are named by.
    fn made(&self) -> &'static str {
        if self.bevel.is_some() {
            ":chamfer("
        } else {
            ":fillet("
        }
    }
    /// The edges of the body to round, each with the rounding faces that
    /// were there; how many of the sharp edges have none, and how many
    /// are rounded already (a row's own fillet).
    fn edges(&self, shape: &Shape) -> (Vec<Hit>, usize, usize) {
        let (mut edges, mut none, mut done): (Vec<Hit>, _, _) = (Vec::new(), 0, 0);
        // The rounding faces a row's own fillet has brought back already:
        // an edge that stands between the same two walls beside one is
        // none of theirs.
        let back: Vec<bool> = self.faces.iter().map(|x| self.back(shape, x)).collect();
        let mut counted = vec![false; back.len()];
        // An edge that stands for several faces is missed once.
        let mut missed: Vec<(crate::geom::Vec3, crate::geom::Vec3)> = Vec::new();
        for (s, face) in &self.sharp {
            if back[*face] {
                // Once for the face, however many edges stood for it.
                done += usize::from(!std::mem::replace(&mut counted[*face], true));
                continue;
            }
            let hit = stands(shape, s, self.sharp.iter().map(|x| x.0));
            if hit.is_empty() {
                if rounded(shape, s, self.own.abs(), self.made()) {
                    done += 1;
                } else if !missed.contains(&(s.min, s.max)) {
                    missed.push((s.min, s.max));
                    none += 1;
                    nearest(shape, s);
                }
            }
            for e in hit {
                let at = match edges.iter().position(|x| x.edge == e) {
                    Some(at) => at,
                    None => {
                        // The distances on the edge's own two faces.
                        let first = &shape.faces[shape.edges[e].faces[0]].surface;
                        let bevel = s.bevel.map(|d| {
                            if alike(first, &s.sides[0]) {
                                d
                            } else {
                                [d[1], d[0]]
                            }
                        });
                        edges.push(Hit {
                            edge: e,
                            faces: Vec::new(),
                            bevel,
                        });
                        edges.len() - 1
                    }
                };
                if !edges[at].faces.contains(face) {
                    edges[at].faces.push(*face);
                }
            }
        }
        (edges, none, done)
    }
    /// Whether a face a fillet made (a chamfer for a chamfer) lies where
    /// the rounding's face was: the box of one in the other's, both ways.
    fn back(&self, shape: &Shape, x: &Rounding) -> bool {
        let made = self.made();
        shape.faces.iter().any(|f| {
            f.name.contains(made)
                && sized(f, self.own.abs(), made)
                && covers(
                    (f.min, f.max),
                    (x.min, x.max),
                    (x.min, x.max),
                    self.own.abs(),
                )
        })
    }
    /// The rounding faces that were where the edges are.
    fn were(&self, edges: &[Hit]) -> Vec<&Rounding> {
        let mut list: Vec<usize> = edges.iter().flat_map(|e| e.faces.iter().copied()).collect();
        list.sort_unstable();
        list.dedup();
        list.into_iter().map(|k| self.faces[k]).collect()
    }
}

/// Tells, in a trace, how near the edges between a sharp edge's two walls
/// come to its box: why none stands there.
fn nearest(shape: &Shape, s: &Sharp) {
    if std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_none() {
        return;
    }
    let between: Vec<f64> = shape
        .edges
        .iter()
        .filter(|e| !e.seam() && e.faces.len() == 2)
        .filter(|e| {
            let (a, b) = (
                &shape.faces[e.faces[0]].surface,
                &shape.faces[e.faces[1]].surface,
            );
            (alike(a, &s.sides[0]) && alike(b, &s.sides[1]))
                || (alike(a, &s.sides[1]) && alike(b, &s.sides[0]))
        })
        .map(|e| outside(e.min, e.max, s.min, s.max))
        .collect();
    let on = |k: usize| {
        shape
            .faces
            .iter()
            .filter(|f| alike(&f.surface, &s.sides[k]))
            .count()
    };
    // The fillets and chamfers that reach into its box, and how far each
    // is from lying in it.
    for f in shape.faces.iter().filter(|f| {
        (f.name.contains(":fillet(") || f.name.contains(":chamfer("))
            && (0..3).all(|i| f.min[i] < s.max[i] + 0.5 && s.min[i] < f.max[i] + 0.5)
    }) {
        trace(&format!(
            "      beside it {:.60} at {:.3?}..{:.3?}, {:.4} outside",
            f.name,
            f.min,
            f.max,
            outside(f.min, f.max, s.min, s.max)
        ));
    }
    trace(&format!(
        "    no edge at {:.3?}..{:.3?}: {} faces on the first wall, {} on the second; {} edges between such, the nearest {:.4} outside",
        s.min,
        s.max,
        on(0),
        on(1),
        between.len(),
        between.iter().copied().fold(f64::INFINITY, f64::min)
    ));
}

/// Whether a fillet's face is where the sharp edge was: a face a fillet
/// (or chamfer) made that reaches into the edge's box and lies between
/// its two walls, sharing an edge with a face of each. A box alone does
/// not tell: a fillet runs on past the end of its edge by more than its
/// radius where the walls meet at a sharp angle there, and a neighbour's
/// fillet reaches into the box too.
fn rounded(shape: &Shape, s: &Sharp, radius: f64, made: &str) -> bool {
    let m = 1.5 * radius + 0.05;
    let beside = |f: &crate::geom::Face, wall: &crate::geom::Surface| {
        f.edges.iter().any(|&e| {
            shape.edges[e]
                .faces
                .iter()
                .any(|&o| o != f.index && alike(&shape.faces[o].surface, wall))
        })
    };
    shape.faces.iter().any(|f| {
        f.name.contains(made)
            && sized(f, radius, made)
            && (0..3).all(|i| f.min[i] < s.max[i] + m && s.min[i] < f.max[i] + m)
            && beside(f, &s.sides[0])
            && beside(f, &s.sides[1])
    })
}

/// Whether a fillet's face may be one of the radius, where its surface
/// tells: a cylinder of it, a ring whose tube has it. A fillet of another
/// radius between the same walls (an arc of the outline the rounding ran
/// over) is not the rounding.
fn sized(f: &crate::geom::Face, radius: f64, made: &str) -> bool {
    let same = |r: f64| (r - radius).abs() < 1e-3 * radius + LINEAR;
    match f.surface {
        _ if made != ":fillet(" => true,
        crate::geom::Surface::Cylinder { radius: r, .. } => same(r),
        crate::geom::Surface::Torus { minor, .. } => same(minor),
        _ => true,
    }
}

/// Rounds and bevels the edges where the roundings and chamfers were,
/// those of one size with one parameter; kept where the feature's faces
/// lie where they were.
pub fn fillets(
    lab: &mut Lab,
    body: &str,
    info: &BodyInfo,
    plan: &Plan,
    label: &str,
    r: &mut BodyReport,
) -> Result<(), String> {
    let mut groups: Vec<Group> = Vec::new();
    for x in &plan.roundings {
        let at = match groups.iter().position(|g| g.is(x)) {
            Some(at) => at,
            None => {
                groups.push(Group {
                    own: x.radius,
                    bevel: x.bevel,
                    varied: x.varied,
                    bead: x.bead,
                    sharp: Vec::new(),
                    faces: Vec::new(),
                    bare: 0,
                });
                groups.len() - 1
            }
        };
        if !x.sharp.is_empty() {
            let k = groups[at].faces.len();
            groups[at].faces.push(x);
            groups[at].sharp.extend(x.sharp.iter().map(|s| (s, k)));
        }
        groups[at].bare += usize::from(x.sharp.is_empty());
    }
    // The chamfers first: they were the last to come off, and a rounding
    // may run over one. Then the small ones: they are the likelier and
    // the quicker. Those of unknown radius at last: their radii from the
    // volume.
    groups.sort_by(|a, b| {
        b.bevel
            .is_some()
            .cmp(&a.bevel.is_some())
            .then((a.own < 0.0).cmp(&(b.own < 0.0)))
            .then(a.own.abs().total_cmp(&b.own.abs()))
    });
    let started = Instant::now();
    let budget = budget();
    let nearer = |now: f64, before: f64| (now - info.volume).abs() < (before - info.volume).abs();
    let mut guessed: Vec<(usize, String)> = Vec::new();
    let (mut number, mut bevels, mut beads) = (0, 0, 0);
    // The clusters a fillet was refused in.
    let spoilt: std::cell::RefCell<Vec<usize>> = std::cell::RefCell::new(Vec::new());
    let plain = if plan.rest.is_empty() {
        ""
    } else {
        "; what no feature was found for is kept as plain solids with its roundings"
    };
    for (k, group) in groups.iter().enumerate() {
        let radius = plan::tidy(group.bevel.map_or(group.own.abs(), |d| d[0]));
        let (what, kind) = if group.bevel.is_some() {
            ("chamfers", "chamfer")
        } else if group.bead {
            ("beads", "bead")
        } else {
            ("roundings", "fillet")
        };
        let dressup = |made: usize, left: usize, why: &str| Dressup {
            kind,
            ..dressup(radius, made, left, why)
        };
        if group.sharp.is_empty() {
            // Corners between roundings come back with them; alone they
            // have no edge to go on.
            if groups.iter().all(|g| g.sharp.is_empty()) {
                r.notes
                    .push(format!("{what} of {radius:.3} mm: no edge found{plain}"));
                r.dressups.push(dressup(0, group.bare, ": no edge found"));
            }
            continue;
        }
        // Fillets of a large body can take minutes each.
        if started.elapsed() > budget || lab.out_of_time() {
            r.notes.push(format!(
                "{what} of {radius:.3} mm: not tried, the others took too long"
            ));
            r.dressups.push(Dressup {
                not_tried: true,
                ..dressup(0, group.sharp.len(), ": the others took too long")
            });
            continue;
        }
        let shape = lab.shape(body)?;
        let (mut edges, mut none, done) = group.edges(&shape);
        // What hangs together with roundings that stay sharp stays with
        // them: the plain solid then holds the whole of it as the file
        // has it, not a sliver beside a fillet.
        let all = edges.len();
        edges.retain(|e| {
            !e.faces
                .iter()
                .any(|&k| spoilt.borrow().contains(&group.faces[k].cluster))
        });
        // Those are told once, not again as edges that were not found.
        let hung = all - edges.len();
        if hung > 0 {
            none += hung;
            r.notes.push(format!(
                "{what} of {radius:.3} mm: {} edges stay sharp: they hang together with roundings that stay sharp",
                all - edges.len()
            ));
        }
        trace(&format!(
            "  {what} of {radius}: {} sharp edges, {} edges stand there, {none} have none, {done} are made; the body has {}",
            group.sharp.len(),
            edges.len(),
            shape.edges.len()
        ));
        if edges.is_empty() {
            if none > hung {
                r.notes
                    .push(format!("{what} of {radius:.3} mm: no edge found{plain}"));
            }
            if none + done > 0 {
                r.dressups.push(dressup(
                    done,
                    none,
                    if none > hung {
                        ": no edge found"
                    } else if hung > 0 {
                        ": they hang together with roundings that stay sharp"
                    } else {
                        ""
                    },
                ));
            }
            continue;
        }
        if group.bead {
            // A round pipe along the edges, its diameter the parameter.
            beads += 1;
            let parameter = format!("{label}_Bead{beads}_D");
            let mark = lab.mark();
            lab.run(
                json!({"cmd": "add_parameter", "name": parameter, "expression": format!("{} mm", plan::tidy(2.0 * group.own)),
                       "group": label, "comment": "diameter of the bead along the edge"}),
            )?;
            let ids: Vec<usize> = edges.iter().map(|e| e.edge).collect();
            let def = bead_def(body, &pieces(&shape, &ids), json!(parameter));
            let why = match lab.feature(&format!("{label} bead {beads}"), def) {
                Ok(uid) => match doubt(lab, &uid)? {
                    Some(warning) => Some(format!(": {warning}")),
                    None if restored(
                        &lab.shape(body)?,
                        &uid,
                        &group.were(&edges),
                        &plan.roundings,
                    ) =>
                    {
                        None
                    }
                    None => Some(": the bead is not where the strips were".to_owned()),
                },
                Err(e) => Some(format!(": {e}")),
            };
            match why {
                None => {
                    r.features.push(Feature {
                        name: format!("{label}_Bead{beads}"),
                        kind: "pipe",
                        parameters: vec![parameter],
                        features: vec!["pipe".to_owned()],
                        ..fillet_feature("", edges.len())
                    });
                    r.dressups.push(dressup(edges.len(), none, ""));
                }
                Some(why) => {
                    lab.back(mark)?;
                    beads -= 1;
                    r.notes.push(format!(
                        "a bead of {radius:.3} mm radius along an edge is kept as a plain solid{why}"
                    ));
                    r.dressups.push(dressup(0, edges.len() + none, &why));
                }
            }
            continue;
        }
        let (stem, n) = if group.bevel.is_some() {
            bevels += 1;
            ("Chamfer", bevels)
        } else {
            number += 1;
            ("Fillet", number)
        };
        let parameter = format!("{label}_{stem}{n}");
        if group.own < 0.0 {
            guessed.push((k, parameter));
            continue;
        }
        let mark = lab.mark();
        // A chamfer of two distances has a parameter for each.
        let second = group
            .bevel
            .filter(|d| !even(*d))
            .map(|d| (format!("{parameter}_D2"), d[1]));
        let mut parameters = vec![parameter.clone()];
        if let Some(varied) = &group.varied {
            // Its two radii, and which end of the edge the first is at:
            // the one that gives the rounding's own two end arcs back.
            let names = [format!("{parameter}_R0"), format!("{parameter}_R1")];
            for (name, end) in names.iter().zip(&varied.ends) {
                lab.run(
                    json!({"cmd": "add_parameter", "name": name, "expression": format!("{} mm", plan::tidy(end.1)),
                           "group": label, "comment": "radius at one end of the fillet"}),
                )?;
            }
            let ids: Vec<usize> = edges.iter().map(|e| e.edge).collect();
            let radii = [json!(names[0]), json!(names[1])];
            let mut why = format!(": {NOT_THERE}");
            let mut made = false;
            for turned in [false, true] {
                let at = lab.mark();
                let def = Varied::def(body, &references(&shape, &ids), &radii, turned);
                match lab.feature(&format!("{label} fillets {n}"), def) {
                    Ok(uid) => {
                        let warning = doubt(lab, &uid)?;
                        let after = lab.shape(body)?;
                        if warning.is_none()
                            && varied.again(&after, &uid)
                            && restored(&after, &uid, &group.were(&edges), &plan.roundings)
                        {
                            made = true;
                            break;
                        }
                        if let Some(warning) = warning {
                            why = format!(": {warning}");
                        }
                        lab.back(at)?;
                    }
                    Err(e) => why = format!(": {e}"),
                }
            }
            let (lo, hi) = (
                plan::tidy(varied.ends[0].1.min(varied.ends[1].1)),
                plan::tidy(varied.ends[0].1.max(varied.ends[1].1)),
            );
            if made {
                r.features.push(Feature {
                    parameters: names.to_vec(),
                    ..fillet_feature(&parameter, edges.len())
                });
                r.dressups.push(dressup(edges.len(), none, ""));
            } else {
                lab.back(mark)?;
                number -= 1;
                r.notes.push(format!(
                    "roundings from {lo:.3} to {hi:.3} mm stay sharp{why}"
                ));
                r.dressups.push(dressup(0, edges.len() + none, &why));
            }
            continue;
        }
        lab.run(
            json!({"cmd": "add_parameter", "name": parameter, "expression": format!("{radius} mm"),
            "group": label, "comment": match (&group.bevel, &second) {
                (None, _) => "radius of the fillets",
                (Some(_), None) => "distance of the chamfers on both faces",
                (Some(_), Some(_)) => "the smaller distance of the chamfers",
            }}),
        )?;
        if let Some((name, d)) = &second {
            lab.run(
                json!({"cmd": "add_parameter", "name": name, "expression": format!("{} mm", plan::tidy(*d)),
                       "group": label, "comment": "the larger distance of the chamfers"}),
            )?;
            parameters.push(name.clone());
        }
        let ids = |edges: &[Hit]| -> Vec<usize> { edges.iter().map(|e| e.edge).collect() };

        // The feature, kept where it is sound and where the roundings
        // were; else undone, with the reason.
        // `of`: the edges whose roundings it must lie in, where it is one
        // row of them and need not be all of them.
        let fillet_of = |lab: &mut Lab,
                         name: &str,
                         edges: &[Hit],
                         of: Option<&[Hit]>|
         -> Result<String, String> {
            let at = lab.mark();
            let def = if group.bevel.is_some() {
                let sized: Vec<(usize, [f64; 2])> = edges
                    .iter()
                    .map(|e| (e.edge, e.bevel.unwrap_or_default()))
                    .collect();
                let larger = second.as_ref().map_or(&parameter, |x| &x.0);
                bevel_def(&shape, body, &sized, [json!(parameter), json!(larger)])
            } else {
                json!({"type": "fillet", "body": body, "edges": references(&shape, &ids(edges)), "radius": parameter})
            };
            let uid = lab.feature(&format!("{label} {kind}s {name}"), def)?;
            let why = match doubt(lab, &uid)? {
                Some(warning) => Some(warning),
                None => {
                    let after = lab.shape(body)?;
                    let there = match of {
                        Some(of) => restored_by(
                            &after,
                            std::slice::from_ref(&uid),
                            &group.were(of),
                            &plan.roundings,
                            false,
                        ),
                        None => restored(&after, &uid, &group.were(edges), &plan.roundings),
                    };
                    if there {
                        None
                    } else {
                        Some(NOT_THERE.to_owned())
                    }
                }
            };
            match why {
                Some(why) => {
                    lab.back(at)?;
                    spoilt
                        .borrow_mut()
                        .extend(group.were(edges).iter().map(|x| x.cluster));
                    Err(why)
                }
                None => Ok(uid),
            }
        };
        let fillet = |lab: &mut Lab, name: &str, edges: &[Hit]| -> Result<(), String> {
            fillet_of(lab, name, edges, None).map(|_| ())
        };
        let feature = |count: usize| Feature {
            kind,
            features: vec![kind.to_owned()],
            parameters: parameters.clone(),
            ..fillet_feature(&parameter, count)
        };
        let mut why = String::new();
        // The same edge of all in a row together.
        let mut rows: Vec<(String, Vec<Hit>)> = Vec::new();
        for e in &edges {
            let key = first_of_row(&shape.edges[e.edge].name);
            match rows.iter_mut().find(|x| x.0 == key) {
                Some(x) => x.1.push(e.clone()),
                None => rows.push((key, vec![e.clone()])),
            }
        }
        // Many edges in several rows: row after row first, all of them or
        // none. One fillet of all of them can take the kernel minutes
        // where each row takes a second. A rounding's face in the file
        // runs on from row to row (round a vane's end): each row need
        // only lie in the roundings of all, and all the rows together
        // must be them.
        let mut count = 0;
        // A row that lies beside the roundings lies there in one fillet
        // of all rows too: that is not tried then.
        let mut beside = false;
        if edges.len() > MANY && rows.len() > 1 {
            let at = lab.mark();
            let was = spoilt.borrow().clone();
            let mut made = Vec::new();
            for (i, (_, row)) in rows.iter().enumerate() {
                if started.elapsed() > budget || lab.out_of_time() {
                    break;
                }
                match fillet_of(lab, &format!("{n}.{}", i + 1), row, Some(&edges)) {
                    Ok(uid) => made.push(uid),
                    Err(e) => {
                        beside = e == NOT_THERE;
                        why = format!(": {e}");
                        break;
                    }
                }
            }
            if made.len() == rows.len() {
                if restored_by(
                    &lab.shape(body)?,
                    &made,
                    &group.were(&edges),
                    &plan.roundings,
                    true,
                ) {
                    count = edges.len();
                } else {
                    beside = true;
                    why = format!(": {NOT_THERE}");
                }
            }
            if count == 0 {
                lab.back(at)?;
                *spoilt.borrow_mut() = was;
                if beside {
                    spoilt
                        .borrow_mut()
                        .extend(group.were(&edges).iter().map(|x| x.cluster));
                }
            }
        }
        if count == 0 && !beside {
            // All in one where that works: fillets that meet need each
            // other.
            match fillet(lab, &format!("{n}"), &edges) {
                Ok(()) => {
                    r.features.push(feature(edges.len()));
                    r.dressups.push(dressup(edges.len() + done, none, ""));
                    if none > hung {
                        r.notes.push(format!(
                            "{what} of {radius:.3} mm: {} edges stay sharp: no edge found{plain}",
                            none - hung
                        ));
                    }
                    continue;
                }
                Err(e) => why = format!(": {e}"),
            }
            // Else row after row.
            let (mut chain, mut links): (Vec<Hit>, usize) = (Vec::new(), 0);
            let mut other = String::new();
            if rows.len() > 1 {
                for (i, (_, row)) in rows.iter().enumerate() {
                    if started.elapsed() > budget || lab.out_of_time() {
                        why = ": the others took too long".to_owned();
                        break;
                    }
                    match fillet(lab, &format!("{n}.{}", i + 1), row) {
                        Ok(()) => count += row.len(),
                        Err(e) => {
                            if e == NOT_THERE {
                                chain.extend(row.iter().cloned());
                                links += 1;
                            } else {
                                other = format!(": {e}");
                            }
                            why = format!(": {e}");
                        }
                    }
                }
                // Rows the kernel rounds soundly, each beside its own
                // roundings: edges of one tangent chain, where the fillet
                // of one runs on over the others. Together they must be
                // the roundings of all of them.
                if links > 1 && !lab.out_of_time() {
                    match fillet(lab, &format!("{n}.{}", rows.len() + 1), &chain) {
                        Ok(()) => {
                            trace(&format!(
                                "  {what} of {radius}: {} edges of {links} rows made as one chain",
                                chain.len()
                            ));
                            count += chain.len();
                            // What is left is left for another reason.
                            why = std::mem::take(&mut other);
                        }
                        Err(e) => why = format!(": {e}"),
                    }
                }
            }
        }
        trace(&format!(
            "  {what} of {radius}: {count} of {} edges made in {} rows{why}",
            edges.len(),
            rows.len()
        ));
        let left = edges.len() - count + none;
        if count > 0 {
            r.features.push(feature(count));
            r.dressups.push(dressup(count + done, left, &why));
            if left > 0 {
                r.notes.push(format!(
                    "{what} of {radius:.3} mm: {left} edges stay sharp{why}"
                ));
            }
            continue;
        }
        lab.back(mark)?;
        if group.bevel.is_some() {
            bevels -= 1;
        } else {
            number -= 1;
        }
        r.notes
            .push(format!("{what} of {radius:.3} mm stay sharp{why}"));
        r.dressups.push(dressup(done, left, &why));
    }
    if guessed.is_empty() {
        return Ok(());
    }
    // Radii the faces did not tell: the guesses, all larger or smaller by
    // one factor until the volume is the imported body's. What a rounding
    // takes grows with the square of its radius.
    // A fitted chamfer's name, after those of the known ones.
    let flat = |parameter: &str| -> String {
        let n: usize = parameter
            .rsplit("Fillet")
            .next()
            .and_then(|n| n.parse().ok())
            .unwrap_or(1);
        format!("{label}_Chamfer{}", n + bevels)
    };
    let shape = lab.shape(body)?;
    let sharp = lab.volume(body)?;
    let wanted = info.volume - sharp;
    let mark = lab.mark();
    // With fillets, or with chamfers of equal distances: either is fitted
    // to the volume, so the volume does not tell them apart.
    let fit = |lab: &mut Lab, chamfer: bool| -> Result<(bool, f64, Vec<usize>, String), String> {
        lab.back(mark)?;
        let mut factor = 1.0;
        let mut out: Vec<usize> = Vec::new();
        let mut why = String::new();
        let mut last = None;
        for _ in 0..6 {
            if started.elapsed() > budget || lab.out_of_time() {
                why = ": the others took too long".to_owned();
                break;
            }
            lab.back(mark)?;
            let mut failed = false;
            for (k, parameter) in &guessed {
                if out.contains(k) {
                    continue;
                }
                let group = &groups[*k];
                let (edges, _, _) = group.edges(&shape);
                let edges: Vec<usize> = edges.iter().map(|e| e.edge).collect();
                let radius = plan::tidy(group.own.abs() * factor);
                let at = lab.mark();
                let number = parameter.rsplit("Fillet").next().unwrap_or_default();
                let (parameter, title, def) = if chamfer {
                    let parameter = flat(parameter);
                    let def = json!({"type": "chamfer", "body": body, "edges": references(&shape, &edges),
                                     "size": {"type": "equal_distance", "distance": parameter}});
                    (parameter, format!("{label} chamfers {number}"), def)
                } else {
                    let def = json!({"type": "fillet", "body": body, "edges": references(&shape, &edges), "radius": parameter});
                    (parameter.clone(), format!("{label} fillets {number}"), def)
                };
                lab.run(json!({"cmd": "add_parameter", "name": parameter, "expression": format!("{radius} mm"),
                               "group": label, "comment": "size of the edge treatment, from the volume"}))?;
                if let Err(e) = lab.feature(&title, def) {
                    lab.back(at)?;
                    why = format!(": {e}");
                    // Without it from the start: the others' share changes.
                    if last.is_some() || factor == 1.0 {
                        out.push(*k);
                    }
                    failed = true;
                    break;
                }
            }
            if failed {
                if factor != 1.0 {
                    // The step went too far for one of them: keep the last.
                    factor = last.unwrap_or(1.0);
                    last = None;
                    if out.len() == guessed.len() {
                        break;
                    }
                }
                continue;
            }
            let v = lab.volume(body)?;
            let step = (wanted / (v - sharp)).max(0.0).sqrt();
            trace(&format!(
                "  fillets of unknown radius: factor {factor:.5}, volume {v:.4}, step {step:.5}"
            ));
            if last == Some(factor) || !(0.05..20.0).contains(&step) || (step - 1.0).abs() < 1e-4 {
                last = Some(factor);
                break;
            }
            last = Some(factor);
            factor *= step;
        }
        let made = last.is_some() && lab.volume(body).is_ok_and(|v| nearer(v, sharp));
        Ok((made, factor, out, why))
    };
    let (mut made, mut factor, mut out, mut why) = fit(lab, false)?;
    let mut chamfer = false;
    // What is left of the difference tells: an arc where a flat is leaves
    // a sliver all along the edge.
    let fine = 1e-6 * info.volume;
    let off = |lab: &mut Lab| super::unlike(lab, body, &info.uid, false).unwrap_or(f64::INFINITY);
    let rounded = if made { off(lab) } else { f64::INFINITY };
    if rounded > fine && started.elapsed() < budget {
        let flat = fit(lab, true)?;
        let cut = if flat.0 { off(lab) } else { f64::INFINITY };
        trace(&format!(
            "  as fillets {rounded:.6} mm3 differ, as chamfers {cut:.6}"
        ));
        if cut < rounded {
            (made, factor, out, why) = flat;
            chamfer = true;
        } else {
            (made, factor, out, why) = fit(lab, false)?;
        }
    }
    if !made {
        lab.back(mark)?;
    }
    for (k, parameter) in &guessed {
        let group = &groups[*k];
        let (edges, none, done) = group.edges(&shape);
        let radius = plan::tidy(group.own.abs() * factor);
        if made && !out.contains(k) {
            if chamfer {
                let mut f = fillet_feature(&flat(parameter), edges.len());
                (f.kind, f.features) = ("chamfer", vec!["chamfer".to_owned()]);
                r.features.push(f);
                let mut d = dressup(radius, edges.len() + done, none, "");
                d.kind = "chamfer";
                r.dressups.push(d);
                continue;
            }
            r.features.push(fillet_feature(parameter, edges.len()));
            r.dressups
                .push(dressup(radius, edges.len() + done, none, ""));
        } else {
            r.notes
                .push(format!("roundings of about {radius:.3} mm stay sharp{why}"));
            r.dressups
                .push(dressup(radius, done, edges.len() + none, &why));
        }
    }
    Ok(())
}

fn fillet_feature(parameter: &str, count: usize) -> Feature {
    Feature {
        name: parameter.to_owned(),
        kind: "fillet",
        count,
        diameter: None,
        tier: "exact",
        parameters: vec![parameter.to_owned()],
        features: vec!["fillet".to_owned()],
        miss: 0.0,
        verified: "body",
    }
}

/// `why` as the notes have it, after a colon.
fn dressup(radius: f64, made: usize, left: usize, why: &str) -> Dressup {
    Dressup {
        kind: "fillet",
        size: radius,
        made,
        left,
        not_tried: false,
        reason: why.trim_start_matches(": ").to_owned(),
    }
}

/// How long the fillets of a body may take before no more are tried,
/// where nothing else is asked for.
pub const FILLETS: u64 = 150;

/// More edges than this in several rows are rounded row after row before
/// they are tried in one fillet.
const MANY: usize = 32;

static SECONDS: AtomicU64 = AtomicU64::new(FILLETS);

/// Sets how long the fillets of a body may take (seconds).
pub fn set_fillet_seconds(seconds: u64) {
    SECONDS.store(seconds, Ordering::Relaxed);
}

/// The time the fillets of a body may take: what was set, else the
/// environment's `MITCAD_RECOGNIZE_FILLET_SECONDS`, else 150 s.
pub fn budget() -> Duration {
    let set = SECONDS.load(Ordering::Relaxed);
    let asked = std::env::var("MITCAD_RECOGNIZE_FILLET_SECONDS")
        .ok()
        .and_then(|v| v.parse::<u64>().ok());
    Duration::from_secs(if set != FILLETS {
        set
    } else {
        asked.unwrap_or(set)
    })
}

/// An edge's name without the places in a pattern: the same for the edges
/// of all in a row.
pub fn first_of_row(name: &str) -> String {
    let mut out = whole(name).to_owned();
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

#[cfg(test)]
mod tests {
    use super::*;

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
