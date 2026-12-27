// SPDX-License-Identifier: MIT
//! What a body is made of: a turned base and rows of holes, vanes and
//! passages about its axis.
//!
//! The meridian curves of the faces turned about the axis part the meridian
//! plane into areas. Every area is all material, none, or some of both
//! round the axis; where it is some of both, the faces that are not turned
//! part it. The base takes the areas that are mostly material; what the
//! body then lacks (holes, slots) and what it has beside the base (vanes)
//! comes apart into lumps, one per hole or vane, and each lump tells the
//! feature that makes it.

pub mod base;
pub mod bench;
pub mod dressup_off;
pub mod lumps;
pub mod motif;
pub mod profile;
pub mod refine;
pub mod rows;

use crate::arrangement::{Arrangement, P2, Segment};
use crate::curves::Free;
use crate::geom::{Axis, Vec3, norm, sub};
use crate::lab::Lab;
use crate::tools::Tool;
use crate::turned::{self, Frame, meridian, sector};

use base::turned_body;
use bench::{Bench, CLEAR, certain, shares};
use lumps::{Lump, difference, sort_lumps};
use rows::whole_turn;

pub use base::Base;
pub use rows::Places;

pub use dressup_off::Rounding;
pub use profile::{Plane, Profile, entities, tidy};

/// The same tool at several angles about the body's axis.
#[derive(Debug, Clone)]
pub struct Row {
    pub tool: Tool,
    /// Adds material (vanes) or removes it.
    pub adds: bool,
    /// Where it is, from the tool's own place.
    pub places: Places,
    /// The share of a lump the tool's trial missed (0 where none measured
    /// the whole lump).
    pub miss: f64,
}

/// A lump no feature was found for.
#[derive(Debug, Clone)]
pub struct Rest {
    pub adds: bool,
    pub center: Vec3,
    pub volume: f64,
    pub faces: usize,
}

#[derive(Debug, Clone)]
pub struct Plan {
    pub base: Base,
    pub rows: Vec<Row>,
    pub rest: Vec<Rest>,
    /// The roundings taken off first: faces of the body and the radius.
    pub roundings: Vec<Rounding>,
    pub volume: f64,
}

impl Plan {
    pub fn unrecognised(&self) -> f64 {
        self.rest.iter().map(|r| r.volume).sum()
    }
    /// How much there is to draw: the curves of the rows' tools.
    pub fn cost(&self) -> usize {
        self.rows.iter().map(|r| r.tool.kind().cost()).sum()
    }
    /// Explains more of the body, or as much in a simpler way.
    pub fn better(&self, o: &Self) -> bool {
        let same = 1e-3 * self.volume;
        let (a, b) = (self.unrecognised(), o.unrecognised());
        if (a - b).abs() < same {
            self.cost() < o.cost()
        } else {
            a < b
        }
    }
}

/// The plan of a body about one axis. `keep`: its roundings stay on it,
/// for the tools to hold them in their profiles.
pub fn plan(lab: &mut Lab, body: &str, axis: Axis, keep: bool) -> Result<Plan, String> {
    let start = lab.mark();
    let result = plan_inner(lab, body, axis, keep);
    lab.back(start)?;
    result
}

/// Why a body is not read along a direction with its roundings off: none
/// came off, so it is the body that was read with them on.
pub const AS_KEPT: &str = "no rounding came off: the body is as it was read with them on";

/// The plan of a body that is a profile pushed along a direction. With
/// `keep` first: without it a body that has no rounding to take off is
/// not read again ([`AS_KEPT`]).
pub fn plan_along(lab: &mut Lab, body: &str, d: Vec3, keep: bool) -> Result<Plan, String> {
    let start = lab.mark();
    let result = plan_along_inner(lab, body, d, keep);
    lab.back(start)?;
    result
}

