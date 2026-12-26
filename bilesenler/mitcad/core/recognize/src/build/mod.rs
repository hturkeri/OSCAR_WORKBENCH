// SPDX-License-Identifier: MIT
//! Makes the features of a plan: dimensioned sketches, construction planes
//! at an angle about the axis, pipes, extrusions and circular patterns,
//! their values named parameters.

pub mod motif;
pub mod places;
pub mod sketch;

use std::collections::BTreeSet;
use std::f64::consts::{PI, TAU};

use serde_json::{Value, json};

use crate::arrangement::Segment;
use crate::geom::{Vec3, dot};
use crate::lab::Lab;
use crate::plan::{Plan, Plane, Profile, entities, tidy};
use crate::turned::Frame;

pub use places::runs;

/// Names in use and the parameter group they go into.
pub struct Names {
    pub used: BTreeSet<String>,
}

impl Names {
    pub fn new(lab: &mut Lab) -> Self {
        let list = lab
            .cad
            .query(&json!({"query": "parameters"}))
            .unwrap_or(Value::Null);
        let list = list
            .as_array()
            .or_else(|| list["parameters"].as_array())
            .cloned()
            .unwrap_or_default();
        Self {
            used: list
                .iter()
                .filter_map(|p| p["name"].as_str().map(str::to_owned))
                .collect(),
        }
    }
    pub fn free(&mut self, name: &str) -> String {
        // R1 goes on to R2, another name to name_2.
        let stem = name.trim_end_matches(|c: char| c.is_ascii_digit());
        let (stem, mut k) = match name[stem.len()..].parse::<usize>() {
            Ok(k) => (stem.to_owned(), k),
            Err(_) => (format!("{name}_"), 1),
        };
        let mut n = name.to_owned();
        while !self.used.insert(n.clone()) {
            k += 1;
            n = format!("{stem}{k}");
        }
        n
    }
}

/// Degrees to the nearest ten thousandth where that is the angle.
pub fn degrees(a: f64) -> f64 {
    let d = a.to_degrees();
    let r = (d * 1e4).round() / 1e4;
    if (r - d).abs() < 2e-5 {
        r
    } else {
        (d * 1e8).round() / 1e8
    }
}

/// What a part of the build made: for the report.
#[derive(Debug, Clone, Default)]
pub struct Made {
    /// The parameters, by name.
    pub parameters: Vec<String>,
    /// The kinds of the features, in the timeline's order.
    pub features: Vec<String>,
    /// Sketches made without their dimensions, and what the solver said.
    pub undimensioned: Vec<(String, String)>,
}

impl Made {
    pub fn mark(&self) -> [usize; 3] {
        [
            self.parameters.len(),
            self.features.len(),
            self.undimensioned.len(),
        ]
    }
    /// Forgets what came after the mark: it was undone.
    pub fn back(&mut self, mark: [usize; 3]) {
        self.parameters.truncate(mark[0]);
        self.features.truncate(mark[1]);
        self.undimensioned.truncate(mark[2]);
    }
    /// What came after the mark.
    pub fn since(&self, mark: [usize; 3]) -> Made {
        Made {
            parameters: self.parameters[mark[0]..].to_vec(),
            features: self.features[mark[1]..].to_vec(),
            undimensioned: self.undimensioned[mark[2]..].to_vec(),
        }
    }
}

/// A body as built.
pub struct Built {
    /// The bodies the features made, one where all went well.
    pub pieces: Vec<String>,
    /// The rows that could not be made, and why.
    pub failed: Vec<String>,
    /// What the base made, and each row (none for a row that failed).
    pub base: Made,
    /// The counted motifs of the base's outline (`motif.rs`).
    pub counted: Vec<motif::Counted>,
    pub rows: Vec<Option<Made>>,
}

pub struct Builder<'l, 'a> {
    pub lab: &'l mut Lab<'a>,
    pub names: &'l mut Names,
    /// Goes before every name: `Liner`.
    pub prefix: String,
    /// The axis' fixed plane and its cross plane, made once.
    pub meridian: Option<String>,
    /// The bodies the features so far have made, one in the end.
    pub pieces: Vec<String>,
    pub before: Vec<String>,
    /// All that was made so far.
    pub made: Made,
    /// What the roundings ask of the build (`sketch.rs`).
    pub dress: sketch::Dressing,
    /// The counted motifs made of the base's outline (`motif.rs`).
    pub counted: Vec<motif::Counted>,
    /// The parameters of the sector's start and angle, made once.
    pub sector_values: Option<(String, String)>,
    /// Where the body's sector starts and ends, where it is one, and the
    /// axis it is about.
    pub span: Option<(f64, f64, crate::geom::Axis)>,
    /// From where to where the base goes along its axis, and whether it
    /// is pushed along it (else turned about it).
    pub reach: Option<(f64, f64, bool)>,
    /// The parameter of how many such sectors make the whole turn, and
    /// its value: where a whole number of them does.
    pub sectors: Option<(String, usize)>,
}

