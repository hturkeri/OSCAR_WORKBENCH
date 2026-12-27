// SPDX-License-Identifier: MIT
//! What a body is made of: a turned base and rows of holes, vanes and
//! passages about its axis.
//!
//! The meridian curves of the faces turned about the axis part the meridian
//! plane into areas. Every area is all material, none, or some of both
//! round the axis; where it is some of both, the faces that are not turned
//! part it. The base takes the areas that are mostly material; what the
//! body then lacks (holes, slots) and what it has beside the base (vanes)
//! comes apart into lumps, one per hole or vane, and each lump tells the
//! feature that makes it.

use std::f64::consts::TAU;

use serde_json::{Value, json};

use crate::arrangement::{Arrangement, P2, Segment, dist};
use crate::curves::{Free, Shape as FreeShape};
use crate::geom::{
    ANGULAR, Axis, LINEAR, Shape, Surface, Vec3, add, cross, dot, mul, norm, sub, unit,
};
use crate::lab::Lab;
use crate::turned::{self, Frame, common_direction, face_samples, meridian, sector, through};

/// A sketch plane: its origin and axes.
#[derive(Debug, Clone, Copy)]
pub struct Plane {
    pub origin: Vec3,
    pub x: Vec3,
    pub y: Vec3,
}

impl Plane {
    pub fn normal(&self) -> Vec3 {
        cross(self.x, self.y)
    }
    pub fn to(&self, p: Vec3) -> P2 {
        let v = sub(p, self.origin);
        [dot(v, self.x), dot(v, self.y)]
    }
    pub fn fixed(&self) -> Value {
        json!({"type": "construction_plane",
               "definition": {"type": "fixed", "origin": self.origin, "x_axis": self.x, "y_axis": self.y}})
    }
}

impl Frame {
    /// (position along the axis, radius) as sketch coordinates.
    pub fn meridian_plane(&self) -> Plane {
        Plane {
            origin: self.axis.origin,
            x: self.axis.dir,
            y: self.zero,
        }
    }
    /// The plane square to the axis at its origin.
    pub fn cross_plane(&self) -> Plane {
        Plane {
            origin: self.axis.origin,
            x: self.zero,
            y: self.side(),
        }
    }
}

/// A profile: the curves of a sketch and a point in each area it takes.
#[derive(Debug, Clone, Default)]
pub struct Profile {
    pub curves: Vec<Segment>,
    /// Ellipses and splines of the outline.
    pub free: Vec<Free<P2>>,
    pub inside: Vec<P2>,
}

impl Profile {
    pub fn of(a: &Arrangement, areas: &[usize], known: &[Free<P2>]) -> Self {
        let mut curves = a.boundary(areas);
        let free = crate::curves::exact(&mut curves, known);
        Self {
            curves,
            free,
            inside: areas.iter().map(|&i| a.areas[i].inside).collect(),
        }
    }
    /// Through a map that turns and moves but does not mirror.
    pub fn moved(&self, map: &dyn Fn(P2) -> P2) -> Self {
        Self {
            curves: self.curves.iter().map(|c| c.moved(map)).collect(),
            free: self.free.iter().map(|f| f.map(map)).collect(),
            inside: self.inside.iter().map(|p| map(*p)).collect(),
        }
    }
    /// Its outline `d` further out (or in), of lines and arcs alone: a trial
    /// body whose faces do not lie on the body's own.
    fn grown(&self, d: f64) -> Option<Self> {
        let curves = crate::arrangement::offset(&self.curves, d)?;
        Some(Self {
            curves,
            free: Vec::new(),
            inside: self.inside.clone(),
        })
    }
    pub fn len(&self) -> usize {
        self.curves.len() + self.free.len()
    }
}

/// A round hole or pin: a line in the plane through the axis at `angle`,
/// `offset` beside it.
#[derive(Debug, Clone, Copy)]
pub struct Hole {
    pub diameter: f64,
    pub angle: f64,
    pub offset: f64,
    /// Where the line crosses radius 0, or for a line along the axis the
    /// point at position 0: (position, radius).
    pub foot: P2,
    /// The line's direction in (position, radius).
    pub dir: P2,
    /// Its ends, along the direction from the foot.
    pub from: f64,
    pub to: f64,
}

impl Hole {
    pub fn at(&self, t: f64) -> P2 {
        [
            self.foot[0] + self.dir[0] * t,
            self.foot[1] + self.dir[1] * t,
        ]
    }
    pub fn plane(&self, frame: &Frame) -> Plane {
        let f = frame.turned(self.angle);
        Plane {
            origin: add(f.axis.origin, mul(f.side(), self.offset)),
            x: f.axis.dir,
            y: f.zero,
        }
    }
    fn new(line: &Axis, radius: f64, points: &[Vec3], frame: &Frame) -> Self {
        let a = &frame.axis;
        let across = sub(line.dir, mul(a.dir, dot(line.dir, a.dir)));
        let middle = points
            .iter()
            .fold([0.0; 3], |m, p| add(m, mul(*p, 1.0 / points.len() as f64)));
        let ends = |origin: Vec3, dir: Vec3| {
            points
                .iter()
                .map(|p| dot(sub(*p, origin), dir))
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                    (l.min(t), h.max(t))
                })
        };
        if norm(across) < ANGULAR {
            let p = a.sr(line.origin);
            let origin = sub(line.origin, mul(a.dir, p[0]));
            let (from, to) = ends(origin, a.dir);
            let angle = if p[1] < LINEAR {
                0.0
            } else {
                frame.angle(line.origin)
            };
            return Self {
                diameter: 2.0 * radius,
                angle,
                offset: 0.0,
                foot: [0.0, p[1]],
                dir: [1.0, 0.0],
                from,
                to,
            };
        }
        let mut dir = line.dir;
        let mut out = unit(across);
        if dot(sub(middle, a.origin), out) < 0.0 {
            dir = mul(dir, -1.0);
            out = mul(out, -1.0);
        }
        let k = dot(dir, out);
        let v = sub(line.origin, a.origin);
        let foot = add(line.origin, mul(dir, -dot(v, out) / k));
        let (from, to) = ends(foot, dir);
        Self {
            diameter: 2.0 * radius,
            angle: frame.angle(add(a.origin, out)),
            offset: dot(sub(foot, a.origin), cross(a.dir, out)),
            foot: [a.sr(foot)[0], 0.0],
            dir: [dot(dir, a.dir), k],
            from,
            to,
        }
    }
    /// The same hole at another angle about the axis.
    fn matches(&self, o: &Self) -> bool {
        (self.diameter - o.diameter).abs() < 2.0 * LINEAR
            && (self.offset - o.offset).abs() < 2.0 * LINEAR
            && dist(self.foot, o.foot) < 5.0 * LINEAR
            && dist(self.dir, o.dir) < 5.0 * ANGULAR
            && self.from < o.to
            && o.from < self.to
    }
}

