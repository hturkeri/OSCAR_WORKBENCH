// SPDX-License-Identifier: MIT
//! Where the tools of a row are: angles about the axis.

use std::f64::consts::TAU;

use super::{Plan, Row};
use crate::arrangement::dist;
use crate::geom::{ANGULAR, Axis, LINEAR, Vec3, add, mul, norm, sub, turn, unit};
use crate::tools::Tool;
use crate::turned::Frame;

/// Where the tools of a row are.
#[derive(Debug, Clone)]
pub enum Places {
    /// At angles about the base's axis, from the tool's own place.
    Ring { angles: Vec<f64> },
    /// Rings one after another along the axis, `pitch` apart, the tool's
    /// own the first: every other one turned on by the share `stagger` of
    /// the angle between two places.
    /// `skipped`: the places there are none at, as (ring, place round the
    /// axis), never the first of both.
    Field {
        angles: Vec<f64>,
        rows: usize,
        pitch: f64,
        stagger: f64,
        skipped: Vec<(usize, usize)>,
        /// Such rows side by side, across the tool's plane through the
        /// axis: how many and how far apart (one: `(1, 0.0)`). Only of a
        /// row with one place round the axis, on a pushed base: a grid.
        beside: (usize, f64),
    },
    /// Round an axis of its own (a seat's) at the angles `inner` about it,
    /// and all of that at the angles about the base's axis.
    Around {
        angles: Vec<f64>,
        axis: Axis,
        inner: Vec<f64>,
    },
    /// On a grid across the axis, the tool's own place one of it: `nu`
    /// places `u` apart and `nv` places `v` apart, to both sides of the
    /// tool's own; `missing` are the pattern's elements there are none at.
    /// `angles` is the tool's own place alone.
    Grid {
        angles: Vec<f64>,
        u: Vec3,
        v: Vec3,
        nu: usize,
        nv: usize,
        missing: Vec<usize>,
    },
}

impl Places {
    /// How many places.
    pub fn count(&self) -> usize {
        match self {
            Places::Ring { angles } => angles.len(),
            Places::Field {
                angles,
                rows,
                skipped,
                beside,
                ..
            } => angles.len() * rows * beside.0 - skipped.len(),
            Places::Around { angles, inner, .. } => angles.len() * inner.len(),
            Places::Grid {
                nu, nv, missing, ..
            } => nu * nv - missing.len(),
        }
    }
    /// The angles about the base's axis.
    pub fn angles(&self) -> &Vec<f64> {
        match self {
            Places::Ring { angles }
            | Places::Field { angles, .. }
            | Places::Around { angles, .. }
            | Places::Grid { angles, .. } => angles,
        }
    }
    pub fn angles_mut(&mut self) -> &mut Vec<f64> {
        match self {
            Places::Ring { angles }
            | Places::Field { angles, .. }
            | Places::Around { angles, .. }
            | Places::Grid { angles, .. } => angles,
        }
    }
}

/// Rows that belong together as one: fields of rows, patterns of patterns.
/// Compares tools that were already accepted, so it costs no trial; the
/// check of the whole body covers it.
pub fn merge(plan: &mut Plan) {
    split_plane(plan);
    drillings(plan);
    fields(plan);
    side_by_side(plan);
    let frame = plan.base.frame();
    around(plan, &frame);
    grids(plan, &frame);
}

/// Whether a line stands square on one of a sector's two planes:
/// `dir` is the line's direction, the planes are through the axis at the
/// angles `from` and `to` of the frame.
pub fn square_to_sector(frame: &Frame, dir: Vec3, (from, to): (f64, f64)) -> bool {
    let d = unit(dir);
    [from, to].iter().any(|a| {
        let n = frame.turned(*a).side();
        norm(crate::geom::cross(d, n)) < ANGULAR
    })
}

/// Whether an angle about the axis lies in a sector, its ends included.
pub fn in_sector(a: f64, (from, to): (f64, f64)) -> bool {
    (a - from).rem_euclid(TAU) <= (to - from) + 1e-6 || (a - from).rem_euclid(TAU) >= TAU - 1e-6
}

/// Holes drilled square to a sector's plane (the bolt holes of a split
/// line) are of the cut, not of the ring: a place of theirs that the
/// whole turn added outside the sector is none. What is left is a row
/// along the axis, without a count round it.
fn split_plane(plan: &mut Plan) {
    let super::Base::Turned {
        frame,
        sector: Some(span),
        ..
    } = &plan.base
    else {
        return;
    };
    let (frame, span) = (*frame, *span);
    for row in &mut plan.rows {
        let hole = match &row.tool {
            Tool::Hole(h) => *h,
            Tool::Bore(b) => b.line,
            _ => continue,
        };
        let (o, d) = hole.line(&frame);
        if !square_to_sector(&frame, d, span) {
            continue;
        }
        let middle = add(o, mul(d, 0.5 * (hole.from + hole.to)));
        let at = frame.angle(middle);
        let Places::Ring { angles } = &mut row.places else {
            continue;
        };
        if angles.iter().any(|a| in_sector(at + a, span)) {
            angles.retain(|a| in_sector(at + a, span));
        }
    }
}

/// Whether a hole's line crosses the body's axis squarely and the hole
/// lies on one side of it: turned half round it is the same line.
pub fn radial(h: &crate::tools::Hole) -> bool {
    h.offset.abs() < LINEAR
        && h.dir[0].abs() < ANGULAR
        && h.foot[1].abs() < LINEAR
        && h.from > 0.0
        && h.to > h.from
}

