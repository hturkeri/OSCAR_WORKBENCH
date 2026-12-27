// SPDX-License-Identifier: MIT
//! A planar arrangement of lines and arcs: the pieces between their
//! crossings and the areas they enclose. The meridian curves of a turned
//! body and the walls of a prismatic one are such curves; their areas are
//! what the sketches of the rebuilt features take as profiles.

use std::f64::consts::{PI, TAU};

pub type P2 = [f64; 2];

/// Points nearer than this (mm) are one.
pub const MERGE: f64 = 1e-3;

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Curve {
    Line,
    /// Runs counter-clockwise from the start to the end.
    Arc {
        center: P2,
        radius: f64,
    },
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Segment {
    pub a: P2,
    pub b: P2,
    pub curve: Curve,
}

pub fn dist(a: P2, b: P2) -> f64 {
    (a[0] - b[0]).hypot(a[1] - b[1])
}

fn turn_to(from: f64, to: f64) -> f64 {
    let d = (to - from).rem_euclid(TAU);
    if d > TAU - 1e-9 { 0.0 } else { d }
}

impl Segment {
    pub fn line(a: P2, b: P2) -> Self {
        Self {
            a,
            b,
            curve: Curve::Line,
        }
    }
    /// The arc counter-clockwise from the angle `from` to the angle `to`.
    pub fn arc(center: P2, radius: f64, from: f64, to: f64) -> Self {
        let p = |t: f64| [center[0] + radius * t.cos(), center[1] + radius * t.sin()];
        Self {
            a: p(from),
            b: p(to),
            curve: Curve::Arc { center, radius },
        }
    }
    /// Through a map that turns and moves but does not mirror.
    pub fn moved(&self, map: &dyn Fn(P2) -> P2) -> Self {
        let curve = match self.curve {
            Curve::Line => Curve::Line,
            Curve::Arc { center, radius } => Curve::Arc {
                center: map(center),
                radius,
            },
        };
        Self {
            a: map(self.a),
            b: map(self.b),
            curve,
        }
    }
    /// An arc's start angle and how far it turns.
    fn span(&self) -> (f64, f64) {
        let Curve::Arc { center, .. } = self.curve else {
            return (0.0, 0.0);
        };
        let t0 = (self.a[1] - center[1]).atan2(self.a[0] - center[0]);
        let t1 = (self.b[1] - center[1]).atan2(self.b[0] - center[0]);
        let d = turn_to(t0, t1);
        (t0, if d == 0.0 { TAU } else { d })
    }
    pub fn length(&self) -> f64 {
        match self.curve {
            Curve::Line => dist(self.a, self.b),
            Curve::Arc { radius, .. } => radius * self.span().1,
        }
    }
    /// The point at the fraction `t`.
    pub fn at(&self, t: f64) -> P2 {
        match self.curve {
            Curve::Line => [
                self.a[0] + (self.b[0] - self.a[0]) * t,
                self.a[1] + (self.b[1] - self.a[1]) * t,
            ],
            Curve::Arc { center, radius } => {
                if t == 0.0 {
                    return self.a;
                }
                if t == 1.0 {
                    return self.b;
                }
                let (t0, d) = self.span();
                [
                    center[0] + radius * (t0 + d * t).cos(),
                    center[1] + radius * (t0 + d * t).sin(),
                ]
            }
        }
    }
    /// The fraction at which `p`, a point of the carrier, lies; outside
    /// [0, 1] for a point beyond the ends.
    pub fn parameter(&self, p: P2) -> f64 {
        match self.curve {
            Curve::Line => {
                let d = [self.b[0] - self.a[0], self.b[1] - self.a[1]];
                ((p[0] - self.a[0]) * d[0] + (p[1] - self.a[1]) * d[1])
                    / (d[0] * d[0] + d[1] * d[1]).max(1e-30)
            }
            Curve::Arc { center, .. } => {
                let (t0, d) = self.span();
                let t = (p[1] - center[1]).atan2(p[0] - center[0]);
                let mut u = turn_to(t0, t);
                // Beyond the ends: the nearer one's side.
                if u > d && u - d > TAU - u {
                    u -= TAU;
                }
                u / d
            }
        }
    }
    pub fn distance(&self, p: P2) -> f64 {
        let ends = dist(p, self.a).min(dist(p, self.b));
        let t = self.parameter(p);
        if !(0.0..=1.0).contains(&t) {
            return ends;
        }
        match self.curve {
            Curve::Line => dist(p, self.at(t)),
            Curve::Arc { center, radius } => (dist(p, center) - radius).abs(),
        }
    }
    fn piece(&self, t0: f64, t1: f64, a: P2, b: P2) -> Self {
        let _ = (t0, t1);
        Self {
            a,
            b,
            curve: self.curve,
        }
    }
    /// The points where the carriers cross.
    pub fn crossings(&self, o: &Self) -> Vec<P2> {
        match (self.curve, o.curve) {
            (Curve::Line, Curve::Line) => {
                let d = [self.b[0] - self.a[0], self.b[1] - self.a[1]];
                let e = [o.b[0] - o.a[0], o.b[1] - o.a[1]];
                let det = d[0] * e[1] - d[1] * e[0];
                if det.abs() < 1e-7 * d[0].hypot(d[1]) * e[0].hypot(e[1]) {
                    return Vec::new();
                }
                let w = [o.a[0] - self.a[0], o.a[1] - self.a[1]];
                let t = (w[0] * e[1] - w[1] * e[0]) / det;
                vec![[self.a[0] + d[0] * t, self.a[1] + d[1] * t]]
            }
            (Curve::Line, Curve::Arc { center, radius }) => {
                let l = dist(self.a, self.b).max(1e-30);
                let d = [(self.b[0] - self.a[0]) / l, (self.b[1] - self.a[1]) / l];
                let w = [center[0] - self.a[0], center[1] - self.a[1]];
                let along = w[0] * d[0] + w[1] * d[1];
                let off = (w[0] * d[1] - w[1] * d[0]).abs();
                let foot = [self.a[0] + d[0] * along, self.a[1] + d[1] * along];
                if off > radius + MERGE * 0.1 {
                    return Vec::new();
                }
                let h = (radius * radius - off * off).max(0.0).sqrt();
                // A tangent line touches once.
                if (radius - off).abs() < MERGE * 0.1 {
                    return vec![foot];
                }
                vec![
                    [foot[0] + d[0] * h, foot[1] + d[1] * h],
                    [foot[0] - d[0] * h, foot[1] - d[1] * h],
                ]
            }
            (Curve::Arc { .. }, Curve::Line) => o.crossings(self),
            (
                Curve::Arc {
                    center: c1,
                    radius: r1,
                },
                Curve::Arc {
                    center: c2,
                    radius: r2,
                },
            ) => {
                let l = dist(c1, c2);
                if l < MERGE || l > r1 + r2 + MERGE * 0.1 || l < (r1 - r2).abs() - MERGE * 0.1 {
                    return Vec::new();
                }
                let along = (l * l + r1 * r1 - r2 * r2) / (2.0 * l);
                let h2 = r1 * r1 - along * along;
                let d = [(c2[0] - c1[0]) / l, (c2[1] - c1[1]) / l];
                let foot = [c1[0] + d[0] * along, c1[1] + d[1] * along];
                if h2 < (MERGE * r1).min(1e-3) {
                    return vec![foot];
                }
                let h = h2.sqrt();
                vec![
                    [foot[0] - d[1] * h, foot[1] + d[0] * h],
                    [foot[0] + d[1] * h, foot[1] - d[0] * h],
                ]
            }
        }
    }
    fn same_carrier(&self, o: &Self) -> bool {
        match (self.curve, o.curve) {
            (Curve::Line, Curve::Line) => {
                let l = dist(self.a, self.b).max(1e-30);
                let d = [(self.b[0] - self.a[0]) / l, (self.b[1] - self.a[1]) / l];
                [o.a, o.b]
                    .iter()
                    .all(|p| ((p[0] - self.a[0]) * d[1] - (p[1] - self.a[1]) * d[0]).abs() < MERGE)
            }
            (
                Curve::Arc {
                    center: c1,
                    radius: r1,
                },
                Curve::Arc {
                    center: c2,
                    radius: r2,
                },
            ) => dist(c1, c2) < MERGE && (r1 - r2).abs() < MERGE,
            _ => false,
        }
    }
    fn reversed_area_term(&self) -> f64 {
        // Twice the signed area between the chord's triangle and the curve.
        let chord = self.a[0] * self.b[1] - self.b[0] * self.a[1];
        match self.curve {
            Curve::Line => chord,
            Curve::Arc { radius, .. } => {
                let d = self.span().1;
                chord + radius * radius * (d - d.sin())
            }
        }
    }
}

/// Curves on one carrier that overlap or touch become one.
pub fn merge(mut list: Vec<Segment>) -> Vec<Segment> {
    list.retain(|s| s.length() > MERGE);
    let mut i = 0;
    while i < list.len() {
        let mut j = i + 1;
        while j < list.len() {
            if let Some(m) = union(&list[i], &list[j]) {
                list[i] = m;
                list.swap_remove(j);
                j = i + 1;
            } else {
                j += 1;
            }
        }
        i += 1;
    }
    list
}

fn union(s: &Segment, o: &Segment) -> Option<Segment> {
    if !s.same_carrier(o) {
        return None;
    }
    match s.curve {
        Curve::Line => {
            let l = s.length();
            let (mut t0, mut t1) = (s.parameter(o.a), s.parameter(o.b));
            if t0 > t1 {
                std::mem::swap(&mut t0, &mut t1);
            }
            let eps = MERGE / l;
            (t0 <= 1.0 + eps && t1 >= -eps).then(|| {
                let (lo, hi) = (t0.min(0.0), t1.max(1.0));
                Segment::line(s.at(lo), s.at(hi))
            })
        }
        Curve::Arc { center, radius } => {
            let (a0, d0) = s.span();
            let (b0, d1) = o.span();
            let eps = MERGE / radius;
            let mut lead = (b0 - a0).rem_euclid(TAU);
            if lead > TAU - eps {
                lead -= TAU;
            }
            let (start, sweep) = if lead <= d0 + eps {
                (a0 + lead.min(0.0), (lead + d1).max(d0))
            } else if lead + d1 >= TAU - eps {
                (b0, (TAU - lead + d0).max(d1))
            } else {
                return None;
            };
            Some(Segment::arc(center, radius, start, start + sweep.min(TAU)))
        }
    }
}

/// One use of a piece of a curve in an area's outline.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Side {
    pub segment: usize,
    /// Walked from its start to its end.
    pub forward: bool,
}

