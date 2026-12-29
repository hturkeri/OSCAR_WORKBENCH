// SPDX-License-Identifier: MIT
//! A mesh region laid flat, the start of a free-form fit: over its mean
//! plane, unrolled from a cylinder or a cone fitted to it, or, where it
//! folds over any of them, spread out by its own triangles: a harmonic map
//! into a rectangle or a circle (positive weights, so no triangle turns
//! over), let go of its border and made as true to length as it can be
//! (as rigid as possible: Liu et al. 2008). Millimetres, turned so that the
//! rectangle round it is the smallest; a triangle turns anticlockwise.

use std::collections::HashMap;
use std::f64::consts::{PI, TAU};

use mitcad_vec3::{cross, dot, norm, sub};

use super::super::fit::{Fitted, SurfaceKind, fit_surface};
use super::super::{
    Point, TriangleMesh, area, area_normal, corners, edge_triangles, perpendicular, scatter,
    symmetric_eigen,
};
use super::band::{Factor, Lower, narrow_order};
use super::{Base, Laid};

type Flat = [f64; 2];

fn minus(a: Flat, b: Flat) -> Flat {
    [a[0] - b[0], a[1] - b[1]]
}

pub(super) fn turn(a: Flat, b: Flat) -> f64 {
    a[0] * b[1] - a[1] * b[0]
}

/// A region's triangles with a vertex of its own for each part of the
/// region that only touches another in a point, its pieces counted and its
/// borders found.
pub(super) struct Sheet {
    pub triangles: Vec<[u32; 3]>,
    /// The mesh's vertex of each of the sheet's.
    pub vertex: Vec<u32>,
    /// The border loops, the region on their left, the longest first.
    pub loops: Vec<Vec<u32>>,
    pub pieces: usize,
    /// Handles or a surface with one side: more than a disc with holes.
    pub simple: bool,
}

const ROUGH_MESH: &str = "the region's triangles do not make one sheet (an edge has more than two \
                          triangles, or neighbors face different ways); repair the mesh first";

impl Sheet {
    pub(super) fn of(mesh: &TriangleMesh) -> Result<Self, String> {
        let mut owner: HashMap<(u32, u32), usize> =
            HashMap::with_capacity(mesh.triangles.len() * 3);
        for (t, tri) in mesh.triangles.iter().enumerate() {
            for k in 0..3 {
                if owner.insert((tri[k], tri[(k + 1) % 3]), t).is_some() {
                    return Err(ROUGH_MESH.to_owned());
                }
            }
        }
        // Each vertex's triangles, walked from edge to edge: one vertex per
        // walk.
        let mut triangles = vec![[u32::MAX; 3]; mesh.triangles.len()];
        let mut vertex = Vec::with_capacity(mesh.vertices.len());
        for t in 0..mesh.triangles.len() {
            for k in 0..3 {
                if triangles[t][k] != u32::MAX {
                    continue;
                }
                let v = mesh.triangles[t][k];
                let new = vertex.len() as u32;
                vertex.push(v);
                let mut stack = vec![t];
                while let Some(at) = stack.pop() {
                    let tri = mesh.triangles[at];
                    let Some(c) = (0..3).find(|&c| tri[c] == v) else {
                        continue;
                    };
                    if triangles[at][c] != u32::MAX {
                        continue;
                    }
                    triangles[at][c] = new;
                    let (next, last) = (tri[(c + 1) % 3], tri[(c + 2) % 3]);
                    stack.extend(owner.get(&(next, v)));
                    stack.extend(owner.get(&(v, last)));
                }
            }
        }
        let edges = edge_triangles(&triangles);
        // Pieces.
        let mut root: Vec<u32> = (0..vertex.len() as u32).collect();
        fn find(root: &mut [u32], mut v: u32) -> u32 {
            while root[v as usize] != v {
                root[v as usize] = root[root[v as usize] as usize];
                v = root[v as usize];
            }
            v
        }
        for tri in &triangles {
            for k in 1..3 {
                let (a, b) = (find(&mut root, tri[0]), find(&mut root, tri[k]));
                root[a as usize] = b;
            }
        }
        let pieces = (0..vertex.len() as u32)
            .filter(|&v| root[v as usize] == v)
            .count();
        // Borders: each border vertex has one edge out now.
        let mut next: HashMap<u32, u32> = HashMap::new();
        for tri in &triangles {
            for k in 0..3 {
                let (a, b) = (tri[k], tri[(k + 1) % 3]);
                let key = super::super::edge_key(a, b);
                if edges.get(&key).is_some_and(|t| t.len() == 1) {
                    next.insert(a, b);
                }
            }
        }
        let mut starts: Vec<u32> = next.keys().copied().collect();
        starts.sort_unstable();
        let mut loops = Vec::new();
        for start in starts {
            let mut lp = Vec::new();
            let mut at = start;
            while let Some(to) = next.remove(&at) {
                lp.push(at);
                at = to;
            }
            if !lp.is_empty() {
                loops.push(lp);
            }
        }
        let place = |v: u32| mesh.vertices[vertex[v as usize] as usize];
        let length = |lp: &[u32]| -> f64 {
            (0..lp.len())
                .map(|i| norm(sub(place(lp[(i + 1) % lp.len()]), place(lp[i]))))
                .sum()
        };
        loops.sort_by(|a, b| length(b).total_cmp(&length(a)));
        let euler = vertex.len() as i64 - edges.len() as i64 + triangles.len() as i64;
        let simple = euler == 2 * pieces as i64 - loops.len() as i64;
        Ok(Self {
            triangles,
            vertex,
            loops,
            pieces,
            simple,
        })
    }

