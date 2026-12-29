// SPDX-License-Identifier: MIT
//! Free-form fits on exact shapes sampled as meshes: every fitted surface
//! is measured against the shape itself, not only against the mesh.

use std::f64::consts::{PI, TAU};

use mitcad_vec3::{add_scaled, cross, dot, norm, sub, unit};

use super::super::synthetic::noisy_sphere;
use super::super::{Point, TriangleMesh};
use super::*;

/// An even number in 0..1 of a seed.
fn chance(seed: u64) -> f64 {
    let mut z = seed.wrapping_mul(0x9e37_79b9_7f4a_7c15) ^ 0x2545_f491_4f6c_dd1d;
    z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
    ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64
}

/// How a shape is sampled.
#[derive(Clone, Copy)]
struct Sampling {
    cells: [usize; 2],
    /// Up to this far along the normal, either way, evenly spread.
    noise: f64,
    /// The inner vertices moved by up to this share of a cell.
    uneven: f64,
    /// Cells left out round a place (in the parameters, 0..1), within a
    /// radius.
    hole: Option<([f64; 2], f64)>,
}

fn even(nu: usize, nv: usize) -> Sampling {
    Sampling {
        cells: [nu, nv],
        noise: 0.0,
        uneven: 0.0,
        hole: None,
    }
}

type Place<'a> = &'a dyn Fn(f64, f64) -> Point;

fn sampled(place: Place, s: Sampling) -> TriangleMesh {
    let [nu, nv] = s.cells;
    let mut mesh = TriangleMesh::default();
    for i in 0..=nu {
        for j in 0..=nv {
            let seed = (i * (nv + 1) + j) as u64;
            let shift = |k: u64, at: usize, n: usize| {
                if at == 0 || at == n {
                    0.0
                } else {
                    s.uneven * (2.0 * chance(4 * seed + k) - 1.0)
                }
            };
            let u = (i as f64 + shift(0, i, nu)) / nu as f64;
            let v = (j as f64 + shift(1, j, nv)) / nv as f64;
            let p = place(u, v);
            let h = 1e-5;
            let n = unit(cross(
                sub(place(u + h, v), place(u - h, v)),
                sub(place(u, v + h), place(u, v - h)),
            ))
            .unwrap();
            mesh.vertices.push(add_scaled(
                p,
                n,
                s.noise * (2.0 * chance(4 * seed + 2) - 1.0),
            ));
        }
    }
    let at = |i: usize, j: usize| (i * (nv + 1) + j) as u32;
    for i in 0..nu {
        for j in 0..nv {
            let middle = [(i as f64 + 0.5) / nu as f64, (j as f64 + 0.5) / nv as f64];
            if s.hole
                .is_some_and(|(c, r)| (middle[0] - c[0]).hypot(middle[1] - c[1]) < r)
            {
                continue;
            }
            let (a, b, c, d) = (at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1));
            if (i + j) % 2 == 0 {
                mesh.triangles.extend([[a, b, c], [a, c, d]]);
            } else {
                mesh.triangles.extend([[a, b, d], [b, c, d]]);
            }
        }
    }
    super::super::joined(&mesh)
}

fn cylinder(turn: f64) -> impl Fn(f64, f64) -> Point {
    move |u, v| {
        let a = turn * u;
        [10.0 * a.cos(), 10.0 * a.sin(), 30.0 * v]
    }
}

fn off_cylinder(p: Point) -> f64 {
    (p[0].hypot(p[1]) - 10.0).abs()
}

/// A torus of radii 30 and 8: 100 degrees round, 250 degrees of its tube.
fn torus_piece(u: f64, v: f64) -> Point {
    let (a, b) = (100f64.to_radians() * u, 250f64.to_radians() * v);
    let r = 30.0 + 8.0 * b.cos();
    [r * a.cos(), r * a.sin(), 8.0 * b.sin()]
}

fn off_torus(p: Point) -> f64 {
    ((p[0].hypot(p[1]) - 30.0).hypot(p[2]) - 8.0).abs()
}

fn saddle(u: f64, v: f64) -> Point {
    let (x, y) = (40.0 * u - 20.0, 30.0 * v - 15.0);
    [x, y, x * y / 40.0 + x * x / 100.0]
}

fn off_saddle(p: Point) -> f64 {
    let [x, y, z] = p;
    let (fx, fy) = (y / 40.0 + x / 50.0, x / 40.0);
    (z - x * y / 40.0 - x * x / 100.0).abs() / (1.0 + fx * fx + fy * fy).sqrt()
}

/// A wavy sheet 80 by 60.
fn wavy(u: f64, v: f64) -> Point {
    let (x, y) = (80.0 * u, 60.0 * v);
    [x, y, 3.0 * (x / 9.0).sin() * (y / 11.0).cos()]
}

fn off_wavy(p: Point) -> f64 {
    let [x, y, z] = p;
    let (fx, fy) = (
        3.0 / 9.0 * (x / 9.0).cos() * (y / 11.0).cos(),
        3.0 / 11.0 * (x / 9.0).sin() * (y / 11.0).sin(),
    );
    (z - 3.0 * (x / 9.0).sin() * (y / 11.0).cos()).abs() / (1.0 + fx * fx + fy * fy).sqrt()
}

