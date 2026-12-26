// SPDX-License-Identifier: MIT
//! The free-form surfaces of a body as its kernel stores them: the poles,
//! knots and degrees of the B-spline and Bezier surfaces in the text of a
//! BRep (`Cad::brep`), read without a document; their points, the curves
//! along one parameter at a fixed value of the other, and how far a point
//! is from them.

use crate::geom::{Vec3, add, cross, dot, mul, norm, sub};

/// A point with its weight: x w, y w, z w, w.
pub type Pole = [f64; 4];

fn pole(p: Vec3, w: f64) -> Pole {
    [p[0] * w, p[1] * w, p[2] * w, w]
}

fn place(p: Pole) -> Vec3 {
    [p[0] / p[3], p[1] / p[3], p[2] / p[3]]
}

/// A B-spline surface: `count[0]` by `count[1]` poles, the second index
/// the fast one; the knots written out with their multiplicities.
#[derive(Debug, Clone)]
pub struct Patch {
    pub degree: [usize; 2],
    pub count: [usize; 2],
    pub poles: Vec<Pole>,
    pub knots: [Vec<f64>; 2],
    /// Points of it with their parameters: where a search for the nearest
    /// point starts.
    grid: Vec<([f64; 2], Vec3)>,
}

/// A B-spline curve in space.
#[derive(Debug, Clone)]
pub struct Curve3 {
    pub degree: usize,
    pub poles: Vec<Pole>,
    pub knots: Vec<f64>,
}

/// The free-form surfaces of a BRep.
#[derive(Debug, Clone, Default)]
pub struct Skins {
    pub patches: Vec<Patch>,
    /// Surfaces that are neither one of the plain kinds (plane, cylinder,
    /// cone, sphere, torus) nor read as a patch: swept and offset ones,
    /// and B-splines that close on themselves.
    pub other: usize,
}

struct Tokens<'t> {
    words: std::str::SplitAsciiWhitespace<'t>,
}

impl Tokens<'_> {
    fn number(&mut self) -> Option<f64> {
        self.words.next()?.parse().ok()
    }
    fn whole(&mut self) -> Option<usize> {
        self.words.next()?.parse().ok()
    }
    fn skip(&mut self, count: usize) -> Option<()> {
        for _ in 0..count {
            self.words.next()?;
        }
        Some(())
    }
    fn poles(&mut self, count: usize, rational: bool) -> Option<Vec<Pole>> {
        (0..count)
            .map(|_| {
                let p = [self.number()?, self.number()?, self.number()?];
                let w = if rational { self.number()? } else { 1.0 };
                Some(pole(p, w))
            })
            .collect()
    }
    /// Knots with their multiplicities, written out.
    fn knots(&mut self, count: usize) -> Option<Vec<f64>> {
        let mut out = Vec::new();
        for _ in 0..count {
            let (k, m) = (self.number()?, self.whole()?);
            out.extend(std::iter::repeat_n(k, m));
        }
        Some(out)
    }
    /// A curve of the text, passed over.
    fn curve(&mut self) -> Option<()> {
        match self.whole()? {
            1 => self.skip(6),
            2 | 4 => self.skip(13),
            3 | 5 => self.skip(14),
            6 => {
                let rational = self.whole()? != 0;
                let degree = self.whole()?;
                self.skip((degree + 1) * if rational { 4 } else { 3 })
            }
            7 => {
                let rational = self.whole()? != 0;
                self.skip(1)?;
                let (_, poles, knots) = (self.whole()?, self.whole()?, self.whole()?);
                self.skip(poles * if rational { 4 } else { 3 } + 2 * knots)
            }
            8 => {
                self.skip(2)?;
                self.curve()
            }
            9 => {
                self.skip(4)?;
                self.curve()
            }
            _ => None,
        }
    }
    /// A surface of the text: its patch where it is a B-spline or Bezier
    /// surface, and whether it is another free form.
    fn surface(&mut self) -> Option<(Option<Patch>, bool)> {
        Some(match self.whole()? {
            1 => (self.skip(12).map(|()| None)?, false),
            2 | 4 => (self.skip(13).map(|()| None)?, false),
            3 | 5 => (self.skip(14).map(|()| None)?, false),
            6 => {
                self.skip(3)?;
                self.curve()?;
                (None, true)
            }
            7 => {
                self.skip(6)?;
                self.curve()?;
                (None, true)
            }
            8 => {
                let rational = [self.whole()? != 0, self.whole()? != 0];
                let degree = [self.whole()?, self.whole()?];
                let rational = rational[0] || rational[1];
                let count = [degree[0] + 1, degree[1] + 1];
                let poles = self.poles(count[0] * count[1], rational)?;
                let clamped = |d: usize| {
                    let mut k = vec![0.0; d + 1];
                    k.extend(std::iter::repeat_n(1.0, d + 1));
                    k
                };
                let knots = [clamped(degree[0]), clamped(degree[1])];
                (Patch::new(degree, count, poles, knots), false)
            }
            9 => {
                let rational = [self.whole()? != 0, self.whole()? != 0];
                let periodic = [self.whole()? != 0, self.whole()? != 0];
                let degree = [self.whole()?, self.whole()?];
                let count = [self.whole()?, self.whole()?];
                let knots = [self.whole()?, self.whole()?];
                let rational = rational[0] || rational[1];
                let poles = self.poles(count[0] * count[1], rational)?;
                let knots = [self.knots(knots[0])?, self.knots(knots[1])?];
                if periodic[0] || periodic[1] {
                    (None, true)
                } else {
                    let patch = Patch::new(degree, count, poles, knots);
                    let other = patch.is_none();
                    (patch, other)
                }
            }
            10 => {
                self.skip(4)?;
                self.surface()?
            }
            11 => {
                self.skip(1)?;
                self.surface()?;
                (None, true)
            }
            _ => return None,
        })
    }
}