/// An area: its outline counter-clockwise and the outlines of its holes.
#[derive(Debug, Clone)]
pub struct Area {
    pub outline: Vec<Side>,
    pub holes: Vec<Vec<Side>>,
    pub area: f64,
    /// A point inside.
    pub inside: P2,
}

#[derive(Debug, Clone, Default)]
pub struct Arrangement {
    /// The pieces between the crossings.
    pub segments: Vec<Segment>,
    pub areas: Vec<Area>,
}

impl Arrangement {
    pub fn new(curves: Vec<Segment>) -> Self {
        let mut curves = merge(curves);
        // A full circle has two halves, so that every piece has two ends.
        let mut halves = Vec::new();
        curves.retain(|s| {
            if let Curve::Arc { center, radius } = s.curve
                && s.span().1 > TAU - 1e-6
            {
                halves.push(Segment::arc(center, radius, 0.0, PI));
                halves.push(Segment::arc(center, radius, PI, TAU));
                return false;
            }
            true
        });
        curves.extend(halves);
        let mut segments = split(&curves);
        prune(&mut segments);
        let areas = trace(&segments);
        Self { segments, areas }
    }

    /// Closes gaps: each loose end runs on along its curve to the nearest
    /// place it meets another loose curve's run or a curve, at most
    /// `reach` away.
    pub fn closed(curves: Vec<Segment>, reach: f64) -> Self {
        Self::new(extend(merge(curves), reach))
    }

