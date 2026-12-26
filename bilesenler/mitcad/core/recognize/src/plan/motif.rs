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
