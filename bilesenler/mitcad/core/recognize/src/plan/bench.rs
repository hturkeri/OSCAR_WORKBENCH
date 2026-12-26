// SPDX-License-Identifier: MIT
//! The body and the base while the lumps are read: what a trial tool
//! shares with each, and so how far it is from making a lump.

use crate::arrangement::{Arrangement, P2};
use crate::curves::Free;
use crate::geom::{ANGULAR, LINEAR, Surface, Vec3, cross, dot, norm, sub};
use crate::lab::Lab;
use crate::tools::{Proposal, RECOGNISERS, Tool};
use crate::turned::Frame;

use super::base::{Base, turned_body};
use super::lumps::Lump;
use super::profile::Profile;

/// The body and the base while the lumps are read.
pub struct Bench {
    pub body: Vec<String>,
    pub base: Vec<String>,
    /// All there is between a sector's planes.
    pub wedge: Option<String>,
    pub adds: bool,
    /// The base the lumps are beside or in, and its frame.
    pub form: Base,
    pub frame: Frame,
    /// The meridian areas where the lumps are.
    pub ring: Profile,
    pub size: f64,
    /// Tools on the base that made more than their lumps: a lump of what
    /// they have too much has faces on theirs.
    pub over: Vec<super::refine::Patch>,
}

impl Bench {
    /// A tool's volume (in the sector), and what of it lies in the body
    /// and in the base.
    pub fn measure(&self, lab: &mut Lab, t: &[String]) -> Result<(f64, f64, f64), String> {
        let whole = match &self.wedge {
            None => lab.volumes(t)?,
            Some(w) => lab.overlaps(t, std::slice::from_ref(w))?,
        };
        // A tool that makes its lump has nothing of the body where it
        // takes away, and nothing of the base where it adds.
        Ok(if self.adds {
            let in_body = lab.overlaps(t, &self.body)?;
            (whole, in_body, lab.clear_of_all(t, &self.base)?)
        } else {
            (
                whole,
                lab.clear_of_all(t, &self.body)?,
                lab.overlaps(t, &self.base)?,
            )
        })
    }
    /// The same for a tool whose faces keep off those of the others.
    pub fn apart(&self, lab: &mut Lab, t: &[String]) -> Result<(f64, f64, f64), String> {
        let sum = |lab: &mut Lab, of: &[String]| {
            of.iter()
                .map(|b| lab.interference(t, b))
                .sum::<Result<f64, String>>()
        };
        let whole = match &self.wedge {
            None => lab.volumes(t)?,
            Some(w) => lab.interference(t, w)?,
        };
        Ok((whole, sum(lab, &self.body)?, sum(lab, &self.base)?))
    }

    /// How far a tool is from making a lump of the volume, as a share of
    /// it: material it would take or add wrongly, and what it leaves.
    pub fn miss(&self, lab: &mut Lab, tool: &Tool, volume: f64) -> Result<f64, String> {
        let mark = lab.mark();
        let result = (|| {
            let t = tool.kind().trial_on(lab, &self.form)?;
            let (whole, in_body, in_base) = self.measure(lab, &t)?;
            let (wrong, made) = if self.adds {
                (whole - in_body, whole - in_base)
            } else {
                (in_body, in_base)
            };
            Ok((wrong.abs() + (made - wrong.max(0.0) - volume).abs()) / volume)
        })();
        lab.back(mark)?;
        result
    }

    /// The tool among the variants that makes the lump, by its miss.
    pub fn first(&self, lab: &mut Lab, variants: Vec<Tool>, volume: f64) -> Option<(Tool, f64)> {
        let mut best: Option<(Tool, f64)> = None;
        for v in variants {
            if lab.out_of_time() {
                break;
            }
            let Ok(miss) = self.miss(lab, &v, volume) else {
                continue;
            };
            if best.as_ref().is_none_or(|b| miss < b.1) {
                best = Some((v, miss));
            }
            if miss < 1e-4 {
                break;
            }
        }
        best.filter(|b| b.1 < 0.01)
    }

