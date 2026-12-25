// SPDX-License-Identifier: MIT
//! Named faces (the faces selection sets hold) with the mock kernel: the
//! commands of MitCad 0.81's named faces, the query, the report and the
//! export's result; a 0.81 design file's `named_faces` read into selection
//! sets and written back beside them; a script's edit of that list.

use serde_json::{Value, json};

use mitcad_model::Document;
use mitcad_model::features::SketchPlane;
use mitcad_model::ids::BodyUid;
use mitcad_model::test_support::{extrude, num};
use mitcad_model::testing::MockKernel;
use mitcad_model::transform::Transform;
use mitcad_model_api::DocumentApi;

fn query(doc: &Document<MockKernel>, query: Value) -> Value {
    serde_json::from_str(&doc.query(&query.to_string()).unwrap()).unwrap()
}

fn command(doc: &mut Document<MockKernel>, command: Value) -> Value {
    let text = command.to_string();
    match doc.command(&text) {
        Ok(result) => serde_json::from_str(&result).unwrap(),
        Err(e) => panic!("{text}: {e}"),
    }
}

fn rejected(doc: &mut Document<MockKernel>, command: Value) -> String {
    doc.command(&command.to_string()).unwrap_err().to_string()
}

/// A command's own answer, without what every command answers.
fn answer(doc: &mut Document<MockKernel>, given: Value) -> Value {
    let mut result = command(doc, given);
    let fields = result.as_object_mut().unwrap();
    assert_eq!(fields.remove("error"), Some(Value::Null));
    fields.remove("recomputed");
    result
}

/// A block in the active component: its body and its faces' names.
fn block(doc: &mut Document<MockKernel>) -> (BodyUid, Vec<String>) {
    let sketch = doc.add_sketch(SketchPlane::Xy).unwrap().uid;
    let region = doc
        .add_rectangle(sketch, [0.0, 0.0], &num(10.0), &num(10.0))
        .unwrap()
        .region;
    let uid = doc
        .add_feature(&extrude(sketch, &[&region], 5.0, "new_body", &[]), None)
        .unwrap()
        .uid;
    let body = BodyUid::new(uid, 0);
    let faces = doc
        .body_shape(body)
        .unwrap()
        .faces
        .iter()
        .map(ToString::to_string)
        .collect();
    (body, faces)
}

/// The named faces as `name status faces`.
fn report(doc: &Document<MockKernel>) -> Vec<String> {
    query(doc, json!({"query": "named_faces"}))["named_faces"]
        .as_array()
        .unwrap()
        .iter()
        .map(|n| {
            format!(
                "{} {} {}",
                n["name"].as_str().unwrap(),
                n["status"].as_str().unwrap(),
                n["faces"]
            )
        })
        .collect()
}

fn file(doc: &Document<MockKernel>) -> Value {
    serde_json::from_str(&doc.to_json()).unwrap()
}

fn opened(file: &Value) -> Document<MockKernel> {
    let mut doc = Document::from_json(&file.to_string(), MockKernel::default()).unwrap();
    doc.recompute();
    doc
}

#[test]
fn the_commands_name_rename_and_clear_faces() {
    let mut doc = Document::new(MockKernel::default());
    doc.kernel().measures.set(true); // the report measures the bodies
    let (body, f) = block(&mut doc);
    assert!(
        query(&doc, json!({"query": "report"}))
            .get("named_faces")
            .is_none()
    );
    let recomputes = doc.recompute_count();
    let depth = doc.undo_depth();
    assert_eq!(
        answer(
            &mut doc,
            json!({"cmd": "name_faces", "uid": body, "faces": [f[0]], "name": " inlet "})
        ),
        json!({"name": "inlet", "faces": 1})
    );
    command(
        &mut doc,
        json!({"cmd": "name_faces", "uid": body, "faces": [f[1], f[2]], "name": "wall"}),
    );
    assert_eq!(report(&doc), ["inlet ok 1", "wall ok 2"]);
    // A face has one name: naming it again moves it.
    command(
        &mut doc,
        json!({"cmd": "name_faces", "uid": body, "faces": [f[1]], "name": "inlet"}),
    );
    assert_eq!(report(&doc), ["inlet ok 2", "wall ok 1"]);
    assert_eq!(doc.undo_depth(), depth + 3);
    assert_eq!(doc.recompute_count(), recomputes);
    assert_eq!(doc.undo_label(), Some("Name Face of Body1"));
    let first = &query(&doc, json!({"query": "report"}))["named_faces"][0];
    assert_eq!(first["members"][0]["body"], json!(body));
    assert_eq!(first["members"][0]["body_name"], "Body1");
    assert_eq!(first["members"][0]["face"], json!(f[0]));
    assert_eq!(first["members"][0]["found"], json!([f[0]]));

    assert_eq!(
        answer(&mut doc, json!({"cmd": "export", "path": "/out/a.step"}))["named_faces"],
        json!([{"name": "inlet", "body": body, "faces": 2},
               {"name": "wall", "body": body, "faces": 1}])
    );
    assert_eq!(
        answer(
            &mut doc,
            json!({"cmd": "rename_named_face", "name": "wall", "new_name": "liner"})
        ),
        json!({"name": "liner"})
    );
    assert_eq!(
        answer(
            &mut doc,
            json!({"cmd": "name_faces", "uid": body, "faces": [f[2]]})
        ),
        json!({"name": null, "faces": 1})
    );
    assert_eq!(report(&doc), ["inlet ok 2", "liner empty 0"]);
    assert_eq!(
        answer(
            &mut doc,
            json!({"cmd": "delete_named_face", "name": "liner"})
        ),
        json!({"name": "liner"})
    );
    assert_eq!(
        answer(&mut doc, json!({"cmd": "clear_named_faces", "uid": body})),
        json!({"cleared": 2})
    );
    assert_eq!(report(&doc), ["inlet empty 0"]);
    doc.undo();
    assert_eq!(report(&doc), ["inlet ok 2"]);

    for (faces, name, why) in [
        (json!([]), "x", "no faces are given"),
        (json!(["F9:end"]), "x", "has no face F9:end"),
        (json!([f[0]]), " ", "needs a name"),
    ] {
        let error = rejected(
            &mut doc,
            json!({"cmd": "name_faces", "uid": body, "faces": faces, "name": name}),
        );
        assert!(error.contains(why), "{error}");
    }
}

