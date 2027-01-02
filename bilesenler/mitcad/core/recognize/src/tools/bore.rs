// SPDX-License-Identifier: MIT
//! Stepped holes: cylinders and cones about one line, a profile turned
//! about it whose values have the names of a hole's: counterbores and spot
//! faces, countersinks, flared (fan-shaped) exits, blind holes with a flat
//! or a pointed bottom.

use serde_json::json;

use crate::arrangement::{P2, Segment};
use crate::build::Builder;
use crate::geom::{Axis, Face, LINEAR, Surface, Vec3, add, dot, mul, sub};
use crate::lab::Lab;
use crate::plan::base::turned_body;
use crate::plan::bench::Bench;
use crate::plan::lumps::Lump;
use crate::plan::profile::{Profile, tidy};
use crate::turned::{Frame, face_samples};

use super::hole::{Hole, crossings};
use super::{Facts, Proposal, Recogniser, Seat, Seeds, Tool, ToolKind};

/// What a stepped hole is, from where it goes in.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Form {
    /// The bore alone: a blind hole.
    Plain,
    /// A wider cylinder of the diameter, that deep: a counterbore or a
    /// spot face.
    Counterbore { diameter: f64, depth: f64 },
    /// A cone of the full angle, the diameter where the line goes in.
    Countersink { diameter: f64, angle: f64 },
    /// A counterbore whose floor is a cone of the full angle.
    Counterdrill {
        diameter: f64,
        depth: f64,
        angle: f64,
    },
    /// The bore opening as a cone of the half angle over the length along
    /// the line: a fan-shaped (diffuser) hole.
    Fan { angle: f64, length: f64 },
}

/// How the bore ends.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Bottom {
    /// Out of the wall's other side, the tool that far past where the line
    /// leaves it.
    Through { at: f64, past: f64 },
    /// Flat, that deep.
    Flat { depth: f64 },
    /// A drill's point of the full angle below the depth.
    Point { depth: f64, angle: f64 },
}

/// A stepped hole.
#[derive(Debug, Clone)]
pub struct Bore {
    /// Its line, the bore's diameter and how far the tool reaches.
    pub line: Hole,
    /// Where along the line it goes into the wall, and which way (1 or -1
    /// along the line's direction).
    pub entry: f64,
    pub inward: f64,
    /// How far the tool reaches out of the wall there.
    pub before: f64,
    /// How deep the point is that `_X` names: half way through the wall
    /// for a hole that goes through, else where it goes in.
    pub datum: f64,
    pub form: Form,
    pub bottom: Bottom,
    /// Adds material: a pin with a flat top.
    pub pin: bool,
    /// The volume it takes away, where a trial measured that it does so
    /// from the wall's face on without reaching out of it: then MitCad's
    /// own hole feature makes it, where the hole is along the axis.
    pub drilled: Option<f64>,
}

/// A value and the expression that gives it.
#[derive(Debug, Clone)]
pub struct Ex {
    pub v: f64,
    pub s: String,
}

impl Ex {
    pub fn mm(v: f64) -> Self {
        Self {
            v,
            s: format!("{} mm", tidy(v)),
        }
    }
    pub fn named(name: &str, v: f64) -> Self {
        Self {
            v,
            s: name.to_owned(),
        }
    }
    pub fn plus(&self, o: &Ex) -> Self {
        Self {
            v: self.v + o.v,
            s: format!("({} + {})", self.s, o.s),
        }
    }
    pub fn minus(&self, o: &Ex) -> Self {
        Self {
            v: self.v - o.v,
            s: format!("({} - {})", self.s, o.s),
        }
    }
    pub fn half(&self) -> Self {
        Self {
            v: 0.5 * self.v,
            s: format!("{} / 2", self.s),
        }
    }
    /// Times the tangent of half an angle.
    pub fn tan_half(&self, angle: &Ex) -> Self {
        Self {
            v: self.v * (0.5 * angle.v).tan(),
            s: format!("{} * tan({} / 2)", self.s, angle.s),
        }
    }
    pub fn over_tan_half(&self, angle: &Ex) -> Self {
        Self {
            v: self.v / (0.5 * angle.v).tan(),
            s: format!("{} / tan({} / 2)", self.s, angle.s),
        }
    }
    pub fn tan(&self, angle: &Ex) -> Self {
        Self {
            v: self.v * angle.v.tan(),
            s: format!("{} * tan({})", self.s, angle.s),
        }
    }
}

/// The values of a bore that are parameters: the stem of each one's name,
/// whether it is an angle, what it is, and its value.
pub type Value = (&'static str, bool, &'static str, f64);

impl Bore {
    pub fn values(&self) -> Vec<Value> {
        let mut out = vec![("D", false, "diameter", self.line.diameter)];
        match self.form {
            Form::Plain => {}
            Form::Counterbore { diameter, depth } => {
                out.push(("CBore_D", false, "diameter of the counterbore", diameter));
                out.push(("CBore_H", false, "depth of the counterbore", depth));
            }
            Form::Countersink { diameter, angle } => {
                out.push((
                    "CSink_D",
                    false,
                    "diameter of the countersink where the hole goes in",
                    diameter,
                ));
                out.push(("CSink_Angle", true, "of the countersink's cone", angle));
            }
            Form::Counterdrill {
                diameter,
                depth,
                angle,
            } => {
                out.push(("CBore_D", false, "diameter of the counterbore", diameter));
                out.push(("CBore_H", false, "depth of the counterbore", depth));
                out.push(("CDrill_Angle", true, "of the cone below it", angle));
            }
            Form::Fan { angle, length } => {
                out.push((
                    "Fan_Angle",
                    true,
                    "half angle of the flare about the hole's line",
                    angle,
                ));
                out.push((
                    "Fan_L",
                    false,
                    "how far along the hole the flare goes",
                    length,
                ));
            }
        }
        match self.bottom {
            Bottom::Through { .. } => {}
            Bottom::Flat { depth } if self.pin => out.push(("H", false, "height", depth)),
            Bottom::Flat { depth } => out.push(("Depth", false, "depth", depth)),
            Bottom::Point { depth, angle } => {
                out.push(("Depth", false, "depth to the point's shoulder", depth));
                out.push(("Tip_Angle", true, "of the drill's point", angle));
            }
        }
        out
    }

