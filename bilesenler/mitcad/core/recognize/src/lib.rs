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
mod tools;
mod turned;

pub use convert::{BodyReport, Options, Report, convert};
pub use lab::Cad;
