// SPDX-License-Identifier: MIT
//! The faces and edges of a body as the `faces` and `edges` queries give
//! them, and vector helpers.

use serde_json::Value;

pub type Vec3 = [f64; 3];

pub fn sub(a: Vec3, b: Vec3) -> Vec3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
pub fn add(a: Vec3, b: Vec3) -> Vec3 {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}
pub fn mul(a: Vec3, k: f64) -> Vec3 {
    [a[0] * k, a[1] * k, a[2] * k]
}
pub fn dot(a: Vec3, b: Vec3) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
pub fn cross(a: Vec3, b: Vec3) -> Vec3 {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}
pub fn norm(a: Vec3) -> f64 {
    dot(a, a).sqrt()
}
pub fn unit(a: Vec3) -> Vec3 {
    let n = norm(a);
    if n > 0.0 { mul(a, 1.0 / n) } else { a }
}
/// Any unit vector at right angles to `d`, on a coordinate axis' side
/// where one is.
pub fn any_normal(d: Vec3) -> Vec3 {
    let candidates = [[0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0]];
    for c in candidates {
        if dot(c, d).abs() < 0.8 {
            return unit(sub(c, mul(d, dot(c, d))));
        }
    }
    [0.0, 1.0, 0.0]
}
/// `v` turned about the unit direction `d` by `angle`.
pub fn turn(v: Vec3, d: Vec3, angle: f64) -> Vec3 {
    let (s, c) = angle.sin_cos();
    add(
        add(mul(v, c), mul(cross(d, v), s)),
        mul(d, dot(d, v) * (1.0 - c)),
    )
}

/// A line in space with a direction.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Axis {
    pub origin: Vec3,
    pub dir: Vec3,
}

/// How far (mm) and how much (sine) two axes may differ and be one.
pub const LINEAR: f64 = 2e-3;
pub const ANGULAR: f64 = 2e-4;