    pub(super) fn points(&self, mesh: &TriangleMesh) -> Vec<Point> {
        self.vertex
            .iter()
            .map(|&v| mesh.vertices[v as usize])
            .collect()
    }
}

/// The region laid flat over `base` (Auto: the first of the mean plane, a
/// cylinder or cone, and its own triangles that it does not fold over).
pub(super) fn lay_flat(mesh: &TriangleMesh, sheet: &Sheet, base: Base) -> Result<Laid, String> {
    let points = sheet.points(mesh);
    let laid = match base {
        Base::Plane => over_plane(mesh, sheet, &points, 0.02)?.ok_or(
            "the region folds over as seen square to its mean plane; fit it over a cylinder, a \
             cone or its own triangles",
        )?,
        Base::Cylinder => unrolled(mesh, sheet, &points, SurfaceKind::Cylinder, 0.05)?.0,
        Base::Cone => unrolled(mesh, sheet, &points, SurfaceKind::Cone, 0.05)?.0,
        Base::Mesh => by_triangles(sheet, &points)?,
        Base::Auto => match over_plane(mesh, sheet, &points, 0.3)? {
            Some(laid) => laid,
            None => {
                let mut found: Option<(Laid, f64)> = None;
                for kind in [SurfaceKind::Cylinder, SurfaceKind::Cone] {
                    if let Ok(this) = unrolled(mesh, sheet, &points, kind, 0.3)
                        && found.as_ref().is_none_or(|(_, d)| this.1 < 0.9 * d)
                    {
                        found = Some(this);
                    }
                }
                match found {
                    Some((laid, _)) => laid,
                    None => by_triangles(sheet, &points)?,
                }
            }
        },
    };
    let mut laid = laid;
    if matches!(laid.base, Base::Cylinder | Base::Cone) {
        // Along the axis, unless a turned rectangle round the region is
        // much the smaller: the surface goes on to the rectangle.
        let mut turned = laid.flat.clone();
        square_up(&mut turned);
        if rectangle(&turned) < 0.8 * rectangle(&laid.flat) {
            laid.flat = turned;
        }
    } else {
        square_up(&mut laid.flat);
    }
    Ok(laid)
}

/// Over the mean plane; None when more than a hundredth of the region
/// leans against it by less than `lean` (the cosine).
fn over_plane(
    mesh: &TriangleMesh,
    sheet: &Sheet,
    points: &[Point],
    lean: f64,
) -> Result<Option<Laid>, String> {
    let (mean, m) = scatter(points);
    let mut normal = symmetric_eigen(m).1[0];
    let normals: Vec<Point> = (0..mesh.triangles.len())
        .map(|t| area_normal(&corners(mesh, t)))
        .collect();
    let sum = normals
        .iter()
        .fold([0.0; 3], |s, n| mitcad_vec3::add(s, *n));
    if dot(sum, normal) < 0.0 {
        normal = normal.map(|v| -v);
    }
    let total: f64 = normals.iter().map(|n| norm(*n)).sum();
    let against: f64 = normals
        .iter()
        .filter(|n| dot(**n, normal) <= lean * norm(**n))
        .map(|n| norm(*n))
        .sum();
    if against > 0.01 * total {
        return Ok(None);
    }
    let u = perpendicular(normal);
    let v = cross(normal, u);
    let flat = points
        .iter()
        .map(|p| {
            let d = sub(*p, mean);
            [dot(d, u), dot(d, v)]
        })
        .collect();
    debug_assert_eq!(points.len(), sheet.vertex.len());
    Ok(Some(Laid {
        base: Base::Plane,
        flat,
    }))
}

