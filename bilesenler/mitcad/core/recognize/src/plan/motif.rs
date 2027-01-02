// SPDX-License-Identifier: MIT
//! Counted motifs of an outline: a stretch that repeats exactly, at equal
//! pitch, is one feature and a count.
//!
//! Two forms, both read from the outline alone and built only where the
//! measured volume is the same (`build/motif.rs`):
//!
//! - a **bump**: a piece of the outline that leaves a level line and comes
//!   back to it (a labyrinth tooth, a rib, a groove). Equal bumps on one
//!   level at equal pitch are a motif; the outline without them, a straight
//!   line where each was, is the envelope.
//! - a **cell**: the outline is the same after a turn of 360°/N about a
//!   point (a corrugated strip): one cell between two cuts across the wall
//!   and a count N.

use std::f64::consts::TAU;

use crate::arrangement::{Curve, MERGE, P2, Segment, dist};

use super::profile::Profile;

/// Coordinates nearer than this (mm) are one: a file's values come back
/// to a few 1e-7.
const SAME: f64 = 2e-6;

/// A piece of an outline, run from `start()` to `end()`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Edge {
    pub seg: Segment,
    pub forward: bool,
}

impl Edge {
    pub fn start(&self) -> P2 {
        if self.forward { self.seg.a } else { self.seg.b }
    }
    pub fn end(&self) -> P2 {
        if self.forward { self.seg.b } else { self.seg.a }
    }
    /// The point at the fraction `t` of the way.
    pub fn at(&self, t: f64) -> P2 {
        self.seg.at(if self.forward { t } else { 1.0 - t })
    }
    fn moved(&self, map: &dyn Fn(P2) -> P2) -> Self {
        Self {
            seg: self.seg.moved(map),
            forward: self.forward,
        }
    }
    /// The same piece, within `SAME`.
    fn like(&self, o: &Self) -> bool {
        let near = |a: P2, b: P2| dist(a, b) < SAME;
        if !near(self.start(), o.start()) || !near(self.end(), o.end()) {
            return false;
        }
        match (self.seg.curve, o.seg.curve) {
            (Curve::Line, Curve::Line) => true,
            (
                Curve::Arc { center, radius },
                Curve::Arc {
                    center: c,
                    radius: r,
                },
            ) => self.forward == o.forward && near(center, c) && (radius - r).abs() < SAME,
            _ => false,
        }
    }
}

/// The curves as closed loops, each run one way round. None where they
/// are not loops that touch nowhere (a point three curves meet at).
pub fn loops(curves: &[Segment]) -> Option<Vec<Vec<Edge>>> {
    let mut used = vec![false; curves.len()];
    let mut out = Vec::new();
    for first in 0..curves.len() {
        if used[first] {
            continue;
        }
        used[first] = true;
        let mut chain = vec![Edge {
            seg: curves[first],
            forward: true,
        }];
        // A whole circle is a loop of its own.
        if dist(curves[first].a, curves[first].b) < MERGE {
            if curves[first].curve == Curve::Line {
                return None;
            }
            out.push(chain);
            continue;
        }
        loop {
            let at = chain.last()?.end();
            if dist(at, chain[0].start()) < MERGE {
                break;
            }
            let mut next = None;
            for (i, c) in curves.iter().enumerate() {
                if used[i] {
                    continue;
                }
                for forward in [true, false] {
                    let e = Edge { seg: *c, forward };
                    if dist(e.start(), at) < MERGE {
                        if next.is_some() {
                            return None;
                        }
                        next = Some((i, e));
                    }
                }
            }
            let (i, e) = next?;
            used[i] = true;
            chain.push(e);
        }
        out.push(chain);
    }
    // No point is a corner of two loops, or twice of one.
    let corners: Vec<P2> = out.iter().flatten().map(Edge::start).collect();
    for (i, p) in corners.iter().enumerate() {
        if corners[..i].iter().any(|q| dist(*p, *q) < MERGE) {
            return None;
        }
    }
    Some(out)
}

/// Points along a chain of edges: its corners, and a few on each arc.
fn polygon(chain: &[Edge]) -> Vec<P2> {
    let mut out = Vec::new();
    for e in chain {
        out.push(e.start());
        if let Curve::Arc { .. } = e.seg.curve {
            let n = 24;
            out.extend((1..n).map(|k| e.at(f64::from(k) / f64::from(n))));
        }
    }
    out
}

fn area(ring: &[P2]) -> f64 {
    let n = ring.len();
    0.5 * (0..n)
        .map(|i| {
            let (p, q) = (ring[i], ring[(i + 1) % n]);
            p[0] * q[1] - q[0] * p[1]
        })
        .sum::<f64>()
}

/// The area a loop of lines and arcs encloses, with its sign (positive
/// run counter-clockwise): the corners' polygon and what each arc cuts
/// off its chord.
fn enclosed(ring: &[Edge]) -> f64 {
    ring.iter()
        .map(|e| {
            let (p, q) = (e.start(), e.end());
            let chord = 0.5 * (p[0] * q[1] - q[0] * p[1]);
            match e.seg.curve {
                Curve::Line => chord,
                Curve::Arc { center, radius } => {
                    let t = |p: P2| (p[1] - center[1]).atan2(p[0] - center[0]);
                    let turn = (t(e.seg.b) - t(e.seg.a)).rem_euclid(TAU);
                    let bow = 0.5 * radius * radius * (turn - turn.sin());
                    chord + if e.forward { bow } else { -bow }
                }
            }
        })
        .sum()
}

/// Whether the point is in the ring: crossings of a ray, counted.
fn within(ring: &[P2], p: P2) -> bool {
    let n = ring.len();
    let mut odd = false;
    for i in 0..n {
        let (a, b) = (ring[i], ring[(i + 1) % n]);
        if (a[1] > p[1]) != (b[1] > p[1])
            && p[0] < a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
        {
            odd = !odd;
        }
    }
    odd
}

/// Whether the point is in the material the loops enclose: in an odd
/// number of them.
fn material(rings: &[Vec<P2>], p: P2) -> bool {
    rings.iter().filter(|r| within(r, p)).count() % 2 == 1
}

/// Whether a point of an outline's plane is in the material the outline
/// encloses. None where the outline is no loops of lines and arcs.
pub fn in_material(profile: &Profile, p: P2) -> Option<bool> {
    if !profile.free.is_empty() {
        return None;
    }
    let rings: Vec<Vec<P2>> = loops(&profile.curves)?.iter().map(|r| polygon(r)).collect();
    Some(material(&rings, p))
}