    /// The outline of the union of `areas`: the pieces used once.
    pub fn boundary(&self, areas: &[usize]) -> Vec<Segment> {
        let mut uses = vec![0usize; self.segments.len()];
        for &a in areas {
            let area = &self.areas[a];
            for s in area.outline.iter().chain(area.holes.iter().flatten()) {
                uses[s.segment] += 1;
            }
        }
        let kept: Vec<Segment> = self
            .segments
            .iter()
            .zip(&uses)
            .filter(|(_, u)| **u == 1)
            .map(|(s, _)| *s)
            .collect();
        join_collinear(kept)
    }

    /// Whether the point lies in the area.
    pub fn contains(&self, area: usize, p: P2) -> bool {
        let ring = |sides: &[Side]| -> Vec<P2> {
            sides
                .iter()
                .flat_map(|x| {
                    let s = self.segments[x.segment];
                    (0..16)
                        .map(move |k| k as f64 / 16.0)
                        .map(move |t| s.at(if x.forward { t } else { 1.0 - t }))
                })
                .collect()
        };
        let x = &self.areas[area];
        contains(&ring(&x.outline), p) && !x.holes.iter().any(|h| contains(&ring(h), p))
    }
}

/// Pieces of one curve that meet at a point nothing else uses become one.
fn join_collinear(mut list: Vec<Segment>) -> Vec<Segment> {
    loop {
        let mut joined = None;
        'search: for i in 0..list.len() {
            for j in 0..list.len() {
                if i == j || !list[i].same_carrier(&list[j]) {
                    continue;
                }
                for p in [list[i].a, list[i].b] {
                    let meets = dist(p, list[j].a) < MERGE || dist(p, list[j].b) < MERGE;
                    let users = list
                        .iter()
                        .filter(|s| dist(p, s.a) < MERGE || dist(p, s.b) < MERGE)
                        .count();
                    if meets && users == 2 && list.len() > 2 {
                        joined = union(&list[i], &list[j]).map(|m| (i, j, m));
                        if joined.is_some() {
                            break 'search;
                        }
                    }
                }
            }
        }
        let Some((i, j, m)) = joined else { return list };
        list[i] = m;
        list.remove(j);
    }
}

