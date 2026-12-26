// SPDX-License-Identifier: MIT
//! Struts and vanes of free-form section: the section a plane cuts of the
//! lump, pushed along the plane's normal and kept between the turned
//! faces. Where it stands on a radial line (or along the axis) its
//! stagger and its lean are values of their own: the section is drawn
//! with its chord along the sketch's first direction and the body turned
//! into place.

use serde_json::{Value, json};

use crate::arrangement::{Arrangement, P2, Segment};
use crate::build::{Builder, Labels, degrees, positive_angle};
use crate::curves;
use crate::geom::{
    ANGULAR, Axis, LINEAR, Surface, Vec3, add, cross, dot, mul, norm, sub, turn, unit,
};
use crate::lab::Lab;
use crate::plan::base::turned_body;
use crate::plan::bench::Bench;
use crate::plan::lumps::Lump;
use crate::plan::profile::{Plane, Profile, entities, tidy};
use crate::turned::{Frame, common_direction, face_samples};

use super::freeform::Alive;
use super::placed;
use super::{Seat, Seeds, Tool, ToolKind};

/// A free-form section pushed along a line.
#[derive(Debug, Clone)]
pub struct Strut {
    /// The section's plane: its origin the section's centre of area (a
    /// point of the stacking line), its normal the direction it is pushed
    /// along.
    pub plane: Plane,
    pub profile: Profile,
    /// From where to where along the normal, from the plane.
    pub from: f64,
    pub to: f64,
    /// Its ends lie on turned faces: the meridian areas it is kept to.
    pub clip: Option<Profile>,
    /// The two points of the section farthest apart, and how wide it is
    /// across them.
    pub chord: (P2, P2),
    pub thickness: f64,
    /// On a base that is not turned: nothing of it is told about the
    /// base's axis, it stands where the model's axes say.
    pub free: bool,
}

/// How far (mm) a strut that is added reaches into the walls it ends on.
pub const INTO: f64 = 0.01;

/// How a strut stands to the axis.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Stack {
    /// On a line square to the axis: a radial line, or one leaned from it
    /// about the axis' direction.
    Radial,
    /// Along the axis.
    Axial,
    /// Any other way: on a fixed plane.
    Fixed,
}

/// A strut as it is drawn: the section with its chord along the first
/// direction of a plane on the radial line (or square to the axis), and
/// the turns that bring the body into place.
pub struct Drawn {
    pub stack: Stack,
    /// Origin on the stacking line; the normal is the direction pushed
    /// along before the lean.
    pub plane: Plane,
    pub profile: Profile,
    /// The chord's angle from the plane's first direction, about the
    /// normal; and the turn of the stacking line from the radial line,
    /// about the axis' direction.
    pub stagger: f64,
    pub lean: f64,
}

/// All points of a sketch held where they are: a section is not a thing
/// of a few dimensions. Each where the file has it, not at the round
/// value near it that a dimension would be given: a thousandth of a
/// millimetre is ten times what a loft's faces may be off.
pub fn held(profile: &Profile) -> Vec<Value> {
    let (mut list, _, points) = entities(profile);
    for e in &mut list {
        if e["type"] == "point" {
            e["fixed"] = json!(true);
            if let Some((_, p)) = points.iter().find(|(id, _)| e["id"] == id.as_str()) {
                e["at"] = json!(p);
            }
        }
    }
    list
}

/// An angle that is nothing within a millionth of a degree is none.
fn whole(a: f64) -> f64 {
    if a.abs() < 2e-8 { 0.0 } else { a }
}

fn turned_about(axis: &Axis, p: Vec3, angle: f64) -> Vec3 {
    add(axis.origin, turn(sub(p, axis.origin), axis.dir, angle))
}

fn rotate(lab: &mut Lab, body: &str, at: Vec3, about: Vec3, angle: f64) -> Result<(), String> {
    if angle.abs() < 1e-9 {
        return Ok(());
    }
    lab.feature(
        "",
        rotation(body, at, about, &format!("{} deg", degrees(angle))),
    )
    .map(|_| ())
}

