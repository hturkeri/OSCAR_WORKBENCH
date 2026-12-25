// SPDX-License-Identifier: MIT
//! What a body is made of: a turned base and rows of holes, vanes and
//! passages about its axis.
//!
//! The meridian curves of the faces turned about the axis part the meridian
//! plane into areas. Every area is all material, none, or some of both
//! round the axis; where it is some of both, the faces that are not turned
//! part it. The base takes the areas that are mostly material; what the
//! body then lacks (holes, slots) and what it has beside the base (vanes)
//! comes apart into lumps, one per hole or vane, and each lump tells the
//! feature that makes it.

pub mod base;
pub mod bench;
pub mod dressup_off;
pub mod lumps;
pub mod profile;
pub mod rows;

use crate::arrangement::{Arrangement, P2, Segment};
use crate::curves::Free;
use crate::geom::{Axis, Vec3, norm, sub};
use crate::lab::Lab;
use crate::tools::Tool;
use crate::turned::{self, Frame, meridian, sector};

use base::turned_body;
use bench::{Bench, CLEAR, shares};
use lumps::{Lump, difference, sort_lumps};
use rows::whole_turn;

pub use base::Base;
pub use rows::Places;

pub use dressup_off::Rounding;
pub use profile::{Plane, Profile, entities, tidy};

/// The same tool at several angles about the body's axis.
#[derive(Debug, Clone)]
pub struct Row {
    pub tool: Tool,
    /// Adds material (vanes) or removes it.
    pub adds: bool,
    /// Where it is, from the tool's own place.
    pub places: Places,
    /// The share of a lump the tool's trial missed (0 where none measured
    /// the whole lump).
    pub miss: f64,
}

/// A lump no feature was found for.
#[derive(Debug, Clone)]
pub struct Rest {
    pub adds: bool,
    pub center: Vec3,
    pub volume: f64,
    pub faces: usize,
}

#[derive(Debug, Clone)]
pub struct Plan {
    pub base: Base,
    pub rows: Vec<Row>,
    pub rest: Vec<Rest>,
    /// The roundings taken off first: faces of the body and the radius.
    pub roundings: Vec<Rounding>,
    pub volume: f64,
}

impl Plan {
    pub fn unrecognised(&self) -> f64 {
        self.rest.iter().map(|r| r.volume).sum()
    }
    /// How much there is to draw: the curves of the rows' tools.
    pub fn cost(&self) -> usize {
        self.rows.iter().map(|r| r.tool.kind().cost()).sum()
    }
    /// Explains more of the body, or as much in a simpler way.
    pub fn better(&self, o: &Self) -> bool {
        let same = 1e-3 * self.volume;
        let (a, b) = (self.unrecognised(), o.unrecognised());
        if (a - b).abs() < same {
            self.cost() < o.cost()
        } else {
            a < b
        }
    }
}

/// The plan of a body about one axis.
pub fn plan(lab: &mut Lab, body: &str, axis: Axis) -> Result<Plan, String> {
    let start = lab.mark();
    let result = plan_inner(lab, body, axis);
    lab.back(start)?;
    result
}

