// SPDX-License-Identifier: MIT
//! Documents of other CAD programs (SpaceClaim's) with the mock kernel:
//! their components, the bodies beside them, and their named groups of
//! bodies and faces as selection sets, in one undo step.

use mitcad_model::Document;
use mitcad_model::document::SetMember;
use mitcad_model::exchange::{
    ImportAssembly, ImportBody, ImportDesign, ImportGroup, ImportInstance, ImportMember,
    ImportPart, ImportStructure, ImportedFile, ReadOptions,
};
use mitcad_model::testing::{MockKernel, MockShape};
use mitcad_model::transform::Transform;

const PATH: &str = "/models/duct.scdoc";

fn body(name: &str) -> ImportBody<MockShape> {
    ImportBody {
        name: Some(name.to_owned()),
        color: None,
        shape: MockShape::imported(name, 6),
        face_colors: Vec::new(),
    }
}

fn member(part: Option<usize>, body: usize, face: Option<usize>) -> ImportMember {
    ImportMember { part, body, face }
}

fn group(name: &str, members: Vec<ImportMember>) -> ImportGroup {
    ImportGroup {
        name: name.to_owned(),
        members,
    }
}

/// A duct of the document itself and a pin, a component placed twice.
fn design() -> ImportDesign<MockShape> {
    let placed = |x: f64| ImportInstance {
        part: 0,
        name: None,
        transform: Transform::translation([x, 0.0, 0.0]),
    };
    ImportDesign {
        bodies: vec![body("Duct")],
        assembly: ImportAssembly {
            parts: vec![ImportPart {
                name: Some("Pin".to_owned()),
                bodies: vec![body("Pin body")],
                instances: Vec::new(),
            }],
            roots: vec![placed(0.0), placed(20.0)],
        },
        groups: vec![
            group(
                "inlet",
                vec![member(None, 0, Some(1)), member(Some(0), 0, Some(2))],
            ),
            group("pins", vec![member(Some(0), 0, None)]),
            // Bodies and faces that are not there.
            group(
                "partly",
                vec![member(None, 0, Some(0)), member(None, 0, Some(99))],
            ),
            group("gone", vec![member(Some(7), 0, None)]),
        ],
        warnings: vec!["a note of the reader".to_owned()],
    }
}

fn import(
    doc: &mut Document<MockKernel>,
    design: ImportDesign<MockShape>,
) -> Result<ImportedFile, String> {
    doc.kernel()
        .designs
        .borrow_mut()
        .insert(PATH.to_owned(), design);
    doc.import_file_structured(
        PATH,
        &ReadOptions::default(),
        None,
        ImportStructure::Components,
    )
    .map_err(|e| e.to_string())
}

fn set_names(doc: &Document<MockKernel>) -> Vec<String> {
    doc.selection_sets()
        .iter()
        .map(|s| s.name.clone())
        .collect()
}

#[test]
fn a_design_comes_in_with_components_and_selection_sets() {
    let mut doc = Document::new(MockKernel::default());
    let ImportedFile::Components {
        components,
        warnings,
        loose,
    } = import(&mut doc, design()).unwrap()
    else {
        panic!("no components");
    };
    assert_eq!(components.len(), 1);
    let duct = loose.expect("the document's own body").bodies[0].uid;
    let pin = components[0].feature.as_ref().unwrap().bodies[0].uid;
    assert_eq!(doc.bodies().len(), 2);
    assert_eq!(set_names(&doc), ["inlet", "pins", "partly"]);
    let sets = doc.selection_sets();
    let faces = |uid| doc.body_shape(uid).unwrap().faces.clone();
    let [
        SetMember::Face {
            body: first,
            face: first_face,
            occurrence: first_at,
        },
        SetMember::Face {
            body: second,
            face: second_face,
            occurrence: second_at,
        },
    ] = sets[0].members.as_slice()
    else {
        panic!("two faces: {:?}", sets[0].members);
    };
    assert_eq!((*first, *second), (duct, pin));
    assert_eq!(*first_face, faces(duct)[1]);
    assert_eq!(*second_face, faces(pin)[2]);
    // A component's face is the one of its first occurrence.
    assert!(first_at.0.is_empty());
    assert_eq!(second_at.0.len(), 1);
    assert!(matches!(sets[1].members[..], [SetMember::Body { body, .. }] if body == pin));
    assert_eq!(sets[2].members.len(), 1);
    assert_eq!(
        warnings,
        [
            "a note of the reader",
            "partly: 1 of its bodies and faces were not imported",
            "gone: nothing of this named selection was imported",
        ]
    );
    // One step takes it all back.
    assert!(doc.undo().is_some());
    assert!(doc.bodies().is_empty() && set_names(&doc).is_empty());
    assert!(doc.undo().is_none());
}

#[test]
fn a_design_without_components_is_one_feature() {
    let mut doc = Document::new(MockKernel::default());
    let flat = || ImportDesign {
        assembly: ImportAssembly {
            parts: Vec::new(),
            roots: Vec::new(),
        },
        groups: vec![group("inlet", vec![member(None, 0, Some(1))])],
        warnings: Vec::new(),
        ..design()
    };
    let ImportedFile::Base(imported) = import(&mut doc, flat()).unwrap() else {
        panic!("no base feature");
    };
    assert_eq!(imported.bodies.len(), 1);
    assert!(imported.warnings.is_empty());
    // A second import's group does not take the first one's name.
    import(&mut doc, flat()).unwrap();
    assert_eq!(set_names(&doc), ["inlet", "inlet (1)"]);
}

#[test]
fn an_empty_design_says_why() {
    let mut doc = Document::new(MockKernel::default());
    let empty = ImportDesign {
        bodies: Vec::new(),
        assembly: ImportAssembly {
            parts: Vec::new(),
            roots: Vec::new(),
        },
        ..design()
    };
    let e = import(&mut doc, empty).unwrap_err();
    assert!(
        e.ends_with("duct.scdoc has no bodies: a note of the reader"),
        "{e}"
    );
    assert!(doc.undo().is_none());
}