/// Unrolled from the cylinder or cone fitted to the region, and how far
/// the region lies from that.
fn unrolled(
    mesh: &TriangleMesh,
    sheet: &Sheet,
    points: &[Point],
    kind: SurfaceKind,
    lean: f64,
) -> Result<(Laid, f64), String> {
    let cone = kind == SurfaceKind::Cone;
    if sheet.pieces > 1 {
        return Err(in_pieces(sheet.pieces));
    }
    let fitted = fit_surface(mesh, kind)?;
    let Fitted::Cone {
        origin,
        axis,
        ref_dir,
        radius,
        half_angle,
        heights,
        ..
    } = fitted.surface
    else {
        return Err(kind.none_fits().to_owned());
    };
    let third = cross(axis, ref_dir);
    let outward = |p: Point| -> Point {
        let d = sub(p, origin);
        let h = dot(d, axis);
        let r = mitcad_vec3::unit(mitcad_vec3::add_scaled(d, axis, -h)).unwrap_or([0.0; 3]);
        mitcad_vec3::combine(r, half_angle.cos(), axis, -half_angle.sin())
    };
    let (mut out, mut inward, mut total) = (0.0, 0.0, 0.0);
    for t in 0..mesh.triangles.len() {
        let c = corners(mesh, t);
        let n = area_normal(&c);
        let size = norm(n);
        let along = dot(n, outward(super::super::centroid(&c)));
        total += size;
        if along >= lean * size {
            out += size;
        } else if along <= -lean * size {
            inward += size;
        }
    }
    if f64::max(out, inward) < 0.99 * total {
        return Err(if cone {
            "the region folds over as seen from the axis of the cone fitted to it; fit it over \
             its own triangles"
        } else {
            "the region folds over as seen from the axis of the cylinder fitted to it; fit it \
             over its own triangles"
        }
        .to_owned());
    }
    // The angles, each from its neighbour's: a region all the way round
    // meets itself a turn away.
    let raw: Vec<f64> = points
        .iter()
        .map(|p| {
            let d = sub(*p, origin);
            dot(d, third).atan2(dot(d, ref_dir))
        })
        .collect();
    let mut angle = vec![f64::NAN; raw.len()];
    let neighbours = neighbours(sheet.vertex.len(), &sheet.triangles);
    angle[0] = raw[0];
    let mut stack = vec![0usize];
    while let Some(v) = stack.pop() {
        for &w in &neighbours[v] {
            let w = w as usize;
            if angle[w].is_nan() {
                let d = (raw[w] - raw[v] + PI).rem_euclid(TAU) - PI;
                angle[w] = angle[v] + d;
                stack.push(w);
            }
        }
    }
    let round = sheet.triangles.iter().any(|t| {
        (0..3).any(|k| (angle[t[k] as usize] - angle[t[(k + 1) % 3] as usize]).abs() > PI)
    });
    if round {
        return Err(if cone {
            "the region goes all the way round the cone fitted to it; a free-form surface needs a \
             region that can be laid flat (split it along the axis, or fit a cone)"
        } else {
            "the region goes all the way round the cylinder fitted to it; a free-form surface \
             needs a region that can be laid flat (split it along the axis, or fit a cylinder)"
        }
        .to_owned());
    }
    // True to length at the middle height.
    let middle = radius + 0.5 * (heights[0] + heights[1]) * half_angle.tan();
    let sense = if out >= inward { 1.0 } else { -1.0 };
    let flat = points
        .iter()
        .zip(&angle)
        .map(|(p, a)| {
            let h = dot(sub(*p, origin), axis);
            [sense * a * middle, h / half_angle.cos()]
        })
        .collect();
    let base = if cone { Base::Cone } else { Base::Cylinder };
    Ok((Laid { base, flat }, fitted.deviation))
}