    /// The outline from the line out and back to it: how deep from where
    /// the hole goes in, and how far off the line. `p` are the values of
    /// [`Bore::values`], in that order.
    pub fn outline(&self, p: &[Ex]) -> Vec<[Ex; 2]> {
        let d = &p[0];
        let r = d.half();
        let zero = Ex::mm(0.0);
        let start = Ex::mm(-self.before);
        let before = Ex::mm(self.before);
        let mut out: Vec<[Ex; 2]> = Vec::new();
        let rest = match self.form {
            Form::Plain => {
                out.push([start.clone(), zero.clone()]);
                out.push([start, r.clone()]);
                1
            }
            Form::Counterbore { .. } => {
                let wide = p[1].half();
                out.push([start.clone(), zero.clone()]);
                out.push([start, wide.clone()]);
                out.push([p[2].clone(), wide]);
                out.push([p[2].clone(), r.clone()]);
                3
            }
            Form::Countersink { .. } => {
                let wide = p[1].half();
                out.push([start.clone(), zero.clone()]);
                out.push([start, wide.plus(&before.tan_half(&p[2]))]);
                out.push([wide.minus(&r).over_tan_half(&p[2]), r.clone()]);
                3
            }
            Form::Counterdrill { .. } => {
                let wide = p[1].half();
                out.push([start.clone(), zero.clone()]);
                out.push([start, wide.clone()]);
                out.push([p[2].clone(), wide.clone()]);
                out.push([p[2].plus(&wide.minus(&r).over_tan_half(&p[3])), r.clone()]);
                4
            }
            Form::Fan { .. } => {
                out.push([start.clone(), zero.clone()]);
                out.push([start, r.plus(&p[2].plus(&before).tan(&p[1]))]);
                out.push([p[2].clone(), r.clone()]);
                3
            }
        };
        match self.bottom {
            Bottom::Through { at, past } => {
                let end = Ex::mm(at + past);
                out.push([end.clone(), r]);
                out.push([end, zero]);
            }
            Bottom::Flat { .. } => {
                out.push([p[rest].clone(), r]);
                out.push([p[rest].clone(), zero]);
            }
            Bottom::Point { .. } => {
                out.push([p[rest].clone(), r.clone()]);
                out.push([p[rest].plus(&r.over_tan_half(&p[rest + 1])), zero]);
            }
        }
        out
    }

    /// Whether MitCad's hole feature has this form: along the axis, from a
    /// face square to it, no flare.
    pub fn drills(&self) -> bool {
        self.line.dir[1].abs() < crate::geom::ANGULAR
            && !self.pin
            && !matches!(self.form, Form::Fan { .. })
    }

    /// The bore as a hole feature on a plane across the axis where it goes
    /// in: its point at `_R` and `_Angle`, its kind and depth the bore's
    /// values. An error where the feature does not take away the volume
    /// the trial measured.
    fn drill(
        &self,
        b: &mut Builder,
        seat: &Seat,
        shared: &[String],
        angle: (f64, &str),
        takes: f64,
    ) -> Result<Seeds, String> {
        let name = seat.name;
        let frame = seat.frame;
        let values = self.values();
        let named = |stem: &str| -> Result<String, String> {
            let k = values
                .iter()
                .position(|v| v.0 == stem)
                .ok_or_else(|| format!("no {stem}"))?;
            Ok(if k == 0 {
                shared[0].clone()
            } else {
                shared[6 + k].clone()
            })
        };
        let at = frame.axis.at(self.line.at(self.entry)[0]);
        let face = crate::plan::profile::Plane {
            origin: at,
            x: frame.zero,
            y: frame.side(),
        };
        let uid = b.feature(&format!("{name} face plane"), face.fixed())?;
        let datum = b.datum(&uid)?;
        // The sketch's own directions of the frame's zero and side.
        let o = datum.to(at);
        let way = |d: Vec3| {
            let p = datum.to(add(at, d));
            [tidy(p[0] - o[0]), tidy(p[1] - o[1])]
        };
        let (ex, ey) = (way(frame.zero), way(frame.side()));
        let (r, a) = (&shared[1], angle.1);
        let radius = self.line.foot[1];
        let spot = [
            o[0] + radius * (ex[0] * angle.0.cos() + ey[0] * angle.0.sin()),
            o[1] + radius * (ex[1] * angle.0.cos() + ey[1] * angle.0.sin()),
        ];
        let dims: Vec<serde_json::Value> = ["horizontal_distance", "vertical_distance"]
            .iter()
            .enumerate()
            .map(|(k, kind)| {
                json!({"id": format!("k{}", k + 1), "type": kind, "a": "p1", "b": "p2", "signed": true,
                       "value": format!("{r} * ({} * cos({a}) + {} * sin({a}))", ex[k], ey[k])})
            })
            .collect();
        let sketch = b.feature(
            &format!("{name} point"),
            json!({"type": "sketch", "plane": uid, "entities": [
                {"id": "p1", "type": "point", "at": o, "fixed": true},
                {"id": "p2", "type": "point", "at": spot}], "dimensions": dims}),
        )?;
        let mut def = json!({"type": "hole",
            "placement": {"type": "sketch_points", "sketch": sketch, "points": ["p2"]},
            "diameter": shared[0], "participants": b.pieces});
        match self.form {
            Form::Plain => {}
            Form::Counterbore { .. } => {
                def["kind"] = json!({"type": "counterbore", "diameter": named("CBore_D")?,
                                     "depth": named("CBore_H")?});
            }
            Form::Countersink { .. } => {
                def["kind"] = json!({"type": "countersink", "diameter": named("CSink_D")?,
                                     "angle": named("CSink_Angle")?});
            }
            Form::Counterdrill { .. } => {
                def["kind"] = json!({"type": "counterdrill", "diameter": named("CBore_D")?,
                                     "depth": named("CBore_H")?, "angle": named("CDrill_Angle")?});
            }
            Form::Fan { .. } => return Err("a flare is no hole feature".to_owned()),
        }
        match self.bottom {
            Bottom::Through { at, past } => {
                def["extent"] =
                    json!({"type": "distance", "depth": format!("{} mm", tidy(at + past))});
                def["flat"] = json!(true);
            }
            Bottom::Flat { .. } => {
                def["extent"] = json!({"type": "distance", "depth": named("Depth")?});
                def["flat"] = json!(true);
            }
            Bottom::Point { .. } => {
                def["extent"] = json!({"type": "distance", "depth": named("Depth")?});
                def["tip_angle"] = json!(named("Tip_Angle")?);
            }
        }
        // It goes against the plane's normal unless told to turn round.
        let inward = mul(frame.axis.dir, self.inward * self.line.dir[0]);
        if dot(datum.normal(), inward) > 0.0 {
            def["flip"] = json!(true);
        }
        let before = b.lab.volumes(&b.pieces)?;
        let hole = b.feature(name, def)?;
        let after = b.lab.volumes(&b.pieces)?;
        if (before - after - takes).abs() > 1e-3 * takes {
            return Err(format!(
                "the hole feature takes {:.4} mm3, not {takes:.4}",
                before - after
            ));
        }
        Ok(Seeds {
            uids: vec![hole],
            bodies: false,
        })
    }