fn rotation(body: &str, at: Vec3, about: Vec3, angle: &str) -> Value {
    json!({"type": "move", "bodies": [body], "copy": false,
           "transform": {"type": "rotate", "axis": {"origin": at, "direction": about}, "angle": angle}})
}

impl Strut {
    pub fn drawn(&self, frame: &Frame, by: f64) -> Drawn {
        let axis = &frame.axis;
        let a = axis.dir;
        let at = turned_about(axis, self.plane.origin, by);
        let (x, y) = (turn(self.plane.x, a, by), turn(self.plane.y, a, by));
        let d = cross(x, y);
        let out = sub(at, axis.at(axis.sr(at)[0]));
        let stack = if self.free || norm(out) < 10.0 * LINEAR {
            Stack::Fixed
        } else if axis.parallel(d) && dot(d, a) > 0.0 {
            Stack::Axial
        } else if axis.square(d) && dot(d, out) > 0.0 {
            Stack::Radial
        } else {
            Stack::Fixed
        };
        let out = unit(out);
        // The plane as it is drawn, and the one the section was cut in
        // with the same first direction (the lean turns one into the
        // other).
        let (plane, lean) = match stack {
            Stack::Fixed => {
                return Drawn {
                    stack,
                    plane: Plane { origin: at, x, y },
                    profile: self.profile.clone(),
                    stagger: 0.0,
                    lean: 0.0,
                };
            }
            Stack::Axial => (
                Plane {
                    origin: at,
                    x: out,
                    y: cross(a, out),
                },
                0.0,
            ),
            Stack::Radial => (
                Plane {
                    origin: at,
                    x: a,
                    y: cross(out, a),
                },
                dot(cross(out, d), a).atan2(dot(out, d)),
            ),
        };
        let cut = Plane {
            origin: at,
            x: plane.x,
            y: cross(d, plane.x),
        };
        // From the section's own coordinates to those of the cut plane.
        let own = |p: P2| cut.to(add(at, add(mul(x, p[0]), mul(y, p[1]))));
        let stagger = curves::chord_angle((own(self.chord.0), own(self.chord.1)));
        let (s, c) = (-stagger).sin_cos();
        let map = |p: P2| {
            let q = own(p);
            [q[0] * c - q[1] * s, q[0] * s + q[1] * c]
        };
        Drawn {
            stack,
            plane,
            profile: self.profile.moved(&map),
            stagger,
            lean,
        }
    }

    /// The strut as a body of its own.
    pub fn body(&self, lab: &mut Lab, frame: &Frame) -> Result<String, String> {
        let drawn = self.drawn(frame, 0.0);
        let p = lab.feature("", drawn.plane.fixed())?;
        let sketch = lab.feature(
            "",
            json!({"type": "sketch", "plane": p, "entities": held(&drawn.profile)}),
        )?;
        let regions = lab.regions(&sketch, &drawn.profile.inside)?;
        let body = format!(
            "{}.b0",
            lab.feature(
                "",
                json!({"type": "extrude", "profiles": regions, "operation": "new_body",
                       "start": {"type": "offset", "offset": self.from},
                       "extent": {"type": "distance", "distance": self.to - self.from}}),
            )?
        );
        let at = drawn.plane.origin;
        rotate(lab, &body, at, drawn.plane.normal(), drawn.stagger)?;
        rotate(lab, &body, at, frame.axis.dir, drawn.lean)?;
        if let Some(clip) = &self.clip {
            let ring = turned_body(lab, frame, clip, None)?;
            lab.feature(
                "",
                json!({"type": "combine", "target": body, "tools": ring, "operation": "intersect"}),
            )?;
        }
        Ok(body)
    }
}

