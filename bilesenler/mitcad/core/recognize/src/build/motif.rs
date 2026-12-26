// SPDX-License-Identifier: MIT
//! Counted motifs as features: the envelope of a turned outline, one
//! tooth, rib or groove as a revolve of its own and its pattern along the
//! axis; a count and a pitch are parameters. Taken only where the body
//! measures as the plain outline's.

use serde_json::{Value, json};

use crate::arrangement::{Curve, P2};
use crate::plan::base::{extruded_body, turned_body};
use crate::plan::motif::{self, Motif};
use crate::plan::rows::{centred, past_end};
use crate::plan::{Plane, Profile, entities, tidy};
use crate::turned::Frame;

use super::sketch::Share;
use super::{Builder, Labels};

/// A counted motif as it was made, for the report.
#[derive(Debug, Clone)]
pub struct Counted {
    /// `Tooth`, `Groove2`.
    pub name: String,
    /// What it is called in the report.
    pub kind: &'static str,
    pub count: usize,
    pub parameters: Vec<String>,
    pub features: Vec<String>,
}

/// Volumes nearer than this share of the body are the same.
const SAME: f64 = 1e-7;
/// The same for a cell turned many times: its walls' angles and places
/// are values rounded to the sixth decimal, and every copy has the
/// rounding of the one. Still far inside what the check of the body asks.
const ROUNDED: f64 = 5e-6;

/// What is measured of a body to tell it from another with no boolean of
/// faces that lie on one another, which gives no volume to trust: the
/// measure of the check of the whole body, here ten times as near.
struct Facts {
    volume: f64,
    area: f64,
    center: crate::geom::Vec3,
}

fn facts(lab: &mut crate::lab::Lab, uid: &str) -> Result<Facts, String> {
    lab.bodies()?
        .into_iter()
        .find(|b| b.uid == uid)
        .map(|b| Facts {
            volume: b.volume,
            area: b.area,
            center: b.center,
        })
        .ok_or_else(|| format!("{uid} is not there"))
}

fn alike(what: &str, a: &Facts, b: &Facts) -> Result<(), String> {
    use crate::geom::{norm, sub};
    let moved = norm(sub(a.center, b.center));
    if (a.volume - b.volume).abs() > ROUNDED * b.volume
        || (a.area - b.area).abs() > ROUNDED * b.area
        || moved > ROUNDED * b.volume.cbrt().max(1.0)
    {
        return Err(format!(
            "{what} is another: volume {} for {}, area {} for {}, {moved} mm off",
            a.volume, b.volume, a.area, b.area
        ));
    }
    Ok(())
}

impl Builder<'_, '_> {
    /// The turned base as an envelope and counted motifs on it. False
    /// where the outline has none or the features do not measure as the
    /// outline turned: nothing is left of the attempt then.
    pub fn base_motifs(&mut self, frame: &Frame, profile: &Profile) -> Result<bool, String> {
        if std::env::var_os("MITCAD_RECOGNIZE_NO_MOTIFS").is_some() {
            return Ok(false);
        }
        let Some(split) = motif::split(profile, &[0]) else {
            return Ok(false);
        };
        // What the outline measures, turned as it is.
        let mark = self.lab.mark();
        let want = turned_body(self.lab, frame, profile, None)
            .and_then(|b| Ok((self.lab.volumes(&b)?, b.len())));
        self.lab.back(mark)?;
        let Ok((want, 1)) = want else {
            return Ok(false);
        };
        let used = self.names.used.clone();
        let log = self.made.mark();
        let dress = (
            self.dress.known.clone(),
            self.dress.share,
            self.meridian.clone(),
        );
        let made = self.motifs(frame, profile, &split.envelope, &split.motifs, want);
        match made {
            Ok(()) => Ok(true),
            Err(e) => {
                crate::convert::trace(&format!("  motifs: not taken: {e}"));
                self.lab.back(mark)?;
                self.names.used = used;
                self.made.back(log);
                (self.dress.known, self.dress.share, self.meridian) = dress;
                self.pieces.clear();
                self.counted.clear();
                Ok(false)
            }
        }
    }

