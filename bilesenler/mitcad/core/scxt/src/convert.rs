// SPDX-License-Identifier: MIT
//! The bodies of a transmit file as the neutral B-rep model (millimetres).
//!
//! In the file:
//! - A body's regions are solid (`S`) or void; a solid region is a lump.
//!   A shell lists the faces whose back it touches (`face`) and those whose
//!   front it touches (`front_face`): the faces of a solid look out of it.
//! - A face's normal is its surface's natural normal, reversed by the
//!   surface's sense and by the face's; its loops have it on their left.
//! - A fin is one use of an edge by a loop; it ends at its vertex, and runs
//!   along the edge when its sense is `+`. An edge runs along its curve,
//!   reversed by the curve's sense.
//! - An edge of a tolerance of its own has no curve; its fins have each
//!   one, in the parameters of their face's surface.
//! - Lengths are metres.

use std::collections::{HashMap, HashSet};
use std::f64::consts::TAU;

use mitcad_asm::brep::{
    BSplineCurve, BSplineCurve2d, BSplineSurface, Body, Coedge, Curve, Edge, Face, Lump, P3, Shell,
    Surface, Vertex, add, dist, normalize, scale,
};
use mitcad_asm::convert::{ConvertedBody, LoopTidy, parameters_at, tidy_loop};

use crate::file::{File, Result, XtError, error};
use crate::surface::{chord_params, point, refine};

/// Millimetres per unit of the file.
const MM: f64 = 1000.0;

/// How far (mm) a curve through points may be from the exact one.
const FIT: f64 = 1e-4;

/// The node types converted.
mod node {
    pub const BODY: u16 = 12;
    pub const LINE: u16 = 30;
    pub const CIRCLE: u16 = 31;
    pub const ELLIPSE: u16 = 32;
    pub const INTERSECTION: u16 = 38;
    pub const PLANE: u16 = 50;
    pub const CYLINDER: u16 = 51;
    pub const CONE: u16 = 52;
    pub const SPHERE: u16 = 53;
    pub const TORUS: u16 = 54;
    pub const BLENDED_EDGE: u16 = 56;
    pub const OFFSET_SURF: u16 = 60;
    pub const SWEPT_SURF: u16 = 67;
    pub const SPUN_SURF: u16 = 68;
    pub const ATTRIBUTE: u16 = 81;
    pub const CHAR_VALUES: u16 = 84;
    pub const B_SURFACE: u16 = 124;
    pub const TRIMMED_CURVE: u16 = 133;
    pub const B_CURVE: u16 = 134;
    pub const SP_CURVE: u16 = 137;
}

/// The bodies of the file, in its order. [`ConvertedBody::record`] and
/// [`ConvertedBody::face_records`] are the nodes they come from.
pub fn convert_file(file: &File) -> Vec<ConvertedBody> {
    let bodies: Vec<u32> = file.of_type(node::BODY).collect();
    bodies.into_iter().map(|b| convert_body(file, b)).collect()
}

/// The texts attached to nodes (bodies, faces, edges), by node.
pub fn texts(file: &File) -> HashMap<u32, Vec<String>> {
    let mut out: HashMap<u32, Vec<String>> = HashMap::new();
    for attribute in file.of_type(node::ATTRIBUTE) {
        let Ok(Some(owner)) = file.pointer(attribute, "owner") else {
            continue;
        };
        let values = file.pointers(attribute, "fields").unwrap_or_default();
        for value in values.into_iter().flatten() {
            if file.type_of(value) == Some(node::CHAR_VALUES)
                && let Ok(text) = file.text(value, "values")
            {
                out.entry(owner).or_default().push(text);
            }
        }
    }
    out
}

/// A curve of the file: the curve, the part of it a trimmed one is, and
/// whether the file's runs against it.
struct FileCurve {
    curve: Curve,
    trim: Option<(f64, f64)>,
    reversed: bool,
}

/// The weights of a B-spline's poles; `None` when it is not rational.
type Weights = Option<Vec<f64>>;

/// An edge in the neutral model.
#[derive(Clone, Copy)]
struct EdgeRef {
    edge: usize,
    /// Runs along the file's edge.
    along: bool,
}

struct Converter<'a> {
    file: &'a File,
    body: Body,
    issues: Vec<String>,
    vertices: HashMap<u32, usize>,
    edges: HashMap<u32, EdgeRef>,
    surfaces: HashMap<u32, (usize, bool)>,
    face_records: Vec<usize>,
    tidied: LoopTidy,
    degenerate_edges: usize,
}

