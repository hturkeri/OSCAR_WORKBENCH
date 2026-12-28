// SPDX-License-Identifier: MIT
//! Twisted vanes: a loft through sections of the lump, kept between the
//! turned faces. First through the sections the file's own surfaces hold
//! (`skinned`, `skin.rs`): the curves of its B-spline faces across the
//! stacking direction, with their poles and knots, at as many heights as
//! bring the loft's faces within `OFF` of the file's; where they are one
//! outline turned and scaled, as one sketch placed by named twists and
//! chords (`Twisted`). Else through sections cut at several
//! places along the radial line through it, run on past both ends. The sections are drawn alike first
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
use super::placed::{self, Shop};
use super::skin::{self, Likeness, Section, Stacked};
use super::sweep::held;
use super::{Seat, Seeds, Tool, ToolKind};

/// How far (mm) the faces of a loft may lie from the file's for the
/// loft to be the file's vane (tier `section`): what a chain of arcs may
/// be from the curve it stands for in an exact profile.
pub const OFF: f64 = curves::CHAIN;
/// The share of its lump such a loft may differ by in volume, area and
/// centre: below it a prism is taken as made without looking further
/// (`Bench::first`).
pub const NEAR: f64 = 1e-4;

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
    /// The first direction of the sections' planes, square to `out`.
    pub x: Vec3,
    /// The sections are the curves of the file's own surfaces.
    pub exact: bool,
    /// How far (mm) its free-form faces lie from the file's at most;
    /// infinite where that was not measured.
    pub off: f64,
    /// The sections are one outline turned and scaled.
    pub twisted: Option<Twisted>,
    /// The volume (mm3) a trial's loft must have before it is kept to
    /// its ring, which only takes away: the lump's, less what a loft may
    /// be beside it. 0 where the loft is not a trial of a lump.
    pub least: f64,
}

/// One section and where its copies stand: a twisted vane as a designer
/// draws it.
#[derive(Debug, Clone)]
pub struct Twisted {
    /// The first station's outline about its stacking point, its chord
    /// along the first direction.
    pub seed: Profile,
    /// The seed's chord and its width across it.
    pub chord: f64,
    pub thickness: f64,
    /// The stacking point in the coordinates of the sections' planes.
    pub at: P2,
    /// Each station's chord angle from the planes' first direction, its
    /// chord, and how far its stacking point is from the first's.
    pub turns: Vec<(f64, f64, P2)>,
}

/// The values of one station of a twisted loft, as the document reads
/// them.
struct Placing {
    height: String,
    size: String,
    width: String,
    twist: String,
    shift: Option<(String, String)>,
}

impl Twisted {
    /// The first section and what takes it to the others.
    fn of(first: &Section, likes: &[Likeness]) -> Option<Self> {
        let last = likes.last()?;
        // The point the turns leave where it is; without a turn, the
        // section's centre of area.
        let d = [1.0 - last.turn[0], -last.turn[1]];
        let size = d[0] * d[0] + d[1] * d[1];
        let at = if size > 1e-12 {
            let s = last.shift;
            [
                (s[0] * d[0] + s[1] * d[1]) / size,
                (s[1] * d[0] - s[0] * d[1]) / size,
            ]
        } else {
            curves::ring_measure(&first.ring).1
        };
        let ends = curves::chord(&first.ring);
        let (stagger, chord) = (curves::chord_angle(ends), dist(ends.0, ends.1));
        if chord <= 0.0 {
            return None;
        }
        let (s, c) = (-stagger).sin_cos();
        let map = move |p: P2| {
            let v = [p[0] - at[0], p[1] - at[1]];
            [v[0] * c - v[1] * s, v[0] * s + v[1] * c]
        };
        let turns = likes
            .iter()
            .map(|l| {
                let to = l.of(at);
                let off = [to[0] - at[0], to[1] - at[1]];
                let off = if dist(off, [0.0, 0.0]) < 1e-6 {
                    [0.0, 0.0]
                } else {
                    off
                };
                (stagger + l.angle(), chord * l.size(), off)
            })
            .collect();
        Some(Self {
            seed: first.profile.moved(&map),
            chord,
            thickness: curves::thickness(&first.ring, ends),
            at,
            turns,
        })
    }

