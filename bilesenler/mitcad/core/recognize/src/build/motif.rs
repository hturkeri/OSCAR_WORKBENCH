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
        // Rings stacked along a slant: a count of their own kind.
        if let Some(stack) = motif::stack(profile)
            && self.stacked(frame, profile, &stack)?
        {
            return Ok(true);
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

    /// The turned base as stacked rings: false where the features do
    /// not measure as the outline turned, and nothing is left of them.
    fn stacked(
        &mut self,
        frame: &Frame,
        profile: &Profile,
        stack: &motif::Stack,
    ) -> Result<bool, String> {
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
        match self.rings(frame, profile, stack, want) {
            Ok(()) => Ok(true),
            Err(e) => {
                crate::convert::trace(&format!("  rings: not taken: {e}"));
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

    /// Stacked rings as a count. A ring moved outward is no turn of the
    /// same sketch, so no pattern of a revolve makes them: their
    /// sections are made as a thin slab in the meridian plane (the first
    /// ring, the one after it with a pattern along the slant of
    /// `Ring_N - 2`, the last at its place by the count), and the slab's
    /// face in that plane is turned about the axis. Taken where that
    /// body measures as the outline turned.
    fn rings(
        &mut self,
        frame: &Frame,
        profile: &Profile,
        st: &motif::Stack,
        want: f64,
    ) -> Result<(), String> {
        let plane = self.base_plane(frame)?;
        self.dress.share = Share::None;
        let from = self.made.mark();
        let n = self.parameter(
            "Ring_N",
            format!("{}", st.count),
            "how many rings, three or more: the first, the last and those between",
        )?;
        let x = self.length(
            "Ring_X",
            st.start[0],
            "where the first ring starts along the axis",
        )?;
        let r = self.length("Ring_R", st.start[1], "the first ring's inner radius")?;
        let t = self.length("Ring_T", st.thickness, "a ring's thickness")?;
        let sx = self.length(
            "Ring_Step_X",
            st.step[0],
            "from one ring to the next along the axis",
        )?;
        let sr = self.length(
            "Ring_Step_R",
            st.step[1],
            "from one ring to the next off the axis",
        )?;
        let l = self.length(
            "Ring_L",
            st.length,
            "how long a ring is, with its lip over the next",
        )?;
        let last = self.length("Ring_Last_L", st.last, "how long the last ring is")?;
        let w = self.length(
            "Ring_Web_W",
            st.web,
            "how wide the web is that joins a ring to the one before",
        )?;
        // A ring's corners as values: the `k`-th, `long` its length.
        let ring = |k: &str, long: &str| -> Vec<(String, String)> {
            let (a, b) = match k {
                "0" => (x.clone(), r.clone()),
                "1" => (format!("{x} + {sx}"), format!("{r} + {sr}")),
                _ => (format!("{x} + {k} * {sx}"), format!("{r} + {k} * {sr}")),
            };
            let mut out = vec![
                (a.clone(), b.clone()),
                (format!("{a} + {long}"), b.clone()),
                (format!("{a} + {long}"), format!("{b} + {t}")),
            ];
            if k == "0" {
                out.push((a, format!("{b} + {t}")));
            } else {
                out.extend([
                    (format!("{a} - {w}"), format!("{b} + {t}")),
                    (format!("{a} - {w}"), format!("{b} + {t} - {sr}")),
                    (a, format!("{b} + {t} - {sr}")),
                ]);
            }
            out
        };
        // A sketch of corners placed by values and the lines between;
        // with `slant`, a line from its first corner one step on.
        let sketch = |b: &mut Self,
                      name: &str,
                      at: &[P2],
                      values: &[(String, String)],
                      slant: bool|
         -> Result<(String, Option<String>), String> {
            let mut list =
                vec![json!({"id": "p1", "type": "point", "at": [0.0, 0.0], "fixed": true})];
            let mut ds: Vec<Value> = Vec::new();
            let mut place = |list: &mut Vec<Value>, p: P2, v: &(String, String)| {
                let id = format!("p{}", list.len() + 1);
                list.push(json!({"id": id, "type": "point", "at": [tidy(p[0]), tidy(p[1])]}));
                for (kind, value) in [("horizontal_distance", &v.0), ("vertical_distance", &v.1)] {
                    ds.push(
                        json!({"id": format!("k{}", ds.len() + 1), "type": kind, "a": "p1",
                                   "b": id, "value": value, "signed": true}),
                    );
                }
                id
            };
            let ids: Vec<String> = at
                .iter()
                .zip(values)
                .map(|(p, v)| place(&mut list, *p, v))
                .collect();
            let far = slant.then(|| {
                place(
                    &mut list,
                    [at[0][0] + st.step[0], at[0][1] + st.step[1]],
                    &(
                        format!("{} + {sx}", values[0].0),
                        format!("{} + {sr}", values[0].1),
                    ),
                )
            });
            for i in 0..ids.len() {
                list.push(json!({"id": format!("c{}", 101 + i), "type": "line",
                                 "start": ids[i], "end": ids[(i + 1) % ids.len()]}));
            }
            let line = far.map(|far| {
                list.push(
                    json!({"id": "c200", "type": "line", "start": ids[0], "end": far,
                                 "construction": true}),
                );
                "c200".to_owned()
            });
            let uid = b.feature(
                &format!("{name} sketch"),
                json!({"type": "sketch", "plane": plane, "entities": list, "dimensions": ds}),
            )?;
            let held = b.lab.cad.query(&json!({"query": "sketch", "uid": uid}))?;
            if held["dof"].as_u64() != Some(0) {
                return Err(format!(
                    "the {name}'s sketch is not held: dof {}",
                    held["dof"]
                ));
            }
            Ok((uid, line))
        };
        let within = |p: &[P2]| [0.5 * (p[0][0] + p[1][0]), 0.5 * (p[1][1] + p[2][1])];
        let slab = |b: &mut Self, name: &str, sketch: &str, p: &[P2], onto: Option<&str>| {
            let regions = b.lab.regions(sketch, &[within(p)])?;
            let mut def = json!({"type": "extrude", "profiles": regions,
                                 "operation": if onto.is_some() { "join" } else { "new_body" },
                                 "extent": {"type": "distance", "distance": 1}});
            if let Some(body) = onto {
                def["participants"] = json!([body]);
            }
            b.feature(name, def)
        };
        let corners = st.ring(0);
        let (first, _) = sketch(self, "Ring first", &corners, &ring("0", &l), false)?;
        let seed = slab(self, "Ring first", &first, &corners, None)?;
        let section = self.lab.made(&seed)?;
        let [section] = &section[..] else {
            return Err("the first ring's section is several bodies".to_owned());
        };
        let section = section.clone();
        let corners = st.ring(1);
        let (next, slant) = sketch(self, "Ring", &corners, &ring("1", &l), true)?;
        let between = slab(self, "Ring", &next, &corners, Some(&section))?;
        self.feature(
            "Ring row",
            json!({"type": "rectangular_pattern",
                   "objects": {"type": "features", "features": [between]},
                   "direction1": {"axis": {"sketch": next, "curve": slant.ok_or("no slant")?},
                                  "quantity": format!("{n} - 2"),
                                  "distance": format!("sqrt({sx} * {sx} + {sr} * {sr})")},
                   "distance_type": "spacing"}),
        )?;
        let corners = st.ring(st.count - 1);
        let (end, _) = sketch(
            self,
            "Ring last",
            &corners,
            &ring(&format!("({n} - 1)"), &last),
            false,
        )?;
        slab(self, "Ring last", &end, &corners, Some(&section))?;
        // The slab's one face in the meridian plane: the first ring's
        // name of it, which all the rings joined to it share.
        let faces = self
            .lab
            .cad
            .query(&json!({"query": "faces", "body": section}))?;
        let faces = faces
            .as_array()
            .or_else(|| faces["faces"].as_array())
            .cloned()
            .unwrap_or_default();
        let start = format!("{seed}:start(");
        let face = faces
            .iter()
            .flat_map(|f| f["names"].as_array().cloned().unwrap_or_default())
            .filter_map(|v| v.as_str().map(str::to_owned))
            .find(|name| name.starts_with(&start))
            .ok_or("the section has no face in the meridian plane")?;
        self.feature(
            "body",
            json!({"type": "revolve", "profile_face": {"body": section, "face": face},
                   "extent": {"type": "full"}, "operation": "new_body",
                   "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}}),
        )?;
        self.feature(
            "Ring section",
            json!({"type": "remove_body", "bodies": [section]}),
        )?;
        self.gather()?;
        let [body] = &self.pieces[..] else {
            return Err(format!("the rings leave {} bodies", self.pieces.len()));
        };
        let body = body.clone();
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
        let made = self.made.since(from);
        self.counted.push(Counted {
            name: "Ring".to_owned(),
            kind: "stacked ring",
            count: st.count,
            parameters: made.parameters,
            features: made.features,
        });
        Ok(())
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
        // A folded wall first: its count then drives its cell. Else the
        // cell as the file has it.
        let folded = motif::zigzag(profile, &cells);
        for zig in [folded.as_ref(), None] {
            if zig.is_none() && folded.is_none() {
                continue;
            }
            match self.cells(frame, &cells, zig, from, to, &want) {
                Ok(()) => return Ok(true),
                Err(e) => {
                    crate::convert::trace(&format!("  cells: not taken: {e}"));
                    self.lab.back(mark)?;
                    self.names.used = used.clone();
                    self.made.back(log);
                    self.pieces.clear();
                    self.counted.clear();
                }
            }
        }
        if folded.is_none() {
            match self.cells(frame, &cells, None, from, to, &want) {
                Ok(()) => return Ok(true),
                Err(e) => {
                    crate::convert::trace(&format!("  cells: not taken: {e}"));
                    self.lab.back(mark)?;
                    self.names.used = used;
                    self.made.back(log);
                    self.pieces.clear();
                    self.counted.clear();
                }
            }
        }
        Ok(false)
    }

    /// The sketch of one wave of a folded wall, driven by the count:
    /// the bends' centres and the ends on the two rays are placed from
    /// the band's centre by values that follow from `Wave_N` (half a
    /// wave's angle, the walls' lean, how far the bends' centres are
    /// out), the walls are tangent to the bends. Its uid, a point in it
    /// and the count's parameter.
    fn folded_cell(
        &mut self,
        plane: &str,
        z: &motif::Zigzag,
    ) -> Result<(String, P2, String), String> {
        let n = self.parameter(
            "Wave_N",
            format!("{}", z.count),
            "how many round the band: the wave's angle and its walls follow, the band stays closed",
        )?;
        let crest = self.length(
            "Wave_Crest_R",
            z.crest,
            "from the centre to the corners of the wall's centre line at the crests, were they sharp",
        )?;
        let root = self.length(
            "Wave_Root_R",
            z.root,
            "from the centre to the corners of the wall's centre line at the roots, were they sharp",
        )?;
        let crest_bend = self.length(
            "Wave_Crest_Bend",
            z.crest_bend,
            "the radius of the centre line's bend at a crest",
        )?;
        let root_bend = self.length(
            "Wave_Root_Bend",
            z.root_bend,
            "the radius of the centre line's bend at a root",
        )?;
        let t = self.length("Wave_T", z.thickness, "the wall's thickness")?;
        let angle = self.angle("Wave_Angle", z.angle, "of the first root about the centre")?;
        let half = self.parameter(
            "Wave_Half",
            format!("180 deg / {n}"),
            "half a wave's angle about the centre: follows from the count",
        )?;
        let lean = self.parameter(
            "Wave_Lean",
            format!("atan2(sin({half}), cos({half}) - {root} / {crest})"),
            "of a wall to the ray through its root: follows from the count and the corners",
        )?;
        let out = self.parameter(
            "Wave_Crest_C",
            format!("{crest} - {crest_bend} / sin({lean} - {half})"),
            "from the centre to the centre of a crest's bend: follows",
        )?;
        let inn = self.parameter(
            "Wave_Root_C",
            format!("{root} + {root_bend} / sin({lean})"),
            "from the centre to the centre of a root's bend: follows",
        )?;
        let (centers, sides) = z.points(z.count);
        let mut list: Vec<Value> = Vec::new();
        let point = |p: P2, list: &mut Vec<Value>| {
            let id = format!("p{}", list.len() + 1);
            list.push(json!({"id": id, "type": "point", "at": [tidy(p[0]), tidy(p[1])]}));
            id
        };
        let zero = format!("p{}", list.len() + 1);
        list.push(
            json!({"id": zero, "type": "point", "at": [tidy(z.center[0]), tidy(z.center[1])],
                         "fixed": true}),
        );
        let c: Vec<String> = centers.iter().map(|p| point(*p, &mut list)).collect();
        let ids: Vec<Vec<String>> = sides
            .iter()
            .map(|side| side.iter().map(|p| point(*p, &mut list)).collect())
            .collect();
        let (mut ks, mut ds): (Vec<Value>, Vec<Value>) = (Vec::new(), Vec::new());
        // A point `r` from the centre at an angle from the first root's.
        let place = |p: &str, r: &str, turn: &str, ds: &mut Vec<Value>| {
            for (kind, f) in [("horizontal_distance", "cos"), ("vertical_distance", "sin")] {
                ds.push(
                    json!({"id": format!("k{}", ds.len() + 1), "type": kind, "a": zero, "b": p, "signed": true,
                               "value": format!("({r}) * {f}({angle}{turn})")}),
                );
            }
        };
        let (before, after) = (format!(" - {half}"), format!(" + {half}"));
        place(&c[0], &out, &before, &mut ds);
        place(&c[1], &inn, "", &mut ds);
        place(&c[2], &out, &after, &mut ds);
        let mut curve = 0;
        let mut inside = Vec::new();
        for (side, sign) in ids.iter().zip(["+", "-"]) {
            // Where the side starts and ends on the two rays.
            let reach = format!("{out} + {crest_bend} {sign} {t} / 2");
            place(&side[0], &reach, &before, &mut ds);
            place(&side[5], &reach, &after, &mut ds);
            let mut arc = |center: usize, a: usize, b: usize, list: &mut Vec<Value>| {
                // Counter-clockwise from its start, the short way round.
                let (o, p, q) = (
                    centers[center],
                    sides[usize::from(sign == "-")][a],
                    sides[usize::from(sign == "-")][b],
                );
                let cross = (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0]);
                let (a, b) = if cross > 0.0 { (a, b) } else { (b, a) };
                curve += 1;
                let id = format!("c{}", 100 + curve);
                list.push(json!({"id": id, "type": "arc", "center": c[center],
                                 "start": side[a], "end": side[b]}));
                id
            };
            let arcs = [
                arc(0, 0, 1, &mut list),
                arc(1, 2, 3, &mut list),
                arc(2, 4, 5, &mut list),
            ];
            // The root's bend has its radius; the crests' have theirs
            // from where they start on the rays.
            let other = if sign == "+" { "-" } else { "+" };
            ds.push(
                json!({"id": format!("k{}", ds.len() + 1), "type": "radius", "curve": arcs[1],
                           "value": format!("{root_bend} {other} {t} / 2")}),
            );
            for (a, b, first, second) in [(1, 2, 0, 1), (3, 4, 1, 2)] {
                curve += 1;
                let line = format!("c{}", 100 + curve);
                list.push(json!({"id": line, "type": "line", "start": side[a], "end": side[b]}));
                ks.push(json!({"id": format!("k{}", ks.len() + 1001), "type": "tangent", "a": line, "b": arcs[first], "at": side[a]}));
                ks.push(json!({"id": format!("k{}", ks.len() + 1001), "type": "tangent", "a": line, "b": arcs[second], "at": side[b]}));
            }
            inside.push(sides[usize::from(sign == "-")][3]);
            inside.push(sides[usize::from(sign == "-")][4]);
        }
        // Closed along the two rays.
        for end in [0, 5] {
            curve += 1;
            list.push(json!({"id": format!("c{}", 100 + curve), "type": "line",
                             "start": ids[0][end], "end": ids[1][end]}));
        }
        let inside = [
            0.25 * inside.iter().map(|p| p[0]).sum::<f64>(),
            0.25 * inside.iter().map(|p| p[1]).sum::<f64>(),
        ];
        let sketch = self.feature(
            "Wave outline",
            json!({"type": "sketch", "plane": plane, "entities": list, "constraints": ks, "dimensions": ds}),
        )?;
        Ok((sketch, inside, n))
    }

    fn cells(
        &mut self,
        frame: &Frame,
        cells: &motif::Cells,
        folded: Option<&motif::Zigzag>,
        from: f64,
        to: f64,
        want: &Facts,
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
        let (sketch, inside, count) = match folded {
            Some(z) => {
                let (sketch, inside, n) = self.folded_cell(&plane, z)?;
                (sketch, vec![inside], Some(n))
            }
            None => (
                self.outline("Wave", &plane, &cells.cell, cells.center, &mut shared)?,
                cells.cell.inside.clone(),
                None,
            ),
        };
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
        let regions = self.lab.regions(&sketch, &inside)?;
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
        // The one cell is where the outline has it, and of its form (a
        // folded wall's is cut along other lines than the file's: as
        // much, and the band then tells).
        let cell = facts(self.lab, &first)?;
        let mark = self.lab.mark();
        let plain =
            extruded_body(self.lab, &cross, &cells.cell, from, to).and_then(|b| match &b[..] {
                [one] => facts(self.lab, one),
                _ => Err("the plain cell is several bodies".to_owned()),
            });
        self.lab.back(mark)?;
        let plain = plain?;
        if folded.is_some() {
            if (cell.volume - plain.volume).abs() > ROUNDED * plain.volume {
                return Err(format!(
                    "the cell is another: volume {} for {}",
                    cell.volume, plain.volume
                ));
            }
        } else {
            alike("the cell", &cell, &plain)?;
        }
        let n = match count {
            Some(n) => n,
            None => self.parameter(
                "Wave_N",
                format!("{}", cells.count),
                "how many round the band: the cell is drawn as the file has it and does not \
                 follow, another count leaves gaps or overlaps",
            )?,
        };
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
            // Through the pattern alone where the kernel takes that: the
            // join then follows a smaller count too.
            let def = |follow: bool| {
                let mut d = json!({"type": "combine", "target": first, "tools": copies,
                                   "operation": "join"});
                if follow {
                    d["tools"] = json!([]);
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
        alike("the band", &facts(self.lab, &body)?, want)?;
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