/// A move: three rows of a turn (and size) with a shift.
type Move = [[f64; 4]; 3];

const STILL: Move = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
];

/// The move `b`, then the move `a`.
fn after(a: &Move, b: &Move) -> Move {
    let mut out = [[0.0; 4]; 3];
    for (i, row) in out.iter_mut().enumerate() {
        for (j, x) in row.iter_mut().enumerate() {
            *x = (0..3).map(|k| a[i][k] * b[k][j]).sum::<f64>();
        }
        row[3] += a[i][3];
    }
    out
}

fn undone(m: &Move) -> Option<Move> {
    let r = |i: usize| [m[i][0], m[i][1], m[i][2]];
    let (a, b, c) = (r(0), r(1), r(2));
    let det = dot(a, cross(b, c));
    if det.abs() < 1e-12 {
        return None;
    }
    // The rows of the inverse are the cross products of the columns'
    // complements.
    let inv = [cross(b, c), cross(c, a), cross(a, b)];
    let mut out = [[0.0; 4]; 3];
    for i in 0..3 {
        for j in 0..3 {
            out[i][j] = inv[j][i] / det;
        }
    }
    for row in &mut out {
        row[3] = -(0..3).map(|k| row[k] * m[k][3]).sum::<f64>();
    }
    Some(out)
}

fn moved(m: &Move, p: Vec3) -> Vec3 {
    std::array::from_fn(|i| m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2] + m[i][3])
}

fn still(m: &Move) -> bool {
    m.iter()
        .zip(&STILL)
        .all(|(a, b)| a.iter().zip(b).all(|(x, y)| (x - y).abs() < 1e-14))
}

/// A shape of the text: the surface of a face and where it is put, and
/// the shapes it is made of with where each is put.
#[derive(Default)]
struct Node {
    face: Option<(usize, usize)>,
    parts: Vec<(usize, usize)>,
}

