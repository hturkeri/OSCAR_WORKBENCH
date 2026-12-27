// SPDX-License-Identifier: MIT
//! Points of the neutral surfaces, the nearest point of one, and the
//! refinement of an intersection curve the file keeps as a few points.

use mitcad_asm::brep::{P3, Surface, add, cross, dist, dot, norm, normalize, scale, sub};

/// The point at `(u, v)` in OCCT's parameters; `None` for surfaces only the
/// builder makes.
pub fn point(surface: &Surface, u: f64, v: f64) -> Option<P3> {
    let around = |axis: P3, x: P3, a: f64| {
        let y = cross(axis, x);
        add(scale(x, a.cos()), scale(y, a.sin()))
    };
    Some(match surface {
        Surface::Plane {
            origin,
            normal,
            u_dir,
        } => add(
            *origin,
            add(scale(*u_dir, u), scale(cross(*normal, *u_dir), v)),
        ),
        Surface::Cone {
            origin,
            axis,
            ref_dir,
            radius,
            half_angle,
        } => {
            let (s, c) = half_angle.sin_cos();
            add(
                *origin,
                add(
                    scale(around(*axis, *ref_dir, u), radius + v * s),
                    scale(*axis, v * c),
                ),
            )
        }
        Surface::Sphere {
            center,
            axis,
            ref_dir,
            radius,
        } => add(
            *center,
            add(
                scale(around(*axis, *ref_dir, u), radius * v.cos()),
                scale(*axis, radius * v.sin()),
            ),
        ),
        Surface::Torus {
            center,
            axis,
            ref_dir,
            major,
            minor,
        } => add(
            *center,
            add(
                scale(around(*axis, *ref_dir, u), major + minor * v.cos()),
                scale(*axis, minor * v.sin()),
            ),
        ),
        Surface::BSpline(b) => b.eval(
            wrap(u, b.u_range(), b.u_closed || b.u_periodic),
            wrap(v, b.v_range(), b.v_closed || b.v_periodic),
        ),
        Surface::Extrusion { curve, dir } => add(curve.eval(u), scale(*dir, v)),
        Surface::Revolution {
            curve,
            origin,
            axis,
        } => {
            let d = sub(curve.eval(v), *origin);
            let along = scale(*axis, dot(d, *axis));
            let r = sub(d, along);
            add(
                add(*origin, along),
                add(scale(r, u.cos()), scale(cross(*axis, r), u.sin())),
            )
        }
        Surface::Offset { basis, distance } => {
            let (p, n) = normal(basis, u, v)?;
            add(p, scale(n, *distance))
        }
        _ => return None,
    })
}

fn wrap(t: f64, (a, b): (f64, f64), closed: bool) -> f64 {
    if closed && b > a && !(a..=b).contains(&t) {
        a + (t - a).rem_euclid(b - a)
    } else {
        t.clamp(a.min(b), b.max(a))
    }
}

/// The parameters a surface spans, unbounded ones as a turn or a metre.
fn domain(surface: &Surface) -> [(f64, f64); 2] {
    const TURN: (f64, f64) = (0.0, std::f64::consts::TAU);
    const FAR: (f64, f64) = (-1000.0, 1000.0);
    match surface {
        Surface::BSpline(b) => [b.u_range(), b.v_range()],
        Surface::Extrusion { curve, .. } => [curve.range().unwrap_or(TURN), FAR],
        Surface::Revolution { curve, .. } => [TURN, curve.range().unwrap_or(FAR)],
        Surface::Offset { basis, .. } => domain(basis),
        Surface::Plane { .. } => [FAR, FAR],
        Surface::Cone { .. } => [TURN, FAR],
        _ => [TURN, TURN],
    }
}

/// The derivatives at `(u, v)` by differences, kept inside the domain.
fn derivatives(surface: &Surface, u: f64, v: f64) -> Option<[P3; 2]> {
    let d = domain(surface);
    let one = |i: usize| -> Option<P3> {
        let t = [u, v][i];
        let (a, b) = d[i];
        let h = (b - a) * 1e-6;
        let (lo, hi) = ((t - h).max(a.min(t)), (t + h).min(b.max(t)));
        let at = |t: f64| match i {
            0 => point(surface, t, v),
            _ => point(surface, u, t),
        };
        Some(scale(sub(at(hi)?, at(lo)?), 1.0 / (hi - lo)))
    };
    Some([one(0)?, one(1)?])
}