pub fn plan_inner(lab: &mut Lab, body: &str, axis: Axis, keep: bool) -> Result<Plan, String> {
    let frame = Frame::new(axis);
    let mut shape = lab.shape(body)?;

    // Roundings off first: the walls then meet in the edges of the
    // features that made them.
    let roundings = if keep {
        Vec::new()
    } else {
        lab.phase("plan.roundings", |lab| {
            dressup_off::take_off(lab, body, &mut shape, &axis)
        })?
    };

    lab.phase("plan.trace", |lab| lab.trace(body, &mut shape, &axis))?;
    let volume = lab.volume(body)?;
    let span = sector(&shape, &frame);
    let planes: Vec<(Vec3, Vec3)> = match span {
        None => Vec::new(),
        Some((a, b)) => [a, b]
            .iter()
            .map(|t| (axis.origin, frame.turned(*t).side()))
            .collect(),
    };
    let (lo, hi) = shape.bounds();
    let size = norm(sub(hi, lo));
    let mut curves: Vec<Segment> = shape
        .faces
        .iter()
        .filter_map(|f| meridian(&shape, f, &axis))
        .flatten()
        .collect();
    if curves.is_empty() {
        return Err("no turned faces".to_owned());
    }
    let ends = curves
        .iter()
        .flat_map(|c| [c.a[0], c.b[0]])
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), s| {
            (l.min(s), h.max(s))
        });
    curves.push(Segment::line([ends.0, 0.0], [ends.1, 0.0]));
    let arrangement = Arrangement::closed(curves, 0.25 * size);
    if arrangement.areas.is_empty() {
        return Err("the turned faces enclose nothing".to_owned());
    }
    let (turned_frame, angle) = match span {
        Some((a, b)) => (frame.turned(a), Some(b - a)),
        None => (frame, None),
    };
    let known: Vec<Free<P2>> = shape
        .edges
        .iter()
        .filter_map(|e| {
            e.free
                .as_ref()
                .filter(|f| turned::in_meridian(&f.points, &axis))
        })
        .map(|f| f.map(&|p| axis.sr(p)))
        .collect();
    let mut rings = Vec::new();
    let shares = lab.phase("plan.shares", |lab| {
        shares(
            lab,
            body,
            &turned_frame,
            angle,
            &arrangement,
            &known,
            &mut rings,
        )
    })?;
    for (a, share) in arrangement.areas.iter().zip(&shares) {
        crate::convert::trace(&format!(
            "  area {:.4} mm2 at {:.3?}: {share:.6}",
            a.area, a.inside
        ));
    }
    let some: Vec<usize> = (0..shares.len()).filter(|&i| shares[i] > 1e-4).collect();
    let mixed: Vec<usize> = some
        .iter()
        .copied()
        .filter(|&i| shares[i] < 1.0 - 1e-5)
        .collect();
    // Mostly material: holes in the base; mostly none: vanes on it. The
    // other way round when that leaves less unexplained.
    let mut best: Option<Plan> = None;
    // The areas tried as the base: another limit often gives the same.
    let mut tried: Vec<Vec<usize>> = Vec::new();
    for limit in [0.5, 0.0, 1.0] {
        if limit != 0.5 && mixed.is_empty() {
            break;
        }
        let filled: Vec<usize> = some
            .iter()
            .copied()
            .filter(|&i| shares[i] >= 1.0 - 1e-5 || shares[i] >= limit)
            .collect();
        if filled.is_empty() || tried.contains(&filled) {
            continue;
        }
        tried.push(filled.clone());
        let mark = lab.mark();
        let read = |lab: &mut Lab| {
            attempt(
                lab,
                body,
                &frame,
                &turned_frame,
                angle,
                span,
                &planes,
                &arrangement,
                &known,
                &filled,
                &mixed,
                size,
                certain(&shares, &rings, &filled),
            )
        };
        // A plan that explains the whole body is there: another base is
        // only taken if it explains as much with less ([`Plan::better`]),
        // so its reading ends as soon as it leaves more, and it is read
        // with plain tools only.
        let whole = best
            .as_ref()
            .filter(|b| b.unrecognised() < 1e-4 * volume)
            .map(|b| b.unrecognised() + 1e-3 * volume);
        let attempt = match whole {
            Some(left) => lab.only_simpler(left, read),
            None => read(lab),
        };
        lab.back(mark)?;
        if let Ok(mut plan) = attempt {
            plan.volume = volume;
            plan.roundings = roundings.clone();
            crate::convert::trace(&format!(
                "  filled from {limit}: {} rows, cost {}, {:.4} left: {:?}",
                plan.rows.len(),
                plan.cost(),
                plan.unrecognised(),
                plan.rest
                    .iter()
                    .take(4)
                    .map(|r| (r.adds, r.faces, r.volume, r.center))
                    .collect::<Vec<_>>()
            ));
            let good = plan.unrecognised() < 1e-4 * volume && plan.cost() < 12;
            if best.as_ref().is_none_or(|b| plan.better(b)) {
                best = Some(plan);
            }
            if good || lab.out_of_time() {
                break;
            }
        } else {
            if let Err(e) = &attempt {
                crate::convert::trace(&format!("  filled from {limit}: {e}"));
            }
            if lab.out_of_time() {
                break;
            }
        }
    }
    best.ok_or_else(|| "no base could be made".to_owned())
}