/// The meridian area a lump lies in, between the faces of the base its
/// ends lie on: what a tool that is made longer than the lump is kept to.
/// Read from the base itself, cut by the meridian plane through the lump.
pub fn ring_of(bench: &Bench, lab: &mut Lab, lump: &Lump) -> Option<Profile> {
    let (shape, axis) = (&lump.shape, &bench.frame.axis);
    let out = sub(lump.center, axis.at(axis.sr(lump.center)[0]));
    if norm(out) < 10.0 * LINEAR {
        return None;
    }
    let plane = Plane {
        origin: axis.origin,
        x: axis.dir,
        y: unit(out),
    };
    let mut curves: Vec<Segment> = Vec::new();
    let mut known = Vec::new();
    for b in &bench.base {
        let section = lab.section(b, &plane).ok()?;
        curves.extend(section.curves);
        for f in section.free {
            curves.extend(curves::chain(&f.points, curves::CHAIN));
            known.push(f);
        }
    }
    if curves.is_empty() {
        return None;
    }
    let at: Vec<P2> = shape
        .faces
        .iter()
        .flat_map(|f| {
            (0..8).map(|k| {
                axis.sr(std::array::from_fn(|i| {
                    if k >> i & 1 == 0 { f.min[i] } else { f.max[i] }
                }))
            })
        })
        .collect();
    let range = |k: usize| {
        at.iter()
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
                (l.min(p[k]), h.max(p[k]))
            })
    };
    let ((a, b), (c, e)) = (range(0), range(1));
    let m = 0.1 * (b - a).max(e - c);
    let (a, b, c, e) = (a - m, b + m, (c - m).max(0.0), e + m);
    let corners = [[a, c], [b, c], [b, e], [a, e]];
    curves.extend((0..4).map(|i| Segment::line(corners[i], corners[(i + 1) % 4])));
    // A frame round the lump ends the area where the base does not.
    let mut arrangement = Arrangement::new(curves);
    arrangement.areas.retain(|x| x.area > 0.0);
    let center = axis.sr(lump.center);
    let inside = (0..arrangement.areas.len()).find(|&i| arrangement.contains(i, center))?;
    Some(Profile::of(&arrangement, &[inside], &known))
}