/// Members that are not faces stay where they are.
#[test]
fn naming_leaves_a_sets_other_members() {
    let mut doc = Document::new(MockKernel::default());
    let (body, f) = block(&mut doc);
    command(
        &mut doc,
        json!({"cmd": "add_selection_set", "name": "part",
               "members": [{"body": body}, {"body": body, "face": f[0]}]}),
    );
    command(
        &mut doc,
        json!({"cmd": "name_faces", "uid": body, "faces": [f[0]], "name": "inlet"}),
    );
    let sets = query(&doc, json!({"query": "selection_sets"}));
    assert_eq!(sets[0]["members"].as_array().unwrap().len(), 1);
    assert_eq!(sets[0]["members"][0]["kind"], "body");
    assert_eq!(sets[1]["members"][0]["kind"], "face");
    assert_eq!(report(&doc), ["inlet ok 1"]);
}

#[test]
fn a_0_81_file_opens_with_its_names() {
    let mut doc = Document::new(MockKernel::default());
    doc.create_component(Some("Liner"), Transform::IDENTITY, true)
        .unwrap();
    let (body, f) = block(&mut doc);
    let mut old = file(&doc);
    assert!(old.get("named_faces").is_none());
    old["named_faces"] = json!([
        {"name": "inlet", "faces": [{"body": body, "face": f[0]}]},
        {"name": "wall", "faces": [{"body": body, "face": f[1]}, {"body": body, "face": f[2]},
                                   {"body": "F99.b0", "face": "F99:end"}]},
    ]);
    let mut doc = opened(&old);
    assert_eq!(report(&doc), ["inlet ok 1", "wall ok 2"]);
    // The member is seen where the component is placed, as one picked is.
    let sets = query(&doc, json!({"query": "selection_sets"}));
    assert_eq!(sets[0]["members"][0]["occurrence"], "O1");
    assert_eq!(sets[0]["members"][0]["active"], true);
    assert_eq!(
        answer(&mut doc, json!({"cmd": "export", "path": "/out/a.step"}))["named_faces"][1]["faces"],
        2
    );
    // Saved, the file has the list for the scripts that read it.
    let saved = file(&doc);
    assert_eq!(
        saved["named_faces"],
        json!([{"name": "inlet", "faces": [{"body": body, "face": f[0]}]},
               {"name": "wall", "faces": [{"body": body, "face": f[1]}, {"body": body, "face": f[2]}]}])
    );
    assert_eq!(file(&opened(&saved)), saved);

    // A script's edit of the list decides: a face added, one moved, a name
    // taken out.
    let mut edited = saved.clone();
    edited["named_faces"] = json!([
        {"name": "wall", "faces": [{"body": body, "face": f[2]}, {"body": body, "face": f[3]}]},
        {"name": "outlet", "faces": [{"body": body, "face": f[1]}]},
    ]);
    let doc = opened(&edited);
    assert_eq!(report(&doc), ["wall ok 2", "outlet ok 1"]);
    assert_eq!(file(&doc)["named_faces"], edited["named_faces"]);

    let mut twice = saved;
    let first = twice["named_faces"][0].clone();
    twice["named_faces"].as_array_mut().unwrap().push(first);
    let error = Document::from_json(&twice.to_string(), MockKernel::default())
        .err()
        .unwrap()
        .to_string();
    assert!(error.contains("listed more than once"), "{error}");
}
