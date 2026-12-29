// SPDX-License-Identifier: MIT
//! Ruled Surface's laws, Variable Offset and Section Surface on the mock
//! kernel: what the kernel is asked for, what is refused, what is saved
//! and what a changed parameter changes. The geometry is checked with OCCT
//! by `geometry/tests/test_law_extension.cpp`, `test_variable_offset.cpp`
//! and `test_section_surface.cpp`, and `cli.law_extension`,
//! `cli.variable_offset` and `cli.section_surface`.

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

/// The last description of a kernel call.
fn spec(doc: &Document<MockKernel>, prefix: &str) -> String {
    let specs = doc.kernel().specs.borrow();
    specs
        .iter()
        .rev()
        .find(|s| s.starts_with(prefix))
        .cloned()
        .unwrap_or_default()
}

fn def(doc: &Document<MockKernel>, feature: &str) -> Value {
    let answer = doc
        .query(&json!({"query": "feature", "uid": feature}).to_string())
        .unwrap();
    serde_json::from_str::<Value>(&answer).unwrap()["def"].clone()
}

/// The design saved, opened as saved and recomputed.
fn reopened(doc: &Document<MockKernel>) -> Document<MockKernel> {
    let text = doc.to_json();
    let mut opened = Document::from_json(&text, MockKernel::default()).unwrap();
    assert_eq!(opened.to_json(), text);
    run(&mut opened, json!({"cmd": "recompute"}));
    opened
}

fn faces(doc: &Document<MockKernel>, body: &str) -> Vec<String> {
    let shape = doc.body_shape(body.parse().unwrap()).unwrap();
    shape.faces.iter().map(ToString::to_string).collect()
}

