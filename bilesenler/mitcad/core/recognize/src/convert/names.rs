// SPDX-License-Identifier: MIT
//! Names of bodies and rows.

use crate::geom::{Axis, dot, mul, norm, sub};
use crate::lab::BodyInfo;
use crate::plan::{Plan, Row};
use crate::tools::Tool;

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

pub fn body_label(info: &BodyInfo, plan: &Plan, engine: Option<&Axis>, taken: &[String]) -> String {
    let label = given_name(&info.name).unwrap_or_else(|| guess(plan, engine).to_owned());
    let mut l = label.clone();
    let mut k = 2;
    while taken.contains(&l) {
        l = format!("{label}{k}");
        k += 1;
    }
    l
}

/// What a combustor part of this form is.
pub fn guess(plan: &Plan, engine: Option<&Axis>) -> &'static str {
    let vanes = plan
        .rows
        .iter()
        .any(|r| r.adds && matches!(r.tool, Tool::Prism(_)) && r.angles.len() > 2);
    let holes = plan
        .rows
        .iter()
        .filter(|r| !r.adds && matches!(r.tool, Tool::Hole(_)))
        .count();
    let on_engine = engine.is_some_and(|e| plan.frame.axis.same_line(e.origin, e.dir));
    let range = |k: usize| {
        plan.base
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
    let axis = &plan.frame.axis;
    let place = |r: &Row| -> [f64; 2] {
        match &r.tool {
            Tool::Hole(h) => h.at(0.5 * (h.from + h.to)),
            Tool::Prism(p) if p.along_axis => [0.5 * (p.from + p.to), 0.0],
            Tool::Prism(p) => [0.0, 0.5 * (p.from + p.to)],
            Tool::Turned(t) => {
                let o = t.frame.axis;
                let c = t.profile.inside.first().map_or(o.origin, |p| o.at(p[0]));
                let v = sub(c, axis.origin);
                let s = dot(v, axis.dir);
                [s, norm(sub(v, mul(axis.dir, s)))]
            }
        }
    };
    let kind = |r: &Row| match (&r.tool, r.adds) {
        (Tool::Hole(_), false) => "Hole",
        (Tool::Hole(_), true) => "Pin",
        (Tool::Prism(_), true) => "Vane",
        (Tool::Prism(_), false) => "Slot",
        (Tool::Turned(_), true) => "Boss",
        (Tool::Turned(_), false) => "Opening",
    };
    let mut out = vec![String::new(); plan.rows.len()];
    for k in ["Hole", "Pin", "Vane", "Slot", "Boss", "Opening"] {
        let mut own: Vec<usize> = (0..plan.rows.len())
            .filter(|&i| kind(&plan.rows[i]) == k)
            .collect();
        own.sort_by(|&a, &b| {
            let (p, q) = (place(&plan.rows[a]), place(&plan.rows[b]));
            p[0].total_cmp(&q[0]).then(p[1].total_cmp(&q[1]))
        });
        // Two walls of an annular liner: rows far apart in radius.
        let radial = |i: usize| matches!(&plan.rows[i].tool, Tool::Hole(h) if h.dir[1].abs() > 0.5);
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
            .filter(|g| k == "Hole" && g.0 > 0.15 * radii.last().copied().unwrap_or(0.0));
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
    fn names_of_systems_are_no_names() {
        assert_eq!(given_name("Body12"), None);
        assert_eq!(given_name("Open CASCADE STEP translator 7.8 1"), None);
        assert_eq!(given_name("Dış liner-2").as_deref(), Some("Dis_liner_2"));
        assert_eq!(given_name("SW_Shroud").as_deref(), Some("SW_Shroud"));
    }
}
