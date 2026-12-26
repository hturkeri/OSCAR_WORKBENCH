// SPDX-License-Identifier: MIT
//! The sections a free-form body was skinned through, read from its own
//! surfaces. A loft's side is a B-spline surface whose curves at a fixed
//! value of the parameter along the loft are its sections: where those
//! curves of all the body's free-form faces lie in planes square to one
//! direction, and join into one outline in each, they are the sections
//! themselves, with the file's own poles and knots, at any height. No
//! plane is cut and nothing is fitted. Whether the sections are one
//! outline turned, scaled and shifted is measured on their poles.

use crate::arrangement::{P2, Segment};
use crate::curves;
use crate::geom::{Vec3, dot, mul, norm, sub, unit};
use crate::plan::profile::{Plane, Profile};
use crate::surfaces::{Curve3, Patch, Skins, newell};

/// How far (mm) the poles of a section may lie off its plane, and its
/// pieces' ends from one another.
const FLAT: f64 = 1e-6;
const JOIN: f64 = 1e-5;
/// How far (mm) a pole may lie from where the turned and scaled first
/// section puts it.
const SAME: f64 = 1e-6;

/// The free-form faces of a body as a stack of sections.
#[derive(Debug, Clone)]
pub struct Stacked {
    /// The direction the sections' planes are square to.
    pub n: Vec3,
    /// A point heights are measured from.
    pub origin: Vec3,
    /// Each surface, and its parameter that runs along the stack.
    sides: Vec<(Patch, usize)>,
    /// The surfaces in the order they follow each other round a section,
    /// and whether each runs against that order.
    order: Vec<(usize, bool)>,
    /// From where to where the surfaces all reach.
    pub range: (f64, f64),
}

/// A section of a stack in a plane's coordinates.
#[derive(Debug, Clone)]
pub struct Section {
    pub profile: Profile,
    /// Points round it, in order.
    pub ring: Vec<P2>,
    /// The poles of its pieces, in order: the same count in every
    /// section of the stack.
    pub poles: Vec<P2>,
    /// Some pole has a weight of its own.
    pub rational: bool,
}

fn height(n: Vec3, origin: Vec3, p: Vec3) -> f64 {
    dot(sub(p, origin), n)
}

/// The heights the poles of a curve span.
fn spread(c: &Curve3, n: Vec3, origin: Vec3) -> (f64, f64) {
    c.places()
        .iter()
        .map(|p| height(n, origin, *p))
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
            (l.min(t), h.max(t))
        })
}

/// The parameter of a surface along which its curves across lie in
/// planes square to `n`, each at another height.
fn along(patch: &Patch, n: Vec3, origin: Vec3) -> Option<usize> {
    (0..2).rev().find(|&k| {
        let [a, b] = patch.range(k);
        let mut heights = Vec::new();
        for i in 0..5 {
            let (lo, hi) = spread(&patch.iso(k, a + (b - a) * i as f64 / 4.0), n, origin);
            if hi - lo > FLAT {
                return false;
            }
            heights.push(lo);
        }
        let rising = heights[4] > heights[0];
        heights
            .windows(2)
            .all(|w| (w[1] > w[0]) == rising && (w[1] - w[0]).abs() > FLAT)
    })
}

impl Stacked {
    /// The stack the free-form surfaces of a body are, where they are
    /// one: every surface with its curves across in planes square to one
    /// direction (that of `toward` where given: the side the heights
    /// grow to), the curves at one height one closed outline.
    pub fn read(skins: &Skins, origin: Vec3, toward: Option<Vec3>) -> Option<Self> {
        if skins.other > 0 || skins.patches.is_empty() {
            return None;
        }
        let most = skins
            .patches
            .iter()
            .max_by_key(|p| p.count[0] * p.count[1])?;
        let mut n = None;
        for k in [1, 0] {
            let [a, b] = most.range(k);
            let (normal, _) = newell(&most.iso(k, 0.5 * (a + b)).places());
            if norm(normal) < 1e-9 {
                continue;
            }
            let normal = unit(normal);
            if along(most, normal, origin) == Some(k) {
                n = Some(normal);
                break;
            }
        }
        let mut n = n?;
        if toward.is_some_and(|t| dot(n, t) < 0.0)
            || (toward.is_none() && crate::turned::positive(n) != n)
        {
            n = mul(n, -1.0);
        }
        let sides: Vec<(Patch, usize)> = skins
            .patches
            .iter()
            .map(|p| Some((p.clone(), along(p, n, origin)?)))
            .collect::<Option<_>>()?;
        let mut range = (f64::NEG_INFINITY, f64::INFINITY);
        for (p, k) in &sides {
            let [a, b] = p.range(*k);
            let ends = [a, b].map(|t| spread(&p.iso(*k, t), n, origin).0);
            range.0 = range.0.max(ends[0].min(ends[1]));
            range.1 = range.1.min(ends[0].max(ends[1]));
        }
        if range.1 - range.0 < 1e-3 {
            return None;
        }
        let mut stack = Self {
            n,
            origin,
            sides,
            order: Vec::new(),
            range,
        };
        stack.order = stack.round(0.5 * (range.0 + range.1))?;
        // The same outline at other heights too.
        for share in [0.02, 0.98] {
            stack.pieces(range.0 + (range.1 - range.0) * share)?;
        }
        Some(stack)
    }