/// Whether nothing of a turned outline lies where a drilling of the
/// diameter `d` square through the axis at `s` along it runs between
/// its two openings, which are `from` off the axis: no curve of the
/// outline enters that stretch of the meridian plane and it is not
/// material. Then one drilling through is the same solid as two holes
/// from both sides.
pub fn open_between(profile: &super::Profile, s: f64, d: f64, from: f64) -> bool {
    let (half, top) = (0.5 * d, from.hypot(0.5 * d));
    let within = |p: [f64; 2]| (p[0] - s).abs() < half - LINEAR && p[1].abs() < top - LINEAR;
    let enters = profile
        .curves
        .iter()
        .any(|c| (0..=32).any(|k| within(c.at(f64::from(k) / 32.0))));
    !enters && super::motif::in_material(profile, [s, 0.5 * top]) == Some(false)
}

/// Radial holes that are drillings through the axis: a ring of an even
/// number of holes whose lines cross the axis squarely, with nothing of
/// the base between each two opposite ones (they open into a bore), is
/// half as many drillings through, each from one side out of the
/// other. Of two readings that are the same solid the one with fewer
/// features is taken, where a drill would do it so (`drilled`). The
/// check of the whole body covers it.
fn drillings(plan: &mut Plan) {
    let super::Base::Turned { profile, .. } = &plan.base else {
        return;
    };
    let profile = profile.clone();
    let axis = plan.base.frame().axis;
    // Material a row adds near the axis could stand in the way.
    let added: Vec<[f64; 2]> = plan
        .rows
        .iter()
        .filter(|r| r.adds)
        .map(|r| r.tool.kind().place(&axis))
        .collect();
    for row in &mut plan.rows {
        let (Tool::Hole(h), Places::Ring { angles }, false) =
            (&mut row.tool, &mut row.places, row.adds)
        else {
            continue;
        };
        let Some((first, n)) = full_run(angles) else {
            continue;
        };
        let top = h.from.hypot(0.5 * h.diameter);
        let free = !added
            .iter()
            .any(|p| p[1].abs() < top && (p[0] - h.foot[0]).abs() < h.diameter);
        if n < 2
            || !n.is_multiple_of(2)
            || !radial(h)
            || !drilled(h.from, h.to)
            || !free
            || !open_between(&profile, h.foot[0], h.diameter, h.from)
        {
            continue;
        }
        h.from = -h.to;
        *angles = (0..n / 2)
            .map(|k| first + TAU * k as f64 / n as f64)
            .collect();
    }
}

/// Whether a hole from `from` to `to` off the axis is one pass of a
/// drill with the hole opposite: the two walls it cuts are together at
/// least as long as the open bore it crosses between them. The holes in
/// a thin liner, far apart across the chamber, are each a hole of their
/// own; the cross holes of a stem with a narrow bore are drillings.
pub fn drilled(from: f64, to: f64) -> bool {
    from >= 0.0 && to - from >= from
}

/// The angles of lines through the axis that lie evenly round it: the
/// first and how many, where `count` angles are half a turn over
/// `count` apart, two or more.
pub fn half_turn(angles: &[f64]) -> Option<(f64, usize)> {
    let n = angles.len();
    if n < 2 {
        return None;
    }
    let step = 0.5 * TAU / n as f64;
    angles.iter().copied().find_map(|first| {
        (0..n)
            .all(|k| angles.iter().any(|a| near(*a, first + step * k as f64)))
            .then_some((first, n))
    })
}

/// The angle of a row's first place and how many it has, where they are
/// one run of equal pitch round the whole turn.
fn full_run(angles: &[f64]) -> Option<(f64, usize)> {
    let n = angles.len();
    let first = angles.iter().copied().fold(f64::INFINITY, f64::min);
    (0..n)
        .all(|k| {
            angles
                .iter()
                .any(|a| near(*a, first + TAU * k as f64 / n as f64))
        })
        .then_some((first, n))
}

/// How far along the axis the second tool is from the first, where that
/// is all they differ in.
fn shift(a: &Tool, b: &Tool) -> Option<f64> {
    match (a, b) {
        (Tool::Hole(a), Tool::Hole(b)) => a.shifted(b),
        (Tool::Bore(a), Tool::Bore(b)) => {
            let same = a.form == b.form
                && a.inward == b.inward
                && (a.before - b.before).abs() < 0.05 * a.line.diameter
                && (a.datum - b.datum).abs() < 5.0 * LINEAR
                && (a.line.at(a.entry)[1] - b.line.at(b.entry)[1]).abs() < 5.0 * LINEAR
                && a.points().len() == b.points().len()
                && a.points()
                    .iter()
                    .zip(b.points())
                    .all(|(p, q)| dist(*p, q) < 0.05 * a.line.diameter);
            a.line.shifted(&b.line).filter(|_| same)
        }
        _ => None,
    }
}

/// A field of rows from rows at `(place along the axis, first angle)`,
/// all of `count` places: the order of the rows, the pitch and the
/// stagger. None unless they are equally far apart, three or more, and
/// every other one is turned on by the same share of the pitch.
pub fn field(rows: &[(f64, f64)], count: usize) -> Option<(Vec<usize>, f64, f64)> {
    if rows.len() < 3 || count == 0 {
        return None;
    }
    let mut order: Vec<usize> = (0..rows.len()).collect();
    order.sort_by(|&a, &b| rows[a].0.total_cmp(&rows[b].0));
    let x = |k: usize| rows[order[k]].0;
    let pitch = (x(rows.len() - 1) - x(0)) / (rows.len() - 1) as f64;
    if pitch < 10.0 * LINEAR {
        return None;
    }
    let step = TAU / count as f64;
    // The share of the pitch round the axis a row is turned on from the
    // first, in [0, 1).
    let turned = |k: usize| {
        let t = ((rows[order[k]].1 - rows[order[0]].1) / step).rem_euclid(1.0);
        if t > 1.0 - 1e-3 * count as f64 / TAU {
            0.0
        } else {
            t
        }
    };
    let stagger = turned(1);
    let close = |a: f64, b: f64| {
        let d = (a - b).abs();
        d.min(1.0 - d) * step < 1e-3
    };
    for k in 0..rows.len() {
        let want = if k % 2 == 1 { stagger } else { 0.0 };
        if (x(k) - x(0) - pitch * k as f64).abs() > 5.0 * LINEAR || !close(turned(k), want) {
            return None;
        }
    }
    let stagger = if close(stagger, 0.0) { 0.0 } else { stagger };
    Some((order, pitch, stagger))
}