impl Tokens<'_> {
    fn word(&mut self) -> Option<&str> {
        self.words.next()
    }
    /// The moves of the text, each as one move.
    fn moves(&mut self) -> Option<Vec<Move>> {
        let mut out: Vec<Move> = Vec::new();
        for _ in 0..self.whole()? {
            let made = match self.whole()? {
                1 => {
                    let mut m = STILL;
                    for row in &mut m {
                        for x in row.iter_mut() {
                            *x = self.number()?;
                        }
                    }
                    m
                }
                // Powers of the ones before it, one after the other.
                2 => {
                    let mut m = STILL;
                    loop {
                        let index = self.whole()?;
                        if index == 0 {
                            break;
                        }
                        let power: i32 = self.word()?.parse().ok()?;
                        let one = out.get(index - 1)?;
                        let one = if power < 0 { undone(one)? } else { *one };
                        for _ in 0..power.unsigned_abs() {
                            m = after(&m, &one);
                        }
                    }
                    m
                }
                _ => return None,
            };
            out.push(made);
        }
        Some(out)
    }
    /// The shapes of the text, in the order they are written.
    fn shapes(&mut self) -> Option<Vec<Node>> {
        let count = self.whole()?;
        let mut out = Vec::with_capacity(count);
        for _ in 0..count {
            let mut node = Node::default();
            match self.word()? {
                "Ve" => {
                    self.skip(4)?;
                    loop {
                        self.skip(1)?;
                        match self.whole()? {
                            0 => break,
                            1 => self.skip(2)?,
                            2 => self.skip(3)?,
                            3 => self.skip(4)?,
                            _ => return None,
                        }
                    }
                }
                "Ed" => {
                    self.skip(4)?;
                    loop {
                        match self.whole()? {
                            0 => break,
                            1 => self.skip(4)?,
                            2 | 4 => self.skip(5)?,
                            3 => self.skip(7)?,
                            5 => self.skip(2)?,
                            6 => self.skip(3)?,
                            7 => self.skip(4)?,
                            _ => return None,
                        }
                    }
                }
                "Fa" => {
                    self.skip(2)?;
                    node.face = Some((self.whole()?, self.whole()?));
                }
                "Wi" | "Sh" | "So" | "CS" | "Co" => {}
                _ => return None,
            }
            // Its flags; before them a face's mesh.
            let mut flags = self.word()?;
            if node.face.is_some() && flags == "2" {
                self.skip(1)?;
                flags = self.word()?;
            }
            if flags.len() != 7 || !flags.bytes().all(|b| b == b'0' || b == b'1') {
                return None;
            }
            loop {
                let part = self.word()?;
                if part == "*" {
                    break;
                }
                let number = part.get(1..)?.parse().ok()?;
                node.parts.push((number, self.whole()?));
            }
            out.push(node);
        }
        Some(out)
    }
}

/// The free-form surfaces of the faces in the text of a BRep, each where
/// its face is put (a body that was moved keeps its surfaces where they
/// were made, with the move beside them). None where the text is not
/// read to its end.
pub fn read(brep: &[u8]) -> Option<Skins> {
    let text = std::str::from_utf8(brep).ok()?;
    // The second form of the text has points in its edges that the
    // others have not.
    if text.contains("CASCADE Topology V2") {
        return None;
    }
    let part = |title: &str| {
        let at = text.find(title)?;
        Some(Tokens {
            words: text[at + title.len()..].split_ascii_whitespace(),
        })
    };
    let moves = part("\nLocations ")?.moves()?;
    let mut tokens = part("\nSurfaces ")?;
    let mut surfaces = Vec::new();
    for _ in 0..tokens.whole()? {
        surfaces.push(tokens.surface()?);
    }
    let mut tokens = part("\nTShapes ")?;
    let shapes = tokens.shapes()?;
    // The whole: the last shape written, and where it is put.
    let top = tokens.word()?.get(1..)?.parse::<usize>().ok()?;
    let place = |index: usize| -> Option<Move> {
        if index == 0 {
            Some(STILL)
        } else {
            moves.get(index - 1).copied()
        }
    };
    let top = (top, place(tokens.whole()?)?);
    let node = |number: usize| shapes.len().checked_sub(number).and_then(|i| shapes.get(i));
    let mut skins = Skins::default();
    let mut seen: Vec<(usize, Move)> = Vec::new();
    let mut open = vec![top];
    while let Some((number, at)) = open.pop() {
        let shape = node(number)?;
        for (part, index) in &shape.parts {
            open.push((*part, after(&at, &place(*index)?)));
        }
        let Some((surface, index)) = shape.face else {
            continue;
        };
        let at = after(&at, &place(index)?);
        if seen.iter().any(|(s, m)| {
            *s == surface
                && m.iter()
                    .flatten()
                    .zip(at.iter().flatten())
                    .all(|(a, b)| (a - b).abs() < 1e-12)
        }) {
            continue;
        }
        seen.push((surface, at));
        let (patch, other) = surfaces.get(surface.checked_sub(1)?)?;
        skins.other += usize::from(*other);
        if let Some(patch) = patch {
            skins.patches.push(if still(&at) {
                patch.clone()
            } else {
                patch.put(&at)?
            });
        }
    }
    Some(skins)
}

