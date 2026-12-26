// SPDX-License-Identifier: MIT
//! Imported bodies (STEP) to parametric features: turned bodies with their
//! rows of holes, vanes and openings, as combustor parts have them. How it
//! works and what it does not know: README.md.

mod arrangement;
mod build;
mod convert;
mod curves;
mod geom;
mod lab;
mod plan;
mod surfaces;
mod tools;
mod turned;

pub use convert::{
    BodyReport, Dressup, Fallback, Feature, Options, Planned, Report, convert, convert_planned,
    plan_ahead,
};
pub use convert::{fillet_seconds, set_fillet_seconds};
pub use lab::{CANCELLED, Cad, Event, Phase, Progress};

/// A diagnostic: what the plane through `origin` with the axes `x` and `y`
/// cuts of a body (`Lab::section`), as counts of its curves and the areas
/// they enclose. `body`: a uid; the first solid when empty.
pub fn section(
    cad: &mut dyn Cad,
    body: &str,
    origin: [f64; 3],
    x: [f64; 3],
    y: [f64; 3],
) -> Result<serde_json::Value, String> {
    use arrangement::Curve;
    let mut lab = lab::Lab::new(cad);
    let body = if body.is_empty() {
        let solid = lab.bodies()?.into_iter().find(|b| b.solid);
        solid.ok_or("the design has no solid body")?.uid
    } else {
        body.to_owned()
    };
    let plane = plan::Plane { origin, x, y };
    let s = lab.section(&body, &plane)?;
    let whole = |c: &&arrangement::Segment| arrangement::dist(c.a, c.b) < arrangement::MERGE;
    let arcs = || s.curves.iter().filter(|c| c.curve != Curve::Line);
    Ok(serde_json::json!({
        "body": body,
        "lines": s.curves.iter().filter(|c| c.curve == Curve::Line).count(),
        "arcs": arcs().filter(|c| !whole(c)).count(),
        "circles": arcs().filter(whole).count(),
        "ellipses": s.free.iter().filter(|f| matches!(f.shape, curves::Shape::Ellipse { .. })).count(),
        "splines": s.free.iter().filter(|f| matches!(f.shape, curves::Shape::Spline { .. })).count(),
        "regions": s.regions.iter().map(|r| serde_json::json!({
            "area": r.area, "center": r.center, "loops": r.loops})).collect::<Vec<_>>(),
    }))
}