#[allow(clippy::too_many_arguments)]
pub fn attempt(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    turned_frame: &Frame,
    angle: Option<f64>,
    span: Option<(f64, f64)>,
    planes: &[(Vec3, Vec3)],
    arrangement: &Arrangement,
    known: &[Free<P2>],
    filled: &[usize],
    mixed: &[usize],
    size: f64,
    // What is known of the body beside this base ([`certain`]).
    sure: [f64; 2],
) -> Result<Plan, String> {
    let base = Profile::of(arrangement, filled, known);
    let mut plan = Plan {
        base: Base::Turned {
            frame: *frame,
            sector: span,
            profile: base.clone(),
        },
        rows: Vec::new(),
        rest: Vec::new(),
        roundings: Vec::new(),
        volume: 0.0,
    };
    let base_body = turned_body(lab, turned_frame, &base, angle)?;
    // The base a little larger and a little smaller: what the body has
    // outside the one and lacks inside the other.
    let mut clear: [Option<Vec<String>>; 2] = [None, None];
    for (k, d) in [(0, CLEAR), (1, -CLEAR)] {
        if let Some(p) = Profile::of(arrangement, filled, &[]).grown(d) {
            let mark = lab.mark();
            match turned_body(lab, turned_frame, &p, angle) {
                Ok(b) => clear[k] = Some(b),
                Err(_) => lab.back(mark)?,
            }
        }
    }
    let wedge = match angle {
        None => None,
        Some(a) => {
            let (l, h) = arrangement
                .segments
                .iter()
                .flat_map(|s| [s.a[0], s.b[0]])
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), s| {
                    (l.min(s), h.max(s))
                });
            let (l, h, r) = (l - size, h + size, 2.0 * size);
            let corners = [[l, 0.0], [h, 0.0], [h, r], [l, r]];
            let outline = Profile {
                curves: (0..4)
                    .map(|i| Segment::line(corners[i], corners[(i + 1) % 4]))
                    .collect(),
                inside: vec![[0.5 * (l + h), 0.5 * r]],
                ..Profile::default()
            };
            turned_body(lab, turned_frame, &outline, Some(a))?.pop()
        }
    };
    let ring = |adds: bool| {
        let areas: Vec<usize> = mixed
            .iter()
            .copied()
            .filter(|i| filled.contains(i) != adds)
            .collect();
        Profile::of(arrangement, &areas, known)
    };
    let stage = Stage {
        body,
        base: &base_body,
        clear: &clear,
        wedge,
        frame,
        size,
        planes,
        span,
    };
    lumps_beside(lab, &stage, &ring, &mut plan, sure)?;
    Ok(plan)
}