/// Two arcs of radius 10 and 220 degrees that turn opposite ways, 25 wide:
/// a sheet folded like an S.
fn folded(u: f64, v: f64) -> Point {
    let turn = 220f64.to_radians();
    let a = 2.0 * turn * u;
    let [x, y] = if a <= turn {
        [10.0 * a.sin(), 10.0 - 10.0 * a.cos()]
    } else {
        let b = turn - (a - turn);
        // The second centre: beyond the arcs' common point.
        let centre = [20.0 * turn.sin(), 10.0 - 20.0 * turn.cos()];
        [centre[0] - 10.0 * b.sin(), centre[1] + 10.0 * b.cos()]
    };
    [x, y, 25.0 * v]
}

fn off_folded(p: Point) -> f64 {
    let turn = 220f64.to_radians();
    let first = (p[0].hypot(p[1] - 10.0) - 10.0).abs();
    let second = ((p[0] - 20.0 * turn.sin()).hypot(p[1] - 10.0 + 20.0 * turn.cos()) - 10.0).abs();
    first.min(second)
}

fn automatic(tolerance: f64) -> Options {
    Options {
        tolerance,
        counts: None,
        refine: true,
        base: Base::Auto,
        smoothing: 1.0,
        trim: false,
    }
}

/// The distances of the surface, all over its parameters, from the shape.
fn off_shape(net: &Net, off: &dyn Fn(Point) -> f64) -> Deviation {
    Deviation::of(
        (0..=150).flat_map(|i| {
            (0..=150).map(move |j| off(net.at([i, j].map(|k| f64::from(k) / 150.0))[0]))
        }),
    )
}

/// Fits, prints and returns the surface and its largest distance from the
/// shape.
fn fitted(
    name: &str,
    mesh: &TriangleMesh,
    options: &Options,
    off: &dyn Fn(Point) -> f64,
) -> (Freeform, f64) {
    let begin = std::time::Instant::now();
    let f = fit_freeform(mesh, options).unwrap_or_else(|e| panic!("{name}: {e}"));
    let time = begin.elapsed();
    let Deviation {
        largest: exact,
        rms,
        ..
    } = off_shape(&f.net, off);
    println!(
        "{name}: {} triangles, {:?}, {:?} poles, mesh {:.5} / {:.5} / {:.5} (largest/mean/RMS), \
         exact shape {exact:.5} (RMS {rms:.5}), {:?}, border {:?}, {time:.2?}",
        mesh.triangles.len(),
        f.base,
        f.net.counts,
        f.deviation.largest,
        f.deviation.mean,
        f.deviation.rms,
        f.stop,
        f.border.as_ref().map(|b| b.deviation),
    );
    f.boundary().unwrap();
    (f, exact)
}

#[test]
fn half_and_three_quarter_cylinders_are_unrolled() {
    // The tolerance holds at the mesh's points; between them the surface may
    // lie a little farther from the shape.
    for (name, turn, cells) in [("half", PI, 60), ("three quarters", 1.5 * PI, 90)] {
        let mesh = sampled(&cylinder(turn), even(cells, 30));
        let (f, exact) = fitted(name, &mesh, &automatic(0.005), &off_cylinder);
        assert_eq!((f.base, f.stop), (Base::Cylinder, Stop::Tolerance));
        assert!(f.deviation.largest <= 0.005 && exact <= 0.0075, "{exact}");
        assert!(f.beyond(0.005).is_none());
        // The same by the region's own triangles.
        let options = Options {
            base: Base::Mesh,
            ..automatic(0.005)
        };
        let (f, exact) = fitted(name, &mesh, &options, &off_cylinder);
        assert_eq!((f.base, f.stop), (Base::Mesh, Stop::Tolerance));
        assert!(exact <= 0.0075, "{exact}");
        // Its normal as the triangles' (out of the cylinder).
        let p = f.net.at([0.4, 0.6])[0];
        assert!(dot(f.net.normal([0.4, 0.6]).unwrap(), [p[0], p[1], 0.0]) > 0.0);
    }
}

#[test]
fn torus_piece_saddle_wavy_and_folded_sheets() {
    let mesh = sampled(&torus_piece, even(80, 60));
    let (f, exact) = fitted("torus piece", &mesh, &automatic(0.01), &off_torus);
    assert_eq!(f.stop, Stop::Tolerance);
    assert!(exact <= 0.012, "{exact}");

    let mesh = sampled(&saddle, even(50, 40));
    let (f, exact) = fitted("saddle", &mesh, &automatic(0.001), &off_saddle);
    assert_eq!((f.base, f.stop), (Base::Plane, Stop::Tolerance));
    assert!(exact <= 0.0012, "{exact}");

    let mesh = sampled(&wavy, even(100, 80));
    // Only where the sheet is: laid over its mean plane, the surface goes on
    // to the rectangle round its wavy sides.
    let on_sheet = |p: Point| {
        let inside = (0.0..=80.0).contains(&p[0]) && (0.0..=60.0).contains(&p[1]);
        if inside { off_wavy(p) } else { 0.0 }
    };
    let (f, exact) = fitted("wavy", &mesh, &automatic(0.005), &on_sheet);
    assert_eq!((f.base, f.stop), (Base::Plane, Stop::Tolerance));
    assert!(exact <= 0.006, "{exact}");
    // More than the twelve control points the small fit stops at.
    assert!(f.net.counts[0] > 12, "{:?}", f.net.counts);

    let mesh = sampled(&folded, even(140, 40));
    let (f, exact) = fitted("folded", &mesh, &automatic(0.01), &off_folded);
    assert_eq!((f.base, f.stop), (Base::Mesh, Stop::Tolerance));
    assert!(exact <= 0.012, "{exact}");
}

