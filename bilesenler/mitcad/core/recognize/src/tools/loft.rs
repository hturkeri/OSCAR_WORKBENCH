// SPDX-License-Identifier: MIT
//! Twisted vanes: a loft through sections of the lump cut at several
//! places along the radial line through it, run on past both ends and
//! kept between the turned faces. The sections are drawn alike first
//! (`alike`): each cut's outline parted at its corners, every free piece
//! one cubic spline through points at equal steps of its length, so that
//! the loft, which matches sections by their curves' parameters, relates
//! the points that belong together; past the ends each point goes on
//! along the parabola through its three nearest sections. Where the cuts
//! have no such pieces in common, the cuts as the kernel gave them, the
//! last step of twist, shift and size repeated (`as_cut`). It is near
//! the lump, not the lump: it counts only when the measured difference
//! is small against the whole body, else the lump stays a stored solid.

use serde_json::json;

use crate::arrangement::{Curve, P2, dist};
use crate::build::{Builder, Labels, degrees, positive_angle};
use crate::curves;
use crate::geom::{Axis, LINEAR, Vec3, add, cross, dot, mul, norm, sub, unit};
use crate::lab::Lab;
use crate::plan::base::turned_body;
use crate::plan::bench::Bench;
use crate::plan::lumps::Lump;
use crate::plan::profile::{Plane, Profile, tidy};
use crate::turned::Frame;

use super::freeform::{Alive, Cut, beside, corners, cut, kept};
use super::sweep::held;
use super::{Seat, Seeds, Tool, ToolKind};

/// A section of a loft.
#[derive(Debug, Clone)]
pub struct Station {
    /// How far from the axis its plane is.
    pub at: f64,
    /// In the plane's coordinates: along the axis, and across it and the
    /// radial line.
    pub profile: Profile,
    /// Cut of the lump; else made from the next one, past the lump's end.
    pub cut: bool,
    /// The chord's angle from the axis' direction, and its length.
    pub stagger: f64,
    pub chord: f64,
}

/// A loft through sections on planes square to a radial line.
#[derive(Debug, Clone)]
pub struct Loft {
    /// A point of the axis and the radial line the planes are square to.
    pub origin: Vec3,
    pub out: Vec3,
    pub stations: Vec<Station>,
    pub clip: Profile,
    /// The share of the lump the trial found beside it.
    pub near: f64,
}

impl Loft {
    fn plane(&self, frame: &Frame, by: f64, at: f64) -> Plane {
        let a = frame.axis.dir;
        let out = crate::geom::turn(self.out, a, by);
        Plane {
            origin: add(self.origin, mul(out, at)),
            x: a,
            y: cross(out, a),
        }
    }
}

/// One outline as the next step of what led from `before` to `last`: the
/// same turn about the centre, shift of the centre and change of size,
/// `far` times as much.
fn onward(last: &Cut, before: &Cut, far: f64) -> (Profile, Vec<P2>) {
    let chord = |c: &Cut| {
        let ends = curves::chord(&c.ring);
        (curves::chord_angle(ends), dist(ends.0, ends.1))
    };
    let ((a1, l1), (a0, l0)) = (chord(last), chord(before));
    let turn = {
        use std::f64::consts::{FRAC_PI_2, PI};
        ((a1 - a0 + FRAC_PI_2).rem_euclid(PI) - FRAC_PI_2) * far
    };
    // Arcs keep their radius when moved: sections with arcs keep their
    // size.
    let arcs = last
        .profile
        .curves
        .iter()
        .any(|c| matches!(c.curve, Curve::Arc { .. }));
    let size = if arcs || l0 <= 0.0 {
        1.0
    } else {
        (l1 / l0).powf(far)
    };
    let (c1, c0) = (last.center, before.center);
    let to = [c1[0] + (c1[0] - c0[0]) * far, c1[1] + (c1[1] - c0[1]) * far];
    let (s, c) = turn.sin_cos();
    let map = move |p: P2| {
        let v = [(p[0] - c1[0]) * size, (p[1] - c1[1]) * size];
        [to[0] + v[0] * c - v[1] * s, to[1] + v[0] * s + v[1] * c]
    };
    (
        last.profile.moved(&map),
        last.ring.iter().map(|p| map(*p)).collect(),
    )
}

fn station(at: f64, profile: Profile, ring: &[P2], cut: bool) -> Station {
    let ends = curves::chord(ring);
    Station {
        at,
        profile,
        cut,
        stagger: curves::chord_angle(ends),
        chord: dist(ends.0, ends.1),
    }
}

