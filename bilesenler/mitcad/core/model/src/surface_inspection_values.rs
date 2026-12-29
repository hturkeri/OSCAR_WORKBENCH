// SPDX-License-Identifier: MIT
//! What Highlight Lines, Section Curvature and Surface Deviation show,
//! worked out of what the kernel measures
//! ([`crate::surface_inspection`]): the lights' row and the cutting planes
//! over the bodies, the bands of the lights on the faces' triangles, the
//! comb's teeth along a cut curve and the areas of a deviation's bands.
//!
//! - **Bands of a row of lights** ([`light_bands`]): with a light line `Q +
//!   s B` and a point `A` of unit normal `N`, the line along the normal
//!   passes the light at `|(A - Q) · m| / |m|`, `m = B × N`. The band of
//!   width `w` is where `|(A - Q) · m| <= w / 2 |m|`; both sides are taken
//!   as linear over a triangle and the triangle is cut along the band's
//!   borders. Bands of several lights that overlap (a face seen steeply)
//!   are one. A face whose normals run along the lights is not lit.
//! - **Deviation bands** ([`deviation_bands`]): the deviation is linear
//!   over a triangle, which is cut at the thresholds; triangles with a
//!   corner past an open border are left out.

use crate::datum::Vec3;
use crate::surface_analysis::ZebraStripes;
use crate::surface_inspection::{CutCurve, LightRow, SurfaceDeviation};
use crate::surface_quality::SurfaceSamples;
use crate::transform::Transform;
use mitcad_vec3::{add_scaled, combine, cross, distance, dot, norm, sub, unit};

/// The rigid placement that undoes `placement` (a rigid one).
pub fn undone(placement: &Transform) -> Transform {
    let m = &placement.linear;
    let linear: [[f64; 3]; 3] = std::array::from_fn(|i| std::array::from_fn(|j| m[j][i]));
    let turned = Transform {
        linear,
        translation: [0.0; 3],
    };
    Transform {
        linear,
        translation: turned.apply_vector(placement.translation).map(|v| 0.0 - v),
    }
}

/// The unit vectors along and across the lights: square to `direction`,
/// turned about it by `angle` (degrees).
pub fn light_axes(direction: Vec3, angle: f64) -> (Vec3, Vec3) {
    // Along X for lights above (+Z), as the X axis is square to it.
    let first = if direction[0].abs() < 0.9 {
        unit(add_scaled([1.0, 0.0, 0.0], direction, -direction[0]))
    } else {
        unit(add_scaled([0.0, 1.0, 0.0], direction, -direction[1]))
    }
    .unwrap_or([1.0, 0.0, 0.0]);
    let second = cross(direction, first);
    let (sin, cos) = angle.to_radians().sin_cos();
    (
        combine(first, cos, second, sin),
        combine(second, cos, first, -sin),
    )
}

/// The row where a placement puts it.
pub fn placed_row(row: &LightRow, placement: &Transform) -> LightRow {
    LightRow {
        center: placement.apply_point(row.center),
        along: placement.apply_vector(row.along),
        across: placement.apply_vector(row.across),
        ..*row
    }
}

/// How far the points reach along a direction: the smallest and largest
/// place; None without points.
pub fn reach(points: &[Vec3], direction: Vec3) -> Option<(f64, f64)> {
    points.iter().fold(None, |found, p| {
        let at = dot(*p, direction);
        Some(found.map_or((at, at), |(a, b): (f64, f64)| (a.min(at), b.max(at))))
    })
}

/// A triangle's or a piece's corner: its point and the two linear
/// functions of the bands: `(A - Q0) · m` for the first light, its change
/// from a light to the next, and `|m|`.
#[derive(Clone, Copy)]
struct Corner {
    at: Vec3,
    first: f64,
    step: f64,
    length: f64,
}

/// The part of a convex polygon where `side` is not negative.
fn part(polygon: &[Corner], side: impl Fn(&Corner) -> f64) -> Vec<Corner> {
    let mut out = Vec::with_capacity(polygon.len() + 1);
    for (i, a) in polygon.iter().enumerate() {
        let b = &polygon[(i + 1) % polygon.len()];
        let (sa, sb) = (side(a), side(b));
        if sa >= 0.0 {
            out.push(*a);
        }
        if (sa >= 0.0) != (sb >= 0.0) {
            let t = sa / (sa - sb);
            let mix = |x: f64, y: f64| x + t * (y - x);
            out.push(Corner {
                at: std::array::from_fn(|k| mix(a.at[k], b.at[k])),
                first: mix(a.first, b.first),
                step: mix(a.step, b.step),
                length: mix(a.length, b.length),
            });
        }
    }
    out
}

fn area_of([a, b, c]: &[Vec3; 3]) -> f64 {
    0.5 * norm(cross(sub(*b, *a), sub(*c, *a)))
}