/// A point well inside a ring: the middle of the widest stretch a level
/// line through it lies in.
fn interior(ring: &[P2]) -> Option<P2> {
    let (lo, hi) = ring
        .iter()
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
            (l.min(p[1]), h.max(p[1]))
        });
    let n = ring.len();
    let mut best: Option<(f64, P2)> = None;
    for share in [0.5, 0.382, 0.618, 0.25, 0.75] {
        let y = lo + share * (hi - lo);
        let mut xs: Vec<f64> = (0..n)
            .filter_map(|i| {
                let (a, b) = (ring[i], ring[(i + 1) % n]);
                ((a[1] > y) != (b[1] > y))
                    .then(|| a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]))
            })
            .collect();
        xs.sort_by(f64::total_cmp);
        for pair in xs.as_chunks::<2>().0 {
            let w = pair[1] - pair[0];
            if best.is_none_or(|b| w > b.0) {
                best = Some((w, [0.5 * (pair[0] + pair[1]), y]));
            }
        }
    }
    best.filter(|b| b.0 > 10.0 * SAME).map(|b| b.1)
}

/// Equal bumps on one level of an outline, at equal pitch.
#[derive(Debug, Clone)]
pub struct Motif {
    /// The coordinate they repeat along: 0 (in a turned outline: along
    /// the axis) or 1.
    pub way: usize,
    /// The level they stand on, in the other coordinate.
    pub level: f64,
    /// From one to the next, with its sign.
    pub pitch: f64,
    pub count: usize,
    /// The first one, from where it leaves the level to where it comes
    /// back.
    pub chain: Vec<Edge>,
    /// Material the envelope has not (a tooth, a rib), or a void in it
    /// (a groove).
    pub adds: bool,
    /// A point in the first one.
    pub inside: P2,
    /// Its area.
    pub area: f64,
}

impl Motif {
    /// The curves of the first one and the line on the level that closes
    /// it, and a point in it.
    pub fn profile(&self) -> Profile {
        let mut curves: Vec<Segment> = self.chain.iter().map(|e| e.seg).collect();
        curves.push(Segment::line(
            self.chain[self.chain.len() - 1].end(),
            self.chain[0].start(),
        ));
        Profile {
            curves,
            free: Vec::new(),
            inside: vec![self.inside],
        }
    }
    /// Where the first one starts on its level and how wide it is there.
    pub fn foot(&self) -> (f64, f64) {
        let (a, b) = (
            self.chain[0].start()[self.way],
            self.chain[self.chain.len() - 1].end()[self.way],
        );
        (a.min(b), (a - b).abs())
    }
    /// The length the row stands on: the stretch of the envelope's lines
    /// on the motif's level that holds all of the row, from where to
    /// where along the motif's coordinate. None where no such stretch
    /// holds it.
    pub fn length(&self, envelope: &Profile) -> Option<(f64, f64)> {
        let (w, o) = (self.way, 1 - self.way);
        let mut pieces: Vec<(f64, f64)> = envelope
            .curves
            .iter()
            .filter(|c| {
                c.curve == Curve::Line
                    && (c.a[o] - self.level).abs() < SAME
                    && (c.b[o] - self.level).abs() < SAME
            })
            .map(|c| (c.a[w].min(c.b[w]), c.a[w].max(c.b[w])))
            .collect();
        pieces.sort_by(|a, b| a.0.total_cmp(&b.0));
        let mut joined: Vec<(f64, f64)> = Vec::new();
        for p in pieces {
            match joined.last_mut() {
                Some(last) if p.0 <= last.1 + SAME => last.1 = last.1.max(p.1),
                _ => joined.push(p),
            }
        }
        let (start, width) = self.foot();
        let (lo, hi) = if self.pitch >= 0.0 {
            (start, start + self.pitch * (self.count - 1) as f64 + width)
        } else {
            (start + self.pitch * (self.count - 1) as f64, start + width)
        };
        joined
            .into_iter()
            .find(|(a, b)| *a <= lo + SAME && hi <= *b + SAME)
    }
    /// How far it reaches from the level, with its sign.
    pub fn height(&self) -> f64 {
        let o = 1 - self.way;
        polygon(&self.chain)
            .iter()
            .map(|p| p[o] - self.level)
            .fold(0.0, |m: f64, d| if d.abs() > m.abs() { d } else { m })
    }
    /// What it is, as its form tells: a void is a groove; material with
    /// its sides square to the level a rib; else a tooth.
    pub fn stem(&self) -> &'static str {
        if !self.adds {
            return "Groove";
        }
        let o = 1 - self.way;
        let square = |e: &Edge| {
            e.seg.curve == Curve::Line && (e.start()[self.way] - e.end()[self.way]).abs() < SAME
        };
        let flat =
            |e: &Edge| e.seg.curve == Curve::Line && (e.start()[o] - e.end()[o]).abs() < SAME;
        if self.chain.len() == 3
            && square(&self.chain[0])
            && flat(&self.chain[1])
            && square(&self.chain[2])
        {
            "Rib"
        } else {
            "Tooth"
        }
    }
}

/// An outline as an envelope and the motifs that stand on it.
#[derive(Debug, Clone)]
pub struct Split {
    pub envelope: Profile,
    pub motifs: Vec<Motif>,
}

/// A stretch of a loop between two corners on a level.
struct Bump {
    ring: usize,
    /// Its edges in the loop: `len` from `first`, round the end.
    first: usize,
    len: usize,
    level: f64,
    /// Above the level or below it.
    up: bool,
    forward: bool,
    chain: Vec<Edge>,
}

/// The longest run of places at equal steps among sorted ones: where it
/// starts and how many, two at least.
pub fn longest_run(places: &[f64]) -> Option<(usize, usize)> {
    let n = places.len();
    let mut best: Option<(usize, usize)> = None;
    let mut i = 0;
    while i + 1 < n {
        let step = places[i + 1] - places[i];
        let mut j = i + 1;
        while j + 1 < n && (places[j + 1] - places[j] - step).abs() < 2.0 * SAME {
            j += 1;
        }
        if step.abs() > 10.0 * SAME && best.is_none_or(|b| j - i + 1 > b.1) {
            best = Some((i, j - i + 1));
        }
        i = j;
    }
    best
}

/// The bumps of the loops along `way`.
fn bumps(rings: &[Vec<Edge>], way: usize) -> Vec<Bump> {
    let o = 1 - way;
    let mut out = Vec::new();
    for (r, ring) in rings.iter().enumerate() {
        let n = ring.len();
        if n < 4 {
            continue;
        }
        let mut levels: Vec<f64> = ring.iter().map(|e| e.start()[o]).collect();
        levels.sort_by(f64::total_cmp);
        levels.dedup_by(|a, b| (*a - *b).abs() < SAME);
        for level in levels {
            let on: Vec<usize> = (0..n)
                .filter(|&i| (ring[i].start()[o] - level).abs() < SAME)
                .collect();
            if on.len() < 3 {
                continue;
            }
            for (k, &first) in on.iter().enumerate() {
                let next = on[(k + 1) % on.len()];
                let len = (next + n - first) % n;
                if len < 2 {
                    continue;
                }
                let chain: Vec<Edge> = (0..len).map(|j| ring[(first + j) % n]).collect();
                // All of it to one side of the level.
                let offs: Vec<f64> = polygon(&chain)[1..].iter().map(|p| p[o] - level).collect();
                let up = offs[0] > 0.0;
                if offs.iter().any(|d| d.abs() < SAME || (*d > 0.0) != up) {
                    continue;
                }
                let run = chain[len - 1].end()[way] - chain[0].start()[way];
                if run.abs() < 10.0 * SAME {
                    continue;
                }
                out.push(Bump {
                    ring: r,
                    first,
                    len,
                    level,
                    up,
                    forward: run > 0.0,
                    chain,
                });
            }
        }
    }
    out
}

