// SPDX-License-Identifier: MIT
//! Deform Body: a surface or solid body carried through a deformation of
//! space: points pulled, what lies within their radius following, or a
//! bend, a twist, a taper or a stretch along an axis; boxes of it may be
//! kept as they are. The body keeps its id, its faces their names and
//! their neighbours ([`crate::deform_body`]).

use serde::{Deserialize, Serialize};

use super::face_refs::kernel_error;
use super::geom_ref::{AxisRef, GeomRef, Want};
use super::{
    BodyChange, ChangedBodies, CheckContext, EvalContext, Evaluate, FeatureInfo, FeatureOutput,
    References, is_false,
};
use crate::datum::Vec3;
use crate::deform_body::{DeformKind, DeformRange, DeformSpec, KeptBox, PullFalloff, PulledPoint};
use crate::ids::BodyUid;
use crate::kernel::Kernel;
use crate::parameters::ParamId;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeformBodyDef<P = ParamId> {
    /// A surface or a solid body.
    pub body: BodyUid,
    pub shape: DeformShape<P>,
    /// Boxes along the axes in which nothing moves.
    #[serde(default = "Vec::new", skip_serializing_if = "Vec::is_empty")]
    pub keep: Vec<KeepBox<P>>,
}

/// What the deformation does. `from` and `to` are positions along the axis
/// (mm from its point); none: where the body begins and ends. What lies
/// before them stays, what lies behind moves as the end does.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum DeformShape<P = ParamId> {
    Pull {
        points: Vec<PullPoint<P>>,
    },
    /// Turned toward a direction across the axis by `angle` (radians);
    /// lengths stay on the plane through the axis square to it.
    Bend {
        axis: AxisRef,
        toward: GeomRef,
        angle: P,
        #[serde(default = "none", skip_serializing_if = "Option::is_none")]
        from: Option<P>,
        #[serde(default = "none", skip_serializing_if = "Option::is_none")]
        to: Option<P>,
        #[serde(default, skip_serializing_if = "is_false")]
        smooth: bool,
    },
    /// Turned about the axis by `angle` (radians) at the end.
    Twist {
        axis: AxisRef,
        angle: P,
        #[serde(default = "none", skip_serializing_if = "Option::is_none")]
        from: Option<P>,
        #[serde(default = "none", skip_serializing_if = "Option::is_none")]
        to: Option<P>,
        #[serde(default, skip_serializing_if = "is_false")]
        smooth: bool,
    },
    /// `scale` times as large across the axis at the end.
    Taper {
        axis: AxisRef,
        scale: P,
        #[serde(default = "none", skip_serializing_if = "Option::is_none")]
        from: Option<P>,
        #[serde(default = "none", skip_serializing_if = "Option::is_none")]
        to: Option<P>,
        #[serde(default, skip_serializing_if = "is_false")]
        smooth: bool,
    },
    /// `scale` times as long along the axis.
    Stretch {
        axis: AxisRef,
        scale: P,
        #[serde(default = "none", skip_serializing_if = "Option::is_none")]
        from: Option<P>,
        #[serde(default = "none", skip_serializing_if = "Option::is_none")]
        to: Option<P>,
        #[serde(default, skip_serializing_if = "is_false")]
        smooth: bool,
    },
}

/// A point pulled.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PullPoint<P = ParamId> {
    /// A vertex, a construction or sketch point, or a fixed point.
    pub point: GeomRef,
    /// In the component's coordinates (mm).
    pub offset: Vec3,
    /// How far the point moves along `offset` (mm); none: by its length.
    #[serde(default = "none", skip_serializing_if = "Option::is_none")]
    pub distance: Option<P>,
    /// What lies within it (mm) follows.
    pub radius: P,
    #[serde(default, skip_serializing_if = "PullFalloff::is_smooth")]
    pub falloff: PullFalloff,
}

