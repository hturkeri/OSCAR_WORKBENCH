// SPDX-License-Identifier: MIT
//! Face Blend on the mock kernel: what the kernel is asked for, which
//! bodies are made, cut and consumed, what is refused and what is saved.
//! The geometry is checked with OCCT by `geometry/tests/test_face_blend.cpp`
//! (`geometry.face_blend`) and `cli.face_blend`.

use serde_json::{Value, json};

use mitcad_model::ids::FeatureUid;
use mitcad_model::testing::MockKernel;
use mitcad_model::{Document, FeatureStatus};
use mitcad_model_api::DocumentApi;

const RECT: &str = "r{c1[c4,c2],c2[c1,c3],c3[c2,c4],c4[c3,c1]}";

fn command(doc: &mut Document<MockKernel>, value: &Value) -> Result<Value, String> {
    doc.command(&value.to_string())
        .map(|result| serde_json::from_str(&result).unwrap())
        .map_err(|e| e.to_string())
}

fn run(doc: &mut Document<MockKernel>, value: Value) -> Value {
    command(doc, &value).unwrap_or_else(|e| panic!("{value}: {e}"))
}

fn add(doc: &mut Document<MockKernel>, def: Value) -> Result<Value, String> {
    command(doc, &json!({"cmd": "add_feature", "def": def}))
}

fn query(doc: &Document<MockKernel>, value: &Value) -> Result<Value, String> {
    doc.query(&value.to_string())
        .map(|result| serde_json::from_str(&result).unwrap())
        .map_err(|e| e.to_string())
}

/// The definition as it is saved.
fn saved(doc: &Document<MockKernel>, feature: &str) -> Value {
    query(doc, &json!({"query": "feature", "uid": feature})).unwrap()["def"].clone()
}

fn uid(text: &str) -> FeatureUid {
    text.parse().unwrap()
}

fn ok(doc: &Document<MockKernel>, feature: &str) {
    let status = doc.status(uid(feature)).cloned().expect("recomputed");
    assert!(status.is_ok(), "{feature}: {status:?}");
}

fn failure(doc: &Document<MockKernel>, feature: &str) -> String {
    match doc.status(uid(feature)).cloned().expect("recomputed") {
        FeatureStatus::Failed(message) => message.agent_text().to_owned(),
        other => panic!("{feature} did not fail: {other:?}"),
    }
}

fn last_blend(doc: &Document<MockKernel>) -> String {
    let specs = doc.kernel().specs.borrow();
    specs
        .iter()
        .rev()
        .find(|s| s.starts_with("face_blend"))
        .cloned()
        .unwrap_or_default()
}

fn face(doc: &Document<MockKernel>, body: &str) -> String {
    doc.body_shape(body.parse().unwrap()).unwrap().faces[0].to_string()
}

/// Two surface bodies of one face each, F2.b0 and F4.b0; r = 3.
fn two_sheets() -> Document<MockKernel> {
    let mut doc = Document::new(MockKernel::default());
    run(
        &mut doc,
        json!({"cmd": "add_parameter", "name": "r", "value": 3}),
    );
    for (plane, sketch, patch) in [("xy", "F1", "F2"), ("xz", "F3", "F4")] {
        run(&mut doc, json!({"cmd": "sketch.create", "plane": plane}));
        run(
            &mut doc,
            json!({"cmd": "sketch.add_rectangle", "sketch": sketch, "corner": [0, 0], "width": 20, "height": 10}),
        );
        add(
            &mut doc,
            json!({"type": "patch", "profiles": [{"sketch": sketch, "region": RECT}]}),
        )
        .unwrap();
        ok(&doc, patch);
    }
    doc
}

fn blend(doc: &Document<MockKernel>) -> Value {
    json!({"type": "face_blend",
           "first": {"body": "F2.b0", "faces": [face(doc, "F2.b0")]},
           "second": {"body": "F4.b0", "faces": [face(doc, "F4.b0")]},
           "radius": "r"})
}

#[test]
fn a_blend_alone_is_a_new_body_beside_the_untouched_ones() {
    let mut doc = two_sheets();
    let (a, b) = (face(&doc, "F2.b0"), face(&doc, "F4.b0"));
    let def = blend(&doc);
    add(&mut doc, def).unwrap();
    ok(&doc, "F5");
    assert_eq!(doc.feature(uid("F5")).unwrap().name, "FaceBlend1");
    assert_eq!(doc.bodies().len(), 3);
    assert_eq!(
        last_blend(&doc),
        format!("face_blend({a} auto, {b} auto, radius 3 at 0)")
    );
    assert_eq!(face(&doc, "F5.b0"), "F5:blend");
    let history = |body: &str| {
        doc.body_shape(body.parse().unwrap())
            .unwrap()
            .history
            .clone()
    };
    assert!(history("F2.b0").starts_with("patch"));
    assert!(history("F4.b0").starts_with("patch"));
}