    /// The tools that make a lump, and what share of it they miss.
    pub fn tools(&self, lab: &mut Lab, lump: &Lump, sector: &[(Vec3, Vec3)]) -> Proposal {
        let none = || Proposal {
            tools: Vec::new(),
            miss: 1.0,
            measured: 0.0,
        };
        let shape = &lump.shape;
        // The faces the base does not explain.
        let own: Vec<usize> = shape
            .faces
            .iter()
            .filter(|f| {
                let cut = matches!(f.surface, Surface::Plane { origin, normal }
                    if sector.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                        && dot(sub(origin, *o), *n).abs() < LINEAR));
                !cut && !self.form.explains(shape, f)
                    && !super::refine::lies_on(shape, f, &self.over)
            })
            .map(|f| f.index)
            .collect();
        if own.is_empty() {
            return none();
        }
        let partial = shape.faces.iter().any(|f| {
            matches!(f.surface, Surface::Plane { origin, normal }
                if sector.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                    && dot(sub(origin, *o), *n).abs() < LINEAR))
        });
        let mut fallback: Option<Proposal> = None;
        for r in RECOGNISERS {
            match r.propose(self, lab, lump, &own, partial) {
                Err(_) => return none(),
                Ok(Some(p)) if p.miss <= 0.0 => return p,
                Ok(Some(p)) => {
                    if fallback.as_ref().is_none_or(|f| p.miss < f.miss) {
                        fallback = Some(p);
                    }
                }
                Ok(None) => {}
            }
        }
        // Most of it is made: the rest stays plain.
        fallback.unwrap_or_else(none)
    }
}

/// What the shares of the areas tell for certain about a base of the
/// `filled` ones: the least volume the body has outside the base made a
/// little larger, and the least the base made a little smaller has that
/// the body has not. Each area's share was measured a little inside the
/// area ([`shares`]), which the larger base does not reach where the
/// area is not of it, and which lies in the smaller base where it is.
pub fn certain(shares: &[f64], rings: &[f64], filled: &[usize]) -> [f64; 2] {
    let mut out = [0.0_f64; 2];
    for (i, (share, ring)) in shares.iter().zip(rings).enumerate() {
        if filled.contains(&i) {
            out[1] = out[1].max((1.0 - share) * ring);
        } else {
            out[0] = out[0].max(share * ring);
        }
    }
    out
}

/// How far trial bodies keep off the faces of the body (mm).
pub const CLEAR: f64 = 1e-3;

/// The base's areas and the shares of material in all of them. `rings`
/// gets, for each area, the volume the share was measured in where that
/// lies a little inside the area (0 where it was measured otherwise, or
/// not at all): so much of the area's ring is material, or is none, for
/// certain ([`certain`]).
pub fn shares(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    angle: Option<f64>,
    arrangement: &Arrangement,
    known: &[Free<P2>],
    rings: &mut Vec<f64>,
) -> Result<Vec<f64>, String> {
    let mut out = Vec::new();
    rings.clear();
    for (i, area) in arrangement.areas.iter().enumerate() {
        if lab.out_of_time() {
            return Err(format!(
                "its areas were not measured: {}",
                lab.time_message()
            ));
        }
        rings.push(0.0);
        if area.inside[1] < 0.0 || area.area <= 0.0 {
            out.push(0.0);
            continue;
        }
        let mark = lab.mark();
        // Faces of the two that lie on one another are what booleans fail
        // on: a little inside the area there are none.
        let clear = Profile::of(arrangement, &[i], &[]).grown(-CLEAR);
        let share = clear
            .ok_or_else(|| "too narrow".to_owned())
            .and_then(|p| turned_body(lab, frame, &p, angle))
            .and_then(|t| Ok((lab.volumes(&t)?, lab.interference(&t, body)?)))
            .map(|(whole, shared)| {
                rings[i] = whole;
                shared / whole
            });
        lab.back(mark)?;
        let share = share.or_else(|_| {
            let mark = lab.mark();
            let share = turned_body(lab, frame, &Profile::of(arrangement, &[i], known), angle)
                .and_then(|t| {
                    let whole = lab.volumes(&t)?;
                    Ok(lab.overlaps(&t, &[body.to_owned()])? / whole)
                });
            lab.back(mark)?;
            share
        });
        out.push(share.unwrap_or(0.0));
    }
    Ok(out)
}