pub(super) fn in_pieces(count: usize) -> String {
    format!(
        "the region is in {count} pieces that do not touch along an edge; a free-form surface is \
         fitted to one piece (segment the mesh, or remove the smaller ones)"
    )
}

pub(super) fn neighbours(count: usize, triangles: &[[u32; 3]]) -> Vec<Vec<u32>> {
    let mut out = vec![Vec::new(); count];
    for t in triangles {
        for k in 0..3 {
            out[t[k] as usize].extend([t[(k + 1) % 3], t[(k + 2) % 3]]);
        }
    }
    for list in &mut out {
        list.sort_unstable();
        list.dedup();
    }
    out
}

// By the region's own triangles.

/// The most work a map may take (multiplications of one factoring): about
/// 200 000 triangles of an even mesh.
const MOST_WORK: f64 = 4e10;

/// The cotangents of a triangle's angles; a sliver's all made smaller
/// alike, so that its energy stays one that nothing makes negative.
fn cotangents(p: &[Point; 3]) -> [f64; 3] {
    let double = norm(area_normal(p));
    let dots: [f64; 3] = std::array::from_fn(|k| {
        let (a, b) = (sub(p[(k + 1) % 3], p[k]), sub(p[(k + 2) % 3], p[k]));
        dot(a, b)
    });
    let largest = dots.iter().fold(0.0f64, |m, d| m.max(d.abs()));
    let by = double.max(0.01 * largest).max(1e-300);
    dots.map(|d| d / by)
}

fn by_triangles(sheet: &Sheet, points: &[Point]) -> Result<Laid, String> {
    if sheet.pieces > 1 {
        return Err(in_pieces(sheet.pieces));
    }
    if sheet.loops.is_empty() {
        return Err(
            "the region is closed: it has no border to lay it flat from; a free-form surface \
             needs an open region (segment the mesh first)"
                .to_owned(),
        );
    }
    if !sheet.simple {
        return Err(
            "the region has a handle, as a ring or a cup's grip has, and cannot be laid flat; \
             segment the mesh into simpler regions first"
                .to_owned(),
        );
    }
    let length = |lp: &[u32]| -> f64 {
        (0..lp.len())
            .map(|i| {
                norm(sub(
                    points[lp[(i + 1) % lp.len()] as usize],
                    points[lp[i] as usize],
                ))
            })
            .sum()
    };
    let border = length(&sheet.loops[0]);
    if sheet.loops[1..].iter().any(|lp| length(lp) > 0.5 * border) {
        return Err(
            "the region is open at two ends, as a tube is, and cannot be laid flat; split it \
             along its length first"
                .to_owned(),
        );
    }
    // Holes closed by a fan each, for the map only.
    let real = sheet.triangles.len();
    let mut triangles = sheet.triangles.clone();
    let mut places = points.to_vec();
    for lp in &sheet.loops[1..] {
        let mut middle = [0.0; 3];
        for &v in lp {
            middle = mitcad_vec3::add_scaled(middle, points[v as usize], 1.0 / lp.len() as f64);
        }
        let centre = places.len() as u32;
        places.push(middle);
        for i in 0..lp.len() {
            triangles.push([lp[(i + 1) % lp.len()], lp[i], centre]);
        }
    }
    let count = places.len();
    let around = neighbours(count, &triangles);
    let place = narrow_order(&around);
    let mut first: Vec<usize> = (0..count).collect();
    for (v, list) in around.iter().enumerate() {
        for &w in list {
            let (a, b) = (place[v], place[w as usize]);
            first[a] = first[a].min(b);
        }
    }
    if Lower::work(&first) > MOST_WORK {
        return Err(
            "the region has too many triangles to be laid flat by them; decimate the mesh first, \
             or fit it over a plane, a cylinder or a cone"
                .to_owned(),
        );
    }
    let shape = |t: &[u32; 3]| t.map(|v| places[v as usize]);
    let cots: Vec<[f64; 3]> = triangles.iter().map(|t| cotangents(&shape(t))).collect();
    const FAILED: &str = "the region could not be laid flat by its triangles; repair or smooth \
                          the mesh first";

    let areas: Vec<f64> = triangles[..real].iter().map(|t| area(&shape(t))).collect();
    let total: f64 = areas.iter().sum();
    let flat_area = |flat: &[Flat], t: &[u32; 3]| {
        let [a, b, c] = t.map(|v| flat[v as usize]);
        0.5 * turn(minus(b, a), minus(c, a))
    };
    let sound = |flat: &[Flat]| {
        let turned: f64 = triangles[..real]
            .iter()
            .zip(&areas)
            .filter(|(t, _)| flat_area(flat, t) <= 0.0)
            .map(|(_, a)| a)
            .sum();
        let outline: Vec<Flat> = sheet.loops[0].iter().map(|&v| flat[v as usize]).collect();
        turned <= 0.01 * total && !crosses_itself(&outline, 6)
    };
    // The harmonic map with the triangles' own weights is the truest to them;
    // where it turns any over, the weights are kept positive, which cannot.
    let convex = |least: f64| {
        let border = &sheet.loops[0];
        into_convex(border, &triangles, &cots, &places, &place, &first, least)
    };
    let (start, four_sided) = match convex(f64::NEG_INFINITY) {
        Some(map) if sound(&map.0) => map,
        _ => convex(0.05).ok_or(FAILED)?,
    };
    // How unevenly a map is spread, without the last fiftieth either way.
    let unevenness = |flat: &[Flat]| {
        let mut spread: Vec<f64> = triangles[..real]
            .iter()
            .zip(&areas)
            .filter(|(_, a)| **a > 1e-9 * total)
            .map(|(t, a)| flat_area(flat, t).max(0.0) / a)
            .collect();
        spread.sort_by(f64::total_cmp);
        let cut = spread.len() / 50;
        match (spread.get(cut), spread.iter().nth_back(cut)) {
            (Some(low), Some(high)) => high / low.max(1e-300),
            _ => f64::INFINITY,
        }
    };
    // A region with four corners keeps them where they are not forced: the
    // surface then ends where the region does. Others let go of the circle
    // or rectangle, kept so when no more than stray triangles turn over and
    // the border does not cross itself.
    let mut flat = if four_sided && unevenness(&start) <= 6.0 {
        start
    } else {
        match let_go(&start, &triangles, &cots, &places, &place, &first) {
            Some(flat) if sound(&flat) => flat,
            _ => start,
        }
    };
    if unevenness(&flat) > 60.0 {
        return Err(
            "the region closes in on itself too far to be laid flat; segment it into smaller \
             regions first"
                .to_owned(),
        );
    }
    flat.truncate(points.len());
    Ok(Laid {
        base: Base::Mesh,
        flat,
    })
}

