// SPDX-License-Identifier: MIT
//! Values that change along something, and what the kernel is given for
//! the surfaces made with them or along a spine: Ruled Surface's laws,
//! Variable Offset ([`crate::kernel::Kernel::variable_offset`]) and Section
//! Surface ([`crate::kernel::Kernel::section_surface`]). The geometry is
//! `law.hpp`, `variable_offset.hpp` and `section_surface.hpp` in
//! `geometry/include/mitcad/geometry/`.

use serde::{Deserialize, Serialize};

use crate::ids::FeatureUid;
use crate::surface_modelling::BoundaryCurve;
use crate::topo::FaceName;

/// How a value runs between two positions it is given at.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LawBetween {
    /// In proportion.
    #[default]
    Linear,
    /// Level at both (3 x^2 - 2 x^3).
    Smooth,
}

impl LawBetween {
    pub fn is_linear(&self) -> bool {
        *self == Self::Linear
    }

    /// `linear` or `smooth`.
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Linear => "linear",
            Self::Smooth => "smooth",
        }
    }
}

/// A value at a position of a [`Law`].
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LawPoint<P> {
    /// 0 to 1.
    pub at: f64,
    pub value: P,
}

/// A value given at two positions or more, in increasing order; before the
/// first and after the last it stays.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Law<P> {
    pub points: Vec<LawPoint<P>>,
    #[serde(default, skip_serializing_if = "LawBetween::is_linear")]
    pub between: LawBetween,
}

/// The least distance between two positions.
const LEAST_STEP: f64 = 1e-6;

impl<P> Law<P> {
    /// Converts the values; `f` gets each one's slot: `prefix[0]`,
    /// `prefix[1]`, ...
    pub fn map_params<Q, E>(
        &self,
        prefix: &str,
        f: &mut dyn FnMut(&str, &P) -> Result<Q, E>,
    ) -> Result<Law<Q>, E> {
        Ok(Law {
            points: self
                .points
                .iter()
                .enumerate()
                .map(|(i, point)| {
                    Ok(LawPoint {
                        at: point.at,
                        value: f(&format!("{prefix}[{i}]"), &point.value)?,
                    })
                })
                .collect::<Result<_, E>>()?,
            between: self.between,
        })
    }

    /// Why the positions cannot be used; `what` names the value ("the
    /// width").
    pub fn check(&self, what: &str) -> Result<(), String> {
        if self.points.len() < 2 {
            return Err(format!(
                "{what} along the way needs values at two positions or more"
            ));
        }
        let mut last = f64::NEG_INFINITY;
        for point in &self.points {
            if !(0.0..=1.0).contains(&point.at) {
                return Err(format!(
                    "{what} is given at positions from 0 (the start) to 1 (the end), got {}",
                    point.at
                ));
            }
            if point.at - last <= LEAST_STEP {
                return Err(format!(
                    "{what}'s positions must increase, got {} after {last}",
                    point.at
                ));
            }
            last = point.at;
        }
        Ok(())
    }
}

/// The distances of a Variable Offset at shares of the face's range in U
/// and V: at its four corners, or a law along U or V.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum OffsetDistances<'a> {
    /// Least u and v, greatest u and least v, least u and greatest v,
    /// greatest u and v (mm).
    Corners {
        distances: [f64; 4],
        between: LawBetween,
    },
    Along {
        law: &'a Law<f64>,
        /// Along V, else along U.
        v: bool,
    },
}

/// Input of [`crate::kernel::Kernel::variable_offset`].
#[derive(Debug, Clone, Copy)]
pub struct VariableOffsetSpec<'a, S> {
    pub feature: FeatureUid,
    pub body: &'a S,
    /// The face; none: the body's only face.
    pub face: Option<&'a FaceName>,
    pub distances: OffsetDistances<'a>,
}

/// What the sections of a Section Surface are.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SectionShape {
    /// Straight between two guides.
    #[default]
    Line,
    /// Through three guides, or through two with a radius.
    Arc,
    /// Between two guides, by two of an apex, a shoulder and rho.
    Conic,
    /// Between two chains of edges, tangent to the faces beside them.
    Cubic,
}

impl SectionShape {
    /// `line`, `arc`, `conic` or `cubic`.
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Line => "line",
            Self::Arc => "arc",
            Self::Conic => "conic",
            Self::Cubic => "cubic",
        }
    }
}

/// Input of [`crate::kernel::Kernel::section_surface`]: the section in
/// each plane square to `spine` runs from `start` to `end`.
#[derive(Debug, Clone, Copy)]
pub struct SectionSpec<'a, S> {
    pub feature: FeatureUid,
    pub shape: SectionShape,
    pub spine: &'a BoundaryCurve<'a, S>,
    pub start: &'a BoundaryCurve<'a, S>,
    pub end: &'a BoundaryCurve<'a, S>,
    /// An arc's third guide, or its radius (mm), `flip` the arc bulging to
    /// the other side.
    pub middle: Option<&'a BoundaryCurve<'a, S>>,
    pub radius: Option<f64>,
    pub flip: bool,
    /// Two of a conic's apex, shoulder and rho.
    pub apex: Option<&'a BoundaryCurve<'a, S>>,
    pub shoulder: Option<&'a BoundaryCurve<'a, S>>,
    pub rho: Option<f64>,
}

#[cfg(test)]
mod tests {
    use super::*;

    fn law(points: &[(f64, f64)]) -> Law<f64> {
        Law {
            points: points
                .iter()
                .map(|&(at, value)| LawPoint { at, value })
                .collect(),
            between: LawBetween::Linear,
        }
    }

    #[test]
    fn positions_that_cannot_be_used_are_refused_in_words() {
        assert!(law(&[(0.0, 1.0), (1.0, 2.0)]).check("the width").is_ok());
        for (points, part) in [
            (&[(0.0, 1.0)][..], "two positions"),
            (&[(0.0, 1.0), (1.5, 2.0)], "from 0 (the start) to 1"),
            (&[(0.5, 1.0), (0.5, 2.0)], "must increase"),
        ] {
            let error = law(points).check("the width").unwrap_err();
            assert!(
                error.contains(part) && error.contains("the width"),
                "{error}"
            );
        }
    }

    #[test]
    fn a_linear_law_does_not_say_so() {
        assert_eq!(
            serde_json::to_string(&law(&[(0.0, 1.0), (1.0, 2.0)])).unwrap(),
            r#"{"points":[{"at":0.0,"value":1.0},{"at":1.0,"value":2.0}]}"#
        );
    }

    #[test]
    fn each_value_has_its_slot() {
        let mut slots = Vec::new();
        law(&[(0.0, 1.0), (1.0, 2.0)])
            .map_params("angle_law", &mut |slot: &str, value: &f64| {
                slots.push(slot.to_owned());
                Ok::<_, ()>(*value)
            })
            .unwrap();
        assert_eq!(slots, ["angle_law[0]", "angle_law[1]"]);
    }
}