/// Noise of a known size: the fit stops at it, says how large it is, and
/// lies much nearer the shape than the noisy points do.
#[test]
fn noise_stops_the_refinement() {
    let noise = 0.05;
    for (name, place, off, cells) in [
        (
            "noisy wavy",
            &wavy as Place,
            &off_wavy as &dyn Fn(Point) -> f64,
            [100, 80],
        ),
        ("noisy folded", &folded, &off_folded, [140, 40]),
        ("noisy torus", &torus_piece, &off_torus, [80, 60]),
        (
            "noisy cylinder",
            &cylinder(1.5 * PI),
            &off_cylinder,
            [90, 40],
        ),
    ] {
        let mesh = sampled(
            place,
            Sampling {
                noise,
                ..even(cells[0], cells[1])
            },
        );
        let (f, exact) = fitted(name, &mesh, &automatic(0.01), off);
        let Stop::Noise(size) = f.stop else {
            panic!("{name}: {:?}", f.stop);
        };
        // Evenly spread noise has an RMS of its limit over the root of 3.
        let rms = noise / 3f64.sqrt();
        assert!((size / rms - 1.0).abs() < 0.12, "{name}: {size} for {rms}");
        // The largest at the sheet's rim, where points hold it from one
        // side only.
        assert!(exact < 1.2 * noise, "{name}: {exact}");
        let near = off_shape(&f.net, off).rms;
        assert!(near < 0.35 * rms, "{name}: {near}");
        assert!(f.beyond(0.01).unwrap().contains("the mesh's own noise"));
        // Within the noise nothing is refined.
        let (f, _) = fitted(name, &mesh, &automatic(0.08), off);
        assert_eq!(f.stop, Stop::Tolerance);
    }
}

#[test]
fn uneven_triangles_and_a_hole() {
    let rough = Sampling {
        uneven: 0.45,
        hole: Some(([0.55, 0.45], 0.12)),
        ..even(90, 70)
    };
    for (name, place, off, limit) in [
        (
            "uneven wavy",
            &wavy as Place,
            &off_wavy as &dyn Fn(Point) -> f64,
            0.35,
        ),
        ("uneven folded", &folded, &off_folded, 0.1),
        ("uneven cylinder", &cylinder(1.5 * PI), &off_cylinder, 0.05),
    ] {
        let mesh = sampled(place, rough);
        let (f, exact) = fitted(name, &mesh, &automatic(0.01), off);
        assert_eq!((f.holes, f.stop), (1, Stop::Tolerance), "{name}");
        // The hole is bridged smoothly, near the shape no point tells of.
        assert!(exact < limit, "{name}: {exact}");
        let options = Options {
            trim: true,
            ..automatic(0.01)
        };
        let (f, _) = fitted(name, &mesh, &options, off);
        let border = f.border.as_ref().unwrap().deviation;
        assert!(border < 0.02, "{name}: border {border}");
    }
    // Many control points where a coarse mesh has few points: still tame,
    // and smoother with more smoothing.
    let coarse = sampled(
        &wavy,
        Sampling {
            hole: Some(([0.5, 0.5], 0.2)),
            noise: 0.05,
            ..even(24, 18)
        },
    );
    let bending = |net: &Net| -> f64 {
        let at = |i: usize, j: usize| net.poles[i * net.counts[1] + j][2];
        (1..net.counts[0] - 1)
            .flat_map(|i| (0..net.counts[1]).map(move |j| (i, j)))
            .map(|(i, j)| (at(i - 1, j) - 2.0 * at(i, j) + at(i + 1, j)).powi(2))
            .sum()
    };
    let mut last = f64::INFINITY;
    for smoothing in [1.0, 100.0, 10000.0] {
        let options = Options {
            counts: Some([50, 40]),
            refine: false,
            smoothing,
            ..automatic(0.01)
        };
        let (f, exact) = fitted("coarse, 50 by 40", &coarse, &options, &off_wavy);
        assert_eq!((f.net.counts, f.stop), ([50, 40], Stop::Chosen));
        assert!(exact < 3.0, "{exact}");
        let now = bending(&f.net);
        assert!(now < last, "{now} after {last}");
        last = now;
    }
}