/// The Laplacian of the weights (half the sum of the cotangents across each
/// edge, at least `least`), without the rows and columns of `fixed`.
fn laplacian(
    triangles: &[[u32; 3]],
    cots: &[[f64; 3]],
    place: &[usize],
    first: &[usize],
    least: f64,
    fixed: &[bool],
    held: f64,
) -> Option<Factor> {
    let mut l = Lower::new(first.to_vec());
    for (t, cot) in triangles.iter().zip(cots) {
        for k in 0..3 {
            let w = (0.5 * cot[k]).max(least);
            let (a, b) = (t[(k + 1) % 3] as usize, t[(k + 2) % 3] as usize);
            for v in [a, b] {
                if !fixed[v] {
                    l.add(place[v], place[v], w);
                }
            }
            if !fixed[a] && !fixed[b] {
                l.add(place[a].max(place[b]), place[a].min(place[b]), -w);
            }
        }
    }
    for (v, f) in fixed.iter().enumerate() {
        if *f {
            l.add(place[v], place[v], 1.0);
        }
    }
    l.add(0, 0, held);
    l.factor()
}

/// Solves for both coordinates, given and returned by vertex.
fn solve_flat(factor: &Factor, rhs: &[Flat], place: &[usize]) -> Vec<Flat> {
    let solved = [0, 1].map(|d| {
        let mut b = vec![0.0; rhs.len()];
        for (v, r) in rhs.iter().enumerate() {
            b[place[v]] = r[d];
        }
        factor.solve(b)
    });
    place
        .iter()
        .map(|&p| [solved[0][p], solved[1][p]])
        .collect()
}