fn convert_body(file: &File, body: u32) -> ConvertedBody {
    let mut c = Converter {
        file,
        body: Body::default(),
        issues: Vec::new(),
        vertices: HashMap::new(),
        edges: HashMap::new(),
        surfaces: HashMap::new(),
        face_records: Vec::new(),
        tidied: LoopTidy::default(),
        degenerate_edges: 0,
    };
    if let Err(e) = c.regions(body) {
        c.issues.push(format!("body {body}: {e}"));
    }
    if c.body.faces.is_empty() && c.issues.is_empty() {
        c.issues
            .push("body without faces; its wires are not read".into());
    }
    c.body.split_disconnected_shells();
    let unknown = |s: usize| matches!(c.body.surfaces[s], Surface::Unknown(_));
    let skipped_faces = c.body.faces.iter().filter(|f| unknown(f.surface)).count();
    let unknown_edges = c
        .body
        .edges
        .iter()
        .filter(|e| matches!(c.body.curves[e.curve], Curve::Unknown(_)))
        .count();
    let check = c.body.check(1e-3);
    ConvertedBody {
        record: body as usize,
        top_level: true,
        issues: c.issues,
        skipped_faces,
        unknown_edges,
        degenerate_edges: c.degenerate_edges,
        tidied: c.tidied,
        check,
        face_records: c.face_records,
        stored_blends: Vec::new(),
        offsets: Box::default(),
        body: c.body,
    }
}

