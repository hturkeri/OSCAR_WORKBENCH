// SPDX-License-Identifier: MIT
//! Surfaces that continue the faces beside their borders, on the mock
//! kernel: the first and the last curve of each way of a `boundary_surface`
//! network with a continuity, and a surface `loft`'s Tangent and Smooth ends
//! at chains of a body's edges. What the kernel is asked for, what is
//! refused in words, what a design file holds. The geometry is checked with
//! OCCT by `geometry/tests/test_network_borders.cpp` and
//! `geometry/tests/test_loft_chain_ends.cpp`, both together with the model
//! by `tools/cli/tests/network_borders.json` and
//! `tools/cli/tests/loft_chain_ends.json`.

use serde_json::{Value, json};

use mitcad_model::ids::{BodyUid, FeatureUid};
use mitcad_model::kernel::Curve3;
use mitcad_model::test_support::{Block, block, def, side, top_edge};
use mitcad_model::testing::MockKernel;
use mitcad_model::topo::TopoName;
use mitcad_model::{Document, FeatureStatus};
use mitcad_model_api::DocumentApi;

fn add(doc: &mut Document<MockKernel>, value: Value) -> FeatureUid {
    let uid = doc.add_feature(&def(value), None).unwrap().uid;
    let status = doc.status(uid).cloned().expect("recomputed");
    assert!(status.is_ok(), "{uid}: {status:?}");
    uid
}

fn refused(doc: &mut Document<MockKernel>, value: Value) -> String {
    match doc.add_feature(&def(value.clone()), None) {
        Ok(added) => match doc.status(added.uid).cloned().expect("recomputed") {
            FeatureStatus::Failed(message) => {
                doc.undo();
                message.agent_text().to_owned()
            }
            other => panic!("{value} was added as {}: {other:?}", added.uid),
        },
        Err(e) => e.to_string(),
    }
}

fn last_spec(doc: &Document<MockKernel>, prefix: &str) -> String {
    doc.kernel()
        .specs
        .borrow()
        .iter()
        .rev()
        .find(|s| s.starts_with(prefix))
        .cloned()
        .unwrap_or_default()
}

fn made(doc: &mut Document<MockKernel>, command: Value) -> String {
    let result: Value = serde_json::from_str(&doc.command(&command.to_string()).unwrap()).unwrap();
    result["made"][0].as_str().unwrap().to_owned()
}

/// The feature as the design file holds it.
fn stored(doc: &Document<MockKernel>, uid: FeatureUid) -> Value {
    let file: Value = serde_json::from_str(&doc.to_json()).unwrap();
    file["features"]
        .as_array()
        .unwrap()
        .iter()
        .find(|f| f["uid"] == uid.to_string())
        .unwrap()
        .clone()
}

/// The 60 x 40 x 20 block, a surface body F3.b0 (the block's outline
/// extruded 10 mm) and two lines of the block's sketch.
struct Scene {
    b: Block,
    walls: BodyUid,
    lines: [String; 2],
}

fn scene() -> Scene {
    let mut b = block();
    let walls = add(
        &mut b.doc,
        json!({"type": "extrude", "profiles": [{"sketch": b.sketch, "region": b.region}],
               "extent": {"type": "distance", "distance": 10}, "operation": "new_body",
               "surface": true}),
    );
    let sketch = b.sketch;
    let mut line = |x: f64| {
        made(
            &mut b.doc,
            json!({"cmd": "sketch.add_line", "sketch": sketch, "start": [x, 100], "end": [x, 140]}),
        )
    };
    let lines = [line(0.0), line(60.0)];
    // The free edge of the surface body's opening, for the lofts.
    b.doc.kernel().free_edge_curves.borrow_mut().insert(
        0,
        vec![Curve3::Line {
            start: [0.0, 0.0, 10.0],
            end: [60.0, 0.0, 10.0],
        }],
    );
    // The curves of the top's front and back edge, for the lofts.
    for (i, y) in [(0, 0.0), (2, 40.0)] {
        let edge = top_edge(b.extrude, 1, &b.region, i);
        b.doc.kernel().named_curves.borrow_mut().insert(
            TopoName::Edge(edge).to_string(),
            Curve3::Line {
                start: [0.0, y, 20.0],
                end: [60.0, y, 20.0],
            },
        );
    }
    Scene {
        b,
        walls: format!("{walls}.b0").parse().unwrap(),
        lines,
    }
}