    /// The curve of a surface at a height.
    fn curve(&self, side: usize, at: f64) -> Option<Curve3> {
        let (patch, k) = &self.sides[side];
        let [a, b] = patch.range(*k);
        let h = |t: f64| spread(&patch.iso(*k, t), self.n, self.origin).0;
        // Past its ends the surface goes on as its polynomial does.
        let (mut lo, mut hi) = (a - 0.5 * (b - a), b + 0.5 * (b - a));
        let rising = h(b) > h(a);
        let below = |t: f64| (h(t) < at) == rising;
        if !below(lo) || below(hi) {
            return None;
        }
        for _ in 0..200 {
            let middle = 0.5 * (lo + hi);
            if below(middle) {
                lo = middle;
            } else {
                hi = middle;
            }
        }
        let c = patch.iso(*k, 0.5 * (lo + hi));
        let (low, high) = spread(&c, self.n, self.origin);
        (high - low < 10.0 * FLAT && (low - at).abs() < 10.0 * FLAT).then_some(c)
    }

    /// The order the surfaces' curves at a height follow each other in.
    fn round(&self, at: f64) -> Option<Vec<(usize, bool)>> {
        let curves: Vec<Curve3> = (0..self.sides.len())
            .map(|i| self.curve(i, at))
            .collect::<Option<_>>()?;
        let ends: Vec<(Vec3, Vec3)> = curves.iter().map(Curve3::ends).collect();
        let mut order = vec![(0, false)];
        let (start, mut at) = ends[0];
        while order.len() < curves.len() {
            let next = (0..curves.len())
                .filter(|i| !order.iter().any(|o| o.0 == *i))
                .find_map(|i| {
                    if norm(sub(ends[i].0, at)) < JOIN {
                        Some((i, false))
                    } else if norm(sub(ends[i].1, at)) < JOIN {
                        Some((i, true))
                    } else {
                        None
                    }
                })?;
            at = if next.1 {
                ends[next.0].0
            } else {
                ends[next.0].1
            };
            order.push(next);
        }
        (norm(sub(at, start)) < JOIN).then_some(order)
    }

    /// The curves of the outline at a height, in order, end to end.
    pub fn pieces(&self, at: f64) -> Option<Vec<Curve3>> {
        let pieces: Vec<Curve3> = self
            .order
            .iter()
            .map(|&(i, back)| {
                let c = self.curve(i, at)?;
                Some(if back { c.reversed() } else { c })
            })
            .collect::<Option<_>>()?;
        let closed = (0..pieces.len()).all(|i| {
            let next = &pieces[(i + 1) % pieces.len()];
            norm(sub(pieces[i].ends().1, next.ends().0)) < JOIN
        });
        closed.then_some(pieces)
    }