    /// The outline in numbers.
    pub fn points(&self) -> Vec<P2> {
        let p: Vec<Ex> = self.values().iter().map(|v| Ex::mm(v.3)).collect();
        self.outline(&p).iter().map(|q| [q[0].v, q[1].v]).collect()
    }

    /// The outline is one a body can be turned from: it goes on inward and
    /// keeps off the line between its ends.
    pub fn sound(&self) -> bool {
        let q = self.points();
        let n = q.len();
        q.windows(2).all(|w| w[1][0] >= w[0][0] - 1e-9)
            && q[n - 1][0] - q[0][0] > LINEAR
            && q[1..n - 1].iter().all(|p| p[1] > LINEAR)
            && q.iter().all(|p| p[0].is_finite() && p[1].is_finite())
    }
}

impl ToolKind for Bore {
    fn stems(&self, adds: bool) -> (&'static str, &'static str) {
        if adds {
            return ("round pin", "Pin");
        }
        let text = match (self.form, self.bottom) {
            (Form::Plain, _) => "blind hole",
            (Form::Counterbore { .. }, _) => "counterbored hole",
            (Form::Countersink { .. }, _) => "countersunk hole",
            (Form::Counterdrill { .. }, _) => "counterdrilled hole",
            (Form::Fan { .. }, _) => "fan-shaped hole",
        };
        (text, "Hole")
    }
    fn cost(&self) -> usize {
        2
    }
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String> {
        let (o, d) = self.line.line(frame);
        // The line as an axis whose positions are depths.
        let axis = Axis {
            origin: add(o, mul(d, self.entry)),
            dir: mul(d, self.inward),
        };
        let q = self.points();
        let n = q.len();
        let curves = (0..n)
            .map(|i| Segment::line(q[i], q[(i + 1) % n]))
            .collect();
        let inside = [0.5 * (q[n - 2][0] + q[n - 3][0]), 0.25 * self.line.diameter];
        let profile = Profile {
            curves,
            inside: vec![inside],
            ..Profile::default()
        };
        turned_body(lab, &Frame::new(axis), &profile, None)
    }
    fn place(&self, _axis: &Axis) -> P2 {
        self.line.at(self.entry + self.inward * self.datum)
    }
    fn walls(&self, adds: bool) -> bool {
        self.line.walls(adds)
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        let lead = self
            .line
            .lead(self.line.at(self.entry + self.inward * self.datum));
        let (a, angle) = super::hole::first_angle(b, seat, self.line.angle + lead)?;
        let line = Hole {
            angle: a - lead,
            ..self.line
        };
        let name = seat.name;
        let values = self.values();
        // What the runs share: the line's values, then the bore's.
        let reference = line.at(self.entry + self.inward * self.datum);
        if shared.is_empty() {
            b.line_values(name, &line, reference, shared, values[0].3)?;
            for v in &values[1..] {
                let n = format!("{name}_{}", v.0);
                shared.push(if v.1 {
                    b.angle(&n, v.3, v.2)?
                } else {
                    b.length(&n, v.3, v.2)?
                });
            }
        }
        if let Some(takes) = self.drilled.filter(|_| self.drills()) {
            // MitCad's own hole where it makes the same; else the profile.
            let mark = b.lab.mark();
            let used = b.names.used.clone();
            let made = b.made.mark();
            match self.drill(b, seat, shared, (a, &angle), takes) {
                Ok(seeds) => return Ok(seeds),
                Err(e) => {
                    crate::convert::trace(&format!("  {name}: no hole feature: {e}"));
                    b.lab.back(mark)?;
                    b.names.used = used;
                    b.made.back(made);
                }
            }
        }
        let (uid, plane) = b.hole_plane(name, seat.frame, &line, &angle, shared)?;
        let place = line.plane(seat.frame);
        let of = |p: P2| -> P2 {
            let q =
                std::array::from_fn(|i| place.origin[i] + place.x[i] * p[0] + place.y[i] * p[1]);
            plane.to(q)
        };
        // The sketch's own directions of "along the axis" and "off it".
        let zero = of([0.0, 0.0]);
        let (ex, ey) = (of([1.0, 0.0]), of([0.0, 1.0]));
        let (ex, ey) = (
            [ex[0] - zero[0], ex[1] - zero[1]],
            [ey[0] - zero[0], ey[1] - zero[1]],
        );
        if ex[1].abs() > 1e-6 || ey[0].abs() > 1e-6 {
            return Err("the hole's plane does not keep the axis as its x".to_owned());
        }
        let mut p = vec![Ex::named(&shared[0], values[0].3)];
        for (k, v) in values.iter().enumerate().skip(1) {
            p.push(Ex::named(&shared[6 + k], v.3));
        }
        let outline = self.outline(&p);
        let axial = line.dir[1].abs() < crate::geom::ANGULAR;
        let tilt = line.dir[0].atan2(line.dir[1]);
        let w = self.inward;
        // A depth and a distance off the line as a position along the
        // axis and off it.
        let sign = |k: f64| if k < 0.0 { "-" } else { "" };
        let spot = |q: &[Ex; 2]| -> ([f64; 2], [String; 2]) {
            let (t, r) = (&q[0], &q[1]);
            let t = &if self.datum.abs() > 1e-9 {
                t.minus(&Ex::mm(self.datum))
            } else {
                t.clone()
            };
            let at = [
                reference[0] + w * (t.v * line.dir[0] - r.v * line.dir[1]),
                reference[1] + w * (t.v * line.dir[1] + r.v * line.dir[0]),
            ];
            let text = if axial {
                [
                    format!("{} mm + {}({})", tidy(reference[0]), sign(w * ex[0]), t.s)
                        .replace("+ -", "- "),
                    format!(
                        "{}({}) + {}({})",
                        sign(ey[1]),
                        shared[1],
                        sign(w * ey[1]),
                        r.s
                    )
                    .replace("+ -", "- "),
                ]
            } else if shared[3].is_empty() {
                [
                    format!(
                        "{}({}) + {}({})",
                        sign(ex[0]),
                        shared[1],
                        sign(-w * ex[0]),
                        r.s
                    )
                    .replace("+ -", "- "),
                    format!(
                        "{} mm + {}({})",
                        tidy(ey[1] * reference[1]),
                        sign(w * ey[1]),
                        t.s
                    )
                    .replace("+ -", "- "),
                ]
            } else {
                let tilt = &shared[3];
                [
                    format!(
                        "{}(({}) + {}(({}) * sin({tilt}) - ({}) * cos({tilt})))",
                        sign(ex[0]),
                        shared[1],
                        sign(w),
                        t.s,
                        r.s
                    ),
                    format!(
                        "{}({} mm + {}(({}) * cos({tilt}) + ({}) * sin({tilt})))",
                        sign(ey[1]),
                        tidy(reference[1]),
                        sign(w),
                        t.s,
                        r.s
                    ),
                ]
            };
            let _ = tilt;
            ([zero[0] + ex[0] * at[0], zero[1] + ey[1] * at[1]], text)
        };
        let n = outline.len();
        let mut entities = vec![json!({"id": "p1", "type": "point", "at": zero, "fixed": true})];
        let mut dims = Vec::new();
        let mut spots = Vec::new();
        for (i, q) in outline.iter().enumerate() {
            let (at, text) = spot(q);
            let id = format!("p{}", i + 2);
            entities.push(json!({"id": id, "type": "point", "at": at}));
            for (kind, value) in ["horizontal_distance", "vertical_distance"]
                .iter()
                .zip(text)
            {
                dims.push(
                    json!({"id": format!("k{}", dims.len() + 1), "type": kind, "a": "p1",
                                 "b": id, "value": value, "signed": true}),
                );
            }
            spots.push(at);
        }
        for i in 0..n {
            entities.push(json!({"id": format!("c{}", n + 2 + i), "type": "line",
                                 "start": format!("p{}", i + 2), "end": format!("p{}", (i + 1) % n + 2)}));
        }
        let sketch = b.feature(
            &format!("{name} profile"),
            json!({"type": "sketch", "plane": uid, "entities": entities, "dimensions": dims}),
        )?;
        let inside = [
            0.25 * (spots[n - 2][0] + spots[n - 3][0])
                + 0.5 * spots[n - 1][0].midpoint(spots[0][0]),
            0.25 * (spots[n - 2][1] + spots[n - 3][1])
                + 0.5 * spots[n - 1][1].midpoint(spots[0][1]),
        ];
        let regions = b.lab.regions(&sketch, &[inside])?;
        let cut = b.feature(
            name,
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"},
                   "axis": {"sketch": sketch, "curve": format!("c{}", 2 * n + 1)},
                   "operation": if seat.adds { "join" } else { "cut" }, "participants": b.pieces}),
        )?;
        Ok(Seeds {
            uids: vec![cut],
            bodies: false,
        })
    }
    fn facts(&self) -> Facts {
        Facts {
            diameter: Some(self.line.diameter),
        }
    }
}