/// The knot span a parameter lies in; past the ends, the end's.
fn span(knots: &[f64], degree: usize, count: usize, t: f64) -> usize {
    let mut i = degree;
    while i + 1 < count && knots[i + 1] <= t {
        i += 1;
    }
    // A span of no length at the end: the last one with some.
    while i > degree && knots[i + 1] <= knots[i] {
        i -= 1;
    }
    i
}

/// The basis functions of a span that are not nothing at `t`, and their
/// first derivatives. Past the knots' ends they go on as the end span's
/// polynomials do.
fn basis(knots: &[f64], degree: usize, span: usize, t: f64) -> (Vec<f64>, Vec<f64>) {
    let mut n = vec![0.0; degree + 1];
    let mut lower = vec![1.0];
    n[0] = 1.0;
    let (mut left, mut right) = (vec![0.0; degree + 1], vec![0.0; degree + 1]);
    for j in 1..=degree {
        left[j] = t - knots[span + 1 - j];
        right[j] = knots[span + j] - t;
        if j == degree {
            lower = n[..degree].to_vec();
        }
        let mut saved = 0.0;
        for r in 0..j {
            let x = n[r] / (right[r + 1] + left[j - r]);
            n[r] = saved + right[r + 1] * x;
            saved = left[j - r] * x;
        }
        n[j] = saved;
    }
    // N'(i, p) = p (N(i, p-1) / (k(i+p) - k(i)) - N(i+1, p-1) / (k(i+p+1) - k(i+1))).
    let mut d = vec![0.0; degree + 1];
    if degree > 0 {
        let first = span - degree;
        for (r, d) in d.iter_mut().enumerate() {
            let i = first + r;
            if r > 0 {
                *d += lower[r - 1] / (knots[i + degree] - knots[i]);
            }
            if r < degree {
                *d -= lower[r] / (knots[i + degree + 1] - knots[i + 1]);
            }
            *d *= degree as f64;
        }
    }
    (n, d)
}

impl Patch {
    fn new(
        degree: [usize; 2],
        count: [usize; 2],
        poles: Vec<Pole>,
        knots: [Vec<f64>; 2],
    ) -> Option<Self> {
        let fits = |k: usize| {
            count[k] > degree[k]
                && knots[k].len() == count[k] + degree[k] + 1
                && knots[k].windows(2).all(|w| w[0] <= w[1])
                && knots[k][degree[k]] < knots[k][count[k]]
        };
        if !fits(0) || !fits(1) || poles.len() != count[0] * count[1] {
            return None;
        }
        let mut patch = Self {
            degree,
            count,
            poles,
            knots,
            grid: Vec::new(),
        };
        let steps = |k: usize| (3 * count[k]).clamp(24, 160);
        let (nu, nv) = (steps(0), steps(1));
        let ([a, b], [c, d]) = (patch.range(0), patch.range(1));
        for i in 0..=nu {
            for j in 0..=nv {
                let at = [
                    a + (b - a) * i as f64 / nu as f64,
                    c + (d - c) * j as f64 / nv as f64,
                ];
                patch.grid.push((at, patch.point(at)));
            }
        }
        Some(patch)
    }

    /// The patch where a move puts it.
    fn put(&self, at: &Move) -> Option<Self> {
        let poles = self
            .poles
            .iter()
            .map(|p| pole(moved(at, place(*p)), p[3]))
            .collect();
        Self::new(self.degree, self.count, poles, self.knots.clone())
    }

    /// From where to where a parameter runs.
    pub fn range(&self, k: usize) -> [f64; 2] {
        [self.knots[k][self.degree[k]], self.knots[k][self.count[k]]]
    }