    /// The outline at a height in the coordinates of a plane there.
    pub fn section(&self, plane: &Plane, at: f64) -> Option<Section> {
        let pieces = self.pieces(at)?;
        let (mut lines, mut free) = (Vec::new(), Vec::new());
        let (mut ring, mut poles) = (Vec::new(), Vec::new());
        let mut rational = false;
        for c in &pieces {
            let places: Vec<P2> = c.places().iter().map(|p| plane.to(*p)).collect();
            let weights = c.weights();
            rational |= weights.iter().any(|w| (w - weights[0]).abs() > 1e-12);
            if c.bow() < 0.1 * FLAT {
                let (a, b) = (places[0], places[places.len() - 1]);
                lines.push(Segment::line(a, b));
                ring.push(a);
                poles.extend([a, b]);
            } else {
                let spline =
                    curves::splined(places.clone(), weights, c.knots.clone(), c.degree).dense(512);
                ring.extend_from_slice(&spline.points[..spline.points.len() - 1]);
                free.push(spline);
                poles.extend(places);
            }
        }
        if ring.len() < 3 {
            return None;
        }
        Some(Section {
            profile: Profile {
                curves: lines,
                free,
                inside: vec![curves::inside_point(&ring)],
            },
            ring,
            poles,
            rational,
        })
    }
}

/// A turn with a change of size, as a complex number, and a shift.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Likeness {
    pub turn: P2,
    pub shift: P2,
}

fn times(a: P2, b: P2) -> P2 {
    [a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0]]
}

impl Likeness {
    pub fn angle(&self) -> f64 {
        self.turn[1].atan2(self.turn[0])
    }
    pub fn size(&self) -> f64 {
        self.turn[0].hypot(self.turn[1])
    }
    pub fn of(&self, p: P2) -> P2 {
        let q = times(self.turn, p);
        [q[0] + self.shift[0], q[1] + self.shift[1]]
    }
}

/// The turn, size and shift that take the points `from` nearest to the
/// points `to`, and how far the farthest then is from its own.
pub fn likeness(from: &[P2], to: &[P2]) -> Option<(Likeness, f64)> {
    if from.len() != to.len() || from.len() < 2 {
        return None;
    }
    let n = from.len() as f64;
    let mean = |l: &[P2]| {
        let s = l.iter().fold([0.0, 0.0], |s, p| [s[0] + p[0], s[1] + p[1]]);
        [s[0] / n, s[1] / n]
    };
    let (a, b) = (mean(from), mean(to));
    let (mut top, mut bottom) = ([0.0, 0.0], 0.0);
    for (p, q) in from.iter().zip(to) {
        let (u, v) = ([p[0] - a[0], p[1] - a[1]], [q[0] - b[0], q[1] - b[1]]);
        // conj(u) v
        let w = times([u[0], -u[1]], v);
        top = [top[0] + w[0], top[1] + w[1]];
        bottom += u[0] * u[0] + u[1] * u[1];
    }
    if bottom <= 0.0 {
        return None;
    }
    let turn = [top[0] / bottom, top[1] / bottom];
    let moved = times(turn, a);
    let like = Likeness {
        turn,
        shift: [b[0] - moved[0], b[1] - moved[1]],
    };
    let off = from
        .iter()
        .zip(to)
        .map(|(p, q)| crate::arrangement::dist(like.of(*p), *q))
        .fold(0.0, f64::max);
    Some((like, off))
}

/// What takes the first of the sections to each of them, where every
/// one is the first turned, scaled and shifted (its poles within `SAME`
/// of the first's so moved) and none has weights.
pub fn alike(sections: &[Section]) -> Option<Vec<Likeness>> {
    let first = sections.first()?;
    sections
        .iter()
        .map(|s| {
            if s.rational {
                return None;
            }
            let (like, off) = likeness(&first.poles, &s.poles)?;
            (off < SAME).then_some(like)
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::{Likeness, likeness};

    #[test]
    fn points_turned_scaled_and_shifted_tell_how() {
        let from = [[0.0, 0.0], [4.0, 0.0], [4.0, 1.0], [1.0, 2.0]];
        let like = Likeness {
            turn: [1.2 * 0.3f64.cos(), 1.2 * 0.3f64.sin()],
            shift: [5.0, -2.0],
        };
        let to: Vec<_> = from.iter().map(|p| like.of(*p)).collect();
        let (found, off) = likeness(&from, &to).unwrap();
        assert!(off < 1e-12);
        assert!((found.angle() - 0.3).abs() < 1e-12 && (found.size() - 1.2).abs() < 1e-12);
        // Another outline is none of the first.
        let other = [[0.0, 0.0], [4.0, 0.0], [4.0, 1.5], [1.0, 2.0]];
        assert!(likeness(&from, &other).unwrap().1 > 0.1);
    }
}