/// A part of a bore's wall: a cylinder or a cone about its line, as the
/// line through two of its points in (place along the line, radius).
#[derive(Debug, Clone, Copy)]
struct Wall {
    a: P2,
    b: P2,
    cone: bool,
}

impl Wall {
    fn radius(&self, t: f64) -> f64 {
        if !self.cone {
            return self.a[1];
        }
        self.a[1] + (t - self.a[0]) * self.slope()
    }
    fn slope(&self) -> f64 {
        if self.cone {
            (self.b[1] - self.a[1]) / (self.b[0] - self.a[0])
        } else {
            0.0
        }
    }
    /// Where it has the radius of another.
    fn meets(&self, o: &Wall) -> Option<f64> {
        let k = self.slope() - o.slope();
        (k.abs() > 1e-9).then(|| self.a[0] + (o.radius(self.a[0]) - self.a[1]) / k)
    }
}

/// The walls of a bore about a line among a lump's faces, in their order
/// along it, and the planes square to the line (their places along it).
fn walls(shape: &crate::geom::Shape, line: &(Vec3, Vec3)) -> Option<(Vec<Wall>, Vec<f64>)> {
    let (o, d) = *line;
    let axis = Axis { origin: o, dir: d };
    let place = |p: Vec3| -> P2 { [dot(sub(p, o), d), axis.distance(p)] };
    let mut walls: Vec<(Wall, f64, f64)> = Vec::new();
    let mut floors = Vec::new();
    for f in &shape.faces {
        let wall = match f.surface {
            Surface::Cylinder { axis: own, radius } if axis.same_line(own.origin, own.dir) => {
                Wall {
                    a: [0.0, radius],
                    b: [1.0, radius],
                    cone: false,
                }
            }
            Surface::Cone {
                axis: own,
                at,
                radius,
                ..
            } if axis.same_line(own.origin, own.dir) => {
                // The slope from its own points: two far apart along it.
                let mut points: Vec<P2> = face_samples(shape, f).into_iter().map(place).collect();
                points.push([place(at)[0], radius]);
                let low = *points.iter().min_by(|p, q| p[0].total_cmp(&q[0]))?;
                let high = *points.iter().max_by(|p, q| p[0].total_cmp(&q[0]))?;
                if high[0] - low[0] < LINEAR {
                    return None;
                }
                Wall {
                    a: low,
                    b: high,
                    cone: true,
                }
            }
            Surface::Plane { origin, normal } if axis.parallel(normal) => {
                floors.push(place(origin)[0]);
                continue;
            }
            _ => continue,
        };
        let ts: Vec<f64> = face_samples(shape, f)
            .into_iter()
            .map(|p| place(p)[0])
            .collect();
        let (lo, hi) = ts
            .iter()
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                (l.min(*t), h.max(*t))
            });
        let same = walls.iter_mut().find(|(w, ..)| {
            w.cone == wall.cone
                && (w.radius(lo) - wall.radius(lo)).abs() < LINEAR
                && (w.radius(hi) - wall.radius(hi)).abs() < LINEAR
        });
        match same {
            Some(w) => {
                w.1 = w.1.min(lo);
                w.2 = w.2.max(hi);
            }
            None => walls.push((wall, lo, hi)),
        }
    }
    walls.sort_by(|a, b| (a.1 + a.2).total_cmp(&(b.1 + b.2)));
    Some((walls.into_iter().map(|w| w.0).collect(), floors))
}