    /// The stations' values as numbers.
    fn numbers(&self, stations: &[Station]) -> Vec<Placing> {
        self.turns
            .iter()
            .zip(stations)
            .map(|(t, s)| {
                let size = placed::exact(t.1 / self.chord);
                Placing {
                    height: placed::exact(s.at),
                    width: size.clone(),
                    size,
                    twist: format!("{} deg", placed::exact(t.0.to_degrees())),
                    shift: (t.2 != [0.0, 0.0])
                        .then(|| (placed::exact(t.2[0]), placed::exact(t.2[1]))),
                }
            })
            .collect()
    }

    /// The loft along the model's Z through copies of the seed, each
    /// scaled, turned and lifted to its station: the vane before it is
    /// put in its place.
    fn raw(&self, shop: &mut dyn Shop, name: &str, values: &[Placing]) -> Result<String, String> {
        let (_, region) = placed::seed_sketch(shop, name, &self.seed)?;
        let slab = shop.add(
            &format!("{name} seed"),
            json!({"type": "extrude", "profiles": [region], "operation": "new_body",
                   "extent": {"type": "distance", "distance": 1.0}}),
        )?;
        let slab = format!("{slab}.b0");
        let floor = placed::floor(shop, &slab)?;
        let mut helpers = vec![slab.clone()];
        let mut sections = Vec::new();
        for (k, v) in values.iter().enumerate() {
            let station = format!("{name} station {}", k + 1);
            let copy = shop.add(&station, placed::shift(&slab, true, "0", "0", &v.height))?;
            let body = format!("{copy}.b0");
            shop.add(
                &format!("{station} size"),
                placed::scale(&body, &v.size, &v.width),
            )?;
            shop.add(
                &format!("{station} twist"),
                placed::turn(&body, [0.0; 3], placed::Z, &v.twist),
            )?;
            if let Some((x, y)) = &v.shift {
                shop.add(
                    &format!("{station} offset"),
                    placed::shift(&body, false, x, y, "0"),
                )?;
            }
            sections.push(json!({"type": "face", "body": body,
                                 "face": format!("{copy}:inst1({floor})")}));
            helpers.push(body);
        }
        let loft = shop.add(
            name,
            json!({"type": "loft", "sections": sections, "operation": "new_body"}),
        )?;
        shop.add(
            &format!("{name} stations off"),
            json!({"type": "remove_body", "bodies": helpers}),
        )?;
        Ok(format!("{loft}.b0"))
    }
}

impl Loft {
    fn plane(&self, frame: &Frame, by: f64, at: f64) -> Plane {
        let a = frame.axis.dir;
        let out = crate::geom::turn(self.out, a, by);
        let x = crate::geom::turn(self.x, a, by);
        Plane {
            origin: add(self.origin, mul(out, at)),
            x,
            y: cross(out, x),
        }
    }

    /// Where the model's axes go for a twisted loft: the stacking line's
    /// point at height nothing, the planes' directions and the stacking
    /// direction.
    fn frame_of(&self, frame: &Frame, by: f64, twisted: &Twisted) -> (Vec3, Vec3, Vec3, Vec3) {
        let base = self.plane(frame, by, 0.0);
        let origin = add(
            base.origin,
            add(mul(base.x, twisted.at[0]), mul(base.y, twisted.at[1])),
        );
        (origin, base.x, base.y, base.normal())
    }

    /// The loft's body before it is cut to its ring, and the frame the
    /// model's axes stand for where it was made along them.
    #[allow(clippy::type_complexity)]
    fn raw(
        &self,
        lab: &mut Lab,
        frame: &Frame,
    ) -> Result<(String, Option<(Vec3, Vec3, Vec3, Vec3)>), String> {
        if let Some(twisted) = &self.twisted {
            let body = twisted.raw(lab, "", &twisted.numbers(&self.stations))?;
            return Ok((body, Some(self.frame_of(frame, 0.0, twisted))));
        }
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
        Ok((body, None))
    }