#[test]
fn chosen_counts_are_kept_and_may_be_refined() {
    let mesh = sampled(&wavy, even(100, 80));
    let mut last = f64::INFINITY;
    for counts in [[10, 8], [20, 16], [64, 64]] {
        let options = Options {
            counts: Some(counts),
            refine: false,
            ..automatic(0.001)
        };
        let (f, exact) = fitted("chosen", &mesh, &options, &off_wavy);
        assert_eq!((f.net.counts, f.stop), (counts, Stop::Chosen));
        assert!(exact < last);
        last = exact;
    }
    assert!(last < 0.001, "{last}");
    // Untrimmed, the face is bounded by the surface's own borders.
    let f = fit_freeform(&mesh, &automatic(0.01)).unwrap();
    let body = f.boundary().unwrap();
    assert_eq!((body.edges.len(), body.faces[0].loops.len()), (4, 1));
    for (vertex, uv) in body
        .vertices
        .iter()
        .zip([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    {
        assert!(norm(sub(*vertex, f.net.at(uv)[0])) < 1e-9);
    }
    let options = Options {
        counts: Some([10, 10]),
        ..automatic(0.005)
    };
    let (f, _) = fitted("from 10 by 10", &mesh, &options, &off_wavy);
    assert_eq!(f.stop, Stop::Tolerance);
    assert_eq!(f.net.counts[0], f.net.counts[1]);
}

/// Points along the border curves.
fn border_points(f: &Freeform) -> Vec<Point> {
    let body = f.boundary().unwrap();
    let mut out = Vec::new();
    for curve in &body.curves {
        let BoundaryCurve::BSpline { knots, poles, .. } = curve else {
            panic!("a border curve is a B-spline");
        };
        let mut full = vec![0.0; DEGREE];
        full.extend(knots);
        full.extend([1.0; DEGREE]);
        for i in 0..=200 {
            let (first, values) = net::basis(&full, poles.len(), f64::from(i) / 200.0);
            let mut p = [0.0; 3];
            for k in 0..4 {
                p = add_scaled(p, poles[first + k], values[0][k]);
            }
            out.push(p);
        }
    }
    out
}

/// A round blank of the wavy sheet, its border on a circle seen from above;
/// and a rectangular one, with its corners.
#[test]
fn trimmed_to_a_smooth_border() {
    let disc = |u: f64, v: f64| {
        let a = TAU * v;
        let r = 25.0 * (0.02 + 0.98 * u);
        let (x, y) = (40.0 + r * a.cos(), 30.0 + r * a.sin());
        wavy(x / 80.0, y / 60.0)
    };
    let mut mesh = sampled(&disc, even(30, 120));
    // Its middle closed.
    let sheet = map::Sheet::of(&mesh).unwrap();
    let inner = sheet.loops[1].clone();
    let centre = mesh.vertices.len() as u32;
    mesh.vertices.push(wavy(0.5, 0.5));
    for i in 0..inner.len() {
        let of = |k: usize| sheet.vertex[inner[k % inner.len()] as usize];
        mesh.triangles.push([of(i + 1), of(i), centre]);
    }
    let options = Options {
        trim: true,
        ..automatic(0.01)
    };
    let f = fit_freeform(&mesh, &options).unwrap();
    let border = f.border.as_ref().unwrap();
    println!(
        "disc: {:?} poles, mesh {:.5}, border {:.5}",
        f.net.counts, f.deviation.largest, border.deviation
    );
    assert_eq!((f.stop, f.holes), (Stop::Tolerance, 0));
    assert!(border.deviation <= 0.01, "{}", border.deviation);
    let mut worst: f64 = 0.0;
    for p in border_points(&f) {
        worst = worst.max(((p[0] - 40.0).hypot(p[1] - 30.0) - 25.0).abs());
        assert!(off_wavy(p) < 0.012, "{}", off_wavy(p));
    }
    println!("disc: border up to {worst:.5} from the circle");
    assert!(worst < 0.02, "{worst}");

    for (name, place) in [("sheet", &wavy as Place), ("folded sheet", &folded)] {
        let mesh = sampled(place, even(100, 60));
        let f = fit_freeform(&mesh, &options).unwrap();
        let body = f.boundary().unwrap();
        let deviation = f.border.as_ref().unwrap().deviation;
        println!("{name}: border {deviation:.5}");
        assert!(deviation <= 0.01, "{name}: {deviation}");
        assert_eq!(body.edges.len(), 4, "{name}");
        // The corners are the sheet's.
        for (u, v) in [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)] {
            let near = body
                .vertices
                .iter()
                .map(|p| norm(sub(*p, place(u, v))))
                .fold(f64::INFINITY, f64::min);
            assert!(near < 0.011, "{name}: {near}");
        }
    }
}

/// Regions cut out of a grid along its cells: a disc and an L with teeth
/// of a cell for a border, over the plane and folded. The border is smooth
/// all the same, runs within a cell of the teeth, and the teeth are told.
#[test]
fn a_jagged_border_is_smoothed_and_told() {
    let cut = |place: Place, inside: &dyn Fn(f64, f64) -> bool| -> TriangleMesh {
        let flat = sampled(&|u, v| [u, v, 0.0], even(100, 70));
        let bent = sampled(place, even(100, 70));
        assert_eq!(flat.triangles, bent.triangles);
        super::super::submesh(&bent, |t| {
            let c = flat.triangles[t].map(|v| flat.vertices[v as usize]);
            let m = super::super::centroid(&c);
            inside(m[0], m[1])
        })
    };
    let disc = |u: f64, v: f64| (u - 0.5).hypot((v - 0.5) * 0.75) < 0.33;
    let angle = |u: f64, v: f64| (0.1..0.45).contains(&u) || (u < 0.9 && (0.1..0.5).contains(&v));
    for (name, place, off, inside) in [
        (
            "disc",
            &wavy as Place,
            &off_wavy as &dyn Fn(Point) -> f64,
            &disc as &dyn Fn(f64, f64) -> bool,
        ),
        ("L", &wavy, &off_wavy, &angle),
        ("folded disc", &folded, &off_folded, &disc),
        ("folded L", &folded, &off_folded, &angle),
    ] {
        let mesh = cut(place, inside);
        let options = Options {
            trim: true,
            ..automatic(0.02)
        };
        let f = fit_freeform(&mesh, &options).unwrap_or_else(|e| panic!("{name}: {e}"));
        let border = f.border.as_ref().unwrap();
        let worst = border_points(&f).into_iter().map(off).fold(0.0, f64::max);
        println!(
            "jagged {name}: {:?} {:?} poles, mesh {:.5}, {:?}, border {:.4} from the teeth, \
             {worst:.5} off the shape, {} edges",
            f.base,
            f.net.counts,
            f.deviation.largest,
            f.stop,
            border.deviation,
            f.boundary().unwrap().edges.len(),
        );
        assert_eq!(f.stop, Stop::Tolerance, "{name}");
        assert!(border.deviation < 1.2, "{name}: {}", border.deviation);
        assert!(worst < 0.1, "{name}: {worst}");
        if border.deviation > 0.02 {
            assert!(border.beyond(0.02).unwrap().contains("too jagged"));
        }
    }
}

#[test]
fn regions_that_cannot_be_laid_flat_are_refused() {
    let refused = |mesh: &TriangleMesh, base: Base| {
        fit_freeform(
            mesh,
            &Options {
                base,
                ..automatic(0.01)
            },
        )
        .unwrap_err()
    };
    // Closed, a tube, a ring with a window, two pieces, nearly closed.
    let ball = noisy_sphere([0.0; 3], 10.0, 40, 20, 0.0);
    let e = refused(&ball, Base::Auto);
    assert!(e.contains("the region is closed"), "{e}");
    let tube = sampled(&cylinder(TAU), even(60, 30));
    let e = refused(&tube, Base::Auto);
    assert!(e.contains("open at two ends"), "{e}");
    let e = refused(&tube, Base::Cylinder);
    assert!(e.contains("all the way round the cylinder"), "{e}");
    let ring = super::super::synthetic::torus(20.0, 6.0, 40, 20);
    let window = super::super::submesh(&ring, |t| t > 8);
    let e = refused(&window, Base::Auto);
    assert!(e.contains("has a handle"), "{e}");
    let half = sampled(&cylinder(PI), even(30, 10));
    let mut away = half.clone();
    for p in &mut away.vertices {
        p[2] += 100.0;
    }
    let e = refused(&super::super::merged(&[half, away]), Base::Auto);
    assert!(e.contains("in 2 pieces"), "{e}");
    let nearly = super::super::submesh(&ball, |t| t > 2);
    let e = refused(&nearly, Base::Auto);
    println!("{e}");
    assert!(e.contains("closes in on itself"), "{e}");
    // A chosen base the region folds over.
    let sheet = sampled(&folded, even(100, 20));
    let e = refused(&sheet, Base::Plane);
    assert!(e.contains("folds over"), "{e}");
    let e = refused(&sheet, Base::Cylinder);
    assert!(e.contains("folds over"), "{e}");
}

/// 50 000 triangles: how long each way of laying flat takes.
#[test]
fn fifty_thousand_triangles() {
    let noise = Sampling {
        noise: 0.01,
        uneven: 0.3,
        ..even(200, 125)
    };
    let mesh = sampled(&wavy, noise);
    assert_eq!(mesh.triangles.len(), 50_000);
    let (_, exact) = fitted("50k wavy", &mesh, &automatic(0.02), &off_wavy);
    assert!(exact < 0.015, "{exact}");
    let mesh = sampled(&folded, noise);
    let (f, exact) = fitted("50k folded", &mesh, &automatic(0.02), &off_folded);
    assert_eq!(f.base, Base::Mesh);
    assert!(exact < 0.015, "{exact}");
}

/// Few triangles, long strips, sizes far from millimetres: a surface or a
/// refusal in words, always finite.
#[test]
fn small_thin_and_scaled_meshes() {
    for cells in [[1, 1], [1, 2], [2, 2], [3, 1], [40, 1], [200, 2]] {
        for scale in [1e-3, 1.0, 1e4] {
            for (counts, trim) in [(None, false), (None, true), (Some([64, 4]), false)] {
                let mut mesh = sampled(&cylinder(2.0), even(cells[0], cells[1]));
                for p in &mut mesh.vertices {
                    *p = p.map(|c| c * scale);
                }
                let options = Options {
                    counts,
                    refine: counts.is_none(),
                    trim,
                    ..automatic(1e-3 * scale)
                };
                match fit_freeform(&mesh, &options) {
                    Ok(f) => {
                        assert!(f.deviation.largest.is_finite());
                        f.boundary().unwrap();
                        println!(
                            "{cells:?} x {scale}: {:?} {:?} {:?} {:.2e} border {:?}",
                            f.base,
                            f.net.counts,
                            f.stop,
                            f.deviation.largest / scale,
                            f.border.map(|b| b.deviation / scale)
                        );
                    }
                    Err(e) => println!("{cells:?} x {scale}: {e}"),
                }
            }
        }
    }
}

/// A wavy sheet 40 by 30.
fn sheet(u: f64, v: f64) -> Point {
    [40.0 * u, 30.0 * v, 3.0 * (4.0 * u).sin() * (3.0 * v).cos()]
}

/// The surface's area, and the least cosine of its lean against z.
fn area_and_lean(net: &Net) -> (f64, f64) {
    let n = 200;
    let (mut area, mut lean) = (0.0, 1.0f64);
    for i in 0..n {
        for j in 0..n {
            let [_, du, dv] = net.at([i, j].map(|k| (f64::from(k) + 0.5) / f64::from(n)));
            let across = cross(du, dv);
            area += norm(across) / f64::from(n * n);
            lean = lean.min(across[2] / norm(across));
        }
    }
    (area, lean)
}

/// Few control points one way and many the other, more and less smoothed:
/// the surface keeps the sheet's area (1240 mm2 with what goes on past it)
/// and side; where it ripples that is told, and where it folds, refused.
#[test]
fn counts_far_apart_do_not_ripple_untold() {
    let mesh = sampled(&sheet, even(80, 60));
    let (mut calm, mut told, mut refused) = (0, 0, 0);
    for counts in [
        [4, 16],
        [4, 24],
        [4, 40],
        [4, 48],
        [4, 56],
        [4, 64],
        [5, 64],
        [64, 5],
        [32, 4],
        [12, 12],
    ] {
        for smoothing in [1.0, 16.0, 100.0, 1000.0, 1e5] {
            let name = format!("{counts:?}, smoothing {smoothing}");
            let options = Options {
                counts: Some(counts),
                refine: false,
                smoothing,
                ..automatic(0.02)
            };
            let f = match fit_freeform(&mesh, &options) {
                Ok(f) => f,
                Err(e) => {
                    assert!(e.contains("ripples") || e.contains("folds over"), "{e}");
                    assert!(counts[0] == 4 && counts[1] > 40, "{name}: {e}");
                    refused += 1;
                    continue;
                }
            };
            let (area, lean) = area_and_lean(&f.net);
            println!("{name}: {area:.1} mm2, lean {lean:.3}, {:?}", f.caution);
            assert!((1210.0..1275.0).contains(&area), "{name}: {area}");
            assert!(lean > 0.1, "{name}: {lean}");
            if f.caution.is_some() {
                told += 1;
            } else {
                calm += 1;
                assert!(lean > 0.35, "{name}: {lean}");
                assert!(area < 1250.0, "{name}: {area}");
            }
        }
    }
    println!("{calm} calm, {told} told, {refused} refused");
    assert!(calm >= 25 && refused > 0 && told > 0);
}

/// A tube slit along a helix: `turn` degrees round, the slit leaning by
/// `shift` degrees over its length.
fn slit_tube(turn: f64, shift: f64) -> impl Fn(f64, f64) -> Point {
    move |u, v| {
        let a = (turn * u + shift * v).to_radians();
        [20.0 * a.cos(), 20.0 * a.sin(), 60.0 * v]
    }
}

/// A ball's cap of `angle` degrees from its pole.
fn cap(angle: f64) -> TriangleMesh {
    let (rings, round) = (30usize, 60usize);
    let mut mesh = TriangleMesh::default();
    mesh.vertices.push([0.0, 0.0, 20.0]);
    for i in 1..=rings {
        for j in 0..round {
            let a = angle.to_radians() * i as f64 / rings as f64;
            let b = TAU * j as f64 / round as f64;
            mesh.vertices.push([
                20.0 * a.sin() * b.cos(),
                20.0 * a.sin() * b.sin(),
                20.0 * a.cos(),
            ]);
        }
    }
    let at = |i: usize, j: usize| (1 + (i - 1) * round + j % round) as u32;
    for j in 0..round {
        mesh.triangles.push([0, at(1, j), at(1, j + 1)]);
        for i in 1..rings {
            let (a, b, c, d) = (at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1));
            mesh.triangles.extend([[a, b, c], [a, c, d]]);
        }
    }
    mesh
}

