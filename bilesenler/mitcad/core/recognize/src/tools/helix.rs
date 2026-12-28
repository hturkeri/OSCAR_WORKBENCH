// SPDX-License-Identifier: MIT
//! Helical vanes and slots: the lump's section in a plane through the
//! axis, moved by a screw motion about the axis and kept between the
//! turned faces. The pitch is measured from where two cross sections lie
//! about the axis; the trial's volume accepts it.

use std::f64::consts::{PI, TAU};

use serde_json::{Value, json};

use crate::arrangement::P2;
use crate::build::{Builder, Labels, positive_angle};
use crate::geom::{Axis, LINEAR, add, mul};
use crate::lab::Lab;
use crate::plan::base::turned_body;
use crate::plan::bench::Bench;
use crate::plan::lumps::Lump;
use crate::plan::profile::{Plane, Profile, tidy};
use crate::turned::Frame;

use super::freeform::{Alive, Cut, accept, corners, cut, kept};
use super::sweep::held;
use super::{Seat, Seeds, Tool, ToolKind};

/// How much longer than the lump the tool is made at each end, as a share
/// of the lump's length: the turned faces end it.
const OVER: f64 = 0.15;

/// A section in a plane through the axis, moved by a screw motion.
#[derive(Debug, Clone)]
pub struct Helix {
    /// The section, as (position along the axis, radius), where the lump
    /// starts: at the angle `angle` about the axis.
    pub profile: Profile,
    pub angle: f64,
    /// The rise of one turn, mm; the turn goes with the axis' direction
    /// like a right-hand screw unless `left`.
    pub pitch: f64,
    pub left: bool,
    /// How far the lump turns over its length, radians.
    pub turn: f64,
    /// How much longer along the axis the tool is made than the lump,
    /// both ends together: its section has to pass the lump's ends
    /// wholly.
    pub over: f64,
    /// The meridian areas it is kept to.
    pub clip: Profile,
    /// Where the section's centre is (position, radius): for the rows'
    /// order.
    pub place: P2,
}

impl Helix {
    /// The plane the section is drawn in, the frame turned by `by`.
    fn plane(&self, frame: &Frame, by: f64) -> Plane {
        frame.turned(self.angle + by).meridian_plane()
    }
    fn revolutions(&self) -> f64 {
        self.turn / TAU + self.over / self.pitch
    }
    fn def(&self, regions: Vec<Value>, axis: &Axis, pitch: Value, revolutions: Value) -> Value {
        json!({"type": "helix", "profiles": regions,
               "axis": {"origin": axis.origin, "direction": axis.dir},
               "pitch": pitch, "revolutions": revolutions, "left_handed": self.left,
               "operation": "new_body"})
    }
}

/// The helix a lump is.
pub fn helix(bench: &Bench, lab: &mut Lab, lump: &Lump, alive: &Alive) -> Option<(Tool, f64)> {
    let frame = &bench.frame;
    let axis = &frame.axis;
    let (lo, hi) = corners(&lump.shape)
        .map(|p| axis.sr(p)[0])
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), s| {
            (l.min(s), h.max(s))
        });
    let long = hi - lo;
    if long < 10.0 * LINEAR {
        return None;
    }
    // Where it lies about the axis at two places along it.
    let mut seen = Vec::new();
    for t in [0.3, 0.7] {
        let s = lo + t * long;
        let plane = Plane {
            origin: axis.at(s),
            x: frame.zero,
            y: frame.side(),
        };
        let Cut {
            area, center: c, ..
        } = cut(lab, &alive.uid, &plane)?;
        seen.push((s, area, c[0].hypot(c[1]), c[1].atan2(c[0])));
    }
    let (a, b) = (seen[0], seen[1]);
    if (a.1 - b.1).abs() > 1e-4 * a.1 || (a.2 - b.2).abs() > 1e-4 * a.2.max(1.0) {
        return None;
    }
    let turned = (b.3 - a.3 + PI).rem_euclid(TAU) - PI;
    if turned.abs() < 1e-5 {
        return None;
    }
    let pitch = TAU * (b.0 - a.0) / turned;
    // Measured to about a millionth: a round value that near is the value.
    let (left, pitch) = (pitch < 0.0, pitch.abs());
    let round = (pitch * 1e3).round() / 1e3;
    let pitch = if (pitch - round).abs() < 3e-6 * pitch {
        round
    } else {
        tidy(pitch)
    };
    let turn = TAU * long / pitch;
    if turn > 1.5 * TAU {
        return None;
    }
    // Its section through the axis where its centre is.
    let about = frame.angle(lump.center);
    let middle = frame.turned(about).meridian_plane();
    let Cut {
        ring,
        profile,
        center: c,
        ..
    } = cut(lab, &alive.uid, &middle)?;
    // Back along the screw until all of the section lies before the lump,
    // and on until all of it lies behind.
    let (first, last) = ring
        .iter()
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
            (l.min(p[0]), h.max(p[0]))
        });
    let rise = lo - OVER * long - last;
    let back = -rise / pitch * TAU;
    let over = 2.0 * OVER * long + last - first;
    let profile = profile.moved(&|p: P2| [p[0] + rise, p[1]]);
    let clip = kept(bench, lab, lump)?;
    let tool = Tool::Helix(Box::new(Helix {
        profile,
        angle: about - if left { -back } else { back },
        pitch,
        left,
        turn,
        over: tidy(over),
        clip,
        place: c,
    }));
    crate::convert::trace(&format!(
        "  helix of pitch {pitch:.4} mm, {:.3} deg",
        turn.to_degrees()
    ));
    accept(lab, tool, bench, lump)
}

