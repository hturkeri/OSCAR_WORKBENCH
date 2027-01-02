// SPDX-License-Identifier: MIT
//! Highlight Lines, Section Curvature and Surface Deviation: their part of
//! the `surface_analysis` query (`surface_quality.rs`), worked out by
//! `mitcad_model::surface_inspection_values` on what the kernel measures
//! (`Kernel::highlight_lines`, `Kernel::section_curvature`,
//! `Kernel::surface_deviation`), and the `surface_deviation` query, which
//! takes a deviation's settings field by field. See `mihad-additions.md`,
//! "Highlight lines, section curvature and surface deviation".
//!
//! The bodies are where Print Analysis places them. The lights and the
//! planes are laid over the boxes of the bodies asked about, together; the
//! kernel works in each body's own coordinates.

use serde::Deserialize;
use serde_json::{Value, json};

use super::ApiError;
use super::print::{PrintBody, PrintLocal};
use super::surface_quality::{Bodies, body_answer, flat3, surface_result};
use mitcad_model::exchange::MeshTolerance;
use mitcad_model::features::geom_ref::GeomRef;
use mitcad_model::ids::BodyUid;
use mitcad_model::kernel::{ContinuityClass, Kernel};
use mitcad_model::surface_analysis::{automatic_limit, placed};
use mitcad_model::surface_inspection::{CutCurve, DeviationExtreme, DeviationSpec, LightRow};
use mitcad_model::surface_inspection_values::{
    cut_teeth, deviation_bands, light_axes, light_bands, placed_row, reach, undone,
};
use mitcad_model::topo::FaceName;
use mitcad_model::{
    AnalysisDef, DEFAULT_SURFACE_TOLERANCE, Document, HighlightAnalysis, SectionCurvatureAnalysis,
    SurfaceDeviationAnalysis, Transform,
};

type P3 = [f64; 3];

/// The most points a deviation measures on one body.
const MAX_POINTS: u32 = 200_000;

/// `surface_deviation`: the fields of a Surface Deviation's definition and
/// whether the geometry is wanted.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct DeviationQuery {
    #[serde(default)]
    bodies: Vec<BodyUid>,
    #[serde(default)]
    faces: Vec<GeomRef>,
    against: BodyUid,
    #[serde(default)]
    against_faces: Vec<GeomRef>,
    #[serde(default)]
    tolerance: Option<f64>,
    #[serde(default)]
    bands: Vec<f64>,
    #[serde(default)]
    limit: Option<f64>,
    #[serde(default)]
    spacing: Option<f64>,
    #[serde(default)]
    accuracy: Option<f64>,
    /// The points, triangles and values too.
    #[serde(default)]
    geometry: bool,
}

/// The `surface_deviation` query: as `surface_analysis` answers the same
/// settings kept.
pub(super) fn query<K: Kernel>(
    doc: &Document<K>,
    query: DeviationQuery,
) -> Result<Value, ApiError> {
    if query.bodies.is_empty() && query.faces.is_empty() {
        return Err(ApiError(
            "the surface deviation needs a body or a face".to_owned(),
        ));
    }
    let def = AnalysisDef::SurfaceDeviation(SurfaceDeviationAnalysis {
        bodies: query.bodies,
        faces: query.faces,
        against: query.against,
        against_faces: query.against_faces,
        tolerance: query.tolerance.unwrap_or(DEFAULT_SURFACE_TOLERANCE),
        bands: query.bands,
        limit: query.limit,
        spacing: query.spacing,
        accuracy: query.accuracy,
    });
    let (bodies, faces) = def.surface_inputs().expect("a surface analysis");
    let bodies = doc
        .surface_targets(bodies, faces)
        .and_then(|targets| super::surface_quality::surface_bodies(doc, &targets));
    let bodies = match bodies {
        Ok(bodies) => bodies,
        Err(error) => return Ok(json!({"error": error})),
    };
    let tolerance = super::print::print_tolerance(None)?;
    answer(doc, &def, &bodies, &tolerance, query.geometry)
}