/// The parameter w = 4 mm; Sketch1 (F1): a rectangle; Patch1 (F2): it as a
/// surface body of one face; Sketch2 (F3) with the lines c1 to c5.
fn design() -> Document<MockKernel> {
    let mut doc = Document::new(MockKernel::default());
    run(
        &mut doc,
        json!({"cmd": "add_parameter", "name": "w", "value": "4 mm"}),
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
    let mut entities = Vec::new();
    for i in 0..5 {
        let (start, end) = (format!("p{}", 6 + 2 * i), format!("p{}", 7 + 2 * i));
        entities.push(json!({"id": start, "type": "point", "at": [0, 10 * i]}));
        entities.push(json!({"id": end, "type": "point", "at": [50, 10 * i]}));
        entities
            .push(json!({"id": format!("c{}", i + 1), "type": "line", "start": start, "end": end}));
    }
    add(
        &mut doc,
        json!({"type": "sketch", "plane": "xy", "entities": entities}),
    )
    .unwrap();
    ok(&doc, "F2");
    ok(&doc, "F3");
    doc
}

fn guide(curve: &str) -> Value {
    json!({"sketch": "F3", "curves": [curve]})
}

fn free_edges() -> Value {
    json!([{"opening": {"faces": ["F2:patch"]}}])
}

fn opening_of(doc: &Document<MockKernel>) -> Value {
    let face = faces(doc, "F2.b0").remove(0);
    let mut openings = free_edges();
    openings[0]["opening"]["faces"][0] = json!(face);
    openings
}

fn strip(doc: &Document<MockKernel>) -> Value {
    json!({"type": "ruled_surface", "body": "F2.b0", "openings": opening_of(doc)})
}

fn with(mut def: Value, fields: &Value) -> Value {
    for (name, value) in fields.as_object().unwrap() {
        def[name] = value.clone();
    }
    def
}

#[test]
fn a_ruled_surface_takes_laws_along_its_edges() {
    let mut doc = design();
    let laws = json!({
        "mode": "angle",
        "distance_law": {"points": [{"at": 0, "value": "w"}, {"at": 0.5, "value": "2 * w"},
                                    {"at": 1, "value": 3}], "between": "smooth"},
        "angle_law": {"points": [{"at": 0, "value": "0 deg"}, {"at": 1, "value": "90 deg"}]},
        "reverse_laws": true, "both_sides": true});
    let made = with(strip(&doc), &laws);
    add(&mut doc, made).unwrap();
    ok(&doc, "F4");
    let text = spec(&doc, "ruled_surface");
    assert!(
        text.contains(" distance law 0:4 0.5:8 1:3 smooth angle law 0:0 1:1.57")
            && text.ends_with(" linear reversed both sides)"),
        "{text}"
    );
    // The parameter changed: so is the law.
    run(
        &mut doc,
        json!({"cmd": "set_parameter", "name": "w", "expression": "5 mm"}),
    );
    assert!(spec(&doc, "ruled_surface").contains("0:5 0.5:10 1:3"));
    let saved = def(&doc, "F4");
    assert!(saved.get("distance").is_none() && saved.get("angle").is_none());
    assert!(saved["angle_law"].get("between").is_none());
    let opened = reopened(&doc);
    ok(&opened, "F4");
}

#[test]
fn a_plain_ruled_surface_is_asked_for_and_saved_as_before() {
    let mut doc = design();
    let made = with(strip(&doc), &json!({"distance": 5}));
    add(&mut doc, made).unwrap();
    ok(&doc, "F4");
    assert_eq!(
        spec(&doc, "ruled_surface"),
        "ruled_surface(F4: 0 edges, 1 openings, 5, Normal angle 0 direction None flip false Mitre)"
    );
    let saved = def(&doc, "F4");
    let mut fields: Vec<&str> = saved
        .as_object()
        .unwrap()
        .keys()
        .map(String::as_str)
        .collect();
    fields.sort_unstable();
    assert_eq!(fields, ["body", "distance", "openings", "type"]);
}

#[test]
fn laws_that_cannot_be_are_refused() {
    let mut doc = design();
    let law = json!({"points": [{"at": 0, "value": 1}, {"at": 1, "value": 2}]});
    let cases = [
        (json!({}), "needs its distance"),
        (json!({"distance": 3, "distance_law": law}), "not both"),
        (
            json!({"distance": 3, "angle_law": law}),
            "is for a ruled surface at an angle",
        ),
        (
            json!({"distance": 3, "mode": "angle", "angle": 1, "angle_law": law}),
            "not both",
        ),
        (json!({"distance": 3, "mode": "angle"}), "needs the angle"),
        (
            json!({"distance_law": {"points": [{"at": 0, "value": 1}]}}),
            "two positions or more",
        ),
        (
            json!({"distance_law": {"points": [{"at": 0.4, "value": 1}, {"at": 0.2, "value": 2}]}}),
            "must increase",
        ),
        (
            json!({"distance_law": {"points": [{"at": 0, "value": 1}, {"at": 1, "value": 0}]}}),
            "greater than zero",
        ),
        (
            json!({"distance": 3, "reverse_laws": true}),
            "reverse_laws is for",
        ),
    ];
    for (fields, expected) in cases {
        let value = with(strip(&doc), &fields);
        let error = add(&mut doc, value).expect_err(&fields.to_string());
        assert!(error.contains(expected), "{fields}: {error}");
    }
}

#[test]
fn a_variable_offset_makes_a_new_body() {
    let mut doc = design();
    add(
        &mut doc,
        json!({"type": "variable_offset", "body": "F2.b0",
               "corners": {"u0v0": 1, "u1v0": "w", "u0v1": -2, "u1v1": 0, "between": "smooth"}}),
    )
    .unwrap();
    ok(&doc, "F4");
    assert_eq!(doc.feature(uid("F4")).unwrap().name, "VariableOffset1");
    assert_eq!(
        spec(&doc, "variable_offset"),
        "variable_offset(F4: its face, corners 1 4 -2 0 smooth)"
    );
    assert_eq!(doc.bodies().len(), 2);
    let face = faces(&doc, "F2.b0").remove(0);
    assert_eq!(faces(&doc, "F4.b0"), [format!("F4:offset({face})")]);
    add(
        &mut doc,
        json!({"type": "variable_offset", "body": "F2.b0", "face": face, "along": "v",
               "law": {"points": [{"at": 0.25, "value": "w"}, {"at": 1, "value": 0}]}}),
    )
    .unwrap();
    ok(&doc, "F5");
    assert_eq!(
        spec(&doc, "variable_offset"),
        format!("variable_offset(F5: {face}, along v 0.25:4 1:0 linear)")
    );
    // Neither names what it does not have.
    let saved = def(&doc, "F4");
    assert!(saved.get("law").is_none() && saved.get("along").is_none());
    assert!(def(&doc, "F5").get("corners").is_none());
    run(
        &mut doc,
        json!({"cmd": "set_parameter", "name": "w", "expression": "6 mm"}),
    );
    assert!(spec(&doc, "variable_offset").contains("0.25:6"));
    let opened = reopened(&doc);
    ok(&opened, "F5");
    let corners = json!({"u0v0": 1, "u1v0": 1, "u0v1": 1, "u1v1": 1});
    let law = json!({"points": [{"at": 0, "value": 1}, {"at": 1, "value": 2}]});
    for (fields, expected) in [
        (json!({}), "one of them"),
        (json!({"corners": corners, "law": law}), "one of them"),
        (
            json!({"corners": corners, "along": "v"}),
            "along is for a law",
        ),
        (
            json!({"law": {"points": [{"at": 0, "value": 1}, {"at": 2, "value": 2}]}}),
            "from 0 (the start) to 1",
        ),
    ] {
        let value = with(json!({"type": "variable_offset", "body": "F2.b0"}), &fields);
        let error = add(&mut doc, value).expect_err(&fields.to_string());
        assert!(error.contains(expected), "{fields}: {error}");
    }
}

fn section(shape: &str) -> Value {
    json!({"type": "section_surface", "shape": shape, "spine": guide("c1"),
           "start": guide("c2"), "end": guide("c3")})
}

#[test]
fn a_section_surface_runs_between_guides() {
    let mut doc = design();
    let cases = [
        (section("line"), "line, spine c1, start c2, end c3)"),
        (
            with(section("arc"), &json!({"middle": guide("c4")})),
            "arc, spine c1, start c2, end c3, middle c4)",
        ),
        (
            with(section("arc"), &json!({"radius": "3 * w", "flip": true})),
            "arc, spine c1, start c2, end c3, radius 12 flip true)",
        ),
        (
            with(section("conic"), &json!({"apex": guide("c4"), "rho": 0.4})),
            "conic, spine c1, start c2, end c3, apex c4, rho 0.4)",
        ),
        (
            with(
                section("conic"),
                &json!({"apex": guide("c4"), "shoulder": guide("c5")}),
            ),
            "conic, spine c1, start c2, end c3, apex c4, shoulder c5)",
        ),
    ];
    for (i, (value, expected)) in cases.into_iter().enumerate() {
        let feature = format!("F{}", i + 4);
        add(&mut doc, value).unwrap();
        ok(&doc, &feature);
        assert_eq!(
            spec(&doc, "section_surface"),
            format!("section_surface({feature}: {expected}")
        );
        assert_eq!(
            faces(&doc, &format!("{feature}.b0")),
            [format!("{feature}:section")]
        );
    }
    assert_eq!(doc.feature(uid("F4")).unwrap().name, "SectionSurface1");
    // Rho is a plain number, a radius a length.
    let chain = json!({"body": "F2.b0", "openings": opening_of(&doc)});
    add(
        &mut doc,
        with(section("cubic"), &json!({"start": chain, "end": chain})),
    )
    .unwrap();
    ok(&doc, "F9");
    assert!(spec(&doc, "section_surface").contains("start 0 edges, 1 openings, end 0 edges"));
    let opened = reopened(&doc);
    ok(&opened, "F9");
    let fields = def(&doc, "F4");
    let mut names: Vec<&str> = fields
        .as_object()
        .unwrap()
        .keys()
        .map(String::as_str)
        .collect();
    names.sort_unstable();
    assert_eq!(names, ["end", "shape", "spine", "start", "type"]);
    // A radius that a parameter makes unusable fails later, in words.
    run(
        &mut doc,
        json!({"cmd": "set_parameter", "name": "w", "expression": "-1 mm"}),
    );
    assert!(failure(&doc, "F6").contains("greater than zero"));
}

#[test]
fn sections_that_cannot_be_are_refused() {
    let mut doc = design();
    let fourth = guide("c4");
    let cases = [
        (section("arc"), "a middle guide or a radius"),
        (
            with(section("arc"), &json!({"middle": fourth, "radius": 3})),
            "one of them",
        ),
        (
            with(section("arc"), &json!({"middle": fourth, "flip": true})),
            "flip chooses",
        ),
        (
            with(section("arc"), &json!({"radius": 0})),
            "greater than zero",
        ),
        (
            with(section("line"), &json!({"radius": 3})),
            "for arc sections",
        ),
        (
            with(section("line"), &json!({"rho": 0.5})),
            "for conic sections",
        ),
        (with(section("conic"), &json!({"rho": 0.5})), "need two of"),
        (
            with(section("conic"), &json!({"apex": fourth, "rho": 1})),
            "between 0 and 1",
        ),
        (section("cubic"), "leave faces"),
        (
            with(section("line"), &json!({"start": {"point": [0, 0, 0]}})),
            "the start guide is curves or edges",
        ),
        (
            with(
                section("line"),
                &json!({"end": {"sketch": "F3", "curves": ["c3"], "continuity": "g1"}}),
            ),
            "the end guide has no continuity",
        ),
        (
            with(
                section("line"),
                &json!({"spine": {"sketch": "F9", "curves": ["c1"]}}),
            ),
            "F9",
        ),
    ];
    for (value, expected) in cases {
        let error = add(&mut doc, value.clone()).expect_err(&value.to_string());
        assert!(error.contains(expected), "{value}: {error}");
    }
}

/// Turning the design's axes turns the points that pick free edges.
#[test]
fn a_turned_design_turns_the_points_that_pick_edges() {
    let mut doc = design();
    let mut openings = opening_of(&doc);
    openings[0]["at"] = json!([[10.0, 0.0, 5.0]]);
    add(
        &mut doc,
        with(
            section("line"),
            &json!({"start": {"body": "F2.b0", "openings": openings}}),
        ),
    )
    .unwrap();
    ok(&doc, "F4");
    run(
        &mut doc,
        json!({"cmd": "reorient_design", "axis": "x", "degrees": 90}),
    );
    // A quarter turn about X takes Y to Z and Z to -Y.
    assert_eq!(
        def(&doc, "F4")["start"]["openings"][0]["at"],
        json!([[10.0, -5.0, 0.0]])
    );
}