    fn motifs(
        &mut self,
        frame: &Frame,
        profile: &Profile,
        envelope: &Profile,
        motifs: &[Motif],
        want: f64,
    ) -> Result<(), String> {
        let plane = self.base_plane(frame)?;
        let labels = Labels {
            along: "X",
            away: "R",
            radius: "Round",
        };
        let loose = self.made.undimensioned.len();
        let sketch =
            self.profile_sketch("profile", &plane, envelope, [0.0, 0.0], &labels, false)?;
        if self.made.undimensioned.len() > loose {
            return Err("the envelope takes no dimensions".to_owned());
        }
        let regions = self.lab.regions(&sketch, &envelope.inside)?;
        self.feature(
            "body",
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"}, "operation": "new_body",
                   "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
        )?;
        self.gather()?;
        if self.pieces.len() != 1 {
            return Err("the envelope is several bodies".to_owned());
        }
        for (k, m) in motifs.iter().enumerate() {
            // `Tooth`, and `Tooth2` for a second kind of tooth.
            let before = motifs[..k].iter().filter(|o| o.stem() == m.stem()).count();
            let stem = match before {
                0 => m.stem().to_owned(),
                n => format!("{}{}", m.stem(), n + 1),
            };
            let from = self.made.mark();
            let sketch = self.motif_sketch(&stem, &plane, m)?;
            let dof = self
                .lab
                .cad
                .query(&json!({"query": "sketch", "uid": sketch}))?;
            if dof["dof"].as_u64() != Some(0) {
                return Err(format!(
                    "the {stem}'s sketch is not held: dof {}",
                    dof["dof"]
                ));
            }
            let regions = self.lab.regions(&sketch, &[m.inside])?;
            let seed = self.feature(
                &stem,
                json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"},
                       "operation": if m.adds { "join" } else { "cut" }, "participants": self.pieces,
                       "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
            )?;
            // A row with equal margins to both ends of the length it
            // stands on is spaced between them: one more lies on it too.
            let (start, width) = m.foot();
            let own = |b: &Self, v: &str| {
                let name = format!("{}_{stem}_{v}", b.prefix);
                b.made.parameters[from[0]..].contains(&name).then_some(name)
            };
            let on = m.length(envelope).filter(|_| m.pitch > 0.0);
            let fits = on.and_then(|(lo, hi)| {
                let margin = centred(start, m.pitch, m.count, (lo, hi - width))?;
                Some((margin, lo, hi, own(self, "X")?, own(self, "W")?))
            });
            let past = on.is_some_and(|(_, hi)| past_end(start, m.pitch, m.count, hi - width));
            let n = self.parameter(
                &format!("{stem}_N"),
                format!("{}", m.count),
                if fits.is_none() && past {
                    "how many along the axis: one more lies past the end of the part \
                     (the row is not centred on its length, its pitch is kept)"
                } else {
                    "how many along the axis"
                },
            )?;
            let (distance, by) = match fits {
                Some((margin, lo, hi, x, w)) => (
                    self.margins((&stem, ""), margin, (lo, hi), &x, Some(&w), None)?,
                    "extent",
                ),
                None => (
                    self.length(
                        &format!("{stem}_Pitch"),
                        m.pitch,
                        "from one to the next along the axis",
                    )?,
                    "spacing",
                ),
            };
            self.feature(
                &format!("{stem} row"),
                json!({"type": "rectangular_pattern",
                       "objects": {"type": "features", "features": [seed]},
                       "direction1": {"axis": {"origin": frame.axis.origin, "direction": frame.axis.dir},
                                      "quantity": n, "distance": distance},
                       "distance_type": by}),
            )?;
            let made = self.made.since(from);
            self.counted.push(Counted {
                name: stem,
                kind: match m.stem() {
                    "Groove" => "groove",
                    "Rib" => "rib",
                    _ => "tooth",
                },
                count: m.count,
                parameters: made.parameters,
                features: made.features,
            });
        }
        self.gather()?;
        let [body] = &self.pieces[..] else {
            return Err("the motifs leave several bodies".to_owned());
        };
        let body = body.clone();
        // The same solid as the outline turned: as much, and all of it
        // shared.
        let got = self.lab.volume(&body)?;
        if (got - want).abs() > SAME * want {
            return Err(format!("volume {got} for {want}"));
        }
        let mark = self.lab.mark();
        let shared = turned_body(self.lab, frame, profile, None)
            .and_then(|b| self.lab.interference(&b, &body));
        self.lab.back(mark)?;
        let shared = shared?;
        if (shared - want).abs() > SAME * want {
            return Err(format!("shares {shared} of {want}"));
        }
        Ok(())
    }

