// SPDX-License-Identifier: MIT
//! Three more surface quality analyses kept in the document beside Zebra
//! (`surface_analyses.rs`), listed and saved the same way: Highlight Lines
//! (the reflection of a row of parallel light lines, a point being lit
//! where its normal line passes a light line), Section Curvature (the
//! curves parallel planes cut, with their curvature combs) and Surface
//! Deviation (the signed distance to another body's faces). The values are
//! worked out by the `surface_analysis` query
//! (`crate::surface_inspection_values`); here are the definitions, their
//! checks and what they refer to at the timeline marker.

use serde::{Deserialize, Serialize};

use super::Document;
use super::surface_analyses::check_targets;
use crate::curvature_comb::{DEFAULT_TEETH, MAX_TEETH, MIN_TEETH};
use crate::datum::Vec3;
use crate::features::OccurrencePath;
use crate::features::geom_ref::GeomRef;
use crate::ids::BodyUid;
use crate::kernel::Kernel;

/// The light lines when no count is given, and the most.
pub const DEFAULT_LIGHTS: u32 = 12;
pub const MAX_LIGHTS: u32 = 100;
/// The cutting planes when no count is given, and the most.
pub const DEFAULT_CURVATURE_SECTIONS: u32 = 5;
pub const MAX_CURVATURE_SECTIONS: u32 = 100;
/// The tolerance of a Surface Deviation when none is given (mm).
pub const DEFAULT_SURFACE_TOLERANCE: f64 = 0.1;
/// The most further bands a Surface Deviation takes.
pub const MAX_DEVIATION_BANDS: usize = 10;
/// Without an accuracy, a deviation is resolved to its tolerance over
/// this.
pub const DEVIATION_ACCURACY_SHARE: f64 = 20.0;

fn default_lights() -> u32 {
    DEFAULT_LIGHTS
}

fn default_sections() -> u32 {
    DEFAULT_CURVATURE_SECTIONS
}

fn default_teeth() -> usize {
    DEFAULT_TEETH
}

fn is_default_teeth(teeth: &usize) -> bool {
    *teeth == DEFAULT_TEETH
}

fn default_size() -> f64 {
    1.0
}

#[allow(clippy::trivially_copy_pass_by_ref)]
fn is_one(size: &f64) -> bool {
    *size == 1.0
}

#[allow(clippy::trivially_copy_pass_by_ref)]
fn is_zero(value: &f64) -> bool {
    *value == 0.0
}

fn default_tolerance() -> f64 {
    DEFAULT_SURFACE_TOLERANCE
}

/// Highlight Lines: a row of parallel straight light lines over the faces;
/// a point is in the band of a light where the line along its normal
/// passes that light at less than half the band's width.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HighlightAnalysis {
    /// Bodies analysed whole.
    #[serde(default)]
    pub bodies: Vec<BodyUid>,
    /// Faces of other bodies.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub faces: Vec<GeomRef>,
    /// From the bodies to the lights, as a Zebra's direction; none: the
    /// design's +Z.
    #[serde(default)]
    pub direction: Option<GeomRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub occurrence: Option<OccurrencePath>,
    /// The light lines turned about the direction (degrees).
    #[serde(default, skip_serializing_if = "is_zero")]
    pub angle: f64,
    /// How many light lines, 1 to [`MAX_LIGHTS`].
    #[serde(default = "default_lights")]
    pub count: u32,
    /// Between two light lines (mm); none: they cover the bodies' extent.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub spacing: Option<f64>,
    /// The lights' distance along the direction from the middle of the
    /// bodies' box (mm); none: the box's diagonal.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub distance: Option<f64>,
    /// The width of a light's band (mm), less than the spacing; none: half
    /// the spacing.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub width: Option<f64>,
}

/// Section Curvature: the faces cut by parallel planes, each curve with a
/// curvature comb, its largest curvature and its inflections.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SectionCurvatureAnalysis {
    #[serde(default)]
    pub bodies: Vec<BodyUid>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub faces: Vec<GeomRef>,
    /// The planes' normal, as a Zebra's direction; none: the design's +Z.
    #[serde(default)]
    pub direction: Option<GeomRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub occurrence: Option<OccurrencePath>,
    /// How many planes, 1 to [`MAX_CURVATURE_SECTIONS`].
    #[serde(default = "default_sections")]
    pub count: u32,
    /// Between two planes (mm); none: evenly over the bodies' extent.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub spacing: Option<f64>,
    /// The first plane's place along the direction from the design's
    /// origin (mm); none: the planes are centred on the bodies.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub start: Option<f64>,
    /// The comb's teeth on each curve, as a Curvature Comb's.
    #[serde(default = "default_teeth", skip_serializing_if = "is_default_teeth")]
    pub teeth: usize,
    /// The longest tooth, times a quarter of the bodies' size.
    #[serde(default = "default_size", skip_serializing_if = "is_one")]
    pub size: f64,
}

/// Surface Deviation: the signed distance from the faces to the nearest
/// point of another body's faces, positive outside its material.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SurfaceDeviationAnalysis {
    #[serde(default)]
    pub bodies: Vec<BodyUid>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub faces: Vec<GeomRef>,
    /// The body they are measured to.
    pub against: BodyUid,
    /// Only to these faces of it; none: to all.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub against_faces: Vec<GeomRef>,
    /// The deviation allowed either way (mm).
    #[serde(default = "default_tolerance")]
    pub tolerance: f64,
    /// Further deviations (mm) that part the area into bands, either way.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub bands: Vec<f64>,
    /// The colors' full strength at this deviation either way (mm); none:
    /// at the largest found.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub limit: Option<f64>,
    /// The longest distance between measured points (mm); none: a fortieth
    /// of the faces' extent.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub spacing: Option<f64>,
    /// How well the deviation is resolved between the points (mm); none:
    /// a twentieth of the tolerance.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub accuracy: Option<f64>,
}