/// Highlight Lines', Section Curvature's or Surface Deviation's part of the
/// `surface_analysis` query.
pub(super) fn answer<K: Kernel>(
    doc: &Document<K>,
    def: &AnalysisDef,
    bodies: &Bodies<'_, K::Shape>,
    tolerance: &MeshTolerance,
    geometry: bool,
) -> Result<Value, ApiError> {
    let direction = match doc.inspection_direction(def) {
        Some(Ok(direction)) => direction,
        Some(Err(error)) => return Ok(json!({"error": error})),
        None => [0.0, 0.0, 1.0],
    };
    let answer = match def {
        AnalysisDef::Highlight(a) => {
            a.check_settings().map_err(ApiError)?;
            highlight(doc, a, direction, bodies, tolerance, geometry)
        }
        AnalysisDef::SectionCurvature(a) => {
            a.check_settings().map_err(ApiError)?;
            sections(doc, a, direction, bodies, tolerance, geometry)
        }
        AnalysisDef::SurfaceDeviation(a) => {
            a.check_settings().map_err(ApiError)?;
            deviation(doc, a, bodies, tolerance, geometry)
        }
        _ => return Err(ApiError("not a surface analysis".to_owned())),
    };
    match answer {
        Ok(answer) => Ok(answer),
        Err(Stop::Refused(error)) => Ok(json!({"error": error})),
        Err(Stop::Failed(error)) => Err(error),
    }
}

/// Why an analysis has no answer: in words for the analysis, or the query
/// failed (a cancelled job).
enum Stop {
    Refused(String),
    Failed(ApiError),
}

impl From<ApiError> for Stop {
    fn from(error: ApiError) -> Self {
        Self::Failed(error)
    }
}

/// A number without a minus on a zero.
fn plain(value: f64) -> f64 {
    value + 0.0
}

/// The corners of the bodies' boxes where the bodies are placed.
fn corners<K: Kernel>(doc: &Document<K>, bodies: &Bodies<'_, K::Shape>) -> Result<Vec<P3>, Stop> {
    let mut out = Vec::with_capacity(8 * bodies.len());
    for (body, _) in bodies {
        let bounds = doc
            .kernel()
            .bounding_box(body.shape)
            .map_err(|e| Stop::Refused(format!("{}: {e}", body.name)))?;
        let Some(bounds) = bounds else { continue };
        out.extend((0..8).map(|i| {
            body.placement.apply_point(std::array::from_fn(|axis| {
                if (i >> axis) & 1 == 1 {
                    bounds.max[axis]
                } else {
                    bounds.min[axis]
                }
            }))
        }));
    }
    if out.is_empty() {
        return Err(Stop::Refused("the bodies have no size".to_owned()));
    }
    Ok(out)
}

/// The middle and the diagonal of the corners' box.
fn middle(corners: &[P3]) -> (P3, f64) {
    let sides: [(f64, f64); 3] = std::array::from_fn(|axis| {
        let mut direction = [0.0; 3];
        direction[axis] = 1.0;
        reach(corners, direction).unwrap_or_default()
    });
    (
        sides.map(|(a, b)| 0.5 * (a + b)),
        mitcad_vec3::norm(sides.map(|(a, b)| b - a)),
    )
}

fn placed_points(points: &[P3], placement: &Transform) -> Vec<P3> {
    points.iter().map(|p| placement.apply_point(*p)).collect()
}

fn placed_vectors(vectors: &[P3], placement: &Transform) -> Vec<P3> {
    vectors.iter().map(|v| placement.apply_vector(*v)).collect()
}

fn sum(results: &[Value], key: &str) -> f64 {
    results.iter().filter_map(|r| r[key].as_f64()).sum()
}

fn total(results: &[Value], key: &str) -> u64 {
    results.iter().filter_map(|r| r[key].as_u64()).sum()
}