/// A profile pushed along the normal of its plane.
#[derive(Debug, Clone)]
pub struct Prism {
    pub plane: Plane,
    pub profile: Profile,
    pub from: f64,
    pub to: f64,
    /// Its ends lie on turned faces: the meridian areas it is kept to.
    pub clip: Option<Profile>,
    /// Along the body's axis (radial vanes) or across it (axial vanes).
    pub along_axis: bool,
}

/// A profile turned about an axis of its own.
#[derive(Debug, Clone)]
pub struct Turned {
    pub frame: Frame,
    pub profile: Profile,
}

#[derive(Debug, Clone)]
pub enum Tool {
    Hole(Hole),
    Prism(Box<Prism>),
    Turned(Box<Turned>),
}

/// The same tool at several angles about the body's axis.
#[derive(Debug, Clone)]
pub struct Row {
    pub tool: Tool,
    /// Adds material (vanes) or removes it.
    pub adds: bool,
    /// From the tool's own place.
    pub angles: Vec<f64>,
}

/// A lump no feature was found for.
#[derive(Debug, Clone)]
pub struct Rest {
    pub adds: bool,
    pub center: Vec3,
    pub volume: f64,
    pub faces: usize,
}

#[derive(Debug, Clone)]
pub struct Plan {
    pub frame: Frame,
    /// Where a sector starts and how far it goes.
    pub sector: Option<(f64, f64)>,
    pub base: Profile,
    pub rows: Vec<Row>,
    pub rest: Vec<Rest>,
    /// The roundings taken off first: faces of the body and the radius.
    pub roundings: Vec<(String, f64, Vec3, Vec3)>,
    pub volume: f64,
}

impl Plan {
    pub fn unrecognised(&self) -> f64 {
        self.rest.iter().map(|r| r.volume).sum()
    }
    /// How much there is to draw: the curves of the rows' tools.
    fn cost(&self) -> usize {
        self.rows
            .iter()
            .map(|r| match &r.tool {
                Tool::Hole(_) => 1,
                Tool::Prism(p) => p.profile.len(),
                Tool::Turned(t) => t.profile.len(),
            })
            .sum()
    }
    /// Explains more of the body, or as much in a simpler way.
    pub fn better(&self, o: &Self) -> bool {
        let same = 1e-3 * self.volume;
        let (a, b) = (self.unrecognised(), o.unrecognised());
        if (a - b).abs() < same {
            self.cost() < o.cost()
        } else {
            a < b
        }
    }
}

#[derive(Debug, Clone)]
pub struct Lump {
    pub uid: String,
    pub volume: f64,
    pub area: f64,
    pub center: Vec3,
    shape: Shape,
}

/// Emits a sketch with plain curves (no dimensions) on a fixed plane.
pub fn plain_sketch(lab: &mut Lab, plane: &Plane, profile: &Profile) -> Result<String, String> {
    let p = lab.feature("", plane.fixed())?;
    lab.feature(
        "",
        json!({"type": "sketch", "plane": p, "entities": entities(profile).0}),
    )
}

/// A sketch's entities, each curve's id and end points, and the points.
pub type Entities = (Vec<Value>, Vec<(String, String, String)>, Vec<(String, P2)>);

/// The points and curves of a sketch, and each curve's id and end points.
pub fn entities(profile: &Profile) -> Entities {
    let mut out = Vec::new();
    let mut points: Vec<(String, P2)> = Vec::new();
    let mut ids = Vec::new();
    let mut n = 0;
    let mut point = |p: P2, own: bool, out: &mut Vec<Value>, n: &mut usize| -> String {
        if !own
            && let Some((id, _)) = points
                .iter()
                .find(|(_, q)| dist(*q, p) < crate::arrangement::MERGE)
        {
            return id.clone();
        }
        *n += 1;
        let id = format!("p{n}");
        out.push(json!({"id": id, "type": "point", "at": [tidy(p[0]), tidy(p[1])]}));
        points.push((id.clone(), p));
        id
    };
    for s in &profile.curves {
        if let crate::arrangement::Curve::Arc { center, radius } = s.curve
            && dist(s.a, s.b) < crate::arrangement::MERGE
        {
            let c = point(center, true, &mut out, &mut n);
            n += 1;
            out.push(json!({"id": format!("c{n}"), "type": "circle", "center": c, "radius": tidy(radius)}));
            ids.push((format!("c{n}"), c.clone(), c));
            continue;
        }
        let (a, b) = (
            point(s.a, false, &mut out, &mut n),
            point(s.b, false, &mut out, &mut n),
        );
        match s.curve {
            crate::arrangement::Curve::Line => {
                n += 1;
                out.push(json!({"id": format!("c{n}"), "type": "line", "start": a, "end": b}));
            }
            crate::arrangement::Curve::Arc { center, .. } => {
                let c = point(center, true, &mut out, &mut n);
                n += 1;
                out.push(json!({"id": format!("c{n}"), "type": "arc", "center": c, "start": a, "end": b}));
            }
        }
        ids.push((format!("c{n}"), a, b));
    }
    for f in &profile.free {
        let last = f.points.len() - 1;
        let (mut a, mut b) = (
            point(f.points[0], false, &mut out, &mut n),
            point(f.points[last], false, &mut out, &mut n),
        );
        match &f.shape {
            FreeShape::Ellipse {
                center,
                major,
                minor,
            } => {
                // It runs counter-clockwise.
                let (u, v) = (f.points[0], f.points[last / 8 + 1]);
                let ccw = (u[0] - center[0]) * (v[1] - center[1])
                    - (u[1] - center[1]) * (v[0] - center[0])
                    > 0.0;
                if !ccw {
                    std::mem::swap(&mut a, &mut b);
                }
                let c = point(*center, true, &mut out, &mut n);
                let m = point(*major, true, &mut out, &mut n);
                n += 1;
                out.push(
                    json!({"id": format!("c{n}"), "type": "elliptical_arc", "center": c, "major": m,
                                "minor_radius": minor, "start": a, "end": b}),
                );
            }
            FreeShape::Spline {
                control,
                weights,
                knots,
                degree,
            } => {
                let mut ids = vec![a];
                for p in &control[1..control.len() - 1] {
                    ids.push(point(*p, true, &mut out, &mut n));
                }
                ids.push(b);
                n += 1;
                let mut spline = json!({"id": format!("c{n}"), "type": "spline", "control": ids,
                                        "degree": degree, "knots": knots});
                if weights.iter().any(|w| (w - weights[0]).abs() > 1e-12) {
                    spline["weights"] = json!(weights);
                }
                out.push(spline);
            }
        }
    }
    (out, ids, points)
}

