// SPDX-License-Identifier: MIT
//! Lumps no tool makes alone: a tool that makes the lump and more (a lug
//! with a pin hole, a flange with bolt holes, a boss with a cross hole).
//! What it has too much is then a lump of its own, taken away by tools
//! found against the base with the tool on it.

use crate::arrangement::{Arrangement, Segment};
use crate::geom::{ANGULAR, Axis, Face, LINEAR, Shape, Surface, Vec3, cross, dot, norm, sub, turn};
use crate::lab::Lab;
use crate::tools::{Prism, Tool};
use crate::turned::{Frame, face_samples, meridian};

use super::base::{Base, directions, extruded_body, shadow, turned_body};
use super::bench::{Bench, CLEAR};
use super::lumps::Lump;
use super::profile::{Plane, Profile};
use super::{Plan, Stage, lumps_to_rows};

/// How much of a filling tool may be material the body has not.
pub const TOO_MUCH: f64 = 0.5;

/// The prism turned about the axis its plane goes through.
pub fn turned(prism: &Prism, d: Vec3, angle: f64) -> Prism {
    Prism {
        plane: Plane {
            origin: prism.plane.origin,
            x: turn(prism.plane.x, d, angle),
            y: turn(prism.plane.y, d, angle),
        },
        ..prism.clone()
    }
}

/// Whether what a tool makes too much is little enough, and all of the
/// lump is in it: by the tool's volume, what of it is in the body, and
/// what of the lump.
pub fn fills(whole: f64, in_body: f64, in_lump: f64, lump: f64) -> bool {
    let wrong = whole - in_body;
    in_lump > (1.0 - 1e-4) * lump && wrong > -1e-6 * whole && wrong < TOO_MUCH * whole
}

/// Whether a face lies on one of the surfaces: a plane, a cylinder or a
/// sphere by its points, a cone or a torus by being the same one.
pub fn lies_on(shape: &Shape, face: &Face, surfaces: &[Patch]) -> bool {
    if surfaces.is_empty() {
        return false;
    }
    let points = face_samples(shape, face);
    surfaces.iter().any(|(s, lo, hi)| {
        // Within the face's own reach: a hole's wall is on the cylinder
        // of a bore it goes on from, and not on the bore.
        let within = points
            .iter()
            .all(|p| (0..3).all(|i| p[i] > lo[i] - SAME && p[i] < hi[i] + SAME));
        within && on_same(s, face, &points)
    })
}

/// A face of a tool's body: its surface and the box of its points.
pub type Patch = (Surface, Vec3, Vec3);

/// The faces of a body as patches.
pub fn patches(shape: &Shape) -> Vec<Patch> {
    shape
        .faces
        .iter()
        .map(|f| {
            let (lo, hi) = face_samples(shape, f).iter().fold(
                ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]),
                |(lo, hi), p| {
                    (
                        std::array::from_fn(|i| lo[i].min(p[i])),
                        std::array::from_fn(|i| hi[i].max(p[i])),
                    )
                },
            );
            (f.surface, lo, hi)
        })
        .collect()
}

fn on_same(s: &Surface, face: &Face, points: &[Vec3]) -> bool {
    match (s, &face.surface) {
        (Surface::Plane { .. }, Surface::Plane { .. })
        | (Surface::Cylinder { .. }, Surface::Cylinder { .. }) => {
            points.iter().all(|p| on_surface(*p, s))
        }
        (Surface::Sphere { center, radius }, Surface::Sphere { .. }) => points
            .iter()
            .all(|p| (norm(sub(*p, *center)) - radius).abs() < SAME),
        (
            Surface::Cone {
                axis, half_angle, ..
            },
            Surface::Cone {
                axis: o,
                half_angle: h,
                at,
                radius,
            },
        ) => {
            axis.same_line(o.origin, o.dir)
                && (half_angle.abs() - h.abs()).abs() < ANGULAR
                && on_cone(*at, *radius, s)
        }
        (
            Surface::Torus {
                center,
                axis,
                major,
                minor,
            },
            Surface::Torus {
                center: c,
                axis: o,
                major: a,
                minor: b,
            },
        ) => {
            norm(sub(*center, *c)) < SAME
                && axis.parallel(o.dir)
                && (major - a).abs() < SAME
                && (minor - b).abs() < SAME
        }
        _ => false,
    }
}

/// Whether a circle of a radius about a cone's axis at a point is on the
/// cone.
fn on_cone(p: Vec3, r: f64, cone: &Surface) -> bool {
    let Surface::Cone {
        axis,
        at,
        radius,
        half_angle,
    } = cone
    else {
        return false;
    };
    let along = dot(sub(p, *at), axis.dir);
    let (up, down) = (
        radius + along * half_angle.tan(),
        radius - along * half_angle.tan(),
    );
    (r - up).abs() < SAME || (r - down).abs() < SAME
}

