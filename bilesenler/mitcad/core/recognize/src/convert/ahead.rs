// SPDX-License-Identifier: MIT
//! Plans made ahead: a plan is read from a body with trials that are all
//! undone, so several documents of the same design can plan its bodies
//! side by side, and one of them builds the features from their plans.

use std::time::Instant;

use crate::geom::Shape;
use crate::lab::{BodyInfo, CANCELLED, Cad, Lab, Phase};
use crate::plan::Plan;

use super::{Options, best_plan, engine_axis, equal_bodies};

/// The plan of a body, or why it has none, and what it took.
pub struct Planned {
    pub(super) plan: Result<Plan, String>,
    pub(super) seconds: f64,
    pub(super) phases: Vec<Phase>,
}

/// Plans bodies of the design and changes nothing in it. `next` gives the
/// number of the next body to plan (from 0, equal bodies counted once, in
/// the order [`super::convert_planned`] takes them; it is given how many
/// there are) or `None` when no more are wanted; the plans come back with
/// their numbers. Bodies whose time was over are left to the conversion.
pub fn plan_ahead(
    cad: &mut dyn Cad,
    options: &Options,
    next: &mut dyn FnMut(usize) -> Option<usize>,
) -> Result<Vec<(usize, Planned)>, String> {
    let mut lab = Lab::new(cad);
    lab.watch(options.seconds, options.progress.clone());
    let all: Vec<BodyInfo> = lab
        .bodies()?
        .into_iter()
        .filter(|b| b.solid && (options.bodies.is_empty() || options.bodies.contains(&b.uid)))
        .collect();
    let shapes = all
        .iter()
        .map(|b| lab.shape(&b.uid))
        .collect::<Result<Vec<Shape>, String>>()?;
    let engine = engine_axis(&shapes);
    let groups = match &engine {
        Some(axis) => equal_bodies(&all, &shapes, axis),
        None => (0..all.len()).map(|i| vec![(i, 0.0)]).collect(),
    };
    lab.take_phases();
    let mut out = Vec::new();
    while let Some(k) = next(groups.len()) {
        let Some(group) = groups.get(k) else { continue };
        if lab.run_over() {
            break;
        }
        let info = &all[group[0].0];
        let started = Instant::now();
        let seconds = match lab.run_left() {
            Some(left) if options.body_seconds > 0.0 => left.min(options.body_seconds),
            Some(left) => left,
            None => options.body_seconds,
        };
        lab.body(&info.name, k + 1, groups.len(), seconds);
        let mark = lab.mark();
        let plan = best_plan(
            &mut lab,
            info,
            &shapes[group[0].0],
            engine.as_ref(),
            false,
        );
        lab.back(mark)?;
        if lab.cancelled() {
            return Err(CANCELLED.to_owned());
        }
        let late = lab.out_of_time();
        lab.take_shortfalls();
        let phases = lab.take_phases();
        if late {
            // Planned again where the features are built, with the time
            // there is then.
            continue;
        }
        out.push((
            k,
            Planned {
                plan,
                seconds: started.elapsed().as_secs_f64(),
                phases,
            },
        ));
    }
    Ok(out)
}