/// The strut a lump is: its section by a plane square to a direction its
/// walls run along, pushed along it.
pub fn strut(
    bench: &Bench,
    lab: &mut Lab,
    lump: &Lump,
    own: &[usize],
    alive: &Alive,
) -> Option<(Tool, f64)> {
    let shape = &lump.shape;
    let axis = &bench.frame.axis;
    let center = lump.center;
    let out = sub(center, axis.at(axis.sr(center)[0]));
    let mut directions: Vec<Vec3> = Vec::new();
    let candidates = [
        common_direction(shape, own, axis),
        (norm(out) > 10.0 * LINEAR).then(|| unit(out)),
        Some(axis.dir),
    ];
    for d in candidates.into_iter().flatten() {
        if !directions.iter().any(|o| norm(cross(*o, d)) < ANGULAR) {
            directions.push(d);
        }
    }
    // What is added reaches a little into the walls it ends on: ends that
    // only touch a conical wall are not always joined to it.
    let kept = super::freeform::kept(bench, lab, lump).map(|k| {
        if bench.adds {
            k.grown(INTO).unwrap_or(k)
        } else {
            k
        }
    });
    let mut best: Option<(Tool, f64)> = None;
    for mut d in directions {
        // Outward, or the axis' own way.
        if axis.parallel(d) {
            d = axis.dir;
        } else if dot(out, d) < 0.0 {
            d = mul(d, -1.0);
        }
        let x = if axis.parallel(d) {
            crate::geom::any_normal(d)
        } else {
            unit(sub(axis.dir, mul(d, dot(axis.dir, d))))
        };
        let plane = Plane {
            origin: center,
            x,
            y: cross(d, x),
        };
        let section = match lab.section(&alive.uid, &plane) {
            Ok(section) => section,
            Err(e) => {
                crate::convert::trace(&format!("  no section square to {d:.4?}: {e}"));
                continue;
            }
        };
        let rings = curves::loops(
            &section.curves,
            &section.free,
            10.0 * crate::arrangement::MERGE,
        );
        let [ring] = &rings[..] else {
            crate::convert::trace(&format!(
                "  section square to {d:.4?}: {} curves, {} outlines",
                section.curves.len() + section.free.len(),
                rings.len()
            ));
            continue;
        };
        if section.curves.len() + section.free.len() > 60 {
            continue;
        }
        let (_, middle) = curves::ring_measure(ring);
        // About the section's centre of area: the stacking line.
        let at = add(
            center,
            add(mul(plane.x, middle[0]), mul(plane.y, middle[1])),
        );
        let about = |p: P2| [p[0] - middle[0], p[1] - middle[1]];
        let ring: Vec<P2> = ring.iter().map(|p| about(*p)).collect();
        let profile = Profile {
            curves: section.curves.iter().map(|c| c.moved(&about)).collect(),
            free: section.free.iter().map(|f| f.map(&about)).collect(),
            inside: vec![curves::inside_point(&ring)],
        };
        let chord = curves::chord(&ring);
        // How far it reaches along the direction: its edges' points at
        // least, the boxes of its faces at most.
        let along = |p: Vec3| dot(sub(p, at), d);
        let range = |points: &mut dyn Iterator<Item = Vec3>| {
            points.fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
                (l.min(along(p)), h.max(along(p)))
            })
        };
        let near = range(&mut shape.faces.iter().flat_map(|f| face_samples(shape, f)));
        let far = range(&mut shape.faces.iter().flat_map(|f| {
            (0..8)
                .map(|k| std::array::from_fn(|i| if k >> i & 1 == 0 { f.min[i] } else { f.max[i] }))
        }));
        let m = 0.15 * (far.1 - far.0);
        // Not through the axis to the other side.
        let floor = if axis.parallel(d) {
            f64::NEG_INFINITY
        } else {
            -0.95 * axis.distance(at)
        };
        let capped = shape.faces.iter().any(|f| {
            matches!(f.surface, Surface::Plane { normal, .. } if norm(cross(normal, d)) < ANGULAR)
        });
        let make = |from: f64, to: f64, clip: bool| {
            Tool::Strut(Box::new(Strut {
                plane: Plane {
                    origin: at,
                    x: plane.x,
                    y: plane.y,
                },
                profile: profile.clone(),
                from: tidy(from),
                to: tidy(to),
                clip: kept.clone().filter(|_| clip),
                chord,
                thickness: curves::thickness(&ring, chord),
                free: !matches!(bench.form, crate::plan::base::Base::Turned { .. }),
            }))
        };
        let mut variants = Vec::new();
        if capped {
            variants.push(make(near.0, near.1, false));
        }
        crate::convert::trace(&format!(
            "  along {d:.4?}: reaches {near:.4?} to {far:.4?}, capped {capped}"
        ));
        if kept.is_some() {
            variants.push(make((far.0 - m).max(floor), far.1 + m, true));
        }
        // Where the section's walls lie on the lump's the booleans of the
        // bench can fail (the body between two cones): then volume, area
        // and centre tell, as for every free-form tool.
        let made = bench.first(lab, variants.clone(), lump.volume).or_else(|| {
            variants.into_iter().find_map(|v| {
                let near = super::freeform::beside(lab, &v, bench, lump).ok()?;
                crate::convert::trace(&format!("  section: beside the lump by {near:.3e}"));
                (near < 1e-3).then_some((v, near))
            })
        });
        if let Some((tool, miss)) = made {
            crate::convert::trace(&format!("  section pushed along {d:.4?}: misses {miss:.6}"));
            if best.as_ref().is_none_or(|b| miss < b.1) {
                best = Some((tool, miss));
            }
            if miss < 1e-4 {
                break;
            }
        }
    }
    best
}