/// The outline as an envelope and counted motifs along the given
/// coordinates. None where nothing repeats, or the outline is no loops
/// of lines and arcs.
pub fn split(profile: &Profile, ways: &[usize]) -> Option<Split> {
    if !profile.free.is_empty() {
        return None;
    }
    let rings = loops(&profile.curves)?;
    let polygons: Vec<Vec<P2>> = rings.iter().map(|r| polygon(r)).collect();
    // The candidates: equal bumps of a level at equal pitch.
    struct Found {
        motif: Motif,
        ring: usize,
        /// (first edge, how many) of each.
        at: Vec<(usize, usize)>,
    }
    let mut found: Vec<Found> = Vec::new();
    for &way in ways {
        let mut all = bumps(&rings, way);
        while let Some(lead) = all.pop() {
            let shift = |b: &Bump| b.chain[0].start()[way] - lead.chain[0].start()[way];
            let alike = |b: &Bump| {
                let d = shift(b);
                b.ring == lead.ring
                    && (b.level - lead.level).abs() < SAME
                    && b.up == lead.up
                    && b.forward == lead.forward
                    && b.len == lead.len
                    && b.chain.iter().zip(&lead.chain).all(|(e, f)| {
                        e.like(&f.moved(&|p| {
                            let mut q = p;
                            q[way] += d;
                            q
                        }))
                    })
            };
            let mut group: Vec<Bump> = vec![];
            let mut k = 0;
            while k < all.len() {
                if alike(&all[k]) {
                    group.push(all.swap_remove(k));
                } else {
                    k += 1;
                }
            }
            group.push(lead);
            group.sort_by(|a, b| a.chain[0].start()[way].total_cmp(&b.chain[0].start()[way]));
            let places: Vec<f64> = group.iter().map(|b| b.chain[0].start()[way]).collect();
            let Some((from, count)) = longest_run(&places) else {
                continue;
            };
            let run = &group[from..from + count];
            // Counted from the one the outline reaches first.
            let (lead, pitch) = (&run[0], places[from + 1] - places[from]);
            let mut ring = polygon(&lead.chain);
            ring.push(lead.chain[lead.len - 1].end());
            let Some(inside) = interior(&ring) else {
                continue;
            };
            // Nothing else of the outline lies in one.
            let clear = run.iter().all(|b| {
                let mut ring = polygon(&b.chain);
                ring.push(b.chain[b.len - 1].end());
                rings.iter().enumerate().all(|(r, edges)| {
                    edges.iter().enumerate().all(|(i, e)| {
                        let own = r == b.ring && (i + edges.len() - b.first) % edges.len() <= b.len;
                        own || !within(&ring, e.start())
                    })
                })
            });
            if !clear {
                continue;
            }
            found.push(Found {
                motif: Motif {
                    way,
                    level: lead.level,
                    pitch,
                    count,
                    chain: lead.chain.clone(),
                    adds: material(&polygons, inside),
                    inside,
                    area: area(&ring).abs(),
                },
                ring: lead.ring,
                at: run.iter().map(|b| (b.first, b.len)).collect(),
            });
        }
    }
    // Most of a kind first, the smaller where as many: teeth, not the
    // gaps between them. Each edge goes into one motif.
    found.sort_by(|a, b| {
        b.motif
            .count
            .cmp(&a.motif.count)
            .then(a.motif.area.total_cmp(&b.motif.area))
    });
    let mut taken: Vec<Vec<bool>> = rings.iter().map(|r| vec![false; r.len()]).collect();
    let mut chords: Vec<Vec<Option<usize>>> = rings.iter().map(|r| vec![None; r.len()]).collect();
    let mut motifs = Vec::new();
    for f in found {
        let n = rings[f.ring].len();
        let edges = |(first, len): (usize, usize)| (0..len).map(move |j| (first + j) % n);
        if f.at.iter().any(|b| edges(*b).any(|i| taken[f.ring][i])) {
            continue;
        }
        for b in &f.at {
            for i in edges(*b) {
                taken[f.ring][i] = true;
            }
            chords[f.ring][b.0] = Some(b.1);
        }
        motifs.push(f.motif);
    }
    if motifs.is_empty() {
        return None;
    }
    // The envelope: a line where each one was, lines in one line joined.
    let mut curves = Vec::new();
    let mut outlines: Vec<Vec<P2>> = Vec::new();
    for (r, ring) in rings.iter().enumerate() {
        let n = ring.len();
        let mut edges: Vec<Edge> = Vec::new();
        for i in 0..n {
            if let Some(len) = chords[r][i] {
                edges.push(Edge {
                    seg: Segment::line(ring[i].start(), ring[(i + len - 1) % n].end()),
                    forward: true,
                });
            } else if !taken[r][i] {
                edges.push(ring[i]);
            }
        }
        let edges = joined(edges);
        if edges.len() < 2 {
            return None;
        }
        outlines.push(polygon(&edges));
        curves.extend(edges.iter().map(|e| e.seg));
    }
    // A point in each area of the envelope: the outline's own where it
    // still is one.
    let mut inside = Vec::new();
    for p in &profile.inside {
        if material(&outlines, *p) {
            inside.push(*p);
            continue;
        }
        // It was in a tooth: under the tooth's foot.
        let moved = motifs.iter().find_map(|m| {
            let o = 1 - m.way;
            let down = -m.height().signum();
            (0..m.count).find_map(|k| {
                let mut ring = polygon(&m.chain);
                ring.push(m.chain[m.chain.len() - 1].end());
                for q in &mut ring {
                    q[m.way] += m.pitch * k as f64;
                }
                if !within(&ring, *p) {
                    return None;
                }
                let (a, b) = (ring[0], ring[ring.len() - 1]);
                [0.5, 0.05, 0.005, 5e-4].into_iter().find_map(|d| {
                    let mut q = [0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])];
                    q[o] += down * d;
                    material(&outlines, q).then_some(q)
                })
            })
        });
        inside.push(moved?);
    }
    Some(Split {
        envelope: Profile {
            curves,
            free: Vec::new(),
            inside,
        },
        motifs,
    })
}