/// The point at `(u, v)` and the unit normal there.
fn normal(surface: &Surface, u: f64, v: f64) -> Option<(P3, P3)> {
    let [du, dv] = derivatives(surface, u, v)?;
    let n = cross(du, dv);
    (norm(n) > 0.0).then_some((point(surface, u, v)?, normalize(n)))
}

/// The point of `surface` nearest to `p` and a unit normal there. `near`
/// holds the parameters of the last point found on the surface, where the
/// search starts.
fn nearest(surface: &Surface, p: P3, near: &mut Option<[f64; 2]>) -> Option<(P3, P3)> {
    // From the axis outwards: the point's height and distance.
    let polar = |origin: P3, axis: P3| {
        let d = sub(p, origin);
        let h = dot(d, axis);
        let r = sub(d, scale(axis, h));
        (h, norm(r), normalize(r))
    };
    match surface {
        Surface::Plane { origin, normal, .. } => {
            let h = dot(sub(p, *origin), *normal);
            Some((sub(p, scale(*normal, h)), *normal))
        }
        Surface::Cone {
            origin,
            axis,
            radius,
            half_angle,
            ..
        } => {
            let (h, rho, out) = polar(*origin, *axis);
            let (s, c) = half_angle.sin_cos();
            let n = sub(scale(out, c), scale(*axis, s));
            Some((sub(p, scale(n, (rho - radius) * c - h * s)), n))
        }
        Surface::Sphere { center, radius, .. } => {
            let n = normalize(sub(p, *center));
            Some((add(*center, scale(n, *radius)), n))
        }
        Surface::Torus {
            center,
            axis,
            major,
            minor,
            ..
        } => {
            let (_, _, out) = polar(*center, *axis);
            let c = add(*center, scale(out, *major));
            let n = normalize(sub(p, c));
            Some((add(c, scale(n, *minor)), n))
        }
        _ => {
            let d = domain(surface);
            let [mut u, mut v] = match *near {
                Some(near) => near,
                None => seed(surface, p)?,
            };
            for _ in 0..30 {
                let q = point(surface, u, v)?;
                let [du, dv] = derivatives(surface, u, v)?;
                let r = sub(p, q);
                let (a, b, c) = (dot(du, du), dot(du, dv), dot(dv, dv));
                let (e, f) = (dot(r, du), dot(r, dv));
                let det = a * c - b * b;
                if det.abs() <= 1e-14 * a * c {
                    break;
                }
                let (su, sv) = ((c * e - b * f) / det, (a * f - b * e) / det);
                let next = |t: f64, s: f64, (lo, hi): (f64, f64)| {
                    let limit = (hi - lo) / 4.0;
                    (t + s.clamp(-limit, limit)).clamp(lo, hi)
                };
                let (nu, nv) = (next(u, su, d[0]), next(v, sv, d[1]));
                let step = norm(add(scale(du, nu - u), scale(dv, nv - v)));
                (u, v) = (nu, nv);
                if step < 1e-10 {
                    break;
                }
            }
            *near = Some([u, v]);
            normal(surface, u, v)
        }
    }
}

/// The nearest of a grid of points of the surface.
fn seed(surface: &Surface, p: P3) -> Option<[f64; 2]> {
    let [(u0, u1), (v0, v1)] = domain(surface);
    let n = 24;
    let mut best = None;
    for i in 0..=n {
        for j in 0..=n {
            let u = u0 + (u1 - u0) * f64::from(i) / f64::from(n);
            let v = v0 + (v1 - v0) * f64::from(j) / f64::from(n);
            let d = dist(point(surface, u, v)?, p);
            if best.is_none_or(|(b, _)| d < b) {
                best = Some((d, [u, v]));
            }
        }
    }
    best.map(|(_, uv)| uv)
}