/// The body and a base of it, as trial bodies, while the rows are found.
pub struct Stage<'s> {
    pub body: &'s str,
    pub base: &'s [String],
    /// The base a little larger and a little smaller.
    pub clear: &'s [Option<Vec<String>>; 2],
    /// All there is between a sector's planes.
    pub wedge: Option<String>,
    pub frame: &'s Frame,
    pub size: f64,
    /// A sector's planes and where it starts and ends.
    pub planes: &'s [(Vec3, Vec3)],
    pub span: Option<(f64, f64)>,
}

/// What the body has beside the base and what the base has too much, in
/// lumps, and the rows of tools that make them. `ring`: the areas the
/// lumps that add (true) or remove are in, for tools kept to them.
pub fn lumps_to_rows(
    lab: &mut Lab,
    stage: &Stage,
    ring: &dyn Fn(bool) -> Profile,
    plan: &mut Plan,
) -> Result<(), String> {
    lumps_beside(lab, stage, ring, plan, [0.0; 2])
}

/// [`lumps_to_rows`] where some is known of what the body has beside
/// the base. `sure`: the least volume the body has outside the larger
/// base, and the least the smaller base has that the body has not
/// ([`bench::certain`]). Either is only asked whether there is any: where
/// that is certain the boolean of the base and the whole body that would
/// measure it is left out.
fn lumps_beside(
    lab: &mut Lab,
    stage: &Stage,
    ring: &dyn Fn(bool) -> Profile,
    plan: &mut Plan,
    sure: [f64; 2],
) -> Result<(), String> {
    let Stage {
        body,
        base: base_body,
        clear,
        frame,
        size,
        planes,
        span,
        ..
    } = *stage;
    let axis = &frame.axis;
    let whole = lab.volume(body)?;
    let mut beside = [f64::INFINITY; 2];
    for (k, b) in clear.iter().enumerate() {
        // A hundred times what counts as none: no rounding of a volume
        // makes that nothing.
        if sure[k] > 1e-5 * whole {
            beside[k] = sure[k];
            continue;
        }
        if let Some(b) = b {
            let own = if k == 0 { whole } else { lab.volumes(b)? };
            if let Ok(shared) = lab.interference(b, body) {
                beside[k] = own - shared;
            }
        }
    }
    let start = lab.mark();
    // The bodies of tools that make a lump and more.
    let mut over: (Vec<String>, Vec<refine::Patch>) = Default::default();
    let mut joined_base = false;
    // The mark and the plan before such tools were looked for.
    let mut refined: Option<(usize, Vec<Row>, Vec<Rest>)> = None;
    for adds in [true, false] {
        if beside[usize::from(!adds)] < 1e-7 * whole && over.0.is_empty() {
            continue;
        }
        let source = [body.to_owned()];
        let mut found: Result<(Vec<Lump>, Vec<String>), String> = Err("no base".to_owned());
        // What the filling tools made too much is on the base now.
        let filled: Vec<String> = if joined_base {
            base_body.to_vec()
        } else {
            base_body.iter().chain(&over.0).cloned().collect()
        };
        let plain = [Some(base_body), clear[usize::from(!adds)].as_deref()];
        let bases = if over.0.is_empty() || adds {
            plain.to_vec()
        } else {
            vec![Some(&filled[..]), plain[0], plain[1]]
        };
        for (k, base) in bases.into_iter().flatten().enumerate() {
            // The lumps could not be read with the tools on the base: the
            // plan as it was without them, and the base alone.
            if k == 1
                && let Some((mark, rows, rest)) = refined.take()
            {
                lab.back(mark)?;
                plan.rows = rows;
                plan.rest = rest;
                over = Default::default();
                if beside[usize::from(!adds)] < 1e-7 * whole {
                    found = Ok((Vec::new(), base.to_vec()));
                    break;
                }
            }
            let mark = lab.mark();
            let lumps = lab.phase("plan.lumps", |lab| {
                if adds {
                    difference(lab, &source, base)
                } else {
                    difference(lab, base, &source)
                }
            });
            let lumps = lumps.and_then(|mut lumps| {
                lumps::read(lab, &mut lumps, axis, planes)?;
                Ok(lumps)
            });
            lab.back(mark)?;
            found = lumps.map(|l| (l, base.to_vec()));
            match &found {
                Ok(_) => break,
                Err(e) => crate::convert::trace(&format!("  lumps: {e}")),
            }
        }
        let (lumps, base) = found?;
        let bench = Bench {
            body: vec![body.to_owned()],
            base,
            wedge: stage.wedge.clone(),
            adds,
            form: plan.base.clone(),
            frame: *frame,
            ring: ring(adds),
            size,
            over: over.1.clone(),
        };
        let all = lumps.clone();
        let before = (plan.rest.len(), plan.rows.len());
        // Equal lumps that are no turn of one another (mirrored ones) are
        // no row: each kind is sorted apart.
        for kind in refine::kinds(lumps, axis) {
            lab.phase("plan.tools", |lab| {
                sort_lumps(lab, &bench, kind, planes, span, plan)
            })?;
        }
        if adds && plan.rest.len() > before.0 {
            let (mark, rows, rest) = (lab.mark(), plan.rows.clone(), plan.rest.clone());
            let made = lab.phase("plan.refine", |lab| {
                let bodies = fill_lumps(lab, &bench, &all, before, plan)?;
                let mut patches = Vec::new();
                for b in &bodies {
                    patches.extend(refine::patches(&lab.shape(b)?));
                }
                Ok::<_, String>((bodies, patches))
            });
            match made {
                Ok(made) if !made.0.is_empty() => {
                    over = made;
                    refined = Some((mark, rows, rest));
                    // One body with the base, where they join.
                    if base_body.len() == 1 {
                        let mark = lab.mark();
                        let joined = lab.feature(
                            "",
                            serde_json::json!({"type": "combine", "target": base_body[0], "tools": over.0,
                                "operation": "join", "keep_tools": true}),
                        );
                        match joined.and_then(|_| lab.volume(&base_body[0])) {
                            Ok(_) => joined_base = true,
                            Err(_) => lab.back(mark)?,
                        }
                    }
                }
                _ => {
                    lab.back(mark)?;
                    plan.rows = rows;
                    plan.rest = rest;
                }
            }
        }
    }
    lab.back(start)?;
    for row in &mut plan.rows {
        whole_turn(row.places.angles_mut(), span.map(|(a, b)| b - a));
    }
    rows::merge(plan);
    Ok(())
}