/// Past the region the surface may meet itself: refused, saying what helps,
/// and that does help.
#[test]
fn a_surface_through_itself_is_refused() {
    let trimmed = |options: Options| Options {
        trim: true,
        ..options
    };
    let sound = |name: &str, mesh: &TriangleMesh, options: Options| {
        let f = fit_freeform(mesh, &options).unwrap_or_else(|e| panic!("{name}: {e}"));
        assert_eq!(f.caution, None, "{name}");
        println!("{name}: {:?} {:?}", f.base, f.net.counts);
    };
    for shift in [30.0, 60.0, 180.0] {
        let name = format!("tube slit at {shift}");
        let mesh = sampled(&slit_tube(350.0, shift), even(89, 60));
        let e = fit_freeform(&mesh, &automatic(0.02)).unwrap_err();
        assert!(e.contains("passes through itself where it goes on"), "{e}");
        assert!(e.contains("trim it"), "{e}");
        assert!(e.contains("over its own triangles"), "{e}");
        sound(&name, &mesh, trimmed(automatic(0.02)));
        sound(
            &name,
            &mesh,
            Options {
                base: Base::Mesh,
                ..automatic(0.02)
            },
        );
    }
    let open = sampled(&slit_tube(300.0, 30.0), even(89, 60));
    sound("open tube", &open, automatic(0.02));
    for angle in [120.0, 150.0] {
        sound(&format!("cap of {angle}"), &cap(angle), automatic(0.02));
    }
    let e = fit_freeform(&cap(160.0), &automatic(0.02)).unwrap_err();
    assert!(e.contains("trim it to the region's border"), "{e}");
    assert!(!e.contains("its own triangles"), "{e}");
    let f = fit_freeform(&cap(160.0), &trimmed(automatic(0.02))).unwrap();
    println!("cap of 160: {:?} {:?}", f.stop, f.caution);
}

