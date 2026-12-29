// SPDX-License-Identifier: MIT
//! Highlight Lines, Section Curvature and Surface Deviation with the mock
//! kernel: their defaults and names, refused settings, saved and read back
//! as they were, a body gone and back, and the `surface_analysis` and
//! `surface_deviation` queries' numbers on boxes.

use serde_json::{Value, json};

use mitcad_model::Document;
use mitcad_model::testing::MockKernel;
use mitcad_model_api::DocumentApi;

const R: &str = "r{c1[c4,c2],c2[c1,c3],c3[c2,c4],c4[c3,c1]}";
const TOL: f64 = 1e-9;

fn command(doc: &mut Document<MockKernel>, command: Value) -> Value {
    let result = doc
        .command(&command.to_string())
        .unwrap_or_else(|e| panic!("{command}: {e}"));
    serde_json::from_str(&result).unwrap()
}

fn refused(doc: &mut Document<MockKernel>, def: Value) -> String {
    let command = json!({"cmd": "add_analysis", "def": def});
    match doc.command(&command.to_string()) {
        Ok(result) => panic!("{command} was accepted: {result}"),
        Err(e) => e.to_string(),
    }
}

fn query(doc: &Document<MockKernel>, query: Value) -> Value {
    let answer = doc
        .query(&query.to_string())
        .unwrap_or_else(|e| panic!("{query}: {e}"));
    serde_json::from_str(&answer).unwrap()
}

fn analysed(doc: &Document<MockKernel>, analysis: Value) -> Value {
    query(
        doc,
        json!({"query": "surface_analysis", "analysis": analysis}),
    )
}

fn analyses(doc: &Document<MockKernel>) -> Vec<Value> {
    query(doc, json!({"query": "analyses"}))
        .as_array()
        .unwrap()
        .clone()
}

#[track_caller]
fn close(value: &Value, expected: f64) {
    assert!(
        value.as_f64().is_some_and(|v| (v - expected).abs() <= TOL),
        "{value} is not {expected}"
    );
}

/// Two blocks on XY: 40 x 20 x 10 (F2.b0) and 40 x 20 x 9 (F4.b0).
fn blocks() -> Document<MockKernel> {
    let mut doc = Document::new(MockKernel::default());
    for (sketch, height) in [("F1", 10.0), ("F3", 9.0)] {
        command(
            &mut doc,
            json!([
                {"cmd": "sketch.create"},
                {"cmd": "sketch.add_rectangle", "sketch": sketch, "corner": [0, 0], "width": 40, "height": 20},
                {"cmd": "add_feature", "def": {"type": "extrude", "profiles": [{"sketch": sketch, "region": R}],
                  "extent": {"type": "distance", "distance": height}, "operation": "new_body"}},
            ]),
        );
    }
    doc
}

fn top() -> Value {
    json!({"body": "F2.b0", "face": format!("F2:end({R})")})
}

fn saved(doc: &Document<MockKernel>) -> Value {
    serde_json::from_str(&doc.to_json()).unwrap()
}

#[test]
fn they_take_their_defaults_and_names() {
    let mut doc = blocks();
    for (def, name) in [
        (
            json!({"type": "highlight", "bodies": ["F2.b0"]}),
            "Highlight1",
        ),
        (
            json!({"type": "section_curvature", "bodies": ["F2.b0"], "direction": "x"}),
            "SectionCurvature1",
        ),
        (
            json!({"type": "surface_deviation", "bodies": ["F2.b0"], "against": "F4.b0"}),
            "SurfaceDeviation1",
        ),
    ] {
        let added = command(&mut doc, json!({"cmd": "add_analysis", "def": def}));
        assert_eq!(added["name"], name);
        assert_eq!(added["recomputed"], 0, "an analysis changes no geometry");
    }
    let all = analyses(&doc);
    let shown: Vec<bool> = all.iter().map(|a| a["visible"] == true).collect();
    assert_eq!(shown, [false, false, true]);
    assert_eq!(all[0]["count"], 12);
    assert_eq!(all[0]["resolved_direction"], json!([0.0, 0.0, 1.0]));
    for key in ["spacing", "distance", "width", "angle", "faces", "error"] {
        assert!(all[0].get(key).is_none(), "{key}: {}", all[0]);
    }
    assert_eq!(all[1]["count"], 5);
    assert_eq!(all[1]["resolved_direction"], json!([1.0, 0.0, 0.0]));
    assert!(all[1].get("teeth").is_none(), "{}", all[1]);
    assert_eq!(all[2]["tolerance"], 0.1);
    for key in ["bands", "limit", "spacing", "accuracy", "against_faces"] {
        assert!(all[2].get(key).is_none(), "{key}: {}", all[2]);
    }
}

