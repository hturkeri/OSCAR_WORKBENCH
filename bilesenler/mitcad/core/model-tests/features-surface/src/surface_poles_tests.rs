// SPDX-License-Identifier: MIT
//! Edit Surface, Rebuild Surface and the `surface_poles` query on the mock
//! kernel: what the kernel is asked for, what is refused, what is saved
//! and how a turned design turns the moves. A mock face has a flat net of
//! 4 by 4 control points 10 mm apart. The geometry is checked with OCCT by
//! `geometry/tests/test_surface_poles.cpp` (`geometry.surface_poles`) and
//! `cli.edit_surface` and `cli.rebuild_surface`.

use serde_json::{Value, json};

use mitcad_model::features::FeatureDef;
use mitcad_model::ids::{BodyUid, FeatureUid};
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

fn uid(text: &str) -> FeatureUid {
    text.parse().unwrap()
}

fn failure(doc: &Document<MockKernel>, feature: &str) -> String {
    match doc.status(uid(feature)).cloned().expect("recomputed") {
        FeatureStatus::Failed(message) => message.agent_text().to_owned(),
        other => panic!("{feature} did not fail: {other:?}"),
    }
}

fn ok(doc: &Document<MockKernel>, feature: &str) {
    let status = doc.status(uid(feature)).cloned().expect("recomputed");
    assert!(status.is_ok(), "{feature}: {status:?}");
}

fn spec(doc: &Document<MockKernel>, prefix: &str) -> String {
    let specs = doc.kernel().specs.borrow();
    specs
        .iter()
        .rev()
        .find(|s| s.starts_with(prefix))
        .cloned()
        .unwrap_or_default()
}

