// SPDX-License-Identifier: MIT
//! Names of bodies and rows.

use crate::geom::Axis;
use crate::lab::BodyInfo;
use crate::plan::{Base, Plan, Row};

/// Letters, digits and underscores of a name from the file; none for what
/// systems call bodies on their own.
pub fn given_name(name: &str) -> Option<String> {
    let mut out = String::new();
    for c in name.trim().chars() {
        let c = match c {
            'ı' => 'i',
            'İ' => 'I',
            'ş' => 's',
            'Ş' => 'S',
            'ğ' => 'g',
            'Ğ' => 'G',
            'ü' => 'u',
            'Ü' => 'U',
            'ö' => 'o',
            'Ö' => 'O',
            'ç' => 'c',
            'Ç' => 'C',
            c if c.is_ascii_alphanumeric() => c,
            _ => '_',
        };
        if !(c == '_' && out.ends_with('_')) {
            out.push(c);
        }
    }
    let out = out.trim_matches('_').to_owned();
    let stem = out
        .trim_end_matches(|c: char| c.is_ascii_digit() || c == '_')
        .to_ascii_lowercase();
    let own = [
        "",
        "body",
        "solid",
        "part",
        "product",
        "open_cascade_step_translator",
        "manifold_solid_brep",
        "shape",
        "none",
        "compound",
        "import",
        "unnamed",
        "revolve",
        "extrude",
        "combine",
        "brep",
        "component",
        "volume",
        "noname",
    ];
    if own.contains(&stem.as_str()) || stem.starts_with("open_cascade") {
        return None;
    }
    Some(if out.starts_with(|c: char| c.is_ascii_digit()) {
        format!("B{out}")
    } else {
        out
    })
}

/// A body's name: its own in the file; else, for the one body of a file,
/// the file's (`file`); else after its form.
pub fn body_label(
    info: &BodyInfo,
    plan: &Plan,
    engine: Option<&Axis>,
    taken: &[String],
    file: Option<&str>,
) -> String {
    let label = given_name(&info.name)
        .or_else(|| file.map(str::to_owned))
        .unwrap_or_else(|| guess(plan, engine).to_owned());
    let mut l = label.clone();
    let mut k = 2;
    while taken.contains(&l) {
        l = format!("{label}{k}");
        k += 1;
    }
    l
}

/// The stem rows of this kind are numbered by: `Hole`, `Vane`.
fn kind(r: &Row) -> &'static str {
    r.tool.kind().stems(r.adds).1
}

/// Whether a line from `a` to `b` of the meridian plane starts and ends
/// in the material of a turned outline and leaves it between: what runs
/// along it joins two regions of the outline across a gap.
pub fn bridges(profile: &crate::plan::Profile, a: [f64; 2], b: [f64; 2]) -> bool {
    use crate::plan::motif::in_material;
    let at = |t: f64| [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    if in_material(profile, a) != Some(true) || in_material(profile, b) != Some(true) {
        return false;
    }
    (1..40).any(|k| in_material(profile, at(f64::from(k) / 40.0)) == Some(false))
}

/// Whether a row is a jet: the body is a flow volume and the row a hole
/// of the wall the flow goes through. Measured, not seen: a round pin
/// (material that adds) on a turned base whose two ends both lie in the
/// base's material with none of it between. A pin on a solid part ends
/// free; this one joins two turned regions (the gas path and the plenum
/// round it) through the gap the wall leaves. Wrong for a solid part
/// whose round spokes join two rings of one turned outline: they are
/// named jets too.
pub fn jet(plan: &Plan, r: &Row) -> bool {
    let (crate::tools::Tool::Hole(h), true, Base::Turned { profile, .. }) =
        (&r.tool, r.adds, &plan.base)
    else {
        return false;
    };
    // The line's ends as (position, radius): beside the plane through
    // the axis by its offset.
    let end = |t: f64| {
        let p = h.at(t);
        [p[0], p[1].hypot(h.offset)]
    };
    bridges(profile, end(h.from), end(h.to))
}

/// What a row is called in the report and the stem of its name: the
/// tool's own, but for a jet of a flow volume.
pub fn stems(plan: &Plan, r: &Row) -> (&'static str, &'static str) {
    if jet(plan, r) {
        ("jet (a hole of the wall, as fluid)", "Jet")
    } else {
        r.tool.kind().stems(r.adds)
    }
}

/// What a combustor part of this form is.
pub fn guess(plan: &Plan, engine: Option<&Axis>) -> &'static str {
    let vanes = plan
        .rows
        .iter()
        .any(|r| kind(r) == "Vane" && r.places.count() > 2);
    let holes = plan.rows.iter().filter(|r| kind(r) == "Hole").count();
    let (frame, profile) = match &plan.base {
        Base::Turned { frame, profile, .. } => (frame, profile),
        // No turned body: a plate where it is thin, else a bracket.
        Base::Extruded {
            profile, from, to, ..
        } => {
            let reach = profile
                .curves
                .iter()
                .flat_map(|c| [c.a, c.b])
                .fold(0.0, |m: f64, p| m.max(p[0].abs()).max(p[1].abs()));
            return if to - from < 0.2 * reach {
                "Plate"
            } else {
                "Bracket"
            };
        }
    };
    let on_engine = engine.is_some_and(|e| frame.axis.same_line(e.origin, e.dir));
    let range = |k: usize| {
        profile
            .curves
            .iter()
            .flat_map(|c| [c.a[k], c.b[k]])
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), v| {
                (l.min(v), h.max(v))
            })
    };
    let ((s0, s1), (r0, r1)) = (range(0), range(1));
    let flat = s1 - s0 < 0.35 * (r1 - r0);
    match (on_engine, vanes, holes) {
        (_, true, 0) if on_engine && r0 > 0.4 * r1 => "Diffuser",
        (_, true, _) => "Swirler",
        (true, _, 2..) => "Liner",
        (false, ..) if flat => "Deflector",
        (true, ..) if flat => "Plate",
        (false, ..) => "Sleeve",
        _ => "Shell",
    }
}