/// Stepped holes: lumps whose own faces are cylinders and cones about one
/// line and planes square to it.
pub struct Bores;

/// The bores the faces `own` of a lump may be, the likeliest first: the
/// faces about one line (cylinders, cones, flat faces across it), walls
/// and ends read from them. None where they are no such bore.
fn candidates(bench: &Bench, lump: &Lump, own: &[usize]) -> Result<Option<Vec<Tool>>, String> {
    let shape = &lump.shape;
    // The line most of the own cylinders' and cones' area is about.
    let mut axes: Vec<(Axis, f64, f64)> = Vec::new();
    for &i in own {
        let f = &shape.faces[i];
        let (axis, radius) = match f.surface {
            Surface::Cylinder { axis, radius } => (axis, radius),
            Surface::Cone { axis, .. } => (axis, f64::INFINITY),
            Surface::Plane { .. } => continue,
            _ => return Ok(None),
        };
        match axes
            .iter_mut()
            .find(|(a, ..)| a.same_line(axis.origin, axis.dir))
        {
            Some(x) => {
                x.1 += f.area;
                x.2 = x.2.min(radius);
            }
            None => axes.push((axis, f.area, radius)),
        }
    }
    if axes.len() != 1 || !axes[0].2.is_finite() {
        return Ok(None);
    }
    let (axis, _, radius) = axes[0];
    if bench.frame.axis.same_line(axis.origin, axis.dir) {
        return Ok(None);
    }
    if !own.iter().all(|&i| match shape.faces[i].surface {
        Surface::Plane { normal, .. } => axis.parallel(normal),
        _ => true,
    }) {
        return Ok(None);
    }
    let points: Vec<Vec3> = own
        .iter()
        .flat_map(|&i| face_samples(shape, &shape.faces[i]))
        .collect();
    let hole = Hole::new(&axis, radius, &points, &bench.frame);
    let line = hole.line(&bench.frame);
    let Some((walls, floors)) = walls(shape, &line) else {
        return Ok(None);
    };
    crate::convert::trace(&format!("    bore walls {walls:?}, floors {floors:?}"));
    if walls.is_empty() || walls.len() > 3 {
        return Ok(None);
    }
    // Where one wall ends and the next begins.
    let mut joints = Vec::new();
    for w in walls.windows(2) {
        let t = match w[0].meets(&w[1]) {
            Some(t) => t,
            None => {
                // Two cylinders: the floor between them.
                let between = |t: f64| {
                    let (a, b) = (hole.from, hole.to);
                    t > a + LINEAR && t < b - LINEAR
                };
                let mut list: Vec<f64> = floors.iter().copied().filter(|t| between(*t)).collect();
                list.dedup_by(|a, b| (*a - *b).abs() < LINEAR);
                match list[..] {
                    [t] => t,
                    _ => return Ok(None),
                }
            }
        };
        joints.push(t);
    }
    if joints.windows(2).any(|j| j[1] < j[0] + LINEAR) {
        return Ok(None);
    }
    // Where the line leaves the lump: through the faces that are no
    // walls of the bore, floors and bottoms among them.
    let others: Vec<&Face> = shape
        .faces
        .iter()
        .filter(|f| !matches!(f.surface, Surface::Cylinder { axis: a, .. } | Surface::Cone { axis: a, .. } if axis.same_line(a.origin, a.dir)))
        .collect();
    let widest = walls
        .iter()
        .map(|w| w.radius(hole.from).max(w.radius(hole.to)))
        .fold(0.0, f64::max);
    let crossed = crossings(&others, &line, widest, (hole.from, hole.to));
    let (Some(first), Some(last)) = (crossed.first().copied(), crossed.last().copied()) else {
        return Ok(None);
    };
    let hole = Hole {
        slanted: first.1.max(last.1) > 0.05 && super::hole::along_axis(&others, &bench.frame.axis),
        ..hole
    };
    // A cone that comes to its point on the line ends the bore there.
    let apex = |w: &Wall| -> Option<f64> {
        let k = w.slope();
        (w.cone && k.abs() > 1e-6).then(|| w.a[0] - w.a[1] / k)
    };
    let tip = |w: &Wall, low: bool| -> Option<f64> {
        let t = apex(w)?;
        let on = points.iter().any(|p| {
            let v = sub(*p, line.0);
            let s = dot(v, line.1);
            (s - t).abs() < 5.0 * LINEAR && crate::geom::norm(sub(v, mul(line.1, s))) < 5.0 * LINEAR
        });
        (on && if low {
            t < first.0 + LINEAR
        } else {
            t > last.0 - LINEAR
        })
        .then_some(t)
    };
    let n = walls.len();
    let tips = [tip(&walls[0], true), tip(&walls[n - 1], false)];
    if tips[0].is_some() && tips[1].is_some() {
        return Ok(None);
    }
    if tips[0].is_none() && tips[1].is_none() && last.0 - first.0 < LINEAR {
        return Ok(None);
    }
    // An end: open (past the wall by so much), stopped at its face, or
    // a point.
    #[derive(Clone, Copy, PartialEq)]
    enum End {
        Open(f64),
        Stop,
        Tip(f64),
    }
    let length = last.0 - first.0;
    let reach = |w: &Wall, at: (f64, f64), out: f64| -> f64 {
        // The rim of a cone that opens outward reaches further.
        let r = w.radius(at.0);
        let widen = (w.slope() * out) * at.1;
        if widen < 0.8 {
            r * at.1 / (1.0 - widen.max(0.0))
        } else {
            f64::INFINITY
        }
    };
    let (low, high) = (
        reach(&walls[0], first, -1.0),
        reach(&walls[n - 1], last, 1.0),
    );
    if !low.is_finite() || !high.is_finite() {
        return Ok(None);
    }
    let more = |r: f64| (2.0 * r).max(0.2 * length) * 0.5;
    let (rl, rh) = (walls[0].radius(first.0), walls[n - 1].radius(last.0));
    let ends = |k: usize| -> Vec<End> {
        if let Some(t) = tips[k] {
            return vec![End::Tip(t)];
        }
        let (reach, r) = if k == 0 { (low, rl) } else { (high, rh) };
        let mut list = vec![
            End::Open(1.5 * reach + more(r)),
            End::Open(1.05 * reach + 0.1 * r),
        ];
        if reach < 0.1 * r {
            list.push(End::Stop);
        }
        list
    };
    let mut variants = Vec::new();
    let (lows, highs) = (ends(0), ends(1));
    // The walls of the lump proper, floors and bottoms aside: half way
    // between them is where a hole through a wall is.
    let sides: Vec<f64> = crossed
        .iter()
        .filter(|c| !floors.iter().any(|f| (f - c.0).abs() < LINEAR))
        .map(|c| c.0)
        .collect();
    let mut pairs = Vec::new();
    for step in 0..lows.len().max(highs.len()) {
        for (a, b) in [(step, step), (step, 0), (0, step), (step, 2), (2, step)] {
            if let (Some(a), Some(b)) = (lows.get(a), highs.get(b)) {
                // It goes in at the wider end first.
                for high_in in [rh >= rl - LINEAR, rh < rl - LINEAR] {
                    pairs.push((*a, *b, high_in));
                }
            }
        }
    }
    {
        for (a, b, high_in) in pairs {
            let (entry, inward) = if high_in {
                (last.0, -1.0)
            } else {
                (first.0, 1.0)
            };
            let depth = |t: f64| (t - entry) * inward;
            let (near, far, far_at) = if high_in {
                (b, a, first.0)
            } else {
                (a, b, last.0)
            };
            // In at an open end, or at a flat face with the other open.
            let before = match (near, far) {
                (End::Open(x), _) => x,
                (End::Stop, End::Open(_)) => 0.0,
                _ => continue,
            };
            let ordered: Vec<Wall> = if high_in {
                walls.iter().rev().copied().collect()
            } else {
                walls.clone()
            };
            let joints: Vec<f64> = if high_in {
                joints.iter().rev().map(|t| depth(*t)).collect()
            } else {
                joints.iter().map(|t| depth(*t)).collect()
            };
            let bore = ordered[n - 1];
            if bore.cone && !matches!(far, End::Tip(_)) {
                continue;
            }
            let full = |w: &Wall| 2.0 * w.slope().abs().atan();
            let (form, bore) = match (&ordered[..], far) {
                ([w], _) if !w.cone => (Form::Plain, *w),
                ([w, tip], End::Tip(_)) if !w.cone && tip.cone => (Form::Plain, *w),
                ([wide, w] | [wide, w, _], _) if !wide.cone && !w.cone => {
                    if n == 3 && !matches!(far, End::Tip(_)) {
                        continue;
                    }
                    (
                        Form::Counterbore {
                            diameter: 2.0 * wide.a[1],
                            depth: joints[0],
                        },
                        *w,
                    )
                }
                ([cone, w] | [cone, w, _], _) if cone.cone && !w.cone => {
                    if n == 3 && !matches!(far, End::Tip(_)) {
                        continue;
                    }
                    let slanted = (if high_in { last.1 } else { first.1 }) > 0.2;
                    if slanted || full(cone) < 0.7 {
                        (
                            Form::Fan {
                                angle: 0.5 * full(cone),
                                length: joints[0],
                            },
                            *w,
                        )
                    } else {
                        (
                            Form::Countersink {
                                diameter: 2.0 * cone.radius(entry),
                                angle: full(cone),
                            },
                            *w,
                        )
                    }
                }
                ([wide, cone, w], _) if !wide.cone && cone.cone && !w.cone => (
                    Form::Counterdrill {
                        diameter: 2.0 * wide.a[1],
                        depth: joints[0],
                        angle: full(cone),
                    },
                    *w,
                ),
                _ => continue,
            };
            let bottom = match far {
                End::Open(past) => Bottom::Through {
                    at: depth(far_at),
                    past,
                },
                End::Stop => Bottom::Flat {
                    depth: depth(far_at),
                },
                End::Tip(_) => Bottom::Point {
                    depth: *joints.last().unwrap_or(&0.0),
                    angle: full(&ordered[n - 1]),
                },
            };
            let reach = match bottom {
                Bottom::Through { at, past } => at + past,
                Bottom::Flat { depth } => depth,
                Bottom::Point { depth, angle } => depth + bore.a[1] / (0.5 * angle).tan(),
            };
            let (from, to) = if high_in {
                (entry - reach, entry + before)
            } else {
                (entry - before, entry + reach)
            };
            let tool = Bore {
                line: Hole {
                    diameter: 2.0 * bore.a[1],
                    from,
                    to,
                    ..hole
                },
                entry,
                inward,
                before,
                datum: match (bottom, &sides[..]) {
                    (Bottom::Through { .. }, [a, .., b]) => depth(0.5 * (a + b)),
                    _ => 0.0,
                },
                form,
                bottom,
                pin: bench.adds,
                drilled: None,
            };
            // Of what adds material only pins with a flat top.
            let pin = form == Form::Plain && matches!(bottom, Bottom::Flat { .. });
            if (!bench.adds || pin)
                && tool.sound()
                && !variants
                    .iter()
                    .any(|v: &Bore| v.points() == tool.points() && v.entry == tool.entry)
            {
                variants.push(tool);
            }
        }
    }
    crate::convert::trace(&format!(
        "    bore about a line: {} walls, {} variants{}",
        n,
        variants.len(),
        variants
            .first()
            .map(|v| format!(", first {:?} {:?}", v.form, v.bottom))
            .unwrap_or_default()
    ));
    Ok(Some(
        variants
            .into_iter()
            .map(|v| Tool::Bore(Box::new(v)))
            .collect(),
    ))
}