fn positive(what: &str, value: Option<f64>) -> Result<(), String> {
    match value {
        Some(v) if !(v > 0.0 && v.is_finite()) => {
            Err(format!("the {what} must be greater than zero, got {v}"))
        }
        _ => Ok(()),
    }
}

fn finite(what: &str, value: f64) -> Result<(), String> {
    if value.is_finite() {
        Ok(())
    } else {
        Err(format!("the {what} must be a finite number"))
    }
}

fn counted(what: &str, count: u32, most: u32) -> Result<(), String> {
    if (1..=most).contains(&count) {
        Ok(())
    } else {
        Err(format!("the {what} must be from 1 to {most}, got {count}"))
    }
}

impl HighlightAnalysis {
    /// Why its settings cannot be used, if they cannot.
    pub fn check_settings(&self) -> Result<(), String> {
        counted("light lines", self.count, MAX_LIGHTS)?;
        finite("angle", self.angle)?;
        positive("spacing", self.spacing)?;
        positive("distance", self.distance)?;
        positive("band width", self.width)?;
        if let (Some(spacing), Some(width)) = (self.spacing, self.width)
            && width >= spacing
        {
            return Err("the band width must be less than the spacing".to_owned());
        }
        Ok(())
    }

    pub(crate) fn check(&self) -> Result<(), String> {
        check_targets("highlight analysis", &self.bodies, &self.faces)?;
        self.check_settings()
    }
}

impl SectionCurvatureAnalysis {
    /// Why its settings cannot be used, if they cannot.
    pub fn check_settings(&self) -> Result<(), String> {
        counted("sections", self.count, MAX_CURVATURE_SECTIONS)?;
        positive("spacing", self.spacing)?;
        finite("start", self.start.unwrap_or_default())?;
        if !(MIN_TEETH..=MAX_TEETH).contains(&self.teeth) {
            return Err(format!(
                "the density must be from {MIN_TEETH} to {MAX_TEETH} teeth, got {}",
                self.teeth
            ));
        }
        positive("scale", Some(self.size))
    }

    pub(crate) fn check(&self) -> Result<(), String> {
        check_targets("section curvature analysis", &self.bodies, &self.faces)?;
        self.check_settings()
    }
}

impl SurfaceDeviationAnalysis {
    /// Why its settings cannot be used, if they cannot.
    pub fn check_settings(&self) -> Result<(), String> {
        positive("tolerance", Some(self.tolerance))?;
        if self.bands.len() > MAX_DEVIATION_BANDS {
            return Err(format!(
                "at most {MAX_DEVIATION_BANDS} bands can be given, got {}",
                self.bands.len()
            ));
        }
        for band in &self.bands {
            positive("bands", Some(*band))?;
        }
        positive("color limit", self.limit)?;
        positive("spacing", self.spacing)?;
        positive("accuracy", self.accuracy)?;
        let whole = self.bodies.contains(&self.against);
        let faces = self
            .faces
            .iter()
            .any(|f| matches!(f, GeomRef::Face { body, .. } if *body == self.against));
        if whole || faces {
            return Err("a body cannot be measured against itself".to_owned());
        }
        if self
            .against_faces
            .iter()
            .any(|f| !matches!(f, GeomRef::Face { body, .. } if *body == self.against))
        {
            return Err(
                "the faces measured against must be faces of the body measured against".to_owned(),
            );
        }
        Ok(())
    }

    pub(crate) fn check(&self) -> Result<(), String> {
        check_targets("surface deviation", &self.bodies, &self.faces)?;
        self.check_settings()
    }

    /// How well the deviation is resolved between the points (mm).
    pub fn accuracy_used(&self) -> f64 {
        self.accuracy
            .unwrap_or(self.tolerance / DEVIATION_ACCURACY_SHARE)
    }

    /// The deviations that part the area: the tolerance and the bands,
    /// each once, from the smallest.
    pub fn thresholds(&self) -> Vec<f64> {
        let mut all = self.bands.clone();
        all.push(self.tolerance);
        all.sort_by(f64::total_cmp);
        all.dedup();
        all
    }
}

impl<K: Kernel> Document<K> {
    /// The direction (unit, design coordinates) of a Highlight or Section
    /// Curvature analysis at the marker, or why its bodies or its direction
    /// reference are not there; None for the other kinds.
    pub fn inspection_direction(&self, def: &super::AnalysisDef) -> Option<Result<Vec3, String>> {
        let (what, direction, occurrence) = match def {
            super::AnalysisDef::Highlight(a) => ("light direction", &a.direction, &a.occurrence),
            super::AnalysisDef::SectionCurvature(a) => {
                ("section direction", &a.direction, &a.occurrence)
            }
            _ => return None,
        };
        let (bodies, faces) = def.surface_inputs()?;
        if let Err(error) = self.surface_targets(bodies, faces) {
            return Some(Err(error));
        }
        Some(match direction {
            None => Ok([0.0, 0.0, 1.0]),
            Some(reference) => self
                .pull_direction(reference, occurrence.as_ref())
                .map_err(|e| format!("the {what}: {e}")),
        })
    }

    /// Why a Surface Deviation's bodies are not there at the marker, if
    /// they are not.
    pub fn surface_deviation_check(&self, a: &SurfaceDeviationAnalysis) -> Result<(), String> {
        self.surface_targets(&a.bodies, &a.faces)?;
        if self.body_shape(a.against).is_none() {
            return Err(format!(
                "body {} does not exist at the timeline marker",
                a.against
            ));
        }
        Ok(())
    }
}