    /// One motif's sketch: where it starts along the axis (`_X`), the
    /// level it stands on (the base's value of it), how wide it is on the
    /// level (`_W`) and how high (`_H`); a tooth with a flat tip in its
    /// middle has `_Tip_W`. One with arcs is dimensioned point by point.
    fn motif_sketch(&mut self, stem: &str, plane: &str, m: &Motif) -> Result<String, String> {
        let profile = m.profile();
        let lines = profile.curves.iter().all(|c| c.curve == Curve::Line);
        if !lines {
            let (along, away, radius) = (
                format!("{stem}_X"),
                format!("{stem}_R"),
                format!("{stem}_Round"),
            );
            let labels = Labels {
                along: &along,
                away: &away,
                radius: &radius,
            };
            let loose = self.made.undimensioned.len();
            self.dress.share = Share::Take;
            let made = self.profile_sketch(stem, plane, &profile, [0.0, 0.0], &labels, false);
            self.dress.share = Share::None;
            if self.made.undimensioned.len() > loose {
                return Err(format!("the {stem}'s sketch takes no dimensions"));
            }
            return made;
        }
        let (mut list, ids, points) = entities(&profile);
        let zero = format!("p{}", list.len() + 1);
        list.push(json!({"id": zero, "type": "point", "at": [0.0, 0.0], "fixed": true}));
        let find = |p: P2| -> Result<usize, String> {
            points
                .iter()
                .position(|(_, q)| crate::arrangement::dist(*q, p) < crate::arrangement::MERGE)
                .ok_or_else(|| "a corner is no point of the sketch".to_owned())
        };
        // Dimensioned from its end nearer the origin.
        let (start, end) = {
            let (a, b) = (
                find(m.chain[0].start())?,
                find(m.chain[m.chain.len() - 1].end())?,
            );
            if points[a].1[0] <= points[b].1[0] {
                (a, b)
            } else {
                (b, a)
            }
        };
        let (mut ks, mut ds): (Vec<Value>, Vec<Value>) = (Vec::new(), Vec::new());
        let mut k = 0;
        let mut id = || {
            k += 1;
            format!("k{k}")
        };
        // Points an upright line joins are at one place along, those a
        // level line joins at one height.
        let mut class: [Vec<usize>; 2] = [(0..points.len()).collect(), (0..points.len()).collect()];
        for (cid, a, b) in &ids {
            let at = |p: &str| points.iter().position(|(q, _)| q == p);
            let (Some(i), Some(j)) = (at(a), at(b)) else {
                continue;
            };
            for (axis, kind) in [(0, "vertical"), (1, "horizontal")] {
                if tidy(points[i].1[axis]) == tidy(points[j].1[axis]) {
                    ks.push(json!({"id": id(), "type": kind, "line": cid}));
                    let (from, to) = (class[axis][j], class[axis][i]);
                    class[axis]
                        .iter_mut()
                        .filter(|x| **x == from)
                        .for_each(|x| *x = to);
                }
            }
        }
        let p0 = points[start].1;
        let x = self.length(
            &format!("{stem}_X"),
            p0[0],
            "where the first one starts along the axis",
        )?;
        ds.push(
            json!({"id": id(), "type": "horizontal_distance", "a": zero, "b": points[start].0,
                       "value": x, "signed": true}),
        );
        // The level: the base's own value of it.
        self.dress.share = Share::Take;
        let level = self.shared_length(1, p0[1], &format!("{stem}_R"), "the level it stands on");
        self.dress.share = Share::None;
        ds.push(
            json!({"id": id(), "type": "vertical_distance", "a": zero, "b": points[start].0,
                       "value": level?, "signed": true}),
        );
        // A flat tip in the middle of its foot: `(W - Tip_W) / 2` from
        // each end.
        let width = points[end].1[0] - p0[0];
        let tip = match &m.chain[..] {
            [a, b, c]
                if tidy(b.start()[1]) == tidy(b.end()[1])
                    && tidy(a.end()[0] - a.start()[0]) == tidy(c.end()[0] - c.start()[0])
                    && tidy(a.end()[0] - a.start()[0]) != 0.0 =>
            {
                Some((find(b.start())?, find(b.end())?, b.end()[0] - b.start()[0]))
            }
            _ => None,
        };
        let sign = |v: f64, p: &str| {
            if v < 0.0 {
                format!("-({p})")
            } else {
                p.to_owned()
            }
        };
        let mut done: [Vec<usize>; 2] = [vec![class[0][start]], vec![class[1][start]]];
        let w = self.length(
            &format!("{stem}_W"),
            width.abs(),
            "how wide it is at its foot",
        )?;
        if !done[0].contains(&class[0][end]) {
            ds.push(
                json!({"id": id(), "type": "horizontal_distance", "a": points[start].0,
                           "b": points[end].0, "value": sign(width, &w), "signed": true}),
            );
            done[0].push(class[0][end]);
        }
        if let Some((i, j, flat)) = tip {
            let t = self.length(
                &format!("{stem}_Tip_W"),
                flat.abs(),
                "how wide it is at its tip",
            )?;
            for p in [i, j] {
                let near = (points[p].1[0] - p0[0]).abs() < 0.5 * width.abs();
                let v = format!("({w} {} {t}) / 2", if near { '-' } else { '+' });
                ds.push(
                    json!({"id": id(), "type": "horizontal_distance", "a": points[start].0,
                               "b": points[p].0, "value": sign(width, &v), "signed": true}),
                );
                done[0].push(class[0][p]);
            }
        }
        // The other places along and the heights, the largest height `_H`.
        let mut order: Vec<usize> = (0..points.len()).collect();
        order.sort_by(|&a, &b| {
            (points[b].1[1] - p0[1])
                .abs()
                .total_cmp(&(points[a].1[1] - p0[1]).abs())
        });
        let mut named = [1usize, 0usize];
        for i in order {
            for (axis, kind, letter, what) in [
                (
                    0,
                    "horizontal_distance",
                    "W",
                    "a place along it from its start",
                ),
                (
                    1,
                    "vertical_distance",
                    if m.adds { "H" } else { "Depth" },
                    "how far it reaches from its level",
                ),
            ] {
                if done[axis].contains(&class[axis][i]) {
                    continue;
                }
                done[axis].push(class[axis][i]);
                let v = points[i].1[axis] - p0[axis];
                named[axis] += 1;
                let name = match named[axis] {
                    1 => format!("{stem}_{letter}"),
                    n => format!("{stem}_{letter}{n}"),
                };
                let p = self.length(&name, v.abs(), what)?;
                ds.push(
                    json!({"id": id(), "type": kind, "a": points[start].0, "b": points[i].0,
                               "value": sign(v, &p), "signed": true}),
                );
            }
        }
        self.feature(
            &format!("{stem} sketch"),
            json!({"type": "sketch", "plane": plane, "entities": list, "constraints": ks, "dimensions": ds}),
        )
    }
}