    /// How far (mm) the loft's free-form faces lie from the file's
    /// surfaces at most, between the heights `reach`: points of the
    /// made faces on a grid, each to the nearest point of the file's
    /// faces. The loft is made and undone.
    fn off_by(
        &self,
        lab: &mut Lab,
        frame: &Frame,
        file: &[crate::surfaces::Patch],
        reach: (f64, f64),
    ) -> Result<f64, String> {
        let mark = lab.mark();
        let made = self
            .raw(lab, frame)
            .and_then(|(body, put)| Ok((lab.cad.brep(&body)?, put)));
        lab.back(mark)?;
        let (brep, put) = made?;
        let skins = crate::surfaces::read(&brep).ok_or("the loft's faces were not read")?;
        if skins.patches.is_empty() {
            return Err("the loft has no free-form face".to_owned());
        }
        let mut worst: f64 = 0.0;
        let mut measured = 0;
        for patch in &skins.patches {
            for p in patch.samples(64, 32) {
                let p = match put {
                    Some((o, x, y, z)) => {
                        add(o, add(mul(x, p[0]), add(mul(y, p[1]), mul(z, p[2]))))
                    }
                    None => p,
                };
                let at = dot(sub(p, self.origin), self.out);
                if at < reach.0 || at > reach.1 {
                    continue;
                }
                measured += 1;
                let d = file
                    .iter()
                    .map(|f| f.distance(p))
                    .fold(f64::INFINITY, f64::min);
                worst = worst.max(d);
            }
        }
        if measured == 0 {
            return Err("no point of the loft lies at the lump's heights".to_owned());
        }
        Ok(worst)
    }
}

impl Loft {
    /// The loft's body kept to the ring between the turned faces.
    fn ends(&self, b: &mut Builder, name: &str, frame: &Frame, tool: &str) -> Result<(), String> {
        let axis = &frame.axis;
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
        Ok(())
    }