fn loose_ends(list: &[Segment]) -> Vec<(usize, bool)> {
    let mut ends = Vec::new();
    for (i, s) in list.iter().enumerate() {
        for end in [false, true] {
            let p = if end { s.b } else { s.a };
            let met = list
                .iter()
                .enumerate()
                .any(|(j, o)| j != i && o.distance(p) < MERGE)
                || (s.length() > MERGE && dist(s.a, s.b) < MERGE);
            if !met {
                ends.push((i, end));
            }
        }
    }
    ends
}

fn extend(mut list: Vec<Segment>, reach: f64) -> Vec<Segment> {
    for _ in 0..200 {
        let ends = loose_ends(&list);
        // How far, segment, end, point, the other loose end moved too.
        type Reach = (f64, usize, bool, P2, Option<(usize, bool)>);
        let mut best: Option<Reach> = None;
        let run = |i: usize, end: bool, p: P2| -> Option<f64> {
            let s = &list[i];
            let t = s.parameter(p);
            let past = if end { t - 1.0 } else { -t };
            let d = past * s.length();
            (d > -MERGE && d <= reach).then_some(d.max(0.0))
        };
        for &(i, end) in &ends {
            for (j, o) in list.iter().enumerate() {
                if i == j {
                    continue;
                }
                for p in list[i].crossings(o) {
                    let Some(d) = run(i, end, p) else { continue };
                    let on = o.distance(p) < MERGE;
                    let mut candidate = on.then_some((d, None));
                    if !on {
                        for &(k, other) in &ends {
                            if k == j
                                && let Some(e) = run(j, other, p)
                                && candidate.is_none_or(|(c, _)| d + e < c)
                            {
                                candidate = Some((d + e, Some((j, other))));
                            }
                        }
                    }
                    if let Some((cost, other)) = candidate
                        && best.is_none_or(|b| cost < b.0)
                    {
                        best = Some((cost, i, end, p, other));
                    }
                }
            }
        }
        let Some((_, i, end, p, other)) = best else {
            break;
        };
        let mut set = |i: usize, end: bool| {
            if end {
                list[i].b = p;
            } else {
                list[i].a = p;
            }
        };
        set(i, end);
        if let Some((j, e)) = other {
            set(j, e);
        }
    }
    list
}

