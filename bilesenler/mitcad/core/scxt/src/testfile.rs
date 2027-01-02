// SPDX-License-Identifier: MIT
//! A transmit file written by our own writer, for tests here and in the
//! readers that hold such files (no file of another program is needed).

use std::collections::HashSet;

use crate::schema::{self, Count, Kind};

/// The value of a field.
enum Value<'a> {
    Int(i64),
    Doubles(&'a [f64]),
    Text(&'a str),
    Pointers(&'a [u32]),
}

struct Writer {
    data: Vec<u8>,
    big: bool,
    described: HashSet<u16>,
}

impl Writer {
    fn new(big: bool) -> Self {
        let mut w = Writer {
            data: if big {
                b"PS\0\0".to_vec()
            } else {
                b"B".to_vec()
            },
            big,
            described: HashSet::new(),
        };
        w.first_text(": TRANSMIT FILE created by modeller version 3600000");
        w.first_text("SCH_3600000_36000_13006");
        w.short(0);
        w.int(0);
        w
    }

    fn bytes(&mut self, little: &[u8]) {
        if self.big {
            self.data.extend(little.iter().rev());
        } else {
            self.data.extend(little);
        }
    }

    fn short(&mut self, v: i16) {
        self.bytes(&v.to_le_bytes());
    }

    fn int(&mut self, v: i32) {
        self.bytes(&v.to_le_bytes());
    }

    /// The comment or the schema.
    fn first_text(&mut self, text: &str) {
        let n = u16::try_from(text.len()).expect("a short text");
        if self.big {
            self.bytes(&n.to_le_bytes());
        } else {
            self.bytes(&u32::from(n).to_le_bytes());
        }
        self.data.extend(text.as_bytes());
    }

    fn index(&mut self, v: u32) {
        let (high, low) = (v / 32767, i16::try_from(v % 32767).expect("below 32767"));
        if high == 0 {
            self.short(low);
        } else {
            self.short(-low - 1);
            self.bytes(&u16::try_from(high).expect("a small index").to_le_bytes());
        }
    }

    /// A node; its fields not given are 0, no pointer or a blank.
    fn node(&mut self, number: u16, index: u32, given: &[(&str, Value)]) {
        let fields = schema::base(number).expect("a type of the base schema");
        self.short(i16::try_from(number).expect("a small type"));
        // The body has one field more than the base schema's.
        let more = number == 12;
        if self.described.insert(number) {
            if more {
                self.data
                    .push(u8::try_from(fields.len() + 1).expect("few fields"));
                self.data.extend(fields.iter().map(|_| b'C'));
                self.data.push(b'A');
                self.data.extend(b"\x05added");
                self.short(0);
                self.short(3);
                self.data.extend(b"\x01dZ");
            } else {
                self.data.push(255);
            }
        }
        let value = |name: &str| given.iter().find(|(n, _)| *n == name).map(|(_, v)| v);
        if let Some(last) = fields.last().filter(|f| f.count == Count::Variable) {
            self.int(match value(&last.name) {
                Some(Value::Text(t)) => i32::try_from(t.len()).expect("a short text"),
                Some(Value::Pointers(p)) => i32::try_from(p.len()).expect("few pointers"),
                _ => 0,
            });
        }
        self.index(index);
        for f in &fields {
            let n = match (f.count, value(&f.name)) {
                (Count::Fixed(n), _) => n,
                (Count::Variable, Some(Value::Text(t))) => t.len(),
                (Count::Variable, Some(Value::Pointers(p))) => p.len(),
                (Count::Variable, _) => 0,
            };
            for i in 0..n {
                match (f.kind, value(&f.name)) {
                    (Kind::Char, Some(Value::Text(t))) => self.data.push(t.as_bytes()[i]),
                    (Kind::Char, _) => self.data.push(b' '),
                    (Kind::Byte | Kind::Logical, v) => self.data.push(match v {
                        Some(Value::Int(v)) => u8::try_from(*v).expect("a byte"),
                        _ => 0,
                    }),
                    (Kind::Short | Kind::Wide, _) => self.short(0),
                    (Kind::Int, _) => self.int(0),
                    (Kind::Pointer, Some(Value::Pointers(p))) => self.index(p[i]),
                    (Kind::Pointer, _) => self.index(1),
                    (Kind::Double | Kind::Doubles(_), v) => {
                        let size = match f.kind {
                            Kind::Doubles(size) => size,
                            _ => 1,
                        };
                        for k in 0..size {
                            let d = match v {
                                Some(Value::Doubles(d)) => d[i * size + k],
                                _ => 0.0,
                            };
                            self.bytes(&d.to_le_bytes());
                        }
                    }
                }
            }
        }
        if more {
            self.int(7);
            self.int(8);
        }
    }
}

/// The ids attached to the cylinder and to its top.
pub const BODY_ID: &str = "0:20";
pub const TOP_ID: &str = "0:21";

/// A solid cylinder of radius 5 mm around z from 0 to 10 mm, of three faces
/// (bottom, top, side) and two circles without vertices, with
/// [`BODY_ID`] and [`TOP_ID`]; written in the big-endian form or the other.
pub fn cylinder(big: bool) -> Vec<u8> {
    use Value::{Doubles, Int, Pointers, Text};
    const HEIGHT: f64 = 0.01;
    const RADIUS: f64 = 0.005;
    let mut w = Writer::new(big);
    let (body, void, solid, shell) = (2, 3, 4, 5);
    // By number: bottom, top, side.
    let faces: [u32; 3] = [10, 11, 12];
    // Bottom, top, the side's lower and upper.
    let loops: [u32; 4] = [20, 21, 22, 23];
    let fins: [u32; 4] = [30, 31, 32, 33];
    let edges: [u32; 2] = [40, 41];
    let circles: [u32; 2] = [50, 51];
    let surfaces: [u32; 3] = [60, 61, 62];
    w.node(
        12,
        body,
        &[("region", Pointers(&[void])), ("body_type", Int(1))],
    );
    w.node(
        19,
        void,
        &[("next", Pointers(&[solid])), ("type", Text("V"))],
    );
    w.node(
        19,
        solid,
        &[("shell", Pointers(&[shell])), ("type", Text("S"))],
    );
    w.node(
        13,
        shell,
        &[
            ("face", Pointers(&[faces[0]])),
            ("region", Pointers(&[solid])),
        ],
    );
    for (i, first_loop) in [loops[0], loops[1], loops[2]].into_iter().enumerate() {
        w.node(
            14,
            faces[i],
            &[
                ("next", Pointers(&[*faces.get(i + 1).unwrap_or(&1)])),
                ("loop", Pointers(&[first_loop])),
                ("shell", Pointers(&[shell])),
                ("surface", Pointers(&[surfaces[i]])),
                ("sense", Text("+")),
            ],
        );
    }
    // Face, next loop, edge, the edge's other fin, sense.
    let around = [
        (faces[0], 1, 0, fins[2], "-"),
        (faces[1], 1, 1, fins[3], "+"),
        (faces[2], loops[3], 0, fins[0], "+"),
        (faces[2], 1, 1, fins[1], "-"),
    ];
    for (i, (face, next, edge, other, sense)) in around.into_iter().enumerate() {
        w.node(
            15,
            loops[i],
            &[
                ("fin", Pointers(&[fins[i]])),
                ("face", Pointers(&[face])),
                ("next", Pointers(&[next])),
            ],
        );
        w.node(
            17,
            fins[i],
            &[
                ("loop", Pointers(&[loops[i]])),
                ("forward", Pointers(&[fins[i]])),
                ("backward", Pointers(&[fins[i]])),
                ("other", Pointers(&[other])),
                ("edge", Pointers(&[edges[edge]])),
                ("sense", Text(sense)),
            ],
        );
    }
    let (x, z, down) = ([1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, 0.0, -1.0]);
    for (i, height) in [0.0, HEIGHT].into_iter().enumerate() {
        let centre = [0.0, 0.0, height];
        w.node(
            16,
            edges[i],
            &[
                ("tolerance", Doubles(&[crate::file::NULL_DOUBLE])),
                ("fin", Pointers(&[fins[i]])),
                ("curve", Pointers(&[circles[i]])),
            ],
        );
        w.node(
            31,
            circles[i],
            &[
                ("sense", Text("+")),
                ("centre", Doubles(&centre)),
                ("normal", Doubles(&z)),
                ("x_axis", Doubles(&x)),
                ("radius", Doubles(&[RADIUS])),
            ],
        );
        w.node(
            50,
            surfaces[i],
            &[
                ("sense", Text("+")),
                ("pvec", Doubles(&centre)),
                ("normal", Doubles(if i == 0 { &down } else { &z })),
                ("x_axis", Doubles(&x)),
            ],
        );
    }
    w.node(
        51,
        surfaces[2],
        &[
            ("sense", Text("+")),
            ("axis", Doubles(&z)),
            ("radius", Doubles(&[RADIUS])),
            ("x_axis", Doubles(&x)),
        ],
    );
    // Indices past 32767 take four bytes.
    for (at, owner, id) in [(40_000, body, BODY_ID), (70_000, faces[1], TOP_ID)] {
        w.node(
            81,
            at,
            &[
                ("owner", Pointers(&[owner])),
                ("fields", Pointers(&[at + 1])),
            ],
        );
        w.node(84, at + 1, &[("values", Text(id))]);
    }
    w.short(1);
    w.data
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::convert::{convert_file, texts};
    use crate::file::File;
    use mitcad_asm::brep::{Curve, Surface};

    #[test]
    fn a_cylinder_reads_in_both_byte_orders() {
        for big in [false, true] {
            let file = File::parse(&cylinder(big)).unwrap();
            assert_eq!(file.ints(2, "added").unwrap(), [7, 8]);
            let bodies = convert_file(&file);
            assert_eq!(bodies.len(), 1);
            let b = &bodies[0];
            assert!(b.issues.is_empty(), "{:?}", b.issues);
            assert_eq!((b.skipped_faces, b.unknown_edges), (0, 0));
            assert_eq!(b.face_records, [10, 11, 12]);
            assert_eq!((b.body.faces.len(), b.body.edges.len()), (3, 2));
            assert!(b.body.faces.iter().all(|f| !f.reversed));
            assert_eq!(b.body.faces[2].loops.len(), 2);
            // Metres become millimetres.
            let radius = |c: &Curve| match c {
                Curve::Ellipse { major, .. } => *major,
                other => panic!("no circle: {other:?}"),
            };
            assert!(
                b.body
                    .curves
                    .iter()
                    .all(|c| (radius(c) - 5.0).abs() < 1e-12)
            );
            assert!(matches!(b.body.surfaces[0], Surface::Plane { .. }));
            let ids = texts(&file);
            assert_eq!(ids[&2], [BODY_ID]);
            assert_eq!(ids[&11], [TOP_ID]);
        }
    }

    #[test]
    fn damaged_files_are_errors() {
        let data = cylinder(false);
        for n in 0..data.len() {
            assert!(File::parse(&data[..n]).is_err(), "{n} bytes read");
        }
        // Any byte changed: an error or bodies, never a panic.
        for i in 0..data.len() {
            for v in [0, 1, 0x7f, 0xff] {
                let mut changed = data.clone();
                changed[i] = v;
                if let Ok(file) = File::parse(&changed) {
                    let _ = (convert_file(&file), texts(&file));
                }
            }
        }
    }
}