/// How near the two margins of a row on a length are to be equal, in mm:
/// what a value of the file is rounded to.
pub const MARGIN: f64 = 2e-5;

/// The margin a row keeps to both ends of the length it is on, where the
/// two are equal: `count` places `pitch` apart from `first`, the length
/// from `lo` to `hi`. None where the row is not centred on the length,
/// reaches past it or is one place alone.
pub fn centred(first: f64, pitch: f64, count: usize, (lo, hi): (f64, f64)) -> Option<f64> {
    if count < 2 || pitch <= 0.0 {
        return None;
    }
    let last = first + pitch * (count - 1) as f64;
    let (before, after) = (first - lo, hi - last);
    ((before - after).abs() < MARGIN && before > -MARGIN).then_some(before.max(0.0))
}

/// Whether one more place of such a row lies past the end of its length.
pub fn past_end(first: f64, pitch: f64, count: usize, hi: f64) -> bool {
    first + pitch * count as f64 > hi + MARGIN
}

/// The share of a ring's places that may be missing and it is still one
/// ring.
pub const GAPS: f64 = 0.4;

/// The places round the whole turn most of the angles are at: the first,
/// how many there would be, and which are there. None unless all the
/// angles are at such places and at most [`GAPS`] of them are missing.
pub fn lattice(angles: &[f64]) -> Option<(f64, usize, Vec<bool>)> {
    let len = angles.len();
    let first = angles.iter().copied().fold(f64::INFINITY, f64::min);
    let most = (len as f64 / (1.0 - GAPS)).floor() as usize;
    (len..=most.max(len)).find_map(|n| {
        let step = TAU / n as f64;
        let mut there = vec![false; n];
        for a in angles {
            let k = ((a - first) / step).round();
            if ((a - first) - k * step).abs() > 1e-3 {
                return None;
            }
            let k = (k as i64).rem_euclid(n as i64) as usize;
            if there[k] {
                return None;
            }
            there[k] = true;
        }
        Some((first, n, there))
    })
}

/// Rings of the same hole equally far apart along the axis become one
/// field: in step or every other one turned on, with places left out
/// where all are in step.
fn fields(plan: &mut Plan) {
    let own = |t: &Tool| match t {
        Tool::Hole(h) => h.angle,
        Tool::Bore(b) => b.line.angle,
        _ => 0.0,
    };
    let mut k = 0;
    while k < plan.rows.len() {
        let first = &plan.rows[k];
        if !matches!(first.places, Places::Ring { .. }) {
            k += 1;
            continue;
        }
        // The rows that are this one further along the axis, their angles
        // counted from this one's tool.
        let mut group: Vec<(usize, f64, Vec<f64>)> = Vec::new();
        for (i, r) in plan.rows.iter().enumerate().skip(k) {
            let Places::Ring { angles } = &r.places else {
                continue;
            };
            if r.adds != first.adds {
                continue;
            }
            if let Some(d) = shift(&first.tool, &r.tool) {
                let turn = own(&r.tool) - own(&first.tool);
                group.push((i, d, angles.iter().map(|a| a + turn).collect()));
            }
        }
        // The ring with the most places tells how many there are round.
        let found = group
            .iter()
            .max_by_key(|g| g.2.len())
            .and_then(|g| lattice(&g.2))
            .and_then(|(_, count, _)| {
                let step = TAU / count as f64;
                let mut places = Vec::new();
                for g in &group {
                    let a0 = g.2.iter().copied().fold(f64::INFINITY, f64::min);
                    let on = g.2.iter().all(|a| {
                        let t = (a - a0) / step;
                        (t - t.round()).abs() * step < 1e-3
                    });
                    if !on {
                        return None;
                    }
                    places.push((g.1, a0));
                }
                let (order, pitch, stagger) = field(&places, count)?;
                // Which places of the rings are there, from the first
                // ring's first.
                let zero = places[order[0]].1;
                let mut skipped = Vec::new();
                for (row, &g) in order.iter().enumerate() {
                    let turned = if row % 2 == 1 { stagger } else { 0.0 };
                    for e in 0..count {
                        let a = zero + (turned + e as f64) * step;
                        if !group[g].2.iter().any(|b| near(*b, a)) {
                            skipped.push((row, e));
                        }
                    }
                }
                let all = (count * group.len()) as f64;
                if skipped.len() as f64 > GAPS * all || stagger != 0.0 && !skipped.is_empty() {
                    return None;
                }
                Some((order, count, zero, pitch, stagger, skipped))
            });
        let Some((order, count, zero, pitch, stagger, skipped)) = found else {
            k += 1;
            continue;
        };
        let lead = group[order[0]].0;
        let mut row = plan.rows[lead].clone();
        row.miss = group
            .iter()
            .map(|g| plan.rows[g.0].miss)
            .fold(0.0, f64::max);
        // From the leading row's own tool again.
        let back = own(&plan.rows[k].tool) - own(&row.tool);
        row.places = Places::Field {
            angles: (0..count)
                .map(|e| zero + back + TAU * e as f64 / count as f64)
                .collect(),
            rows: group.len(),
            pitch,
            stagger,
            skipped,
            beside: (1, 0.0),
        };
        let mut gone: Vec<usize> = group.iter().map(|g| g.0).collect();
        gone.sort_unstable();
        for i in gone.into_iter().rev() {
            plan.rows.remove(i);
        }
        plan.rows.insert(k, row);
        k += 1;
    }
}