impl Converter<'_> {
    fn regions(&mut self, body: u32) -> Result<()> {
        let file = self.file;
        let regions = file.list(file.pointer(body, "region")?, "next")?;
        let mut solid = Vec::new();
        let mut void = Vec::new();
        for region in regions {
            let shells = file.list(file.pointer(region, "shell")?, "next")?;
            match file.character(region, "type")? {
                b'S' => solid.push(shells),
                _ => void.extend(shells),
            }
        }
        let mut used = HashSet::new();
        for shells in solid {
            let mut lump = Lump::default();
            for s in shells {
                let backs = file.list(file.pointer(s, "face")?, "next")?;
                let fronts = file.list(file.pointer(s, "front_face")?, "next_front")?;
                // A face with the solid on both sides bounds nothing.
                let inside: HashSet<u32> = {
                    let fronts: HashSet<u32> = fronts.iter().copied().collect();
                    backs
                        .iter()
                        .copied()
                        .filter(|f| fronts.contains(f))
                        .collect()
                };
                let mut shell = Shell::default();
                for (list, front) in [(backs, false), (fronts, true)] {
                    for f in list {
                        used.insert(f);
                        if !inside.contains(&f)
                            && let Some(face) = self.face(f, front)?
                        {
                            shell.faces.push(face);
                        }
                    }
                }
                if !shell.faces.is_empty() {
                    lump.shells.push(shell);
                }
            }
            if !lump.shells.is_empty() {
                self.body.lumps.push(lump);
            }
        }
        // The faces no solid touches are sheets.
        let mut shell = Shell::default();
        for s in void {
            for f in file.list(file.pointer(s, "face")?, "next")? {
                if used.insert(f)
                    && let Some(face) = self.face(f, false)?
                {
                    shell.faces.push(face);
                }
            }
        }
        if !shell.faces.is_empty() {
            self.body.lumps.push(Lump {
                shells: vec![shell],
            });
        }
        Ok(())
    }

    /// Converts a face, turned round when the solid is in `front` of it.
    fn face(&mut self, face: u32, front: bool) -> Result<Option<usize>> {
        let file = self.file;
        let (surface, reversed) = match file.pointer(face, "surface")? {
            Some(s) => self.surface(s),
            None => self.unknown_surface(face, "face without surface"),
        };
        let reversed = reversed != (file.character(face, "sense")? == b'-');
        let planar = matches!(self.body.surfaces[surface], Surface::Plane { .. });
        let mut loops = Vec::new();
        let mut point_loops = Vec::new();
        let file_loops = file.list(file.pointer(face, "loop")?, "next")?;
        for &l in &file_loops {
            let Some(first) = file.pointer(l, "fin")? else {
                continue;
            };
            let mut coedges = Vec::new();
            for fin in self.ring(first)? {
                let Some(edge) = file.pointer(fin, "edge")? else {
                    // A loop of a vertex alone.
                    if let Some(v) = file.pointer(fin, "vertex")? {
                        let v = self.vertex(v)?;
                        point_loops.push(v);
                        self.degenerate_edges += 1;
                    }
                    continue;
                };
                let along = file.character(fin, "sense")? == b'+';
                let e = self.edge(edge)?;
                coedges.push(Coedge {
                    edge: e.edge,
                    forward: along == e.along,
                });
            }
            if front {
                coedges.reverse();
                for c in &mut coedges {
                    c.forward = !c.forward;
                }
            }
            let (tidy, spurs, pinches) = tidy_loop(coedges, &self.body.edges, planar);
            self.tidied.spurs += spurs;
            self.tidied.pinches += pinches;
            loops.extend(tidy);
        }
        // Without its loops a face would be its whole, unbounded surface.
        if !file_loops.is_empty() && loops.is_empty() && point_loops.is_empty() {
            self.issues
                .push(format!("face {face}: none of its loops could be read"));
            return Ok(None);
        }
        self.face_records.push(face as usize);
        self.body.faces.push(Face {
            surface,
            reversed: reversed != front,
            double_sided: false,
            loops,
            point_loops,
        });
        Ok(Some(self.body.faces.len() - 1))
    }

    /// The fins of the loop `first` is in.
    fn ring(&self, first: u32) -> Result<Vec<u32>> {
        let mut out = vec![first];
        let mut at = first;
        while let Some(next) = self.file.pointer(at, "forward")? {
            if next == first {
                return Ok(out);
            }
            if out.len() > self.file.order.len() {
                return error("a loop does not end");
            }
            out.push(next);
            at = next;
        }
        Ok(out)
    }

    fn vertex(&mut self, vertex: u32) -> Result<usize> {
        if let Some(&v) = self.vertices.get(&vertex) {
            return Ok(v);
        }
        let Some(p) = self.file.pointer(vertex, "point")? else {
            return error(format!("vertex {vertex} has no point"));
        };
        self.body.vertices.push(Vertex {
            point: scale(self.file.vector(p, "pvec")?, MM),
            tolerance: self.tolerance(vertex)?,
        });
        let v = self.body.vertices.len() - 1;
        self.vertices.insert(vertex, v);
        Ok(v)
    }

    /// The tolerance of a vertex or an edge, 0 where it has none.
    fn tolerance(&self, entity: u32) -> Result<f64> {
        let t = self.file.double(entity, "tolerance")?;
        Ok(if t > 0.0 { t * MM } else { 0.0 })
    }

    fn edge(&mut self, edge: u32) -> Result<EdgeRef> {
        if let Some(&e) = self.edges.get(&edge) {
            return Ok(e);
        }
        let file = self.file;
        // The edge's fins; those of no loop only close the list.
        let mut fins = Vec::new();
        let first = file.pointer(edge, "fin")?;
        let mut at = first;
        while let Some(fin) = at {
            if file.pointer(fin, "loop")?.is_some() {
                fins.push(fin);
            }
            at = file.pointer(fin, "other")?.filter(|f| Some(*f) != first);
            if fins.len() > file.order.len() {
                return error(format!("the fins of edge {edge} do not end"));
            }
        }
        let Some(&fin) = fins.first() else {
            return error(format!("edge {edge} is in no loop"));
        };
        let end = file.pointer(fin, "vertex")?;
        let start = match file.pointer(fin, "backward")? {
            Some(before) => file.pointer(before, "vertex")?,
            None => None,
        };
        let ends = match (start, end) {
            (Some(a), Some(b)) => {
                let (a, b) = (self.vertex(a)?, self.vertex(b)?);
                Some(if file.character(fin, "sense")? == b'+' {
                    [a, b]
                } else {
                    [b, a]
                })
            }
            _ => None,
        };
        let tolerance = self.tolerance(edge)?;
        let curve = match file.pointer(edge, "curve")? {
            Some(curve) => self.curve(curve),
            None => {
                let mut found = error(format!("edge {edge} has no curve"));
                for &fin in &fins {
                    if let Some(curve) = file.pointer(fin, "curve")? {
                        found = self.curve(curve);
                        if found.is_ok() {
                            break;
                        }
                    }
                }
                found
            }
        };
        let (curve, t, vertices, along) = match (curve, ends) {
            (Ok(c), ends) => self.place(c, ends, tolerance),
            (Err(e), Some(ends)) => {
                self.issues.push(format!("edge {edge}: {e}"));
                (Curve::Unknown(e.to_string()), [0.0, 1.0], ends, true)
            }
            (Err(e), None) => return Err(e),
        };
        self.body.curves.push(curve);
        self.body.edges.push(Edge {
            curve: self.body.curves.len() - 1,
            t,
            vertices,
            tolerance,
        });
        let e = EdgeRef {
            edge: self.body.edges.len() - 1,
            along,
        };
        self.edges.insert(edge, e);
        Ok(e)
    }

    /// The part of its curve an edge is, from the lower parameter to the
    /// higher, with the vertices in that order and whether that is the
    /// edge's own direction. A ring gets a vertex.
    fn place(
        &mut self,
        c: FileCurve,
        ends: Option<[usize; 2]>,
        tolerance: f64,
    ) -> (Curve, [f64; 2], [usize; 2], bool) {
        let curve = c.curve;
        let Some([start, end]) = ends else {
            let whole = curve.range().unwrap_or((0.0, TAU));
            let (a, b) = c.trim.unwrap_or(whole);
            let t = [a.min(b), a.max(b)];
            self.body.vertices.push(Vertex {
                point: curve.eval(t[0]),
                tolerance,
            });
            let v = self.body.vertices.len() - 1;
            return (curve, t, [v, v], (a <= b) != c.reversed);
        };
        let [p, q] = [start, end].map(|v| self.body.vertices[v].point);
        let slack = 1e-3
            + tolerance
            + self.body.vertices[start]
                .tolerance
                .max(self.body.vertices[end].tolerance);
        if let Some((a, b)) = c.trim {
            let (a, b) = if c.reversed { (b, a) } else { (a, b) };
            let gap = |a: f64, b: f64| dist(curve.eval(a), p).max(dist(curve.eval(b), q));
            // A trimmed curve's parameters, unless they are of something
            // else than its ends.
            for (a, b) in [(a, b), (b, a)] {
                if a != b && gap(a, b) <= slack {
                    return if a < b {
                        (curve, [a, b], [start, end], true)
                    } else {
                        (curve, [b, a], [end, start], false)
                    };
                }
            }
        }
        let (a, b) = parameters_at(&curve, p, q, c.reversed);
        if a <= b {
            (across_seam(curve, [a, b]), [a, b], [start, end], true)
        } else {
            (across_seam(curve, [b, a]), [b, a], [end, start], false)
        }
    }

    fn curve(&self, curve: u32) -> Result<FileCurve> {
        self.curve_within(curve, 0)
    }

    fn curve_within(&self, curve: u32, depth: usize) -> Result<FileCurve> {
        if depth > 8 {
            return error("curves refer to one another without end");
        }
        let file = self.file;
        let reversed = file.character(curve, "sense")? == b'-';
        let kind = file.type_of(curve).unwrap_or(0);
        let mut trim = None;
        let geometry = match kind {
            node::LINE => Curve::Line {
                origin: scale(file.vector(curve, "pvec")?, MM),
                dir: normalize(file.vector(curve, "direction")?),
            },
            node::CIRCLE | node::ELLIPSE => {
                let (major, minor) = if kind == node::CIRCLE {
                    let r = file.double(curve, "radius")?;
                    (r, r)
                } else {
                    (
                        file.double(curve, "major_radius")?,
                        file.double(curve, "minor_radius")?,
                    )
                };
                Curve::Ellipse {
                    center: scale(file.vector(curve, "centre")?, MM),
                    normal: normalize(file.vector(curve, "normal")?),
                    major_dir: normalize(file.vector(curve, "x_axis")?),
                    major: major * MM,
                    minor: minor * MM,
                }
            }
            node::B_CURVE => {
                let (n, points) = self.nurbs_curve(curve)?;
                let mut poles = Vec::with_capacity(points.len());
                for p in points {
                    let [x, y, z] = p[..] else {
                        return error("a curve in space without three coordinates");
                    };
                    poles.push(scale([x, y, z], MM));
                }
                let out = BSplineCurve {
                    degree: n.degree,
                    knots: n.knots,
                    mults: n.mults,
                    poles,
                    weights: n.weights,
                    periodic: n.periodic,
                };
                if !out.is_valid() {
                    return error("invalid B-spline curve");
                }
                Curve::BSpline(out)
            }
            node::TRIMMED_CURVE => {
                let basis = file
                    .pointer(curve, "basis_curve")?
                    .ok_or_else(|| XtError("a trimmed curve of no curve".into()))?;
                let inner = self.curve_within(basis, depth + 1)?;
                let t = [file.double(curve, "parm_1")?, file.double(curve, "parm_2")?];
                // The parameters are of the curve as it is stored; those of
                // an intersection are not of its points here.
                trim = match &inner.curve {
                    Curve::Line { .. } => Some((t[0] * MM, t[1] * MM)),
                    _ if file.type_of(basis) == Some(node::INTERSECTION) => None,
                    _ => Some((t[0], t[1])),
                };
                // They run in the trimmed curve's direction, the sense of
                // its basis included.
                return Ok(FileCurve {
                    reversed: match trim {
                        Some(_) => reversed,
                        None => inner.reversed != reversed,
                    },
                    curve: inner.curve,
                    trim,
                });
            }
            node::SP_CURVE => self.surface_curve(curve)?,
            node::INTERSECTION => self.intersection(curve)?,
            other => return error(format!("a curve of type {other} is not supported")),
        };
        Ok(FileCurve {
            curve: geometry,
            trim,
            reversed,
        })
    }

    /// The curve through the points of an intersection of two surfaces.
    fn intersection(&self, curve: u32) -> Result<Curve> {
        let file = self.file;
        let Some(chart) = file.pointer(curve, "chart")? else {
            return error("an intersection curve without points");
        };
        let mut points: Vec<P3> = file
            .doubles(chart, "hvec")?
            .as_chunks::<3>()
            .0
            .iter()
            .map(|p| [p[0] * MM, p[1] * MM, p[2] * MM])
            .collect();
        if points.len() < 2 {
            return error("an intersection curve without points");
        }
        let surfaces = file.pointers(curve, "surface")?;
        if let [Some(a), Some(b)] = surfaces[..]
            && let (Ok((a, _)), Ok((b, _))) =
                (self.surface_geometry(a, 0), self.surface_geometry(b, 0))
        {
            points = refine([&a, &b], &points, FIT);
        }
        Ok(Curve::Interpolated {
            params: chord_params(&points),
            points,
        })
    }

    /// A curve in the parameters of a surface: on a plane exactly, else
    /// through points of it.
    fn surface_curve(&self, curve: u32) -> Result<Curve> {
        let file = self.file;
        let (Some(surface), Some(pcurve)) = (
            file.pointer(curve, "surface")?,
            file.pointer(curve, "b_curve")?,
        ) else {
            return error("a curve on a surface without them");
        };
        let (geometry, _) = self.surface_geometry(surface, 0)?;
        let (n, points) = self.nurbs_curve(pcurve)?;
        // The file's parameters as OCCT's.
        let by = match (&geometry, file.type_of(surface)) {
            (Surface::Plane { .. }, _) => [MM, MM],
            (Surface::Cone { half_angle, .. }, _) => [1.0, MM / half_angle.cos()],
            (Surface::Extrusion { curve, .. }, _) => [
                if matches!(curve, Curve::Line { .. }) {
                    MM
                } else {
                    1.0
                },
                MM,
            ],
            _ => [1.0, 1.0],
        };
        // (A surface of revolution's are the other way round.)
        let swap = matches!(geometry, Surface::Revolution { .. });
        let mut poles = Vec::with_capacity(points.len());
        for p in points {
            let [u, v] = p[..] else {
                return error("a curve on a surface without two coordinates");
            };
            poles.push(if swap { [v, u] } else { [u * by[0], v * by[1]] });
        }
        if let Surface::Plane { .. } = geometry {
            let at = |p: &[f64; 2]| point(&geometry, p[0], p[1]);
            let out = BSplineCurve {
                degree: n.degree,
                knots: n.knots,
                mults: n.mults,
                poles: poles.iter().filter_map(at).collect(),
                weights: n.weights,
                periodic: n.periodic,
            };
            if !out.is_valid() {
                return error("invalid curve on a plane");
            }
            return Ok(Curve::BSpline(out));
        }
        let flat = BSplineCurve2d {
            degree: n.degree,
            knots: n.knots,
            mults: n.mults,
            poles,
            weights: n.weights,
        };
        if !flat.is_valid() {
            return error("invalid curve on a surface");
        }
        // (Evaluated as a curve in space.)
        let as_3d = BSplineCurve {
            degree: flat.degree,
            knots: flat.knots.clone(),
            mults: flat.mults.clone(),
            poles: flat.poles.iter().map(|p| [p[0], p[1], 0.0]).collect(),
            weights: flat.weights.clone(),
            periodic: false,
        };
        let steps = (128 / (flat.knots.len() - 1)).clamp(8, 32);
        let mut params = vec![flat.knots[0]];
        for w in flat.knots.windows(2) {
            params.extend((1..=steps).map(|i| w[0] + (w[1] - w[0]) * i as f64 / steps as f64));
        }
        let points: Option<Vec<P3>> = params
            .iter()
            .map(|&t| {
                let p = as_3d.eval(t);
                point(&geometry, p[0], p[1])
            })
            .collect();
        Ok(match points {
            Some(points) => Curve::Interpolated { params, points },
            None => Curve::OnSurface {
                surface: Box::new(geometry),
                pcurve: flat,
            },
        })
    }

    /// The B-spline of a `B_CURVE` node: its knots, and its poles without
    /// their weights.
    fn nurbs_curve(&self, curve: u32) -> Result<(Nurbs, Vec<Vec<f64>>)> {
        let file = self.file;
        let n = file
            .pointer(curve, "nurbs")?
            .ok_or_else(|| XtError("a B-spline curve without its data".into()))?;
        let (points, weights) = self.poles(n, self.count(n, "n_vertices")?)?;
        Ok((
            Nurbs {
                degree: degree(file.int(n, "degree")?)?,
                knots: self.knots(n, "knots", "n_knots")?,
                mults: self.mults(n, "knot_mult", "n_knots")?,
                weights,
                periodic: file.int(n, "periodic")? != 0,
            },
            points,
        ))
    }

    /// The distinct knots of a B-spline's data. They and their
    /// multiplicities may be followed by zeros, `count` holds their number.
    fn knots(&self, n: u32, field: &str, count: &str) -> Result<Vec<f64>> {
        let count = self.count(n, count)?;
        match self.file.pointer(n, field)? {
            Some(k) => Ok(first(self.file.doubles(k, "knots")?, count).to_vec()),
            None => error("a B-spline without knots"),
        }
    }

    fn mults(&self, n: u32, field: &str, count: &str) -> Result<Vec<usize>> {
        let count = self.count(n, count)?;
        match self.file.pointer(n, field)? {
            Some(k) => first(self.file.ints(k, "mult")?, count)
                .iter()
                .map(|m| usize::try_from(*m).map_err(|_| XtError("a negative multiplicity".into())))
                .collect(),
            None => error("a B-spline without multiplicities"),
        }
    }

    fn count(&self, n: u32, field: &str) -> Result<usize> {
        usize::try_from(self.file.int(n, field)?)
            .map_err(|_| XtError(format!("a negative {field}")))
    }

    /// The `count` poles of a B-spline's data, their weights divided out.
    fn poles(&self, n: u32, count: usize) -> Result<(Vec<Vec<f64>>, Weights)> {
        let file = self.file;
        let Some(vertices) = file.pointer(n, "bspline_vertices")? else {
            return error("a B-spline without poles");
        };
        let size = usize::try_from(file.int(n, "vertex_dim")?).unwrap_or(0);
        if size < 2 {
            return error("a B-spline of less than two dimensions");
        }
        let all = file
            .doubles(vertices, "vertices")?
            .chunks_exact(size)
            .take(count);
        if file.int(n, "rational")? == 0 {
            return Ok((all.map(<[f64]>::to_vec).collect(), None));
        }
        let mut poles = Vec::new();
        let mut weights = Vec::new();
        for p in all {
            let w = p[size - 1];
            if w <= 0.0 {
                return error("a B-spline with a weight that is not positive");
            }
            poles.push(p[..size - 1].iter().map(|x| x / w).collect());
            weights.push(w);
        }
        Ok((poles, Some(weights)))
    }

    fn unknown_surface(&mut self, face: u32, why: &str) -> (usize, bool) {
        self.issues.push(format!("face {face}: {why}"));
        self.body.surfaces.push(Surface::Unknown(why.into()));
        (self.body.surfaces.len() - 1, false)
    }

    /// The surface and whether the file's normal is against its own.
    fn surface(&mut self, surface: u32) -> (usize, bool) {
        if let Some(&s) = self.surfaces.get(&surface) {
            return s;
        }
        let (geometry, reversed) = self.surface_geometry(surface, 0).unwrap_or_else(|e| {
            self.issues.push(format!("surface {surface}: {e}"));
            (Surface::Unknown(e.to_string()), false)
        });
        self.body.surfaces.push(lemon(geometry));
        let s = (self.body.surfaces.len() - 1, reversed);
        self.surfaces.insert(surface, s);
        s
    }

    fn surface_geometry(&self, surface: u32, depth: usize) -> Result<(Surface, bool)> {
        if depth > 8 {
            return error("surfaces refer to one another without end");
        }
        let file = self.file;
        let place = |field: &str| Ok::<P3, XtError>(scale(file.vector(surface, field)?, MM));
        let direction = |field: &str| Ok::<P3, XtError>(normalize(file.vector(surface, field)?));
        let length = |field: &str| Ok::<f64, XtError>(file.double(surface, field)? * MM);
        let reversed = file.character(surface, "sense")? == b'-';
        let kind = file.type_of(surface).unwrap_or(0);
        let geometry = match kind {
            node::PLANE => Surface::Plane {
                origin: place("pvec")?,
                normal: direction("normal")?,
                u_dir: direction("x_axis")?,
            },
            node::CYLINDER => Surface::Cone {
                origin: place("pvec")?,
                axis: direction("axis")?,
                ref_dir: direction("x_axis")?,
                radius: length("radius")?,
                half_angle: 0.0,
            },
            node::CONE => Surface::Cone {
                origin: place("pvec")?,
                axis: direction("axis")?,
                ref_dir: direction("x_axis")?,
                radius: length("radius")?,
                half_angle: file
                    .double(surface, "sin_half_angle")?
                    .atan2(file.double(surface, "cos_half_angle")?),
            },
            node::SPHERE => Surface::Sphere {
                center: place("centre")?,
                axis: direction("axis")?,
                ref_dir: direction("x_axis")?,
                radius: length("radius")?,
            },
            node::TORUS => {
                // (A negative major radius: `lemon`.)
                let (major, minor) = (length("major_radius")?, length("minor_radius")?);
                if minor <= major.abs() && major < 0.0 || minor <= 0.0 {
                    return error("a torus without points");
                }
                Surface::Torus {
                    center: place("centre")?,
                    axis: direction("axis")?,
                    ref_dir: direction("x_axis")?,
                    major,
                    minor,
                }
            }
            node::B_SURFACE => Surface::BSpline(self.nurbs_surface(surface)?),
            node::SWEPT_SURF => {
                let section = file
                    .pointer(surface, "section")?
                    .ok_or_else(|| XtError("a swept surface without section".into()))?;
                Surface::Extrusion {
                    curve: self.curve(section)?.curve,
                    dir: direction("sweep")?,
                }
            }
            node::SPUN_SURF => {
                let profile = file
                    .pointer(surface, "profile")?
                    .ok_or_else(|| XtError("a surface of revolution without profile".into()))?;
                // The file's normal is profile x turn, OCCT's turn x
                // profile.
                return Ok((
                    Surface::Revolution {
                        curve: self.curve(profile)?.curve,
                        origin: place("base")?,
                        axis: direction("axis")?,
                    },
                    !reversed,
                ));
            }
            node::OFFSET_SURF => {
                let basis = file
                    .pointer(surface, "surface")?
                    .ok_or_else(|| XtError("an offset surface of no surface".into()))?;
                let (basis, basis_reversed) = self.surface_geometry(basis, depth + 1)?;
                let distance = length("offset")?;
                return Ok((
                    Surface::Offset {
                        basis: Box::new(basis),
                        distance: if basis_reversed { -distance } else { distance },
                    },
                    reversed != basis_reversed,
                ));
            }
            node::BLENDED_EDGE => {
                return error("a rolling-ball blend is not supported");
            }
            other => return error(format!("a surface of type {other} is not supported")),
        };
        Ok((geometry, reversed))
    }

    fn nurbs_surface(&self, surface: u32) -> Result<BSplineSurface> {
        let file = self.file;
        let n = file
            .pointer(surface, "nurbs")?
            .ok_or_else(|| XtError("a B-spline surface without its data".into()))?;
        let (nu, nv) = (
            self.count(n, "n_u_vertices")?,
            self.count(n, "n_v_vertices")?,
        );
        let (points, weights) = self.poles(n, nu.saturating_mul(nv))?;
        let mut poles = Vec::with_capacity(points.len());
        for p in points {
            let [x, y, z] = p[..] else {
                return error("a surface without three coordinates");
            };
            poles.push(scale([x, y, z], MM));
        }
        let flag = |field: &str| Ok::<bool, XtError>(file.int(n, field)? != 0);
        let out = BSplineSurface {
            u_degree: degree(file.int(n, "u_degree")?)?,
            v_degree: degree(file.int(n, "v_degree")?)?,
            u_knots: self.knots(n, "u_knots", "n_u_knots")?,
            u_mults: self.mults(n, "u_knot_mult", "n_u_knots")?,
            v_knots: self.knots(n, "v_knots", "n_v_knots")?,
            v_mults: self.mults(n, "v_knot_mult", "n_v_knots")?,
            nu,
            nv,
            poles,
            weights,
            u_periodic: flag("u_periodic")?,
            v_periodic: flag("v_periodic")?,
            u_closed: flag("u_closed")?,
            v_closed: flag("v_closed")?,
        };
        if !out.is_valid() {
            return error("invalid B-spline surface");
        }
        Ok(out)
    }
}