/// Long strips keep their four corners however narrow they are.
#[test]
fn long_strips_keep_their_corners() {
    for (length, width) in [
        (120, 10),
        (160, 10),
        (200, 10),
        (500, 10),
        (300, 5),
        (200, 3),
    ] {
        for wave in [0.0, 2.0] {
            let strip = |u: f64, v: f64| {
                let x = f64::from(length) * u;
                [x, f64::from(width) * v, wave * (x / 15.0).sin()]
            };
            for finer in [1, 2] {
                let name = format!("strip {length} by {width}, wave {wave}, {finer}");
                let mesh = sampled(
                    &strip,
                    even((length * finer) as usize, (width * finer) as usize),
                );
                let options = Options {
                    trim: true,
                    ..automatic(0.02)
                };
                let f = fit_freeform(&mesh, &options).unwrap();
                let border = f.border.as_ref().unwrap();
                println!("{name}: border {:.5}", border.deviation);
                assert!(border.deviation <= 0.02, "{name}: {}", border.deviation);
                let body = f.boundary().unwrap();
                assert_eq!(body.edges.len(), 4, "{name}");
                for (u, v) in [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)] {
                    let near = body
                        .vertices
                        .iter()
                        .map(|p| norm(sub(*p, strip(u, v))))
                        .fold(f64::INFINITY, f64::min);
                    assert!(near < 0.02, "{name}: {near}");
                }
            }
        }
    }
}

