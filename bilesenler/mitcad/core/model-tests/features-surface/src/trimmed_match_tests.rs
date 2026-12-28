// SPDX-License-Identifier: MIT
//! Match Surface on chosen edges of the face and a part of them, and G3 of
//! Match and Blend Surface, on the mock kernel (mitcad#455): what the
//! kernel is asked for, what a definition keeps, what is refused before the
//! kernel is asked. The geometry: `geometry.surface_trimmed_match`,
//! `tools/cli/tests/match_trimmed_faces.json` and `surface_g3.json`.

use serde_json::{Value, json};

use mitcad_model::ids::{BodyUid, FeatureUid};
use mitcad_model::test_support::{Block, block, def, top_edge};
use mitcad_model::testing::MockKernel;
use mitcad_model::{Document, FeatureStatus};

fn add(doc: &mut Document<MockKernel>, value: Value) -> FeatureUid {
    let uid = doc.add_feature(&def(value), None).unwrap().uid;
    let status = doc.status(uid).cloned().expect("recomputed");
    assert!(status.is_ok(), "{uid}: {status:?}");
    uid
}

fn refused(doc: &mut Document<MockKernel>, value: Value) -> String {
    match doc.add_feature(&def(value.clone()), None) {
        Ok(added) => panic!("{value} was added as {}", added.uid),
        Err(e) => e.to_string(),
    }
}

/// A block (F2) and walls (F3), the walls' first face, its opening and the
/// block's edge above it.
fn block_and_walls() -> (Block, BodyUid, String, String) {
    let mut b = block();
    add(
        &mut b.doc,
        json!({"type": "extrude", "profiles": [{"sketch": b.sketch, "region": b.region}],
               "extent": {"type": "distance", "distance": 10}, "operation": "new_body",
               "surface": true}),
    );
    let walls: BodyUid = "F3.b0".parse().unwrap();
    let face = b.doc.body_shape(walls).unwrap().faces[0].to_string();
    let top = top_edge(b.extrude, 1, &b.region, 0).to_string();
    (b, walls, face, top)
}

fn matches(doc: &Document<MockKernel>) -> Vec<String> {
    let specs = doc.kernel().specs.borrow();
    specs
        .iter()
        .filter(|s| s.starts_with("match_surface"))
        .cloned()
        .collect()
}

#[test]
fn a_match_moves_the_chosen_edges_and_a_part_of_them() {
    let (mut b, walls, face, top) = block_and_walls();
    let opening = json!({"opening": {"faces": [face]}, "at": [[5.0, 0.0, 10.0]]});
    let value = json!({"type": "match_surface", "body": walls, "face": face, "target": b.body,
                       "edges": [top], "continuity": "g3", "face_openings": [opening],
                       "range": [0.25, 0.75], "target_range": [0.0, 1.0]});
    let uid = add(&mut b.doc, value);
    assert_eq!(
        matches(&b.doc),
        [format!(
            "match_surface({face} by 0 edges, 1 openings from 0.25 to 0.75 on 0 to 1 to \
             1 edges, 0 openings, g3)"
        )]
    );
    // Saved and opened again the same, and followed by an edit.
    let saved = b.doc.to_json();
    let mut loaded = Document::from_json(&saved, MockKernel::default()).unwrap();
    assert_eq!(loaded.to_json(), saved);
    loaded.recompute();
    assert!(matches!(loaded.status(uid), Some(FeatureStatus::Ok)));
    assert_eq!(matches(&loaded), matches(&b.doc));
}

#[test]
fn a_match_without_the_new_fields_is_kept_as_before() {
    let (mut b, walls, face, top) = block_and_walls();
    let value = json!({"type": "match_surface", "body": walls, "face": face, "target": b.body,
                       "edges": [top], "continuity": "g1"});
    add(&mut b.doc, value);
    let saved = b.doc.to_json();
    for new in ["face_edges", "face_openings", "\"range\"", "target_range"] {
        assert!(!saved.contains(new), "{new} is written");
    }
    assert_eq!(
        matches(&b.doc),
        [format!("match_surface({face} to 1 edges, 0 openings, g1)")]
    );
}

#[test]
fn what_no_match_or_other_surface_does_is_refused() {
    let (mut b, walls, face, top) = block_and_walls();
    let base = json!({"type": "match_surface", "body": walls, "face": face, "target": b.body,
                      "edges": [top]});
    let with = |key: &str, value: Value| {
        let mut changed = base.clone();
        changed[key] = value;
        changed
    };
    for range in [json!([0.6, 0.4]), json!([-0.1, 0.5]), json!([0.5, 0.505])] {
        let error = refused(&mut b.doc, with("range", range));
        assert!(
            error.contains("the face's edges runs from a smaller"),
            "{error}"
        );
    }
    let error = refused(&mut b.doc, with("target_range", json!([0.5, 1.5])));
    assert!(
        error.contains("the target's edges runs from a smaller"),
        "{error}"
    );
    // An edge that is not the body's.
    let missing = b
        .doc
        .add_feature(&def(with("face_edges", json!([top]))), None)
        .unwrap()
        .uid;
    assert!(!b.doc.status(missing).unwrap().is_ok());
    b.doc.undo();
    // G3 is for Match and Blend Surface alone.
    let opening = json!({"opening": {"faces": [face]}});
    let cases = [
        json!({"type": "patch", "boundary": {"body": walls, "opening": {"faces": [face]},
                                             "continuity": "g3"}}),
        json!({"type": "boundary_surface",
               "boundary": [{"body": walls, "openings": [opening], "continuity": "g3"}]}),
    ];
    for value in cases {
        let error = refused(&mut b.doc, value);
        assert!(error.contains("up to G2"), "{error}");
    }
}

#[test]
fn a_blend_can_be_g3_at_an_end() {
    let (mut b, walls, face, top) = block_and_walls();
    add(
        &mut b.doc,
        json!({"type": "blend_surface",
               "from": {"body": b.body, "edges": [top], "face": format!("F2:end({})", b.region),
                        "continuity": "g3"},
               "to": {"body": walls, "openings": [{"opening": {"faces": [face]}}],
                      "continuity": "g1"}}),
    );
    let specs = b.doc.kernel().specs.borrow().clone();
    assert!(
        specs.contains(
            &"blend_surface(F4: 1 edges, 0 openings, g3 bulge 0, 0 edges, 1 openings, g1 bulge 0)"
                .to_owned()
        ),
        "{specs:?}"
    );
}
