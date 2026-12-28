// SPDX-License-Identifier: MIT
//! Symmetric positive definite systems with their entries near the
//! diagonal, solved by Cholesky factors kept within each row's first and
//! last entry (the fit's normal equations, and a mesh's Laplacian after
//! [`narrow_order`]).

/// The sum of products of two slices of one length.
fn product(a: &[f64], b: &[f64]) -> f64 {
    let mut sums = [0.0f64; 4];
    let (ca, cb) = (a.chunks_exact(4), b.chunks_exact(4));
    let rest: f64 = ca
        .remainder()
        .iter()
        .zip(cb.remainder())
        .map(|(x, y)| x * y)
        .sum();
    for (x, y) in ca.zip(cb) {
        for k in 0..4 {
            sums[k] += x[k] * y[k];
        }
    }
    rest + sums[0] + sums[1] + sums[2] + sums[3]
}

/// The lower triangle, each row from its first entry to the diagonal.
pub(super) struct Lower {
    first: Vec<usize>,
    start: Vec<usize>,
    values: Vec<f64>,
}

impl Lower {
    /// Zeros, row `i` from column `first[i]` (at most `i`) on.
    pub(super) fn new(first: Vec<usize>) -> Self {
        let mut start = Vec::with_capacity(first.len() + 1);
        let mut total = 0;
        for (i, f) in first.iter().enumerate() {
            start.push(total);
            total += i + 1 - f;
        }
        start.push(total);
        Self {
            first,
            start,
            values: vec![0.0; total],
        }
    }

    /// The multiplications factoring a matrix of these rows takes, about.
    pub(super) fn work(first: &[usize]) -> f64 {
        first
            .iter()
            .enumerate()
            .map(|(i, f)| ((i + 1 - f) as f64).powi(2) / 2.0)
            .sum()
    }

    /// Adds to the entry of row `i`, column `j` (`first[i] <= j <= i`).
    pub(super) fn add(&mut self, i: usize, j: usize, value: f64) {
        self.values[self.start[i] + j - self.first[i]] += value;
    }

    /// The factor L of `L Lᵀ`; None when the matrix is not positive
    /// definite.
    pub(super) fn factor(mut self) -> Option<Factor> {
        for i in 0..self.first.len() {
            let (done, rest) = self.values.split_at_mut(self.start[i]);
            let row = &mut rest[..=i - self.first[i]];
            let fi = self.first[i];
            for j in fi..i {
                let fj = self.first[j];
                let from = fi.max(fj);
                let other = &done[self.start[j]..self.start[j + 1]];
                let sum = product(&row[from - fi..j - fi], &other[from - fj..j - fj]);
                row[j - fi] = (row[j - fi] - sum) / other[j - fj];
            }
            let last = i - fi;
            let diagonal = row[last];
            let left = diagonal - product(&row[..last], &row[..last]);
            if !(left.is_finite() && left > 1e-15 * diagonal.abs()) {
                return None;
            }
            row[last] = left.sqrt();
        }
        Some(Factor(self))
    }
}

/// A factored matrix.
pub(super) struct Factor(Lower);

impl Factor {
    /// The solution for the right-hand side `b`.
    pub(super) fn solve(&self, mut b: Vec<f64>) -> Vec<f64> {
        let l = &self.0;
        let n = l.first.len();
        for i in 0..n {
            let row = &l.values[l.start[i]..l.start[i + 1]];
            let last = row.len() - 1;
            b[i] = (b[i] - product(&row[..last], &b[l.first[i]..i])) / row[last];
        }
        for i in (0..n).rev() {
            let row = &l.values[l.start[i]..l.start[i + 1]];
            let last = row.len() - 1;
            let x = b[i] / row[last];
            b[i] = x;
            for (value, r) in b[l.first[i]..i].iter_mut().zip(&row[..last]) {
                *value -= x * r;
            }
        }
        b
    }
}

/// An order of a connected graph's vertices that keeps neighbours close
/// (reverse Cuthill-McKee): the place of each vertex.
pub(super) fn narrow_order(neighbours: &[Vec<u32>]) -> Vec<usize> {
    let n = neighbours.len();
    let sweep = |from: usize| -> Vec<usize> {
        let mut seen = vec![false; n];
        let mut order = Vec::with_capacity(n);
        for start in std::iter::once(from).chain(0..n) {
            if seen[start] {
                continue;
            }
            seen[start] = true;
            let mut at = order.len();
            order.push(start);
            while at < order.len() {
                let mut next: Vec<usize> = neighbours[order[at]]
                    .iter()
                    .map(|&v| v as usize)
                    .filter(|&v| !seen[v])
                    .collect();
                next.sort_by_key(|&v| (neighbours[v].len(), v));
                next.dedup();
                for v in next {
                    seen[v] = true;
                    order.push(v);
                }
                at += 1;
            }
        }
        order
    };
    // From one end of the graph: the last vertex of a sweep from the last
    // vertex of a sweep.
    let mut order = sweep(0);
    for _ in 0..2 {
        order = sweep(order.last().copied().unwrap_or(0));
    }
    let mut place = vec![0; n];
    for (i, v) in order.iter().rev().enumerate() {
        place[*v] = i;
    }
    place
}
