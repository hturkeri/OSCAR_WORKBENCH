// SPDX-License-Identifier: MIT
//! The tools that make lumps: one kind per file.

pub mod hole;
pub mod prism;
pub mod turned;

use crate::lab::Lab;
use crate::plan::base::turned_body;
use crate::turned::Frame;

pub use hole::Hole;
pub use prism::Prism;
pub use turned::Turned;

use hole::hole_body;
use prism::prism_body;

#[derive(Debug, Clone)]
pub enum Tool {
    Hole(Hole),
    Prism(Box<Prism>),
    Turned(Box<Turned>),
}

pub fn tool_body(lab: &mut Lab, tool: &Tool, frame: &Frame) -> Result<Vec<String>, String> {
    match tool {
        Tool::Hole(h) => hole_body(lab, h, frame),
        Tool::Prism(p) => prism_body(lab, p, frame),
        Tool::Turned(t) => turned_body(lab, &t.frame, &t.profile, None),
    }
}
