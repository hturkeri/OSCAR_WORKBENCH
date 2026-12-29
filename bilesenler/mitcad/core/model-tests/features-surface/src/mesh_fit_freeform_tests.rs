// SPDX-License-Identifier: MIT
//! Fit Surface's free-form settings on the mock kernel: what is saved, what
//! is refused, and that a definition without them is as it was. The mock
//! kernel's mesh of a mesh body is its box, a closed one: the fits
//! themselves are tested on exact shapes in
//! `core/model/src/mesh_tools/freeform/tests.rs` and with OCCT by
//! `cli.mesh_fit_freeform`.

use serde_json::{Value, json};

use mitcad_model::Document;
use mitcad_model::exchange::{BaseInput, ImportBody};
use mitcad_model::features::{FeatureDef, ValueInput};
use mitcad_model::testing::{MockKernel, MockShape};
use mitcad_model_api::DocumentApi;

fn command(doc: &mut Document<MockKernel>, value: &Value) -> Result<Value, String> {
    doc.command(&value.to_string())
        .map(|result| serde_json::from_str(&result).unwrap())
        .map_err(|e| e.to_string())
}

/// A design with a mesh body, F1.b0.
fn scan() -> Document<MockKernel> {
    let mut doc = Document::new(MockKernel::default());
    let base = doc
        .add_base_feature(BaseInput {
            name: Some("scan".to_owned()),
            ..BaseInput::new(vec![ImportBody {
                name: Some("Scan".to_owned()),
                color: None,
                shape: MockShape::imported("mesh", 1),
                face_colors: Vec::new(),
                face_names: Vec::new(),
            }])
        })
        .unwrap();
    assert_eq!(base.bodies[0].uid.to_string(), "F1.b0");
    doc
}

fn definition(settings: &Value) -> Value {
    let mut def = json!({"type": "mesh_fit_surface", "body": "F1.b0", "surface": "bspline",
        "tolerance": 0.05});
    for (key, value) in settings.as_object().unwrap() {
        def[key] = value.clone();
    }
    def
}

/// The refusal of a definition, when it is added or when it is evaluated.
fn refusal(settings: &Value) -> String {
    let mut doc = scan();
    match command(
        &mut doc,
        &json!({"cmd": "add_feature", "def": definition(settings)}),
    ) {
        Err(e) => e,
        Ok(_) => format!("{:?}", doc.status("F2".parse().unwrap())),
    }
}

#[test]
fn settings_out_of_range_or_of_another_surface_are_refused() {
    for (settings, words) in [
        (
            json!({"surface": "plane", "refine": true}),
            "settings of a B-spline surface",
        ),
        (
            json!({"surface": "auto", "trim": true}),
            "settings of a B-spline surface",
        ),
        (json!({"u_points": 12}), "both ways or neither"),
        (json!({"u_points": 3, "v_points": 12}), "from 4 to 64"),
        (json!({"u_points": 12, "v_points": 65}), "from 4 to 64"),
        (json!({"u_points": 12.5, "v_points": 12}), "whole number"),
        (json!({"smoothing": 0}), "the smoothing must be more than 0"),
        // The mock's mesh, a box, is closed.
        (json!({"refine": true}), "the region is closed"),
        (
            json!({"refine": true, "base": "mesh"}),
            "the region is closed",
        ),
        (json!({"refine": true, "base": "plane"}), "folds over"),
    ] {
        let error = refusal(&settings);
        assert!(error.contains(words), "{settings}: {error}");
    }
}

/// The definition read and written again: the settings given and no others,
/// so that a design saved without them stays as it was.
#[test]
fn only_the_settings_given_are_saved() {
    for settings in [
        json!({}),
        json!({"refine": true}),
        json!({"base": "mesh", "trim": true}),
        json!({"u_points": 12, "v_points": 8, "refine": true, "base": "cylinder", "smoothing": 10}),
    ] {
        let given = definition(&settings);
        let read: FeatureDef<ValueInput> = serde_json::from_value(given.clone()).unwrap();
        let saved = serde_json::to_value(&read).unwrap();
        let keys = |value: &Value| -> Vec<String> {
            let mut keys: Vec<String> = value.as_object().unwrap().keys().cloned().collect();
            keys.sort_unstable();
            keys
        };
        assert_eq!(keys(&saved), keys(&given));
    }
}