/// Whether a point lies on a plane or a cylinder; any other surface is
/// taken to hold it.
fn on_surface(p: Vec3, s: &Surface) -> bool {
    match s {
        Surface::Plane { origin, normal } => dot(sub(p, *origin), *normal).abs() < SAME,
        Surface::Cylinder { axis, radius } => (axis.distance(p) - radius).abs() < SAME,
        _ => true,
    }
}

/// How far (mm) a turned lump's faces may be off another's and be equal.
const SAME: f64 = 1e-3;

/// Whether a lump turned about the axis by the angle between their
/// places is the other: all it is bounded by lies on the other's faces.
/// Mirrored lumps are equal in volume, area and place, and no turn.
pub fn true_turn(a: &Lump, b: &Lump, axis: &Axis) -> bool {
    // Faces that were not read ([`super::lumps::read`]): the first of
    // their group is its own mirror image, so equal ones are its turns.
    if a.shape.faces.is_empty() || b.shape.faces.is_empty() {
        return true;
    }
    let zero = crate::geom::any_normal(axis.dir);
    let angle = axis.angle(b.center, zero) - axis.angle(a.center, zero);
    a.shape.faces.iter().all(|f| {
        face_samples(&a.shape, f).iter().all(|p| {
            let q = crate::geom::add(axis.origin, turn(sub(*p, axis.origin), axis.dir, angle));
            b.shape.faces.iter().any(|g| on_surface(q, &g.surface))
        })
    })
}

/// Whether a lump is its own mirror image in the plane through the axis
/// and its centre: all it is bounded by lies on its own faces again. A
/// lump equal to it in volume, area and place is then a turn of it.
pub fn own_mirror(a: &Lump, axis: &Axis) -> bool {
    let out = sub(a.center, axis.origin);
    let out = sub(out, crate::geom::mul(axis.dir, dot(out, axis.dir)));
    if norm(out) < LINEAR {
        // On the axis: no plane of its own.
        return false;
    }
    let n = crate::geom::unit(cross(axis.dir, out));
    a.shape.faces.iter().all(|f| {
        face_samples(&a.shape, f).iter().all(|p| {
            let q = sub(*p, crate::geom::mul(n, 2.0 * dot(sub(*p, axis.origin), n)));
            a.shape.faces.iter().any(|g| on_surface(q, &g.surface))
        })
    })
}

/// Lumps in kinds: two that are equal in volume and distance from the
/// axis and no turn of one another are in different ones.
pub fn kinds(lumps: Vec<Lump>, axis: &Axis) -> Vec<Vec<Lump>> {
    let alike = |a: &Lump, b: &Lump| {
        (a.volume - b.volume).abs() < 2e-4 * a.volume
            && a.faces == b.faces
            && crate::arrangement::dist(axis.sr(a.center), axis.sr(b.center)) < 5.0 * LINEAR
    };
    let mut kinds: Vec<Vec<Lump>> = Vec::new();
    // The first of each run of lumps alike in each kind.
    let mut firsts: Vec<Vec<usize>> = Vec::new();
    for l in lumps {
        let fits = (0..kinds.len()).find(|&k| {
            firsts[k]
                .iter()
                .map(|&i| &kinds[k][i])
                .all(|o| !alike(o, &l) || true_turn(o, &l, axis))
        });
        match fits {
            Some(k) => {
                if !firsts[k].iter().any(|&i| alike(&kinds[k][i], &l)) {
                    firsts[k].push(kinds[k].len());
                }
                kinds[k].push(l);
            }
            None => {
                firsts.push(vec![0]);
                kinds.push(vec![l]);
            }
        }
    }
    kinds
}

thread_local! {
    /// How deep the lump being read is in lumps read as bodies.
    static DEPTH: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}

/// The axis most of the area of the faces is turned about, and that area.
pub fn own_axis(shape: &Shape, faces: &[usize]) -> Option<(Axis, f64)> {
    most_turned(faces.iter().filter_map(|&i| {
        let f = &shape.faces[i];
        match f.surface {
            Surface::Cylinder { axis, .. }
            | Surface::Cone { axis, .. }
            | Surface::Torus { axis, .. } => Some((axis, f.area)),
            _ => None,
        }
    }))
}