/// The part of a torus between its crossings of the axis nearer to it (a
/// negative major radius), which OCCT has no torus for, as the surface of
/// revolution of its arc; other surfaces as they are.
fn lemon(surface: Surface) -> Surface {
    let Surface::Torus {
        center,
        axis,
        ref_dir,
        major,
        minor,
    } = surface
    else {
        return surface;
    };
    if major >= 0.0 {
        return surface;
    }
    // The arc from -a to a about `out` as two rational quadratics.
    let a = (-major / minor).acos();
    let middle = add(center, scale(ref_dir, major));
    let at = |t: f64, r: f64| {
        add(
            middle,
            add(scale(ref_dir, r * t.cos()), scale(axis, r * t.sin())),
        )
    };
    let w = (0.5 * a).cos();
    let curve = BSplineCurve {
        degree: 2,
        knots: vec![-a, 0.0, a],
        mults: vec![3, 2, 3],
        poles: vec![
            at(-a, minor),
            at(-0.5 * a, minor / w),
            at(0.0, minor),
            at(0.5 * a, minor / w),
            at(a, minor),
        ],
        weights: Some(vec![1.0, w, 1.0, w, 1.0]),
        periodic: false,
    };
    Surface::Revolution {
        curve: Curve::BSpline(curve),
        origin: center,
        axis,
    }
}