fn highlight<K: Kernel>(
    doc: &Document<K>,
    a: &HighlightAnalysis,
    direction: P3,
    bodies: &Bodies<'_, K::Shape>,
    tolerance: &MeshTolerance,
    geometry: bool,
) -> Result<Value, Stop> {
    let corners = corners(doc, bodies)?;
    let (center, diagonal) = middle(&corners);
    let (along, across) = light_axes(direction, a.angle);
    let (low, high) = reach(&corners, across).unwrap_or_default();
    let spacing = a.spacing.unwrap_or_else(|| {
        let extent = if high > low { high - low } else { diagonal };
        extent / f64::from(a.count)
    });
    let away = a.distance.unwrap_or(diagonal);
    let width = a.width.unwrap_or(0.5 * spacing);
    if width >= spacing {
        return Err(Stop::Failed(ApiError(format!(
            "the band width must be less than the spacing, which is {} here",
            (spacing * 1e6).round() / 1e6
        ))));
    }
    let row = LightRow {
        center: mitcad_vec3::add_scaled(center, direction, away),
        along,
        across,
        count: a.count,
        spacing,
    };
    let settings = json!({
        "center": row.center, "along": along, "across": across,
        "count": a.count, "spacing": spacing, "width": width,
    });
    let mut results = Vec::with_capacity(bodies.len());
    for (body, faces) in bodies {
        let value = surface_result(
            doc,
            "highlight-lines-v1",
            body,
            faces,
            tolerance,
            &settings,
            || {
                let found = doc
                    .kernel()
                    .highlight_lines(
                        body.shape,
                        faces,
                        &placed_row(&row, &undone(&body.placement)),
                        tolerance.deviation,
                    )
                    .map_err(|e| format!("{}: {e}", body.name))?;
                let samples = placed(&found.samples, &body.placement);
                let bands = light_bands(&samples, &row, width);
                let curves: Vec<Value> = found
                    .curves
                    .iter()
                    .map(|curve| {
                        json!({
                            "line": curve.line,
                            "face": curve.face,
                            "closed": curve.closed,
                            "points": flat3(&placed_points(&curve.points, &body.placement)),
                            "normals": flat3(&placed_vectors(&curve.normals, &body.placement)),
                        })
                    })
                    .collect();
                Ok(json!({
                    "triangles": {"dark": bands.dark, "light": bands.light},
                    "dark_triangles": bands.dark.len(),
                    "light_triangles": bands.light.len(),
                    "dark_area": bands.dark_area,
                    "light_area": bands.light_area,
                    "faces": samples.face_triangles.len(),
                    "count": curves.len(),
                    "curves": curves,
                }))
            },
        )?
        .map_err(Stop::Refused)?;
        results.push(body_answer(
            &value,
            body,
            geometry,
            &["triangles", "curves"],
        ));
    }
    Ok(json!({
        "type": "highlight",
        "direction": direction,
        "along": along.map(plain),
        "across": across.map(plain),
        "center": row.center.map(plain),
        "lines": a.count,
        "spacing": spacing,
        "distance": away,
        "width": width,
        "dark_area": sum(&results, "dark_area"),
        "light_area": sum(&results, "light_area"),
        "dark_triangles": total(&results, "dark_triangles"),
        "light_triangles": total(&results, "light_triangles"),
        "curves": total(&results, "count"),
        "bodies": results,
    }))
}

fn joint_class(class: ContinuityClass) -> &'static str {
    match class {
        ContinuityClass::G2 => "g2",
        ContinuityClass::G1 => "g1",
        _ => "g0",
    }
}

/// A cut curve where its body is placed, its comb's teeth unscaled.
fn cut_json(curve: &CutCurve, placement: &Transform, teeth: usize) -> Value {
    let curve = CutCurve {
        points: placed_points(&curve.points, placement),
        normals: placed_vectors(&curve.normals, placement),
        ..curve.clone()
    };
    let comb = cut_teeth(&curve, teeth);
    let curvatures: Vec<Option<f64>> = curve
        .curvatures
        .iter()
        .map(|k| k.is_finite().then(|| plain(*k)))
        .collect();
    let joints: Vec<Value> = curve
        .joints
        .iter()
        .map(|joint| {
            json!({
                "at": placement.apply_point(joint.at),
                "angle": joint.angle.to_degrees(),
                "curvature_difference": joint.curvature,
                "curvature_share": joint.share,
                "continuity": joint_class(joint.reached),
            })
        })
        .collect();
    let mut value = json!({
        "plane": curve.plane,
        "closed": curve.closed,
        "length": curve.length,
        "points": flat3(&curve.points),
        "normals": flat3(&curve.normals),
        "curvatures": curvatures,
        "teeth": {
            "points": comb.iter().flat_map(|t| t.at).collect::<Vec<_>>(),
            "normals": comb.iter().flat_map(|t| t.normal).collect::<Vec<_>>(),
            "curvatures": comb.iter().map(|t| t.curvature).collect::<Vec<_>>(),
        },
        "inflection_count": curve.inflections.len(),
        "inflections": placed_points(&curve.inflections, placement),
        "joints": joints,
    });
    if let Some((largest, at)) = curve.largest {
        value["largest"] = json!(plain(largest));
        value["largest_at"] = json!(placement.apply_point(at));
        if largest != 0.0 {
            value["smallest_radius"] = json!(1.0 / largest.abs());
        }
    }
    value
}

