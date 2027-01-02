// SPDX-License-Identifier: MIT
//! Lumps: what the body has beside the base and what the base has too
//! much, in pieces, and the rows of equal ones.

use serde_json::json;

use crate::arrangement::dist;
use crate::geom::{ANGULAR, Axis, LINEAR, Shape, Surface, Vec3, cross, dot, norm, sub};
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
    /// How many faces it has.
    pub faces: usize,
    /// Its faces and edges: read for the first of equal lumps ([`read`]),
    /// and for the others where they are needed to tell them apart (in a
    /// sector, and where the first is not its own mirror image); else
    /// empty.
    pub shape: Shape,
    /// A sector's plane cut it: its centre does not tell its angle.
    pub cut: bool,
}

/// Equal lumps at equal places along and off the axis: the indices of
/// each group, in the lumps' order. Specks are in none. One a sector's
/// plane cut is a group of its own.
fn groups(lumps: &[Lump], axis: &Axis) -> Vec<Vec<usize>> {
    let largest = lumps.iter().map(|l| l.volume).fold(0.0, f64::max);
    let mut groups: Vec<Vec<usize>> = Vec::new();
    for (i, l) in lumps.iter().enumerate() {
        if l.volume < 1e-7 * largest || l.uid.is_empty() {
            continue;
        }
        let same = groups.iter_mut().find(|g| {
            let o = &lumps[g[0]];
            !l.cut
                && (o.volume - l.volume).abs() < 2e-4 * o.volume
                && (o.area - l.area).abs() < 5e-4 * o.area
                && o.faces == l.faces
                && dist(axis.sr(o.center), axis.sr(l.center)) < 5.0 * LINEAR
        });
        match same {
            Some(g) => g.push(i),
            None => groups.push(vec![i]),
        }
    }
    groups
}

/// Whether a sector's plane cut the lump (its shape must be read).
fn on_edge(l: &Lump, axis: &Axis, planes: &[(Vec3, Vec3)]) -> bool {
    l.shape.faces.iter().any(|f| {
        matches!(f.surface, Surface::Plane { origin, normal }
            if planes.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                && through(axis, origin, normal) && dot(sub(origin, *o), *n).abs() < LINEAR))
    })
}

/// Reads the lumps while they are there: the number of faces of each,
/// and the faces, edges and free curves of the first of each group of
/// equal ones, which is the one its tools are read from. The faces of
/// the others are read only where equal lumps can differ: in a sector
/// (a plane may have cut them), and in a group whose first is not its
/// own mirror image (the others may be mirrored, [`refine::kinds`]; the
/// first of each kind is traced too).
pub fn read(
    lab: &mut Lab,
    lumps: &mut [Lump],
    axis: &Axis,
    planes: &[(Vec3, Vec3)],
) -> Result<(), String> {
    lab.phase("plan.lumps.shape", |lab| -> Result<(), String> {
        for l in lumps.iter_mut() {
            if planes.is_empty() {
                let page = lab
                    .cad
                    .query(&json!({"query": "faces", "body": l.uid, "offset": 0, "limit": 1}))?;
                l.faces = page["total"].as_u64().unwrap_or(0) as usize;
            } else {
                l.shape = lab.shape(&l.uid)?;
                l.faces = l.shape.faces.len();
                l.cut = on_edge(l, axis, planes);
            }
        }
        Ok(())
    })?;
    for g in groups(lumps, axis) {
        let first = g[0];
        let l = &mut lumps[first];
        if l.shape.faces.is_empty() {
            l.shape = lab.phase("plan.lumps.shape", |lab| lab.shape(&l.uid))?;
        }
        // As many as the count told, else the groups would not be those
        // the tools are looked for.
        l.faces = l.shape.faces.len();
        lab.phase("plan.lumps.trace", |lab| {
            lab.trace(&l.uid, &mut l.shape, axis)
        })?;
        if g.len() == 1 || super::refine::own_mirror(&lumps[first], axis) {
            continue;
        }
        // Mirrored ones are equal in all that was asked: their faces tell.
        let mut firsts = vec![first];
        for &i in &g[1..] {
            if lumps[i].shape.faces.is_empty() {
                let uid = lumps[i].uid.clone();
                lumps[i].shape = lab.phase("plan.lumps.shape", |lab| lab.shape(&uid))?;
            }
            if firsts
                .iter()
                .any(|&f| super::refine::true_turn(&lumps[f], &lumps[i], axis))
            {
                continue;
            }
            let l = &mut lumps[i];
            lab.phase("plan.lumps.trace", |lab| {
                lab.trace(&l.uid, &mut l.shape, axis)
            })?;
            firsts.push(i);
        }
    }
    Ok(())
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
            lumps.push(Lump {
                uid: b.uid,
                volume: b.volume,
                area: b.area,
                center: b.center,
                faces: 0,
                shape: Shape::default(),
                cut: false,
            });
        }
    }
    Ok(lumps)
}

/// Where only a simpler plan than one there is is looked for
/// ([`Lab::only_simpler`]): an error once this one leaves more of the
/// body unexplained than that one. What a lump without a tool leaves
/// stays: this stage has no tool for it, and one that would fill it
/// (`fill_lumps`) is no simpler plan.
/// Likewise once its tools cost as much as that plan's
/// ([`Lab::only_cheaper`]).
fn simpler(lab: &Lab, plan: &Plan) -> Result<(), String> {
    match lab.simpler() {
        Some(left) if plan.unrecognised() > left => Err(format!(
            "no simpler plan: {:.4} mm3 would be left",
            plan.unrecognised()
        )),
        _ => match lab.cheaper() {
            // Rows that belong together become one in the end
            // ([`rows::merge`]): what they cost then is what counts.
            Some(cost) if plan.cost() >= cost => {
                let mut merged = plan.clone();
                super::rows::merge(&mut merged);
                if merged.cost() >= cost {
                    Err(format!(
                        "no simpler plan: its tools cost {} already, of {cost}",
                        merged.cost()
                    ))
                } else {
                    Ok(())
                }
            }
            _ => Ok(()),
        },
    }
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
    // Equal lumps at equal places along and off the axis: one group.
    let mut groups: Vec<Vec<Lump>> = {
        let groups = groups(&lumps, axis);
        let mut lumps: Vec<Option<Lump>> = lumps.into_iter().map(Some).collect();
        groups
            .iter()
            .map(|g| g.iter().filter_map(|&i| lumps[i].take()).collect())
            .collect()
    };
    // Whole lumps before those the sector's planes cut.
    groups.sort_by_key(|g| g[0].cut);
    let mut late = 0;
    for g in groups {
        simpler(lab, plan)?;
        let first = &g[0];
        if lab.out_of_time() {
            // No time to find their tools: they stay plain.
            late += g.len();
            plan.rest.extend(g.iter().map(|l| Rest {
                adds: bench.adds,
                center: l.center,
                volume: l.volume,
                faces: l.faces,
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
                faces: l.faces,
            }));
        }
        let turns: Vec<f64> = g
            .iter()
            .map(|l| bench.frame.angle(l.center) - bench.frame.angle(first.center))
            .collect();
        if tools.is_empty() {
            // A vane or slot the sector's plane cuts belongs to a row that
            // goes on over it.
            if first.cut && span.is_some() && covered(plan, bench, first, span) {
                continue;
            }
            plan.rest.extend(g.iter().map(|l| Rest {
                adds: bench.adds,
                center: l.center,
                volume: l.volume,
                faces: l.faces,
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
                let angles = row.places.angles_mut();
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
    simpler(lab, plan)?;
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