    /// One section sketch and its copies placed by values: the twist and
    /// the chord at the hub and at the tip, the stations between them on
    /// the even run from the one to the other and as far off it as the
    /// file's are, the first section's thickness, the heights of the
    /// first and the last.
    fn values(
        &self,
        b: &mut Builder,
        name: &str,
        twisted: &Twisted,
    ) -> Result<Vec<Placing>, String> {
        let turns = &twisted.turns;
        let last = turns.len() - 1;
        let hub = (turns[0].0, turns[0].1, self.stations[0].at);
        let tip = (turns[last].0, turns[last].1, self.stations[last].at);
        let twist = [
            b.angle(
                &format!("{name}_Twist_Hub"),
                hub.0,
                "the chord's angle from the first direction of its plane (the axis') at the first section",
            )?,
            b.angle(
                &format!("{name}_Twist_Tip"),
                tip.0,
                "the chord's angle at the last section; the sections between follow the run from hub to tip",
            )?,
        ];
        let chord = [
            b.length(
                &format!("{name}_Chord_Hub"),
                hub.1,
                "the first section's chord",
            )?,
            b.length(
                &format!("{name}_Chord_Tip"),
                tip.1,
                "the last section's chord",
            )?,
        ];
        let thickness = b.length(
            &format!("{name}_Thickness"),
            twisted.thickness,
            "the first section's width across its chord; every section's width goes with it and with its chord",
        )?;
        let height = [
            b.length(
                &format!("{name}_S_Hub"),
                hub.2,
                "how far along the stacking line the first section is (from the axis)",
            )?,
            b.length(
                &format!("{name}_S_Tip"),
                tip.2,
                "how far along the stacking line the last section is; the others stand at equal steps between",
            )?,
        ];
        // A value at station k on the even run from the first to the last.
        let run = |ends: &[String; 2], k: usize| {
            if k == 0 {
                ends[0].clone()
            } else if k == last {
                ends[1].clone()
            } else {
                format!("({} + ({} - {}) * {k} / {last})", ends[0], ends[1], ends[0])
            }
        };
        let even = |a: f64, z: f64, k: usize| a + (z - a) * k as f64 / last as f64;
        let mut values = Vec::new();
        for (k, t) in turns.iter().enumerate() {
            let inner = k > 0 && k < last;
            let mut angle = run(&twist, k);
            let mut size = run(&chord, k);
            if inner {
                let more = b.angle(
                    &format!("{name}_S{}_Twist", k + 1),
                    t.0 - even(hub.0, tip.0, k),
                    &format!(
                        "how far section {}'s chord angle is from the even run between hub and tip",
                        k + 1
                    ),
                )?;
                angle = format!("{angle} + {more}");
                let more = b.length(
                    &format!("{name}_S{}_Chord", k + 1),
                    t.1 - even(hub.1, tip.1, k),
                    &format!(
                        "how far section {}'s chord is from the even run between hub and tip",
                        k + 1
                    ),
                )?;
                size = format!("{size} + {more}");
            }
            let size = format!("({size}) / {} mm", tidy(twisted.chord));
            let shift = if t.2 == [0.0, 0.0] {
                None
            } else {
                Some((
                    b.length(
                        &format!("{name}_S{}_DX", k + 1),
                        t.2[0],
                        "how far the section's stacking point is from the first's, along the plane's first direction",
                    )?,
                    b.length(
                        &format!("{name}_S{}_DY", k + 1),
                        t.2[1],
                        "how far the section's stacking point is from the first's, across",
                    )?,
                ))
            };
            values.push(Placing {
                height: run(&height, k),
                width: format!("{size} * ({thickness} / {} mm)", tidy(twisted.thickness)),
                size,
                twist: angle,
                shift,
            });
        }
        crate::convert::trace(&format!(
            "  {name}: twist {} deg and chord {} to {} mm over {} mm, {} sections",
            degrees(tip.0 - hub.0),
            tidy(hub.1),
            tidy(tip.1),
            tidy(tip.2 - hub.2),
            turns.len()
        ));
        Ok(values)
    }

    /// A twisted vane of a row: [`Loft::values`], the loft, its place
    /// about the axis and its ends.
    fn build_twisted(
        &self,
        b: &mut Builder,
        seat: &Seat,
        twisted: &Twisted,
    ) -> Result<Seeds, String> {
        let (name, frame) = (seat.label, seat.frame);
        let axis = &frame.axis;
        let values = self.values(b, name, twisted)?;
        let tool = twisted.raw(b, name, &values)?;
        // Into place: fixed, at the angle nothing about the axis, then
        // turned about it by a value.
        let out = crate::geom::turn(self.out, axis.dir, seat.first);
        let at = if axis.parallel(out) {
            0.0
        } else {
            positive_angle(frame.angle(add(axis.origin, out)))
        };
        let (o, x, y, z) = self.frame_of(frame, seat.first - at, twisted);
        b.feature(&format!("{name} place"), placed::put(&tool, o, x, y, z))?;
        let angle = b.angle(
            &format!("{name}_Angle"),
            at,
            "where its stacking line is about the axis",
        )?;
        b.feature(
            &format!("{name} angle"),
            placed::turn(&tool, axis.origin, axis.dir, &angle),
        )?;
        self.ends(b, name, frame, &tool)?;
        Ok(Seeds {
            uids: vec![tool],
            bodies: true,
        })
    }
}