/// Sketch1 (F1): a 20 x 10 rectangle on XY; Patch1 (F2): it as a surface
/// body of one face; the parameter t = 0.6.
fn sheet() -> Document<MockKernel> {
    let mut doc = Document::new(MockKernel::default());
    run(
        &mut doc,
        json!({"cmd": "add_parameter", "name": "t", "value": 0.6}),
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

fn edit() -> Value {
    json!({"type": "edit_surface", "body": "F2.b0", "net": [4, 4],
           "moves": [{"u": 1, "v": 2, "offset": [0, 0, 5]},
                     {"v": 3, "offset": [1, 0, -2], "radius": 15, "falloff": "linear"}],
           "locks": {"u_start": "g1", "v_start": "g0"}})
}

#[test]
fn an_edit_moves_control_points_and_keeps_the_body() {
    let mut doc = sheet();
    add(&mut doc, edit()).unwrap();
    ok(&doc, "F3");
    assert_eq!(doc.feature(uid("F3")).unwrap().name, "EditSurface1");
    let body: BodyUid = "F2.b0".parse().unwrap();
    let shape = doc.body_shape(body).unwrap();
    assert!(shape.history.starts_with("edited("), "{}", shape.history);
    assert_eq!(shape.faces.len(), 1);
    assert_eq!(doc.bodies().len(), 1);
    assert_eq!(
        spec(&doc, "edit_surface"),
        "edit_surface(its face, 1,2 by 0,0,5 within 0 Smooth; *,3 by 1,0,-2 within 15 Linear, \
         locks g1 free g0 free)"
    );
    // Undone, the face is as it was; made again, the same.
    doc.undo();
    assert!(doc.body_shape(body).unwrap().history.starts_with("patch"));
    doc.redo();
    ok(&doc, "F3");
}

#[test]
fn defaults_are_not_saved_and_a_design_opens_as_saved() {
    let mut doc = sheet();
    add(&mut doc, edit()).unwrap();
    add(
        &mut doc,
        json!({"type": "rebuild_surface", "body": "F2.b0", "u_degree": 5, "tolerance": "t"}),
    )
    .unwrap();
    ok(&doc, "F4");
    let def = |feature: &str| {
        query(&doc, &json!({"query": "feature", "uid": feature})).unwrap()["def"].clone()
    };
    let saved = def("F3");
    assert_eq!(
        saved["moves"][0],
        json!({"u": 1, "v": 2, "offset": [0.0, 0.0, 5.0]})
    );
    assert_eq!(saved["locks"], json!({"u_start": "g1", "v_start": "g0"}));
    assert!(saved.get("rebuild").is_none() && saved.get("face").is_none());
    let rebuilt = def("F4");
    for field in ["face", "v_degree", "u_patches", "v_patches", "borders"] {
        assert!(rebuilt.get(field).is_none(), "{field}: {rebuilt}");
    }
    let text = doc.to_json();
    let mut opened = Document::from_json(&text, MockKernel::default()).unwrap();
    assert_eq!(opened.to_json(), text);
    opened
        .command(&json!({"cmd": "recompute"}).to_string())
        .unwrap();
    ok(&opened, "F3");
    ok(&opened, "F4");
}

#[test]
fn edits_that_cannot_be_are_refused() {
    let mut doc = sheet();
    let with = |field: &str, value: Value| {
        let mut def = edit();
        def[field] = value;
        def
    };
    let cases = [
        (with("moves", json!([])), "no control point is moved"),
        (
            with("moves", json!([{"offset": [0, 0, 1]}])),
            "names the control point's u and v",
        ),
        (
            with("moves", json!([{"u": 4, "offset": [0, 0, 1]}])),
            "4 control points in U",
        ),
        (
            with(
                "moves",
                json!([{"u": 1, "offset": [0, 0, 1], "radius": -1}]),
            ),
            "0 or more",
        ),
        (with("rebuild", json!({"u_degree": 10})), "from 1 to 9"),
        (with("body", json!("F9.b0")), "F9"),
    ];
    for (def, expected) in cases {
        let error = add(&mut doc, def.clone()).expect_err(&def.to_string());
        assert!(error.contains(expected), "{def}: {error}");
    }
    // A net of another size is found out when it is computed.
    add(&mut doc, with("net", json!([4, 6]))).unwrap();
    let message = failure(&doc, "F3");
    assert!(message.contains("4 by 4 control points"), "{message}");
}

#[test]
fn an_edit_fails_in_words_when_the_net_before_it_changes_size() {
    let mut doc = sheet();
    add(&mut doc, edit()).unwrap();
    ok(&doc, "F3");
    let mut def = edit();
    def["rebuild"] = json!({"u_patches": 3});
    let made = command(
        &mut doc,
        &json!({"cmd": "edit_feature", "uid": "F3", "def": def}),
    );
    made.unwrap();
    assert!(failure(&doc, "F3").contains("the moves were made on 4 by 4"));
}

/// Three patches of degree 3 one way and five of degree 1 make nets of six
/// control points: the size alone does not tell them apart.
#[test]
fn moves_saved_with_degree_and_patches_fail_on_a_net_of_the_same_size() {
    let mut doc = sheet();
    let mut def = edit();
    def["rebuild"] = json!({"u_degree": 3, "u_patches": 3});
    def["net"] = json!([6, 4]);
    def["degree"] = json!([3, 3]);
    def["patches"] = json!([3, 1]);
    def["locks"] = json!({"u_start": "g1", "trims": true});
    add(&mut doc, def.clone()).unwrap();
    ok(&doc, "F3");
    assert!(spec(&doc, "edit_surface").ends_with("locks g1 free free free trims)"));
    let saved = query(&doc, &json!({"query": "feature", "uid": "F3"})).unwrap()["def"].clone();
    assert_eq!(saved["degree"], json!([3, 3]));
    assert_eq!(saved["patches"], json!([3, 1]));
    assert_eq!(saved["locks"], json!({"u_start": "g1", "trims": true}));
    let text = doc.to_json();
    assert_eq!(
        Document::from_json(&text, MockKernel::default())
            .unwrap()
            .to_json(),
        text
    );
    let edited = |doc: &mut Document<MockKernel>, def: &Value| {
        let edit = json!({"cmd": "edit_feature", "uid": "F3", "def": def});
        command(doc, &edit).unwrap();
    };
    def["rebuild"] = json!({"u_degree": 5, "u_patches": 1});
    edited(&mut doc, &def);
    assert!(failure(&doc, "F3").contains("degree 5 by 3 now"));
    // Without them, as designs saved before have it, the size decides.
    let fields = def.as_object_mut().unwrap();
    fields.remove("degree");
    fields.remove("patches");
    edited(&mut doc, &def);
    ok(&doc, "F3");
}

#[test]
fn a_rebuild_tells_how_far_the_face_went() {
    let mut doc = sheet();
    let value = json!({"type": "rebuild_surface", "body": "F2.b0", "u_degree": 5, "v_patches": 4,
                       "borders": "g1", "tolerance": "t"});
    add(&mut doc, value.clone()).unwrap();
    ok(&doc, "F3");
    assert_eq!(doc.feature(uid("F3")).unwrap().name, "RebuildSurface1");
    assert_eq!(
        spec(&doc, "rebuild_surface"),
        "rebuild_surface(its face, degrees 5 own, patches own 4, borders g1, 0.6)"
    );
    let infos = doc.infos(uid("F3")).join(
        "
",
    );
    assert!(
        infos.contains("6 by 7 control points and lies at most 0.500 mm"),
        "{infos}"
    );
    // The tolerance is a parameter: too tight a one refuses the fit.
    run(
        &mut doc,
        json!({"cmd": "set_parameter", "name": "t", "value": 0.1}),
    );
    assert!(failure(&doc, "F3").contains("lies 0.5 mm from the face"));
    for (field, wrong, expected) in [
        ("u_degree", json!(0), "U degree"),
        ("v_patches", json!(101), "V patches"),
        ("tolerance", json!(0), "greater than zero"),
    ] {
        let mut def = value.clone();
        def[field] = wrong;
        let error = add(&mut doc, def).unwrap_err();
        assert!(error.contains(expected), "{error}");
    }
}

#[test]
fn a_named_face_is_edited_and_a_missing_one_told() {
    let mut doc = sheet();
    let face = doc.body_shape("F2.b0".parse().unwrap()).unwrap().faces[0].to_string();
    let mut def = edit();
    def["face"] = json!(face);
    add(&mut doc, def).unwrap();
    ok(&doc, "F3");
    assert!(spec(&doc, "edit_surface").contains(&face));
}

#[test]
fn the_query_reads_the_net_and_what_the_moves_do() {
    let mut doc = sheet();
    let net = query(&doc, &json!({"query": "surface_poles", "body": "F2.b0"})).unwrap();
    assert_eq!(net["degree"], json!([3, 3]));
    assert_eq!(net["net"], json!([4, 4]));
    assert_eq!(net["poles"][2][1], json!([20.0, 10.0, 0.0]));
    assert_eq!(net["poles"].as_array().unwrap().len(), 4);
    assert_eq!(net["knots"][0], json!([0.0, 1.0]));
    assert!(net.get("moved").is_none());
    // The feature's own, before it and after it.
    add(&mut doc, edit()).unwrap();
    let own = query(&doc, &json!({"query": "surface_poles", "feature": "F3"})).unwrap();
    assert_eq!(own["body"], json!("F2.b0"));
    assert_eq!(own["poles"][1][2], json!([10.0, 20.0, 0.0]));
    assert_eq!(own["moved"][1][2], json!([10.0, 20.0, 5.0]));
    // As a panel asks while it is edited.
    let asked = query(
        &doc,
        &json!({"query": "surface_poles", "body": "F2.b0", "before": "F3",
                "rebuild": {"u_patches": 2}, "net": [5, 4],
                "moves": [{"u": 4, "offset": [0, 0, 1]}]}),
    )
    .unwrap();
    assert_eq!(asked["patches"], json!([2, 1]));
    assert_eq!(asked["moved"][4][0], json!([40.0, 0.0, 1.0]));
    for (value, expected) in [
        (json!({"query": "surface_poles"}), "body names"),
        (
            json!({"query": "surface_poles", "body": "F9.b0"}),
            "does not exist",
        ),
        (
            json!({"query": "surface_poles", "feature": "F2"}),
            "is no Edit Surface",
        ),
        (
            json!({"query": "surface_poles", "feature": "F3", "body": "F2.b0"}),
            "give it alone",
        ),
        (
            json!({"query": "surface_poles", "body": "F2.b0",
                   "moves": [{"u": 0, "offset": [0, 0, 1]}]}),
            "net gives",
        ),
    ] {
        let error = query(&doc, &value).unwrap_err();
        assert!(error.contains(expected), "{value}: {error}");
    }
}

#[test]
fn a_turned_design_turns_the_moves() {
    let mut doc = sheet();
    add(&mut doc, edit()).unwrap();
    run(
        &mut doc,
        json!({"cmd": "reorient_design", "axis": "x", "degrees": 90}),
    );
    let FeatureDef::EditSurface(def) = &doc.feature(uid("F3")).unwrap().def else {
        panic!("no Edit Surface");
    };
    // A quarter turn about X takes Y to Z and Z to -Y.
    assert_eq!(def.moves[0].offset, [0.0, -5.0, 0.0]);
    assert_eq!(def.moves[1].offset, [1.0, 2.0, 0.0]);
}