/// Lines that go on in one line as one, round the loop.
fn joined(mut edges: Vec<Edge>) -> Vec<Edge> {
    let straight = |a: &Edge, b: &Edge| {
        if a.seg.curve != Curve::Line || b.seg.curve != Curve::Line {
            return false;
        }
        let (p, q, r) = (a.start(), a.end(), b.end());
        let (u, v) = ([q[0] - p[0], q[1] - p[1]], [r[0] - q[0], r[1] - q[1]]);
        let (lu, lv) = (u[0].hypot(u[1]), v[0].hypot(v[1]));
        lu > 0.0
            && lv > 0.0
            && (u[0] * v[1] - u[1] * v[0]).abs() < 1e-9 * lu * lv
            && u[0] * v[0] + u[1] * v[1] > 0.0
    };
    let mut k = 0;
    while edges.len() > 2 && k < edges.len() {
        let next = (k + 1) % edges.len();
        if straight(&edges[k], &edges[next]) {
            let line = Edge {
                seg: Segment::line(edges[k].start(), edges[next].end()),
                forward: true,
            };
            edges[k] = line;
            edges.remove(next);
            if next == 0 {
                k -= 1;
            }
        } else {
            k += 1;
        }
    }
    edges
}

/// An outline that is the same after a turn about a point: one cell of
/// it and how many.
#[derive(Debug, Clone)]
pub struct Cells {
    pub center: P2,
    pub count: usize,
    /// One cell's outline, closed by the two cuts across the wall, and a
    /// point in it.
    pub cell: Profile,
}

/// The outline as one cell turned `count` times about a point: two loops
/// (a wall's two sides), each the same after a turn of 360°/count, cut
/// across from a corner of the one to the nearest of the other. None
/// unless it repeats three times or more.
pub fn cells(profile: &Profile) -> Option<Cells> {
    if !profile.free.is_empty() || profile.inside.len() != 1 {
        return None;
    }
    let rings = loops(&profile.curves)?;
    let [a, b] = &rings[..] else { return None };
    // The outer one first.
    let (outer, inner) = if area(&polygon(a)).abs() >= area(&polygon(b)).abs() {
        (a, b)
    } else {
        (b, a)
    };
    let n = outer.len();
    if n < 6 || inner.len() != n {
        return None;
    }
    // The point both turn about: the middle of their corners.
    let middle = |ring: &[Edge]| {
        let s = ring.iter().fold([0.0, 0.0], |s, e| {
            [s[0] + e.start()[0], s[1] + e.start()[1]]
        });
        [s[0] / ring.len() as f64, s[1] / ring.len() as f64]
    };
    let center = middle(outer);
    if dist(center, middle(inner)) > 100.0 * SAME {
        return None;
    }
    let turned = |p: P2, a: f64| {
        let (v, (s, c)) = ([p[0] - center[0], p[1] - center[1]], a.sin_cos());
        [
            center[0] + c * v[0] - s * v[1],
            center[1] + s * v[0] + c * v[1],
        ]
    };
    // The fewest edges after which a loop is itself again, turned.
    let period = |ring: &[Edge]| {
        (1..=n / 3).filter(|q| n % q == 0).find(|&q| {
            let angle = {
                let (p, r) = (ring[0].start(), ring[q].start());
                (r[1] - center[1]).atan2(r[0] - center[0])
                    - (p[1] - center[1]).atan2(p[0] - center[0])
            };
            let count = n / q;
            let step = TAU / count as f64;
            ((angle.abs() - step).abs() < 1e-6)
                && (0..n).all(|i| {
                    let e = ring[i].moved(&|p| turned(p, angle));
                    let f = &ring[(i + q) % n];
                    // Loosely: a turn spreads a file's rounding.
                    dist(e.start(), f.start()) < 50.0 * SAME
                        && dist(e.end(), f.end()) < 50.0 * SAME
                        && match (e.seg.curve, f.seg.curve) {
                            (Curve::Line, Curve::Line) => true,
                            (Curve::Arc { radius, .. }, Curve::Arc { radius: r, .. }) => {
                                (radius - r).abs() < 50.0 * SAME && e.forward == f.forward
                            }
                            _ => false,
                        }
                })
        })
    };
    let q = period(outer)?;
    if period(inner)? != q {
        return None;
    }
    let count = n / q;
    // Cut from the outer loop's first corner to the nearest of the inner.
    let from = outer[0].start();
    let near = (0..n)
        .min_by(|&i, &j| dist(inner[i].start(), from).total_cmp(&dist(inner[j].start(), from)))?;
    // The two loops run the same way round, or not.
    let same_way = area(&polygon(outer)) * area(&polygon(inner)) > 0.0;
    let mut curves: Vec<Segment> = outer[..q].iter().map(|e| e.seg).collect();
    let (start, end) = (outer[0].start(), outer[q % n].start());
    let (first, last) = if same_way {
        (near, (near + q) % n)
    } else {
        ((near + n - q) % n, near)
    };
    let mut k = first;
    while k != last {
        curves.push(inner[k].seg);
        k = (k + 1) % n;
    }
    let (near_start, near_end) = if same_way {
        (inner[first].start(), inner[last].start())
    } else {
        (inner[last].start(), inner[first].start())
    };
    curves.push(Segment::line(start, near_start));
    curves.push(Segment::line(end, near_end));
    // The cuts cross nothing else of the cell.
    let cell = loops(&curves)?;
    let [ring] = &cell[..] else { return None };
    let inside = interior(&polygon(ring))?;
    let whole: Vec<Vec<P2>> = rings.iter().map(|r| polygon(r)).collect();
    if !material(&whole, inside) {
        return None;
    }
    // One cell is the whole area's share.
    let all = (area(&polygon(outer)).abs() - area(&polygon(inner)).abs()) / count as f64;
    if (area(&polygon(ring)).abs() - all).abs() > 1e-3 * all {
        return None;
    }
    Some(Cells {
        center,
        count,
        cell: Profile {
            curves,
            free: Vec::new(),
            inside: vec![inside],
        },
    })
}

/// Rings stacked along a slant: sheets of one thickness, each a step
/// further along the axis and off it than the one before and joined to
/// it by a web at its start, so that a slot stays between two sheets.
/// The first has no web; the last may be of another length.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Stack {
    pub count: usize,
    /// Where the first sheet starts along the axis and its inner radius.
    pub start: P2,
    pub thickness: f64,
    /// From one sheet to the next: along the axis, off it.
    pub step: P2,
    /// How long a sheet is, and the last one.
    pub length: f64,
    pub last: f64,
    /// How wide the web is, before its sheet's start.
    pub web: f64,
}

impl Stack {
    /// The corners of the sheet `k` with its web (none for the first):
    /// counter-clockwise from its inner corner at its start.
    pub fn ring(&self, k: usize) -> Vec<P2> {
        let (x, r) = (
            self.start[0] + self.step[0] * k as f64,
            self.start[1] + self.step[1] * k as f64,
        );
        let (t, l) = (
            self.thickness,
            if k + 1 == self.count {
                self.last
            } else {
                self.length
            },
        );
        if k == 0 {
            return vec![[x, r], [x + l, r], [x + l, r + t], [x, r + t]];
        }
        let foot = r + t - self.step[1];
        vec![
            [x, r],
            [x + l, r],
            [x + l, r + t],
            [x - self.web, r + t],
            [x - self.web, foot],
            [x, foot],
        ]
    }
    /// The corners of the whole outline, counter-clockwise.
    pub fn outline(&self) -> Vec<P2> {
        let (n, t) = (self.count, self.thickness);
        let at = |k: usize| {
            [
                self.start[0] + self.step[0] * k as f64,
                self.start[1] + self.step[1] * k as f64,
            ]
        };
        let mut out = Vec::new();
        for k in 0..n {
            let [x, r] = at(k);
            out.push([x, r]);
            if k + 1 < n {
                let next = at(k + 1);
                out.extend([
                    [x + self.length, r],
                    [x + self.length, r + t],
                    [next[0], r + t],
                ]);
            } else {
                out.extend([[x + self.last, r], [x + self.last, r + t]]);
            }
        }
        for k in (1..n).rev() {
            let [x, r] = at(k);
            out.extend([[x - self.web, r + t], [x - self.web, r + t - self.step[1]]]);
        }
        out.push([self.start[0], self.start[1] + t]);
        out
    }
}