impl ToolKind for Strut {
    fn stems(&self, adds: bool) -> (&'static str, &'static str) {
        if adds {
            (
                "vane of free-form section, held as drawn and scaled",
                "Vane",
            )
        } else {
            (
                "slot of free-form section, held as drawn and scaled",
                "Slot",
            )
        }
    }
    fn cost(&self) -> usize {
        // Its section is one thing to draw, however many curves the plane
        // cut it into; and no more than the prism of the same outline.
        self.profile.len().min(4)
    }
    fn trial(&self, lab: &mut Lab, frame: &Frame) -> Result<Vec<String>, String> {
        Ok(vec![self.body(lab, frame)?])
    }
    fn place(&self, axis: &Axis) -> P2 {
        let d = self.plane.normal();
        axis.sr(add(self.plane.origin, mul(d, 0.5 * (self.from + self.to))))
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
        // With its chord and its thickness as values; where the document
        // does not make that, held as it is.
        let (mark, made) = (b.lab.mark(), b.made.mark());
        match self.build_scaled(b, seat) {
            Ok(seeds) => Ok(seeds),
            Err(e) => {
                crate::convert::trace(&format!(
                    "  {}: not made with its chord and thickness as values: {e}",
                    seat.label
                ));
                b.lab.back(mark)?;
                for name in &b.made.parameters[made[0]..] {
                    b.names.used.remove(name);
                }
                b.made.back(made);
                let seeds = self.build_held(b, seat)?;
                // Told as a sketch without its values: that is what it is.
                b.made.undimensioned.push((
                    format!("{} section", seat.label),
                    format!("its chord and thickness are no values: {e}"),
                ));
                Ok(seeds)
            }
        }
    }
}