/// The harmonic map into a rectangle whose corners are the border's four
/// sharpest (true), or into a circle where it has no four; the weights at
/// least `least`.
fn into_convex(
    border: &[u32],
    triangles: &[[u32; 3]],
    cots: &[[f64; 3]],
    places: &[Point],
    place: &[usize],
    first: &[usize],
    least: f64,
) -> Option<(Vec<Flat>, bool)> {
    let n = border.len();
    let mut along = vec![0.0; n + 1];
    for i in 0..n {
        let (a, b) = (border[i] as usize, border[(i + 1) % n] as usize);
        along[i + 1] = along[i] + norm(sub(places[b], places[a]));
    }
    let total = along[n];
    // The turning of the border within the surface at each vertex.
    let mut inside = vec![0.0; places.len()];
    for t in triangles {
        for k in 0..3 {
            let p = places[t[k] as usize];
            let (a, b) = (
                sub(places[t[(k + 1) % 3] as usize], p),
                sub(places[t[(k + 2) % 3] as usize], p),
            );
            inside[t[k] as usize] += norm(cross(a, b)).atan2(dot(a, b));
        }
    }
    let turning: Vec<f64> = border.iter().map(|&v| PI - inside[v as usize]).collect();
    // Summed over a stretch, so that a jagged border's teeth cancel.
    let reach = (0.02 * total).max(1.5 * total / n as f64);
    let summed: Vec<f64> = (0..n)
        .map(|i| {
            let mut sum = turning[i];
            for step in [1, n - 1] {
                let mut j = i;
                let mut gone = 0.0;
                for _ in 0..n / 2 {
                    let to = (j + step) % n;
                    let edge = if step == 1 { j } else { to };
                    gone += along[edge + 1] - along[edge];
                    if gone > reach {
                        break;
                    }
                    j = to;
                    sum += turning[j];
                }
            }
            sum
        })
        .collect();
    let mut order: Vec<usize> = (0..n).collect();
    order.sort_by(|&i, &j| {
        (summed[j] + 0.2 * turning[j])
            .total_cmp(&(summed[i] + 0.2 * turning[i]))
            .then(i.cmp(&j))
    });
    let mut chosen: Vec<usize> = Vec::new();
    for i in order {
        if chosen.len() == 4 || summed[i] < 40f64.to_radians() {
            break;
        }
        let apart = |j: usize| {
            let d = (along[i] - along[j]).abs();
            d.min(total - d)
        };
        if chosen.iter().all(|&j| apart(j) > 2.5 * reach) {
            // The stretch's sum is the same all round a sharp corner: the
            // vertex that makes most of it is the corner.
            let sharpest = (0..n)
                .filter(|&j| apart(j) <= reach && turning[j] > 0.6 * summed[i])
                .max_by(|&a, &b| turning[a].total_cmp(&turning[b]));
            chosen.push(sharpest.unwrap_or(i));
        }
    }
    let mut flat = vec![[0.0; 2]; places.len()];
    if chosen.len() == 4 {
        chosen.sort_unstable();
        let side = |k: usize| {
            let d = along[chosen[(k + 1) % 4]] - along[chosen[k]];
            if d > 0.0 { d } else { d + total }
        };
        let w = 0.5 * (side(0) + side(2));
        let h = 0.5 * (side(1) + side(3));
        let corner = [[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]];
        for k in 0..4 {
            let (from, to) = (corner[k], corner[(k + 1) % 4]);
            let mut i = chosen[k];
            while i != chosen[(k + 1) % 4] {
                let mut d = along[i] - along[chosen[k]];
                if d < 0.0 {
                    d += total;
                }
                let s = d / side(k);
                flat[border[i] as usize] = [
                    from[0] + s * (to[0] - from[0]),
                    from[1] + s * (to[1] - from[1]),
                ];
                i = (i + 1) % n;
            }
        }
    } else {
        let radius = total / TAU;
        for i in 0..n {
            let a = TAU * along[i] / total;
            flat[border[i] as usize] = [radius * a.cos(), radius * a.sin()];
        }
    }
    let mut fixed = vec![false; places.len()];
    for &v in border {
        fixed[v as usize] = true;
    }
    let mut rhs = flat.clone();
    for (t, cot) in triangles.iter().zip(cots) {
        for k in 0..3 {
            let w = (0.5 * cot[k]).max(least);
            let (a, b) = (t[(k + 1) % 3] as usize, t[(k + 2) % 3] as usize);
            for (v, other) in [(a, b), (b, a)] {
                if !fixed[v] && fixed[other] {
                    for d in 0..2 {
                        rhs[v][d] += w * flat[other][d];
                    }
                }
            }
        }
    }
    let factor = laplacian(triangles, cots, place, first, least, &fixed, 0.0)?;
    let flat = solve_flat(&factor, &rhs, place);
    flat.iter()
        .flatten()
        .all(|v| v.is_finite())
        .then_some((flat, chosen.len() == 4))
}