/// How a sketch's values are named.
pub struct Labels<'s> {
    pub along: &'s str,
    pub away: &'s str,
    pub radius: &'s str,
}

impl<'l, 'a> Builder<'l, 'a> {
    pub fn new(lab: &'l mut Lab<'a>, names: &'l mut Names, prefix: String) -> Self {
        Self {
            lab,
            names,
            prefix,
            meridian: None,
            pieces: Vec::new(),
            before: Vec::new(),
            made: Made::default(),
            dress: sketch::Dressing::default(),
            counted: Vec::new(),
            sector_values: None,
            span: None,
            reach: None,
            sectors: None,
        }
    }

    pub fn parameter(
        &mut self,
        name: &str,
        value: String,
        comment: &str,
    ) -> Result<String, String> {
        let name = self.names.free(&format!("{}_{name}", self.prefix));
        self.lab.run(
            json!({"cmd": "add_parameter", "name": name, "expression": value,
                            "group": self.prefix, "comment": comment}),
        )?;
        self.made.parameters.push(name.clone());
        Ok(name)
    }
    pub fn length(&mut self, name: &str, value: f64, comment: &str) -> Result<String, String> {
        self.parameter(name, format!("{} mm", tidy(value)), comment)
    }
    pub fn angle(&mut self, name: &str, value: f64, comment: &str) -> Result<String, String> {
        self.parameter(name, format!("{} deg", degrees(value)), comment)
    }
    pub fn feature(&mut self, name: &str, def: Value) -> Result<String, String> {
        let name = format!("{} {name}", self.prefix);
        let kind = def["type"].as_str().unwrap_or_default().to_owned();
        let uid = self.lab.feature(&name, def)?;
        self.made.features.push(kind);
        Ok(uid)
    }

    /// The plane through the axis that angles count from.
    pub fn meridian(&mut self, frame: &Frame) -> Result<String, String> {
        if let Some(p) = &self.meridian {
            return Ok(p.clone());
        }
        let p = self.feature("meridian plane", frame.meridian_plane().fixed())?;
        self.meridian = Some(p.clone());
        Ok(p)
    }

    /// The meridian plane turned about the axis by a value; with a value
    /// beside it, moved along its normal.
    pub fn turned_plane(
        &mut self,
        name: &str,
        frame: &Frame,
        angle: &str,
        offset: Option<&str>,
    ) -> Result<(String, Plane), String> {
        let base = self.meridian(frame)?;
        let mut uid = self.feature(
            &format!("{name} plane"),
            json!({"type": "construction_plane", "definition": {
                "type": "angle", "plane": base, "angle": angle,
                "line": {"origin": frame.axis.origin, "direction": frame.axis.dir}}}),
        )?;
        if let Some(o) = offset {
            uid = self.feature(
                &format!("{name} offset plane"),
                json!({"type": "construction_plane", "definition": {"type": "offset", "plane": uid, "distance": o}}),
            )?;
        }
        let plane = self.datum(&uid)?;
        Ok((uid, plane))
    }

    pub fn datum(&mut self, uid: &str) -> Result<Plane, String> {
        let d = self.lab.cad.query(&json!({"query": "datum", "uid": uid}))?;
        let v = |k: &str| -> Vec3 { std::array::from_fn(|i| d[k][i].as_f64().unwrap_or(0.0)) };
        Ok(Plane {
            origin: v("origin"),
            x: v("x_axis"),
            y: v("y_axis"),
        })
    }
}

impl Builder<'_, '_> {
    /// The body turned about the axis: its name.
    pub fn base(&mut self, frame: &Frame, profile: &Profile) -> Result<(), String> {
        // Teeth, ribs and grooves that repeat: one and a count.
        if self.base_motifs(frame, profile)? {
            return Ok(());
        }
        let plane = self.base_plane(frame)?;
        let labels = Labels {
            along: "X",
            away: "R",
            radius: "Round",
        };
        let sketch = self.profile_sketch("profile", &plane, profile, [0.0, 0.0], &labels, false)?;
        let regions = self.lab.regions(&sketch, &profile.inside)?;
        let uid = self.feature(
            "body",
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"}, "operation": "new_body",
                   "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
        )?;
        let _ = uid;
        self.gather()?;
        // The arcs of its outline that came off the body as roundings,
        // before the rows whose own roundings ran over them.
        let pieces = self.pieces.clone();
        self.hull_fillets("Base", &pieces, &frame.axis)
    }