/// The loft a lump is near.
pub fn loft(bench: &Bench, lab: &mut Lab, lump: &Lump, alive: &Alive) -> Option<(Tool, f64)> {
    let frame = &bench.frame;
    let axis = &frame.axis;
    let origin = axis.at(axis.sr(lump.center)[0]);
    let out = sub(lump.center, origin);
    if norm(out) < 10.0 * LINEAR {
        return None;
    }
    let out = unit(out);
    let (lo, hi) = corners(&lump.shape)
        .map(|p| dot(sub(p, origin), out))
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
            (l.min(t), h.max(t))
        });
    let long = hi - lo;
    if long < 10.0 * LINEAR {
        return None;
    }
    let plane = |at: f64| Plane {
        origin: add(origin, mul(out, at)),
        x: axis.dir,
        y: cross(out, axis.dir),
    };
    // Whole sections: where the plane cuts the lump and none of the faces
    // its ends lie on, the outline has the fewest curves.
    const TRIED: usize = 9;
    let mut cuts: Vec<(f64, Cut)> = Vec::new();
    for k in 0..TRIED {
        let at = lo + long * (k as f64 + 0.5) / TRIED as f64;
        if let Some(c) = cut(lab, &alive.uid, &plane(at)) {
            cuts.push((at, c));
        }
    }
    let fewest = cuts.iter().map(|c| c.1.profile.len()).min()?;
    cuts.retain(|c| c.1.profile.len() == fewest);
    if cuts.len() < 3 {
        return None;
    }
    let clip = kept(bench, lab, lump)?;
    let m = 0.1 * long;
    let ends = ((lo - m).max(0.05 * cuts[0].0), hi + m);
    // First through sections drawn alike (`matched`), which is what
    // makes a loft's points follow the vane; else through the cuts as
    // the kernel gave them.
    let mut best: Option<(Loft, f64)> = None;
    for stations in [alike(&cuts, ends), Some(as_cut(&cuts, ends))]
        .into_iter()
        .flatten()
    {
        let mut made = Loft {
            origin,
            out,
            stations,
            clip: clip.clone(),
            near: 0.0,
        };
        let tool = Tool::Loft(Box::new(made.clone()));
        let near = beside(lab, &tool, bench, lump);
        crate::convert::trace(&format!(
            "  loft through {} sections: beside the lump by {near:.6?}",
            made.stations.len()
        ));
        let Ok(near) = near else { continue };
        // All of the row's lumps together must stay within what a body
        // may differ and be called made: else the stored solid is the
        // better seed.
        let share = near * lump.volume * alive.equal as f64 / alive.whole;
        crate::convert::trace(&format!(
            "    {near:.3e} of {} lumps: {share:.3e} of the body",
            alive.equal
        ));
        if share <= 5e-5 && best.as_ref().is_none_or(|b| near < b.1) {
            made.near = near;
            best = Some((made, near));
            break;
        }
    }
    best.map(|(made, near)| (Tool::Loft(Box::new(made)), near))
}

/// The stations of the cuts as the kernel gave them, and one past each
/// end: the last step of twist, shift and size repeated.
fn as_cut(cuts: &[(f64, Cut)], (below, above): (f64, f64)) -> Vec<Station> {
    let mut stations = Vec::new();
    let (first, second) = (&cuts[0], &cuts[1]);
    if below < first.0 - 10.0 * LINEAR {
        let far = (first.0 - below) / (second.0 - first.0);
        let (profile, ring) = onward(&first.1, &second.1, far);
        stations.push(station(below, profile, &ring, false));
    }
    for (at, c) in cuts {
        stations.push(station(*at, c.profile.clone(), &c.ring, true));
    }
    let (last, before) = (&cuts[cuts.len() - 1], &cuts[cuts.len() - 2]);
    let far = (above - last.0) / (last.0 - before.0);
    let (profile, ring) = onward(&last.1, &before.1, far);
    stations.push(station(above, profile, &ring, false));
    stations
}

/// How many steps a free piece of a section is drawn through, and how
/// many points along a curve of a cut the steps are measured on.
const STEPS: usize = 256;
const DENSE: usize = 4096;

/// A cut's outline as pieces every section of the vane has alike: a
/// straight piece its two ends, a free piece points at the same shares
/// of its way (`curves::resample`). The kernel gives each cut splines of
/// its own degree and knots, and a loft matches sections by their
/// curves' parameters: through such cuts it does not come nearer the
/// vane with more of them.
fn matched(cut: &Cut) -> Option<Vec<Vec<P2>>> {
    // The outline's points as read are too few for a leading edge.
    let free: Vec<_> = cut.profile.free.iter().map(|f| f.dense(DENSE)).collect();
    let mut rings = curves::loops(&cut.profile.curves, &free, 10.0 * crate::arrangement::MERGE);
    if rings.len() != 1 {
        return None;
    }
    let parts = curves::pieces(&rings.pop()?);
    if parts.is_empty() {
        return None;
    }
    Some(
        parts
            .into_iter()
            .map(|p| {
                if p.len() < STEPS / 2 || curves::straight(&p) {
                    vec![p[0], p[p.len() - 1]]
                } else {
                    curves::resample(&p, STEPS)
                }
            })
            .collect(),
    )
}