/// A box from its lower to its upper corner (the component's
/// coordinates), and how far round it (mm) the deformation sets in.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct KeepBox<P = ParamId> {
    pub low: Vec3,
    pub high: Vec3,
    pub transition: P,
}

/// (Spelled out so that `P` needs no default of its own.)
fn none<P>() -> Option<P> {
    None
}

/// The range's ends and the amount of a deformation along an axis.
struct Along<'a, P> {
    axis: &'a AxisRef,
    from: &'a Option<P>,
    to: &'a Option<P>,
    smooth: bool,
}

impl<P> DeformShape<P> {
    fn along(&self) -> Option<Along<'_, P>> {
        match self {
            Self::Pull { .. } => None,
            Self::Bend {
                axis,
                from,
                to,
                smooth,
                ..
            }
            | Self::Twist {
                axis,
                from,
                to,
                smooth,
                ..
            }
            | Self::Taper {
                axis,
                from,
                to,
                smooth,
                ..
            }
            | Self::Stretch {
                axis,
                from,
                to,
                smooth,
                ..
            } => Some(Along {
                axis,
                from,
                to,
                smooth: *smooth,
            }),
        }
    }

    fn map_params<Q, E>(
        &self,
        f: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
    ) -> Result<DeformShape<Q>, E> {
        let mut slot = |name: &str, value: &P| f(&format!("shape.{name}"), value);
        let end = |slot: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
                   name: &str,
                   value: &Option<P>|
         -> Result<Option<Q>, E> {
            value.as_ref().map(|v| slot(name, v)).transpose()
        };
        Ok(match self {
            Self::Pull { points } => DeformShape::Pull {
                points: points
                    .iter()
                    .enumerate()
                    .map(|(i, p)| {
                        Ok(PullPoint {
                            point: p.point.clone(),
                            offset: p.offset,
                            distance: p
                                .distance
                                .as_ref()
                                .map(|v| slot(&format!("points[{i}].distance"), v))
                                .transpose()?,
                            radius: slot(&format!("points[{i}].radius"), &p.radius)?,
                            falloff: p.falloff,
                        })
                    })
                    .collect::<Result<_, E>>()?,
            },
            Self::Bend {
                axis,
                toward,
                angle,
                from,
                to,
                smooth,
            } => DeformShape::Bend {
                axis: axis.clone(),
                toward: toward.clone(),
                angle: slot("angle", angle)?,
                from: end(&mut slot, "from", from)?,
                to: end(&mut slot, "to", to)?,
                smooth: *smooth,
            },
            Self::Twist {
                axis,
                angle,
                from,
                to,
                smooth,
            } => DeformShape::Twist {
                axis: axis.clone(),
                angle: slot("angle", angle)?,
                from: end(&mut slot, "from", from)?,
                to: end(&mut slot, "to", to)?,
                smooth: *smooth,
            },
            Self::Taper {
                axis,
                scale,
                from,
                to,
                smooth,
            } => DeformShape::Taper {
                axis: axis.clone(),
                scale: slot("scale", scale)?,
                from: end(&mut slot, "from", from)?,
                to: end(&mut slot, "to", to)?,
                smooth: *smooth,
            },
            Self::Stretch {
                axis,
                scale,
                from,
                to,
                smooth,
            } => DeformShape::Stretch {
                axis: axis.clone(),
                scale: slot("scale", scale)?,
                from: end(&mut slot, "from", from)?,
                to: end(&mut slot, "to", to)?,
                smooth: *smooth,
            },
        })
    }
}

impl<P> DeformBodyDef<P> {
    pub const TYPE: &'static str = "deform_body";
    pub const BASE_NAME: &'static str = "DeformBody";

    // Written by hand: the shape maps by its kind (`shape.angle`).
    pub fn map_params<Q, E>(
        &self,
        f: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
    ) -> Result<DeformBodyDef<Q>, E> {
        Ok(DeformBodyDef {
            body: self.body,
            shape: self.shape.map_params(f)?,
            keep: self
                .keep
                .iter()
                .enumerate()
                .map(|(i, keep)| {
                    Ok(KeepBox {
                        low: keep.low,
                        high: keep.high,
                        transition: f(&format!("keep[{i}].transition"), &keep.transition)?,
                    })
                })
                .collect::<Result<_, E>>()?,
        })
    }
}