#[test]
fn wrong_settings_are_refused_in_words() {
    let mut doc = blocks();
    let deviation = |more: Value| {
        let mut def = json!({"type": "surface_deviation", "bodies": ["F2.b0"], "against": "F4.b0"});
        def.as_object_mut()
            .unwrap()
            .extend(more.as_object().unwrap().clone());
        def
    };
    for (def, words) in [
        (json!({"type": "highlight"}), "needs a body or a face"),
        (
            json!({"type": "highlight", "bodies": ["F2.b0"], "count": 0}),
            "must be from 1 to 100",
        ),
        (
            json!({"type": "highlight", "bodies": ["F2.b0"], "spacing": -1}),
            "the spacing must be greater than zero",
        ),
        (
            json!({"type": "highlight", "bodies": ["F2.b0"], "spacing": 2, "width": 2}),
            "less than the spacing",
        ),
        (
            json!({"type": "section_curvature", "bodies": ["F2.b0"], "count": 101}),
            "must be from 1 to 100",
        ),
        (
            json!({"type": "section_curvature", "bodies": ["F2.b0"], "teeth": 1}),
            "teeth",
        ),
        (
            json!({"type": "section_curvature", "bodies": ["F2.b0"], "size": 0}),
            "the scale must be greater than zero",
        ),
        (deviation(json!({"tolerance": 0})), "the tolerance must be"),
        (deviation(json!({"bands": [0.2, -1]})), "the bands must be"),
        (
            deviation(json!({"against": "F2.b0"})),
            "cannot be measured against itself",
        ),
        (
            deviation(json!({"against_faces": [top()]})),
            "faces of the body measured against",
        ),
        (deviation(json!({"against": "F9.b0"})), "does not exist"),
    ] {
        let error = refused(&mut doc, def.clone());
        assert!(error.contains(words), "{def}: {error}");
    }
    assert!(analyses(&doc).is_empty());
    // The query refuses the same.
    let error = doc
        .query(
            &json!({"query": "surface_deviation", "bodies": ["F2.b0"], "against": "F2.b0"})
                .to_string(),
        )
        .unwrap_err();
    assert!(error.to_string().contains("against itself"), "{error}");
    // Bands wider than the spacing the bodies give.
    let error = doc
        .query(
            &json!({"query": "surface_analysis", "analysis":
            {"type": "highlight", "bodies": ["F2.b0"], "count": 20, "width": 5}})
            .to_string(),
        )
        .unwrap_err();
    assert!(
        error.to_string().contains("less than the spacing"),
        "{error}"
    );
}

#[test]
fn they_are_saved_and_read_back_as_they_were() {
    let mut doc = blocks();
    for def in [
        json!({"type": "highlight", "bodies": ["F2.b0"], "angle": 30.0, "count": 8, "spacing": 4.0,
               "distance": 100.0, "width": 1.0, "direction": "y"}),
        json!({"type": "section_curvature", "bodies": [], "faces": [top()], "count": 3, "spacing": 5.0,
               "start": -2.0, "teeth": 80, "size": 0.5, "direction": "x"}),
        json!({"type": "surface_deviation", "bodies": ["F2.b0"], "against": "F4.b0",
               "against_faces": [{"body": "F4.b0", "face": format!("F4:end({R})")}], "tolerance": 0.2,
               "bands": [0.5, 1.0], "limit": 2.0, "spacing": 1.0, "accuracy": 0.01}),
    ] {
        command(&mut doc, json!({"cmd": "add_analysis", "def": def}));
    }
    let file = saved(&doc);
    let mut read = Document::from_json(&doc.to_json(), MockKernel::default()).unwrap();
    command(&mut read, json!({"cmd": "recompute"}));
    assert_eq!(saved(&read)["analyses"], file["analyses"]);
    assert_eq!(analyses(&read), analyses(&doc));
    // One edited, then taken back.
    let before = analyses(&doc);
    command(
        &mut doc,
        json!({"cmd": "edit_analysis", "name": "Highlight1", "def":
            {"type": "highlight", "bodies": ["F2.b0"], "count": 3}}),
    );
    assert_eq!(analyses(&doc)[0]["count"], 3);
    doc.undo().unwrap();
    assert_eq!(analyses(&doc), before);
}

#[test]
fn highlight_lines_lie_under_the_lights() {
    let doc = blocks();
    let analysis = json!({"type": "highlight", "bodies": [], "faces": [top()], "count": 4});
    let answer = analysed(&doc, analysis.clone());
    // Lights along X over y 2.5, 7.5, 12.5, 17.5, the diagonal above.
    close(&answer["spacing"], 5.0);
    close(&answer["width"], 2.5);
    let diagonal = 2100.0f64.sqrt();
    close(&answer["distance"], diagonal);
    close(&answer["center"][2], 5.0 + diagonal);
    close(&answer["dark_area"], 400.0);
    close(&answer["light_area"], 400.0);
    assert_eq!(answer["curves"], 4);
    let curves = answer["bodies"][0]["curves"].as_array().unwrap();
    for (i, curve) in curves.iter().enumerate() {
        assert_eq!(curve["line"], i);
        close(&curve["points"][1], 2.5 + 5.0 * i as f64);
        close(&curve["points"][2], 10.0);
    }
    // Turned by 90°: along Y, over the 40 mm.
    let mut turned = analysis;
    turned["angle"] = json!(90);
    let answer = analysed(&doc, turned);
    close(&answer["spacing"], 10.0);
    close(&answer["dark_area"], 400.0);
    // Without the geometry the numbers stay.
    let numbers = query(
        &doc,
        json!({"query": "surface_analysis", "geometry": false,
               "analysis": {"type": "highlight", "faces": [top()]}}),
    );
    assert!(numbers["bodies"][0].get("curves").is_none());
    assert_eq!(numbers["curves"], 12);
}