/// The outline through matched pieces, and its points in order.
fn drawn(pieces: &[Vec<P2>]) -> Option<(Profile, Vec<P2>)> {
    let (mut lines, mut free, mut ring) = (Vec::new(), Vec::new(), Vec::new());
    for piece in pieces {
        if piece.len() == 2 {
            lines.push(crate::arrangement::Segment::line(piece[0], piece[1]));
        } else {
            free.push(curves::through_points(piece)?);
        }
        ring.extend_from_slice(&piece[..piece.len() - 1]);
    }
    let profile = Profile {
        curves: lines,
        free,
        inside: vec![curves::inside_point(&ring)],
    };
    Some((profile, ring))
}

/// Matched pieces at `at`, each point on the parabola through the points
/// that match it in three sections.
fn beyond(at: f64, known: [(f64, &Vec<Vec<P2>>); 3]) -> Vec<Vec<P2>> {
    let weight = |j: usize| -> f64 {
        (0..3)
            .filter(|&k| k != j)
            .map(|k| (at - known[k].0) / (known[j].0 - known[k].0))
            .product()
    };
    let w = [weight(0), weight(1), weight(2)];
    (0..known[0].1.len())
        .map(|piece| {
            (0..known[0].1[piece].len())
                .map(|i| {
                    let mut p = [0.0, 0.0];
                    for (j, w) in w.iter().enumerate() {
                        let q = known[j].1[piece][i];
                        p = [p[0] + w * q[0], p[1] + w * q[1]];
                    }
                    p
                })
                .collect()
        })
        .collect()
}

/// The stations of cuts drawn alike, where every cut has the same pieces,
/// and one past each end where the vane's points go on to.
fn alike(cuts: &[(f64, Cut)], (below, above): (f64, f64)) -> Option<Vec<Station>> {
    let form = |p: &Vec<Vec<P2>>| p.iter().map(Vec::len).collect::<Vec<_>>();
    let all: Vec<Option<Vec<Vec<P2>>>> = cuts.iter().map(|c| matched(&c.1)).collect();
    // The pieces most cuts have: one that has others is cut where the
    // vane ends (a corner of it is on the wall) and is left out.
    let forms: Vec<Vec<usize>> = all.iter().flatten().map(form).collect();
    let most = forms
        .iter()
        .max_by_key(|f| forms.iter().filter(|g| g == f).count())?
        .clone();
    #[allow(clippy::type_complexity)]
    let (cuts, pieces): (Vec<&(f64, Cut)>, Vec<Vec<Vec<P2>>>) = cuts
        .iter()
        .zip(all)
        .filter_map(|(c, p)| p.filter(|p| form(p) == most).map(|p| (c, p)))
        .unzip();
    if cuts.len() < 3 {
        crate::convert::trace(&format!("    the cuts' outlines are not alike: {forms:?}"));
        return None;
    }
    let n = cuts.len();
    let k = ((n - 1) / 4).max(1);
    let three = |i: [usize; 3]| i.map(|i| (cuts[i].0, &pieces[i]));
    let mut stations = Vec::new();
    let mut push = |at: f64, pieces: &[Vec<P2>], cut: bool| -> Option<()> {
        let (profile, ring) = drawn(pieces)?;
        stations.push(station(at, profile, &ring, cut));
        Some(())
    };
    if below < cuts[0].0 - 10.0 * LINEAR {
        push(below, &beyond(below, three([0, k, 2 * k])), false)?;
    }
    for (c, p) in cuts.iter().zip(&pieces) {
        push(c.0, p, true)?;
    }
    push(
        above,
        &beyond(above, three([n - 1 - 2 * k, n - 1 - k, n - 1])),
        false,
    )?;
    Some(stations)
}