fn finite(point: &Vec3) -> bool {
    point.iter().all(|c| c.is_finite())
}

fn length(vector: &Vec3) -> f64 {
    vector.iter().map(|c| c * c).sum::<f64>().sqrt()
}

fn check_angle(angle: f64, bend: bool) -> Result<(), String> {
    if !angle.is_finite() || angle == 0.0 {
        return Err(format!(
            "the angle of the deformation must not be zero, got {angle}"
        ));
    }
    if bend && angle.abs() >= std::f64::consts::TAU - 1e-9 {
        return Err(
            "the bend must be less than a full turn: the body's ends would meet".to_owned(),
        );
    }
    Ok(())
}

fn check_scale(scale: f64) -> Result<(), String> {
    if scale > 0.0 && scale.is_finite() {
        Ok(())
    } else {
        Err(format!(
            "the scale of the deformation must be greater than zero, got {scale}"
        ))
    }
}

fn check_length(value: f64, what: &str) -> Result<(), String> {
    if value > 0.0 && value.is_finite() {
        Ok(())
    } else {
        Err(format!("the {what} must be greater than zero, got {value}"))
    }
}

fn check_range(from: Option<f64>, to: Option<f64>) -> Result<(), String> {
    if from.is_some() != to.is_some() {
        return Err("a range along the axis has a start and an end".to_owned());
    }
    match (from, to) {
        (Some(from), Some(to)) if from.partial_cmp(&to) != Some(std::cmp::Ordering::Less) => Err(
            format!("the range along the axis must start before its end, got {from} to {to}"),
        ),
        _ => Ok(()),
    }
}

impl FeatureInfo for DeformBodyDef {
    fn references(&self) -> References {
        let mut references = References::default();
        references.body(self.body);
        if let Some(along) = self.shape.along() {
            along.axis.add_to(&mut references);
        }
        match &self.shape {
            DeformShape::Pull { points } => {
                points.iter().for_each(|p| p.point.add_to(&mut references));
            }
            DeformShape::Bend { toward, .. } => toward.add_to(&mut references),
            _ => {}
        }
        references
    }

    fn check(&self, ctx: &CheckContext<'_>) -> Result<(), String> {
        ctx.body(self.body)?;
        if let Some(along) = self.shape.along() {
            along.axis.check(ctx)?;
            if along.from.is_some() != along.to.is_some() {
                return Err("a range along the axis has a start and an end".to_owned());
            }
        }
        match &self.shape {
            DeformShape::Pull { points } => {
                if points.is_empty() {
                    return Err("no point is pulled".to_owned());
                }
                for p in points {
                    p.point.check(ctx, Want::Point)?;
                    if !finite(&p.offset) || (p.distance.is_some() && length(&p.offset) < 1e-12) {
                        return Err("the offset of a pulled point must have some length".to_owned());
                    }
                }
            }
            DeformShape::Bend { toward, .. } => toward
                .check(ctx, Want::Line)
                .map_err(|e| format!("the bend's direction: {e}"))?,
            _ => {}
        }
        for keep in &self.keep {
            if !finite(&keep.low)
                || !finite(&keep.high)
                || keep.low.iter().zip(&keep.high).any(|(a, b)| a > b)
            {
                return Err("a kept box needs two finite corners, the lower one first".to_owned());
            }
        }
        Ok(())
    }