/// The tools of this stage that make a lump and more, as bodies at all
/// their places (the caller undoes them): tools kept although they missed
/// some of their lump, where they hold all of it; and, for lumps that
/// stayed whole without a tool, prisms that hold more than the lump, with
/// their rows. `rests`, `rows`: how many the plan had before the stage.
fn fill_lumps(
    lab: &mut Lab,
    bench: &Bench,
    lumps: &[Lump],
    (rests, rows): (usize, usize),
    plan: &mut Plan,
) -> Result<Vec<String>, String> {
    let mut bodies = Vec::new();
    let lump_of = |r: &Rest| lumps.iter().find(|l| norm(sub(l.center, r.center)) < 1e-9);
    // Rows that missed some.
    let mut gone: Vec<Vec3> = Vec::new();
    for row in plan.rows[rows..]
        .iter()
        .filter(|r| r.adds && r.miss >= 0.01)
    {
        let theirs: Vec<&Lump> = plan.rest[rests..]
            .iter()
            .filter(|r| !gone.iter().any(|c| norm(sub(*c, r.center)) < 1e-9))
            .filter_map(|r| {
                lump_of(r).filter(|l| (r.volume - row.miss * l.volume).abs() < 1e-6 * l.volume)
            })
            .collect();
        let Some(first) = theirs.first() else {
            continue;
        };
        if !bench.makes_more(lab, &row.tool, first) {
            continue;
        }
        // Only a plain ring is turned to: these rows are not merged yet.
        let Places::Ring { angles } = &row.places else {
            continue;
        };
        let zero = bench.frame.angle(first.center);
        for l in theirs {
            let turn = bench.frame.angle(l.center) - zero;
            if angles.iter().any(|a| rows::near(*a, turn)) {
                bodies.extend(bench.trial_at(lab, &row.tool, turn)?);
                gone.push(l.center);
            }
        }
    }
    let mut k = 0;
    plan.rest.retain(|r| {
        k += 1;
        k <= rests || !gone.iter().any(|c| norm(sub(*c, r.center)) < 1e-9)
    });
    // Lumps without a tool.
    let mut tools: Vec<(Tool, Vec<f64>, Vec3, f64)> = Vec::new();
    let mut failed: Vec<(Vec3, f64)> = Vec::new();
    let mut k = rests;
    while k < plan.rest.len() {
        let r = &plan.rest[k];
        let lump = lump_of(r).filter(|l| (l.volume - r.volume).abs() < 1e-9 * l.volume);
        let Some(lump) = lump else {
            k += 1;
            continue;
        };
        // The same tool at another angle, or one of its own. A lump like
        // one that no prism held is not tried again, and no more than a
        // few kinds are tried at all: each trial is a boolean of the body.
        let like = |c: &Vec3, v: f64| {
            (v - lump.volume).abs() < 2e-4 * lump.volume
                && crate::arrangement::dist(
                    bench.frame.axis.sr(*c),
                    bench.frame.axis.sr(lump.center),
                ) < 5.0 * crate::geom::LINEAR
        };
        let mut made = false;
        if !failed.iter().any(|(c, v)| like(c, *v)) && failed.len() < 6 {
            for (tool, turns, first, volume) in &mut tools {
                if !like(first, *volume) {
                    continue;
                }
                let turn = bench.frame.angle(lump.center) - bench.frame.angle(*first);
                if bench.filled_again(lab, tool, turn, lump) {
                    turns.push(turn);
                    made = true;
                    break;
                }
            }
            if !made {
                match bench.filled(lab, lump) {
                    Some(tool) => {
                        tools.push((tool, vec![0.0], lump.center, lump.volume));
                        made = true;
                    }
                    None => failed.push((lump.center, lump.volume)),
                }
            }
        }
        if made {
            plan.rest.remove(k);
        } else {
            k += 1;
        }
    }
    for (tool, turns, _, _) in tools {
        for t in &turns {
            let Tool::Prism(p) = &tool else { continue };
            let at = Tool::Prism(Box::new(refine::turned(p, bench.frame.axis.dir, *t)));
            bodies.extend(at.kind().trial_on(lab, &bench.form)?);
        }
        plan.rows.push(Row {
            tool,
            adds: true,
            places: Places::Ring { angles: turns },
            miss: 0.0,
        });
    }
    Ok(bodies)
}