/// The bands of the lights on the samples, `width` mm wide: the triangles'
/// pieces in a band as the dark ones, the rest as the light ones (see the
/// module).
pub fn light_bands(samples: &SurfaceSamples, row: &LightRow, width: f64) -> ZebraStripes {
    let half = 0.5 * width;
    let start = -0.5 * f64::from(row.count.saturating_sub(1)) * row.spacing;
    let first = add_scaled(row.center, row.across, start);
    let mut out = ZebraStripes::default();
    let mut keep = |polygon: &[Corner], dark: bool| {
        for i in 1..polygon.len().saturating_sub(1) {
            let triangle = [polygon[0].at, polygon[i].at, polygon[i + 1].at];
            let area = area_of(&triangle);
            if area <= 0.0 {
                continue;
            }
            let [a, b, c] = triangle;
            let flat = [a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]];
            if dark {
                out.dark.push(flat);
                out.dark_area += area;
            } else {
                out.light.push(flat);
                out.light_area += area;
            }
        }
    };
    for triangle in &samples.triangles {
        let corners: Option<Vec<Corner>> = triangle
            .iter()
            .map(|&i| {
                let at = *samples.vertices.get(i as usize)?;
                let m = cross(row.along, *samples.normals.get(i as usize)?);
                Some(Corner {
                    at,
                    first: dot(sub(at, first), m),
                    step: row.spacing * dot(row.across, m),
                    length: norm(m),
                })
            })
            .collect();
        let Some(corners) = corners else { continue };
        if corners.iter().all(|c| c.length < 1e-9) {
            keep(&corners, false);
            continue;
        }
        // The pieces no light so far has lit.
        let mut rest = vec![corners];
        for light in 0..row.count {
            let i = f64::from(light);
            let over = move |c: &Corner| c.first - i * c.step - half * c.length;
            let under = move |c: &Corner| i * c.step - c.first - half * c.length;
            let mut next = Vec::with_capacity(rest.len());
            for polygon in rest {
                if polygon.iter().all(|c| over(c) >= 0.0) || polygon.iter().all(|c| under(c) >= 0.0)
                {
                    next.push(polygon);
                    continue;
                }
                let above = part(&polygon, over);
                let below = part(&polygon, under);
                let lit = part(&part(&polygon, |c| -over(c)), |c| -under(c));
                keep(&lit, true);
                next.extend([above, below].into_iter().filter(|p| p.len() > 2));
            }
            rest = next;
        }
        for polygon in &rest {
            keep(polygon, false);
        }
    }
    out
}

/// A tooth of a cut curve's comb: where it stands, the unit normal in the
/// plane out of the material, and the curvature there (1/mm, signed).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CutTooth {
    pub at: Vec3,
    pub normal: Vec3,
    pub curvature: f64,
}

/// `count` teeth equally far apart along the curve (a closed one's last is
/// before its first), between the curve's points by the distance along the
/// chords. None where the curve has no curvature.
pub fn cut_teeth(curve: &CutCurve, count: usize) -> Vec<CutTooth> {
    let n = curve.points.len();
    if n < 2 || curve.normals.len() != n || curve.curvatures.len() != n || count == 0 {
        return Vec::new();
    }
    let mut along = Vec::with_capacity(n);
    let mut length = 0.0;
    along.push(0.0);
    for pair in curve.points.windows(2) {
        length += distance(pair[0], pair[1]);
        along.push(length);
    }
    if length <= 0.0 {
        return Vec::new();
    }
    let parts = if curve.closed {
        count
    } else {
        count.saturating_sub(1).max(1)
    };
    (0..count)
        .filter_map(|i| {
            let at = length * i as f64 / parts as f64;
            let k = along.partition_point(|&a| a <= at).clamp(1, n - 1);
            let span = along[k] - along[k - 1];
            let t = if span > 0.0 {
                ((at - along[k - 1]) / span).clamp(0.0, 1.0)
            } else {
                0.0
            };
            let mix = |a: Vec3, b: Vec3| combine(a, 1.0 - t, b, t);
            let curvature = curve.curvatures[k - 1] * (1.0 - t) + curve.curvatures[k] * t;
            curvature.is_finite().then(|| CutTooth {
                at: mix(curve.points[k - 1], curve.points[k]),
                normal: unit(mix(curve.normals[k - 1], curve.normals[k]))
                    .unwrap_or(curve.normals[k]),
                curvature: curvature + 0.0,
            })
        })
        .collect()
}

/// The area with a deviation from `from` to `to` (mm; None: without end).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DeviationBand {
    pub from: Option<f64>,
    pub to: Option<f64>,
    pub area: f64,
}