impl Builder<'_, '_> {
    /// A pushed base whose outline is the same after a turn of 360°/N
    /// about a point (a corrugated strip): one cell of it between two
    /// cuts across the wall, pushed, and its copies round that point
    /// joined to it; N is a parameter. The cell keeps its form when N
    /// changes, so the band closes only at the N it was read with.
    /// False where the outline is no such band or the features do not
    /// measure as the outline pushed: nothing is left of the attempt.
    pub fn extruded_cells(
        &mut self,
        frame: &Frame,
        profile: &Profile,
        from: f64,
        to: f64,
    ) -> Result<bool, String> {
        if std::env::var_os("MITCAD_RECOGNIZE_NO_MOTIFS").is_some() {
            return Ok(false);
        }
        let Some(cells) = motif::cells(profile) else {
            return Ok(false);
        };
        let cross = frame.cross_plane();
        let mark = self.lab.mark();
        let want = extruded_body(self.lab, &cross, profile, from, to).and_then(|b| match &b[..] {
            [one] => facts(self.lab, one),
            _ => Err("several bodies".to_owned()),
        });
        self.lab.back(mark)?;
        let Ok(want) = want else {
            return Ok(false);
        };
        let used = self.names.used.clone();
        let log = self.made.mark();
        let made = self.cells(frame, &cells, from, to, want);
        match made {
            Ok(()) => Ok(true),
            Err(e) => {
                crate::convert::trace(&format!("  cells: not taken: {e}"));
                self.lab.back(mark)?;
                self.names.used = used;
                self.made.back(log);
                self.pieces.clear();
                self.counted.clear();
                Ok(false)
            }
        }
    }