#[test]
fn trimming_cuts_both_bodies_and_stitching_makes_them_one() {
    let mut doc = two_sheets();
    let mut def = blend(&doc);
    def["trim"] = json!(true);
    add(&mut doc, def.clone()).unwrap();
    ok(&doc, "F5");
    assert_eq!(doc.bodies().len(), 3);
    for body in ["F2.b0", "F4.b0"] {
        let shape = doc.body_shape(body.parse().unwrap()).unwrap();
        assert!(shape.history.starts_with("trimmed("), "{}", shape.history);
    }
    def["stitch"] = json!(true);
    run(
        &mut doc,
        json!({"cmd": "edit_feature", "uid": "F5", "def": def}),
    );
    ok(&doc, "F5");
    assert_eq!(doc.bodies().len(), 1);
    let shape = doc.body_shape("F2.b0".parse().unwrap()).unwrap();
    assert!(shape.history.starts_with("blended("), "{}", shape.history);
    assert_eq!(shape.faces.len(), 3);
    doc.undo();
    assert_eq!(doc.bodies().len(), 3);
}

#[test]
fn two_faces_of_one_body_are_told_to_the_kernel_as_such() {
    let mut doc = two_sheets();
    let mut def = blend(&doc);
    def["trim"] = json!(true);
    def["stitch"] = json!(true);
    add(&mut doc, def).unwrap();
    let faces = doc
        .body_shape("F2.b0".parse().unwrap())
        .unwrap()
        .faces
        .clone();
    let def = json!({"type": "face_blend",
        "first": {"body": "F2.b0", "faces": [faces[0].to_string()], "side": "front"},
        "second": {"body": "F2.b0", "faces": [faces[1].to_string()], "side": "back"},
        "radius": 1, "trim": true});
    add(&mut doc, def).unwrap();
    ok(&doc, "F6");
    let asked = last_blend(&doc);
    assert!(
        asked.contains("front") && asked.contains("back") && asked.contains("one body trim"),
        "{asked}"
    );
    assert_eq!(doc.bodies().len(), 2);
}

#[test]
fn a_radius_law_follows_parameters_and_is_saved_without_defaults() {
    let mut doc = two_sheets();
    let mut def = blend(&doc);
    def.as_object_mut().unwrap().remove("radius");
    def["law"] = json!([{"position": 0, "radius": "r"}, {"position": 0.4, "radius": 5}, {"position": 1, "radius": "2*r"}]);
    def["smooth"] = json!(true);
    def["reverse"] = json!(true);
    def["rho"] = json!(0.4);
    add(&mut doc, def).unwrap();
    ok(&doc, "F5");
    assert!(
        last_blend(&doc).ends_with("radius 3 at 0 5 at 0.4 6 at 1 smooth reverse rho 0.4)"),
        "{}",
        last_blend(&doc)
    );
    run(
        &mut doc,
        json!({"cmd": "set_parameter", "name": "r", "value": 4}),
    );
    ok(&doc, "F5");
    assert!(last_blend(&doc).contains("radius 4 at 0 5 at 0.4 8 at 1"));
    let saved = saved(&doc, "F5");
    for field in ["radius", "trim", "stitch"] {
        assert!(saved.get(field).is_none(), "{field}: {saved}");
    }
    assert!(saved["first"].get("side").is_none(), "{saved}");
    let text = doc.to_json();
    let mut opened = Document::from_json(&text, MockKernel::default()).unwrap();
    assert_eq!(opened.to_json(), text);
    run(&mut opened, json!({"cmd": "recompute"}));
    ok(&opened, "F5");
    // A radius that falls to nothing is told, not taken.
    let result = command(
        &mut doc,
        &json!({"cmd": "set_parameter", "name": "r", "value": 0}),
    );
    let message = result.map_or_else(|e| e, |_| failure(&doc, "F5"));
    assert!(message.contains("greater than zero"), "{message}");
}

#[test]
fn blends_that_cannot_be_are_refused_in_words() {
    let mut doc = two_sheets();
    let def = blend(&doc);
    let with = |changes: &[(&str, Value)]| {
        let mut def = def.clone();
        for (field, value) in changes {
            if value.is_null() {
                def.as_object_mut().unwrap().remove(*field);
            } else {
                def[*field] = value.clone();
            }
        }
        def
    };
    let law = |positions: &[f64]| {
        Value::from(
            positions
                .iter()
                .map(|p| json!({"position": p, "radius": 2}))
                .collect::<Vec<_>>(),
        )
    };
    let cases = [
        (with(&[("radius", Value::Null)]), "no radius"),
        (with(&[("law", law(&[0.0, 1.0]))]), "not both"),
        (
            with(&[("radius", Value::Null), ("law", law(&[0.0]))]),
            "two radii",
        ),
        (
            with(&[("radius", Value::Null), ("law", law(&[0.0, 1.5]))]),
            "between 0 and 1",
        ),
        (
            with(&[("radius", Value::Null), ("law", law(&[0.6, 0.2]))]),
            "must rise",
        ),
        (with(&[("radius", json!(-1))]), "greater than zero"),
        (with(&[("rho", json!(1))]), "between 0 and 1"),
        (with(&[("stitch", json!(true))]), "must be trimmed"),
        (with(&[("second", def["first"].clone())]), "both sides"),
        (
            with(&[("first", json!({"body": "F2.b0", "faces": []}))]),
            "first side",
        ),
        (
            with(&[(
                "first",
                json!({"body": "F9.b0", "faces": [def["first"]["faces"][0]]}),
            )]),
            "F9",
        ),
    ];
    for (def, expected) in cases {
        let error = add(&mut doc, def.clone()).expect_err(&def.to_string());
        assert!(error.contains(expected), "{def}: {error}");
    }
}