/// A loop's corners without those on a straight run.
fn corners(points: &[P2]) -> Vec<P2> {
    let n = points.len();
    (0..n)
        .filter(|&i| {
            let (a, b, c) = (points[(i + n - 1) % n], points[i], points[(i + 1) % n]);
            let cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]);
            cross.abs() > SAME * (dist(a, b) + dist(b, c)).max(1.0)
        })
        .map(|i| points[i])
        .collect()
}

/// Whether two loops have the same corners in the same order, from
/// wherever each starts and whichever way round it runs.
fn same_loop(a: &[P2], b: &[P2]) -> bool {
    let n = a.len();
    n == b.len()
        && (0..n).any(|shift| {
            (0..n).all(|i| dist(a[i], b[(i + shift) % n]) < 50.0 * SAME)
                || (0..n).all(|i| dist(a[i], b[(shift + n - i) % n]) < 50.0 * SAME)
        })
}

/// A turned outline as stacked rings, where it is such: one loop of
/// lines along and across the axis whose levels are those of three or
/// more sheets of one thickness at equal steps, and whose corners are
/// those of such a stack.
pub fn stack(profile: &Profile) -> Option<Stack> {
    if !profile.free.is_empty() {
        return None;
    }
    let rings = loops(&profile.curves)?;
    let [ring] = &rings[..] else { return None };
    if ring.iter().any(|e| e.seg.curve != Curve::Line) {
        return None;
    }
    let points = corners(&polygon(ring));
    let n = points.len();
    // The lines along the axis: (level, from, to).
    let mut level: Vec<[f64; 3]> = Vec::new();
    for i in 0..n {
        let (a, b) = (points[i], points[(i + 1) % n]);
        if (a[1] - b[1]).abs() < SAME {
            level.push([a[1], a[0].min(b[0]), a[0].max(b[0])]);
        } else if (a[0] - b[0]).abs() > SAME {
            return None;
        }
    }
    let mut levels: Vec<f64> = level.iter().map(|l| l[0]).collect();
    levels.sort_by(f64::total_cmp);
    levels.dedup_by(|a, b| (*a - *b).abs() < SAME);
    let count = levels.len() / 2;
    if count < 3 || levels.len() != 2 * count {
        return None;
    }
    let on = |r: f64| -> Vec<[f64; 3]> {
        level
            .iter()
            .filter(|l| (l[0] - r).abs() < SAME)
            .copied()
            .collect()
    };
    // The sheets' inner sides: one line on each of their levels.
    let (first, second) = (on(levels[0]), on(levels[2]));
    let ([first], [second]) = (&first[..], &second[..]) else {
        return None;
    };
    let last = on(levels[2 * count - 2]);
    let [last] = &last[..] else { return None };
    let web = second[1]
        - on(levels[3])
            .iter()
            .map(|l| l[1])
            .fold(f64::INFINITY, f64::min);
    let found = Stack {
        count,
        start: [first[1], levels[0]],
        thickness: levels[1] - levels[0],
        step: [second[1] - first[1], levels[2] - levels[0]],
        length: first[2] - first[1],
        last: last[2] - last[1],
        web,
    };
    let sound = found.thickness > SAME
        && found.step[0] > SAME
        && found.step[1] > found.thickness
        && found.web > SAME;
    (sound && same_loop(&corners(&found.outline()), &points)).then_some(found)
}

/// A wavy band that is one wall of even thickness folded to and fro
/// about a point: its centre line has sharp corners in turn on two
/// circles (crests on the outer, roots on the inner), evenly round the
/// point, each rounded by a bend. With these values the band closes for
/// any count of waves.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Zigzag {
    pub center: P2,
    pub count: usize,
    /// Where the centre line's corners would be, were they sharp: from
    /// the centre.
    pub crest: f64,
    pub root: f64,
    /// The radii of the centre line's bends there.
    pub crest_bend: f64,
    pub root_bend: f64,
    pub thickness: f64,
    /// The angle of a root about the centre.
    pub angle: f64,
}

impl Zigzag {
    /// Half a wave's angle about the centre.
    pub fn half(&self, count: usize) -> f64 {
        0.5 * TAU / count as f64
    }
    /// The angle of a wall to the ray through the root it starts from.
    pub fn lean(&self, count: usize) -> f64 {
        let a = self.half(count);
        (self.crest * a.sin()).atan2(self.crest * a.cos() - self.root)
    }
    /// How far the centres of the bends are from the band's centre: the
    /// crests' and the roots'.
    pub fn bends(&self, count: usize) -> (f64, f64) {
        let (a, lean) = (self.half(count), self.lean(count));
        (
            self.crest - self.crest_bend / (lean - a).sin(),
            self.root + self.root_bend / lean.sin(),
        )
    }
    /// The points of one wave's outline, from the ray through one crest
    /// to that through the next, the root between them: the centres of
    /// the bends at the first crest, the root and the second crest; then
    /// for the outer side and the inner side each: where it starts on
    /// the first ray, the ends of its first wall, the ends of its second
    /// wall, where it ends on the second ray.
    pub fn points(&self, count: usize) -> ([P2; 3], [[P2; 6]; 2]) {
        let (a, lean) = (self.half(count), self.lean(count));
        let (ca, cb) = self.bends(count);
        let at = |r: f64, t: f64| {
            [
                self.center[0] + r * (self.angle + t).cos(),
                self.center[1] + r * (self.angle + t).sin(),
            ]
        };
        let from = |c: P2, r: f64, t: f64| {
            [
                c[0] + r * (self.angle + t).cos(),
                c[1] + r * (self.angle + t).sin(),
            ]
        };
        let quarter = 0.25 * TAU;
        let centers = [at(ca, -a), at(cb, 0.0), at(ca, a)];
        let side = |sign: f64| {
            let (ra, rb) = (
                self.crest_bend + sign * 0.5 * self.thickness,
                self.root_bend - sign * 0.5 * self.thickness,
            );
            [
                at(ca + ra, -a),
                from(centers[0], ra, quarter - lean),
                from(centers[1], rb, -quarter - lean),
                from(centers[1], rb, quarter + lean),
                from(centers[2], ra, lean - quarter),
                at(ca + ra, a),
            ]
        };
        (centers, [side(1.0), side(-1.0)])
    }
    /// One wave's outline for a count, closed along the two rays, and a
    /// point in it.
    pub fn cell(&self, count: usize) -> Profile {
        let (c, [o, i]) = self.points(count);
        let arc = |center: P2, a: P2, b: P2| {
            // The short way round, counter-clockwise from its start.
            let (u, v) = (
                [a[0] - center[0], a[1] - center[1]],
                [b[0] - center[0], b[1] - center[1]],
            );
            let (a, b) = if u[0] * v[1] - u[1] * v[0] > 0.0 {
                (a, b)
            } else {
                (b, a)
            };
            Segment {
                a,
                b,
                curve: Curve::Arc {
                    center,
                    radius: dist(center, a),
                },
            }
        };
        let side = |p: &[P2; 6]| {
            [
                arc(c[0], p[0], p[1]),
                Segment::line(p[1], p[2]),
                arc(c[1], p[2], p[3]),
                Segment::line(p[3], p[4]),
                arc(c[2], p[4], p[5]),
            ]
        };
        let mut curves: Vec<Segment> = side(&o).to_vec();
        curves.push(Segment::line(o[5], i[5]));
        curves.extend(side(&i));
        curves.push(Segment::line(i[0], o[0]));
        let mid = |a: P2, b: P2| [0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])];
        Profile {
            curves,
            free: Vec::new(),
            inside: vec![mid(mid(o[3], o[4]), mid(i[3], i[4]))],
        }
    }
}