/// A file's 26.999999999912 is 27.
pub fn tidy(v: f64) -> f64 {
    let r = (v * 1e6).round() / 1e6;
    let c = (v * 1e3).round() / 1e3;
    let v = if (v - c).abs() < 2e-5 { c } else { r };
    if v == 0.0 { 0.0 } else { v }
}

fn revolve(regions: Vec<Value>, frame: &Frame, angle: Option<f64>) -> Value {
    let extent = match angle {
        Some(a) => json!({"type": "angle", "angle": a}),
        None => json!({"type": "full"}),
    };
    json!({"type": "revolve", "profiles": regions, "extent": extent, "operation": "new_body",
           "axis": {"origin": frame.axis.origin, "direction": frame.axis.dir}})
}

fn turned_body(
    lab: &mut Lab,
    frame: &Frame,
    profile: &Profile,
    angle: Option<f64>,
) -> Result<Vec<String>, String> {
    let sketch = plain_sketch(lab, &frame.meridian_plane(), profile)?;
    let regions = lab.regions(&sketch, &profile.inside)?;
    let uid = lab.feature("", revolve(regions, frame, angle))?;
    if profile.inside.len() == 1 {
        Ok(vec![format!("{uid}.b0")])
    } else {
        lab.made(&uid)
    }
}

fn prism_body(lab: &mut Lab, prism: &Prism, frame: &Frame) -> Result<Vec<String>, String> {
    let sketch = plain_sketch(lab, &prism.plane, &prism.profile)?;
    let regions = lab.regions(&sketch, &prism.profile.inside)?;
    let body = format!(
        "{}.b0",
        lab.feature(
            "",
            json!({"type": "extrude", "profiles": regions, "operation": "new_body",
                   "start": {"type": "offset", "offset": prism.from},
                   "extent": {"type": "distance", "distance": prism.to - prism.from}}),
        )?
    );
    if let Some(clip) = &prism.clip {
        let ring = turned_body(lab, frame, clip, None)?;
        lab.feature(
            "",
            json!({"type": "combine", "target": body, "tools": ring, "operation": "intersect"}),
        )?;
    }
    Ok(vec![body])
}

fn hole_body(lab: &mut Lab, hole: &Hole, frame: &Frame) -> Result<Vec<String>, String> {
    let line = Segment::line(hole.at(hole.from), hole.at(hole.to));
    let sketch = plain_sketch(
        lab,
        &hole.plane(frame),
        &Profile {
            curves: vec![line],
            ..Profile::default()
        },
    )?;
    let pipe = json!({"type": "pipe", "path": {"sketch": sketch, "curves": ["c3"]},
                      "size": hole.diameter, "operation": "new_body"});
    Ok(vec![format!("{}.b0", lab.feature("", pipe)?)])
}

fn tool_body(lab: &mut Lab, tool: &Tool, frame: &Frame) -> Result<Vec<String>, String> {
    match tool {
        Tool::Hole(h) => hole_body(lab, h, frame),
        Tool::Prism(p) => prism_body(lab, p, frame),
        Tool::Turned(t) => turned_body(lab, &t.frame, &t.profile, None),
    }
}

/// The body and the base while the lumps are read.
struct Bench {
    body: Vec<String>,
    base: Vec<String>,
    /// All there is between a sector's planes.
    wedge: Option<String>,
    adds: bool,
    frame: Frame,
    /// The meridian areas where the lumps are.
    ring: Profile,
    size: f64,
}

impl Bench {
    /// A tool's volume (in the sector), and what of it lies in the body
    /// and in the base.
    fn measure(&self, lab: &mut Lab, t: &[String]) -> Result<(f64, f64, f64), String> {
        let whole = match &self.wedge {
            None => lab.volumes(t)?,
            Some(w) => lab.overlaps(t, std::slice::from_ref(w))?,
        };
        Ok((
            whole,
            lab.overlaps(t, &self.body)?,
            lab.overlaps(t, &self.base)?,
        ))
    }
    /// The same for a tool whose faces keep off those of the others.
    fn apart(&self, lab: &mut Lab, t: &[String]) -> Result<(f64, f64, f64), String> {
        let sum = |lab: &mut Lab, of: &[String]| {
            of.iter()
                .map(|b| lab.interference(t, b))
                .sum::<Result<f64, String>>()
        };
        let whole = match &self.wedge {
            None => lab.volumes(t)?,
            Some(w) => lab.interference(t, w)?,
        };
        Ok((whole, sum(lab, &self.body)?, sum(lab, &self.base)?))
    }

    /// How far a tool is from making a lump of the volume, as a share of
    /// it: material it would take or add wrongly, and what it leaves.
    fn miss(&self, lab: &mut Lab, tool: &Tool, volume: f64) -> Result<f64, String> {
        let mark = lab.mark();
        let result = (|| {
            let t = tool_body(lab, tool, &self.frame)?;
            let (whole, in_body, in_base) = self.measure(lab, &t)?;
            let (wrong, made) = if self.adds {
                (whole - in_body, whole - in_base)
            } else {
                (in_body, in_base)
            };
            Ok((wrong.abs() + (made - wrong.max(0.0) - volume).abs()) / volume)
        })();
        lab.back(mark)?;
        result
    }

    /// The tool among the variants that makes the lump, by its miss.
    fn first(&self, lab: &mut Lab, variants: Vec<Tool>, volume: f64) -> Option<(Tool, f64)> {
        let mut best: Option<(Tool, f64)> = None;
        for v in variants {
            let Ok(miss) = self.miss(lab, &v, volume) else {
                continue;
            };
            if best.as_ref().is_none_or(|b| miss < b.1) {
                best = Some((v, miss));
            }
            if miss < 1e-4 {
                break;
            }
        }
        best.filter(|b| b.1 < 0.01)
    }