impl Recogniser for Bores {
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Result<Option<Proposal>, String> {
        if partial {
            return Ok(None);
        }
        let Some(variants) = candidates(bench, lump, own)? else {
            return Ok(None);
        };
        let Some((tool, measured)) = bench.first(lab, variants, lump.volume) else {
            return Ok(None);
        };
        // The same from the wall's face on, as a hole feature drills it.
        let tool = match tool {
            Tool::Bore(found) if found.drills() => {
                let flush = Bore {
                    before: 0.0,
                    line: Hole {
                        from: if found.inward > 0.0 {
                            found.entry
                        } else {
                            found.line.from
                        },
                        to: if found.inward > 0.0 {
                            found.line.to
                        } else {
                            found.entry
                        },
                        ..found.line
                    },
                    drilled: Some(lump.volume),
                    ..*found.clone()
                };
                let flush = Tool::Bore(Box::new(flush));
                let as_good = found.before == 0.0
                    || bench
                        .miss(lab, &flush, lump.volume)
                        .is_ok_and(|m| m <= measured.max(1e-4));
                if as_good { flush } else { Tool::Bore(found) }
            }
            other => other,
        };
        Ok(Some(Proposal {
            tools: vec![tool],
            miss: 0.0,
            measured,
        }))
    }
}