pub fn plan_along_inner(lab: &mut Lab, body: &str, d: Vec3, keep: bool) -> Result<Plan, String> {
    let d = crate::geom::unit(d);
    let mut shape = lab.shape(body)?;
    let (lo, hi) = shape.bounds();
    let size = norm(sub(hi, lo));
    // What is no part of the outline comes off as about an axis: the
    // line along the direction through the middle of the body.
    let middle = Axis::new(crate::geom::mul(crate::geom::add(lo, hi), 0.5), d);
    let roundings = if keep {
        Vec::new()
    } else {
        let off = lab.phase("plan.roundings", |lab| {
            dressup_off::take_off(lab, body, &mut shape, &middle)
        })?;
        if off.is_empty() {
            return Err(AS_KEPT.to_owned());
        }
        off
    };
    lab.phase("plan.trace", |lab| lab.trace(body, &mut shape, &middle))?;
    let volume = lab.volume(body)?;
    let (frame, curves, known, (from, to)) = base::extruded_frame(&shape, d)
        .ok_or_else(|| "a wall along the direction has no end across it".to_owned())?;
    if curves.is_empty() || to - from < 10.0 * crate::geom::LINEAR {
        return Err("no walls along the direction".to_owned());
    }
    let arrangement = Arrangement::closed(curves, 0.25 * size);
    if arrangement.areas.is_empty() {
        return Err("the walls along the direction enclose nothing".to_owned());
    }
    let shares = lab.phase("plan.shares", |lab| {
        base::extruded_shares(lab, body, &frame, (from, to), &arrangement, &known)
    })?;
    for (a, share) in arrangement.areas.iter().zip(&shares) {
        crate::convert::trace(&format!(
            "  area {:.4} mm2 at {:.3?}: {share:.6}",
            a.area, a.inside
        ));
    }
    let some: Vec<usize> = (0..shares.len()).filter(|&i| shares[i] > 1e-4).collect();
    let mixed = some.iter().any(|&i| shares[i] < 1.0 - 1e-5);
    let mut best: Option<Plan> = None;
    // The areas the body fills from end to end hold little of it (pins
    // on a plate, seen along the pins): they are no base. The base is
    // the whole footprint as far as its largest area is filled, from the
    // end it is filled at, and what goes on beyond it are features.
    let length = to - from;
    let through: f64 = some
        .iter()
        .filter(|&&i| shares[i] >= 1.0 - 1e-5)
        .map(|&i| arrangement.areas[i].area * length)
        .sum();
    let widest = some
        .iter()
        .copied()
        .filter(|&i| shares[i] < 1.0 - 1e-5)
        .max_by(|&a, &b| {
            arrangement.areas[a]
                .area
                .total_cmp(&arrangement.areas[b].area)
        });
    if let Some(widest) = widest
        && through < 0.5 * volume
        && shares[widest] * arrangement.areas[widest].area * length > 0.5 * volume
    {
        // Its end is a flat face of the body square to the direction:
        // the measured share is a little short of it.
        let level = |at: f64| {
            shape
                .faces
                .iter()
                .filter_map(|f| match f.surface {
                    crate::geom::Surface::Plane { origin, normal }
                        if norm(crate::geom::cross(normal, d)) < crate::geom::ANGULAR =>
                    {
                        Some(crate::geom::dot(sub(origin, frame.axis.origin), d))
                    }
                    _ => None,
                })
                .min_by(|a, b| (a - at).abs().total_cmp(&(b - at).abs()))
                .filter(|t| (t - at).abs() < 0.01 * length)
                .unwrap_or(at)
        };
        let thick = shares[widest] * length;
        let mut spans: Vec<(f64, f64)> = Vec::new();
        for (lo, hi) in [(from, level(from + thick)), (level(to - thick), to)] {
            let filled = lab.phase("plan.shares", |lab| {
                base::extruded_share(lab, body, &frame, (lo, hi), &arrangement, &known, widest)
            })?;
            if filled >= 1.0 - 1e-4 {
                spans.push((lo, hi));
                break;
            }
        }
        // Not filled from an end of the body: between the flat faces
        // across the direction (those of a tenth of the area or more:
        // where the body's section changes), the stretch from the first
        // part that is mostly material to the last.
        if spans.is_empty() {
            let least = 0.1 * arrangement.areas[widest].area;
            let mut cuts = vec![from];
            cuts.extend(
                base::levels(&shape, &frame, least)
                    .into_iter()
                    .filter(|t| *t > from + CLEAR && *t < to - CLEAR),
            );
            cuts.push(to);
            if (3..=9).contains(&cuts.len()) {
                let mut filled = Vec::new();
                for w in cuts.windows(2) {
                    filled.push(lab.phase("plan.shares", |lab| {
                        base::extruded_share(
                            lab,
                            body,
                            &frame,
                            (w[0], w[1]),
                            &arrangement,
                            &known,
                            widest,
                        )
                    })?);
                }
                crate::convert::trace(&format!(
                    "  along {d:.3?} the widest area is filled {filled:.4?} between {cuts:.3?}"
                ));
                spans.extend(base::stretch(&cuts, &filled));
            }
        }
        if let Some((lo, hi)) = spans.first().copied() {
            let mark = lab.mark();
            let attempt = attempt_along(
                lab,
                body,
                &frame,
                (lo, hi),
                &arrangement,
                &known,
                &some,
                size,
            );
            lab.back(mark)?;
            match attempt {
                Ok(mut plan) => {
                    plan.volume = volume;
                    plan.roundings = roundings.clone();
                    crate::convert::trace(&format!(
                        "  pushed along {d:.3?} from {lo:.3} to {hi:.3}, the whole footprint: {} rows, cost {}, {:.4} left",
                        plan.rows.len(),
                        plan.cost(),
                        plan.unrecognised(),
                    ));
                    if plan.unrecognised() < 1e-4 * volume {
                        return Ok(plan);
                    }
                    best = Some(plan);
                }
                Err(e) => crate::convert::trace(&format!(
                    "  pushed along {d:.3?} from {lo:.3} to {hi:.3}: {e}"
                )),
            }
        }
    }
    // The areas tried as the base: another limit often gives the same.
    let mut tried: Vec<Vec<usize>> = Vec::new();
    for limit in [0.5, 0.0, 1.0] {
        if limit != 0.5 && !mixed {
            break;
        }
        let filled: Vec<usize> = some
            .iter()
            .copied()
            .filter(|&i| shares[i] >= 1.0 - 1e-5 || shares[i] >= limit)
            .collect();
        if filled.is_empty() || tried.contains(&filled) {
            continue;
        }
        tried.push(filled.clone());
        let mark = lab.mark();
        let attempt = attempt_along(
            lab,
            body,
            &frame,
            (from, to),
            &arrangement,
            &known,
            &filled,
            size,
        );
        lab.back(mark)?;
        match attempt {
            Ok(mut plan) => {
                plan.volume = volume;
                plan.roundings = roundings.clone();
                crate::convert::trace(&format!(
                    "  pushed along {d:.3?}, filled from {limit}: {} rows, cost {}, {:.4} left",
                    plan.rows.len(),
                    plan.cost(),
                    plan.unrecognised(),
                ));
                let good = plan.unrecognised() < 1e-4 * volume && plan.cost() < 12;
                if best.as_ref().is_none_or(|b| plan.better(b)) {
                    best = Some(plan);
                }
                if good {
                    break;
                }
            }
            Err(e) => crate::convert::trace(&format!("  pushed along {d:.3?}: {e}")),
        }
    }
    best.ok_or_else(|| "no base could be made".to_owned())
}