    /// The point at the parameters with its weight, and its derivatives
    /// by each of them.
    fn weighted(&self, at: [f64; 2]) -> [Pole; 3] {
        let spans = [0, 1].map(|k| span(&self.knots[k], self.degree[k], self.count[k], at[k]));
        let (nu, du) = basis(&self.knots[0], self.degree[0], spans[0], at[0]);
        let (nv, dv) = basis(&self.knots[1], self.degree[1], spans[1], at[1]);
        let mut out = [[0.0; 4]; 3];
        for (i, (nu, du)) in nu.iter().zip(&du).enumerate() {
            let row = (spans[0] - self.degree[0] + i) * self.count[1] + spans[1] - self.degree[1];
            for (j, (nv, dv)) in nv.iter().zip(&dv).enumerate() {
                let p = self.poles[row + j];
                for (o, w) in out.iter_mut().zip([nu * nv, du * nv, nu * dv]) {
                    for k in 0..4 {
                        o[k] += w * p[k];
                    }
                }
            }
        }
        out
    }

    pub fn point(&self, at: [f64; 2]) -> Vec3 {
        place(self.weighted(at)[0])
    }

    /// The point and how it moves with each parameter.
    pub fn frame(&self, at: [f64; 2]) -> [Vec3; 3] {
        let [p, u, v] = self.weighted(at);
        let s = place(p);
        let by = |d: Pole| mul(sub([d[0], d[1], d[2]], mul(s, d[3])), 1.0 / p[3]);
        [s, by(u), by(v)]
    }

    /// The curve along parameter `1 - k` where parameter `k` is `t`.
    pub fn iso(&self, k: usize, t: f64) -> Curve3 {
        let s = span(&self.knots[k], self.degree[k], self.count[k], t);
        let (n, _) = basis(&self.knots[k], self.degree[k], s, t);
        let other = 1 - k;
        let poles = (0..self.count[other])
            .map(|i| {
                let mut p = [0.0; 4];
                for (r, n) in n.iter().enumerate() {
                    let j = s - self.degree[k] + r;
                    let q = if k == 1 {
                        self.poles[i * self.count[1] + j]
                    } else {
                        self.poles[j * self.count[1] + i]
                    };
                    for x in 0..4 {
                        p[x] += n * q[x];
                    }
                }
                p
            })
            .collect();
        Curve3 {
            degree: self.degree[other],
            poles,
            knots: self.knots[other].clone(),
        }
    }

    /// How far a point is from the surface: from each of the few nearest
    /// points of the grid on by steps of Gauss and Newton, kept within
    /// the parameters' ranges. (Of a thin vane the nearest point of the
    /// grid can lie on the other side.)
    pub fn distance(&self, q: Vec3) -> f64 {
        let mut starts: Vec<(f64, [f64; 2])> = Vec::new();
        for (at, p) in &self.grid {
            let d = norm(sub(*p, q));
            if starts.len() < 4 || d < starts[3].0 {
                let i = starts.partition_point(|s| s.0 < d);
                starts.insert(i, (d, *at));
                starts.truncate(4);
            }
        }
        starts
            .into_iter()
            .map(|(d, at)| d.min(self.descent(q, at)))
            .fold(f64::INFINITY, f64::min)
    }

    fn descent(&self, q: Vec3, mut at: [f64; 2]) -> f64 {
        let ranges = [self.range(0), self.range(1)];
        let mut best = f64::INFINITY;
        for _ in 0..40 {
            let [p, u, v] = self.frame(at);
            let r = sub(q, p);
            best = best.min(norm(r));
            // Parameters at an end the step would leave stay there.
            let held = |k: usize, d: Vec3| {
                let push = dot(r, d);
                (at[k] <= ranges[k][0] && push < 0.0) || (at[k] >= ranges[k][1] && push > 0.0)
            };
            let (hu, hv) = (held(0, u), held(1, v));
            let (uu, uv, vv) = (dot(u, u), dot(u, v), dot(v, v));
            let (ru, rv) = (dot(r, u), dot(r, v));
            let det = uu * vv - uv * uv;
            let flat = det.abs() < 1e-14 * uu * vv;
            let step = if (hu && hv) || (uu <= 0.0 && vv <= 0.0) {
                [0.0, 0.0]
            } else if hu || (flat && uu <= 0.0) {
                [0.0, if vv > 0.0 { rv / vv } else { 0.0 }]
            } else if hv || flat {
                [if uu > 0.0 { ru / uu } else { 0.0 }, 0.0]
            } else {
                [(ru * vv - rv * uv) / det, (rv * uu - ru * uv) / det]
            };
            let mut moved = 0.0;
            for k in 0..2 {
                let to = (at[k] + step[k]).clamp(ranges[k][0], ranges[k][1]);
                moved += (to - at[k]).abs() / (ranges[k][1] - ranges[k][0]);
                at[k] = to;
            }
            if moved < 1e-13 {
                break;
            }
        }
        best.min(norm(sub(self.point(at), q)))
    }