impl Axis {
    pub fn new(origin: Vec3, dir: Vec3) -> Self {
        let dir = unit(dir);
        // The point nearest the model origin, so equal lines are equal.
        let origin = sub(origin, mul(dir, dot(origin, dir)));
        Self { origin, dir }
    }
    /// The position along the axis and the distance from it.
    pub fn sr(&self, p: Vec3) -> [f64; 2] {
        let v = sub(p, self.origin);
        let s = dot(v, self.dir);
        [s, norm(sub(v, mul(self.dir, s)))]
    }
    pub fn at(&self, s: f64) -> Vec3 {
        add(self.origin, mul(self.dir, s))
    }
    pub fn distance(&self, p: Vec3) -> f64 {
        self.sr(p)[1]
    }
    pub fn parallel(&self, d: Vec3) -> bool {
        norm(cross(self.dir, d)) < ANGULAR
    }
    pub fn square(&self, d: Vec3) -> bool {
        dot(self.dir, d).abs() < ANGULAR
    }
    pub fn same_line(&self, origin: Vec3, dir: Vec3) -> bool {
        self.parallel(dir) && self.distance(origin) < LINEAR
    }
    /// The angle of `p` about the axis from the direction `zero`.
    pub fn angle(&self, p: Vec3, zero: Vec3) -> f64 {
        let v = sub(p, self.origin);
        dot(v, cross(self.dir, zero)).atan2(dot(v, zero))
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Surface {
    Plane {
        origin: Vec3,
        normal: Vec3,
    },
    Cylinder {
        axis: Axis,
        radius: f64,
    },
    Cone {
        axis: Axis,
        at: Vec3,
        radius: f64,
        half_angle: f64,
    },
    Sphere {
        center: Vec3,
        radius: f64,
    },
    Torus {
        center: Vec3,
        axis: Axis,
        major: f64,
        minor: f64,
    },
    Other,
}

#[derive(Debug, Clone)]
pub struct Face {
    pub index: usize,
    pub name: String,
    pub surface: Surface,
    pub area: f64,
    pub min: Vec3,
    pub max: Vec3,
    /// The indices of its edges.
    pub edges: Vec<usize>,
}

#[derive(Debug, Clone)]
pub struct Edge {
    pub name: String,
    pub line: bool,
    /// Centre, radius and normal of a circle or an arc.
    pub circle: Option<(Vec3, f64, Vec3)>,
    pub start: Vec3,
    pub end: Vec3,
    pub min: Vec3,
    pub max: Vec3,
    pub length: f64,
    /// The indices of the faces it lies between (two the same: a seam).
    pub faces: Vec<usize>,
    /// A free curve, once it was asked for.
    pub free: Option<crate::curves::Free<Vec3>>,
}

impl Edge {
    pub fn full_circle(&self) -> bool {
        self.circle.is_some() && norm(sub(self.start, self.end)) < 1e-6 && self.length > 1e-6
    }
    pub fn seam(&self) -> bool {
        self.faces.len() == 2 && self.faces[0] == self.faces[1]
    }
    /// The point at the fraction `t` of a line, a circle or an arc; for
    /// another curve its start or end.
    pub fn point(&self, t: f64) -> Vec3 {
        if let Some((center, radius, normal)) = self.circle {
            return add(
                center,
                turn(sub(self.start, center), normal, self.length / radius * t),
            );
        }
        if self.line {
            return add(self.start, mul(sub(self.end, self.start), t));
        }
        if t < 0.5 { self.start } else { self.end }
    }
}

#[derive(Debug, Clone, Default)]
pub struct Shape {
    pub faces: Vec<Face>,
    pub edges: Vec<Edge>,
}

fn vec3(v: &Value) -> Option<Vec3> {
    let a = v.as_array()?;
    Some([
        a.first()?.as_f64()?,
        a.get(1)?.as_f64()?,
        a.get(2)?.as_f64()?,
    ])
}

impl Shape {
    /// From the answers of `faces` and `edges` with `"geometry": true`.
    pub fn read(faces: &Value, edges: &Value) -> Self {
        let list = |v: &Value, key: &str| -> Vec<Value> {
            v.as_array()
                .or_else(|| v[key].as_array())
                .cloned()
                .unwrap_or_default()
        };
        let mut shape = Shape::default();
        let mut by_name = std::collections::HashMap::new();
        for (index, f) in list(faces, "faces").iter().enumerate() {
            let names: Vec<String> = f["names"]
                .as_array()
                .map(|n| {
                    n.iter()
                        .filter_map(|s| s.as_str().map(str::to_owned))
                        .collect()
                })
                .unwrap_or_default();
            for n in &names {
                by_name.insert(n.clone(), index);
            }
            let axis = || {
                Some(Axis::new(
                    vec3(&f["origin"]).or(vec3(&f["center"]))?,
                    vec3(&f["axis"])?,
                ))
            };
            let surface = (|| {
                Some(match f["surface"].as_str()? {
                    "plane" => Surface::Plane {
                        origin: vec3(&f["origin"])?,
                        normal: vec3(&f["normal"])?,
                    },
                    "cylinder" => Surface::Cylinder {
                        axis: axis()?,
                        radius: f["radius"].as_f64()?,
                    },
                    "cone" => Surface::Cone {
                        axis: axis()?,
                        at: vec3(&f["origin"])?,
                        radius: f["radius"].as_f64()?,
                        half_angle: f["half_angle"].as_f64()?,
                    },
                    "sphere" => Surface::Sphere {
                        center: vec3(&f["center"])?,
                        radius: f["radius"].as_f64()?,
                    },
                    "torus" => Surface::Torus {
                        center: vec3(&f["center"])?,
                        axis: axis()?,
                        major: f["major_radius"].as_f64()?,
                        minor: f["minor_radius"].as_f64()?,
                    },
                    _ => return None,
                })
            })()
            .unwrap_or(Surface::Other);
            shape.faces.push(Face {
                index,
                name: names.first().cloned().unwrap_or_default(),
                surface,
                area: f["area"].as_f64().unwrap_or(0.0),
                min: vec3(&f["bbox"]["min"]).unwrap_or([0.0; 3]),
                max: vec3(&f["bbox"]["max"]).unwrap_or([0.0; 3]),
                edges: Vec::new(),
            });
        }
        for e in list(edges, "edges") {
            let Some(start) = vec3(&e["start"]) else {
                continue;
            };
            let name = e["name"].as_str().unwrap_or("").to_owned();
            let faces: Vec<usize> = edge_faces(&name)
                .iter()
                .filter_map(|n| by_name.get(n.as_str()).copied())
                .collect();
            let circle = (|| {
                (e["curve"].as_str()? == "circle").then_some(())?;
                Some((
                    vec3(&e["center"])?,
                    e["radius"].as_f64()?,
                    vec3(&e["normal"])?,
                ))
            })();
            let index = shape.edges.len();
            for &f in &faces {
                if shape.faces[f].edges.last() != Some(&index) {
                    shape.faces[f].edges.push(index);
                }
            }
            shape.edges.push(Edge {
                name,
                line: e["curve"].as_str() == Some("line"),
                circle,
                start,
                end: vec3(&e["end"]).unwrap_or(start),
                min: vec3(&e["bbox"]["min"]).unwrap_or(start),
                max: vec3(&e["bbox"]["max"]).unwrap_or(start),
                length: e["length"].as_f64().unwrap_or(0.0),
                faces,
                free: None,
            });
        }
        shape
    }
    pub fn bounds(&self) -> (Vec3, Vec3) {
        let mut lo = [f64::INFINITY; 3];
        let mut hi = [f64::NEG_INFINITY; 3];
        for f in &self.faces {
            for k in 0..3 {
                lo[k] = lo[k].min(f.min[k]);
                hi[k] = hi[k].max(f.max[k]);
            }
        }
        (lo, hi)
    }
}

/// The two face names in an edge's name `E{<face>|<face>}#k`.
pub fn edge_faces(name: &str) -> Vec<String> {
    let Some(rest) = name.strip_prefix("E{") else {
        return Vec::new();
    };
    let mut depth = 0;
    let mut parts = vec![String::new()];
    for c in rest.chars() {
        match c {
            '{' | '(' | '[' => depth += 1,
            '}' if depth == 0 => return parts,
            '}' | ')' | ']' => depth -= 1,
            '|' if depth == 0 => {
                parts.push(String::new());
                continue;
            }
            _ => {}
        }
        parts.last_mut().unwrap().push(c);
    }
    Vec::new()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_edge_name_gives_its_two_faces() {
        assert_eq!(
            edge_faces("E{F2:side(c1[c4,c2])|F6:cut(E{F2:a|F2:b})}#1"),
            ["F2:side(c1[c4,c2])", "F6:cut(E{F2:a|F2:b})"]
        );
        assert!(edge_faces("F2:end").is_empty());
    }

    #[test]
    fn an_axis_measures_position_and_radius() {
        let a = Axis::new([5.0, 1.0, 0.0], [2.0, 0.0, 0.0]);
        assert_eq!(a.origin, [0.0, 1.0, 0.0]);
        assert_eq!(a.sr([3.0, 1.0, 4.0]), [3.0, 4.0]);
        assert!(a.same_line([9.0, 1.0, 0.0], [-1.0, 0.0, 0.0]));
    }
}