    /// The tools that make a lump, and what share of it they miss.
    fn tools(&self, lab: &mut Lab, lump: &Lump, sector: &[(Vec3, Vec3)]) -> (Vec<Tool>, f64) {
        let axis = &self.frame.axis;
        let shape = &lump.shape;
        // The faces the turned base does not explain.
        let own: Vec<usize> = shape
            .faces
            .iter()
            .filter(|f| {
                let cut = matches!(f.surface, Surface::Plane { origin, normal }
                    if sector.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                        && dot(sub(origin, *o), *n).abs() < LINEAR));
                !cut && meridian(shape, f, axis).is_none()
            })
            .map(|f| f.index)
            .collect();
        if own.is_empty() {
            return (Vec::new(), 1.0);
        }
        let partial = shape.faces.iter().any(|f| {
            matches!(f.surface, Surface::Plane { origin, normal }
                if sector.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                    && dot(sub(origin, *o), *n).abs() < LINEAR))
        });
        // Round holes, each cylinder one.
        let mut lines: Vec<(Axis, f64)> = Vec::new();
        let round = own.iter().all(|&i| match shape.faces[i].surface {
            Surface::Cylinder { axis, radius } => {
                if !lines
                    .iter()
                    .any(|(a, r)| a.same_line(axis.origin, axis.dir) && (r - radius).abs() < LINEAR)
                {
                    lines.push((axis, radius));
                }
                true
            }
            _ => false,
        });
        if round && lines.len() <= 4 {
            let mut found = Vec::new();
            for (line, radius) in &lines {
                let points: Vec<Vec3> = own
                    .iter()
                    .filter(|&&i| matches!(shape.faces[i].surface, Surface::Cylinder { axis, .. } if axis.same_line(line.origin, line.dir)))
                    .flat_map(|&i| face_samples(shape, &shape.faces[i]))
                    .collect();
                let hole = Hole::new(line, *radius, &points, &self.frame);
                let longer = |a: f64, b: f64| {
                    Tool::Hole(Hole {
                        from: hole.from - a,
                        to: hole.to + b,
                        ..hole
                    })
                };
                // Past the wall where there is room, else as deep as it is.
                let m = hole.diameter.max(0.2 * (hole.to - hole.from)) * 0.5;
                let s = 0.05 * hole.diameter;
                let variants = vec![
                    longer(m, m),
                    longer(s, s),
                    longer(m, 0.0),
                    longer(0.0, m),
                    longer(0.0, 0.0),
                ];
                if lines.len() == 1 && !partial {
                    found.extend(self.first(lab, variants, lump.volume).map(|x| x.0));
                } else {
                    // Part of a lump: only the material it must not touch.
                    for v in variants {
                        let mark = lab.mark();
                        let wrong = tool_body(lab, &v, &self.frame).and_then(|t| {
                            let whole = lab.volumes(&t)?;
                            let o = lab.overlaps(&t, &self.body)?;
                            Ok(if self.adds && !partial {
                                whole - o
                            } else if self.adds {
                                0.0
                            } else {
                                o
                            })
                        });
                        if lab.back(mark).is_err() {
                            return (Vec::new(), 1.0);
                        }
                        if wrong.is_ok_and(|w| w < 1e-3 * lump.volume) {
                            found.push(v);
                            break;
                        }
                    }
                }
            }
            if found.len() == lines.len() {
                return (found, 0.0);
            }
        }
        let turned = self.turned(lab, lump, &own);
        if let Some((t, miss)) = &turned
            && *miss < 0.01
        {
            return (vec![t.clone()], 0.0);
        }
        if let Some(t) = self.prism(lab, lump, &own, partial) {
            return (vec![t], 0.0);
        }
        // Most of it is turned: the rest stays plain.
        turned.map_or((Vec::new(), 1.0), |(t, miss)| (vec![t], miss))
    }

    /// A tool turned about another axis: a countersunk hole, a boss, an
    /// opening for a swirler.
    fn turned(&self, lab: &mut Lab, lump: &Lump, own: &[usize]) -> Option<(Tool, f64)> {
        let shape = &lump.shape;
        let mut axes: Vec<(Axis, f64)> = Vec::new();
        for &i in own {
            let f = &shape.faces[i];
            if let Surface::Cylinder { axis, .. }
            | Surface::Cone { axis, .. }
            | Surface::Torus { axis, .. } = f.surface
            {
                match axes
                    .iter_mut()
                    .find(|(a, _)| a.same_line(axis.origin, axis.dir))
                {
                    Some(x) => x.1 += f.area,
                    None => axes.push((axis, f.area)),
                }
            }
        }
        axes.sort_by(|a, b| b.1.total_cmp(&a.1));
        let axis = axes.first()?.0;
        let mut curves = Vec::new();
        for &i in own {
            curves.extend(meridian(shape, &shape.faces[i], &axis).unwrap_or_default());
        }
        let points: Vec<P2> = shape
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
        // A frame round the lump closes the profile where the base ends it.
        let frame_ = [
            Segment::line([a, 0.0], [b, 0.0]),
            Segment::line([b, 0.0], [b, r]),
            Segment::line([b, r], [a, r]),
            Segment::line([a, r], [a, 0.0]),
        ];
        // Loose ends run on out of the lump.
        let mut list = curves.clone();
        list.extend(frame_);
        let arrangement = Arrangement::closed(list, 4.0 * (b - a + r));
        let frame = Frame::new(axis);
        let mut taken = Vec::new();
        let (mut made, mut bad) = (0.0, 0.0);
        for (i, area) in arrangement.areas.iter().enumerate() {
            if area.inside[1] < 0.0 || area.area <= 0.0 {
                continue;
            }
            // Clear of the body's faces, as for the base's areas.
            let Some(profile) = Profile::of(&arrangement, &[i], &[]).grown(-CLEAR) else {
                continue;
            };
            let mark = lab.mark();
            let measured =
                turned_body(lab, &frame, &profile, None).and_then(|t| self.apart(lab, &t));
            lab.back(mark).ok()?;
            let Ok((whole, in_body, in_base)) = measured else {
                continue;
            };
            // What it does right and wrong.
            let (gain, wrong) = if self.adds {
                (in_body - in_base, whole - in_body)
            } else {
                (in_base - in_body, in_body)
            };
            crate::convert::trace(&format!(
                "    area {:.4} at {:.3?}: gain {gain:.4}, wrong {wrong:.4}",
                area.area, area.inside
            ));
            let small = 1e-4 * lump.volume;
            if wrong < small.max(0.2 * gain) && (self.adds || gain > small) {
                taken.push(i);
                made += gain;
                bad += wrong;
            }
        }
        if taken.is_empty() {
            return None;
        }
        let tool = Tool::Turned(Box::new(Turned {
            frame,
            profile: Profile::of(&arrangement, &taken, &[]),
        }));
        let mut miss = (bad.max(0.0) + (made - lump.volume).abs()) / lump.volume;
        crate::convert::trace(&format!(
            "  turned tool of {} areas: misses {miss:.6} of {:.4} mm3",
            taken.len(),
            lump.volume
        ));
        if (1e-4..0.02).contains(&miss) {
            miss = self.miss(lab, &tool, lump.volume).unwrap_or(miss);
        }
        (miss < 0.5).then_some((tool, miss))
    }

    /// A tool with walls along one direction: a vane, a slot.
    fn prism(&self, lab: &mut Lab, lump: &Lump, own: &[usize], partial: bool) -> Option<Tool> {
        let shape = &lump.shape;
        let axis = &self.frame.axis;
        let mut d = common_direction(shape, own, axis)?;
        let along_axis = axis.parallel(d);
        let plane = if along_axis {
            d = axis.dir;
            self.frame.cross_plane()
        } else {
            if dot(sub(lump.center, axis.origin), d) < 0.0 {
                d = mul(d, -1.0);
            }
            let x = unit(sub(axis.dir, mul(d, dot(axis.dir, d))));
            Plane {
                origin: axis.origin,
                x,
                y: cross(d, x),
            }
        };
        let mut curves = Vec::new();
        let mut known = Vec::new();
        for f in &shape.faces {
            let points: Vec<P2> = face_samples(shape, f)
                .iter()
                .map(|p| plane.to(*p))
                .collect();
            match f.surface {
                Surface::Plane { normal, .. } if dot(normal, d).abs() < 5.0 * ANGULAR => {
                    let mut ends = (points[0], points[0]);
                    for a in &points {
                        for b in &points {
                            if dist(*a, *b) > dist(ends.0, ends.1) {
                                ends = (*a, *b);
                            }
                        }
                    }
                    curves.push(Segment::line(ends.0, ends.1));
                }
                Surface::Cylinder { axis: own, radius } if own.parallel(d) => {
                    let c = plane.to(own.origin);
                    let mut angles: Vec<f64> = points
                        .iter()
                        .map(|p| (p[1] - c[1]).atan2(p[0] - c[0]).rem_euclid(TAU))
                        .collect();
                    angles.sort_by(f64::total_cmp);
                    let n = angles.len();
                    let (gap, at) = (0..n)
                        .map(|i| {
                            (
                                if i + 1 < n {
                                    angles[i + 1]
                                } else {
                                    angles[0] + TAU
                                } - angles[i],
                                i,
                            )
                        })
                        .max_by(|a, b| a.0.total_cmp(&b.0))?;
                    let from = angles[(at + 1) % n];
                    let whole = gap < TAU / 20.0;
                    curves.push(if whole {
                        Segment::arc(c, radius, 0.0, TAU)
                    } else {
                        Segment::arc(c, radius, from, from + TAU - gap)
                    });
                }
                Surface::Other => {
                    // One of its ends across the direction.
                    let end = f.edges.iter().map(|&e| &shape.edges[e]).find(|e| {
                        e.free.as_ref().is_some_and(|f| {
                            f.points
                                .iter()
                                .all(|p| dot(sub(*p, f.points[0]), d).abs() < LINEAR)
                        })
                    })?;
                    let free = end.free.as_ref()?.map(&|p| plane.to(p));
                    curves.extend(crate::curves::chain(&free.points, crate::curves::CHAIN));
                    known.push(free);
                }
                _ => {}
            }
        }
        let mut arrangement = Arrangement::closed(curves.clone(), 0.5 * self.size);
        let open = arrangement.areas.is_empty();
        if open {
            // Walls alone (a vane whose nose and tail lie on turned faces):
            // closed past its ends, for the turned faces to end it.
            let at: Vec<P2> = shape
                .faces
                .iter()
                .flat_map(|f| face_samples(shape, f))
                .map(|p| plane.to(p))
                .collect();
            let range = |k: usize| {
                at.iter()
                    .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| {
                        (l.min(p[k]), h.max(p[k]))
                    })
            };
            let ((a, b), (c, e)) = (range(0), range(1));
            let m = 0.1 * (b - a).max(e - c);
            let corners = [
                [a - m, c - m],
                [b + m, c - m],
                [b + m, e + m],
                [a - m, e + m],
            ];
            curves.extend((0..4).map(|i| Segment::line(corners[i], corners[(i + 1) % 4])));
            // The walls run on to the frame; the area between them.
            arrangement = Arrangement::closed(curves, 4.0 * (b - a + e - c));
            let center = plane.to(lump.center);
            arrangement.areas.retain(|x| x.area > 0.0);
            let inside = (0..arrangement.areas.len()).find(|&i| arrangement.contains(i, center))?;
            arrangement.areas = vec![arrangement.areas[inside].clone()];
        }
        if arrangement.areas.is_empty() {
            return None;
        }
        let points: Vec<Vec3> = shape
            .faces
            .iter()
            .flat_map(|f| face_samples(shape, f))
            .collect();
        let (from, to) = points
            .iter()
            .map(|p| dot(sub(*p, plane.origin), d))
            .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), t| {
                (l.min(t), h.max(t))
            });
        // The largest area; the others are what crossing walls enclose.
        let largest = (0..arrangement.areas.len()).max_by(|&a, &b| {
            arrangement.areas[a]
                .area
                .total_cmp(&arrangement.areas[b].area)
        })?;
        let all: Vec<usize> = (0..arrangement.areas.len()).collect();
        let m = 0.15 * (to - from);
        let make = |areas: &[usize], a: f64, b: f64, clip: bool| {
            Tool::Prism(Box::new(Prism {
                plane,
                profile: Profile::of(&arrangement, areas, &known),
                from: tidy(from - a),
                to: tidy(to + b),
                clip: clip.then(|| self.ring.clone()),
                along_axis,
            }))
        };
        let mut variants = Vec::new();
        for areas in [vec![largest], all] {
            for (a, b, clip) in [
                (0.0, 0.0, false),
                (m, m, false),
                (m, 0.0, false),
                (0.0, m, false),
                (m, m, true),
            ] {
                if clip && self.ring.inside.is_empty() || open && !clip {
                    continue;
                }
                variants.push(make(&areas, a, b, clip));
            }
            if arrangement.areas.len() == 1 {
                break;
            }
        }
        if partial {
            // Cut by the sector's planes: nothing whole to compare with.
            return None;
        }
        self.first(lab, variants, lump.volume).map(|x| x.0)
    }
}