    fn cells(
        &mut self,
        frame: &Frame,
        cells: &motif::Cells,
        from: f64,
        to: f64,
        want: Facts,
    ) -> Result<(), String> {
        use crate::geom::{add, mul};
        let cross = frame.cross_plane();
        let start = Plane {
            origin: add(cross.origin, mul(frame.axis.dir, from)),
            ..cross
        };
        let plane = self.feature("base plane", start.fixed())?;
        let from_mark = self.made.mark();
        let mut shared = Vec::new();
        let loose = self.made.undimensioned.len();
        let sketch = self.outline("Wave", &plane, &cells.cell, cells.center, &mut shared)?;
        if self.made.undimensioned.len() > loose {
            return Err("the cell takes no dimensions".to_owned());
        }
        let held = self
            .lab
            .cad
            .query(&json!({"query": "sketch", "uid": sketch}))?;
        if held["dof"].as_u64() != Some(0) {
            return Err(format!(
                "the cell's sketch is not held: dof {}",
                held["dof"]
            ));
        }
        let regions = self.lab.regions(&sketch, &cells.cell.inside)?;
        let h = self.length("H", to - from, "how far the outline is pushed")?;
        let seed = self.feature(
            "Wave",
            json!({"type": "extrude", "profiles": regions, "operation": "new_body",
                   "extent": {"type": "distance", "distance": h}}),
        )?;
        let first = self.lab.made(&seed)?;
        let [first] = &first[..] else {
            return Err("the cell is several bodies".to_owned());
        };
        let first = first.clone();
        // The one cell is where the outline has it, and of its form.
        let cell = facts(self.lab, &first)?;
        let mark = self.lab.mark();
        let plain =
            extruded_body(self.lab, &cross, &cells.cell, from, to).and_then(|b| match &b[..] {
                [one] => facts(self.lab, one),
                _ => Err("the plain cell is several bodies".to_owned()),
            });
        self.lab.back(mark)?;
        alike("the cell", &cell, &plain?)?;
        let n = self.parameter(
            "Wave_N",
            format!("{}", cells.count),
            "how many round the band",
        )?;
        let center = add(
            start.origin,
            add(mul(start.x, cells.center[0]), mul(start.y, cells.center[1])),
        );
        let pattern = self.feature(
            "Wave row",
            json!({"type": "circular_pattern",
                   "objects": {"type": "features", "features": [seed]},
                   "quantity": n, "angle": "360 deg",
                   "axis": {"origin": center, "direction": frame.axis.dir}}),
        )?;
        let copies: Vec<String> = self
            .lab
            .uids()?
            .into_iter()
            .filter(|u| !self.before.contains(u) && *u != first)
            .collect();
        if !copies.is_empty() {
            let def = |follow: bool| {
                let mut d = json!({"type": "combine", "target": first, "tools": copies,
                                   "operation": "join"});
                if follow {
                    d["tool_features"] = json!([pattern]);
                }
                d
            };
            let mark = self.lab.mark();
            if self.feature("Wave join", def(true)).is_err() {
                self.lab.back(mark)?;
                self.feature("Wave join", def(false))?;
            }
        }
        self.gather()?;
        let [body] = &self.pieces[..] else {
            return Err(format!("the cells leave {} bodies", self.pieces.len()));
        };
        let body = body.clone();
        alike("the band", &facts(self.lab, &body)?, &want)?;
        let made = self.made.since(from_mark);
        self.counted.push(Counted {
            name: "Wave".to_owned(),
            kind: "wave",
            count: cells.count,
            parameters: made.parameters,
            features: made.features,
        });
        Ok(())
    }
}
