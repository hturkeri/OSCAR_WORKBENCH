// SPDX-License-Identifier: MIT
//! The body and the base while the lumps are read: what a trial tool
//! shares with each, and so how far it is from making a lump.

use crate::arrangement::{Arrangement, P2};
use crate::curves::Free;
use crate::geom::{ANGULAR, Axis, LINEAR, Surface, Vec3, cross, dot, norm, sub};
use crate::lab::Lab;
use crate::tools::hole::Hole;
use crate::tools::{Tool, tool_body};
use crate::turned::{Frame, face_samples, meridian};

use super::base::turned_body;
use super::lumps::Lump;
use super::profile::Profile;

/// The body and the base while the lumps are read.
pub struct Bench {
    pub body: Vec<String>,
    pub base: Vec<String>,
    /// All there is between a sector's planes.
    pub wedge: Option<String>,
    pub adds: bool,
    pub frame: Frame,
    /// The meridian areas where the lumps are.
    pub ring: Profile,
    pub size: f64,
}

impl Bench {
    /// A tool's volume (in the sector), and what of it lies in the body
    /// and in the base.
    pub fn measure(&self, lab: &mut Lab, t: &[String]) -> Result<(f64, f64, f64), String> {
        let whole = match &self.wedge {
            None => lab.volumes(t)?,
            Some(w) => lab.overlaps(t, std::slice::from_ref(w))?,
        };
        Ok((
            whole,
            lab.overlaps(t, &self.body)?,
            lab.overlaps(t, &self.base)?,
        ))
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
            let t = tool_body(lab, tool, &self.frame)?;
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
    pub fn tools(&self, lab: &mut Lab, lump: &Lump, sector: &[(Vec3, Vec3)]) -> (Vec<Tool>, f64) {
        let axis = &self.frame.axis;
        let shape = &lump.shape;
        // The faces the turned base does not explain.
        let own: Vec<usize> = shape
            .faces
            .iter()
            .filter(|f| {
                let cut = matches!(f.surface, Surface::Plane { origin, normal }
                    if sector.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                        && dot(sub(origin, *o), *n).abs() < LINEAR));
                !cut && meridian(shape, f, axis).is_none()
            })
            .map(|f| f.index)
            .collect();
        if own.is_empty() {
            return (Vec::new(), 1.0);
        }
        let partial = shape.faces.iter().any(|f| {
            matches!(f.surface, Surface::Plane { origin, normal }
                if sector.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                    && dot(sub(origin, *o), *n).abs() < LINEAR))
        });
        // Round holes, each cylinder one.
        let mut lines: Vec<(Axis, f64)> = Vec::new();
        let round = own.iter().all(|&i| match shape.faces[i].surface {
            Surface::Cylinder { axis, radius } => {
                if !lines
                    .iter()
                    .any(|(a, r)| a.same_line(axis.origin, axis.dir) && (r - radius).abs() < LINEAR)
                {
                    lines.push((axis, radius));
                }
                true
            }
            _ => false,
        });
        if round && lines.len() <= 4 {
            let mut found = Vec::new();
            for (line, radius) in &lines {
                let points: Vec<Vec3> = own
                    .iter()
                    .filter(|&&i| matches!(shape.faces[i].surface, Surface::Cylinder { axis, .. } if axis.same_line(line.origin, line.dir)))
                    .flat_map(|&i| face_samples(shape, &shape.faces[i]))
                    .collect();
                let hole = Hole::new(line, *radius, &points, &self.frame);
                let longer = |a: f64, b: f64| {
                    Tool::Hole(Hole {
                        from: hole.from - a,
                        to: hole.to + b,
                        ..hole
                    })
                };
                // Past the wall where there is room, else as deep as it is.
                let m = hole.diameter.max(0.2 * (hole.to - hole.from)) * 0.5;
                let s = 0.05 * hole.diameter;
                let variants = vec![
                    longer(m, m),
                    longer(s, s),
                    longer(m, 0.0),
                    longer(0.0, m),
                    longer(0.0, 0.0),
                ];
                if lines.len() == 1 && !partial {
                    found.extend(self.first(lab, variants, lump.volume).map(|x| x.0));
                } else {
                    // Part of a lump: only the material it must not touch.
                    for v in variants {
                        let mark = lab.mark();
                        let wrong = tool_body(lab, &v, &self.frame).and_then(|t| {
                            let whole = lab.volumes(&t)?;
                            let o = lab.overlaps(&t, &self.body)?;
                            Ok(if self.adds && !partial {
                                whole - o
                            } else if self.adds {
                                0.0
                            } else {
                                o
                            })
                        });
                        if lab.back(mark).is_err() {
                            return (Vec::new(), 1.0);
                        }
                        if wrong.is_ok_and(|w| w < 1e-3 * lump.volume) {
                            found.push(v);
                            break;
                        }
                    }
                }
            }
            if found.len() == lines.len() {
                return (found, 0.0);
            }
        }
        let turned = self.turned(lab, lump, &own);
        if let Some((t, miss)) = &turned
            && *miss < 0.01
        {
            return (vec![t.clone()], 0.0);
        }
        if let Some(t) = self.prism(lab, lump, &own, partial) {
            return (vec![t], 0.0);
        }
        // Most of it is turned: the rest stays plain.
        turned.map_or((Vec::new(), 1.0), |(t, miss)| (vec![t], miss))
    }
}

/// How far trial bodies keep off the faces of the body (mm).
pub const CLEAR: f64 = 1e-3;

/// The base's areas and the shares of material in all of them.
pub fn shares(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    angle: Option<f64>,
    arrangement: &Arrangement,
    known: &[Free<P2>],
) -> Result<Vec<f64>, String> {
    let mut out = Vec::new();
    for (i, area) in arrangement.areas.iter().enumerate() {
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
            .map(|(whole, shared)| shared / whole);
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
