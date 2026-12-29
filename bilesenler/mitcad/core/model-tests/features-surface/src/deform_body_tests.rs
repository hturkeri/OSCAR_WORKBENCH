// SPDX-License-Identifier: MIT
//! Deform Body on the mock kernel: what the kernel is asked for, what is
//! refused, what is saved and how a turned design turns it. The geometry
//! is checked with OCCT by `geometry/tests/test_deform_body.cpp`
//! (`geometry.deform_body`) and `cli.deform_body`.

use serde_json::{Value, json};

use mitcad_model::features::FeatureDef;
use mitcad_model::features::deform_body::DeformShape;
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

fn last(doc: &Document<MockKernel>) -> String {
    let specs = doc.kernel().specs.borrow();
    specs
        .iter()
        .rev()
        .find(|s| s.starts_with("deform_body"))
        .cloned()
        .unwrap_or_default()
}

/// Sketch1 (F1): a 20 x 10 rectangle on XY; Patch1 (F2): it as a surface
/// body of one face; the parameters
/// d = 5 and a = 90 degrees.
fn sheet() -> Document<MockKernel> {
    let mut doc = Document::new(MockKernel::default());
    run(
        &mut doc,
        json!({"cmd": "add_parameter", "name": "d", "value": 5}),
    );
    run(
        &mut doc,
        json!({"cmd": "add_parameter", "name": "a", "expression": "90 deg", "unit": "deg"}),
    );
    run(&mut doc, json!({"cmd": "sketch.create"}));
    run(
        &mut doc,
        json!({"cmd": "sketch.add_rectangle", "sketch": "F1", "corner": [0, 0], "width": 20, "height": 10}),
    );
    add(
        &mut doc,
        json!({"type": "patch", "profiles": [{"sketch": "F1", "region": RECT}]}),
    )
    .unwrap();
    ok(&doc, "F2");
    doc
}

fn deform(shape: Value) -> Value {
    json!({"type": "deform_body", "body": "F2.b0", "shape": shape})
}

fn pull() -> Value {
    deform(json!({"type": "pull", "points": [
        {"point": {"point": [10, 5, 0]}, "offset": [0, 0, 2], "distance": "d", "radius": "2*d"},
        {"point": {"point": [0, 0, 0]}, "offset": [1, 0, 3], "radius": 4, "falloff": "sharp"}]}))
}

#[test]
fn a_pull_moves_points_by_parameters_and_keeps_the_body() {
    let mut doc = sheet();
    add(&mut doc, pull()).unwrap();
    ok(&doc, "F3");
    assert_eq!(doc.feature(uid("F3")).unwrap().name, "DeformBody1");
    assert_eq!(doc.bodies().len(), 1);
    let history = |doc: &Document<MockKernel>| {
        doc.body_shape("F2.b0".parse().unwrap())
            .unwrap()
            .history
            .clone()
    };
    assert!(history(&doc).starts_with("deformed("));
    assert_eq!(
        last(&doc),
        "deform_body(pull 10,5,0 by 0,0,5 within 10 smooth; 0,0,0 by 1,0,3 within 4 sharp)"
    );
    run(
        &mut doc,
        json!({"cmd": "set_parameter", "name": "d", "value": 7}),
    );
    assert!(last(&doc).contains("by 0,0,7 within 14 smooth"));
    doc.undo();
    ok(&doc, "F3");
    run(
        &mut doc,
        json!({"cmd": "set_parameter", "name": "d", "value": 6}),
    );
    assert!(last(&doc).contains("by 0,0,6 within 12 smooth"));
}

#[test]
fn bends_twists_tapers_and_stretches_run_along_an_axis() {
    for (shape, expected) in [
        (
            json!({"type": "bend", "axis": "x", "toward": "z",
                   "angle": "a", "from": 2, "to": "2+2*d"}),
            "bend 1.5707963267948966 toward 0,0,1 along 1,0,0 from 0,0,0 over 2 to 12",
        ),
        (
            json!({"type": "twist", "axis": "x", "angle": 1.5, "smooth": true}),
            "twist 1.5 along 1,0,0 from 0,0,0 smooth",
        ),
        (
            json!({"type": "taper", "axis": "y", "scale": 0.5}),
            "taper 0.5 along 0,1,0 from 0,0,0",
        ),
        (
            json!({"type": "stretch", "axis": {"origin": [1, 2, 3], "direction": [0, 1, 0]}, "scale": 1.25}),
            "stretch 1.25 along 0,1,0 from 1,2,3",
        ),
    ] {
        let mut doc = sheet();
        let mut def = deform(shape);
        def["keep"] = json!([{"low": [0, 0, -1], "high": [2, 10, 1], "transition": "d"}]);
        add(&mut doc, def).unwrap();
        ok(&doc, "F3");
        assert_eq!(
            last(&doc),
            format!("deform_body({expected}, keep 0,0,-1 to 2,10,1 within 5)")
        );
        let text = doc.to_json();
        let mut opened = Document::from_json(&text, MockKernel::default()).unwrap();
        assert_eq!(opened.to_json(), text);
        run(&mut opened, json!({"cmd": "recompute"}));
        ok(&opened, "F3");
    }
}