/// What the targets have beside the tools, in pieces.
pub fn difference(
    lab: &mut Lab,
    targets: &[String],
    tools: &[String],
) -> Result<Vec<Lump>, String> {
    let before: Vec<String> = lab.uids()?;
    let mut left = Vec::new();
    for t in targets {
        let made = lab.feature(
            "",
            json!({"type": "combine", "target": t, "tools": tools, "operation": "cut", "keep_tools": true}),
        );
        match made {
            Ok(_) => left.push(t.clone()),
            // Wholly inside the tools: nothing of it is left.
            Err(e) if e.contains("invalid") || e.contains("failed") => return Err(e),
            Err(e) => crate::convert::trace(&format!("  {t} less {tools:?}: {e}")),
        }
    }
    let mut lumps = Vec::new();
    for b in lab.bodies()? {
        if left.contains(&b.uid) || !before.contains(&b.uid) {
            let shape = Shape::default();
            lumps.push(Lump {
                uid: b.uid,
                volume: b.volume,
                area: b.area,
                center: b.center,
                shape,
            });
        }
    }
    Ok(lumps)
}

/// How far trial bodies keep off the faces of the body (mm).
const CLEAR: f64 = 1e-3;

/// The base's areas and the shares of material in all of them.
fn shares(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    angle: Option<f64>,
    arrangement: &Arrangement,
    known: &[Free<P2>],
) -> Result<Vec<f64>, String> {
    let mut out = Vec::new();
    for (i, area) in arrangement.areas.iter().enumerate() {
        if area.inside[1] < 0.0 || area.area <= 0.0 {
            out.push(0.0);
            continue;
        }
        let mark = lab.mark();
        // Faces of the two that lie on one another are what booleans fail
        // on: a little inside the area there are none.
        let clear = Profile::of(arrangement, &[i], &[]).grown(-CLEAR);
        let share = clear
            .ok_or_else(|| "too narrow".to_owned())
            .and_then(|p| turned_body(lab, frame, &p, angle))
            .and_then(|t| Ok((lab.volumes(&t)?, lab.interference(&t, body)?)))
            .map(|(whole, shared)| shared / whole);
        lab.back(mark)?;
        let share = share.or_else(|_| {
            let mark = lab.mark();
            let share = turned_body(lab, frame, &Profile::of(arrangement, &[i], known), angle)
                .and_then(|t| {
                    let whole = lab.volumes(&t)?;
                    Ok(lab.overlaps(&t, &[body.to_owned()])? / whole)
                });
            lab.back(mark)?;
            share
        });
        out.push(share.unwrap_or(0.0));
    }
    Ok(out)
}