impl Strut {
    /// The section drawn along the model's axes, its chord along X: a
    /// body's `scale` takes values along those axes only. Scaled there
    /// by `_Chord` and `_Thickness`, turned there by its stagger and
    /// leaned, then put in its place by one fixed move and turned about
    /// the axis by `_Angle`. The outline itself is held as drawn.
    fn build_scaled(&self, b: &mut Builder, seat: &Seat) -> Result<Seeds, String> {
        let (name, frame) = (seat.label, seat.frame);
        let axis = &frame.axis;
        let drawn = self.drawn(frame, seat.first);
        let at = drawn.plane.origin;
        let [s, r] = axis.sr(at);
        let chord = crate::arrangement::dist(self.chord.0, self.chord.1);
        if chord < LINEAR || self.thickness < LINEAR {
            return Err("the section has no chord or no thickness".to_owned());
        }
        // A section on a fixed plane is drawn as it was cut: its chord
        // is turned to the first direction here.
        let own = if drawn.stack == Stack::Fixed {
            curves::chord_angle(self.chord)
        } else {
            0.0
        };
        let (sn, cs) = (-own).sin_cos();
        let seed = drawn
            .profile
            .moved(&|p: P2| [p[0] * cs - p[1] * sn, p[0] * sn + p[1] * cs]);
        let (_, region) = placed::seed_sketch(b, name, &seed)?;
        let (label, value, what) = match drawn.stack {
            Stack::Radial => ("From", r + self.from, "where it starts from the axis"),
            Stack::Axial => ("X", s + self.from, "where it starts along the axis"),
            Stack::Fixed => (
                "From",
                self.from,
                "where it starts from its section's plane",
            ),
        };
        let from = b.length(&format!("{name}_{label}"), value, what)?;
        let deep = b.length(
            &format!("{name}_H"),
            self.to - self.from,
            if self.clip.is_some() {
                "how long it is before the turned faces end it"
            } else {
                "how long it is"
            },
        )?;
        let tool = b.feature(
            name,
            json!({"type": "extrude", "profiles": [region], "operation": "new_body",
                   "start": {"type": "offset", "offset": from},
                   "extent": {"type": "distance", "distance": deep}}),
        )?;
        let tool = format!("{tool}.b0");
        let long = b.length(
            &format!("{name}_Chord"),
            chord,
            "the section's chord; the outline is held as drawn and scaled along the chord to this",
        )?;
        let thick = b.length(
            &format!("{name}_Thickness"),
            self.thickness,
            "the section's width across its chord; the outline is scaled across the chord to this",
        )?;
        b.feature(
            &format!("{name} size"),
            placed::scale(
                &tool,
                &format!("{long} / {} mm", tidy(chord)),
                &format!("{thick} / {} mm", tidy(self.thickness)),
            ),
        )?;
        let (label, what) = match drawn.stack {
            Stack::Radial => ("Stagger", "the chord's angle from the axis' direction"),
            Stack::Axial => ("Vane_Angle", "the chord's angle from the radial line"),
            Stack::Fixed => (
                "Stagger",
                "the chord's angle from its plane's first direction",
            ),
        };
        let stagger = b.angle(&format!("{name}_{label}"), whole(drawn.stagger + own), what)?;
        b.feature(
            &format!("{name} stagger"),
            placed::turn(&tool, [0.0; 3], placed::Z, &stagger),
        )?;
        // A strut on a radial line that is kept to the passage can be
        // leaned as well: its lean is a value although it is none.
        let leans = drawn.stack == Stack::Radial && self.clip.is_some();
        if drawn.stack == Stack::Radial && (drawn.lean.abs() > 1e-6 || leans) {
            let lean = b.angle(
                &format!("{name}_Lean"),
                whole(drawn.lean),
                "its line's angle from the radial line, about the axis' direction at its section",
            )?;
            let radius = b.length(
                &format!("{name}_Lean_R"),
                r,
                "how far from the axis the point is that the lean turns about",
            )?;
            // About the line along the model's X at that height: down to
            // the origin, turned, and up again.
            b.feature(
                &format!("{name} lean down"),
                placed::shift(&tool, false, "0", "0", &format!("-{radius}")),
            )?;
            b.feature(
                &format!("{name} lean"),
                placed::turn(&tool, [0.0; 3], [1.0, 0.0, 0.0], &lean),
            )?;
            b.feature(
                &format!("{name} lean up"),
                placed::shift(&tool, false, "0", "0", &radius),
            )?;
        }
        if drawn.stack == Stack::Fixed {
            // Turned as its plane lies, then taken to its place by three
            // lengths along the model's axes.
            let p = drawn.plane;
            b.feature(
                &format!("{name} place"),
                placed::put(&tool, [0.0; 3], p.x, p.y, p.normal()),
            )?;
            let to: Vec<String> = ["X", "Y", "Z"]
                .iter()
                .zip(at)
                .map(|(k, v)| {
                    b.length(
                        &format!("{name}_At_{k}"),
                        v,
                        &format!("where its section's centre is along the model's {k}"),
                    )
                })
                .collect::<Result<_, _>>()?;
            b.feature(
                &format!("{name} position"),
                placed::shift(&tool, false, &to[0], &to[1], &to[2]),
            )?;
        } else {
            // Its stacking line's place: along the axis for a radial
            // strut, off the axis for one along it.
            let (label, value, what) = match drawn.stack {
                Stack::Radial => ("X", s, "where its stacking line is along the axis"),
                _ => ("R", r, "how far from the axis its stacking line is"),
            };
            let to = b.length(&format!("{name}_{label}"), value, what)?;
            b.feature(
                &format!("{name} position"),
                placed::shift(&tool, false, &to, "0", "0"),
            )?;
            // Fixed at the angle nothing about the axis, then turned
            // about it by a value.
            let angle = whole(positive_angle(frame.angle(at)));
            let back = |v: Vec3| turn(v, axis.dir, -angle);
            let p = drawn.plane;
            b.feature(
                &format!("{name} place"),
                placed::put(&tool, axis.origin, back(p.x), back(p.y), back(p.normal())),
            )?;
            let angle = b.angle(
                &format!("{name}_Angle"),
                angle,
                "where it stands about the axis",
            )?;
            b.feature(
                &format!("{name} angle"),
                placed::turn(&tool, axis.origin, axis.dir, &angle),
            )?;
        }
        if let Some(clip) = &self.clip {
            self.ends(b, name, frame, clip, &tool)?;
        }
        Ok(Seeds {
            uids: vec![tool],
            bodies: true,
        })
    }