    /// The body pushed along the frame's axis: its outline in a plane
    /// across it, walls held as whole lines, and how far it goes.
    pub fn extruded(
        &mut self,
        frame: &Frame,
        profile: &Profile,
        from: f64,
        to: f64,
    ) -> Result<(), String> {
        // A band of equal waves: one wave and a count.
        if self.extruded_cells(frame, profile, from, to)? {
            return Ok(());
        }
        let cross = frame.cross_plane();
        let start = Plane {
            origin: crate::geom::add(cross.origin, crate::geom::mul(frame.axis.dir, from)),
            ..cross
        };
        let plane = self.feature("base plane", start.fixed())?;
        let mut shared = Vec::new();
        let sketch = self.outline("Base", &plane, profile, [0.0, 0.0], &mut shared)?;
        let regions = self.lab.regions(&sketch, &profile.inside)?;
        let h = self.length("H", to - from, "how far the outline is pushed")?;
        self.feature(
            "body",
            json!({"type": "extrude", "profiles": regions, "operation": "new_body",
                   "extent": {"type": "distance", "distance": h}}),
        )?;
        self.gather()
    }

    pub fn gather(&mut self) -> Result<(), String> {
        let list = self.lab.uids()?;
        self.pieces = list
            .into_iter()
            .filter(|u| !self.before.contains(u))
            .collect();
        Ok(())
    }
}

