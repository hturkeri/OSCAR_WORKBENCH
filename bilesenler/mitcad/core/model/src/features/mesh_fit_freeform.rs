// SPDX-License-Identifier: MIT
//! Fit Surface's B-spline surface over a free-form region of a scan
//! (`mesh_tools::freeform`): its settings on
//! [`MeshFitSurfaceDef`](super::MeshFitSurfaceDef) (`u_points`, `v_points`,
//! `refine`, `base`, `smoothing`, `trim`), their checks and the body built
//! of the fit. A definition with none of them is fitted as before they
//! were: a small surface over the region's mean plane.

use serde::{Deserialize, Serialize};

use super::mesh_tools::{FitKind, MeshFitSurfaceDef, one_body};
use super::{EvalContext, FeatureOutput};
use crate::exchange::TriangleMesh;
use crate::kernel::Kernel;
use crate::mesh_tools::fit::SurfaceKind;
use crate::mesh_tools::freeform::{Base, COUNTS, Options, fit_freeform, rounded};
use crate::parameters::ParamId;

/// What a B-spline surface's region is laid flat over.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FitBase {
    /// The first of the others that the region does not fold over.
    #[default]
    Auto,
    /// The region's mean plane.
    Plane,
    /// A cylinder fitted to the region.
    Cylinder,
    /// A cone fitted to the region.
    Cone,
    /// The region's own triangles, spread out.
    Mesh,
}

impl FitBase {
    pub(super) fn is_auto(&self) -> bool {
        *self == Self::Auto
    }
}

fn check_count(value: f64) -> Result<(), String> {
    let (fewest, most) = (COUNTS.start(), COUNTS.end());
    if value.fract() == 0.0 && (*fewest as f64..=*most as f64).contains(&value) {
        Ok(())
    } else {
        Err(format!(
            "the control points of a B-spline surface must be a whole number from {fewest} to \
             {most} each way, got {value}"
        ))
    }
}

fn check_smoothing(value: f64) -> Result<(), String> {
    if value.is_finite() && value > 0.0 && value <= 1e9 {
        Ok(())
    } else {
        Err(format!(
            "the smoothing must be more than 0 and at most 1000000000 (1 as a rule), got {value}"
        ))
    }
}

impl MeshFitSurfaceDef {
    /// Whether a setting of the free-form fit is given.
    fn is_freeform(&self) -> bool {
        self.u_points.is_some()
            || self.v_points.is_some()
            || self.refine
            || !self.base.is_auto()
            || self.smoothing.is_some()
            || self.trim
    }

    pub(super) fn check_freeform(&self) -> Result<(), String> {
        if self.is_freeform() && self.surface != FitKind::BSpline {
            return Err(
                "control points, refinement, a base, smoothing and trimming are settings of a \
                 B-spline surface; choose that as the surface"
                    .to_owned(),
            );
        }
        if self.u_points.is_some() != self.v_points.is_some() {
            return Err(
                "a B-spline surface's control points are chosen both ways or neither".to_owned(),
            );
        }
        Ok(())
    }

    pub(super) fn check_freeform_values(
        &self,
        value: &dyn Fn(ParamId) -> f64,
    ) -> Result<(), String> {
        for id in [self.u_points, self.v_points].into_iter().flatten() {
            check_count(value(id))?;
        }
        self.smoothing
            .map_or(Ok(()), |id| check_smoothing(value(id)))
    }

    /// The free-form fit's options; None for a definition without any.
    pub(super) fn freeform_options<K: Kernel>(
        &self,
        ctx: &mut EvalContext<'_, K>,
        tolerance: f64,
    ) -> Result<Option<Options>, String> {
        if !self.is_freeform() {
            return Ok(None);
        }
        let mut count = |id: ParamId| -> Result<usize, String> {
            let value = ctx.param(id)?;
            check_count(value)?;
            Ok(value as usize)
        };
        let counts = match (self.u_points, self.v_points) {
            (Some(u), Some(v)) => Some([count(u)?, count(v)?]),
            _ => None,
        };
        let smoothing = match self.smoothing {
            Some(id) => ctx.param(id)?,
            None => 1.0,
        };
        check_smoothing(smoothing)?;
        Ok(Some(Options {
            tolerance,
            counts,
            refine: self.refine,
            base: match self.base {
                FitBase::Auto => Base::Auto,
                FitBase::Plane => Base::Plane,
                FitBase::Cylinder => Base::Cylinder,
                FitBase::Cone => Base::Cone,
                FitBase::Mesh => Base::Mesh,
            },
            smoothing,
            trim: self.trim,
        }))
    }
}

/// The surface body of the fit, what was fitted said in words, and warned
/// where it lies farther from the mesh than the tolerance.
pub(super) fn fit_freeform_body<K: Kernel>(
    ctx: &mut EvalContext<'_, K>,
    mesh: &TriangleMesh,
    options: &Options,
) -> Result<FeatureOutput<K::Shape>, String> {
    let fitted = fit_freeform(mesh, options)?;
    if let Some(warning) = fitted.strays.describe() {
        ctx.warn(warning);
    }
    if let Some(warning) = &fitted.caution {
        ctx.warn(warning.clone());
    }
    if let Some(warning) = fitted.beyond(options.tolerance) {
        ctx.warn(warning);
    }
    ctx.inform(fitted.describe());
    if let Some(border) = &fitted.border {
        if let Some(warning) = border.beyond(options.tolerance) {
            ctx.warn(warning);
        }
        let deviation = rounded(border.deviation);
        ctx.inform(format!(
            "Trimmed to a smooth curve within {deviation} mm of the region's border"
        ));
    }
    let plural_count = fitted.holes;
    if plural_count == 1 {
        ctx.inform("The surface bridges 1 hole of the region");
    } else if plural_count > 1 {
        ctx.inform(format!(
            "The surface bridges {plural_count} holes of the region"
        ));
    }
    let body = fitted.boundary()?;
    let (built, report) = ctx
        .kernel
        .boundary_body(&body)
        .map_err(|e| format!("the fitted surface: {e}"))?;
    if report.left_out > 0 || !report.valid {
        return Err(
            SurfaceKind::BSpline.face_not_built(report.messages.first().map(String::as_str))
        );
    }
    let (surface, _) = ctx
        .kernel
        .adopt_shape(ctx.uid, &built, 0)
        .map_err(|e| format!("the fitted surface: {e}"))?;
    let uid = ctx.new_body();
    Ok(one_body(uid, surface))
}