impl Scene {
    /// The block's edge of line `i` round its top.
    fn top(&self, i: usize) -> String {
        top_edge(self.b.extrude, 1, &self.b.region, i).to_string()
    }
    /// The block's top face, beside every edge of `top`.
    fn end(&self) -> String {
        format!("{}:end({})", self.b.extrude, self.b.region)
    }
    fn edge(&self, i: usize, more: Value) -> Value {
        merged(json!({"body": self.b.body, "edges": [self.top(i)]}), more)
    }
    fn curve(&self, i: usize, more: Value) -> Value {
        merged(
            json!({"sketch": self.b.sketch, "curves": [self.lines[i]]}),
            more,
        )
    }
    fn opening(&self) -> Value {
        let faces = &self.b.doc.body_shape(self.walls).unwrap().faces;
        json!([{"opening": {"faces": [faces[0].to_string()]}}])
    }
}

fn merged(mut value: Value, more: Value) -> Value {
    for (key, item) in more.as_object().unwrap() {
        value[key] = item.clone();
    }
    value
}

fn network(u: &[Value], v: &[Value]) -> Value {
    json!({"type": "boundary_surface", "u": u, "v": v})
}

#[test]
fn the_outer_curves_of_a_network_continue_the_faces_beside_them() {
    let mut s = scene();
    let end = s.end();
    let value = network(
        &[
            s.edge(0, json!({"face": end, "continuity": "g2"})),
            s.edge(2, json!({"face": end, "continuity": "g1"})),
        ],
        &[
            json!({"body": s.walls, "openings": s.opening(), "continuity": "g2"}),
            s.curve(1, json!({"continuity": "g1"})),
        ],
    );
    let uid = add(&mut s.b.doc, value.clone());
    assert_eq!(
        last_spec(&s.b.doc, "boundary_surface"),
        format!(
            "boundary_surface({uid}: u [1 edges, 0 openings g2; 1 edges, 0 openings g1] \
             v [0 edges, 1 openings g2; curves {} g1])",
            s.lines[1]
        )
    );
    // Written as given, and the same after opening the file.
    let feature = stored(&s.b.doc, uid);
    assert_eq!(feature["u"], value["u"]);
    assert_eq!(feature["v"], value["v"]);
    let saved = s.b.doc.to_json();
    let opened = Document::from_json(&saved, MockKernel::default()).unwrap();
    assert_eq!(opened.to_json(), saved);
    // A network without continuity is written as before.
    let plain = network(
        &[s.edge(0, json!({})), s.edge(2, json!({}))],
        &[s.curve(0, json!({})), s.curve(1, json!({}))],
    );
    let uid = add(&mut s.b.doc, plain);
    assert!(
        stored(&s.b.doc, uid)["u"][0].get("continuity").is_none(),
        "{}",
        stored(&s.b.doc, uid)
    );
}

#[test]
fn a_networks_continuity_is_refused_in_words_where_it_does_not_fit() {
    let mut s = scene();
    let end = s.end();
    let cross = [s.curve(0, json!({})), s.curve(1, json!({}))];
    let spatial: Value = serde_json::from_str(
        &s.b.doc
            .command(&json!({"cmd": "sketch3d.create"}).to_string())
            .unwrap(),
    )
    .unwrap();
    let spatial = spatial["uid"].as_str().unwrap().to_owned();
    let space = made(
        &mut s.b.doc,
        json!({"cmd": "sketch3d.add_line", "sketch": spatial, "start": [0, 0, 30], "end": [60, 0, 30]}),
    );
    let faced = s.edge(0, json!({"face": end, "continuity": "g1"}));
    let cases = [
        (
            network(&[faced.clone(), s.edge(2, json!({}))], &[]),
            "only with crossing curves",
        ),
        (
            network(
                &[
                    s.edge(0, json!({})),
                    s.edge(1, json!({"face": end, "continuity": "g1"})),
                    s.edge(2, json!({})),
                ],
                &cross,
            ),
            "only the first and the last curve of each way",
        ),
        (
            network(
                &[s.edge(0, json!({})), s.edge(2, json!({}))],
                &[
                    s.curve(0, json!({"continuity": "g2"})),
                    s.curve(1, json!({})),
                ],
            ),
            "a curvature only beside a body's edges",
        ),
        (
            network(
                &[
                    json!({"sketch": spatial, "curves": [space], "continuity": "g1"}),
                    s.edge(2, json!({})),
                ],
                &cross,
            ),
            "a planar sketch only",
        ),
    ];
    for (value, expected) in cases {
        let error = refused(&mut s.b.doc, value);
        assert!(error.contains(expected), "{expected}: {error}");
    }
}