/// Drillings that meet: a lump whose own faces are about several lines
/// (a gallery with its cross drillings) is a bore about each line. Each
/// is read from the faces about its line as if alone; together they are
/// taken where their union, measured as one body, makes the lump.
pub struct Meetings;

/// The faces of `own` by the line they are about: cylinders and cones by
/// their axis, a flat face with the one line it lies across. None where
/// a face is neither, or a flat face lies across none or several.
pub fn by_line(shape: &crate::geom::Shape, own: &[usize]) -> Option<Vec<(Axis, Vec<usize>)>> {
    let mut lines: Vec<(Axis, Vec<usize>)> = Vec::new();
    let mut flats = Vec::new();
    for &i in own {
        let axis = match shape.faces[i].surface {
            Surface::Cylinder { axis, .. } | Surface::Cone { axis, .. } => axis,
            Surface::Plane { normal, .. } => {
                flats.push((i, normal));
                continue;
            }
            _ => return None,
        };
        match lines
            .iter_mut()
            .find(|(a, _)| a.same_line(axis.origin, axis.dir))
        {
            Some(l) => l.1.push(i),
            None => lines.push((axis, vec![i])),
        }
    }
    for (i, normal) in flats {
        let mut across = lines.iter_mut().filter(|(a, _)| a.parallel(normal));
        let (Some(l), None) = (across.next(), across.next()) else {
            return None;
        };
        l.1.push(i);
    }
    Some(lines)
}