/// The loft through the sections the lump's own surfaces hold.
fn skinned(
    bench: &Bench,
    lab: &mut Lab,
    lump: &Lump,
    alive: &Alive,
    origin: Vec3,
    toward: Vec3,
    clip: &Profile,
) -> Option<(Loft, f64)> {
    let brep = lab.cad.brep(&alive.uid).ok()?;
    let Some(skins) = crate::surfaces::read(&brep) else {
        crate::convert::trace("  the lump's surfaces were not read");
        return None;
    };
    let Some(stack) = Stacked::read(&skins, origin, Some(toward)) else {
        crate::convert::trace(&format!(
            "  the lump's {} free-form surfaces ({} of other kinds) are no stack of sections",
            skins.patches.len(),
            skins.other
        ));
        return None;
    };
    let n = stack.n;
    let a = bench.frame.axis.dir;
    let x = sub(a, mul(n, dot(a, n)));
    let x = if norm(x) < 1e-6 {
        crate::geom::any_normal(n)
    } else {
        unit(x)
    };
    // As far as the surfaces reach; further where the lump does.
    let (lo, hi) = corners(&lump.shape)
        .map(|p| dot(sub(p, origin), n))
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
            (l.min(t), h.max(t))
        });
    let m = 0.1 * (hi - lo);
    let from = if lo < stack.range.0 - LINEAR {
        lo - m
    } else {
        stack.range.0
    };
    let to = if hi > stack.range.1 + LINEAR {
        hi + m
    } else {
        stack.range.1
    };
    let reach = (lo.max(stack.range.0), hi.min(stack.range.1));
    crate::convert::trace(&format!(
        "  the lump's faces are a stack of sections along {n:.5?}, {:.4} to {:.4} mm; the lump {lo:.4} to {hi:.4}",
        stack.range.0, stack.range.1
    ));
    let mut best: Option<Loft> = None;
    for count in [3usize, 5, 9, 17, 33] {
        if lab.out_of_time() {
            break;
        }
        let heights = (0..count).map(|k| from + (to - from) * k as f64 / (count - 1) as f64);
        let sections: Option<Vec<(f64, Section)>> = heights
            .map(|h| {
                let plane = Plane {
                    origin: add(origin, mul(n, h)),
                    x,
                    y: cross(n, x),
                };
                Some((h, stack.section(&plane, h)?))
            })
            .collect();
        let Some(sections) = sections else {
            crate::convert::trace("    a section of the stack is no closed outline");
            break;
        };
        let stations: Vec<Station> = sections
            .iter()
            .map(|(h, s)| station(*h, s.profile.clone(), &s.ring, true))
            .collect();
        let only: Vec<Section> = sections.into_iter().map(|s| s.1).collect();
        let twisted = skin::alike(&only).and_then(|likes| Twisted::of(&only[0], &likes));
        // One section placed by values first; else each as it is.
        let ways = if twisted.is_some() {
            vec![twisted, None]
        } else {
            vec![None]
        };
        let mut found = None;
        for twisted in ways {
            let mut made = Loft {
                origin,
                out: n,
                stations: stations.clone(),
                clip: clip.clone(),
                near: 0.0,
                x,
                exact: true,
                off: f64::INFINITY,
                twisted,
                least: 0.9 * lump.volume,
            };
            let what = if made.twisted.is_some() {
                "one section turned and scaled"
            } else {
                "the surfaces' own sections"
            };
            match made.off_by(lab, &bench.frame, &skins.patches, reach) {
                Ok(off) => {
                    crate::convert::trace(&format!(
                        "  loft through {count} of {what}: its faces off the file's by {off:.3e} mm"
                    ));
                    made.off = off;
                    found = Some(made);
                    break;
                }
                Err(e) => {
                    crate::convert::trace(&format!("  loft through {count} of {what}: {e}"));
                }
            }
        }
        let Some(made) = found else { continue };
        let done = made.off <= OFF;
        if best.as_ref().is_none_or(|b| made.off < b.off) {
            best = Some(made);
        }
        if done {
            break;
        }
    }
    // The nearest of them must be the lump by volume, area and centre
    // too, and all of the row's lumps together within what a body may
    // differ and be called made.
    let mut made = best?;
    let tool = Tool::Loft(Box::new(made.clone()));
    let near = beside(lab, &tool, bench, lump);
    crate::convert::trace(&format!(
        "  loft through {} sections: beside the lump by {near:?}",
        made.stations.len()
    ));
    let near = near.ok()?;
    let share = near * lump.volume * alive.equal as f64 / alive.whole;
    if share > 5e-5 {
        return None;
    }
    made.near = near;
    Some((made, near))
}