impl Builder<'_, '_> {
    /// The whole body; the rows that could not be made are told.
    pub fn body(&mut self, plan: &Plan, labels: &[String]) -> Result<Built, String> {
        let frame = plan.base.frame();
        self.before = self.lab.uids()?;
        self.dress = sketch::Dressing::of(plan);
        let start = self.made.mark();
        // A sector's values before the rows: their counts are told by them.
        self.span = match &plan.base {
            crate::plan::Base::Turned { sector, .. } => sector.map(|(a, b)| (a, b, frame.axis)),
            crate::plan::Base::Extruded { .. } => None,
        };
        if let Some((from, to, _)) = self.span {
            self.sector_span(from, to)?;
        }
        self.reach = match &plan.base {
            crate::plan::Base::Turned { profile, .. } => {
                let ends = profile
                    .curves
                    .iter()
                    .flat_map(|c| [c.a[0], c.b[0], c.at(0.5)[0]])
                    .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), v| {
                        (l.min(v), h.max(v))
                    });
                (ends.0 < ends.1).then_some((ends.0, ends.1, false))
            }
            crate::plan::Base::Extruded { from, to, .. } => Some((*from, *to, true)),
        };
        plan.base.build(self)?;
        let mut base = self.made.since(start);
        let mut failed = Vec::new();
        let mut rows = Vec::new();
        for (row, name) in plan.rows.iter().zip(labels) {
            let mark = self.lab.mark();
            let used = self.names.used.clone();
            let made = self.made.mark();
            match self.row(name, &frame, row) {
                Ok(()) => rows.push(Some(self.made.since(made))),
                Err(e) => {
                    failed.push(format!("{name}: {e}"));
                    self.lab.back(mark)?;
                    self.names.used = used;
                    self.made.back(made);
                    rows.push(None);
                }
            }
            self.gather()?;
        }
        let end = self.made.mark();
        plan.base.finish(self)?;
        let last = self.made.since(end);
        base.parameters.extend(last.parameters);
        base.features.extend(last.features);
        base.undimensioned.extend(last.undimensioned);
        Ok(Built {
            pieces: self.pieces.clone(),
            failed,
            base,
            counted: std::mem::take(&mut self.counted),
            rows,
        })
    }

    pub fn sector(
        &mut self,
        frame: &Frame,
        base: &Profile,
        from: f64,
        to: f64,
    ) -> Result<(), String> {
        let ends = |k: usize| {
            base.curves
                .iter()
                .flat_map(|c| [c.a[k], c.b[k], c.at(0.5)[k]])
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), v| {
                    (l.min(v), h.max(v))
                })
        };
        let ((s0, s1), (_, r1)) = (ends(0), ends(1));
        let pieces = self.pieces.clone();
        self.wedge("sector", frame, [s0, s1, r1], from, to, &pieces)
    }

    /// The parameters of the sector's start and angle: one pair for all
    /// that is kept to the sector.
    fn sector_span(&mut self, from: f64, to: f64) -> Result<(String, String), String> {
        if let Some(values) = self.sector_values.clone() {
            // Still there: what made them may have been undone.
            let list = self.lab.cad.query(&json!({"query": "parameters"}))?;
            let list = list
                .as_array()
                .or_else(|| list["parameters"].as_array())
                .cloned()
                .unwrap_or_default();
            if [&values.0, &values.1]
                .iter()
                .all(|n| list.iter().any(|p| p["name"] == n.as_str()))
            {
                return Ok(values);
            }
            self.names.used.remove(&values.0);
            self.names.used.remove(&values.1);
            if let Some((name, _)) = self.sectors.take() {
                self.names.used.remove(&name);
            }
        }
        let start = self.angle("Sector_Start", from, "where the sector starts")?;
        // A whole number of them make the turn: the designer's value is
        // how many, and the angle follows.
        self.sectors = None;
        let span = match whole_sectors(to - from) {
            Some(n) => {
                let sectors = self.parameter(
                    "Sectors",
                    format!("{n}"),
                    "how many such sectors make the whole ring",
                )?;
                let span = self.parameter(
                    "Sector_Angle",
                    format!("360 deg / {sectors}"),
                    "how far the sector goes: its share of the turn",
                )?;
                self.sectors = Some((sectors, n));
                span
            }
            None => self.angle("Sector_Angle", to - from, "how far the sector goes")?,
        };
        self.sector_values = Some((start.clone(), span.clone()));
        Ok((start, span))
    }

    /// The count of a run round the whole turn as a parameter. In a
    /// sector a whole number of which make the turn, and where the count
    /// is so many times a whole number: how many there are in one sector
    /// (`<label>_N_Sector`, the value to edit), and the whole ring's
    /// count as that times the sectors. `angle`: the parameter of the
    /// first place's angle, which then counts from the sector's start
    /// where the file has it there or half a step on (`quarter`: or a
    /// quarter, as rings every other of which is half a step on lie
    /// evenly in a sector).
    pub fn round_count(
        &mut self,
        label: &str,
        frame: &Frame,
        count: usize,
        comment: &str,
        angle: Option<&str>,
        quarter: bool,
    ) -> Result<String, String> {
        // A row about another axis (a group's own) is not the sector's.
        let own = self
            .span
            .is_some_and(|(_, _, axis)| axis.same_line(frame.axis.origin, frame.axis.dir));
        let per = self
            .sectors
            .clone()
            .filter(|_| own)
            .and_then(|(name, n)| Some((name, per_sector(count, n)?)));
        let Some((sectors, per)) = per else {
            return self.parameter(&format!("{label}_N"), format!("{count}"), comment);
        };
        let each = self.parameter(
            &format!("{label}_N_Sector"),
            format!("{per}"),
            "how many in one sector",
        )?;
        let n = self.parameter(
            &format!("{label}_N"),
            format!("{each} * {sectors}"),
            &format!("{comment}, in the whole ring: follows from the sector's"),
        )?;
        let (Some(angle), Some((from, _, _)), Some((start, _))) =
            (angle, self.span, self.sector_values.clone())
        else {
            return Ok(n);
        };
        let list = self.lab.cad.query(&json!({"query": "parameters"}))?;
        let list = list
            .as_array()
            .or_else(|| list["parameters"].as_array())
            .cloned()
            .unwrap_or_default();
        let value = list
            .iter()
            .find(|p| p["name"] == angle)
            .and_then(|p| p["value"].as_f64());
        if let Some(phase) = value.and_then(|a| phase(a - from, count, quarter)) {
            let expression = if phase == 0.0 {
                start
            } else {
                format!("{start} + {phase} * 360 deg / {n}")
            };
            self.lab
                .run(json!({"cmd": "set_parameter", "name": angle, "expression": expression}))?;
        }
        Ok(n)
    }

    /// Keeps bodies to the sector from one angle about the axis to
    /// another: what a box past `reach` (along the axis from, to; from
    /// the axis) sweeps through the sector's angle stays of them.
    pub fn wedge(
        &mut self,
        name: &str,
        frame: &Frame,
        reach: [f64; 3],
        from: f64,
        to: f64,
        bodies: &[String],
    ) -> Result<(), String> {
        let [s0, s1, r1] = reach;
        let m = (0.5 * r1).max(5.0).ceil();
        let (s0, s1, r1) = ((s0 - m).floor(), (s1 + m).ceil(), (r1 + m).ceil());
        let (start, span) = self.sector_span(from, to)?;
        let (uid, plane) = self.turned_plane(name, frame, &start, None)?;
        let up = dot(plane.y, frame.turned(from).zero).signum();
        let (a, b, c, d) = ([s0, 0.0], [s1, 0.0], [s1, up * r1], [s0, up * r1]);
        let curves = [
            Segment::line(a, b),
            Segment::line(b, c),
            Segment::line(c, d),
            Segment::line(d, a),
        ];
        // A box past all there is, not a size of the design: its corners
        // are fixed, so that the sketch is fully defined.
        let mut drawn = entities(&Profile {
            curves: curves.to_vec(),
            ..Profile::default()
        })
        .0;
        for e in &mut drawn {
            if e["type"] == "point" {
                e["fixed"] = json!(true);
            }
        }
        let sketch = self.feature(
            &format!("{name} sketch"),
            json!({"type": "sketch", "plane": uid, "entities": drawn}),
        )?;
        let regions = self
            .lab
            .regions(&sketch, &[[0.5 * (s0 + s1), 0.5 * up * r1]])?;
        self.feature(
            name,
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "angle", "angle": span},
                   "operation": "intersect", "participants": bodies,
                   "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
        )?;
        Ok(())
    }
}