/// Angles about the axis in a full turn from those in a sector.
fn whole_turn(angles: &mut Vec<f64>, span: Option<f64>) {
    let Some(span) = span else { return };
    let n = (TAU / span).round();
    if (TAU / span - n).abs() > 1e-3 {
        return;
    }
    let first = angles.clone();
    for k in 1..n as usize {
        for a in &first {
            let b = a + span * k as f64;
            let near = angles.iter().any(|c| {
                let d = (c - b).rem_euclid(TAU);
                d < 1e-3 || d > TAU - 1e-3
            });
            if !near {
                angles.push(b);
            }
        }
    }
}

/// Faces that share an edge, in groups.
fn connected(shape: &Shape, faces: &[(usize, f64)]) -> Vec<Vec<(usize, f64)>> {
    let mut left = faces.to_vec();
    let mut out = Vec::new();
    while let Some(first) = left.pop() {
        let mut group = vec![first];
        let mut k = 0;
        while k < group.len() {
            let near: Vec<usize> = shape.faces[group[k].0]
                .edges
                .iter()
                .flat_map(|&e| shape.edges[e].faces.iter().copied())
                .collect();
            let (hit, rest): (Vec<_>, Vec<_>) = left.into_iter().partition(|f| near.contains(&f.0));
            group.extend(hit);
            left = rest;
            k += 1;
        }
        out.push(group);
    }
    out
}

/// The plan of a body about one axis.
pub fn plan(lab: &mut Lab, body: &str, axis: Axis) -> Result<Plan, String> {
    let start = lab.mark();
    let result = plan_inner(lab, body, axis);
    lab.back(start)?;
    result
}