#[test]
fn defaults_are_not_saved() {
    let mut doc = sheet();
    add(&mut doc, pull()).unwrap();
    add(
        &mut doc,
        deform(json!({"type": "twist", "axis": "x", "angle": 1})),
    )
    .unwrap();
    let def = |feature: &str| saved(&doc, feature);
    let points = def("F3")["shape"]["points"].clone();
    assert!(points[0].get("falloff").is_none(), "{points}");
    assert!(points[1].get("distance").is_none(), "{points}");
    let twist = def("F4");
    assert!(twist.get("keep").is_none(), "{twist}");
    for field in ["from", "to", "smooth"] {
        assert!(twist["shape"].get(field).is_none(), "{field}: {twist}");
    }
}

#[test]
fn deformations_that_cannot_be_are_refused_in_words() {
    let mut doc = sheet();
    let axis = json!("x");
    let mut kept = pull();
    kept["keep"] = json!([{"low": [2, 0, 0], "high": [0, 1, 1], "transition": 1}]);
    let mut hard = pull();
    hard["keep"] = json!([{"low": [0, 0, 0], "high": [1, 1, 1], "transition": 0}]);
    let mut missing = pull();
    missing["body"] = json!("F9.b0");
    let pulled = |point: Value| deform(json!({"type": "pull", "points": [point]}));
    let cases = [
        (
            deform(json!({"type": "pull", "points": []})),
            "no point is pulled",
        ),
        (
            pulled(json!({"point": {"point": [0, 0, 0]}, "offset": [0, 0, 1], "radius": 0})),
            "radius of a pull",
        ),
        (
            pulled(
                json!({"point": {"point": [0, 0, 0]}, "offset": [0, 0, 0], "distance": 2, "radius": 3}),
            ),
            "some length",
        ),
        (
            deform(json!({"type": "twist", "axis": axis, "angle": 0})),
            "must not be zero",
        ),
        (
            deform(json!({"type": "bend", "axis": axis, "toward": "z", "angle": 6.3})),
            "full turn",
        ),
        (
            deform(json!({"type": "taper", "axis": axis, "scale": 0})),
            "greater than zero",
        ),
        (
            deform(json!({"type": "stretch", "axis": axis, "scale": 2, "from": 1})),
            "a start and an end",
        ),
        (
            deform(json!({"type": "stretch", "axis": axis, "scale": 2, "from": 4, "to": 3})),
            "start before its end",
        ),
        (kept, "lower one first"),
        (hard, "transition"),
        (missing, "F9"),
    ];
    for (def, expected) in cases {
        let error = add(&mut doc, def.clone()).expect_err(&def.to_string());
        assert!(error.contains(expected), "{def}: {error}");
    }
}

#[test]
fn a_range_turned_round_by_a_parameter_fails_in_words() {
    let mut doc = sheet();
    add(
        &mut doc,
        deform(json!({"type": "twist", "axis": "x", "angle": 1, "from": 2, "to": "d"})),
    )
    .unwrap();
    ok(&doc, "F3");
    let result = command(
        &mut doc,
        &json!({"cmd": "set_parameter", "name": "d", "value": 1}),
    );
    let message = result.map_or_else(|e| e, |_| failure(&doc, "F3"));
    assert!(message.contains("start before its end"), "{message}");
}

#[test]
fn a_turned_design_turns_offsets_and_kept_boxes() {
    let mut doc = sheet();
    let mut def = pull();
    def["keep"] = json!([{"low": [1, 2, 3], "high": [4, 6, 9], "transition": 2}]);
    add(&mut doc, def).unwrap();
    run(
        &mut doc,
        json!({"cmd": "reorient_design", "axis": "x", "degrees": 90}),
    );
    let FeatureDef::DeformBody(def) = &doc.feature(uid("F3")).unwrap().def else {
        panic!("no Deform Body");
    };
    let DeformShape::Pull { points } = &def.shape else {
        panic!("no pull");
    };
    // A quarter turn about X takes Y to Z and Z to -Y.
    assert_eq!(points[0].offset, [0.0, -2.0, 0.0]);
    assert_eq!(points[1].offset, [1.0, -3.0, 0.0]);
    assert_eq!(def.keep[0].low, [1.0, -9.0, 2.0]);
    assert_eq!(def.keep[0].high, [4.0, -3.0, 6.0]);
    ok(&doc, "F3");
    assert!(last(&doc).contains("10,0,5 by 0,-5,0"), "{}", last(&doc));
}