/// A deviation within this of a threshold (mm) lies at it.
const AT_THRESHOLD: f64 = 1e-9;

/// The areas of the bands the thresholds part the deviation into, either
/// way: from below the largest to above it. A deviation at a threshold
/// belongs to the band on the side of zero, above and below alike.
pub fn deviation_bands(found: &SurfaceDeviation, thresholds: &[f64]) -> Vec<DeviationBand> {
    let mut borders: Vec<f64> = thresholds.iter().rev().map(|t| -t).collect();
    borders.extend(thresholds);
    let mut bands: Vec<DeviationBand> = (0..=borders.len())
        .map(|i| DeviationBand {
            from: (i > 0).then(|| borders[i - 1]),
            to: borders.get(i).copied(),
            area: 0.0,
        })
        .collect();
    for triangle in &found.triangles {
        let corners: Option<Vec<(Vec3, f64)>> = triangle
            .iter()
            .map(|&i| {
                let i = i as usize;
                Some((*found.points.get(i)?, (*found.values.get(i)?)?))
            })
            .collect();
        let Some(corners) = corners else { continue };
        let area = area_of(&[corners[0].0, corners[1].0, corners[2].0]);
        let mut values = [corners[0].1, corners[1].1, corners[2].1];
        values.sort_by(f64::total_cmp);
        // The share of a triangle's area under a value, linear in it.
        let under = |v: f64| -> f64 {
            let [a, b, c] = values;
            if v < a {
                0.0
            } else if v >= c {
                1.0
            } else if v < b {
                (v - a) * (v - a) / ((b - a) * (c - a))
            } else {
                1.0 - (c - v) * (c - v) / ((c - b) * (c - a))
            }
        };
        let mut before = 0.0;
        for band in &mut bands {
            let upto = band.to.map_or(1.0, |v| {
                // Level at a threshold: whole on the side of zero.
                if values.iter().all(|x| (x - v).abs() <= AT_THRESHOLD) {
                    return if v > 0.0 { 1.0 } else { 0.0 };
                }
                under(v)
            });
            band.area += area * (upto - before);
            before = upto;
        }
    }
    bands
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::f64::consts::PI;

    const CLOSE: f64 = 1e-9;

    fn square(side: f64, parts: u32) -> SurfaceSamples {
        let mut out = SurfaceSamples::default();
        for i in 0..=parts {
            for j in 0..=parts {
                let at = |k: u32| side * (f64::from(k) / f64::from(parts) - 0.5);
                out.vertices.push([at(i), at(j), 0.0]);
                out.normals.push([0.0, 0.0, 1.0]);
            }
        }
        let n = parts + 1;
        for i in 0..parts {
            for j in 0..parts {
                let a = i * n + j;
                out.triangles.push([a, a + n, a + n + 1]);
                out.triangles.push([a, a + n + 1, a + 1]);
            }
        }
        out
    }

    fn row(count: u32, spacing: f64) -> LightRow {
        let (along, across) = light_axes([0.0, 0.0, 1.0], 0.0);
        LightRow {
            center: [0.0, 0.0, 50.0],
            along,
            across,
            count,
            spacing,
        }
    }

    #[test]
    fn a_flat_square_is_lit_in_straight_bands_under_the_lights() {
        for parts in [1, 7] {
            let bands = light_bands(&square(40.0, parts), &row(4, 10.0), 3.0);
            // Lights at y -15, -5, 5, 15, each 3 wide and 40 long.
            assert!(
                (bands.dark_area - 480.0).abs() < CLOSE,
                "{}",
                bands.dark_area
            );
            assert!((bands.light_area - 1120.0).abs() < CLOSE);
        }
        // One light in the middle, and none over a square beside the row.
        let one = light_bands(&square(40.0, 3), &row(1, 10.0), 2.0);
        assert!((one.dark_area - 80.0).abs() < CLOSE);
    }

    #[test]
    fn a_wall_square_to_the_lights_is_not_lit() {
        let mut wall = square(10.0, 1);
        wall.normals.fill([1.0, 0.0, 0.0]);
        let bands = light_bands(&wall, &row(3, 5.0), 2.0);
        assert_eq!(bands.dark_area, 0.0);
        assert!((bands.light_area - 100.0).abs() < CLOSE);
    }

    #[test]
    fn a_cylinder_is_lit_where_its_normal_lines_pass_a_light() {
        // Radius 10 about X, lights along X at height 50: a normal at the
        // angle a passes the light at y0 at |50 sin a - y0 cos a|; the
        // middle light's band of 4 is |sin a| <= 2 / 50 both above and
        // below.
        let mut tube = SurfaceSamples::default();
        let parts = 3600;
        for i in 0..parts {
            let a = 2.0 * PI * f64::from(i) / f64::from(parts);
            for x in [0.0, 10.0] {
                tube.vertices.push([x, 10.0 * a.sin(), 10.0 * a.cos()]);
                tube.normals.push([0.0, a.sin(), a.cos()]);
            }
            let (p, q) = (2 * i, 2 * ((i + 1) % parts));
            tube.triangles.push([p, p + 1, q + 1]);
            tube.triangles.push([p, q + 1, q]);
        }
        let bands = light_bands(&tube, &row(1, 10.0), 4.0);
        let exact = 4.0 * (2.0f64 / 50.0).asin() * 10.0 * 10.0;
        assert!(
            (bands.dark_area - exact).abs() < 2e-3,
            "{} {exact}",
            bands.dark_area
        );
    }

    #[test]
    fn deviation_bands_are_the_exact_areas_of_a_slope() {
        // z from -2 to 2 across a 40 x 40 square: 1 mm is 400 mm² of it.
        let samples = square(40.0, 4);
        let found = SurfaceDeviation {
            values: samples.vertices.iter().map(|p| Some(p[0] / 10.0)).collect(),
            points: samples.vertices,
            triangles: samples.triangles,
            ..Default::default()
        };
        let bands = deviation_bands(&found, &[0.3, 1.1]);
        let areas: Vec<f64> = bands.iter().map(|b| b.area).collect();
        for (area, exact) in areas.iter().zip([360.0, 320.0, 240.0, 320.0, 360.0]) {
            assert!((area - exact).abs() < CLOSE, "{areas:?}");
        }
        assert_eq!((bands[0].from, bands[0].to), (None, Some(-1.1)));
        assert_eq!((bands[2].from, bands[2].to), (Some(-0.3), Some(0.3)));
        // Level: whole in one band.
        let level = SurfaceDeviation {
            values: vec![Some(0.5); found.points.len()],
            ..found.clone()
        };
        let bands = deviation_bands(&level, &[0.3, 1.1]);
        assert!((bands[3].area - 1600.0).abs() < CLOSE, "{bands:?}");
        // Exactly at a threshold, above or below (rounding too): in the
        // band on the side of zero.
        for (value, band) in [
            (0.3, 2),
            (-0.3, 2),
            (1.1, 3),
            (-1.1, 1),
            (-0.300_000_000_000_01, 2),
        ] {
            let at = SurfaceDeviation {
                values: vec![Some(value); found.points.len()],
                ..found.clone()
            };
            let bands = deviation_bands(&at, &[0.3, 1.1]);
            assert!(
                (bands[band].area - 1600.0).abs() < CLOSE,
                "{value}: {bands:?}"
            );
        }
        // Triangles with a corner past an open border are left out.
        let mut past = found;
        past.values[0] = None;
        let sum: f64 = deviation_bands(&past, &[1.0]).iter().map(|b| b.area).sum();
        assert!((sum - 1500.0).abs() < CLOSE, "{sum}");
    }

    #[test]
    fn teeth_stand_equally_far_apart() {
        let curve = CutCurve {
            points: vec![[0.0; 3], [1.0, 0.0, 0.0], [10.0, 0.0, 0.0]],
            normals: vec![[0.0, 1.0, 0.0]; 3],
            curvatures: vec![0.0, 0.1, 1.0],
            ..Default::default()
        };
        let teeth = cut_teeth(&curve, 6);
        assert_eq!(teeth.len(), 6);
        for (i, tooth) in teeth.iter().enumerate() {
            assert!((tooth.at[0] - 2.0 * i as f64).abs() < CLOSE);
            assert!((tooth.curvature - 0.2 * i as f64).abs() < CLOSE);
        }
        let closed = CutCurve {
            closed: true,
            ..curve
        };
        assert!((cut_teeth(&closed, 5)[4].at[0] - 8.0).abs() < CLOSE);
    }

    #[test]
    fn a_placement_and_its_undoing_leave_a_point_where_it_is() {
        let t = Transform::rotation([3.0, 1.0, 2.0], [0.0, 0.6, 0.8], 0.7).unwrap();
        let p = [4.0, -2.0, 9.0];
        assert!(distance(undone(&t).apply_point(t.apply_point(p)), p) < 1e-12);
    }

    #[test]
    fn light_axes_are_square_and_turn_with_the_angle() {
        let (along, across) = light_axes([0.0, 0.0, 1.0], 90.0);
        assert!(distance(along, [0.0, 1.0, 0.0]) < 1e-12);
        assert!(distance(across, [-1.0, 0.0, 0.0]) < 1e-12);
        let direction = unit([1.0, 2.0, -0.5]).unwrap();
        let (along, across) = light_axes(direction, 33.0);
        for (a, b) in [(along, across), (along, direction), (across, direction)] {
            assert!(dot(a, b).abs() < 1e-12);
        }
    }
}