/// How many sectors of this angle make the whole turn, where a whole
/// number of two or more does.
pub fn whole_sectors(span: f64) -> Option<usize> {
    let n = (TAU / span).round();
    (span > 0.0 && n >= 2.0 && (TAU / span - n).abs() < 1e-6).then_some(n as usize)
}

/// How many of `count` places round the whole turn lie in one of
/// `sectors` sectors: none unless the count is so many times a whole
/// number.
pub fn per_sector(count: usize, sectors: usize) -> Option<usize> {
    (sectors >= 2 && count >= sectors && count.is_multiple_of(sectors)).then(|| count / sectors)
}

/// The share of the step between `count` places round the turn that the
/// first is on from where the sector starts (`a`, its angle from there),
/// where the file has it at the start (0) or half a step on (0.5); with
/// `quarter` a quarter or three quarters of a step on too.
pub fn phase(a: f64, count: usize, quarter: bool) -> Option<f64> {
    let step = TAU / count as f64;
    let share = (a / step).rem_euclid(1.0);
    let quarters: &[f64] = if quarter { &[0.25, 0.75] } else { &[] };
    [0.0, 0.5, 1.0]
        .iter()
        .chain(quarters)
        .find(|s| (share - **s).abs() * step < 2e-6)
        .map(|s| s.rem_euclid(1.0))
}

/// In (-180°, 180°].
pub fn positive_angle(a: f64) -> f64 {
    let a = a.rem_euclid(TAU);
    let a = if a > PI + 1e-9 { a - TAU } else { a };
    if a.abs() < 1e-9 { 0.0 } else { a }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_sector_tells_how_many_make_the_ring_and_how_many_lie_in_one() {
        assert_eq!(whole_sectors(TAU / 8.0), Some(8));
        assert_eq!(whole_sectors(PI), Some(2));
        // 43 degrees is no share of the turn; the whole turn is no sector.
        assert_eq!(whole_sectors(43f64.to_radians()), None);
        assert_eq!(whole_sectors(TAU), None);
        assert_eq!(per_sector(24, 8), Some(3));
        assert_eq!(per_sector(8, 8), Some(1));
        assert_eq!(per_sector(10, 8), None);
        assert_eq!(per_sector(4, 8), None);
    }

    #[test]
    fn the_first_place_counts_from_the_sector_start_where_the_file_has_it_so() {
        let deg = |d: f64| d.to_radians();
        // 24 round, the sector from -22.5: the first at 0 is half a step on.
        assert_eq!(phase(deg(0.0) - deg(-22.5), 24, false), Some(0.5));
        // 8 round, the first on the sector's other plane: at the start.
        assert_eq!(phase(deg(22.5) - deg(-22.5), 8, false), Some(0.0));
        assert_eq!(phase(deg(-22.5) - deg(-22.5), 8, false), Some(0.0));
        // 10 degrees on is no share the file shows: the angle stays.
        assert_eq!(phase(deg(10.0) - deg(-22.5), 8, false), None);
        // A quarter only for rings every other of which is turned on.
        assert_eq!(phase(deg(1.875) - deg(-22.5), 48, false), None);
        assert_eq!(phase(deg(1.875) - deg(-22.5), 48, true), Some(0.25));
        // A millionth of a degree off is still it; a thousandth is not.
        assert_eq!(phase(deg(1e-6) - deg(-22.5), 24, false), Some(0.5));
        assert_eq!(phase(deg(1e-3) - deg(-22.5), 24, false), None);
    }
}
