// SPDX-License-Identifier: MIT
//! Reader for binary XT transmit files (`.x_b`), the format of the bodies
//! in SpaceClaim's `.scdocx` files.
//!
//! - [`file`]: the nodes of a file, read by the node types it describes.
//! - [`schema`]: the node types those descriptions start from.
//! - [`convert`]: the bodies as the neutral B-rep model of `mitcad-asm`.
//! - [`testfile`]: a file of our own, for tests.
//!
//! See `core/scdoc/README.md` for what was found out about the format.

pub mod convert;
pub mod file;
pub mod schema;
mod surface;
pub mod testfile;
