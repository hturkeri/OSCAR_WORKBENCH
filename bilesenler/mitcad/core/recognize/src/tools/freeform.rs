// SPDX-License-Identifier: MIT
//! Lumps with free-form walls: vanes, struts and slots that are no prism
//! of lines and arcs. The lump is made again to be looked at (sections,
//! its stored form), and the tiers are tried from the most parametric to
//! the stored solid.

use std::sync::Arc;

use crate::arrangement::{MERGE, P2, dist};
use crate::curves;
use crate::geom::{LINEAR, Shape, Surface, Vec3, norm, sub};
use crate::lab::Lab;
use crate::plan::base::Base;
use crate::plan::bench::Bench;
use crate::plan::lumps::{Lump, difference};
use crate::plan::profile::{Plane, Profile};

use super::frozen::Frozen;
use super::{Proposal, Recogniser, Tool};

/// A lump made again, alive until the caller's mark is undone.
pub struct Alive {
    pub uid: String,
    /// How many lumps like it there are at its place along and off the
    /// axis: the row it is the seed of.
    pub equal: usize,
    /// The volume of the whole body.
    pub whole: f64,
}

/// Makes the lumps of the bench again and finds the one asked for.
pub fn revive(bench: &Bench, lab: &mut Lab, lump: &Lump) -> Result<Alive, String> {
    let whole = lab.volumes(&bench.body)?;
    let lumps = if bench.adds {
        difference(lab, &bench.body, &bench.base)?
    } else {
        difference(lab, &bench.base, &bench.body)?
    };
    let axis = &bench.frame.axis;
    let like = |l: &Lump| {
        (l.volume - lump.volume).abs() < 2e-4 * lump.volume
            && (l.area - lump.area).abs() < 5e-4 * lump.area
            && dist(axis.sr(l.center), axis.sr(lump.center)) < 5.0 * LINEAR
    };
    let equal = lumps.iter().filter(|l| like(l)).count();
    let uid = lumps
        .iter()
        .filter(|l| like(l))
        .min_by(|a, b| {
            norm(sub(a.center, lump.center)).total_cmp(&norm(sub(b.center, lump.center)))
        })
        .filter(|l| norm(sub(l.center, lump.center)) < 5.0 * LINEAR)
        .map(|l| l.uid.clone())
        .ok_or("the lump did not come again")?;
    Ok(Alive { uid, equal, whole })
}

/// What a plane cuts of a body where that is one closed outline.
pub struct Cut {
    /// The outline's points in order, in the plane's coordinates.
    pub ring: Vec<P2>,
    pub profile: Profile,
    /// Its area and centre of area: the sketch's own where it tells them,
    /// else those of the points.
    pub area: f64,
    pub center: P2,
}

pub fn cut(lab: &mut Lab, body: &str, plane: &Plane) -> Option<Cut> {
    let section = lab.section(body, plane).ok()?;
    if section.curves.len() + section.free.len() > 60 {
        return None;
    }
    let mut rings = curves::loops(&section.curves, &section.free, 10.0 * MERGE);
    if rings.len() != 1 {
        return None;
    }
    let ring = rings.pop()?;
    let (area, center) = curves::ring_measure(&ring);
    let (mut area, mut center) = (area.abs(), center);
    if let Some(r) = section.regions.iter().find(|r| {
        r.loops == 1
            && (r.area - area).abs() < 1e-2 * area
            && dist(r.center, center) < 1e-2 * area.sqrt()
    }) {
        (area, center) = (r.area, r.center);
    }
    let profile = Profile {
        inside: vec![curves::inside_point(&ring)],
        curves: section.curves,
        free: section.free,
    };
    Some(Cut {
        ring,
        profile,
        area,
        center,
    })
}

/// The corners of the boxes of a shape's faces: it reaches no further.
pub fn corners(shape: &Shape) -> impl Iterator<Item = Vec3> + '_ {
    shape.faces.iter().flat_map(|f| {
        (0..8).map(|k| std::array::from_fn(|i| if k >> i & 1 == 0 { f.min[i] } else { f.max[i] }))
    })
}

/// The meridian area the lump lies in: the bench's where it has one, else
/// read from the base.
pub fn kept(bench: &Bench, lab: &mut Lab, lump: &Lump) -> Option<Profile> {
    if bench.ring.inside.is_empty() {
        super::sweep::ring_of(bench, lab, lump)
    } else {
        Some(bench.ring.clone())
    }
}