impl ToolKind for Helix {
    fn stems(&self, adds: bool) -> (&'static str, &'static str) {
        if adds {
            ("helical vane", "Vane")
        } else {
            ("helical slot", "Slot")
        }
    }
    fn cost(&self) -> usize {
        3
    }
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String> {
        let p = lab.feature("", self.plane(frame, 0.0).fixed())?;
        let sketch = lab.feature(
            "",
            json!({"type": "sketch", "plane": p, "entities": held(&self.profile)}),
        )?;
        let regions = lab.regions(&sketch, &self.profile.inside)?;
        let def = self.def(
            regions,
            &frame.axis,
            json!(self.pitch),
            json!(self.revolutions()),
        );
        let body = format!("{}.b0", lab.feature("", def)?);
        let ring = turned_body(lab, frame, &self.clip, None)?;
        lab.feature(
            "",
            json!({"type": "combine", "target": body, "tools": ring, "operation": "intersect"}),
        )?;
        Ok(vec![body])
    }
    fn place(&self, _axis: &Axis) -> P2 {
        self.place
    }
    fn tier(&self) -> &'static str {
        "section"
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        _shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        let (name, frame) = (seat.label, seat.frame);
        let axis = &frame.axis;
        let angle = b.angle(
            &format!("{name}_Angle"),
            positive_angle(self.angle + seat.first),
            "where its section is drawn about the axis",
        )?;
        let (uid, plane) = b.turned_plane(name, frame, &angle, None)?;
        // The section in the sketch's coordinates.
        let place = self.plane(frame, seat.first);
        let map = |p: P2| {
            plane.to(add(
                place.origin,
                add(mul(place.x, p[0]), mul(place.y, p[1])),
            ))
        };
        let profile = self.profile.moved(&map);
        let sketch = b.feature(
            &format!("{name} section"),
            json!({"type": "sketch", "plane": uid, "entities": held(&profile)}),
        )?;
        let regions = b.lab.regions(&sketch, &profile.inside)?;
        let pitch = b.length(
            &format!("{name}_Pitch"),
            self.pitch,
            &format!(
                "the rise of one whole turn; the helix angle at the radius r is atan(2 pi r / pitch), {} deg at {} mm",
                tidy((TAU * self.place[1] / self.pitch).atan().to_degrees()),
                tidy(self.place[1])
            ),
        )?;
        let turn = b.angle(
            &format!("{name}_Turn"),
            self.turn,
            "how far it turns about the axis over its length",
        )?;
        let def = self.def(
            regions,
            axis,
            json!(pitch),
            json!(format!("{turn} / 360 deg + {} mm / {pitch}", self.over)),
        );
        let tool = format!("{}.b0", b.feature(name, def)?);
        // Longer than the lump at both ends: kept to the ring it is in.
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