pub fn plan_inner(lab: &mut Lab, body: &str, axis: Axis) -> Result<Plan, String> {
    let frame = Frame::new(axis);
    let mut shape = lab.shape(body)?;

    // Roundings off first: the walls then meet in the edges of the
    // features that made them.
    let roundings = lab.phase("plan.roundings", |lab| {
        dressup_off::take_off(lab, body, &mut shape, &axis)
    })?;

    lab.phase("plan.trace", |lab| lab.trace(body, &mut shape, &axis))?;
    let volume = lab.volume(body)?;
    let span = sector(&shape, &frame);
    let planes: Vec<(Vec3, Vec3)> = match span {
        None => Vec::new(),
        Some((a, b)) => [a, b]
            .iter()
            .map(|t| (axis.origin, frame.turned(*t).side()))
            .collect(),
    };
    let (lo, hi) = shape.bounds();
    let size = norm(sub(hi, lo));
    let mut curves: Vec<Segment> = shape
        .faces
        .iter()
        .filter_map(|f| meridian(&shape, f, &axis))
        .flatten()
        .collect();
    if curves.is_empty() {
        return Err("no turned faces".to_owned());
    }
    let ends = curves
        .iter()
        .flat_map(|c| [c.a[0], c.b[0]])
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), s| {
            (l.min(s), h.max(s))
        });
    curves.push(Segment::line([ends.0, 0.0], [ends.1, 0.0]));
    let arrangement = Arrangement::closed(curves, 0.25 * size);
    if arrangement.areas.is_empty() {
        return Err("the turned faces enclose nothing".to_owned());
    }
    let (turned_frame, angle) = match span {
        Some((a, b)) => (frame.turned(a), Some(b - a)),
        None => (frame, None),
    };
    let known: Vec<Free<P2>> = shape
        .edges
        .iter()
        .filter_map(|e| {
            e.free
                .as_ref()
                .filter(|f| turned::in_meridian(&f.points, &axis))
        })
        .map(|f| f.map(&|p| axis.sr(p)))
        .collect();
    let shares = lab.phase("plan.shares", |lab| {
        shares(lab, body, &turned_frame, angle, &arrangement, &known)
    })?;
    for (a, share) in arrangement.areas.iter().zip(&shares) {
        crate::convert::trace(&format!(
            "  area {:.4} mm2 at {:.3?}: {share:.6}",
            a.area, a.inside
        ));
    }
    let some: Vec<usize> = (0..shares.len()).filter(|&i| shares[i] > 1e-4).collect();
    let mixed: Vec<usize> = some
        .iter()
        .copied()
        .filter(|&i| shares[i] < 1.0 - 1e-5)
        .collect();
    // Mostly material: holes in the base; mostly none: vanes on it. The
    // other way round when that leaves less unexplained.
    let mut best: Option<Plan> = None;
    for limit in [0.5, 0.0, 1.0] {
        if limit != 0.5 && mixed.is_empty() {
            break;
        }
        let filled: Vec<usize> = some
            .iter()
            .copied()
            .filter(|&i| shares[i] >= 1.0 - 1e-5 || shares[i] >= limit)
            .collect();
        if filled.is_empty() {
            continue;
        }
        let mark = lab.mark();
        let attempt = attempt(
            lab,
            body,
            &frame,
            &turned_frame,
            angle,
            span,
            &planes,
            &arrangement,
            &known,
            &filled,
            &mixed,
            size,
        );
        lab.back(mark)?;
        if let Ok(mut plan) = attempt {
            plan.volume = volume;
            plan.roundings = roundings.clone();
            crate::convert::trace(&format!(
                "  filled from {limit}: {} rows, cost {}, {:.4} left: {:?}",
                plan.rows.len(),
                plan.cost(),
                plan.unrecognised(),
                plan.rest
                    .iter()
                    .take(4)
                    .map(|r| (r.adds, r.faces, r.volume, r.center))
                    .collect::<Vec<_>>()
            ));
            let good = plan.unrecognised() < 1e-4 * volume && plan.cost() < 12;
            if best.as_ref().is_none_or(|b| plan.better(b)) {
                best = Some(plan);
            }
            if good || lab.out_of_time() {
                break;
            }
        } else if lab.out_of_time() {
            break;
        }
    }
    best.ok_or_else(|| "no base could be made".to_owned())
}