fn loft(sections: &[Value], more: Value) -> Value {
    merged(
        json!({"type": "loft", "sections": sections, "surface": true, "operation": "new_body"}),
        more,
    )
}

fn chain(s: &Scene, i: usize, more: Value) -> Value {
    merged(s.edge(i, more), json!({"type": "edges"}))
}

#[test]
fn a_lofts_tangent_and_smooth_ends_continue_the_faces_beside_edge_sections() {
    let mut s = scene();
    let end = s.end();
    let value = loft(
        &[
            chain(&s, 0, json!({"face": end})),
            json!({"type": "edges", "body": s.walls, "openings": s.opening()}),
        ],
        json!({"start_condition": {"type": "smooth", "weight": 1},
               "end_condition": {"type": "tangent", "weight": 0.5}}),
    );
    let uid = add(&mut s.b.doc, value.clone());
    let spec = last_spec(&s.b.doc, "loft");
    assert!(
        spec.contains(&format!(
            " start Smooth angle 0 weight 1 beside 1 edges, 0 openings of {end}"
        )),
        "{spec}"
    );
    assert!(
        spec.contains(" end Tangent angle 0 weight 0.5 beside 0 edges, 1 openings"),
        "{spec}"
    );
    let feature = stored(&s.b.doc, uid);
    assert_eq!(feature["sections"], value["sections"]);
    let saved = s.b.doc.to_json();
    let opened = Document::from_json(&saved, MockKernel::default()).unwrap();
    assert_eq!(opened.to_json(), saved);
    // Both bodies are references: the loft follows them.
    let references = s.b.doc.feature(uid).unwrap().def.references();
    assert!(references.features.contains(&s.b.body.feature));
    assert!(references.features.contains(&s.walls.feature));

    // Free ends ask for no faces, and a section without `face` has none in
    // the file.
    let value = loft(
        &[chain(&s, 0, json!({})), chain(&s, 2, json!({}))],
        json!({}),
    );
    let uid = add(&mut s.b.doc, value);
    let spec = last_spec(&s.b.doc, "loft");
    assert!(!spec.contains("beside"), "{spec}");
    assert!(
        stored(&s.b.doc, uid)["sections"][0].get("face").is_none(),
        "{}",
        stored(&s.b.doc, uid)
    );

    // A Perpendicular end without a face of its own leaves the section's.
    let wall = side(s.b.extrude, 1, 0).to_string();
    let value = loft(
        &[chain(&s, 0, json!({"face": wall})), chain(&s, 2, json!({}))],
        json!({"start_condition": {"type": "perpendicular", "weight": 1}}),
    );
    add(&mut s.b.doc, value);
    let spec = last_spec(&s.b.doc, "loft");
    assert!(spec.contains(&format!(" face {wall}")), "{spec}");
}

#[test]
fn a_loft_end_on_edges_is_refused_in_words_where_it_does_not_fit() {
    let mut s = scene();
    let tangent = json!({"start_condition": {"type": "tangent", "weight": 1}});
    // A face the body does not have.
    let value = loft(
        &[
            chain(&s, 0, json!({"face": "F1:side(c99)"})),
            chain(&s, 2, json!({})),
        ],
        tangent.clone(),
    );
    let error = refused(&mut s.b.doc, value);
    assert!(error.contains("face"), "{error}");
    // Sketch curves have no face beside them.
    let value = loft(
        &[
            merged(s.curve(0, json!({})), json!({"type": "curves"})),
            chain(&s, 2, json!({})),
        ],
        tangent,
    );
    let error = refused(&mut s.b.doc, value);
    assert!(
        error.contains("the start condition tangent does not fit a curves section"),
        "{error}"
    );
}