fn split(curves: &[Segment]) -> Vec<Segment> {
    let mut points: Vec<P2> = Vec::new();
    let mut snap = |p: P2| -> P2 {
        for q in &points {
            if dist(*q, p) < MERGE {
                return *q;
            }
        }
        points.push(p);
        p
    };
    for s in curves {
        snap(s.a);
        snap(s.b);
    }
    let mut out: Vec<Segment> = Vec::new();
    for (i, s) in curves.iter().enumerate() {
        let mut cuts: Vec<(f64, P2)> = vec![(0.0, snap(s.a)), (1.0, snap(s.b))];
        for (j, o) in curves.iter().enumerate() {
            if i == j {
                continue;
            }
            for p in s.crossings(o) {
                if o.distance(p) < MERGE && s.distance(p) < MERGE {
                    cuts.push((s.parameter(p), snap(p)));
                }
            }
            for p in [o.a, o.b] {
                if s.distance(p) < MERGE {
                    cuts.push((s.parameter(p), snap(p)));
                }
            }
        }
        cuts.sort_by(|a, b| a.0.total_cmp(&b.0));
        for w in cuts.windows(2) {
            if dist(w[0].1, w[1].1) < MERGE && (w[1].0 - w[0].0) * s.length() < 10.0 * MERGE {
                continue;
            }
            let piece = s.piece(w[0].0, w[1].0, w[0].1, w[1].1);
            let double = out.iter().any(|q| {
                q.same_carrier(&piece)
                    && ((dist(q.a, piece.a) < MERGE && dist(q.b, piece.b) < MERGE)
                        || (dist(q.a, piece.b) < MERGE && dist(q.b, piece.a) < MERGE))
                    && dist(q.at(0.5), piece.at(0.5)) < 2.0 * MERGE
            });
            if !double {
                out.push(piece);
            }
        }
    }
    out
}

/// Drops the pieces that end in nothing.
fn prune(list: &mut Vec<Segment>) {
    loop {
        let ends: Vec<P2> = list.iter().flat_map(|s| [s.a, s.b]).collect();
        let before = list.len();
        list.retain(|s| {
            [s.a, s.b]
                .iter()
                .all(|p| ends.iter().filter(|q| dist(**q, *p) < MERGE).count() > 1)
        });
        if list.len() == before {
            return;
        }
    }
}

fn trace(segments: &[Segment]) -> Vec<Area> {
    // Half-edges 2i (forward) and 2i + 1 (backward), sorted about each
    // vertex by the direction they leave in and how they bend.
    let mut vertices: Vec<P2> = Vec::new();
    let mut vertex = |p: P2| -> usize {
        if let Some(i) = vertices.iter().position(|q| dist(*q, p) < MERGE) {
            return i;
        }
        vertices.push(p);
        vertices.len() - 1
    };
    let from: Vec<usize> = segments
        .iter()
        .flat_map(|s| [vertex(s.a), vertex(s.b)])
        .collect();
    let shortest = segments
        .iter()
        .map(Segment::length)
        .fold(f64::INFINITY, f64::min);
    let leave = |h: usize| -> (f64, f64) {
        let s = &segments[h / 2];
        match s.curve {
            Curve::Line => {
                let d = [s.b[0] - s.a[0], s.b[1] - s.a[1]];
                let k = if h.is_multiple_of(2) { 1.0 } else { -1.0 };
                ((d[1] * k).atan2(d[0] * k), 0.0)
            }
            Curve::Arc { center, radius } => {
                let p = if h.is_multiple_of(2) { s.a } else { s.b };
                let t = (p[1] - center[1]).atan2(p[0] - center[0]);
                if h.is_multiple_of(2) {
                    (t + PI / 2.0, 1.0 / radius)
                } else {
                    (t - PI / 2.0, -1.0 / radius)
                }
            }
        }
    };
    let _ = shortest;
    let mut around: Vec<Vec<(usize, f64, f64)>> = vec![Vec::new(); vertices.len()];
    for (h, v) in from.iter().enumerate() {
        let (angle, bend) = leave(h);
        around[*v].push((h, angle.rem_euclid(TAU), bend));
    }
    for list in &mut around {
        // Directions within 1e-4 are tangent: the bend orders them.
        list.sort_by(|a, b| a.1.total_cmp(&b.1));
        if let Some(first) = list.first().copied() {
            for e in list.iter_mut() {
                if e.1 > TAU - 1e-4 + first.1.min(1e-4) {
                    e.1 -= TAU;
                }
            }
        }
        list.sort_by(|a, b| {
            if (a.1 - b.1).abs() < 1e-4 {
                a.2.total_cmp(&b.2)
            } else {
                a.1.total_cmp(&b.1)
            }
        });
    }
    let next = |h: usize| -> usize {
        // Arriving at the end of h: leave by the one before h's twin.
        let twin = h ^ 1;
        let list = &around[from[twin]];
        let i = list.iter().position(|e| e.0 == twin).unwrap();
        list[(i + list.len() - 1) % list.len()].0
    };
    let mut used = vec![false; segments.len() * 2];
    let mut outer: Vec<(Vec<Side>, f64)> = Vec::new();
    let mut inner: Vec<(Vec<Side>, f64)> = Vec::new();
    for start in 0..used.len() {
        if used[start] {
            continue;
        }
        let mut loop_ = Vec::new();
        let mut h = start;
        while !used[h] {
            used[h] = true;
            loop_.push(Side {
                segment: h / 2,
                forward: h % 2 == 0,
            });
            h = next(h);
        }
        let area = 0.5
            * loop_
                .iter()
                .map(|s| {
                    segments[s.segment].reversed_area_term() * if s.forward { 1.0 } else { -1.0 }
                })
                .sum::<f64>();
        if area > 1e-7 {
            outer.push((loop_, area));
        } else if area < -1e-7 {
            inner.push((loop_, area));
        }
    }
    let polygons: Vec<Vec<P2>> = outer.iter().map(|(l, _)| polygon(segments, l)).collect();
    let mut areas: Vec<Area> = outer
        .into_iter()
        .map(|(outline, area)| Area {
            outline,
            holes: Vec::new(),
            area,
            inside: [0.0; 2],
        })
        .collect();
    for (hole, area) in inner {
        // The smallest area around it that is not made of its own curves.
        let p = polygon(segments, &hole)[0];
        let own: Vec<usize> = hole.iter().map(|s| s.segment).collect();
        let around = (0..areas.len())
            .filter(|&i| {
                !areas[i].outline.iter().any(|s| own.contains(&s.segment))
                    && contains(&polygons[i], p)
            })
            .min_by(|&a, &b| ring_area(&polygons[a]).total_cmp(&ring_area(&polygons[b])));
        if let Some(i) = around {
            areas[i].area += area;
            areas[i].holes.push(hole);
        }
    }
    for i in 0..areas.len() {
        let holes: Vec<Vec<P2>> = areas[i]
            .holes
            .iter()
            .map(|h| polygon(segments, h))
            .collect();
        areas[i].inside = inside(&polygons[i], &holes);
    }
    areas
}