/// A body that is one free-form solid and nothing else (a single blade):
/// the loft through its surfaces' own sections along their stacking
/// direction, one section turned and scaled, where that is the body by
/// its faces (`OFF`) and by volume, area and centre. None where its
/// faces are no stack of sections that are alike, or the loft is not
/// the body.
pub fn solid(
    lab: &mut Lab,
    names: &mut crate::build::Names,
    label: &str,
    info: &crate::lab::BodyInfo,
    shape: &crate::geom::Shape,
) -> Option<(String, crate::convert::Feature, f64)> {
    let brep = lab.cad.brep(&info.uid).ok()?;
    let skins = crate::surfaces::read(&brep)?;
    let (lo, hi) =
        corners(shape).fold(([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]), |(l, h), p| {
            (
                std::array::from_fn(|i| l[i].min(p[i])),
                std::array::from_fn(|i| h[i].max(p[i])),
            )
        });
    let origin = mul(add(lo, hi), 0.5);
    let Some(stack) = Stacked::read(&skins, origin, None) else {
        crate::convert::trace(&format!(
            "  {label}: its {} free-form surfaces ({} of other kinds) are no stack of sections",
            skins.patches.len(),
            skins.other
        ));
        return None;
    };
    let n = stack.n;
    let x = crate::geom::any_normal(n);
    let (from, to) = stack.range;
    crate::convert::trace(&format!(
        "  {label}: a stack of sections along {n:.5?}, {from:.4} to {to:.4} mm"
    ));
    // No axis is the body's: one through the origin stands for the
    // frame that a row's loft is told in.
    let frame = Frame::new(Axis::new(origin, x));
    let mut best: Option<Loft> = None;
    for count in [3usize, 5, 9, 17] {
        if lab.out_of_time() {
            break;
        }
        let sections: Option<Vec<(f64, Section)>> = (0..count)
            .map(|k| {
                let h = from + (to - from) * k as f64 / (count - 1) as f64;
                let plane = Plane {
                    origin: add(origin, mul(n, h)),
                    x,
                    y: cross(n, x),
                };
                Some((h, stack.section(&plane, h)?))
            })
            .collect();
        let Some(sections) = sections else {
            crate::convert::trace("    a section of the stack is no closed outline");
            return None;
        };
        let stations: Vec<Station> = sections
            .iter()
            .map(|(h, s)| station(*h, s.profile.clone(), &s.ring, true))
            .collect();
        let only: Vec<Section> = sections.into_iter().map(|s| s.1).collect();
        let Some(twisted) = skin::alike(&only).and_then(|likes| Twisted::of(&only[0], &likes))
        else {
            crate::convert::trace("    its sections are not one outline turned and scaled");
            return None;
        };
        let mut made = Loft {
            origin,
            out: n,
            stations,
            clip: Profile {
                curves: Vec::new(),
                free: Vec::new(),
                inside: Vec::new(),
            },
            near: 0.0,
            x,
            exact: true,
            off: f64::INFINITY,
            twisted: Some(twisted),
            least: 0.0,
        };
        match made.off_by(lab, &frame, &skins.patches, (from, to)) {
            Ok(off) => {
                crate::convert::trace(&format!(
                    "  loft through {count} of one section turned and scaled: its faces off the file's by {off:.3e} mm"
                ));
                made.off = off;
                let done = off <= OFF;
                if best.as_ref().is_none_or(|b| off < b.off) {
                    best = Some(made);
                }
                if done {
                    break;
                }
            }
            Err(e) => crate::convert::trace(&format!("  loft through {count}: {e}")),
        }
    }
    let made = best.filter(|m| m.off <= OFF)?;
    let twisted = made.twisted.as_ref()?;
    let mark = lab.mark();
    let used = names.used.clone();
    let built = (|| -> Result<(String, crate::build::Made, f64), String> {
        let mut b = Builder::new(lab, names, label.to_owned());
        let values = made.values(&mut b, "Loft", twisted)?;
        let tool = twisted.raw(&mut b, "Loft", &values)?;
        let (o, x, y, z) = made.frame_of(&frame, 0.0, twisted);
        b.feature("Loft place", placed::put(&tool, [0.0; 3], x, y, z))?;
        let to: Vec<String> = ["X", "Y", "Z"]
            .iter()
            .zip(o)
            .map(|(k, v)| {
                b.length(
                    &format!("Loft_At_{k}"),
                    v,
                    &format!(
                        "where its stacking line is at the height nothing, along the model's {k}"
                    ),
                )
            })
            .collect::<Result<_, _>>()?;
        b.feature(
            "Loft position",
            placed::shift(&tool, false, &to[0], &to[1], &to[2]),
        )?;
        let parts = std::mem::take(&mut b.made);
        let off = crate::convert::unlike(lab, &tool, &info.uid, true)? / info.volume;
        Ok((tool, parts, off))
    })();
    match built {
        Ok((body, parts, off)) if off < NEAR => Some((
            body,
            crate::convert::Feature {
                name: format!("{label}_Loft"),
                kind: "lofted solid, one section turned and scaled",
                count: 1,
                diameter: None,
                tier: "section",
                parameters: parts.parameters,
                features: parts.features,
                miss: off,
                verified: "body",
            },
            off,
        )),
        other => {
            match &other {
                Ok((_, _, off)) => {
                    crate::convert::trace(&format!("  {label}: the loft differs by {off:.3e}"));
                }
                Err(e) => crate::convert::trace(&format!("  {label}: no loft: {e}")),
            }
            lab.back(mark).ok()?;
            names.used = used;
            None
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
    if let Some((made, near)) = skinned(bench, lab, lump, alive, origin, out, &clip) {
        return Some((Tool::Loft(Box::new(made)), near));
    }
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
            x: axis.dir,
            exact: false,
            off: f64::INFINITY,
            twisted: None,
            least: 0.9 * lump.volume,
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
        match (adds, self.twisted.is_some()) {
            (true, true) => ("lofted vane, one section turned and scaled", "Vane"),
            (true, false) => ("lofted vane", "Vane"),
            (false, true) => ("lofted slot, one section turned and scaled", "Slot"),
            (false, false) => ("lofted slot", "Slot"),
        }
    }
    fn cost(&self) -> usize {
        2 * self.stations.len()
    }
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String> {
        let (body, put) = self.raw(lab, frame)?;
        if let Some((o, x, y, z)) = put {
            lab.feature("", placed::put(&body, o, x, y, z))?;
        }
        // A loft through cuts that do not follow one another is smaller
        // than the lump, or no solid at all: the boolean that keeps it
        // to the ring has nothing to find then, and the kernel's did not
        // return from one such (`flowvol_swirler_dome_rounded`).
        if self.least > 0.0 {
            let volume = lab.volume(&body)?;
            if volume < self.least {
                return Err(format!(
                    "the loft holds {volume:.4} mm3 before it is kept to its ring, less than the lump"
                ));
            }
        }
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
        // The file's own sections, and a body measured as the file's.
        if self.exact && self.off <= OFF && self.near <= NEAR {
            "section"
        } else {
            "approximate"
        }
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        _shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        let (name, frame) = (seat.label, seat.frame);
        let axis = &frame.axis;
        if let Some(twisted) = &self.twisted {
            return self.build_twisted(b, seat, twisted);
        }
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
        self.ends(b, name, frame, &tool)?;
        Ok(Seeds {
            uids: vec![tool],
            bodies: true,
        })
    }
}