fn plan_inner(lab: &mut Lab, body: &str, axis: Axis) -> Result<Plan, String> {
    let frame = Frame::new(axis);
    let mut shape = lab.shape(body)?;
    // Roundings off first: the walls then meet in the edges of the
    // features that made them.
    let mut roundings = Vec::new();
    let found = turned::roundings(&shape, &axis);
    if !found.is_empty() {
        // A radius the surface does not tell: that of the roundings it
        // hangs together with, else one from its width, as a guess (less
        // than 0).
        let mut found = found;
        for group in connected(&shape, &found) {
            let known = group.iter().map(|x| x.1).find(|r| *r > LINEAR);
            for x in found
                .iter_mut()
                .filter(|x| x.1 < LINEAR && group.iter().any(|g| g.0 == x.0))
            {
                x.1 = known.unwrap_or_else(|| -0.64 * turned::width(&shape, &shape.faces[x.0]));
            }
        }
        // All at once, else those that hang together.
        let mut clusters = vec![found.clone()];
        let mut first = true;
        while let Some(cluster) = clusters.pop() {
            let names: Vec<&str> = cluster
                .iter()
                .map(|(i, _)| shape.faces[*i].name.as_str())
                .collect();
            if lab
                .feature(
                    "",
                    json!({"type": "delete_face", "body": body, "faces": names}),
                )
                .is_ok()
            {
                roundings.extend(cluster.iter().map(|(i, r)| {
                    let f = &shape.faces[*i];
                    (f.name.clone(), *r, f.min, f.max)
                }));
            } else if first {
                clusters = connected(&shape, &found);
                if clusters.len() < 2 || clusters.len() > 16 {
                    clusters.clear();
                }
            }
            first = false;
        }
        crate::convert::trace(&format!(
            "  {} of {} roundings off",
            roundings.len(),
            found.len()
        ));
        if !roundings.is_empty() {
            shape = lab.shape(body)?;
        }
    }
    lab.trace(body, &mut shape, &axis)?;
    let volume = lab.volume(body)?;
    let span = sector(&shape, &frame);
    let planes: Vec<(Vec3, Vec3)> = match span {
        None => Vec::new(),
        Some((a, b)) => [a, b]
            .iter()
            .map(|t| (axis.origin, frame.turned(*t).side()))
            .collect(),
    };
    let (lo, hi) = shape.bounds();
    let size = norm(sub(hi, lo));
    let mut curves: Vec<Segment> = shape
        .faces
        .iter()
        .filter_map(|f| meridian(&shape, f, &axis))
        .flatten()
        .collect();
    if curves.is_empty() {
        return Err("no turned faces".to_owned());
    }
    let ends = curves
        .iter()
        .flat_map(|c| [c.a[0], c.b[0]])
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), s| {
            (l.min(s), h.max(s))
        });
    curves.push(Segment::line([ends.0, 0.0], [ends.1, 0.0]));
    let arrangement = Arrangement::closed(curves, 0.25 * size);
    if arrangement.areas.is_empty() {
        return Err("the turned faces enclose nothing".to_owned());
    }
    let (turned_frame, angle) = match span {
        Some((a, b)) => (frame.turned(a), Some(b - a)),
        None => (frame, None),
    };
    let known: Vec<Free<P2>> = shape
        .edges
        .iter()
        .filter_map(|e| {
            e.free
                .as_ref()
                .filter(|f| turned::in_meridian(&f.points, &axis))
        })
        .map(|f| f.map(&|p| axis.sr(p)))
        .collect();
    let shares = shares(lab, body, &turned_frame, angle, &arrangement, &known)?;
    for (a, share) in arrangement.areas.iter().zip(&shares) {
        crate::convert::trace(&format!(
            "  area {:.4} mm2 at {:.3?}: {share:.6}",
            a.area, a.inside
        ));
    }
    let some: Vec<usize> = (0..shares.len()).filter(|&i| shares[i] > 1e-4).collect();
    let mixed: Vec<usize> = some
        .iter()
        .copied()
        .filter(|&i| shares[i] < 1.0 - 1e-5)
        .collect();
    // Mostly material: holes in the base; mostly none: vanes on it. The
    // other way round when that leaves less unexplained.
    let mut best: Option<Plan> = None;
    for limit in [0.5, 0.0, 1.0] {
        if limit != 0.5 && mixed.is_empty() {
            break;
        }
        let filled: Vec<usize> = some
            .iter()
            .copied()
            .filter(|&i| shares[i] >= 1.0 - 1e-5 || shares[i] >= limit)
            .collect();
        if filled.is_empty() {
            continue;
        }
        let mark = lab.mark();
        let attempt = attempt(
            lab,
            body,
            &frame,
            &turned_frame,
            angle,
            span,
            &planes,
            &arrangement,
            &known,
            &filled,
            &mixed,
            size,
        );
        lab.back(mark)?;
        if let Ok(mut plan) = attempt {
            plan.volume = volume;
            plan.sector = span;
            plan.roundings = roundings.clone();
            crate::convert::trace(&format!(
                "  filled from {limit}: {} rows, cost {}, {:.4} left: {:?}",
                plan.rows.len(),
                plan.cost(),
                plan.unrecognised(),
                plan.rest
                    .iter()
                    .take(4)
                    .map(|r| (r.adds, r.faces, r.volume, r.center))
                    .collect::<Vec<_>>()
            ));
            let good = plan.unrecognised() < 1e-4 * volume && plan.cost() < 12;
            if best.as_ref().is_none_or(|b| plan.better(b)) {
                best = Some(plan);
            }
            if good {
                break;
            }
        }
    }
    best.ok_or_else(|| "no base could be made".to_owned())
}

#[allow(clippy::too_many_arguments)]
fn attempt(
    lab: &mut Lab,
    body: &str,
    frame: &Frame,
    turned_frame: &Frame,
    angle: Option<f64>,
    span: Option<(f64, f64)>,
    planes: &[(Vec3, Vec3)],
    arrangement: &Arrangement,
    known: &[Free<P2>],
    filled: &[usize],
    mixed: &[usize],
    size: f64,
) -> Result<Plan, String> {
    let base = Profile::of(arrangement, filled, known);
    let axis = &frame.axis;
    let mut plan = Plan {
        frame: *frame,
        sector: None,
        base: base.clone(),
        rows: Vec::new(),
        rest: Vec::new(),
        roundings: Vec::new(),
        volume: 0.0,
    };
    let base_body = turned_body(lab, turned_frame, &base, angle)?;
    let whole = lab.volume(body)?;
    // The base a little larger and a little smaller: what the body has
    // outside the one and lacks inside the other.
    let mut clear: [Option<Vec<String>>; 2] = [None, None];
    for (k, d) in [(0, CLEAR), (1, -CLEAR)] {
        if let Some(p) = Profile::of(arrangement, filled, &[]).grown(d) {
            let mark = lab.mark();
            match turned_body(lab, turned_frame, &p, angle) {
                Ok(b) => clear[k] = Some(b),
                Err(_) => lab.back(mark)?,
            }
        }
    }
    let mut beside = [f64::INFINITY; 2];
    for (k, b) in clear.iter().enumerate() {
        if let Some(b) = b {
            let own = if k == 0 { whole } else { lab.volumes(b)? };
            if let Ok(shared) = lab.interference(b, body) {
                beside[k] = own - shared;
            }
        }
    }
    let wedge = match angle {
        None => None,
        Some(a) => {
            let (l, h) = arrangement
                .segments
                .iter()
                .flat_map(|s| [s.a[0], s.b[0]])
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), s| {
                    (l.min(s), h.max(s))
                });
            let (l, h, r) = (l - size, h + size, 2.0 * size);
            let corners = [[l, 0.0], [h, 0.0], [h, r], [l, r]];
            let outline = Profile {
                curves: (0..4)
                    .map(|i| Segment::line(corners[i], corners[(i + 1) % 4]))
                    .collect(),
                inside: vec![[0.5 * (l + h), 0.5 * r]],
                ..Profile::default()
            };
            turned_body(lab, turned_frame, &outline, Some(a))?.pop()
        }
    };
    for adds in [true, false] {
        if beside[usize::from(!adds)] < 1e-7 * whole {
            continue;
        }
        let areas: Vec<usize> = mixed
            .iter()
            .copied()
            .filter(|i| filled.contains(i) != adds)
            .collect();
        let source = [body.to_owned()];
        let mut found: Result<(Vec<Lump>, Vec<String>), String> = Err("no base".to_owned());
        for base in [Some(&base_body), clear[usize::from(!adds)].as_ref()]
            .into_iter()
            .flatten()
        {
            let mark = lab.mark();
            let lumps = if adds {
                difference(lab, &source, base)
            } else {
                difference(lab, base, &source)
            };
            let lumps = lumps.and_then(|mut lumps| {
                for l in &mut lumps {
                    l.shape = lab.shape(&l.uid)?;
                    lab.trace(&l.uid, &mut l.shape, axis)?;
                }
                Ok(lumps)
            });
            lab.back(mark)?;
            found = lumps.map(|l| (l, base.clone()));
            match &found {
                Ok(_) => break,
                Err(e) => crate::convert::trace(&format!("  lumps: {e}")),
            }
        }
        let (lumps, base) = found?;
        let bench = Bench {
            body: vec![body.to_owned()],
            base,
            wedge: wedge.clone(),
            adds,
            frame: *frame,
            ring: Profile::of(arrangement, &areas, known),
            size,
        };
        sort_lumps(lab, &bench, lumps, planes, span, &mut plan)?;
    }
    for row in &mut plan.rows {
        whole_turn(&mut row.angles, span.map(|(a, b)| b - a));
    }
    Ok(plan)
}