/// Unrolled, a tube slit along a helix is a leaning strip: two of its corners
/// turn by 44 degrees or by 13 only.
#[test]
fn leaning_strips_keep_their_blunt_corners() {
    for (turn, shift) in [(350.0, 180.0), (350.0, 720.0)] {
        let mesh = sampled(&slit_tube(turn, shift), even(89, 60));
        let options = Options {
            trim: true,
            ..automatic(0.02)
        };
        let f = fit_freeform(&mesh, &options).unwrap();
        let deviation = f.border.as_ref().unwrap().deviation;
        println!("slit leaning by {shift}: border {deviation:.5}");
        assert!(deviation <= 0.02, "{shift}: {deviation}");
        assert_eq!(f.boundary().unwrap().edges.len(), 4, "{shift}");
    }
}

/// A border's miss is put down to teeth only where it has them.
#[test]
fn only_a_jagged_border_is_called_so() {
    for angle in [60.0, 90.0, 120.0] {
        let options = Options {
            trim: true,
            ..automatic(0.02)
        };
        let f = fit_freeform(&cap(angle), &options).unwrap();
        let border = f.border.as_ref().unwrap();
        println!("cap of {angle}: border {:.5}", border.deviation);
        assert!(border.deviation < 0.0205, "{}", border.deviation);
        assert!(border.beyond(0.02).is_none_or(|w| !w.contains("jagged")));
    }
    // Too few control points: the surface is what misses.
    let options = Options {
        counts: Some([4, 4]),
        refine: false,
        trim: true,
        ..automatic(0.02)
    };
    let f = fit_freeform(&sampled(&sheet, even(80, 60)), &options).unwrap();
    let words = f.border.as_ref().unwrap().beyond(0.02).unwrap();
    assert!(words.contains("the surface's own distance"), "{words}");
}

/// Single vertices moved far out of a sheet: the surface is fitted without
/// them, as near the sheet as without them, and they are told.
#[test]
fn stray_points_are_left_out_and_told() {
    let off = |p: Point| {
        let [x, y, z] = p;
        let inside = (0.0..=40.0).contains(&x) && (0.0..=30.0).contains(&y);
        let to = z - 3.0 * (x / 10.0).sin() * (y / 10.0).cos();
        if inside { to.abs() } else { 0.0 }
    };
    let clean = sampled(&sheet, even(80, 60));
    // Inside, on a side, at a corner; one, or several apart.
    for (name, at) in [
        ("inside", vec![[20.0, 15.0]]),
        ("side", vec![[20.0, 0.0]]),
        ("corner", vec![[0.0, 0.0]]),
        ("other corner", vec![[40.0, 0.0]]),
        ("two near each other", vec![[20.0, 15.0], [20.5, 15.5]]),
        (
            "twenty",
            (0..20)
                .map(|k| [f64::from(k % 5) * 8.0 + 4.0, f64::from(k / 5) * 8.0 + 2.0])
                .collect(),
        ),
    ] {
        for height in [1.0, 5.0, 20.0] {
            for trim in [false, true] {
                let mut mesh = clean.clone();
                for place in &at {
                    let v = mesh
                        .vertices
                        .iter()
                        .position(|p| (p[0] - place[0]).hypot(p[1] - place[1]) < 1e-9)
                        .unwrap();
                    mesh.vertices[v][2] += height;
                }
                let name = format!("{name}, {height} high, trim {trim}");
                let options = Options {
                    trim,
                    ..automatic(0.02)
                };
                let (f, exact) = fitted(&name, &mesh, &options, &off);
                assert_eq!(f.strays.vertices.len(), at.len(), "{name}");
                assert!((0.8 * height..=1.01 * height).contains(&f.strays.farthest));
                assert_eq!((f.base, f.stop), (Base::Plane, Stop::Tolerance), "{name}");
                assert!(exact < 0.04, "{name}: {exact}");
                if let Some(border) = &f.border {
                    assert!(border.deviation <= 0.02, "{name}: {}", border.deviation);
                }
                let words = f.strays.describe().unwrap();
                assert!(words.contains("out of the mesh round"), "{words}");
            }
        }
    }
    assert_eq!(
        fit_freeform(&clean, &automatic(0.02)).unwrap().strays,
        Strays::default()
    );
}

/// Noise with long tails is noise: none of its points is a stray one, but a
/// stray one among it still is.
#[test]
fn noise_is_not_taken_for_stray_points() {
    for size in [0.01, 0.03, 0.2] {
        for run in 0..5u64 {
            let mut mesh = sampled(&sheet, even(80, 60));
            for (v, p) in mesh.vertices.iter_mut().enumerate() {
                let seed = 1000 + 2 * (v as u64 + 10_000 * run);
                let far = (-2.0 * chance(seed).max(1e-12).ln()).sqrt();
                p[2] += size * far * (TAU * chance(seed + 1)).cos();
            }
            for tolerance in [0.001, 0.02] {
                let f = fit_freeform(&mesh, &automatic(tolerance)).unwrap();
                assert_eq!(f.strays, Strays::default(), "{size}, {run}, {tolerance}");
            }
            mesh.vertices[2470][2] += 20.0 * size;
            let f = fit_freeform(&mesh, &automatic(0.02)).unwrap();
            assert_eq!(f.strays.vertices.len(), 1, "{size}, {run}");
        }
    }
}