fn polygon(segments: &[Segment], sides: &[Side]) -> Vec<P2> {
    let mut out = Vec::new();
    for s in sides {
        let g = &segments[s.segment];
        let n = if g.curve == Curve::Line { 1 } else { 32 };
        for k in 0..n {
            let t = k as f64 / n as f64;
            out.push(g.at(if s.forward { t } else { 1.0 - t }));
        }
    }
    out
}

fn ring_area(p: &[P2]) -> f64 {
    let n = p.len();
    0.5 * (0..n)
        .map(|i| p[i][0] * p[(i + 1) % n][1] - p[(i + 1) % n][0] * p[i][1])
        .sum::<f64>()
}

pub fn contains(ring: &[P2], p: P2) -> bool {
    let n = ring.len();
    let mut odd = false;
    for i in 0..n {
        let (a, b) = (ring[i], ring[(i + 1) % n]);
        if (a[1] > p[1]) != (b[1] > p[1])
            && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]
        {
            odd = !odd;
        }
    }
    odd
}

/// A point well inside: the middle of the widest crossing of a few levels.
fn inside(ring: &[P2], holes: &[Vec<P2>]) -> P2 {
    let lo = ring.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
    let hi = ring.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
    let mut best = (0.0, ring[0]);
    for k in 1..24 {
        let y = lo + (hi - lo) * (k as f64 + 0.137) / 24.3;
        let mut xs = Vec::new();
        for r in std::iter::once(ring).chain(holes.iter().map(Vec::as_slice)) {
            for i in 0..r.len() {
                let (a, b) = (r[i], r[(i + 1) % r.len()]);
                if (a[1] > y) != (b[1] > y) {
                    xs.push((b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]);
                }
            }
        }
        xs.sort_by(f64::total_cmp);
        for w in xs.as_chunks::<2>().0 {
            // Wide and high both: the distance to the nearer level end too.
            let room = (w[1] - w[0]).min(4.0 * (y - lo).min(hi - y));
            if room > best.0 {
                best = (room, [(w[0] + w[1]) / 2.0, y]);
            }
        }
    }
    best.1
}