/// `p` moved onto both surfaces within the plane through it across
/// `along`; `None` where that does not converge.
fn onto_both(
    surfaces: [&Surface; 2],
    p: P3,
    along: P3,
    near: &mut [Option<[f64; 2]>; 2],
) -> Option<P3> {
    let mut p = p;
    for _ in 0..40 {
        let (q1, n1) = nearest(surfaces[0], p, &mut near[0])?;
        let (q2, n2) = nearest(surfaces[1], p, &mut near[1])?;
        // n1.x = n1.(q1 - p), n2.x = n2.(q2 - p), along.x = 0.
        let (r1, r2) = (dot(n1, sub(q1, p)), dot(n2, sub(q2, p)));
        let det = dot(cross(n1, n2), along);
        if det.abs() < 1e-7 {
            return None;
        }
        let x = scale(
            add(scale(cross(n2, along), r1), scale(cross(along, n1), r2)),
            1.0 / det,
        );
        p = add(p, x);
        if !p.iter().all(|v| v.is_finite()) {
            return None;
        }
        if norm(x) < 1e-9 {
            return (dist(q1, p) < 1e-5 && dist(q2, p) < 1e-5).then_some(p);
        }
    }

    None
}

/// The intersection curve through the file's points (`points`, whose
/// curve the file says strays from them by up to some tenths of a
/// millimetre between them) with points of both surfaces put in between
/// until the cubic through them is within `fit` of the surfaces.
pub fn refine(surfaces: [&Surface; 2], points: &[P3], fit: f64) -> Vec<P3> {
    const MOST: usize = 4096;
    let mut points = points.to_vec();
    points.dedup_by(|a, b| dist(*a, *b) < 1e-9);
    // (Of the intervals: whether they are good enough or hopeless.)
    let mut done = vec![false; points.len().saturating_sub(1)];
    for _ in 0..10 {
        if points.len() < 2 || points.len() > MOST || done.iter().all(|d| *d) {
            break;
        }
        let mut out = vec![points[0]];
        let mut out_done = Vec::new();
        let mut near = [None, None];
        for i in 0..points.len() - 1 {
            let (a, b) = (points[i], points[i + 1]);
            if !done[i] {
                let guess = middle(&points, i);
                let along = normalize(sub(b, a));
                let mid = onto_both(surfaces, guess, along, &mut near)
                    // Not on another branch.
                    .filter(|m| dist(*m, guess) < 0.5 * dist(a, b));
                match mid {
                    Some(m) => {
                        let good = dist(m, guess) < fit;
                        out.push(m);
                        out_done.extend([good, good]);
                    }
                    None => {
                        near = [None, None];
                        out_done.push(true);
                    }
                }
            } else {
                out_done.push(true);
            }
            out.push(b);
        }
        points = out;
        done = out_done;
    }
    points
}

/// The middle of the interval after point `i` of the cubic through the four
/// points around it, by chord length.
fn middle(points: &[P3], i: usize) -> P3 {
    let n = points.len();
    if n < 3 {
        return scale(add(points[i], points[i + 1]), 0.5);
    }
    let first = i.saturating_sub(1).min(n.saturating_sub(4));
    let near = &points[first..n.min(first + 4)];
    let params = chord_params(near);
    let k = i - first;
    let t = 0.5 * (params[k] + params[k + 1]);
    let mut p = [0.0; 3];
    for (j, q) in near.iter().enumerate() {
        let w: f64 = params
            .iter()
            .enumerate()
            .filter(|(m, _)| *m != j)
            .map(|(_, s)| (t - s) / (params[j] - s))
            .product();
        p = add(p, scale(*q, w));
    }
    p
}

/// The points' distances along the polyline through them.
pub fn chord_params(points: &[P3]) -> Vec<f64> {
    let mut t = 0.0;
    let mut out = Vec::with_capacity(points.len());
    for (i, p) in points.iter().enumerate() {
        if i > 0 {
            t += dist(points[i - 1], *p);
        }
        out.push(t);
    }
    out
}