/// How far a tool's body is from being the lump, by what is measured
/// without a boolean: the largest of the differences in volume, in area
/// and in where the centre is, each as a share. A tool drawn through the
/// lump's own sections has its faces on the lump's, a little beside them,
/// which is where booleans fail; three measures that agree are one body,
/// as the check of the whole body takes it.
pub fn beside(lab: &mut Lab, tool: &Tool, bench: &Bench, lump: &Lump) -> Result<f64, String> {
    let mark = lab.mark();
    let measured = (|| {
        let made = tool.kind().trial(lab, &bench.frame)?;
        let list = lab.bodies()?;
        let (mut volume, mut area, mut moment) = (0.0, 0.0, [0.0; 3]);
        for b in list.iter().filter(|b| made.contains(&b.uid)) {
            volume += b.volume;
            area += b.area;
            for (m, c) in moment.iter_mut().zip(b.center) {
                *m += b.volume * c;
            }
        }
        if volume <= 0.0 {
            return Err("the tool is no body".to_owned());
        }
        let center = moment.map(|m| m / volume);
        crate::convert::trace(&format!(
            "    tool {volume:.4} mm3, {area:.4} mm2 at {center:.4?}; lump {:.4} mm3, {:.4} mm2 at {:.4?}",
            lump.volume, lump.area, lump.center
        ));
        Ok(((volume - lump.volume).abs() / lump.volume)
            .max((area - lump.area).abs() / lump.area)
            .max(norm(sub(center, lump.center)) / lump.volume.cbrt()))
    })();
    lab.back(mark)?;
    measured
}

/// A tool for a lump with free-form walls counts when it is the lump
/// within a thousandth by volume, area and centre, or makes it by the
/// bench's booleans.
pub fn accept(lab: &mut Lab, tool: Tool, bench: &Bench, lump: &Lump) -> Option<(Tool, f64)> {
    let near = beside(lab, &tool, bench, lump);
    crate::convert::trace(&format!(
        "  {}: beside the lump by {near:.3?}",
        tool.kind().stems(bench.adds).0
    ));
    match near {
        Ok(d) if d < 1e-3 => Some((tool, d)),
        Ok(d) if d < 0.05 => {
            let miss = bench.miss(lab, &tool, lump.volume).ok()?;
            crate::convert::trace(&format!("    misses {miss:.6}"));
            (miss < 0.01).then_some((tool, miss))
        }
        _ => None,
    }
}

/// The lump as a stored solid: the seed of a row of at least two.
fn frozen(bench: &Bench, lab: &mut Lab, lump: &Lump, alive: &Alive) -> Option<(Tool, f64)> {
    if alive.equal < 2 {
        return None;
    }
    let brep = lab.freeze(&alive.uid).ok()?;
    let tool = Tool::Frozen(Box::new(Frozen {
        brep: Arc::new(brep),
        center: lump.center,
        faces: lump.shape.faces.len(),
    }));
    let miss = bench.miss(lab, &tool, lump.volume).ok()?;
    crate::convert::trace(&format!("  stored solid: misses {miss:.6}"));
    (miss < 0.01).then_some((tool, miss))
}

/// The section pushed along a line that makes a lump whose prism has a
/// spline in its profile: such a sketch takes no dimensions, a section
/// held and scaled has its chord and thickness as values. None where
/// the profile has no spline, the base is not turned, or no section
/// makes the lump.
pub fn section_for(
    bench: &Bench,
    lab: &mut Lab,
    lump: &Lump,
    own: &[usize],
    profile: &Profile,
) -> Option<(Tool, f64)> {
    let splined = profile
        .free
        .iter()
        .any(|f| matches!(f.shape, curves::Shape::Spline { .. }));
    if !splined {
        return None;
    }
    let mark = lab.mark();
    let found = revive(bench, lab, lump)
        .ok()
        .and_then(|alive| super::sweep::strut(bench, lab, lump, own, &alive));
    lab.back(mark).ok()?;
    found
}

/// Lumps with free-form walls.
pub struct FreeForms;

impl Recogniser for FreeForms {
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Result<Option<Proposal>, String> {
        // A sliver is no free-form wall.
        let free = own.iter().any(|&i| {
            lump.shape.faces[i].surface == Surface::Other && !crate::turned::sliver(&lump.shape, i)
        });
        if partial || !free {
            return Ok(None);
        }
        // A helix, a loft's stations and a stored solid's places are read
        // about the axis of a turned base and kept to a ring about it: on
        // a pushed base only a section pushed along a line is tried (a
        // loft through the cuts of a rounding's strip took a boolean of
        // fifteen seconds to fail).
        let turned = matches!(bench.form, Base::Turned { .. });
        let mark = lab.mark();
        let found = revive(bench, lab, lump).ok().and_then(|alive| {
            let strut = super::sweep::strut(bench, lab, lump, own, &alive);
            if !turned {
                return strut;
            }
            strut
                .or_else(|| super::helix::helix(bench, lab, lump, &alive))
                .or_else(|| super::loft::loft(bench, lab, lump, &alive))
                .or_else(|| frozen(bench, lab, lump, &alive))
        });
        lab.back(mark)?;
        Ok(found.map(|(tool, measured)| Proposal {
            tools: vec![tool],
            miss: 0.0,
            measured,
        }))
    }
}