/// The outline moved by `d` away from the material it encloses (into it for
/// a negative `d`). Lines on the axis (the second coordinate 0) stay. None
/// where the curves are no closed loops or an arc would vanish.
pub fn offset(curves: &[Segment], d: f64) -> Option<Vec<Segment>> {
    // Directed loops: (curve, walked from its start).
    let mut left: Vec<usize> = (0..curves.len()).collect();
    let mut loops: Vec<Vec<(usize, bool)>> = Vec::new();
    while let Some(first) = left.pop() {
        let mut walk = vec![(first, true)];
        let (start, mut at) = (curves[first].a, curves[first].b);
        while dist(at, start) > MERGE {
            let k = left
                .iter()
                .position(|&i| dist(curves[i].a, at) < MERGE || dist(curves[i].b, at) < MERGE)?;
            let i = left.swap_remove(k);
            let forward = dist(curves[i].a, at) < MERGE;
            at = if forward { curves[i].b } else { curves[i].a };
            walk.push((i, forward));
        }
        loops.push(walk);
    }
    let polygon = |walk: &[(usize, bool)]| -> Vec<P2> {
        walk.iter()
            .flat_map(|&(i, f)| {
                (0..16)
                    .map(move |k| k as f64 / 16.0)
                    .map(move |t| curves[i].at(if f { t } else { 1.0 - t }))
            })
            .collect()
    };
    let polygons: Vec<Vec<P2>> = loops.iter().map(|w| polygon(w)).collect();
    let area = |p: &[P2]| -> f64 {
        (0..p.len())
            .map(|i| p[i][0] * p[(i + 1) % p.len()][1] - p[(i + 1) % p.len()][0] * p[i][1])
            .sum()
    };
    let mut out = Vec::new();
    for (n, walk) in loops.iter().enumerate() {
        let depth = (0..loops.len())
            .filter(|&m| m != n && contains(&polygons[m], polygons[n][3]))
            .count();
        // The material on the left: outer loops counter-clockwise.
        let mut walk = walk.clone();
        if (area(&polygons[n]) > 0.0) != (depth % 2 == 0) {
            walk.reverse();
            walk.iter_mut().for_each(|w| w.1 = !w.1);
        }
        // Each carrier moved to the right, and where its ends go.
        let mut moved: Vec<Segment> = Vec::new();
        for &(i, forward) in &walk {
            let s = curves[i];
            moved.push(match s.curve {
                Curve::Line => {
                    let l = s.length().max(1e-30);
                    let sign = if forward { d } else { -d };
                    let n = [(s.b[1] - s.a[1]) / l * sign, -(s.b[0] - s.a[0]) / l * sign];
                    let on_axis = s.a[1].abs() < MERGE && s.b[1].abs() < MERGE;
                    if on_axis {
                        s
                    } else {
                        s.moved(&|p| [p[0] + n[0], p[1] + n[1]])
                    }
                }
                Curve::Arc { center, radius } => {
                    let r = radius + if forward { d } else { -d };
                    if r < MERGE {
                        return None;
                    }
                    let to = |p: P2| {
                        [
                            center[0] + (p[0] - center[0]) * r / radius,
                            center[1] + (p[1] - center[1]) * r / radius,
                        ]
                    };
                    Segment {
                        a: to(s.a),
                        b: to(s.b),
                        curve: Curve::Arc { center, radius: r },
                    }
                }
            });
        }
        let count = moved.len();
        if count == 1 {
            out.push(moved[0]);
            continue;
        }
        let ends: Vec<P2> = (0..count)
            .map(|k| {
                // Where the curve meets the next one.
                let (s, o) = (moved[k], moved[(k + 1) % count]);
                let p = if walk[k].1 { s.b } else { s.a };
                let q = if walk[(k + 1) % count].1 { o.a } else { o.b };
                if dist(p, q) < 0.05 * d.abs() {
                    return p;
                }
                s.crossings(&o)
                    .into_iter()
                    .min_by(|a, b| dist(*a, p).total_cmp(&dist(*b, p)))
                    .filter(|x| dist(*x, p) < 50.0 * d.abs())
                    .unwrap_or(p)
            })
            .collect();
        for k in 0..count {
            let (from, to) = (ends[(k + count - 1) % count], ends[k]);
            let (a, b) = if walk[k].1 { (from, to) } else { (to, from) };
            out.push(Segment {
                a,
                b,
                curve: moved[k].curve,
            });
        }
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rectangle(x0: f64, y0: f64, x1: f64, y1: f64) -> Vec<Segment> {
        vec![
            Segment::line([x0, y0], [x1, y0]),
            Segment::line([x1, y0], [x1, y1]),
            Segment::line([x1, y1], [x0, y1]),
            Segment::line([x0, y1], [x0, y0]),
        ]
    }

    #[test]
    fn a_divided_rectangle_has_two_areas_and_one_boundary() {
        let mut c = rectangle(0.0, 0.0, 4.0, 2.0);
        c.push(Segment::line([1.0, 0.0], [1.0, 2.0]));
        let a = Arrangement::new(c);
        let mut sizes: Vec<f64> = a.areas.iter().map(|x| x.area).collect();
        sizes.sort_by(f64::total_cmp);
        assert_eq!(sizes.len(), 2);
        assert!((sizes[0] - 2.0).abs() < 1e-9 && (sizes[1] - 6.0).abs() < 1e-9);
        assert_eq!(a.boundary(&[0, 1]).len(), 4);
    }

    #[test]
    fn a_ring_has_a_hole() {
        let mut c = rectangle(0.0, 0.0, 10.0, 10.0);
        c.push(Segment::arc([5.0, 5.0], 2.0, 0.0, TAU));
        let a = Arrangement::new(c);
        assert_eq!(a.areas.len(), 2);
        let ring = a.areas.iter().find(|x| !x.holes.is_empty()).unwrap();
        assert!((ring.area - (100.0 - 4.0 * PI)).abs() < 1e-6);
        assert!(dist(ring.inside, [5.0, 5.0]) > 2.0);
    }

    #[test]
    fn rounded_corners_are_walked_at_their_tangent_points() {
        let r = 1.0;
        let c = vec![
            Segment::line([0.0, 0.0], [4.0, 0.0]),
            Segment::line([4.0, 0.0], [4.0, 2.0]),
            Segment::arc([3.0, 2.0], r, 0.0, PI / 2.0),
            Segment::line([3.0, 3.0], [0.0, 3.0]),
            Segment::line([0.0, 3.0], [0.0, 0.0]),
        ];
        let a = Arrangement::new(c);
        assert_eq!(a.areas.len(), 1);
        assert!((a.areas[0].area - (11.0 + PI / 4.0)).abs() < 1e-9);
    }

    #[test]
    fn gaps_at_corners_close_and_loose_curves_go() {
        // A corner missing, a dangling line inside.
        let c = vec![
            Segment::line([0.0, 0.0], [3.5, 0.0]),
            Segment::line([4.0, 0.5], [4.0, 2.0]),
            Segment::line([4.0, 2.0], [0.0, 2.0]),
            Segment::line([0.0, 2.0], [0.0, 0.0]),
        ];
        assert!(Arrangement::new(c.clone()).areas.is_empty());
        let a = Arrangement::closed(c, 1.0);
        assert_eq!(a.areas.len(), 1);
        assert!((a.areas[0].area - 8.0).abs() < 1e-9);
    }

    #[test]
    fn overlapping_pieces_of_a_curve_merge() {
        let m = merge(vec![
            Segment::line([0.0, 0.0], [2.0, 0.0]),
            Segment::line([5.0, 0.0], [1.0, 0.0]),
            Segment::arc([0.0, 0.0], 1.0, 6.0, 6.5),
            Segment::arc([0.0, 0.0], 1.0, 0.1, 1.0),
        ]);
        assert_eq!(m.len(), 2);
        assert!((m[0].length() - 5.0).abs() < 1e-9);
        assert!((m[1].length() - (1.0 + TAU - 6.0)).abs() < 1e-9);
    }

    #[test]
    fn an_outline_is_moved_out_and_its_holes_in() {
        let square = |l: f64, h: f64| {
            let c = [[l, l], [h, l], [h, h], [l, h]];
            (0..4)
                .map(|i| Segment::line(c[i], c[(i + 1) % 4]))
                .collect::<Vec<_>>()
        };
        let mut curves = square(1.0, 9.0);
        curves.extend(square(3.0, 4.0));
        curves.push(Segment::arc([7.0, 7.0], 1.0, 0.0, TAU));
        let moved = offset(&curves, 0.1).unwrap();
        let has = |p: P2| moved.iter().any(|s| dist(s.a, p) < 1e-9);
        assert!(has([0.9, 0.9]) && has([9.1, 9.1]) && has([3.1, 3.1]) && has([3.9, 3.9]));
        assert!(
            moved.iter().any(
                |s| matches!(s.curve, Curve::Arc { radius, .. } if (radius - 0.9).abs() < 1e-9)
            )
        );
    }
}