/// The map let go of its border, each triangle as near to its own shape
/// as its neighbours allow.
fn let_go(
    start: &[Flat],
    triangles: &[[u32; 3]],
    cots: &[[f64; 3]],
    places: &[Point],
    place: &[usize],
    first: &[usize],
) -> Option<Vec<Flat>> {
    // Each triangle in its own plane.
    let own: Vec<[Flat; 3]> = triangles
        .iter()
        .map(|t| {
            let p = t.map(|v| places[v as usize]);
            let (a, b) = (sub(p[1], p[0]), sub(p[2], p[0]));
            let long = norm(a).max(1e-300);
            [
                [0.0, 0.0],
                [long, 0.0],
                [dot(a, b) / long, norm(cross(a, b)) / long],
            ]
        })
        .collect();
    let free = vec![false; places.len()];
    let factor = laplacian(triangles, cots, place, first, f64::NEG_INFINITY, &free, 1.0)?;
    let held = place.iter().position(|&p| p == 0)?;
    let mut flat = start.to_vec();
    let size = own
        .iter()
        .map(|t| t[1][0] * t[2][1])
        .sum::<f64>()
        .abs()
        .sqrt();
    for _ in 0..200 {
        let mut rhs = vec![[0.0; 2]; places.len()];
        rhs[held] = flat[held];
        for ((t, cot), x) in triangles.iter().zip(cots).zip(&own) {
            let (mut c, mut s) = (0.0, 0.0);
            for (k, weight) in cot.iter().enumerate() {
                let (a, b) = ((k + 1) % 3, (k + 2) % 3);
                let e = minus(x[b], x[a]);
                let f = minus(flat[t[b] as usize], flat[t[a] as usize]);
                c += weight * (e[0] * f[0] + e[1] * f[1]);
                s += weight * turn(e, f);
            }
            let r = c.hypot(s).max(1e-300);
            let (c, s) = (c / r, s / r);
            for (k, weight) in cot.iter().enumerate() {
                let (a, b) = ((k + 1) % 3, (k + 2) % 3);
                let e = minus(x[b], x[a]);
                let w = 0.5 * weight;
                let turned = [w * (c * e[0] - s * e[1]), w * (s * e[0] + c * e[1])];
                for d in 0..2 {
                    rhs[t[b] as usize][d] += turned[d];
                    rhs[t[a] as usize][d] -= turned[d];
                }
            }
        }
        let next = solve_flat(&factor, &rhs, place);
        let moved = next
            .iter()
            .zip(&flat)
            .map(|(a, b)| (a[0] - b[0]).hypot(a[1] - b[1]))
            .fold(0.0, f64::max);
        flat = next;
        if !moved.is_finite() {
            return None;
        }
        if moved < 1e-4 * size {
            break;
        }
    }
    Some(flat)
}

/// Whether the closed outline crosses itself, but for crossings of sides
/// at most `near` apart along it.
pub(super) fn crosses_itself(outline: &[Flat], near: usize) -> bool {
    let n = outline.len();
    // Sides sorted by where they start along x: only overlapping ones meet.
    let side = |i: usize| (outline[i], outline[(i + 1) % n]);
    let low = |i: usize| f64::min(side(i).0[0], side(i).1[0]);
    let high = |i: usize| f64::max(side(i).0[0], side(i).1[0]);
    let mut order: Vec<usize> = (0..n).collect();
    order.sort_by(|&i, &j| low(i).total_cmp(&low(j)));
    for (k, &i) in order.iter().enumerate() {
        let (a, b) = side(i);
        for &j in &order[k + 1..] {
            if low(j) > high(i) {
                break;
            }
            let apart = i.abs_diff(j);
            if apart.min(n - apart) <= near {
                continue;
            }
            let (c, d) = side(j);
            let across = |p: Flat, q: Flat, r: Flat, s: Flat| {
                turn(minus(q, p), minus(r, p)) * turn(minus(q, p), minus(s, p)) < 0.0
            };
            if across(a, b, c, d) && across(c, d, a, b) {
                return true;
            }
        }
    }
    false
}