/// The least smooth joint of the curves; None without joints.
fn least_smooth(curves: &[Value]) -> Option<&'static str> {
    ["g0", "g1", "g2"].into_iter().find(|class| {
        curves.iter().any(|curve| {
            curve["joints"]
                .as_array()
                .is_some_and(|joints| joints.iter().any(|j| j["continuity"] == *class))
        })
    })
}

fn sections<K: Kernel>(
    doc: &Document<K>,
    a: &SectionCurvatureAnalysis,
    direction: P3,
    bodies: &Bodies<'_, K::Shape>,
    tolerance: &MeshTolerance,
    geometry: bool,
) -> Result<Value, Stop> {
    let corners = corners(doc, bodies)?;
    let (center, diagonal) = middle(&corners);
    let (low, high) = reach(&corners, direction).unwrap_or_default();
    let count = f64::from(a.count);
    let spacing = a.spacing.unwrap_or((high - low) / count);
    let start = a
        .start
        .unwrap_or(0.5 * (low + high) - 0.5 * (count - 1.0) * spacing);
    let places: Vec<f64> = (0..a.count)
        .map(|i| plain(start + f64::from(i) * spacing))
        .collect();
    let middle_at = mitcad_vec3::dot(center, direction);
    let origins: Vec<P3> = places
        .iter()
        .map(|at| mitcad_vec3::add_scaled(center, direction, at - middle_at))
        .collect();
    let settings = json!({"direction": direction, "origins": origins, "teeth": a.teeth});
    let mut results = Vec::with_capacity(bodies.len());
    let mut largest: Option<(f64, Value)> = None;
    for (body, faces) in bodies {
        let value = surface_result(
            doc,
            "section-curvature-v1",
            body,
            faces,
            tolerance,
            &settings,
            || {
                let back = undone(&body.placement);
                let planes: Vec<(P3, P3)> = origins
                    .iter()
                    .map(|o| (back.apply_point(*o), back.apply_vector(direction)))
                    .collect();
                let found = doc
                    .kernel()
                    .section_curvature(body.shape, faces, &planes, tolerance.deviation)
                    .map_err(|e| format!("{}: {e}", body.name))?;
                let curves: Vec<Value> = found
                    .iter()
                    .map(|curve| cut_json(curve, &body.placement, a.teeth))
                    .collect();
                let mut value = json!({
                    "count": curves.len(),
                    "inflections": total(&curves, "inflection_count"),
                    "length": sum(&curves, "length"),
                    "least_smooth": least_smooth(&curves),
                });
                let most = curves
                    .iter()
                    .filter_map(|c| Some((c["largest"].as_f64()?, c)))
                    .reduce(|x, y| if y.0.abs() > x.0.abs() { y } else { x });
                if let Some((k, curve)) = most {
                    value["largest"] = json!(k);
                    value["largest_at"] = curve["largest_at"].clone();
                }
                value["curves"] = json!(curves);
                Ok(value)
            },
        )?
        .map_err(Stop::Refused)?;
        if let Some(k) = value["largest"].as_f64()
            && largest.as_ref().is_none_or(|(m, _)| k.abs() > m.abs())
        {
            largest = Some((k, value["largest_at"].clone()));
        }
        let mut result = body_answer(&value, body, true, &[]);
        if !geometry {
            // The numbers of each curve stay.
            for curve in result["curves"].as_array_mut().into_iter().flatten() {
                if let Some(fields) = curve.as_object_mut() {
                    for key in ["points", "normals", "curvatures", "teeth"] {
                        fields.remove(key);
                    }
                }
            }
        }
        results.push(result);
    }
    // mm per 1/mm: the longest tooth is `size` quarters of the diagonal.
    let scale = largest
        .as_ref()
        .map(|(k, _)| k.abs())
        .filter(|k| *k > 0.0)
        .map_or(0.0, |k| 0.25 * diagonal * a.size / k);
    let mut answer = json!({
        "type": "section_curvature",
        "direction": direction,
        "places": places,
        "origins": origins,
        "spacing": spacing,
        "scale": scale,
        "curves": total(&results, "count"),
        "inflections": total(&results, "inflections"),
        "length": sum(&results, "length"),
        "bodies": results,
    });
    if let Some((k, at)) = largest {
        answer["largest"] = json!(k);
        answer["largest_at"] = at;
        if k != 0.0 {
            answer["smallest_radius"] = json!(1.0 / k.abs());
        }
    }
    Ok(answer)
}