/// The area of the flat faces square to an axis: a plane across the axis
/// is turned about it as a cylinder along it is (the ends of a ring, the
/// faces of a plate a turned body stands in).
pub fn square_to(shape: &Shape, faces: &[usize], axis: &Axis) -> f64 {
    faces
        .iter()
        .map(|&i| &shape.faces[i])
        .filter(|f| {
            matches!(f.surface, Surface::Plane { normal, .. }
                if norm(crate::geom::cross(normal, axis.dir)) < crate::geom::ANGULAR)
        })
        .map(|f| f.area)
        .sum()
}

/// Of turned faces' axes and areas, the line with the most area about it.
fn most_turned(faces: impl Iterator<Item = (Axis, f64)>) -> Option<(Axis, f64)> {
    let mut axes: Vec<(Axis, f64)> = Vec::new();
    for (axis, area) in faces {
        match axes
            .iter_mut()
            .find(|(a, _)| a.same_line(axis.origin, axis.dir))
        {
            Some(x) => x.1 += area,
            None => axes.push((axis, area)),
        }
    }
    axes.into_iter().max_by(|a, b| a.1.total_cmp(&b.1))
}

/// The share of an area's ring that is the lump's, of the room the lump
/// can be in: none where there is no room.
pub fn share_of(mine: f64, room: f64, whole: f64) -> f64 {
    if room > 1e-6 * whole {
        (mine / room).clamp(0.0, 1.0)
    } else {
        0.0
    }
}

/// Whether a plan of a lump as a body of its own says that it is one: a
/// row of two or more about its own axis.
pub fn is_group(plan: &Plan) -> bool {
    plan.rows.iter().any(|r| r.places.count() >= 2)
}