    /// Its ends lie on turned faces: kept to the ring between them.
    fn ends(
        &self,
        b: &mut Builder,
        name: &str,
        frame: &Frame,
        clip: &Profile,
        tool: &str,
    ) -> Result<(), String> {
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
            clip,
            [0.0, 0.0],
            &labels,
            false,
        )?;
        let regions = b.lab.regions(&sketch, &clip.inside)?;
        b.feature(
            &format!("{name} ends"),
            json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"}, "operation": "intersect",
                   "participants": [tool],
                   "axis": {"origin": axis.origin, "direction": axis.dir}}),
        )?;
        Ok(())
    }

    /// The section on a plane where it stands, every point held: no
    /// value for its chord or its thickness.
    fn build_held(&self, b: &mut Builder, seat: &Seat) -> Result<Seeds, String> {
        let (name, frame) = (seat.label, seat.frame);
        let axis = &frame.axis;
        let drawn = self.drawn(frame, seat.first);
        let at = drawn.plane.origin;
        let [s, r] = axis.sr(at);
        // The sketch's plane and where the section's plane lies from it.
        let (uid, plane, start) = match drawn.stack {
            Stack::Radial => {
                let zero = Plane {
                    origin: axis.origin,
                    x: axis.dir,
                    y: cross(frame.zero, axis.dir),
                };
                let zero = b.feature(&format!("{name} zero plane"), zero.fixed())?;
                let v = b.angle(
                    &format!("{name}_Angle"),
                    whole(positive_angle(frame.angle(at))),
                    "where it stands about the axis",
                )?;
                let uid = b.feature(
                    &format!("{name} plane"),
                    json!({"type": "construction_plane", "definition": {"type": "angle", "plane": zero, "angle": v,
                        "line": {"origin": axis.origin, "direction": axis.dir}}}),
                )?;
                let plane = b.datum(&uid)?;
                let from = b.length(
                    &format!("{name}_From"),
                    r + self.from,
                    "where it starts from the axis",
                )?;
                (uid, plane, Some(from))
            }
            Stack::Axial => {
                let f = frame.turned(seat.first);
                let fixed = Plane {
                    origin: f.axis.origin,
                    x: f.zero,
                    y: f.side(),
                };
                let cross_plane = b.feature(&format!("{name} cross plane"), fixed.fixed())?;
                let x = b.length(
                    &format!("{name}_X"),
                    s + self.from,
                    "where it starts along the axis",
                )?;
                let uid = b.feature(
                    &format!("{name} plane"),
                    json!({"type": "construction_plane", "definition": {"type": "offset", "plane": cross_plane, "distance": x}}),
                )?;
                (uid, fixed, None)
            }
            Stack::Fixed => {
                let uid = b.feature(&format!("{name} plane"), drawn.plane.fixed())?;
                let from = b.length(
                    &format!("{name}_From"),
                    self.from,
                    "where it starts from its section's plane",
                )?;
                (uid, drawn.plane, Some(from))
            }
        };
        if dot(plane.normal(), drawn.plane.normal()) < 1.0 - 1e-6 {
            return Err("the sketch plane does not face along the strut".to_owned());
        }
        // The section in the sketch's coordinates.
        let place = drawn.plane;
        let map = |p: P2| plane.to(add(at, add(mul(place.x, p[0]), mul(place.y, p[1]))));
        let profile = drawn.profile.moved(&map);
        // With the stacking line's point: what the stagger turns about,
        // wherever the plane's angle puts it.
        let mut list = held(&profile);
        let n = list.len();
        let (q, along) = (plane.to(at), plane.to(add(at, mul(axis.dir, 10.0))));
        let ids = [
            format!("p{}", n + 1),
            format!("p{}", n + 2),
            format!("c{}", n + 3),
        ];
        list.push(json!({"id": ids[0], "type": "point", "at": q, "fixed": true}));
        let sketch = b.feature(
            &format!("{name} section"),
            json!({"type": "sketch", "plane": uid, "entities": list}),
        )?;
        let regions = b.lab.regions(&sketch, &profile.inside)?;
        let deep = b.length(
            &format!("{name}_H"),
            self.to - self.from,
            if self.clip.is_some() {
                "how long it is before the turned faces end it"
            } else {
                "how long it is"
            },
        )?;
        let mut def = json!({"type": "extrude", "profiles": regions, "operation": "new_body",
                             "extent": {"type": "distance", "distance": deep}});
        if let Some(from) = start {
            def["start"] = json!({"type": "offset", "offset": from});
        }
        let tool = format!("{}.b0", b.feature(name, def)?);
        if drawn.stack != Stack::Fixed {
            let chord = crate::arrangement::dist(self.chord.0, self.chord.1);
            let (label, what) = match drawn.stack {
                Stack::Radial => ("Stagger", "the chord's angle from the axis' direction"),
                _ => ("Vane_Angle", "the chord's angle from the radial line"),
            };
            let v = b.angle(
                &format!("{name}_{label}"),
                whole(drawn.stagger),
                &format!(
                    "{what}; the section's chord is {} mm, its thickness {} mm",
                    tidy(chord),
                    tidy(self.thickness)
                ),
            )?;
            let line = b.feature(
                &format!("{name} stacking line"),
                json!({"type": "construction_axis", "definition": {
                    "type": "normal_to_face_at_point", "face": uid,
                    "point": {"sketch": sketch, "point": ids[0]}}}),
            )?;
            let mut turn = rotation(&tool, at, place.normal(), &v);
            turn["transform"]["axis"] = json!(line);
            b.feature(&format!("{name} stagger"), turn)?;
        }
        // A strut on a radial line that is kept to the passage can be
        // leaned as well: its lean is a value although it is none.
        let leans = drawn.stack == Stack::Radial && self.clip.is_some();
        if drawn.lean.abs() > 1e-6 || leans {
            let v = b.angle(
                &format!("{name}_Lean"),
                whole(drawn.lean),
                "its line's angle from the radial line, about the axis' direction at its section",
            )?;
            // About the axis' direction through a point of the stacking
            // line: drawn on a plane at that point's radius.
            let radius = b.length(
                &format!("{name}_Lean_R"),
                r,
                "how far from the axis the point is that the lean turns about",
            )?;
            let pivot = b.feature(
                &format!("{name} lean plane"),
                json!({"type": "construction_plane", "definition": {"type": "offset", "plane": uid, "distance": radius}}),
            )?;
            let line = b.feature(
                &format!("{name} lean line"),
                json!({"type": "sketch", "plane": pivot, "entities": [
                    {"id": ids[0], "type": "point", "at": q, "fixed": true},
                    {"id": ids[1], "type": "point", "at": along, "fixed": true},
                    {"id": ids[2], "type": "line", "start": ids[0], "end": ids[1], "construction": true}]}),
            )?;
            let mut turn = rotation(&tool, at, axis.dir, &v);
            turn["transform"]["axis"] = json!({"sketch": line, "curve": ids[2]});
            b.feature(&format!("{name} lean"), turn)?;
        }
        if let Some(clip) = &self.clip {
            // Its ends lie on turned faces: kept to the ring between them.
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
                clip,
                [0.0, 0.0],
                &labels,
                false,
            )?;
            let regions = b.lab.regions(&sketch, &clip.inside)?;
            b.feature(
                &format!("{name} ends"),
                json!({"type": "revolve", "profiles": regions, "extent": {"type": "full"}, "operation": "intersect",
                       "participants": [tool],
                       "axis": {"origin": axis.origin, "direction": axis.dir}}),
            )?;
        }
        Ok(Seeds {
            uids: vec![tool],
            bodies: true,
        })
    }
}