/// Equal steps from the least of the offsets, two or more: the order of
/// the offsets and the step.
pub fn equal_steps(offsets: &[f64]) -> Option<(Vec<usize>, f64)> {
    let n = offsets.len();
    if n < 2 {
        return None;
    }
    let mut order: Vec<usize> = (0..n).collect();
    order.sort_by(|&a, &b| offsets[a].total_cmp(&offsets[b]));
    let step = (offsets[order[n - 1]] - offsets[order[0]]) / (n - 1) as f64;
    if step < 10.0 * LINEAR {
        return None;
    }
    (0..n)
        .all(|k| (offsets[order[k]] - offsets[order[0]] - step * k as f64).abs() < 5.0 * LINEAR)
        .then_some((order, step))
}

/// Rows along the axis with one place round it (on a pushed base, or of
/// a split line) that are the same row side by side at equal steps
/// become one: a grid of two counts and two pitches.
fn side_by_side(plan: &mut Plan) {
    let single = |r: &Row| match (&r.tool, &r.places) {
        (
            Tool::Hole(h),
            Places::Field {
                angles,
                rows,
                pitch,
                stagger,
                skipped,
                beside: (1, _),
            },
        ) if angles.len() == 1 && *stagger == 0.0 && skipped.is_empty() => {
            Some((*h, angles[0], *rows, *pitch))
        }
        // One hole alone: a row of one.
        (Tool::Hole(h), Places::Ring { angles }) if angles.len() == 1 => {
            Some((*h, angles[0], 1, 0.0))
        }
        _ => None,
    };
    let mut k = 0;
    while k < plan.rows.len() {
        let Some((lead, turn, rows, pitch)) = single(&plan.rows[k]) else {
            k += 1;
            continue;
        };
        let slack = 0.05 * lead.diameter;
        let group: Vec<(usize, f64)> = plan
            .rows
            .iter()
            .enumerate()
            .skip(k)
            .filter(|(_, r)| r.adds == plan.rows[k].adds)
            .filter_map(|(i, r)| {
                let (h, t, n, p) = single(r)?;
                let alike = n == rows
                    && (p - pitch).abs() < 5.0 * LINEAR
                    && near(lead.angle + turn, h.angle + t)
                    && (h.diameter - lead.diameter).abs() < 2.0 * LINEAR
                    && dist(h.foot, lead.foot) < 5.0 * LINEAR
                    && dist(h.dir, lead.dir) < 5.0 * ANGULAR
                    && (h.from - lead.from).abs() < slack
                    && (h.to - lead.to).abs() < slack;
                alike.then_some((i, h.offset))
            })
            .collect();
        let offsets: Vec<f64> = group.iter().map(|g| g.1).collect();
        // Two single holes are two holes, three at equal steps a row.
        let found = equal_steps(&offsets).filter(|_| rows > 1 || group.len() >= 3);
        let Some((order, step)) = found else {
            k += 1;
            continue;
        };
        let mut row = plan.rows[group[order[0]].0].clone();
        if let Places::Ring { angles } = &row.places {
            row.places = Places::Field {
                angles: angles.clone(),
                rows: 1,
                pitch: 0.0,
                stagger: 0.0,
                skipped: Vec::new(),
                beside: (1, 0.0),
            };
        }
        row.miss = group
            .iter()
            .map(|g| plan.rows[g.0].miss)
            .fold(0.0, f64::max);
        if let Places::Field { beside, .. } = &mut row.places {
            *beside = (group.len(), step);
        }
        for (i, _) in group.iter().rev() {
            plan.rows.remove(*i);
        }
        plan.rows.insert(k, row);
        k += 1;
    }
}

/// A point and a direction turned about an axis.
fn turned_about(axis: &Axis, p: Vec3, d: Vec3, angle: f64) -> (Vec3, Vec3) {
    (
        add(axis.origin, turn(sub(p, axis.origin), axis.dir, angle)),
        turn(d, axis.dir, angle),
    )
}