fn extreme_json(extreme: &DeviationExtreme, placement: &Transform) -> Value {
    let mut value = json!({
        "value": plain(extreme.value),
        "at": placement.apply_point(extreme.at),
        "nearest": placement.apply_point(extreme.nearest),
    });
    if !extreme.face.is_empty() {
        value["face"] = json!(extreme.face);
    }
    value
}

/// The extreme of the bodies' that `better` prefers, with its body.
fn overall(results: &[Value], key: &str, better: impl Fn(f64, f64) -> bool) -> Option<Value> {
    results
        .iter()
        .filter_map(|r| {
            let mut extreme = r.get(key)?.clone();
            extreme["body"] = r["body"].clone();
            Some((extreme["value"].as_f64()?, extreme))
        })
        .reduce(|x, y| if better(y.0, x.0) { y } else { x })
        .map(|(_, extreme)| extreme)
}

/// The bands with their share of the area measured.
fn shared(bands: &[Value]) -> Vec<Value> {
    let all = sum(bands, "area");
    bands
        .iter()
        .map(|band| {
            let mut band = band.clone();
            let area = band["area"].as_f64().unwrap_or_default();
            band["share"] = json!(if all > 0.0 { area / all } else { 0.0 });
            band
        })
        .collect()
}

/// The share of the area in the bands within the tolerance.
fn within(bands: &[Value], tolerance: f64) -> f64 {
    bands
        .iter()
        .filter(|b| {
            b["from"].as_f64().is_some_and(|v| v >= -tolerance)
                && b["to"].as_f64().is_some_and(|v| v <= tolerance)
        })
        .filter_map(|b| b["share"].as_f64())
        .sum::<f64>()
        + 0.0
}