#[allow(clippy::too_many_arguments)]
pub fn attempt_along(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    (from, to): (f64, f64),
    arrangement: &Arrangement,
    known: &[Free<P2>],
    filled: &[usize],
    size: f64,
) -> Result<Plan, String> {
    let plane = frame.cross_plane();
    let profile = Profile::of(arrangement, filled, known);
    let mut plan = Plan {
        base: Base::Extruded {
            frame: *frame,
            profile: profile.clone(),
            from,
            to,
        },
        rows: Vec::new(),
        rest: Vec::new(),
        roundings: Vec::new(),
        volume: 0.0,
    };
    let base_body = base::extruded_body(lab, &plane, &profile, from, to)?;
    // A little larger and a little smaller, its ends too.
    let mut clear: [Option<Vec<String>>; 2] = [None, None];
    for (k, d) in [(0, CLEAR), (1, -CLEAR)] {
        if let Some(p) = Profile::of(arrangement, filled, &[]).grown(d) {
            let mark = lab.mark();
            match base::extruded_body(lab, &plane, &p, from - d, to + d) {
                Ok(b) => clear[k] = Some(b),
                Err(_) => lab.back(mark)?,
            }
        }
    }
    let stage = Stage {
        body,
        base: &base_body,
        clear: &clear,
        wedge: None,
        frame,
        size,
        planes: &[],
        span: None,
    };
    lumps_to_rows(lab, &stage, &|_| Profile::default(), &mut plan)?;
    Ok(plan)
}
