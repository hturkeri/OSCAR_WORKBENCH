// SPDX-License-Identifier: MIT
//! A Combine whose tools are the bodies a feature makes (`tool_features`),
//! with the mock kernel: it follows the quantity of a pattern of bodies.

use serde_json::{Value, json};

use mitcad_model::Document;
use mitcad_model::FeatureStatus;
use mitcad_model::ids::FeatureUid;
use mitcad_model::test_support::def;
use mitcad_model::testing::MockKernel;
use mitcad_model_api::DocumentApi;

fn cube(corner: [f64; 2], size: f64) -> Value {
    json!({"type": "box", "plane": {"type": "origin", "plane": "xy"}, "corner": corner,
           "length": size, "width": size, "height": size, "operation": "new_body"})
}

/// A block, a tool and `Count` of the tool in a row: F1.b0, F2.b0 and
/// F3.b0, F3.b1, …
fn row_of_tools() -> Document<MockKernel> {
    let mut doc = Document::new(MockKernel::default());
    command(
        &mut doc,
        json!({"cmd": "add_parameter", "name": "Count", "expression": "3"}),
    );
    for value in [
        cube([0.0, 0.0], 100.0),
        cube([10.0, 10.0], 5.0),
        json!({"type": "rectangular_pattern", "objects": {"type": "bodies", "bodies": ["F2.b0"]},
               "direction1": {"axis": {"type": "origin", "axis": "x"}, "quantity": "Count", "distance": 10},
               "distance_type": "spacing"}),
    ] {
        command(&mut doc, json!({"cmd": "add_feature", "def": value}));
    }
    doc
}

fn command(doc: &mut Document<MockKernel>, value: Value) -> Value {
    serde_json::from_str(&doc.command(&value.to_string()).unwrap()).unwrap()
}

fn uids(doc: &Document<MockKernel>) -> Vec<String> {
    doc.bodies().iter().map(|b| b.uid.to_string()).collect()
}

fn cut(more: Value) -> Value {
    let mut cut = json!({"type": "combine", "target": "F1.b0", "tools": ["F2.b0"],
                         "operation": "cut", "tool_features": ["F3"]});
    cut.as_object_mut()
        .unwrap()
        .extend(more.as_object().unwrap().clone());
    cut
}

#[test]
fn a_combine_takes_every_copy_of_a_pattern_and_follows_its_quantity() {
    let mut doc = row_of_tools();
    assert_eq!(uids(&doc), ["F1.b0", "F2.b0", "F3.b0", "F3.b1"]);
    let reply = command(
        &mut doc,
        json!({"cmd": "add_feature", "def": cut(json!({}))}),
    );
    let uid: FeatureUid = reply["uid"].as_str().unwrap().parse().unwrap();
    for count in ["3", "5", "2"] {
        command(
            &mut doc,
            json!({"cmd": "set_parameter", "name": "Count", "expression": count}),
        );
        assert_eq!(doc.status(uid), Some(&FeatureStatus::Ok), "{count}");
        assert_eq!(uids(&doc), ["F1.b0"], "{count}");
        // The seed and the copies cut the block.
        let shape = doc.body_shape("F1.b0".parse().unwrap()).unwrap();
        let tools = shape.history.matches("box(F2:").count();
        assert_eq!(tools, count.parse::<usize>().unwrap(), "{}", shape.history);
    }
}

#[test]
fn kept_copies_stay_and_a_feature_is_named_once() {
    let mut doc = row_of_tools();
    command(
        &mut doc,
        json!({"cmd": "add_feature", "def": cut(json!({"keep_tools": true}))}),
    );
    assert_eq!(uids(&doc), ["F1.b0", "F2.b0", "F3.b0", "F3.b1"]);
    let error = doc
        .add_feature(&def(cut(json!({"tool_features": ["F3", "F3"]}))), None)
        .unwrap_err()
        .to_string();
    assert!(error.contains("listed more than once"), "{error}");
}