/// The band of an outline of cells as a folded wall, where it is one:
/// both loops are lines and arcs in turn; every arc of the outer loop
/// has one of the inner about the same point, a thickness apart; those
/// with the larger radius outside (crests) and those with the larger
/// inside (roots) are each alike and lie in turn, evenly round the
/// centre; and the walls are those of such a band (the lean the bends'
/// places give is the lean the file's walls have).
pub fn zigzag(profile: &Profile, cells: &Cells) -> Option<Zigzag> {
    let rings = loops(&profile.curves)?;
    let [a, b] = &rings[..] else { return None };
    let (outer, inner) = if area(&polygon(a)).abs() >= area(&polygon(b)).abs() {
        (a, b)
    } else {
        (b, a)
    };
    let (center, count) = (cells.center, cells.count);
    let arcs = |ring: &[Edge]| -> Vec<(P2, f64)> {
        ring.iter()
            .filter_map(|e| match e.seg.curve {
                Curve::Arc { center, radius } => Some((center, radius)),
                Curve::Line => None,
            })
            .collect()
    };
    let (out, inn) = (arcs(outer), arcs(inner));
    if out.len() != 2 * count
        || inn.len() != 2 * count
        || outer.len() != 4 * count
        || inner.len() != 4 * count
    {
        return None;
    }
    // (angle about the centre, from the centre, radius outside, inside).
    let mut crests: Vec<[f64; 4]> = Vec::new();
    let mut roots: Vec<[f64; 4]> = Vec::new();
    for (c, r) in &out {
        let (_, q) = inn.iter().find(|(d, _)| dist(*c, *d) < 50.0 * SAME)?;
        let v = [c[0] - center[0], c[1] - center[1]];
        let found = [v[1].atan2(v[0]), v[0].hypot(v[1]), *r, *q];
        if r > q {
            crests.push(found);
        } else {
            roots.push(found);
        }
    }
    if crests.len() != count || roots.len() != count {
        return None;
    }
    let alike = |list: &[[f64; 4]]| {
        list.iter()
            .all(|x| (1..4).all(|k| (x[k] - list[0][k]).abs() < 50.0 * SAME))
    };
    if !alike(&crests) || !alike(&roots) {
        return None;
    }
    let (crest, root) = (crests[0], roots[0]);
    let thickness = crest[2] - crest[3];
    if thickness <= 0.0 || (root[3] - root[2] - thickness).abs() > 50.0 * SAME {
        return None;
    }
    // Evenly round: every bend half a wave from the root it is counted
    // from, crests at the odd halves.
    let half = 0.5 * TAU / count as f64;
    let on = |list: &[[f64; 4]], odd: bool| {
        list.iter().all(|x| {
            let t = (x[0] - root[0]) / half;
            let k = t.round();
            (t - k).abs() * half * x[1] < 50.0 * SAME && (k as i64).rem_euclid(2) == i64::from(odd)
        })
    };
    if !on(&crests, true) || !on(&roots, false) {
        return None;
    }
    let (crest_bend, root_bend) = (0.5 * (crest[2] + crest[3]), 0.5 * (root[2] + root[3]));
    // The lean of the walls for which the bends are where the file has
    // them: found between a wall along the ray and one square to it.
    let places = |lean: f64| {
        let h = crest[1] + crest_bend / (lean - half).sin();
        let l = root[1] - root_bend / lean.sin();
        (h, l)
    };
    let off = |lean: f64| {
        let (h, l) = places(lean);
        (h * half.sin()).atan2(h * half.cos() - l) - lean
    };
    let (mut lo, mut hi) = (half + 1e-6, 0.5 * TAU - 1e-6);
    if off(lo) * off(hi) > 0.0 {
        return None;
    }
    for _ in 0..200 {
        let mid = 0.5 * (lo + hi);
        if off(lo) * off(mid) <= 0.0 {
            hi = mid;
        } else {
            lo = mid;
        }
    }
    let (h, l) = places(0.5 * (lo + hi));
    let found = Zigzag {
        center,
        count,
        crest: h,
        root: l,
        crest_bend,
        root_bend,
        thickness,
        angle: root[0],
    };
    // The file's band is that band: as much area in every wave.
    let all = (enclosed(outer).abs() - enclosed(inner).abs()) / count as f64;
    let made = loops(&found.cell(count).curves)?;
    let [ring] = &made[..] else { return None };
    ((enclosed(ring).abs() - all).abs() < 1e-6 * all).then_some(found)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn outline(points: &[P2]) -> Profile {
        let n = points.len();
        Profile {
            curves: (0..n)
                .map(|i| Segment::line(points[i], points[(i + 1) % n]))
                .collect(),
            free: Vec::new(),
            inside: vec![[0.5, 31.0]],
        }
    }

    /// A sleeve 30 long between the radii 30 and 34 with knife teeth 3
    /// high, 2 wide at the root and 0.4 at the tip, 5 apart from 4.
    fn labyrinth(teeth: usize) -> Profile {
        let mut p = vec![[0.0, 30.0], [30.0, 30.0], [30.0, 34.0]];
        for k in (0..teeth).rev() {
            let x = 4.0 + 5.0 * k as f64;
            p.extend([[x + 2.0, 34.0], [x + 1.2, 37.0], [x + 0.8, 37.0], [x, 34.0]]);
        }
        p.push([0.0, 34.0]);
        outline(&p)
    }

    /// The band of the corpus' wiggle strip: a polygon of `n` crests at
    /// 65 and roots at 62 between, its corners rounded by 1, as a wall
    /// 0.4 thick; drawn here from its lines and arcs.
    fn band(n: usize) -> (Zigzag, Profile) {
        let z = Zigzag {
            center: [3.0, -2.0],
            count: n,
            crest: 65.0,
            root: 62.0,
            crest_bend: 1.0,
            root_bend: 1.0,
            thickness: 0.4,
            angle: 0.3,
        };
        let step = TAU / n as f64;
        let mut curves = Vec::new();
        for k in 0..n {
            let turned = Zigzag {
                angle: z.angle + step * k as f64,
                ..z
            };
            // Without the two cuts along the rays.
            let cell = turned.cell(n).curves;
            curves.extend(cell[..5].iter().chain(&cell[6..11]).copied());
        }
        // The arcs at the crests are in two halves: joined as a file has them.
        let mut joined: Vec<Segment> = Vec::new();
        for c in curves {
            let other = joined.iter().position(|d| match (c.curve, d.curve) {
                (
                    Curve::Arc { center, radius },
                    Curve::Arc {
                        center: e,
                        radius: r,
                    },
                ) => {
                    dist(center, e) < 1e-9
                        && (radius - r).abs() < 1e-9
                        && (dist(c.a, d.b) < 1e-9 || dist(c.b, d.a) < 1e-9)
                }
                _ => false,
            });
            match other {
                Some(i) => {
                    let d = joined[i];
                    let (a, b) = if dist(c.a, d.b) < 1e-9 {
                        (d.a, c.b)
                    } else {
                        (c.a, d.b)
                    };
                    joined[i] = Segment { a, b, ..d };
                }
                None => joined.push(c),
            }
        }
        let inside = z.cell(n).inside;
        (
            z,
            Profile {
                curves: joined,
                free: Vec::new(),
                inside,
            },
        )
    }

    /// The corpus' stacked ring liner: `n` rings 1.2 thick, 26 on and
    /// 3.7 out each, 34 long with their lips (the last 26), webs 1.2 wide.
    fn rings(n: usize) -> Stack {
        Stack {
            count: n,
            start: [0.0, 60.0],
            thickness: 1.2,
            step: [26.0, 3.7],
            length: 34.0,
            last: 26.0,
            web: 1.2,
        }
    }

    #[test]
    fn stacked_rings_are_read_with_their_step_and_their_last() {
        // As the generator draws the three: its own list of corners.
        let p = [
            [0.0, 60.0],
            [34.0, 60.0],
            [34.0, 61.2],
            [26.0, 61.2],
            [26.0, 63.7],
            [60.0, 63.7],
            [60.0, 64.9],
            [52.0, 64.9],
            [52.0, 67.4],
            [78.0, 67.4],
            [78.0, 68.6],
            [50.8, 68.6],
            [50.8, 64.9],
            [24.8, 64.9],
            [24.8, 61.2],
            [0.0, 61.2],
        ];
        // The other way round, from another corner, and one run in two.
        let mut q: Vec<P2> = p.iter().rev().copied().collect();
        q.rotate_left(5);
        q.insert(
            0,
            [
                0.5 * (q[0][0] + q[q.len() - 1][0]),
                0.5 * (q[0][1] + q[q.len() - 1][1]),
            ],
        );
        let found = stack(&outline(&q)).unwrap();
        let want = rings(3);
        assert_eq!(found.count, 3);
        for (a, b) in [
            (found.start[0], want.start[0]),
            (found.start[1], want.start[1]),
            (found.thickness, want.thickness),
            (found.step[0], want.step[0]),
            (found.step[1], want.step[1]),
            (found.length, want.length),
            (found.last, want.last),
            (found.web, want.web),
        ] {
            assert!((a - b).abs() < 1e-9, "{a} for {b}");
        }
        // Five rings are read as five; the rings' own corners are theirs.
        assert_eq!(stack(&outline(&rings(5).outline())).unwrap().count, 5);
        assert_eq!(want.ring(0).len(), 4);
        assert_eq!(want.ring(1)[4], [24.8, 61.2]);
        assert_eq!(want.ring(2)[1], [78.0, 67.4]);
        // Two rings repeat nothing; a ring out of step is no stack; the
        // louvre ring of the corpus (two walls, one web) is none.
        assert!(stack(&outline(&rings(2).outline())).is_none());
        let mut off = p;
        off[5][0] += 0.5;
        off[6][0] += 0.5;
        assert!(stack(&outline(&off)).is_none());
        let louvre = [
            [0.0, 60.0],
            [40.0, 60.0],
            [40.0, 61.5],
            [28.0, 61.5],
            [28.0, 65.0],
            [70.0, 65.0],
            [70.0, 66.5],
            [26.0, 66.5],
            [26.0, 61.5],
            [0.0, 61.5],
        ];
        assert!(stack(&outline(&louvre)).is_none());
    }

    #[test]
    fn a_folded_band_is_read_with_its_corners_bends_and_thickness() {
        let (z, profile) = band(40);
        let cells = cells(&profile).unwrap();
        assert_eq!(cells.count, 40);
        let found = zigzag(&profile, &cells).unwrap();
        assert!((found.crest - 65.0).abs() < 1e-6 && (found.root - 62.0).abs() < 1e-6);
        assert!((found.crest_bend - 1.0).abs() < 1e-6 && (found.root_bend - 1.0).abs() < 1e-6);
        assert!((found.thickness - 0.4).abs() < 1e-6);
        // A root's ray, whichever.
        let turn = ((found.angle - z.angle) / (TAU / 40.0)).rem_euclid(1.0);
        assert!(turn < 1e-6 || turn > 1.0 - 1e-6);
        // The values the corpus' strip has: the bends' centres.
        let (ca, cb) = found.bends(40);
        assert!((ca - 63.804029).abs() < 1e-5 && (cb - 63.140772).abs() < 1e-5);
        // Another count closes too: its cell ends on the rays of its
        // own half angle, at the same distance from the centre.
        for n in [39, 41] {
            let (_, [o, i]) = found.points(n);
            let r = |p: P2| dist(p, found.center);
            assert!((r(o[0]) - r(o[5])).abs() < 1e-9 && (r(i[0]) - r(i[5])).abs() < 1e-9);
            let t = |p: P2| (p[1] - found.center[1]).atan2(p[0] - found.center[0]);
            assert!(((t(o[5]) - t(o[0])).rem_euclid(TAU) - TAU / n as f64).abs() < 1e-9);
            // And is the band of that count: as much area in a wave.
            let (_, other) = band(n);
            let rings = loops(&other.curves).unwrap();
            let all = (enclosed(&rings[0]).abs() - enclosed(&rings[1]).abs()).abs() / n as f64;
            let cell = loops(&found.cell(n).curves).unwrap();
            assert!((enclosed(&cell[0]).abs() - all).abs() < 1e-9 * all);
        }
        // A band whose roots are not half way between its crests is none.
        let mut moved = profile.clone();
        for c in &mut moved.curves {
            if let Curve::Arc { center, radius } = &mut c.curve
                && (dist(*center, z.center) - cb).abs() < 1e-6
            {
                *radius += 0.01;
            }
        }
        assert!(zigzag(&moved, &cells).is_none());
    }

    #[test]
    fn a_row_of_teeth_stands_on_a_length_of_the_envelope() {
        // Five teeth 2 wide, 5 apart from 4, on the level from 0 to 30.
        let s = split(&labyrinth(5), &[0]).unwrap();
        let m = &s.motifs[0];
        let (start, width) = m.foot();
        assert!((start - 4.0).abs() < 1e-9 && (width - 2.0).abs() < 1e-9);
        let (lo, hi) = m.length(&s.envelope).unwrap();
        assert!(lo.abs() < 1e-9 && (hi - 30.0).abs() < 1e-9);
        // 4 before the first, 4 after the last: centred on it.
        assert_eq!(
            crate::plan::rows::centred(start, m.pitch, m.count, (lo, hi - width)),
            Some(4.0)
        );
    }

    #[test]
    fn teeth_at_equal_pitch_are_one_tooth_and_a_count() {
        let s = split(&labyrinth(5), &[0]).unwrap();
        assert_eq!(s.motifs.len(), 1);
        let m = &s.motifs[0];
        assert_eq!((m.count, m.adds, m.stem()), (5, true, "Tooth"));
        assert!((m.pitch.abs() - 5.0).abs() < 1e-9 && (m.level - 34.0).abs() < 1e-9);
        assert!((m.height() - 3.0).abs() < 1e-9);
        assert!((m.area - 3.6).abs() < 1e-9);
        // The first one: the others are `pitch` further on.
        let x0 = m.chain[0].start()[0].min(m.chain[2].end()[0]);
        let first = if m.pitch > 0.0 { 4.0 } else { 24.0 };
        assert!((x0 - first).abs() < 1e-9);
        // What is left is the sleeve: four lines.
        assert_eq!(s.envelope.curves.len(), 4);
        assert_eq!(s.envelope.inside, vec![[0.5, 31.0]]);
        // Not off the axis: a turned ring cannot be moved that way.
        assert!(split(&labyrinth(5), &[1]).is_none());
        // One tooth is no motif.
        assert!(split(&labyrinth(1), &[0]).is_none());
    }

    #[test]
    fn grooves_and_ribs_are_told_by_their_form() {
        // Two grooves 3 wide and 2 deep at 8 and 19 in the outer wall.
        let p = outline(&[
            [0.0, 40.0],
            [30.0, 40.0],
            [30.0, 50.0],
            [22.0, 50.0],
            [22.0, 48.0],
            [19.0, 48.0],
            [19.0, 50.0],
            [11.0, 50.0],
            [11.0, 48.0],
            [8.0, 48.0],
            [8.0, 50.0],
            [0.0, 50.0],
        ]);
        let p = Profile {
            inside: vec![[1.0, 45.0]],
            ..p
        };
        let s = split(&p, &[0]).unwrap();
        let m = &s.motifs[0];
        assert_eq!((m.count, m.adds, m.stem()), (2, false, "Groove"));
        assert!((m.pitch.abs() - 11.0).abs() < 1e-9 && (m.height() + 2.0).abs() < 1e-9);
        assert_eq!(s.envelope.curves.len(), 4);
        // Four ribs 2 wide and 5 high, 15 apart.
        let mut q = vec![[0.0, 100.0], [70.0, 100.0], [70.0, 102.0]];
        for k in (0..4).rev() {
            let x = 10.0 + 15.0 * f64::from(k);
            q.extend([[x + 2.0, 102.0], [x + 2.0, 107.0], [x, 107.0], [x, 102.0]]);
        }
        q.push([0.0, 102.0]);
        let q = Profile {
            inside: vec![[1.0, 101.0]],
            ..outline(&q)
        };
        let s = split(&q, &[0]).unwrap();
        assert_eq!(s.motifs.len(), 1);
        let m = &s.motifs[0];
        assert_eq!((m.count, m.adds, m.stem()), (4, true, "Rib"));
        // One moved by a tenth: the three at equal pitch are the motif,
        // the fourth stays in the envelope.
        let mut r = q.clone();
        for c in &mut r.curves {
            for p in [&mut c.a, &mut c.b] {
                if p[0] > 54.0 && p[0] < 58.0 {
                    p[0] += 0.1;
                }
            }
        }
        let s = split(&r, &[0]).unwrap();
        assert_eq!(s.motifs[0].count, 3);
        assert_eq!(s.envelope.curves.len(), 8);
    }

    #[test]
    fn a_point_in_a_tooth_moves_under_it() {
        let mut p = labyrinth(5);
        p.inside = vec![[5.0, 35.0]];
        let s = split(&p, &[0]).unwrap();
        let q = s.envelope.inside[0];
        assert!(q[1] < 34.0 && q[1] > 30.0);
    }

    #[test]
    fn the_longest_run_of_equal_steps() {
        assert_eq!(longest_run(&[4.0, 9.0, 14.0, 19.0, 24.0]), Some((0, 5)));
        assert_eq!(longest_run(&[0.0, 4.0, 9.0, 14.0, 30.0]), Some((1, 3)));
        assert_eq!(longest_run(&[8.0, 19.0]), Some((0, 2)));
        assert_eq!(longest_run(&[8.0]), None);
    }

    #[test]
    fn a_wavy_band_is_one_wave_and_a_count() {
        // Twelve waves: corners alternately at 62 and 65, the wall 0.4
        // thick radially (lines only).
        let n = 12;
        let ring = |d: f64| -> Vec<P2> {
            (0..2 * n)
                .map(|i| {
                    let r = d + if i % 2 == 0 { 65.0 } else { 62.0 };
                    let a = TAU * f64::from(i) / f64::from(2 * n);
                    [3.0 + r * a.cos(), -2.0 + r * a.sin()]
                })
                .collect()
        };
        let (o, i) = (ring(0.2), ring(-0.2));
        let mut curves: Vec<Segment> = (0..o.len())
            .map(|k| Segment::line(o[k], o[(k + 1) % o.len()]))
            .collect();
        curves.extend((0..i.len()).map(|k| Segment::line(i[(k + 1) % i.len()], i[k])));
        let p = Profile {
            curves,
            free: Vec::new(),
            inside: vec![[3.0 + 65.0, -2.0]],
        };
        let c = cells(&p).unwrap();
        assert_eq!(c.count, 12);
        assert!(dist(c.center, [3.0, -2.0]) < 1e-9);
        // Two edges of each side and the two cuts.
        assert_eq!(c.cell.curves.len(), 6);
        // A plain ring of two circles is no cells.
        let plain = Profile {
            curves: vec![
                Segment::arc([0.0, 0.0], 10.0, 0.0, TAU),
                Segment::arc([0.0, 0.0], 8.0, 0.0, TAU),
            ],
            free: Vec::new(),
            inside: vec![[9.0, 0.0]],
        };
        assert!(cells(&plain).is_none());
    }
}
