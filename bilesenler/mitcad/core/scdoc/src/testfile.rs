// SPDX-License-Identifier: MIT
//! A document written by our own writer, for tests: an ACIS cube of the
//! document itself and an XT cylinder of a component placed twice.

use mitcad_asm::asm::writer::Writer;
use mitcad_zip::{Method, Writer as ArchiveWriter};

const GUID: &str = "11111111-2222-3333-4444-555555555555";

const DOCUMENT: &str = r##"<?xml version="1.0" encoding="utf-8"?>
<document xmlns="urn:test">
  <LayerDef Id="0:2"><color>0, 128, 255</color></LayerDef>
  <PartDef Id="0:1">
    <type>Normal</type>
    <NominalBodyDef Id="0:10"><layerId>0:2</layerId></NominalBodyDef>
    <NominalBodyDef Id="0:19"><layerId>0:2</layerId></NominalBodyDef>
    <ComponentDef Id="0:30">
      <source refId="GUID:3"/>
      <trans>1 0 0 0.02 0 1 0 0 0 0 1 0 0 0 0 1</trans>
    </ComponentDef>
    <ComponentDef Id="0:31">
      <source refId="GUID:3"/>
      <trans>0 -1 0 0 1 0 0 0.03 0 0 1 0 0 0 0 1</trans>
    </ComponentDef>
  </PartDef>
  <PartDef Id="0:3">
    <NominalBodyDef Id="0:20"><color>255, 0, 0</color><layerId>0:2</layerId></NominalBodyDef>
  </PartDef>
  <PartDef Id="0:4"><type>BeamProfile</type><NominalBodyDef Id="0:40"/></PartDef>
  <RootCaptionDef Id="0:50"><subjectId>0:1</subjectId><name>Sample</name></RootCaptionDef>
  <CaptionDef Id="0:51"><subjectId>0:10</subjectId><name>Block</name></CaptionDef>
  <CaptionDef Id="0:52"><subjectId>0:3</subjectId><name>Pin</name></CaptionDef>
  <CaptionDef Id="0:53"><subjectId>0:20</subjectId><name>Pin body</name></CaptionDef>
  <FaceColorDef Id="0:60"><subjectId>0:21</subjectId><color>0, 255, 0</color></FaceColorDef>
  <NamedSelectionDef Id="0:70"><name>inlet</name>
    <objects><item refId="GUID:12"/><item refId="GUID:21"/><item refId="GUID:99"/></objects>
  </NamedSelectionDef>
  <NamedSelectionDef Id="0:71"><name>block</name>
    <objects><item refId="GUID:10"/></objects>
  </NamedSelectionDef>
</document>
"##;

/// `asm::testdata`'s cube with the ids `0:10` on the body and `0:11` to
/// `0:16` on its faces (bottom, top, y = 0, x = 1, y = 1, x = 0).
fn cube() -> Vec<u8> {
    let mut data = mitcad_asm::testdata::cube_blob();
    // More records go before the end marker.
    let end = Writer { data: Vec::new() }.finish().len();
    data.truncate(data.len() - end);
    let mut w = Writer { data };
    for (owner, id) in std::iter::once((1, 10)).chain((0..6).map(|f| (4 + f, 11 + f))) {
        w.record("string_attrib-name_attrib-gen-attrib")
            .head()
            .ptr(-1)
            .ptr(owner)
            .int(1)
            .str("ATTRIB_XACIS_NAME")
            .str(&format!("0:{id}"))
            .end();
    }
    w.finish()
}

/// The part Sample with a 10 mm cube "Block" in its layer's colour and a
/// body whose geometry is missing; two occurrences of the part Pin with the
/// red cylinder of [`mitcad_scxt::testfile`], its top green; the selections
/// "inlet" (the cube's top, the cylinder's top and an unknown object) and
/// "block" (the cube).
pub fn sample() -> Vec<u8> {
    let versions = format!("<versions><version><guid>{GUID}</guid></version></versions>");
    let document = DOCUMENT.replace("GUID", GUID);
    let (cube, pin) = (cube(), mitcad_scxt::testfile::cylinder(true));
    let mut w = ArchiveWriter::new();
    for (name, data) in [
        (crate::document::DOCUMENT, document.as_bytes()),
        (crate::document::VERSIONS, versions.as_bytes()),
        ("SpaceClaim/Geometry/part0bodies.sab", &cube),
        ("SpaceClaim/Geometry/part1bodies.x_b", &pin),
    ] {
        w.add(name, data, Method::Stored).expect("a small entry");
    }
    w.finish().expect("a small archive")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Design, Member, is_scdoc_path};
    use mitcad_zip::Archive;

    #[test]
    fn the_sample_reads() {
        let d = Design::read(&Archive::new(sample()).unwrap()).unwrap();
        assert_eq!((d.parts.len(), d.root), (3, 0));
        let (own, pin) = (&d.parts[0], &d.parts[1]);
        assert_eq!(own.name.as_deref(), Some("Sample"));
        assert_eq!(own.bodies.len(), 1);
        assert_eq!(own.bodies[0].name.as_deref(), Some("Block"));
        assert_eq!(own.bodies[0].color, Some([0.0, 128.0 / 255.0, 1.0]));
        assert_eq!(own.bodies[0].brep.body.faces.len(), 6);
        assert_eq!(pin.name.as_deref(), Some("Pin"));
        assert_eq!(pin.bodies[0].color, Some([1.0, 0.0, 0.0]));
        assert_eq!(pin.bodies[0].face_colors, [(1, [0.0, 1.0, 0.0])]);
        // Placements are in metres, by row.
        assert_eq!(own.instances.len(), 2);
        assert_eq!(own.instances[0].part, 1);
        assert_eq!(own.instances[0].translation, [20.0, 0.0, 0.0]);
        assert_eq!(own.instances[1].translation, [0.0, 30.0, 0.0]);
        assert_eq!(own.instances[1].rotation[0], [0.0, -1.0, 0.0]);
        // The profile of beams is no part of the design.
        assert!(d.parts[2].bodies.is_empty());
        let face = |part, face| Member {
            part,
            body: 0,
            face,
        };
        assert_eq!(d.selections.len(), 2);
        assert_eq!(d.selections[0].name, "inlet");
        assert_eq!(
            d.selections[0].members,
            [face(0, Some(1)), face(1, Some(1))]
        );
        assert_eq!(d.selections[0].others, 1);
        assert_eq!(d.selections[1].members, [face(0, None)]);
        assert_eq!(
            d.warnings,
            ["1 body has no geometry that can be read: left out"]
        );
    }

    #[test]
    fn other_files_are_refused() {
        let mut w = ArchiveWriter::new();
        w.add("a.txt", b"a", Method::Stored).unwrap();
        let e = Design::read(&Archive::new(w.finish().unwrap()).unwrap()).unwrap_err();
        assert_eq!(e.0, "not a SpaceClaim document");
        assert!(is_scdoc_path("a/B.SCDOC") && is_scdoc_path("b.scdocx") && is_scdoc_path("c.dsco"));
        assert!(!is_scdoc_path("scdoc") && !is_scdoc_path("a.step"));
    }
}
