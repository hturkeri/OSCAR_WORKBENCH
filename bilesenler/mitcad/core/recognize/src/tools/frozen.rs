// SPDX-License-Identifier: MIT
//! A lump kept as it is: one stored solid as the seed of a row, so that
//! the count of the row is a parameter although its shape is not.

use std::sync::Arc;

use serde_json::{Value, json};

use crate::arrangement::P2;
use crate::build::{Builder, degrees};
use crate::geom::{Axis, Vec3};
use crate::lab::Lab;
use crate::turned::Frame;

use super::{Seat, Seeds, ToolKind};

/// A lump as the file has it.
#[derive(Debug, Clone)]
pub struct Frozen {
    /// The `brep` of a base feature.
    pub brep: Arc<Value>,
    pub center: Vec3,
    /// How many faces it has: what a feature would have had to draw.
    pub faces: usize,
}

impl Frozen {
    fn def(&self, name: &str) -> Value {
        json!({"type": "base", "bodies": [{"name": name, "brep": *self.brep}],
               "operation": "new_body"})
    }
}

impl ToolKind for Frozen {
    fn stems(&self, adds: bool) -> (&'static str, &'static str) {
        if adds {
            ("stored vane", "Vane")
        } else {
            ("stored slot", "Slot")
        }
    }
    fn cost(&self) -> usize {
        // More than any drawn tool: a plan that draws the same is better.
        100 + self.faces
    }
    fn trial(&self, lab: &mut Lab, _frame: &Frame) -> Result<Vec<String>, String> {
        let uid = lab.feature("", self.def("seed"))?;
        Ok(vec![format!("{uid}.b0")])
    }
    fn place(&self, axis: &Axis) -> P2 {
        axis.sr(self.center)
    }
    fn tier(&self) -> &'static str {
        "frozen"
    }
    fn build(
        &self,
        b: &mut Builder,
        seat: &Seat,
        _shared: &mut Vec<String>,
    ) -> Result<Seeds, String> {
        let name = format!("{} {} seed", b.prefix, seat.label);
        let uid = b.feature(&format!("{} seed", seat.label), self.def(&name))?;
        let body = format!("{uid}.b0");
        if seat.first.abs() > 1e-9 {
            // The run starts at another place than the stored lump.
            let axis = &seat.frame.axis;
            b.feature(
                &format!("{} seed place", seat.label),
                json!({"type": "move", "bodies": [body], "copy": false,
                       "transform": {"type": "rotate",
                                     "axis": {"origin": axis.origin, "direction": axis.dir},
                                     "angle": format!("{} deg", degrees(seat.first))}}),
            )?;
        }
        Ok(Seeds {
            uids: vec![body],
            bodies: true,
        })
    }
}