impl Bench {
    /// A lump as a body of its own (`tools/group.rs`): its own axis is
    /// the one most of its own turned area is about; the meridian curves
    /// of its faces about that axis part the plane into areas, those the
    /// lump mostly fills (of the room it can be in: beside the base where
    /// it adds, in the base where it takes away) turned about the axis
    /// are its base, and what it has beside that base and lacks in it are
    /// lumps again, read as those of a body: rows about the lump's own
    /// axis. It counts when it has a row of two or more and makes the
    /// lump as every tool does, by the bench's volumes.
    pub fn composed(&self, lab: &mut Lab, lump: &Lump, own: &[usize]) -> Option<(Tool, f64)> {
        if DEPTH.get() > 0 || lab.out_of_time() || lab.simpler().is_some() {
            return None;
        }
        let shape = &lump.shape;
        let (axis, round) = own_axis(shape, own)?;
        let area = round + square_to(shape, own, &axis);
        let all: f64 = own.iter().map(|&i| shape.faces[i].area).sum();
        if axis.same_line(self.frame.axis.origin, self.frame.axis.dir) || area < 0.2 * all {
            crate::convert::trace(&format!(
                "    no body of its own: {area:.3} of {all:.3} mm2 turned about an axis of its own"
            ));
            return None;
        }
        let frame = Frame::clear_of_seams(axis, shape);
        let mut curves = Vec::new();
        for f in &shape.faces {
            let mut own = meridian(shape, f, &axis).unwrap_or_default();
            // A flat face across the axis may reach the axis although its
            // innermost rim does not (a disk with a ring of holes): its
            // line down to the axis; a curve too many does no harm.
            if matches!(f.surface, Surface::Plane { .. }) {
                for c in &mut own {
                    if c.a[1] < c.b[1] {
                        c.a[1] = 0.0;
                    } else {
                        c.b[1] = 0.0;
                    }
                }
            }
            curves.extend(own);
        }
        let points: Vec<[f64; 2]> = shape
            .faces
            .iter()
            .flat_map(|f| face_samples(shape, f))
            .map(|p| axis.sr(p))
            .collect();
        let range = |k: usize| {
            points
                .iter()
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
                    (l.min(p[k]), h.max(p[k]))
                })
        };
        let ((s0, s1), (_, r1)) = (range(0), range(1));
        let m = 0.02 * (s1 - s0).max(r1);
        let (a, b, r) = (s0 - m, s1 + m, r1 + m);
        // A frame round the lump closes the areas where the base ends it.
        curves.extend([
            Segment::line([a, 0.0], [b, 0.0]),
            Segment::line([b, 0.0], [b, r]),
            Segment::line([b, r], [a, r]),
            Segment::line([a, r], [a, 0.0]),
        ]);
        crate::convert::trace(&format!("    its curves: {curves:.3?}"));
        let arrangement = Arrangement::closed(curves, 4.0 * (b - a + r));
        crate::convert::trace(&format!(
            "    a body of its own about {:.4?} {:.4?}: {} areas",
            axis.origin,
            axis.dir,
            arrangement.areas.len()
        ));
        let (lo, hi) = shape.bounds();
        let size = norm(sub(hi, lo));
        let mark = lab.mark();
        DEPTH.set(1);
        let plan = lab.phase("plan.group", |lab| {
            self.compose(lab, lump, &frame, &arrangement, size)
        });
        DEPTH.set(0);
        lab.back(mark).ok()?;
        let (plan, clip) = match plan {
            Ok(made) => made,
            Err(e) => {
                crate::convert::trace(&format!("    no body of its own: {e}"));
                return None;
            }
        };
        crate::convert::trace(&format!(
            "    as a body of its own: {} areas, {} rows of {:?}, {:.4} left of {:.4} mm3",
            plan.base.areas(),
            plan.rows.len(),
            plan.rows
                .iter()
                .map(|r| (r.tool.kind().stems(r.adds).1, r.places.count()))
                .collect::<Vec<_>>(),
            plan.unrecognised(),
            lump.volume
        ));
        if !is_group(&plan) {
            return None;
        }
        // Read in a sector whose planes cut it: known between them only.
        let sector = match &self.form {
            Base::Turned {
                sector: Some((a, b)),
                ..
            } if lump.cut => Some((*a, *b)),
            _ => None,
        };
        let tool = Tool::Group(Box::new(crate::tools::group::Group { plan, clip, sector }));
        // Made of the lump's own faces, the group lies on the body's
        // faces where it is the lump, which is where booleans fail: there
        // volume, area and centre tell, as for a free-form tool; each of
        // its rows was measured at its place by the bench's booleans, and
        // the check of the whole body measures the sum.
        let near = self.beside(lab, &tool, lump);
        crate::convert::trace(&format!("  turned group: beside the lump by {near:.5?}"));
        if let Ok(d) = near
            && d < 1e-3
        {
            return Some((tool, d));
        }
        let miss = self.miss(lab, &tool, lump.volume);
        crate::convert::trace(&format!("  turned group: misses {miss:.6?}"));
        match (miss, near) {
            (Ok(miss), _) => (miss < 0.5).then_some((tool, miss)),
            (Err(_), Ok(d)) => (d < 0.01).then_some((tool, d)),
            _ => None,
        }
    }

    /// How far a tool's body, as far as it lies in the sector, is from
    /// being the lump: the largest of the differences in volume, in area
    /// and in where the centre is, each as a share (what
    /// `tools::freeform::beside` measures of a whole tool).
    fn beside(&self, lab: &mut Lab, tool: &Tool, lump: &Lump) -> Result<f64, String> {
        let mark = lab.mark();
        let measured = (|| {
            let before = lab.uids()?;
            let made = tool.kind().trial_on(lab, &self.form)?;
            if let Some(wedge) = &self.wedge {
                for b in &made {
                    lab.feature(
                        "",
                        serde_json::json!({"type": "combine", "target": b, "tools": [wedge],
                            "operation": "intersect", "keep_tools": true}),
                    )?;
                }
            }
            let (mut volume, mut area, mut moment) = (0.0, 0.0, [0.0; 3]);
            for b in lab.bodies()?.iter().filter(|b| !before.contains(&b.uid)) {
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
                "    group {volume:.4} mm3, {area:.4} mm2 at {center:.4?}; lump {:.4} mm3, {:.4} mm2 at {:.4?}",
                lump.volume, lump.area, lump.center
            ));
            Ok(((volume - lump.volume).abs() / lump.volume)
                .max((area - lump.area).abs() / lump.area)
                .max(norm(sub(center, lump.center)) / lump.volume.cbrt()))
        })();
        lab.back(mark)?;
        measured
    }

    /// The plan of a lump as a body about `frame` ([`Bench::composed`]).
    /// All it makes is left for the caller to undo.
    fn compose(
        &self,
        lab: &mut Lab,
        lump: &Lump,
        frame: &Frame,
        arrangement: &Arrangement,
        size: f64,
    ) -> Result<(Plan, Option<Profile>), String> {
        // The room the lump can be in. Beside the base where it adds.
        // Where it is taken away, the areas of the base's meridian plane
        // the lumps are in (a tool has nothing to take in the others);
        // without them the base itself, which is used up while the lump
        // is alive: a copy of it stays.
        let ring = match &self.form {
            Base::Turned { frame, sector, .. } if !self.adds && !self.ring.inside.is_empty() => {
                Some(match sector {
                    Some((a, b)) => (frame.turned(*a), Some(b - a)),
                    None => (*frame, None),
                })
            }
            _ => None,
        };
        let room: Vec<String> = if self.adds {
            self.base.clone()
        } else if let Some((turned, angle)) = &ring {
            turned_body(lab, turned, &self.ring, *angle)?
        } else {
            let uid = lab.feature(
                "",
                serde_json::json!({"type": "move", "bodies": self.base, "copy": true,
                    "transform": {"type": "translate_xyz", "x": 0, "y": 0, "z": 0}}),
            )?;
            lab.made(&uid)?
        };
        let body = crate::tools::freeform::revive(self, lab, lump)?.uid;
        let mut shares = Vec::new();
        for (i, area) in arrangement.areas.iter().enumerate() {
            if lab.out_of_time() {
                return Err(lab.time_message());
            }
            if area.inside[1] < 0.0 || area.area <= 0.0 {
                shares.push(0.0);
                continue;
            }
            let mark = lab.mark();
            let share = Profile::of(arrangement, &[i], &[])
                .grown(-CLEAR)
                .ok_or_else(|| "too narrow".to_owned())
                .and_then(|p| turned_body(lab, frame, &p, None))
                .and_then(|t| {
                    let whole = lab.volumes(&t)?;
                    let mine = lab.interference(&t, &body)?;
                    let inside = lab.overlaps(&t, &room)?;
                    let room = if self.adds { whole - inside } else { inside };
                    Ok(share_of(mine, room, whole))
                });
            lab.back(mark)?;
            crate::convert::trace(&format!(
                "      area {:.4} mm2 at {:.3?}: {share:.6?}",
                area.area, area.inside
            ));
            shares.push(share.unwrap_or(0.0));
        }
        let some: Vec<usize> = (0..shares.len()).filter(|&i| shares[i] > 1e-4).collect();
        let mixed: Vec<usize> = some
            .iter()
            .copied()
            .filter(|&i| shares[i] < 1.0 - 1e-5)
            .collect();
        let filled: Vec<usize> = some.iter().copied().filter(|&i| shares[i] >= 0.5).collect();
        if filled.is_empty() {
            return Err("it fills no area about its axis".to_owned());
        }
        let profile = Profile::of(arrangement, &filled, &[]);
        // Kept to the room: what the base has outside it is no lump.
        let clipped = std::cell::Cell::new(false);
        let kept = |lab: &mut Lab, profile: &Profile, own: bool| -> Result<Vec<String>, String> {
            let mut base = turned_body(lab, frame, profile, None)?;
            let whole = lab.volumes(&base)?;
            let inside = lab.overlaps(&base, &room)?;
            let clip = if self.adds {
                (inside > 1e-4 * whole).then_some("cut")
            } else {
                (inside < (1.0 - 1e-4) * whole).then_some("intersect")
            };
            if let Some(operation) = clip {
                if own {
                    clipped.set(true);
                }
                if !self.adds && room.len() != 1 {
                    return Err("the base it is taken from is in pieces".to_owned());
                }
                let before = lab.uids()?;
                for b in &base {
                    lab.feature(
                        "",
                        serde_json::json!({"type": "combine", "target": b, "tools": room,
                            "operation": operation, "keep_tools": true}),
                    )?;
                }
                base = lab
                    .uids()?
                    .into_iter()
                    .filter(|u| base.contains(u) || !before.contains(u))
                    .collect();
                if base.is_empty() {
                    return Err("its base is not in the room it can be in".to_owned());
                }
            }
            Ok(base)
        };
        let base = kept(lab, &profile, true)?;
        // A little larger and a little smaller, as for a body's base.
        let mut clear: [Option<Vec<String>>; 2] = [None, None];
        for (k, d) in [(0, CLEAR), (1, -CLEAR)] {
            if let Some(p) = profile.grown(d) {
                let mark = lab.mark();
                match kept(lab, &p, false) {
                    Ok(b) => clear[k] = Some(b),
                    Err(_) => lab.back(mark)?,
                }
            }
        }
        let mut plan = Plan {
            base: Base::Turned {
                frame: *frame,
                sector: None,
                profile,
            },
            rows: Vec::new(),
            rest: Vec::new(),
            roundings: Vec::new(),
            volume: lump.volume,
        };
        let areas = |adds: bool| {
            let areas: Vec<usize> = mixed
                .iter()
                .copied()
                .filter(|i| filled.contains(i) != adds)
                .collect();
            Profile::of(arrangement, &areas, &[])
        };
        let stage = Stage {
            body: &body,
            base: &base,
            clear: &clear,
            wedge: None,
            frame,
            size,
            planes: &[],
            span: None,
        };
        lumps_to_rows(lab, &stage, &areas, &mut plan)?;
        // Kept to the base's areas in the end, where it reaches past them
        // (past the base itself it takes nothing, and joins nothing new).
        let clip = (clipped.get() && ring.is_some()).then(|| self.ring.clone());
        Ok((plan, clip))
    }

    /// What of a lump (alive as a body: the body is not whole meanwhile)
    /// lies in a tool.
    fn in_lump(&self, lab: &mut Lab, tool: &Tool, alive: &str) -> Result<f64, String> {
        let mark = lab.mark();
        let shared = tool
            .kind()
            .trial_on(lab, &self.form)
            .and_then(|t| lab.overlaps(&t, &[alive.to_owned()]));
        lab.back(mark)?;
        shared
    }

    /// Whether a tool that has so much of a lump holds all of it and not
    /// too much beside the body.
    fn holds(&self, lab: &mut Lab, tool: &Tool, in_lump: f64, lump: &Lump) -> bool {
        let mark = lab.mark();
        let result = (|| {
            let t = tool.kind().trial_on(lab, &self.form)?;
            let (whole, in_body, _) = self.measure(lab, &t)?;
            crate::convert::trace(&format!(
                "    filling tool: {whole:.4} mm3, {in_body:.4} in the body, {in_lump:.4} of the lump's {:.4}",
                lump.volume
            ));
            Ok::<bool, String>(fills(whole, in_body, in_lump, lump.volume))
        })();
        lab.back(mark).is_ok() && result.unwrap_or(false)
    }

    /// A tool's trial bodies at an angle about the axis from its own
    /// place. The caller undoes them.
    pub fn trial_at(&self, lab: &mut Lab, tool: &Tool, angle: f64) -> Result<Vec<String>, String> {
        let t = tool.kind().trial_on(lab, &self.form)?;
        if super::rows::near(angle, 0.0) {
            return Ok(t);
        }
        let axis = &self.frame.axis;
        let uid = lab.feature(
            "",
            serde_json::json!({"type": "circular_pattern", "objects": {"type": "bodies", "bodies": t},
                "axis": {"origin": axis.origin, "direction": axis.dir},
                "quantity": 2, "angle": angle.rem_euclid(std::f64::consts::TAU)}),
        )?;
        lab.made(&uid)
    }

    /// Whether a tool kept although it missed some of a lump holds all of
    /// the lump: then what it missed is what it made too much. What of it
    /// is in the body and not in the base is taken as the lump's; where
    /// the base has more than the body under the tool that is too little,
    /// and the tool is left as it was.
    pub fn makes_more(&self, lab: &mut Lab, tool: &Tool, lump: &Lump) -> bool {
        let mark = lab.mark();
        let result = (|| {
            let t = tool.kind().trial_on(lab, &self.form)?;
            let (whole, in_body, in_base) = self.measure(lab, &t)?;
            crate::convert::trace(&format!(
                "    tool that missed: {whole:.4} mm3, {in_body:.4} in the body, {in_base:.4} in the base, the lump {:.4}",
                lump.volume
            ));
            Ok::<bool, String>(fills(whole, in_body, in_body - in_base, lump.volume))
        })();
        lab.back(mark).is_ok() && result.unwrap_or(false)
    }

    /// The prism that holds a lump that adds: the outline of what the
    /// lump's walls along a direction enclose, as far as the lump goes.
    /// Holes and notches in it are not in the outline.
    pub fn filled(&self, lab: &mut Lab, lump: &Lump) -> Option<Tool> {
        if !self.adds {
            return None;
        }
        let shape = &lump.shape;
        if shape.faces.is_empty() {
            // Not read: an equal lump was, and is asked.
            return None;
        }
        let (lo, hi) = shape.bounds();
        let size = norm(sub(hi, lo));
        let points: Vec<Vec3> = shape
            .faces
            .iter()
            .flat_map(|f| face_samples(shape, f))
            .collect();
        let mark = lab.mark();
        let mut found = Vec::new();
        if let Ok((alive, _)) = self.alive(lab, lump) {
            let best = directions(shape).first().map_or(0.0, |d| d.1);
            for (d, share) in directions(shape).into_iter().take(3) {
                if share < 0.5 || share < best - 0.2 {
                    break;
                }
                let (plane, d, along_axis) = self.prism_plane(lump, d);
                let Some((curves, known)) = shadow(shape, &plane, d) else {
                    continue;
                };
                let (from, to) = points
                    .iter()
                    .map(|p| dot(sub(*p, plane.origin), d))
                    .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                        (l.min(t), h.max(t))
                    });
                if curves.is_empty() || to - from < 10.0 * LINEAR {
                    continue;
                }
                let arrangement = Arrangement::closed(curves, 0.25 * size);
                // The areas that are mostly the lump's.
                let mut areas = Vec::new();
                for (i, a) in arrangement.areas.iter().enumerate() {
                    if a.area <= 0.0 {
                        continue;
                    }
                    let inner = lab.mark();
                    let share = Profile::of(&arrangement, &[i], &[])
                        .grown(-CLEAR)
                        .ok_or_else(|| "too narrow".to_owned())
                        .and_then(|p| extruded_body(lab, &plane, &p, from + CLEAR, to - CLEAR))
                        .and_then(|t| {
                            Ok((
                                lab.volumes(&t)?,
                                lab.overlaps(&t, std::slice::from_ref(&alive))?,
                            ))
                        })
                        .map(|(whole, shared)| shared / whole);
                    if lab.back(inner).is_err() {
                        break;
                    }
                    crate::convert::trace(&format!(
                        "    along {d:.3?}: area {:.4} at {:.3?}: {share:.6?}",
                        a.area, a.inside
                    ));
                    if share.is_ok_and(|s| s > 1.0 - TOO_MUCH) {
                        areas.push(i);
                    }
                }
                if areas.is_empty() {
                    continue;
                }
                let tool = Tool::Prism(Box::new(Prism {
                    plane,
                    profile: Profile::of(&arrangement, &areas, &known),
                    from,
                    to,
                    clip: None,
                    along_axis,
                }));
                if let Ok(shared) = self.in_lump(lab, &tool, &alive) {
                    found.push((tool, shared));
                }
            }
        }
        lab.back(mark).ok()?;
        found
            .into_iter()
            .find(|(tool, shared)| self.holds(lab, tool, *shared, lump))
            .map(|f| f.0)
    }

    /// The angle about the axis at which a filling prism also holds
    /// another lump: the one between their places, if the tool turned by
    /// it does.
    pub fn filled_again(&self, lab: &mut Lab, tool: &Tool, turn: f64, lump: &Lump) -> bool {
        let Tool::Prism(p) = tool else { return false };
        if turn.abs() < ANGULAR {
            return false;
        }
        let other = Tool::Prism(Box::new(turned(p, self.frame.axis.dir, turn)));
        let mark = lab.mark();
        let shared = self
            .alive(lab, lump)
            .and_then(|(alive, _)| self.in_lump(lab, &other, &alive));
        lab.back(mark).is_ok() && shared.is_ok_and(|s| self.holds(lab, &other, s, lump))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_tool_fills_when_it_holds_the_lump_and_not_too_much_more() {
        // A flange of 100 with holes of 16 in it.
        assert!(fills(100.0, 84.0, 84.0, 84.0));
        // It leaves some of the lump out.
        assert!(!fills(100.0, 84.0, 80.0, 84.0));
        // More of it is air than material.
        assert!(!fills(100.0, 40.0, 40.0, 40.0));
        // It lies in the base too: that is no fault.
        assert!(fills(120.0, 104.0, 84.0, 84.0));
    }

    #[test]
    fn a_lumps_own_axis_is_the_line_with_the_most_turned_area() {
        let engine = Axis::new([0.0; 3], [1.0, 0.0, 0.0]);
        let swirler = Axis::new([0.0, 76.0, 0.0], [1.0, 0.0, 0.0]);
        // The same line from another point and the other way round.
        let again = Axis::new([5.0, 76.0, 0.0], [-1.0, 0.0, 0.0]);
        let (axis, area) =
            most_turned([(engine, 50.0), (swirler, 30.0), (again, 30.0)].into_iter()).unwrap();
        assert!(axis.same_line(swirler.origin, swirler.dir));
        assert_eq!(area, 60.0);
        assert!(most_turned(std::iter::empty()).is_none());
    }

    #[test]
    fn a_flat_face_across_an_axis_is_turned_about_it() {
        // A block 10 x 8 x 1: the two faces across z are 80 each.
        let shape = crate::plan::base::block([0.0; 3], [10.0, 8.0, 1.0]);
        let all: Vec<usize> = (0..shape.faces.len()).collect();
        let z = Axis::new([3.0, 3.0, 0.0], [0.0, 0.0, 1.0]);
        assert!((square_to(&shape, &all, &z) - 160.0).abs() < 1e-12);
        let x = Axis::new([0.0; 3], [-1.0, 0.0, 0.0]);
        assert!((square_to(&shape, &all, &x) - 16.0).abs() < 1e-12);
        // No face is square to a slanted line.
        let slanted = Axis::new([0.0; 3], [1.0, 1.0, 0.0]);
        assert_eq!(square_to(&shape, &all, &slanted), 0.0);
    }

    #[test]
    fn an_areas_share_is_of_the_room_the_lump_can_be_in() {
        // Half of a ring is in the base: the lump has all the rest.
        assert_eq!(share_of(50.0, 50.0, 100.0), 1.0);
        assert_eq!(share_of(10.0, 50.0, 100.0), 0.2);
        // No room at all: no share, whatever a boolean says.
        assert_eq!(share_of(1e-9, 1e-9, 100.0), 0.0);
        // More than the room is the room.
        assert_eq!(share_of(51.0, 50.0, 100.0), 1.0);
    }

    #[test]
    fn a_point_on_a_cylinder_is_as_far_from_its_axis_as_the_radius() {
        let c = Surface::Cylinder {
            axis: Axis::new([0.0; 3], [1.0, 0.0, 0.0]),
            radius: 2.0,
        };
        assert!(on_surface([5.0, 2.0, 0.0], &c));
        assert!(!on_surface([5.0, 2.1, 0.0], &c));
        let p = Surface::Plane {
            origin: [0.0, 1.0, 0.0],
            normal: [0.0, 1.0, 0.0],
        };
        assert!(on_surface([3.0, 1.0, 7.0], &p));
        assert!(!on_surface([3.0, 1.2, 7.0], &p));
    }

    fn lump(lo: Vec3, hi: Vec3) -> Lump {
        Lump {
            uid: String::new(),
            volume: (0..3).map(|i| hi[i] - lo[i]).product(),
            area: 0.0,
            center: std::array::from_fn(|i| 0.5 * (lo[i] + hi[i])),
            faces: 6,
            shape: super::super::base::block(lo, hi),
            cut: false,
        }
    }

    #[test]
    fn mirrored_lumps_are_two_kinds_and_turned_ones_one() {
        let axis = Axis::new([0.0; 3], [1.0, 0.0, 0.0]);
        // The two flanges of a half casing, and one a quarter turn on.
        let a = lump([0.0, 0.0, -118.0], [80.0, 5.0, -103.0]);
        let mirrored = lump([0.0, 0.0, 103.0], [80.0, 5.0, 118.0]);
        let turned = lump([0.0, 103.0, 0.0], [80.0, 118.0, 5.0]);
        assert!(!true_turn(&a, &mirrored, &axis));
        assert!(true_turn(&a, &turned, &axis));
        let k = kinds(vec![a, mirrored, turned], &axis);
        assert_eq!(k.iter().map(Vec::len).collect::<Vec<_>>(), vec![2, 1]);
    }

    #[test]
    fn a_lump_is_its_own_mirror_image_only_across_the_plane_through_its_centre() {
        let axis = Axis::new([0.0; 3], [1.0, 0.0, 0.0]);
        // A flange beside the split line is not; a lug across it is.
        let beside = lump([0.0, 0.0, 103.0], [80.0, 5.0, 118.0]);
        let across = lump([0.0, -2.5, 103.0], [80.0, 2.5, 118.0]);
        assert!(!own_mirror(&beside, &axis));
        assert!(own_mirror(&across, &axis));
        // Faces that were not read: the first of the group was its own
        // mirror image, the others are its turns.
        let mut unread = lump([0.0, 103.0, -2.5], [80.0, 118.0, 2.5]);
        unread.shape = Shape::default();
        assert!(true_turn(&across, &unread, &axis));
        let k = kinds(vec![across, unread], &axis);
        assert_eq!(k.len(), 1);
    }

    #[test]
    fn a_face_lies_on_a_patch_only_within_its_reach() {
        let tool = super::super::base::block([0.0; 3], [10.0, 10.0, 10.0]);
        let on = super::super::base::block([2.0, 2.0, 10.0], [4.0, 4.0, 12.0]);
        let past = super::super::base::block([12.0, 2.0, 0.0], [14.0, 4.0, 10.0]);
        let p = patches(&tool);
        // The lower end of a block that stands on the tool.
        assert!(lies_on(&on, &on.faces[4], &p));
        assert!(!lies_on(&on, &on.faces[5], &p));
        // In the plane of the tool's top and beside it.
        assert!(!lies_on(&past, &past.faces[5], &p));
    }

    #[test]
    fn a_turned_prism_keeps_its_origin() {
        let p = Prism {
            plane: Plane {
                origin: [0.0; 3],
                x: [1.0, 0.0, 0.0],
                y: [0.0, 1.0, 0.0],
            },
            profile: Profile::default(),
            from: 0.0,
            to: 1.0,
            clip: None,
            along_axis: false,
        };
        let q = turned(&p, [1.0, 0.0, 0.0], std::f64::consts::FRAC_PI_2);
        assert!(norm(sub(q.plane.x, [1.0, 0.0, 0.0])) < 1e-12);
        assert!(norm(sub(q.plane.y, [0.0, 0.0, 1.0])) < 1e-12);
        assert_eq!(q.plane.origin, p.plane.origin);
    }
}