impl Recogniser for Meetings {
    fn propose(
        &self,
        bench: &Bench,
        lab: &mut Lab,
        lump: &Lump,
        own: &[usize],
        partial: bool,
    ) -> Result<Option<Proposal>, String> {
        if partial || bench.adds {
            return Ok(None);
        }
        let Some(lines) = by_line(&lump.shape, own) else {
            return Ok(None);
        };
        if lines.len() < 2 || lines.len() > 6 {
            return Ok(None);
        }
        // Of each line the first bore that takes nothing of the body.
        let mut found: Vec<Tool> = Vec::new();
        for (line, faces) in &lines {
            // One cylinder alone is a pipe: it may end in the others'
            // void, where no wall tells its end.
            let pipe = match faces[..] {
                [i] => match lump.shape.faces[i].surface {
                    Surface::Cylinder { radius, .. } => Some(radius),
                    _ => None,
                },
                _ => None,
            };
            let variants = match pipe {
                Some(radius) => super::hole::pipes(bench, &lump.shape, faces, line, &radius),
                None => match candidates(bench, lump, faces)? {
                    Some(v) => v,
                    None => return Ok(None),
                },
            };
            let mut taken = None;
            for v in variants {
                if lab.out_of_time() {
                    return Ok(None);
                }
                let mark = lab.mark();
                let wrong = v
                    .kind()
                    .trial_on(lab, &bench.form)
                    .and_then(|t| lab.overlaps(&t, &bench.body));
                lab.back(mark)?;
                if wrong.is_ok_and(|w| w < 1e-3 * lump.volume) {
                    taken = Some(v);
                    break;
                }
            }
            let Some(tool) = taken else {
                return Ok(None);
            };
            found.push(tool);
        }
        // All of them as one body: what it takes of the base is the lump.
        let mark = lab.mark();
        let measured = (|| -> Result<f64, String> {
            let mut bodies = Vec::new();
            for t in &found {
                bodies.extend(t.kind().trial_on(lab, &bench.form)?);
            }
            let (first, rest) = bodies.split_first().ok_or("no body")?;
            lab.feature(
                "",
                json!({"type": "combine", "target": first, "tools": rest, "operation": "join"}),
            )?;
            let one = [first.clone()];
            let (_, in_body, in_base) = match bench.measure(lab, &one) {
                Ok(m) => m,
                // A face on a seam: by what the bodies share instead.
                Err(_) => bench.apart(lab, &one)?,
            };
            Ok((in_body.abs() + (in_base - in_body.max(0.0) - lump.volume).abs()) / lump.volume)
        })();
        lab.back(mark)?;
        crate::convert::trace(&format!(
            "    {} bores that meet: miss {measured:?}",
            found.len()
        ));
        match measured {
            Ok(miss) if miss < 0.01 => Ok(Some(Proposal {
                tools: found,
                miss: 0.0,
                measured: miss,
            })),
            _ => Ok(None),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bore(form: Form, bottom: Bottom) -> Bore {
        Bore {
            line: Hole {
                diameter: 3.0,
                angle: 0.0,
                offset: 0.0,
                foot: [30.0, 0.0],
                dir: [0.0, 1.0],
                from: 59.0,
                to: 64.0,
                slanted: false,
            },
            entry: 63.0,
            inward: -1.0,
            before: 1.0,
            datum: 0.0,
            form,
            bottom,
            pin: false,
            drilled: None,
        }
    }

    #[test]
    fn a_counterbore_is_a_stair_and_a_countersink_a_slope() {
        let through = Bottom::Through { at: 3.0, past: 1.0 };
        let b = bore(
            Form::Counterbore {
                diameter: 6.0,
                depth: 1.2,
            },
            through,
        );
        assert_eq!(
            b.points(),
            vec![
                [-1.0, 0.0],
                [-1.0, 3.0],
                [1.2, 3.0],
                [1.2, 1.5],
                [4.0, 1.5],
                [4.0, 0.0]
            ]
        );
        assert!(b.sound());
        assert_eq!(b.stems(false), ("counterbored hole", "Hole"));
        let names: Vec<&str> = b.values().iter().map(|v| v.0).collect();
        assert_eq!(names, ["D", "CBore_D", "CBore_H"]);
        // 90 degrees: the cone is as deep as it is wide.
        let s = bore(
            Form::Countersink {
                diameter: 6.2,
                angle: std::f64::consts::FRAC_PI_2,
            },
            through,
        );
        let q = s.points();
        assert!((q[1][1] - 4.1).abs() < 1e-12 && (q[2][0] - 1.6).abs() < 1e-12);
        assert!((q[2][1] - 1.5).abs() < 1e-12);
    }

    #[test]
    fn a_blind_hole_has_a_depth_and_a_point() {
        let b = bore(
            Form::Plain,
            Bottom::Point {
                depth: 5.0,
                angle: 118f64.to_radians(),
            },
        );
        let q = b.points();
        assert_eq!(q.len(), 4);
        assert!((q[3][0] - (5.0 + 1.5 / 59f64.to_radians().tan())).abs() < 1e-12);
        let names: Vec<&str> = b.values().iter().map(|v| v.0).collect();
        assert_eq!(names, ["D", "Depth", "Tip_Angle"]);
        // The expressions give the same numbers as the values.
        let p: Vec<Ex> = b
            .values()
            .iter()
            .map(|v| Ex::named(&format!("P_{}", v.0), v.3))
            .collect();
        let o = b.outline(&p);
        assert_eq!(o[3][0].s, "(P_Depth + P_D / 2 / tan(P_Tip_Angle / 2))");
    }

    #[test]
    fn a_flare_opens_from_where_it_starts() {
        let b = bore(
            Form::Fan {
                angle: 10f64.to_radians(),
                length: 2.0,
            },
            Bottom::Through { at: 4.0, past: 1.0 },
        );
        let q = b.points();
        assert!((q[1][1] - (1.5 + 3.0 * 10f64.to_radians().tan())).abs() < 1e-12);
        assert_eq!(q[2], [2.0, 1.5]);
        assert!(b.sound());
    }
}