/// A closed curve through points, its points put in order from `t[0]` on when
/// the part `t` of it runs past its ends (which `eval` and the builder do
/// not know to meet).
fn across_seam(curve: Curve, t: [f64; 2]) -> Curve {
    let (params, points) = match &curve {
        Curve::Interpolated { params, points } => (params, points),
        _ => return curve,
    };
    let (Some(&from), Some(&to)) = (params.first(), params.last()) else {
        return curve;
    };
    let period = to - from;
    if period <= 0.0 || (t[0] >= from - 1e-9 && t[1] <= to + 1e-9) {
        return curve;
    }
    let at = |t: f64| curve.eval(from + (t - from).rem_euclid(period));
    let near = 1e-6 * period;
    let mut out = vec![(t[0], at(t[0]))];
    let first = ((t[0] - to) / period).floor() as i64;
    let last = ((t[1] - from) / period).ceil() as i64;
    for turn in first..=last {
        // (The last point is the first of the next turn.)
        for (p, q) in params.iter().zip(points).take(params.len() - 1) {
            let p = p + turn as f64 * period;
            if p > t[0] + near && p < t[1] - near {
                out.push((p, *q));
            }
        }
    }
    out.push((t[1], at(t[1])));
    let (params, points) = out.into_iter().unzip();
    Curve::Interpolated { params, points }
}

/// The first `n` values, all when there are fewer.
fn first<T>(values: &[T], n: usize) -> &[T] {
    values.get(..n).unwrap_or(values)
}

struct Nurbs {
    degree: usize,
    knots: Vec<f64>,
    mults: Vec<usize>,
    weights: Option<Vec<f64>>,
    periodic: bool,
}

fn degree(n: i64) -> Result<usize> {
    match usize::try_from(n) {
        Ok(n @ 1..=25) => Ok(n),
        _ => error(format!("a B-spline of degree {n}")),
    }
}