/// Over a cylinder or a cone whose axis runs askew to the region the surface
/// ends at the smallest rectangle round it, not at one along the axis.
#[test]
fn a_chosen_base_does_not_double_the_sheet() {
    let mesh = sampled(&sheet, even(80, 60));
    for base in [Base::Cylinder, Base::Cone] {
        let options = Options {
            base,
            ..automatic(0.02)
        };
        let f = fit_freeform(&mesh, &options).unwrap();
        let area = area_and_lean(&f.net).0;
        println!("{base:?}: {area:.1} mm2");
        assert_eq!((f.base, f.stop), (base, Stop::Tolerance));
        assert!(area < 1.15 * 1240.0, "{base:?}: {area}");
    }
}

/// A flat region of the outline, `sides` points to each of its sides in
/// turn: triangles from its middle.
fn fan(outline: &[[f64; 2]], sides: &[usize]) -> TriangleMesh {
    let mut mesh = TriangleMesh::default();
    let n = outline.len();
    for (i, a) in outline.iter().enumerate() {
        let (b, count) = (outline[(i + 1) % n], sides[i % sides.len()]);
        for k in 0..count {
            let f = k as f64 / count as f64;
            mesh.vertices
                .push([a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), 0.0]);
        }
    }
    let count = mesh.vertices.len() as u32;
    let sum = outline
        .iter()
        .fold([0.0; 2], |s, p| [s[0] + p[0], s[1] + p[1]]);
    mesh.vertices
        .push([sum[0] / n as f64, sum[1] / n as f64, 0.0]);
    for i in 0..count {
        mesh.triangles.push([count, i, (i + 1) % count]);
    }
    mesh
}

/// How far the trimmed face's edges lie from the region's outer border.
fn off_border(f: &Freeform, mesh: &TriangleMesh) -> f64 {
    let sheet = map::Sheet::of(mesh).unwrap();
    let points = sheet.points(mesh);
    let lp = &sheet.loops[0];
    let near = |p: Point| {
        (0..lp.len())
            .map(|i| {
                let (a, b) = (
                    points[lp[i] as usize],
                    points[lp[(i + 1) % lp.len()] as usize],
                );
                let (d, r) = (sub(b, a), sub(p, a));
                let s = (dot(d, r) / dot(d, d)).clamp(0.0, 1.0);
                norm(add_scaled(r, d, -s))
            })
            .fold(f64::INFINITY, f64::min)
    };
    border_points(f).into_iter().map(near).fold(0.0, f64::max)
}

/// Between the few points of a long side the trimmed border keeps to the
/// side, and where it does not, the distance told is the true one.
#[test]
fn a_border_of_few_points_is_followed_between_them() {
    let options = Options {
        trim: true,
        ..automatic(0.02)
    };
    let leaning = [[0.0, 0.0], [60.0, 0.0], [120.0, 60.0], [60.0, 60.0]];
    let chamfered = |c: f64| {
        [
            [c, 0.0],
            [80.0 - c, 0.0],
            [80.0, c],
            [80.0, 50.0 - c],
            [80.0 - c, 50.0],
            [c, 50.0],
            [0.0, 50.0 - c],
            [0.0, c],
        ]
    };
    let round = |n: usize| -> Vec<[f64; 2]> {
        (0..n)
            .map(|k| TAU * k as f64 / n as f64)
            .map(|a| [30.0 * a.cos(), 30.0 * a.sin()])
            .collect()
    };
    let grid = |sides: usize, shear: f64| {
        let place = move |u: f64, v: f64| [60.0 * u + shear * 60.0 * v, 60.0 * v, 0.0];
        sampled(&place, even(60, sides))
    };
    let mut cases: Vec<(String, TriangleMesh, Option<usize>)> = Vec::new();
    for sides in [&[1][..], &[2], &[4], &[30, 2], &[30, 1], &[60, 3]] {
        cases.push((format!("leaning {sides:?}"), fan(&leaning, sides), Some(4)));
    }
    for (cells, shear) in [(1, 3.0), (1, 1.0), (2, 3.0), (3, 3.0), (6, 3.0)] {
        let name = format!("grid 60 by {cells}, shear {shear}");
        cases.push((name, grid(cells, shear), Some(4)));
    }
    for (c, sides) in [(2.0, &[1][..]), (2.0, &[4]), (5.0, &[1]), (15.0, &[60, 3])] {
        let name = format!("chamfered {c} {sides:?}");
        cases.push((name, fan(&chamfered(c), sides), Some(8)));
    }
    // Round ones may keep to their sides or not.
    for n in [8, 12, 16, 24, 36, 48, 72, 100] {
        cases.push((format!("round {n}"), fan(&round(n), &[1]), None));
    }
    for (name, mesh, edges) in cases {
        let f = fit_freeform(&mesh, &options).unwrap_or_else(|e| panic!("{name}: {e}"));
        let border = f.border.as_ref().unwrap();
        let (told, off) = (border.farthest, off_border(&f, &mesh));
        let count = f.boundary().unwrap().edges.len();
        println!("{name}: {count} edges, told {told:.5}, true {off:.5}");
        assert!(off <= told + 1e-3, "{name}: {off} told as {told}");
        if let Some(edges) = edges {
            assert!(told <= 0.02, "{name}: {told}");
            assert_eq!(count, edges, "{name}");
        }
    }
}
