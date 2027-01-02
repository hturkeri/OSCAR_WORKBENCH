// SPDX-License-Identifier: MIT
//! Prints what the reader finds in SpaceClaim documents; `--write-test
//! <path>` writes the tests' sample document there instead.

use mitcad_scdoc::Design;

fn main() {
    let mut args = std::env::args().skip(1);
    if let (Some("--write-test"), Some(path)) = (args.next().as_deref(), args.next()) {
        if let Err(e) = std::fs::write(&path, mitcad_scdoc::testfile::sample()) {
            eprintln!("{path}: {e}");
            std::process::exit(1);
        }
        return;
    }
    let mut failed = false;
    for path in std::env::args().skip(1) {
        let design = match Design::open(std::path::Path::new(&path)) {
            Ok(design) => design,
            Err(e) => {
                eprintln!("{path}: {e}");
                failed = true;
                continue;
            }
        };
        println!("{path}");
        for (i, part) in design.parts.iter().enumerate() {
            let root = if i == design.root { " (root)" } else { "" };
            println!("  part {i}{root}: {}", part.name.as_deref().unwrap_or("-"));
            for body in &part.bodies {
                let b = &body.brep;
                println!(
                    "    body {}: {} faces, {} edges, color {:?}, {} faces of their own color",
                    body.name.as_deref().unwrap_or("-"),
                    b.body.faces.len(),
                    b.body.edges.len(),
                    body.color.map(|c| c.map(|v| (v * 255.0).round() as u8)),
                    body.face_colors.len(),
                );
                for issue in &b.issues {
                    println!("      {issue}");
                }
            }
            for c in &part.instances {
                println!("    component of part {} at {:?}", c.part, c.translation);
            }
        }
        for s in &design.selections {
            let faces = s.members.iter().filter(|m| m.face.is_some()).count();
            println!(
                "  selection {}: {faces} faces, {} bodies, {} others",
                s.name,
                s.members.len() - faces,
                s.others
            );
        }
        for warning in design.warnings.iter().chain(&design.details) {
            println!("  {warning}");
        }
    }
    if failed {
        std::process::exit(1);
    }
}