    fn check_values(&self, value: &dyn Fn(ParamId) -> f64) -> Result<(), String> {
        if let Some(along) = self.shape.along() {
            check_range(along.from.map(value), along.to.map(value))?;
        }
        match &self.shape {
            DeformShape::Pull { points } => {
                for p in points {
                    check_length(value(p.radius), "radius of a pull")?;
                    if let Some(distance) = p.distance.map(value)
                        && !distance.is_finite()
                    {
                        return Err("the distance of a pull must be a number".to_owned());
                    }
                }
            }
            DeformShape::Bend { angle, .. } => check_angle(value(*angle), true)?,
            DeformShape::Twist { angle, .. } => check_angle(value(*angle), false)?,
            DeformShape::Taper { scale, .. } | DeformShape::Stretch { scale, .. } => {
                check_scale(value(*scale))?;
            }
        }
        for keep in &self.keep {
            check_length(value(keep.transition), "transition round a kept box")?;
        }
        Ok(())
    }

    fn changed_bodies(&self) -> ChangedBodies {
        ChangedBodies::these([self.body])
    }

    fn stored(&self) -> bool {
        true
    }
}

/// The axis and the range of a deformation along it.
fn resolve_along<K: Kernel>(
    ctx: &mut EvalContext<'_, K>,
    along: &Along<'_, ParamId>,
) -> Result<DeformRange, String> {
    let end =
        |ctx: &mut EvalContext<'_, K>, id: &Option<ParamId>| id.map(|id| ctx.param(id)).transpose();
    let from = end(ctx, along.from)?;
    let to = end(ctx, along.to)?;
    check_range(from, to)?;
    let axis = along.axis.resolve(ctx)?;
    Ok(DeformRange {
        origin: axis.origin,
        direction: axis.direction,
        range: from.zip(to).map(|(a, b)| [a, b]),
        smooth: along.smooth,
    })
}

impl<K: Kernel> Evaluate<K> for DeformBodyDef {
    fn evaluate(&self, ctx: &mut EvalContext<'_, K>) -> Result<FeatureOutput<K::Shape>, String> {
        let shape = ctx.surface_body(self.body)?;
        let along = match self.shape.along() {
            Some(along) => Some(resolve_along(ctx, &along)?),
            None => None,
        };
        let kind = match (&self.shape, along) {
            (DeformShape::Bend { toward, angle, .. }, Some(along)) => {
                let angle = ctx.param(*angle)?;
                check_angle(angle, true)?;
                DeformKind::Bend {
                    along,
                    toward: ctx.axis(toward)?.direction,
                    angle,
                }
            }
            (DeformShape::Twist { angle, .. }, Some(along)) => {
                let angle = ctx.param(*angle)?;
                check_angle(angle, false)?;
                DeformKind::Twist { along, angle }
            }
            (DeformShape::Taper { scale, .. }, Some(along)) => DeformKind::Taper {
                along,
                scale: ctx.positive(*scale)?,
            },
            (DeformShape::Stretch { scale, .. }, Some(along)) => DeformKind::Stretch {
                along,
                scale: ctx.positive(*scale)?,
            },
            (DeformShape::Pull { points }, _) => {
                let mut pulled = Vec::new();
                for p in points {
                    let offset = match p.distance {
                        Some(distance) => {
                            let by = ctx.param(distance)? / length(&p.offset);
                            p.offset.map(|c| c * by)
                        }
                        None => p.offset,
                    };
                    pulled.push(PulledPoint {
                        point: ctx.point(&p.point)?,
                        offset,
                        radius: ctx.positive(p.radius)?,
                        falloff: p.falloff,
                    });
                }
                DeformKind::Pull(pulled)
            }
            (_, None) => return Err("the deformation has no axis".to_owned()),
        };
        let mut kept = Vec::new();
        for keep in &self.keep {
            kept.push(KeptBox {
                low: keep.low,
                high: keep.high,
                transition: ctx.positive(keep.transition)?,
            });
        }
        let deformed = ctx
            .kernel
            .deform_body(&shape, &DeformSpec { kind, kept })
            .map_err(kernel_error)?;
        Ok(FeatureOutput {
            changes: vec![BodyChange::Set(self.body, deformed)],
            ..FeatureOutput::default()
        })
    }
}