    /// Points of it on a grid, its edges among them.
    pub fn samples(&self, nu: usize, nv: usize) -> Vec<Vec3> {
        let ([a, b], [c, d]) = (self.range(0), self.range(1));
        let mut out = Vec::with_capacity((nu + 1) * (nv + 1));
        for i in 0..=nu {
            for j in 0..=nv {
                out.push(self.point([
                    a + (b - a) * i as f64 / nu as f64,
                    c + (d - c) * j as f64 / nv as f64,
                ]));
            }
        }
        out
    }
}

impl Curve3 {
    pub fn range(&self) -> [f64; 2] {
        [self.knots[self.degree], self.knots[self.poles.len()]]
    }
    pub fn point(&self, t: f64) -> Vec3 {
        let s = span(&self.knots, self.degree, self.poles.len(), t);
        let (n, _) = basis(&self.knots, self.degree, s, t);
        let mut p = [0.0; 4];
        for (r, n) in n.iter().enumerate() {
            let q = self.poles[s - self.degree + r];
            for x in 0..4 {
                p[x] += n * q[x];
            }
        }
        place(p)
    }
    pub fn ends(&self) -> (Vec3, Vec3) {
        let [a, b] = self.range();
        (self.point(a), self.point(b))
    }
    /// The same curve run the other way.
    pub fn reversed(&self) -> Self {
        let [a, b] = self.range();
        Self {
            degree: self.degree,
            poles: self.poles.iter().rev().copied().collect(),
            knots: self.knots.iter().rev().map(|k| a + b - k).collect(),
        }
    }
    /// Where its poles are, without their weights.
    pub fn places(&self) -> Vec<Vec3> {
        self.poles.iter().map(|p| place(*p)).collect()
    }
    pub fn weights(&self) -> Vec<f64> {
        self.poles.iter().map(|p| p[3]).collect()
    }
    /// How far its poles are from the line through its ends: nothing for
    /// a straight piece.
    pub fn bow(&self) -> f64 {
        let (a, b) = self.ends();
        let d = sub(b, a);
        let long = norm(d);
        if long <= 0.0 {
            return self
                .places()
                .iter()
                .map(|p| norm(sub(*p, a)))
                .fold(0.0, f64::max);
        }
        self.places()
            .iter()
            .map(|p| norm(cross(sub(*p, a), d)) / long)
            .fold(0.0, f64::max)
    }
}

/// The normal of the plane a ring of points lies nearest to, as long as
/// twice the area the ring encloses there; and the ring's middle.
pub fn newell(points: &[Vec3]) -> (Vec3, Vec3) {
    let n = points.len().max(1) as f64;
    let middle = mul(points.iter().fold([0.0; 3], |s, p| add(s, *p)), 1.0 / n);
    let mut normal = [0.0; 3];
    for (i, p) in points.iter().enumerate() {
        let q = points[(i + 1) % points.len()];
        normal = add(normal, cross(sub(*p, middle), sub(q, middle)));
    }
    (normal, middle)
}

#[cfg(test)]
mod tests {
    use super::{Patch, pole, read};
    use crate::geom::{norm, sub};