/// `Outer_Hole2`, `Vane1`: by kind, the wall and the position along the axis.
pub fn row_labels(plan: &Plan) -> Vec<String> {
    let axis = &plan.base.frame().axis;
    let place = |r: &Row| -> [f64; 2] { r.tool.kind().place(axis) };
    let kind = |r: &Row| stems(plan, r).1;
    let mut kinds: Vec<&'static str> = Vec::new();
    for r in &plan.rows {
        if !kinds.contains(&kind(r)) {
            kinds.push(kind(r));
        }
    }
    let mut out = vec![String::new(); plan.rows.len()];
    for k in kinds {
        let mut own: Vec<usize> = (0..plan.rows.len())
            .filter(|&i| kind(&plan.rows[i]) == k)
            .collect();
        own.sort_by(|&a, &b| {
            let (p, q) = (place(&plan.rows[a]), place(&plan.rows[b]));
            p[0].total_cmp(&q[0]).then(p[1].total_cmp(&q[1]))
        });
        // Two walls of an annular liner: rows far apart in radius.
        let radial = |i: usize| plan.rows[i].tool.kind().walls(plan.rows[i].adds);
        let mut radii: Vec<f64> = own
            .iter()
            .filter(|&&i| radial(i))
            .map(|&i| place(&plan.rows[i])[1])
            .collect();
        radii.sort_by(f64::total_cmp);
        let split = radii
            .windows(2)
            .map(|w| (w[1] - w[0], 0.5 * (w[0] + w[1])))
            .max_by(|a, b| a.0.total_cmp(&b.0))
            .filter(|g| g.0 > 0.15 * radii.last().copied().unwrap_or(0.0));
        let mut counts = std::collections::BTreeMap::new();
        for i in own {
            let wall = match split {
                Some((_, m)) if radial(i) => {
                    if place(&plan.rows[i])[1] > m {
                        "Outer_"
                    } else {
                        "Inner_"
                    }
                }
                _ => "",
            };
            let n = counts.entry(wall).or_insert(0);
            *n += 1;
            out[i] = format!("{wall}{k}{n}");
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_joins_two_regions_across_a_gap_is_a_jet() {
        use crate::arrangement::Segment;
        let ring = |x0: f64, x1: f64, r0: f64, r1: f64| {
            let c = [[x0, r0], [x1, r0], [x1, r1], [x0, r1]];
            (0..4).map(move |i| Segment::line(c[i], c[(i + 1) % 4]))
        };
        // The gas path to radius 40 and a plenum from 42 to 55.
        let fluid = crate::plan::Profile {
            curves: ring(0.0, 100.0, 0.0, 40.0)
                .chain(ring(-10.0, 100.0, 42.0, 55.0))
                .collect(),
            free: Vec::new(),
            inside: vec![[50.0, 20.0], [50.0, 50.0]],
        };
        // Through the wall's gap from one region into the other.
        assert!(bridges(&fluid, [30.0, 39.0], [30.0, 43.0]));
        // A pin that ends free in the gap, or beyond everything.
        assert!(!bridges(&fluid, [30.0, 39.0], [30.0, 41.0]));
        assert!(!bridges(&fluid, [30.0, 54.0], [30.0, 60.0]));
        // All in one region: nothing is joined.
        assert!(!bridges(&fluid, [30.0, 10.0], [30.0, 30.0]));
    }

    #[test]
    fn names_of_systems_are_no_names() {
        assert_eq!(given_name("Body12"), None);
        assert_eq!(given_name("Open CASCADE STEP translator 7.8 1"), None);
        assert_eq!(given_name("Dış liner-2").as_deref(), Some("Dis_liner_2"));
        assert_eq!(given_name("SW_Shroud").as_deref(), Some("SW_Shroud"));
        // A file's name names its one body; a file called after nothing
        // does not.
        assert_eq!(given_name("rig_duct").as_deref(), Some("rig_duct"));
        assert_eq!(given_name("part_3"), None);
    }
}