/// Holes round each seat: rows of one hole whose places are the same
/// ring about the axis of each place of another row become one row, a
/// pattern about the seat's axis and that about the base's.
fn around(plan: &mut Plan, frame: &Frame) {
    let base = frame.axis;
    // The axis of a row's tool at its first place, and the angles of all.
    let seats: Vec<(usize, Axis, Vec<f64>)> = plan
        .rows
        .iter()
        .enumerate()
        .filter_map(|(i, r)| {
            let Places::Ring { angles } = &r.places else {
                return None;
            };
            let (first, n) = full_run(angles)?;
            let own = match &r.tool {
                Tool::Hole(h) => {
                    let (o, d) = h.line(frame);
                    Axis { origin: o, dir: d }
                }
                Tool::Bore(b) => {
                    let (o, d) = b.line.line(frame);
                    Axis { origin: o, dir: d }
                }
                Tool::Turned(t) => t.frame.axis,
                _ => return None,
            };
            if n < 2 || base.parallel(own.dir) && base.distance(own.origin) < LINEAR {
                return None;
            }
            let (o, d) = turned_about(&base, own.origin, own.dir, first);
            let angles = (0..n).map(|k| TAU * k as f64 / n as f64).collect();
            Some((i, Axis { origin: o, dir: d }, angles))
        })
        .collect();
    for (seat, axis, turns) in seats {
        let n = turns.len();
        let mut k = 0;
        while k < plan.rows.len() {
            let Tool::Hole(lead) = plan.rows[k].tool else {
                k += 1;
                continue;
            };
            if k == seat || !matches!(plan.rows[k].places, Places::Ring { .. }) {
                k += 1;
                continue;
            }
            // Every hole like this one, wherever it is: where its middle
            // is and where it points.
            let mut group = Vec::new();
            let mut all: Vec<(Vec3, Vec3)> = Vec::new();
            for (i, r) in plan.rows.iter().enumerate() {
                let (Tool::Hole(h), Places::Ring { angles }) = (&r.tool, &r.places) else {
                    continue;
                };
                let alike = (h.diameter - lead.diameter).abs() < 2.0 * LINEAR
                    && ((h.to - h.from) - (lead.to - lead.from)).abs() < 0.05 * lead.diameter
                    && r.adds == plan.rows[k].adds;
                if i == seat || !alike {
                    continue;
                }
                group.push(i);
                let (o, d) = h.line(frame);
                let middle = add(o, mul(d, 0.5 * (h.from + h.to)));
                all.extend(angles.iter().map(|a| turned_about(&base, middle, d, *a)));
            }
            let found = ring_about(&all, &axis, &base, &turns);
            let Some((start, inner)) = found else {
                k += 1;
                continue;
            };
            // The hole at the ring's first place, as one of the base's.
            let (p, d) = all[start];
            let line = Axis { origin: p, dir: d };
            let tool = crate::tools::Hole::new(&line, 0.5 * lead.diameter, &[p], frame);
            let half = 0.5 * (lead.to - lead.from);
            let tool = crate::tools::Hole {
                from: tool.from - half,
                to: tool.to + half,
                ..tool
            };
            let row = Row {
                tool: Tool::Hole(tool),
                adds: plan.rows[k].adds,
                places: Places::Around {
                    angles: turns.clone(),
                    axis,
                    inner,
                },
                miss: group.iter().map(|g| plan.rows[*g].miss).fold(0.0, f64::max),
            };
            let _ = n;
            for i in group.iter().rev() {
                plan.rows.remove(*i);
            }
            let at = group[0].min(plan.rows.len());
            plan.rows.insert(at, row);
            // The seat's own index may have moved: one seat a pass.
            return around(plan, frame);
        }
    }
}

/// Lines (a point and a direction each) that are one ring about the
/// axis, turned to every angle of `turns` about the base: the line the
/// ring starts with and the angles of the ring about the axis, from it.
/// None unless the ring is three or more, equally far apart round the
/// whole turn, and every line is in one of the rings.
pub fn ring_about(
    all: &[(Vec3, Vec3)],
    axis: &Axis,
    base: &Axis,
    turns: &[f64],
) -> Option<(usize, Vec<f64>)> {
    let n = turns.len();
    if n == 0 || !all.len().is_multiple_of(n) || all.len() / n < 3 {
        return None;
    }
    let m = all.len() / n;
    let same = |a: &(Vec3, Vec3), b: &(Vec3, Vec3)| {
        norm(sub(a.0, b.0)) < 5.0 * LINEAR && norm(sub(a.1, b.1)) < 5.0 * ANGULAR
    };
    // The ring at the first seat: the lines nearest its axis.
    let mut near: Vec<usize> = (0..all.len()).collect();
    near.sort_by(|&a, &b| axis.distance(all[a].0).total_cmp(&axis.distance(all[b].0)));
    let ring = &near[..m];
    let start = *ring.iter().min()?;
    let (p, d) = all[start];
    let mut inner = Vec::new();
    for &i in ring {
        // The angle about the axis that brings the first line here.
        let zero = sub(p, axis.at(axis.sr(p)[0]));
        if norm(zero) < LINEAR {
            return None;
        }
        let a = axis.angle(all[i].0, unit(zero));
        if !same(&turned_about(axis, p, d, a), &all[i]) {
            return None;
        }
        inner.push(a.rem_euclid(TAU));
    }
    inner.sort_by(f64::total_cmp);
    if !(0..m).all(|k| near_angle(inner[k], TAU * k as f64 / m as f64)) {
        return None;
    }
    let inner: Vec<f64> = (0..m).map(|k| TAU * k as f64 / m as f64).collect();
    // Every line is one of the ring at one of the seats.
    let mut hit = vec![false; all.len()];
    for t in turns {
        for b in &inner {
            let (q, e) = turned_about(axis, p, d, *b);
            let at = turned_about(base, q, e, *t);
            let i = (0..all.len()).find(|&i| !hit[i] && same(&at, &all[i]))?;
            hit[i] = true;
        }
    }
    Some((start, inner))
}

/// The share of a grid's places that must be there, and how few places
/// are no grid.
pub const GRID: f64 = 0.2;
pub const GRID_PLACES: usize = 8;