    /// A patch of degree 2 by 1: a parabolic arch pushed along z.
    fn arch() -> Patch {
        let poles = [
            ([0.0, 0.0, 0.0], [0.0, 0.0, 4.0]),
            ([1.0, 2.0, 0.0], [1.0, 2.0, 4.0]),
            ([2.0, 0.0, 0.0], [2.0, 0.0, 4.0]),
        ];
        let poles = poles
            .iter()
            .flat_map(|(a, b)| [pole(*a, 1.0), pole(*b, 1.0)])
            .collect();
        Patch::new(
            [2, 1],
            [3, 2],
            poles,
            [vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0], vec![0.0, 0.0, 1.0, 1.0]],
        )
        .unwrap()
    }

    #[test]
    fn a_patch_gives_its_points_and_its_curves() {
        let p = arch();
        // The parabola's top at the middle, halfway along z.
        let top = p.point([0.5, 0.5]);
        assert!(norm(sub(top, [1.0, 1.0, 2.0])) < 1e-12);
        let [_, u, v] = p.frame([0.5, 0.5]);
        assert!(norm(sub(u, [2.0, 0.0, 0.0])) < 1e-12);
        assert!(norm(sub(v, [0.0, 0.0, 4.0])) < 1e-12);
        // The curve along the first parameter at z = 1 is the arch there.
        let c = p.iso(1, 0.25);
        assert!(norm(sub(c.point(0.5), [1.0, 1.0, 1.0])) < 1e-12);
        assert!(c.bow() > 1.9);
        // Along the second it is a straight line.
        assert!(p.iso(0, 0.5).bow() < 1e-12);
        let back = c.reversed();
        assert!(norm(sub(back.point(0.25), c.point(0.75))) < 1e-12);
    }

    #[test]
    fn a_patch_goes_on_past_its_ends_as_its_polynomial() {
        let p = arch();
        // y = 4 u (1 - u) goes below nothing past the end.
        let q = p.point([1.25, 0.5]);
        assert!(norm(sub(q, [2.5, -1.25, 2.0])) < 1e-12);
    }

    #[test]
    fn the_distance_of_a_point_is_to_the_nearest_of_the_patch() {
        let p = arch();
        // Above the top, beside an edge and past a corner.
        let d = p.distance([1.0, 1.25, 2.0]);
        assert!((d - 0.25).abs() < 1e-9, "{d}");
        assert!((p.distance([1.0, 1.0, 5.0]) - 1.0).abs() < 1e-9);
        assert!((p.distance([-3.0, 0.0, -4.0]) - 5.0).abs() < 1e-9);
        assert!(p.distance(p.point([0.3, 0.8])) < 1e-12);
    }

    #[test]
    fn the_text_of_a_brep_gives_its_patches() {
        // A plane, a pushed curve, the arch as a B-spline and a cylinder;
        // a body of two faces, the arch and the plane, the arch lifted
        // by 7 where the shell holds it.
        let text = "CASCADE Topology V3\nLocations 3\n1\n 1 0 0 0 \n 0 1 0 0 \n 0 0 1 0 \n2  1 -1 0\n\
            1\n 1 0 0 0 \n 0 1 0 0 \n 0 0 1 7 \nCurve2ds 0\nCurves 0\n\
            Surfaces 4\n1 0 0 0 0 0 1 1 0 0 0 1 0 \n\
            6 0 0 1 \n7 0 0 2 3 2 0 0 0  1 2 0  2 0 0 \n 0 3 1 3\n\
            9 0 0 0 0 2 1 3 2 2 2 0 0 0 0 0 4 1 2 0 1 2 4 2 0 0 2 0 4 \n0 3\n1 3\n\n0 2\n1 2\n\
            2 0 0 0 0 0 1 1 0 0 0 1 0 5 \nTriangulations 0\n\nTShapes 4\n\
            Ve\n1e-07\n0 0 0\n0 0\n\n0101101\n*\n\
            Fa\n0 1e-07 3 0\n\n0101000\n*\n\
            Fa\n0 1e-07 1 2\n\n0101000\n+4 0 *\n\
            Sh\n\n0101100\n+3 3 -2 0 *\n\n+1 0 \n";
        let skins = read(text.as_bytes()).unwrap();
        assert_eq!((skins.patches.len(), skins.other), (1, 0));
        let p = &skins.patches[0];
        assert_eq!((p.degree, p.count), ([2, 1], [3, 2]));
        assert!(norm(sub(p.point([0.5, 0.5]), [1.0, 1.0, 9.0])) < 1e-12);
        // A face on the pushed curve is told as another free form.
        let other = text.replace("Fa\n0 1e-07 1 2", "Fa\n0 1e-07 2 2");
        assert_eq!(read(other.as_bytes()).unwrap().other, 1);
        // A text cut short is not read.
        assert!(read(&text.as_bytes()[..text.len() - 12]).is_none());
    }
}