impl ToolKind for Loft {
    fn stems(&self, adds: bool) -> (&'static str, &'static str) {
        if adds {
            ("lofted vane", "Vane")
        } else {
            ("lofted slot", "Slot")
        }
    }
    fn cost(&self) -> usize {
        2 * self.stations.len()
    }
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String> {
        let mut sections = Vec::new();
        for s in &self.stations {
            let p = lab.feature("", self.plane(frame, 0.0, s.at).fixed())?;
            let sketch = lab.feature(
                "",
                json!({"type": "sketch", "plane": p, "entities": held(&s.profile)}),
            )?;
            let mut region = lab.regions(&sketch, &s.profile.inside)?.swap_remove(0);
            region["type"] = json!("profile");
            sections.push(region);
        }
        let body = format!(
            "{}.b0",
            lab.feature(
                "",
                json!({"type": "loft", "sections": sections, "operation": "new_body"}),
            )?
        );
        let ring = turned_body(lab, frame, &self.clip, None)?;
        lab.feature(
            "",
            json!({"type": "combine", "target": body, "tools": ring, "operation": "intersect"}),
        )?;
        Ok(vec![body])
    }
    fn place(&self, axis: &Axis) -> P2 {
        let n = self.stations.len();
        let middle = 0.5 * (self.stations[0].at + self.stations[n - 1].at);
        axis.sr(add(self.origin, mul(self.out, middle)))
    }
    fn tier(&self) -> &'static str {
        "approximate"
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        _shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        let (name, frame) = (seat.label, seat.frame);
        let axis = &frame.axis;
        let out = crate::geom::turn(self.out, axis.dir, seat.first);
        let zero = Plane {
            origin: axis.origin,
            x: axis.dir,
            y: cross(frame.zero, axis.dir),
        };
        let zero = b.feature(&format!("{name} zero plane"), zero.fixed())?;
        let angle = b.angle(
            &format!("{name}_Angle"),
            positive_angle(frame.angle(add(axis.origin, out))),
            "where its radial line is about the axis",
        )?;
        let through = b.feature(
            &format!("{name} plane"),
            json!({"type": "construction_plane", "definition": {"type": "angle", "plane": zero, "angle": angle,
                "line": {"origin": axis.origin, "direction": axis.dir}}}),
        )?;
        let datum = b.datum(&through)?;
        if dot(datum.normal(), out) < 1.0 - 1e-6 {
            return Err("the sketch plane does not face along the radial line".to_owned());
        }
        let (first, last) = (&self.stations[0], &self.stations[self.stations.len() - 1]);
        let mut sections = Vec::new();
        for (k, s) in self.stations.iter().enumerate() {
            let what = if s.cut {
                "a section of the vane"
            } else {
                "a section past the vane's end, the next one run on"
            };
            let at = b.length(
                &format!("{name}_S{}", k + 1),
                s.at,
                &format!(
                    "how far from the axis {what} is; its chord is {} mm at {} deg from the axis' direction",
                    tidy(s.chord),
                    degrees(s.stagger)
                ),
            )?;
            let uid = b.feature(
                &format!("{name} plane {}", k + 1),
                json!({"type": "construction_plane", "definition": {"type": "offset", "plane": through, "distance": at}}),
            )?;
            // The section in the sketch's coordinates.
            let place = self.plane(frame, seat.first, s.at);
            let map = |p: P2| {
                datum.to(add(
                    place.origin,
                    add(mul(place.x, p[0]), mul(place.y, p[1])),
                ))
            };
            let profile = s.profile.moved(&map);
            let sketch = b.feature(
                &format!("{name} section {}", k + 1),
                json!({"type": "sketch", "plane": uid, "entities": held(&profile)}),
            )?;
            let mut region = b.lab.regions(&sketch, &profile.inside)?.swap_remove(0);
            region["type"] = json!("profile");
            sections.push(region);
        }
        // What the sections tell of the vane, hub to tip.
        use std::f64::consts::{FRAC_PI_2, PI};
        let twist = (last.stagger - first.stagger + FRAC_PI_2).rem_euclid(PI) - FRAC_PI_2;
        crate::convert::trace(&format!(
            "  {name}: twist {} deg over {} mm",
            degrees(twist),
            tidy(last.at - first.at)
        ));
        let tool = format!(
            "{}.b0",
            b.feature(
                name,
                json!({"type": "loft", "sections": sections, "operation": "new_body"}),
            )?
        );
        let meridian = b.meridian(frame)?;
        let names = [
            format!("{name}_Ring_X"),
            format!("{name}_Ring_R"),
            format!("{name}_Ring_Round"),
        ];
        let labels = Labels {
            along: &names[0],
            away: &names[1],
            radius: &names[2],
        };
        let sketch = b.profile_sketch(
            &format!("{name} ring"),
            &meridian,
            &self.clip,
            [0.0, 0.0],
            &labels,
            false,
        )?;
        let regions = b.lab.regions(&sketch, &self.clip.inside)?;
        b.feature(
            &format!("{name} ends"),
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"}, "operation": "intersect",
                   "participants": [tool],
                   "axis": {"origin": axis.origin, "direction": axis.dir}}),
        )?;
        Ok(Seeds {
            uids: vec![tool],
            bodies: true,
        })
    }
}
