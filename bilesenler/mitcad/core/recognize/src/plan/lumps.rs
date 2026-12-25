// SPDX-License-Identifier: MIT
//! Lumps: what the body has beside the base and what the base has too
//! much, in pieces, and the rows of equal ones.

use serde_json::json;

use crate::arrangement::dist;
use crate::geom::{ANGULAR, LINEAR, Shape, Surface, Vec3, cross, dot, norm, sub};
use crate::lab::Lab;
use crate::tools::Proposal;
use crate::turned::through;

use super::bench::Bench;
use super::rows::{covered, near};
use super::{Places, Plan, Rest, Row};

#[derive(Debug, Clone)]
pub struct Lump {
    pub uid: String,
    pub volume: f64,
    pub area: f64,
    pub center: Vec3,
    pub shape: Shape,
}

/// What the targets have beside the tools, in pieces.
pub fn difference(
    lab: &mut Lab,
    targets: &[String],
    tools: &[String],
) -> Result<Vec<Lump>, String> {
    let before: Vec<String> = lab.uids()?;
    let mut left = Vec::new();
    for t in targets {
        let made = lab.feature(
            "",
            json!({"type": "combine", "target": t, "tools": tools, "operation": "cut", "keep_tools": true}),
        );
        match made {
            Ok(_) => left.push(t.clone()),
            // Wholly inside the tools: nothing of it is left.
            Err(e) if e.contains("invalid") || e.contains("failed") => return Err(e),
            Err(e) => crate::convert::trace(&format!("  {t} less {tools:?}: {e}")),
        }
    }
    let mut lumps = Vec::new();
    for b in lab.bodies()? {
        if left.contains(&b.uid) || !before.contains(&b.uid) {
            let shape = Shape::default();
            lumps.push(Lump {
                uid: b.uid,
                volume: b.volume,
                area: b.area,
                center: b.center,
                shape,
            });
        }
    }
    Ok(lumps)
}

pub fn sort_lumps(
    lab: &mut Lab,
    bench: &Bench,
    lumps: Vec<Lump>,
    planes: &[(Vec3, Vec3)],
    span: Option<(f64, f64)>,
    plan: &mut Plan,
) -> Result<(), String> {
    let axis = &bench.frame.axis;
    let largest = lumps.iter().map(|l| l.volume).fold(0.0, f64::max);
    // Equal lumps at equal places along and off the axis: one group.
    let mut groups: Vec<Vec<Lump>> = Vec::new();
    for l in lumps {
        if l.volume < 1e-7 * largest || l.uid.is_empty() {
            continue;
        }
        let same = groups.iter_mut().find(|g| {
            let o = &g[0];
            (o.volume - l.volume).abs() < 2e-4 * o.volume
                && (o.area - l.area).abs() < 5e-4 * o.area
                && o.shape.faces.len() == l.shape.faces.len()
                && dist(axis.sr(o.center), axis.sr(l.center)) < 5.0 * LINEAR
        });
        match same {
            Some(g) => g.push(l),
            None => groups.push(vec![l]),
        }
    }
    let on_edge = |l: &Lump| {
        l.shape.faces.iter().any(|f| {
            matches!(f.surface, Surface::Plane { origin, normal }
                if planes.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                    && through(axis, origin, normal) && dot(sub(origin, *o), *n).abs() < LINEAR))
        })
    };
    // Whole lumps before those the sector's planes cut.
    groups.sort_by_key(|g| on_edge(&g[0]));
    let mut late = 0;
    for g in groups {
        let first = &g[0];
        if lab.out_of_time() {
            // No time to find their tools: they stay plain.
            late += g.len();
            plan.rest.extend(g.iter().map(|l| Rest {
                adds: bench.adds,
                center: l.center,
                volume: l.volume,
                faces: l.shape.faces.len(),
            }));
            continue;
        }
        let Proposal {
            tools,
            miss,
            measured,
        } = bench.tools(lab, first, planes);
        if !tools.is_empty() && miss > 0.0 {
            plan.rest.extend(g.iter().map(|l| Rest {
                adds: bench.adds,
                center: l.center,
                volume: miss * l.volume,
                faces: l.shape.faces.len(),
            }));
        }
        let turns: Vec<f64> = g
            .iter()
            .map(|l| bench.frame.angle(l.center) - bench.frame.angle(first.center))
            .collect();
        if tools.is_empty() {
            // A vane or slot the sector's plane cuts belongs to a row that
            // goes on over it.
            if on_edge(first) && span.is_some() && covered(plan, bench, first, span) {
                continue;
            }
            plan.rest.extend(g.iter().map(|l| Rest {
                adds: bench.adds,
                center: l.center,
                volume: l.volume,
                faces: l.shape.faces.len(),
            }));
            continue;
        }
        for tool in tools {
            // The same hole as in a row found before (cut by a plane, or
            // the wall's other side): one row.
            let earlier = plan
                .rows
                .iter_mut()
                .filter(|r| r.adds == bench.adds)
                .find_map(|r| Some((r.tool.kind().absorb(&tool)?, r)));
            if let Some(((both, turn), row)) = earlier {
                row.tool = both;
                let Places::Ring { angles } = &mut row.places;
                for t in &turns {
                    let a = turn + t;
                    if !angles.iter().any(|b| near(a, *b)) {
                        angles.push(a);
                    }
                }
                continue;
            }
            plan.rows.push(Row {
                tool,
                adds: bench.adds,
                places: Places::Ring {
                    angles: turns.clone(),
                },
                miss: measured,
            });
        }
    }
    if late > 0 {
        lab.shortfall(
            format!(
                "{late} {} lumps not looked at",
                if bench.adds { "added" } else { "removed" }
            ),
            "plain solid",
        );
    }
    Ok(())
}