/// A grid through points of a plane: the point it is counted from, the
/// steps `u` and `v`, how many places each way (to both sides of that
/// point, as a pattern to both sides has them) and the elements of such
/// a pattern no point is at. None unless every point is a place of it.
#[allow(clippy::type_complexity)]
pub fn grid(points: &[[f64; 2]]) -> Option<(usize, [f64; 2], [f64; 2], usize, usize, Vec<usize>)> {
    let n = points.len();
    if n < GRID_PLACES {
        return None;
    }
    let sub2 = |a: [f64; 2], b: [f64; 2]| [a[0] - b[0], a[1] - b[1]];
    let len = |a: [f64; 2]| a[0].hypot(a[1]);
    // The shortest step between two points, and the shortest across it.
    let mut steps: Vec<[f64; 2]> = Vec::new();
    for i in 0..n {
        for j in 0..n {
            if i != j {
                steps.push(sub2(points[j], points[i]));
            }
        }
    }
    steps.sort_by(|a, b| len(*a).total_cmp(&len(*b)));
    let u = *steps.first()?;
    if len(u) < 10.0 * LINEAR {
        return None;
    }
    // Along the coordinate it mostly runs in, forward.
    let u = if u[0].abs() >= u[1].abs() && u[0] < 0.0 || u[0].abs() < u[1].abs() && u[1] < 0.0 {
        [-u[0], -u[1]]
    } else {
        u
    };
    let across = |w: [f64; 2]| (u[0] * w[1] - u[1] * w[0]) / len(u);
    let v = *steps.iter().find(|w| across(**w) > 0.1 * len(u))?;
    let det = u[0] * v[1] - u[1] * v[0];
    let cell = |p: [f64; 2], o: [f64; 2]| -> Option<(i64, i64)> {
        let d = sub2(p, o);
        let (a, b) = (
            (d[0] * v[1] - d[1] * v[0]) / det,
            (u[0] * d[1] - u[1] * d[0]) / det,
        );
        let (i, j) = (a.round(), b.round());
        let back = [i * u[0] + j * v[0] - d[0], i * u[1] + j * v[1] - d[1]];
        (len(back) < 5.0 * LINEAR).then_some((i as i64, j as i64))
    };
    let cells: Vec<(i64, i64)> = points
        .iter()
        .map(|p| cell(*p, points[0]))
        .collect::<Option<_>>()?;
    let range = |k: usize| {
        let of = |c: &(i64, i64)| if k == 0 { c.0 } else { c.1 };
        (
            cells.iter().map(of).min().unwrap_or(0),
            cells.iter().map(of).max().unwrap_or(0),
        )
    };
    let ((i0, i1), (j0, j1)) = (range(0), range(1));
    if i1 - i0 < 2 || j1 - j0 < 1 {
        return None;
    }
    // Counted from the point nearest the middle: fewest places beyond.
    let far = |c: &(i64, i64)| (c.0 - i0).max(i1 - c.0).max((c.1 - j0).max(j1 - c.1));
    let seed = (0..n).min_by_key(|k| (far(&cells[*k]), *k))?;
    let (ic, jc) = cells[seed];
    let (hu, hv) = ((ic - i0).max(i1 - ic), (jc - j0).max(j1 - jc));
    let (nu, nv) = ((2 * hu + 1) as usize, (2 * hv + 1) as usize);
    if (n as f64) < GRID * (((i1 - i0 + 1) * (j1 - j0 + 1)) as f64) {
        return None;
    }
    // An element of a pattern to both sides: forward first, then back.
    let element = |pos: i64, half: i64| (if pos >= 0 { pos } else { half - pos }) as usize;
    let mut missing = Vec::new();
    for j in -hv..=hv {
        for i in -hu..=hu {
            if !cells.contains(&(ic + i, jc + j)) {
                missing.push(element(i, hu) + nu * element(j, hv));
            }
        }
    }
    missing.sort_unstable();
    Some((seed, u, v, nu, nv, missing))
}

/// Rows of one pin or hole along the axis whose places are a grid across
/// it become one row.
fn grids(plan: &mut Plan, frame: &Frame) {
    let mut k = 0;
    while k < plan.rows.len() {
        let Tool::Hole(lead) = plan.rows[k].tool else {
            k += 1;
            continue;
        };
        let along = |h: &crate::tools::Hole| h.dir[1].abs() < ANGULAR;
        let mut group = Vec::new();
        let mut points: Vec<[f64; 2]> = Vec::new();
        for (i, r) in plan.rows.iter().enumerate().skip(k) {
            let (Tool::Hole(h), Places::Ring { angles }) = (&r.tool, &r.places) else {
                continue;
            };
            let alike = along(h)
                && along(&lead)
                && (h.diameter - lead.diameter).abs() < 2.0 * LINEAR
                && (h.from - lead.from).abs() < 0.05 * lead.diameter
                && (h.to - lead.to).abs() < 0.05 * lead.diameter
                && r.adds == plan.rows[k].adds;
            if !alike {
                continue;
            }
            group.push(i);
            points.extend(angles.iter().map(|a| {
                let t = h.angle + a;
                [h.foot[1] * t.cos(), h.foot[1] * t.sin()]
            }));
        }
        let found = (group.len() >= 3).then(|| grid(&points)).flatten();
        let Some((seed, u, v, nu, nv, missing)) = found else {
            k += 1;
            continue;
        };
        let p = points[seed];
        let space = |w: [f64; 2]| add(mul(frame.zero, w[0]), mul(frame.side(), w[1]));
        let row = Row {
            tool: Tool::Hole(crate::tools::Hole {
                angle: p[1].atan2(p[0]),
                foot: [0.0, p[0].hypot(p[1])],
                ..lead
            }),
            adds: plan.rows[k].adds,
            places: Places::Grid {
                angles: vec![0.0],
                u: space(u),
                v: space(v),
                nu,
                nv,
                missing,
            },
            miss: group.iter().map(|g| plan.rows[*g].miss).fold(0.0, f64::max),
        };
        for i in group.iter().rev() {
            plan.rows.remove(*i);
        }
        plan.rows.insert(k, row);
        k += 1;
    }
}

fn near_angle(a: f64, b: f64) -> bool {
    near(a, b)
}

use super::bench::Bench;
use super::lumps::Lump;

/// Angles about the axis in a full turn from those in a sector.
pub fn whole_turn(angles: &mut Vec<f64>, span: Option<f64>) {
    let Some(span) = span else { return };
    let n = (TAU / span).round();
    if (TAU / span - n).abs() > 1e-3 {
        return;
    }
    let first = angles.clone();
    for k in 1..n as usize {
        for a in &first {
            let b = a + span * k as f64;
            let near = angles.iter().any(|c| {
                let d = (c - b).rem_euclid(TAU);
                d < 1e-3 || d > TAU - 1e-3
            });
            if !near {
                angles.push(b);
            }
        }
    }
}