#[allow(clippy::too_many_arguments)]
pub fn attempt(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    turned_frame: &Frame,
    angle: Option<f64>,
    span: Option<(f64, f64)>,
    planes: &[(Vec3, Vec3)],
    arrangement: &Arrangement,
    known: &[Free<P2>],
    filled: &[usize],
    mixed: &[usize],
    size: f64,
) -> Result<Plan, String> {
    let base = Profile::of(arrangement, filled, known);
    let axis = &frame.axis;
    let mut plan = Plan {
        base: Base::Turned {
            frame: *frame,
            sector: span,
            profile: base.clone(),
        },
        rows: Vec::new(),
        rest: Vec::new(),
        roundings: Vec::new(),
        volume: 0.0,
    };
    let base_body = turned_body(lab, turned_frame, &base, angle)?;
    let whole = lab.volume(body)?;
    // The base a little larger and a little smaller: what the body has
    // outside the one and lacks inside the other.
    let mut clear: [Option<Vec<String>>; 2] = [None, None];
    for (k, d) in [(0, CLEAR), (1, -CLEAR)] {
        if let Some(p) = Profile::of(arrangement, filled, &[]).grown(d) {
            let mark = lab.mark();
            match turned_body(lab, turned_frame, &p, angle) {
                Ok(b) => clear[k] = Some(b),
                Err(_) => lab.back(mark)?,
            }
        }
    }
    let mut beside = [f64::INFINITY; 2];
    for (k, b) in clear.iter().enumerate() {
        if let Some(b) = b {
            let own = if k == 0 { whole } else { lab.volumes(b)? };
            if let Ok(shared) = lab.interference(b, body) {
                beside[k] = own - shared;
            }
        }
    }
    let wedge = match angle {
        None => None,
        Some(a) => {
            let (l, h) = arrangement
                .segments
                .iter()
                .flat_map(|s| [s.a[0], s.b[0]])
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), s| {
                    (l.min(s), h.max(s))
                });
            let (l, h, r) = (l - size, h + size, 2.0 * size);
            let corners = [[l, 0.0], [h, 0.0], [h, r], [l, r]];
            let outline = Profile {
                curves: (0..4)
                    .map(|i| Segment::line(corners[i], corners[(i + 1) % 4]))
                    .collect(),
                inside: vec![[0.5 * (l + h), 0.5 * r]],
                ..Profile::default()
            };
            turned_body(lab, turned_frame, &outline, Some(a))?.pop()
        }
    };
    for adds in [true, false] {
        if beside[usize::from(!adds)] < 1e-7 * whole {
            continue;
        }
        let areas: Vec<usize> = mixed
            .iter()
            .copied()
            .filter(|i| filled.contains(i) != adds)
            .collect();
        let source = [body.to_owned()];
        let mut found: Result<(Vec<Lump>, Vec<String>), String> = Err("no base".to_owned());
        for base in [Some(&base_body), clear[usize::from(!adds)].as_ref()]
            .into_iter()
            .flatten()
        {
            let mark = lab.mark();
            let lumps = lab.phase("plan.lumps", |lab| {
                if adds {
                    difference(lab, &source, base)
                } else {
                    difference(lab, base, &source)
                }
            });
            let lumps = lumps.and_then(|mut lumps| {
                for l in &mut lumps {
                    l.shape = lab.phase("plan.lumps.shape", |lab| lab.shape(&l.uid))?;
                    lab.phase("plan.lumps.trace", |lab| {
                        lab.trace(&l.uid, &mut l.shape, axis)
                    })?;
                }
                Ok(lumps)
            });
            lab.back(mark)?;
            found = lumps.map(|l| (l, base.clone()));
            match &found {
                Ok(_) => break,
                Err(e) => crate::convert::trace(&format!("  lumps: {e}")),
            }
        }
        let (lumps, base) = found?;
        let bench = Bench {
            body: vec![body.to_owned()],
            base,
            wedge: wedge.clone(),
            adds,
            form: plan.base.clone(),
            frame: *frame,
            ring: Profile::of(arrangement, &areas, known),
            size,
        };
        lab.phase("plan.tools", |lab| {
            sort_lumps(lab, &bench, lumps, planes, span, &mut plan)
        })?;
    }
    for row in &mut plan.rows {
        let Places::Ring { angles } = &mut row.places;
        whole_turn(angles, span.map(|(a, b)| b - a));
    }
    rows::merge(&mut plan);
    Ok(plan)
}
