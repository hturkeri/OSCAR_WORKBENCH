// SPDX-License-Identifier: MIT
//! Roundings taken off the body before it is read: the walls then meet in
//! the edges of the features that made them.

use serde_json::json;

use crate::geom::{Axis, LINEAR, Shape, Vec3};
use crate::lab::Lab;
use crate::turned;

/// A rounding taken off: the face of the body, its radius (less than 0: a
/// guess from its width), and the corners of its box.
pub type Rounding = (String, f64, Vec3, Vec3);

/// Faces that share an edge, in groups.
pub fn connected(shape: &Shape, faces: &[(usize, f64)]) -> Vec<Vec<(usize, f64)>> {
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

/// Takes the roundings that are not turned about the axis off the body,
/// all at once, else those that hang together; reads the shape again when
/// some went.
pub fn take_off(
    lab: &mut Lab,
    body: &str,
    shape: &mut Shape,
    axis: &Axis,
) -> Result<Vec<Rounding>, String> {
    let axis = *axis;
    let mut roundings = Vec::new();
    let found = turned::roundings(shape, &axis);
    if !found.is_empty() {
        // A radius the surface does not tell: that of the roundings it
        // hangs together with, else one from its width, as a guess (less
        // than 0).
        let mut found = found;
        for group in connected(shape, &found) {
            let known = group.iter().map(|x| x.1).find(|r| *r > LINEAR);
            for x in found
                .iter_mut()
                .filter(|x| x.1 < LINEAR && group.iter().any(|g| g.0 == x.0))
            {
                x.1 = known.unwrap_or_else(|| -0.64 * turned::width(shape, &shape.faces[x.0]));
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
                clusters = connected(shape, &found);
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
            *shape = lab.shape(body)?;
        }
    }
    Ok(roundings)
}