pub fn near(a: f64, b: f64) -> bool {
    let d = (a - b).rem_euclid(TAU);
    d < 1e-3 || d > TAU - 1e-3
}

/// Whether a row of vanes or slots, continued round the axis, has an
/// element within the pitch of a lump cut by a sector's plane.
pub fn covered(plan: &Plan, bench: &Bench, lump: &Lump, span: Option<(f64, f64)>) -> bool {
    let radius = bench.frame.axis.sr(lump.center);
    plan.rows.iter().any(|r| {
        if r.adds != bench.adds {
            return false;
        }
        let mut angles = r.places.angles().clone();
        whole_turn(&mut angles, span.map(|(a, b)| b - a));
        let n = angles.len();
        n >= 2 && r.tool.kind().reaches(radius)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rows_equally_far_apart_are_a_field_with_its_stagger() {
        let step = TAU / 36.0;
        // Eight rows 5.5 apart, the odd ones half a pitch on; not in order.
        let mut rows: Vec<(f64, f64)> = (0..8)
            .map(|k| {
                (
                    10.0 + 5.5 * k as f64,
                    if k % 2 == 1 { 0.5 * step } else { 0.0 },
                )
            })
            .collect();
        rows.swap(1, 6);
        let (order, pitch, stagger) = field(&rows, 36).unwrap();
        assert_eq!(order[0], 0);
        assert_eq!(order[1], 6);
        assert!((pitch - 5.5).abs() < 1e-12 && (stagger - 0.5).abs() < 1e-9);
        // In line: no stagger. A turn of a whole pitch is none either.
        let straight: Vec<(f64, f64)> = (0..4).map(|k| (7.0 * k as f64, step * k as f64)).collect();
        assert_eq!(field(&straight, 36).unwrap().2, 0.0);
        // Most of a ring with a place missing is that ring.
        let ring: Vec<f64> = (0..12)
            .filter(|k| *k != 3 && *k != 6)
            .map(|k| TAU * k as f64 / 12.0)
            .collect();
        let (first, n, there) = lattice(&ring).unwrap();
        assert_eq!((first, n), (0.0, 12));
        assert!(!there[3] && !there[6] && there[4]);
        assert!(lattice(&[0.0, 0.3, 1.0, 2.9]).is_none());
        // Two rows are two rows; unequal spacing and a row out of step are
        // no field.
        assert!(field(&rows[..2], 36).is_none());
        let mut uneven = rows.clone();
        uneven[3].0 += 0.5;
        assert!(field(&uneven, 36).is_none());
        let mut off = rows.clone();
        off[4].1 += 0.2 * step;
        assert!(field(&off, 36).is_none());
    }

    #[test]
    fn a_row_with_equal_margins_is_centred_on_its_length() {
        // Five bolts 15 apart from 10 on a length of 80: 10 at each end.
        assert_eq!(centred(10.0, 15.0, 5, (0.0, 80.0)), Some(10.0));
        // Three holes 12 apart from -12 in a part from -20 to 20.
        assert_eq!(centred(-12.0, 12.0, 3, (-20.0, 20.0)), Some(8.0));
        // Ribs 15 apart from 10 on 68 (their width taken off): 10 and 13.
        assert_eq!(centred(10.0, 15.0, 4, (0.0, 68.0)), None);
        // From end to end: no margin. Past the ends, one alone: none.
        assert_eq!(centred(0.0, 10.0, 4, (0.0, 30.0)), Some(0.0));
        assert_eq!(centred(-5.0, 10.0, 5, (0.0, 30.0)), None);
        assert_eq!(centred(15.0, 10.0, 1, (0.0, 30.0)), None);
        // One more rib would start at 70, past 68; a hole at 68 of 70 not.
        assert!(past_end(10.0, 15.0, 4, 68.0));
        assert!(!past_end(24.0, 11.0, 4, 70.0));
    }

    #[test]
    fn radial_holes_into_a_bore_are_drillings_through() {
        use crate::arrangement::Segment;
        // A stem of radius 6 from 0 to 20 with a bore of radius 2.
        let ring = |r0: f64, r1: f64| {
            let p = [[0.0, r0], [20.0, r0], [20.0, r1], [0.0, r1]];
            super::super::Profile {
                curves: (0..4)
                    .map(|i| Segment::line(p[i], p[(i + 1) % 4]))
                    .collect(),
                free: Vec::new(),
                inside: vec![[10.0, 0.5 * (r0 + r1)]],
            }
        };
        // A hole of 2 at 10 whose inner end is 1.73 off the axis: its
        // rim is on the bore's wall. Nothing is between the two.
        assert!(open_between(&ring(2.0, 6.0), 10.0, 2.0, 1.73));
        // Walls of 4.27 each side of a bore of 3.46: a drill's pass. A
        // liner's wall of 1.5 across a chamber of 120 is not.
        assert!(drilled(1.73, 6.0));
        assert!(!drilled(60.0, 61.5));
        // A solid stem, or a bore narrower than the holes' inner ends.
        assert!(!open_between(&ring(0.0, 6.0), 10.0, 2.0, 1.73));
        assert!(!open_between(&ring(1.0, 6.0), 10.0, 2.0, 1.73));
        // A bore that ends at 8: open at 4, solid at 10, and at 8.5 the
        // bore's end is in the way.
        let p = [
            [0.0, 2.0],
            [8.0, 2.0],
            [8.0, 0.0],
            [20.0, 0.0],
            [20.0, 6.0],
            [0.0, 6.0],
        ];
        let blind = super::super::Profile {
            curves: (0..6)
                .map(|i| Segment::line(p[i], p[(i + 1) % 6]))
                .collect(),
            free: Vec::new(),
            inside: vec![[10.0, 4.0]],
        };
        assert!(open_between(&blind, 4.0, 2.0, 1.73));
        assert!(!open_between(&blind, 10.0, 2.0, 1.73));
        assert!(!open_between(&blind, 8.5, 2.0, 1.73));
        let hole = crate::tools::Hole {
            diameter: 2.0,
            angle: 0.0,
            offset: 0.0,
            foot: [10.0, 0.0],
            dir: [0.0, 1.0],
            from: 1.73,
            to: 6.3,
            slanted: false,
        };
        assert!(radial(&hole));
        assert!(!radial(&crate::tools::Hole {
            offset: 1.0,
            ..hole
        }));
        assert!(!radial(&crate::tools::Hole {
            dir: [0.6, 0.8],
            ..hole
        }));
        assert!(!radial(&crate::tools::Hole { from: -6.3, ..hole }));
        // Two drillings a quarter turn apart, three a sixth; four holes
        // round the whole turn are no drillings.
        assert_eq!(half_turn(&[0.3, 0.3 + TAU / 4.0]), Some((0.3, 2)));
        let three: Vec<f64> = (0..3).map(|k| TAU * f64::from(k) / 6.0).collect();
        assert_eq!(half_turn(&three), Some((0.0, 3)));
        let four: Vec<f64> = (0..4).map(|k| TAU * f64::from(k) / 4.0).collect();
        assert_eq!(half_turn(&four), None);
        assert_eq!(half_turn(&[0.0, 1.0]), None);
        assert_eq!(half_turn(&[0.5]), None);
    }

    #[test]
    fn rows_side_by_side_at_equal_steps() {
        let (order, step) = equal_steps(&[-28.0, -36.0, -20.0]).unwrap();
        assert_eq!(order, vec![1, 0, 2]);
        assert!((step - 8.0).abs() < 1e-12);
        assert!(equal_steps(&[-28.0, -36.0, -21.0]).is_none());
        assert!(equal_steps(&[5.0]).is_none());
        assert!(equal_steps(&[5.0, 5.0]).is_none());
    }

    #[test]
    fn a_hole_square_to_a_sector_plane_is_of_the_cut() {
        let frame = Frame::new(Axis {
            origin: [0.0; 3],
            dir: [1.0, 0.0, 0.0],
        });
        let half = (-TAU / 4.0, TAU / 4.0);
        // Square to one of the two planes of a half: along its normal.
        let n = frame.turned(half.0).side();
        assert!(square_to_sector(&frame, n, half));
        assert!(square_to_sector(&frame, mul(n, -1.0), half));
        assert!(!square_to_sector(&frame, frame.side(), half));
        assert!(!square_to_sector(&frame, [1.0, 0.0, 0.0], half));
        // In the sector, at its ends, and outside it.
        assert!(in_sector(0.0, half) && in_sector(TAU / 4.0, half) && in_sector(-TAU / 4.0, half));
        assert!(!in_sector(TAU / 2.0, half) && !in_sector(TAU / 4.0 + 0.01, half));
        assert!(in_sector(TAU - 0.1, half));
    }

    #[test]
    fn pins_at_equal_steps_both_ways_are_a_grid() {
        // 5 by 4 places 4.5 apart, three of them not there.
        let mut points = Vec::new();
        for j in 0..4 {
            for i in 0..5 {
                if ![(0, 0), (4, 3), (2, 1)].contains(&(i, j)) {
                    points.push([60.0 + 4.5 * f64::from(i), -9.0 + 4.5 * f64::from(j)]);
                }
            }
        }
        let (seed, u, v, nu, nv, missing) = grid(&points).unwrap();
        assert!((u[0].hypot(u[1]) - 4.5).abs() < 1e-9 && (v[0].hypot(v[1]) - 4.5).abs() < 1e-9);
        assert!((u[0] * v[0] + u[1] * v[1]).abs() < 1e-9);
        // To both sides of a place in the middle: 5 by 5, of which 17 are there.
        assert_eq!((nu, nv), (5, 5));
        assert_eq!(nu * nv - missing.len(), 17);
        assert!(!missing.contains(&0) && seed < points.len());
        // A point off the grid: none. A ring of holes is none either.
        points[5][0] += 0.3;
        assert!(grid(&points).is_none());
        let ring: Vec<[f64; 2]> = (0..12)
            .map(|k| {
                let a = TAU * f64::from(k) / 12.0;
                [50.0 * a.cos(), 50.0 * a.sin()]
            })
            .collect();
        assert!(grid(&ring).is_none());
    }

    #[test]
    fn holes_round_every_seat_are_a_ring_about_its_axis() {
        let base = Axis {
            origin: [0.0; 3],
            dir: [1.0, 0.0, 0.0],
        };
        // Six seats 75 off the axis, ten holes on a circle of 19 round each.
        let seat = Axis {
            origin: [0.0, 75.0, 0.0],
            dir: [1.0, 0.0, 0.0],
        };
        let turns: Vec<f64> = (0..6).map(|k| TAU * k as f64 / 6.0).collect();
        let mut all = Vec::new();
        for t in &turns {
            for k in 0..10 {
                let b = 0.3 + TAU * k as f64 / 10.0;
                let (p, d) = turned_about(&seat, [1.0, 94.0, 0.0], [1.0, 0.0, 0.0], b);
                all.push(turned_about(&base, p, d, *t));
            }
        }
        let (start, inner) = ring_about(&all, &seat, &base, &turns).unwrap();
        assert!(start < 10 && inner.len() == 10);
        assert!((inner[1] - TAU / 10.0).abs() < 1e-12);
        // One hole missing, or one moved: no ring.
        assert!(ring_about(&all[1..], &seat, &base, &turns).is_none());
        let mut moved = all.clone();
        moved[17].0[1] += 0.5;
        assert!(ring_about(&moved, &seat, &base, &turns).is_none());
    }
}