/// A closed outline, its sides sorted into strips across x, to tell what
/// lies within.
pub(super) struct Outline {
    sides: Vec<Vec<[Flat; 2]>>,
    low: f64,
    width: f64,
}

impl Outline {
    pub(super) fn new(outline: Vec<Flat>) -> Self {
        let count = outline.len().clamp(1, 1024);
        let low = outline.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
        let high = outline
            .iter()
            .map(|p| p[0])
            .fold(f64::NEG_INFINITY, f64::max);
        let mut out = Self {
            sides: vec![Vec::new(); count],
            low,
            width: ((high - low) / count as f64).max(1e-300),
        };
        for (i, p) in outline.iter().enumerate() {
            let q = outline[(i + 1) % outline.len()];
            let (a, b) = (out.strip(p[0].min(q[0])), out.strip(p[0].max(q[0])));
            for sides in &mut out.sides[a..=b] {
                sides.push([*p, q]);
            }
        }
        out
    }

    fn strip(&self, x: f64) -> usize {
        (((x - self.low) / self.width).max(0.0) as usize).min(self.sides.len() - 1)
    }

    /// Whether the point lies within: an odd number of sides above it.
    pub(super) fn holds(&self, at: Flat) -> bool {
        self.sides[self.strip(at[0])]
            .iter()
            .filter(|[p, q]| {
                (p[0] > at[0]) != (q[0] > at[0])
                    && p[1] + (at[0] - p[0]) / (q[0] - p[0]) * (q[1] - p[1]) > at[1]
            })
            .count()
            % 2
            == 1
    }
}

/// The area of the upright rectangle round the points.
fn rectangle(flat: &[Flat]) -> f64 {
    [0, 1]
        .map(|k| {
            let low = flat.iter().map(|p| p[k]).fold(f64::INFINITY, f64::min);
            let high = flat.iter().map(|p| p[k]).fold(f64::NEG_INFINITY, f64::max);
            high - low
        })
        .iter()
        .product()
}

/// Turned so that the rectangle round the points is the smallest, its long
/// side along u.
fn square_up(flat: &mut [Flat]) {
    let mut sorted = flat.to_vec();
    sorted.sort_by(|a, b| a[0].total_cmp(&b[0]).then(a[1].total_cmp(&b[1])));
    let mut hull: Vec<Flat> = Vec::new();
    for pass in 0..2 {
        let from = hull.len();
        let points: Box<dyn Iterator<Item = &Flat>> = if pass == 0 {
            Box::new(sorted.iter())
        } else {
            Box::new(sorted.iter().rev())
        };
        for p in points {
            while hull.len() >= from + 2 {
                let (a, b) = (hull[hull.len() - 2], hull[hull.len() - 1]);
                if turn(minus(b, a), minus(*p, a)) > 0.0 {
                    break;
                }
                hull.pop();
            }
            hull.push(*p);
        }
        hull.pop();
    }
    let extent = |along: Flat| -> [f64; 4] {
        let mut e = [
            f64::INFINITY,
            f64::NEG_INFINITY,
            f64::INFINITY,
            f64::NEG_INFINITY,
        ];
        for p in &hull {
            let (x, y) = (along[0] * p[0] + along[1] * p[1], turn(along, *p));
            e = [e[0].min(x), e[1].max(x), e[2].min(y), e[3].max(y)];
        }
        e
    };
    let mut best = ([1.0, 0.0], f64::INFINITY);
    for i in 0..hull.len() {
        let d = minus(hull[(i + 1) % hull.len()], hull[i]);
        let l = d[0].hypot(d[1]);
        if l <= 0.0 {
            continue;
        }
        let along = [d[0] / l, d[1] / l];
        let e = extent(along);
        let size = (e[1] - e[0]) * (e[3] - e[2]);
        if size < best.1 * (1.0 - 1e-9) {
            best = (along, size);
        }
    }
    let mut along = best.0;
    let e = extent(along);
    if e[3] - e[2] > e[1] - e[0] {
        along = [-along[1], along[0]];
    }
    for p in flat {
        *p = [along[0] * p[0] + along[1] * p[1], turn(along, *p)];
    }
}