fn sort_lumps(
    lab: &mut Lab,
    bench: &Bench,
    lumps: Vec<Lump>,
    planes: &[(Vec3, Vec3)],
    span: Option<(f64, f64)>,
    plan: &mut Plan,
) -> Result<(), String> {
    let axis = &bench.frame.axis;
    let largest = lumps.iter().map(|l| l.volume).fold(0.0, f64::max);
    // Equal lumps at equal places along and off the axis: one group.
    let mut groups: Vec<Vec<Lump>> = Vec::new();
    for l in lumps {
        if l.volume < 1e-7 * largest || l.uid.is_empty() {
            continue;
        }
        let same = groups.iter_mut().find(|g| {
            let o = &g[0];
            (o.volume - l.volume).abs() < 2e-4 * o.volume
                && (o.area - l.area).abs() < 5e-4 * o.area
                && o.shape.faces.len() == l.shape.faces.len()
                && dist(axis.sr(o.center), axis.sr(l.center)) < 5.0 * LINEAR
        });
        match same {
            Some(g) => g.push(l),
            None => groups.push(vec![l]),
        }
    }
    let on_edge = |l: &Lump| {
        l.shape.faces.iter().any(|f| {
            matches!(f.surface, Surface::Plane { origin, normal }
                if planes.iter().any(|(o, n)| norm(cross(normal, *n)) < ANGULAR
                    && through(axis, origin, normal) && dot(sub(origin, *o), *n).abs() < LINEAR))
        })
    };
    // Whole lumps before those the sector's planes cut.
    groups.sort_by_key(|g| on_edge(&g[0]));
    for g in groups {
        let first = &g[0];
        let (tools, miss) = bench.tools(lab, first, planes);
        if !tools.is_empty() && miss > 0.0 {
            plan.rest.extend(g.iter().map(|l| Rest {
                adds: bench.adds,
                center: l.center,
                volume: miss * l.volume,
                faces: l.shape.faces.len(),
            }));
        }
        let turns: Vec<f64> = g
            .iter()
            .map(|l| bench.frame.angle(l.center) - bench.frame.angle(first.center))
            .collect();
        if tools.is_empty() {
            // A vane or slot the sector's plane cuts belongs to a row that
            // goes on over it.
            if on_edge(first) && span.is_some() && covered(plan, bench, first, span) {
                continue;
            }
            plan.rest.extend(g.iter().map(|l| Rest {
                adds: bench.adds,
                center: l.center,
                volume: l.volume,
                faces: l.shape.faces.len(),
            }));
            continue;
        }
        for tool in tools {
            // The same hole as in a row found before (cut by a plane, or
            // the wall's other side): one row.
            if let Tool::Hole(h) = &tool
                && let Some(row) = plan.rows.iter_mut().find(|r| {
                    r.adds == bench.adds && matches!(&r.tool, Tool::Hole(o) if o.matches(h))
                })
            {
                let Tool::Hole(o) = &mut row.tool else {
                    continue;
                };
                o.from = o.from.min(h.from);
                o.to = o.to.max(h.to);
                let turn = h.angle - o.angle;
                for t in &turns {
                    let a = turn + t;
                    if !row.angles.iter().any(|b| near(a, *b)) {
                        row.angles.push(a);
                    }
                }
                continue;
            }
            plan.rows.push(Row {
                tool,
                adds: bench.adds,
                angles: turns.clone(),
            });
        }
    }
    Ok(())
}

pub fn near(a: f64, b: f64) -> bool {
    let d = (a - b).rem_euclid(TAU);
    d < 1e-3 || d > TAU - 1e-3
}

/// Whether a row of vanes or slots, continued round the axis, has an
/// element within the pitch of a lump cut by a sector's plane.
fn covered(plan: &Plan, bench: &Bench, lump: &Lump, span: Option<(f64, f64)>) -> bool {
    let radius = bench.frame.axis.sr(lump.center);
    plan.rows.iter().any(|r| {
        if r.adds != bench.adds || matches!(r.tool, Tool::Hole(_)) {
            return false;
        }
        let mut angles = r.angles.clone();
        whole_turn(&mut angles, span.map(|(a, b)| b - a));
        let n = angles.len();
        // Its own ring: the lump lies in the tool's reach along the axis.
        let reach = match &r.tool {
            Tool::Prism(p) if p.along_axis => {
                p.from - LINEAR <= radius[0] && radius[0] <= p.to + LINEAR
            }
            _ => true,
        };
        n >= 2 && reach
    })
}