#[test]
fn sections_are_spread_over_the_bodies_or_start_where_told() {
    let doc = blocks();
    let answer = analysed(
        &doc,
        json!({"type": "section_curvature", "bodies": ["F2.b0"], "direction": "x", "count": 4}),
    );
    assert_eq!(answer["places"], json!([5.0, 15.0, 25.0, 35.0]));
    // Four sides cut by each plane, 60 mm round; straight: no comb.
    assert_eq!(answer["curves"], 16);
    close(&answer["length"], 240.0);
    assert_eq!(answer["largest"], 0.0);
    assert_eq!(answer["scale"], 0.0);
    assert!(answer.get("smallest_radius").is_none());
    let answer = analysed(
        &doc,
        json!({"type": "section_curvature", "bodies": ["F2.b0"], "direction": "x", "count": 3,
               "spacing": 2, "start": 1}),
    );
    assert_eq!(answer["places"], json!([1.0, 3.0, 5.0]));
    let centred = analysed(
        &doc,
        json!({"type": "section_curvature", "bodies": ["F2.b0"], "direction": "x", "count": 3,
               "spacing": 2}),
    );
    assert_eq!(centred["places"], json!([18.0, 20.0, 22.0]));
}

#[test]
fn the_deviation_and_its_bands() {
    let mut doc = blocks();
    let answer = query(
        &doc,
        json!({"query": "surface_deviation", "faces": [top()], "against": "F4.b0",
               "tolerance": 0.5, "bands": [2]}),
    );
    close(&answer["largest"]["value"], 1.0);
    close(&answer["smallest"]["value"], 1.0);
    close(&answer["mean"], 1.0);
    close(&answer["rms"], 1.0);
    close(&answer["area"], 800.0);
    assert_eq!(answer["within"], 0.0);
    let shares: Vec<&Value> = answer["bands"]
        .as_array()
        .unwrap()
        .iter()
        .map(|b| &b["share"])
        .collect();
    assert_eq!(
        shares,
        [0.0, 0.0, 0.0, 1.0, 0.0]
            .map(|v| json!(v))
            .iter()
            .collect::<Vec<_>>()
    );
    assert!(answer["bodies"][0].get("mesh").is_none());
    // The same thresholds, the tolerance and a band changed over: each body's
    // share within the tolerance is worked out for the one asked, not kept
    // from before. At exactly the tolerance the deviation is within it.
    for (tolerance, band, within) in [(2.0, 0.5, 1.0), (0.5, 2.0, 0.0), (1.0, 0.5, 1.0)] {
        let answer = query(
            &doc,
            json!({"query": "surface_deviation", "faces": [top()], "against": "F4.b0",
                   "tolerance": tolerance, "bands": [band], "accuracy": 0.01}),
        );
        close(&answer["within"], within);
        close(&answer["bodies"][0]["within"], within);
    }
    // A body that is gone is said without its id.
    let gone = query(
        &doc,
        json!({"query": "surface_deviation", "faces": [top()], "against": "F9.b0"}),
    );
    assert_eq!(
        gone["error"],
        "the body measured against does not exist at the timeline marker"
    );
    // The kept analysis answers the same, with its mesh.
    let def = json!({"type": "surface_deviation", "bodies": [], "faces": [top()], "against": "F4.b0",
                     "tolerance": 2.0});
    command(&mut doc, json!({"cmd": "add_analysis", "def": def}));
    let kept = analysed(&doc, analyses(&doc)[0].clone());
    close(&kept["within"], 1.0);
    close(&kept["limit"], 1.0);
    assert_eq!(
        kept["bodies"][0]["mesh"]["values"],
        json!([1.0, 1.0, 1.0, 1.0])
    );
    // The reference moves: measured again, not kept.
    command(
        &mut doc,
        json!({"cmd": "edit_feature", "uid": "F4", "def": {"type": "extrude",
            "profiles": [{"sketch": "F3", "region": R}],
            "extent": {"type": "distance", "distance": 12}, "operation": "new_body"}}),
    );
    let moved = analysed(&doc, analyses(&doc)[0].clone());
    // The top's corners lie on its sides now.
    close(&moved["mean"], 0.0);
    // Its body deleted: said in the list and the answer; back with undo.
    command(&mut doc, json!({"cmd": "delete_feature", "uid": "F4"}));
    let listed = analyses(&doc)[0].clone();
    assert!(listed["error"].as_str().unwrap().contains("does not exist"));
    assert!(analysed(&doc, listed)["error"].is_string());
    doc.undo().unwrap();
    assert!(analyses(&doc)[0].get("error").is_none());
}