fn deviation<K: Kernel>(
    doc: &Document<K>,
    a: &SurfaceDeviationAnalysis,
    bodies: &Bodies<'_, K::Shape>,
    tolerance: &MeshTolerance,
    geometry: bool,
) -> Result<Value, Stop> {
    doc.surface_deviation_check(a).map_err(Stop::Refused)?;
    let reference = doc.print_bodies(&[a.against]).map_err(Stop::Refused)?;
    let reference: &PrintBody<'_, K::Shape> = reference
        .first()
        .ok_or_else(|| Stop::Refused("the body measured against is gone".to_owned()))?;
    let mut reference_faces: Vec<FaceName> = Vec::new();
    for face in &a.against_faces {
        if let GeomRef::Face { face, .. } = face
            && !reference_faces.contains(face)
        {
            reference_faces.push(face.clone());
        }
    }
    // Said of the body it is about, not of the one measured.
    for face in &reference_faces {
        if matches!(doc.kernel().count_faces(reference.shape, face), Ok(0)) {
            return Err(Stop::Refused(format!(
                "{}: a face measured against is not on the body",
                reference.name
            )));
        }
    }
    let accuracy = a.accuracy_used();
    let thresholds = a.thresholds();
    let settings = json!({
        "against": a.against,
        "against_version": reference.version.to_string(),
        "against_placement": reference.placement,
        "against_faces": reference_faces.iter().map(ToString::to_string).collect::<Vec<_>>(),
        "spacing": a.spacing,
        "accuracy": accuracy,
        "thresholds": thresholds,
        // Which of the thresholds it is: the same ones may be another
        // tolerance with other bands.
        "tolerance": a.tolerance,
    });
    let mut results = Vec::with_capacity(bodies.len());
    for (body, faces) in bodies {
        let value = surface_result(
            doc,
            "surface-deviation-v1",
            body,
            faces,
            tolerance,
            &settings,
            || {
                let spec = DeviationSpec {
                    reference_faces: &reference_faces,
                    placement: undone(&body.placement).after(&reference.placement),
                    spacing: a.spacing,
                    accuracy,
                    max_points: MAX_POINTS,
                };
                let found = doc
                    .kernel()
                    .surface_deviation(body.shape, faces, reference.shape, &spec)
                    .map_err(|e| {
                        let error = e.to_string();
                        let about = if error.contains("measured against") {
                            &reference.name
                        } else {
                            &body.name
                        };
                        format!("{about}: {error}")
                    })?;
                let bands: Vec<Value> = deviation_bands(&found, &thresholds)
                    .iter()
                    .map(|b| json!({"from": b.from, "to": b.to, "area": b.area}))
                    .collect();
                let bands = shared(&bands);
                let mut value = json!({
                    "mesh": {
                        "positions": flat3(&placed_points(&found.points, &body.placement)),
                        "indices": found.triangles.iter().flatten().collect::<Vec<_>>(),
                        "values": found.values.iter().map(|v| v.map(plain)).collect::<Vec<_>>(),
                    },
                    "points": found.points.len(),
                    "triangles": found.triangles.len(),
                    "faces": found.face_triangles.len(),
                    "area": found.area,
                    "past_area": found.past_area,
                    "bands": bands,
                    "within": within(&bands, a.tolerance),
                    "spacing": found.spacing,
                    "resolved": found.resolved,
                    "complete": found.complete,
                });
                if found.area > 0.0 {
                    value["mean"] = json!(plain(found.mean));
                    value["mean_magnitude"] = json!(found.mean_magnitude);
                    value["rms"] = json!(found.rms);
                }
                for (key, extreme) in [("largest", &found.largest), ("smallest", &found.smallest)] {
                    if let Some(extreme) = extreme {
                        value[key] = extreme_json(extreme, &body.placement);
                    }
                }
                Ok(value)
            },
        )?
        .map_err(Stop::Refused)?;
        results.push(body_answer(&value, body, geometry, &["mesh"]));
    }
    let area = sum(&results, "area");
    let mut bands: Vec<Value> = Vec::new();
    for result in &results {
        for (i, band) in result["bands"].as_array().into_iter().flatten().enumerate() {
            match bands.get_mut(i) {
                Some(all) => {
                    all["area"] = json!(
                        all["area"].as_f64().unwrap_or_default()
                            + band["area"].as_f64().unwrap_or_default()
                    );
                }
                None => bands.push(band.clone()),
            }
        }
    }
    let bands = shared(&bands);
    let mut answer = json!({
        "type": "surface_deviation",
        "against": a.against,
        "against_name": reference.name,
        "tolerance": a.tolerance,
        "accuracy": accuracy,
        "area": area,
        "past_area": sum(&results, "past_area"),
        "bands": bands,
        "within": within(&bands, a.tolerance),
        "points": total(&results, "points"),
        "triangles": total(&results, "triangles"),
        "complete": results.iter().all(|r| r["complete"] == true),
    });
    if area > 0.0 {
        // The mean and the mean square over the bodies' areas together.
        let weighed = |of: &dyn Fn(&Value) -> f64| {
            results
                .iter()
                .map(|r| r["area"].as_f64().unwrap_or_default() * of(r))
                .sum::<f64>()
                / area
        };
        let number = |r: &Value, key: &str| r[key].as_f64().unwrap_or_default();
        answer["mean"] = json!(plain(weighed(&|r| number(r, "mean"))));
        answer["mean_magnitude"] = json!(weighed(&|r| number(r, "mean_magnitude")));
        answer["rms"] = json!(weighed(&|r| number(r, "rms").powi(2)).sqrt());
    }
    if let Some(largest) = overall(&results, "largest", |a, b| a > b) {
        answer["largest"] = largest;
    }
    if let Some(smallest) = overall(&results, "smallest", |a, b| a < b) {
        answer["smallest"] = smallest;
    }
    answer["limit"] = json!(a.limit.unwrap_or_else(|| automatic_limit(
        answer["smallest"]["value"].as_f64(),
        answer["largest"]["value"].as_f64(),
    )));
    answer["automatic"] = json!(a.limit.is_none());
    answer["bodies"] = json!(results);
    Ok(answer)
}
