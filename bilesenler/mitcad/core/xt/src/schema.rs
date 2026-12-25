// SPDX-License-Identifier: MIT
//! The node types of base schema 13006, which every newer transmit file
//! refers to: a file describes its own node types as edits of these
//! ([`super::file`]). The layouts follow the published XT format reference
//! and were checked by reading files to their terminator.

/// The type of one element of a field.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// A character.
    Char,
    /// An unsigned byte.
    Byte,
    /// A logical (one byte).
    Logical,
    /// A 2-byte integer.
    Short,
    /// A 2-byte character.
    Wide,
    /// A 4-byte integer.
    Int,
    /// The index of another node; 1 for none.
    Pointer,
    /// A double.
    Double,
    /// This many doubles: an interval, a vector (and the point of a chart),
    /// a box.
    Doubles(usize),
}

impl Kind {
    /// The kind a schema writes as this letter.
    pub fn of(letter: u8) -> Option<Kind> {
        Some(match letter {
            b'c' => Kind::Char,
            b'u' => Kind::Byte,
            b'l' => Kind::Logical,
            b'n' => Kind::Short,
            b'w' => Kind::Wide,
            b'd' => Kind::Int,
            b'p' => Kind::Pointer,
            b'f' => Kind::Double,
            b'i' => Kind::Doubles(2),
            b'v' | b'h' => Kind::Doubles(3),
            b'b' => Kind::Doubles(6),
            _ => return None,
        })
    }
}

/// How many elements a field has.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Count {
    Fixed(usize),
    /// As many as the node says (its last field).
    Variable,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Field {
    pub name: String,
    pub kind: Kind,
    pub count: Count,
}

/// The fields every curve and surface starts with.
const GEOMETRY: &str =
    "node_id:d attributes:p owner:p next:p previous:p geometric_owner:p sense:c ";

/// `name:kind`, with a count `[n]` or `[]`; `@` stands for [`GEOMETRY`].
const BASE: &[(u16, &str)] = &[
    (
        10,
        "highest_node_id:d attributes:p attribute_chains:p list:p surface:p curve:p point:p key:p \
         res_size:f res_linear:f ref_instance:p next:p previous:p state:u owner:p type:u \
         sub_instance:p",
    ),
    (
        11,
        "node_id:d attributes:p type:u part:p transform:p assembly:p next_in_part:p \
         prev_in_part:p next_of_part:p prev_of_part:p",
    ),
    (
        12,
        "highest_node_id:d attributes:p attribute_chains:p surface:p curve:p point:p key:p \
         res_size:f res_linear:f ref_instance:p next:p previous:p state:u owner:p body_type:u \
         nom_geom_state:u shell:p boundary_surface:p boundary_curve:p boundary_point:p region:p \
         edge:p vertex:p",
    ),
    (
        13,
        "node_id:d attributes:p body:p next:p face:p edge:p vertex:p region:p front_face:p",
    ),
    (
        14,
        "node_id:d attributes:p tolerance:f next:p previous:p loop:p shell:p surface:p sense:c \
         next_on_surface:p previous_on_surface:p next_front:p previous_front:p front_shell:p",
    ),
    (15, "node_id:d attributes:p fin:p face:p next:p"),
    (
        16,
        "node_id:d attributes:p tolerance:f fin:p previous:p next:p curve:p next_on_curve:p \
         previous_on_curve:p owner:p",
    ),
    (
        17,
        "attributes:p loop:p forward:p backward:p vertex:p other:p edge:p curve:p \
         next_at_vertex:p sense:c",
    ),
    (
        18,
        "node_id:d attributes:p fin:p previous:p next:p point:p tolerance:f owner:p",
    ),
    (
        19,
        "node_id:d attributes:p body:p next:p previous:p shell:p type:c",
    ),
    (
        29,
        "node_id:d attributes:p owner:p next:p previous:p pvec:v",
    ),
    (30, "@pvec:v direction:v"),
    (31, "@centre:v normal:v x_axis:v radius:f"),
    (
        32,
        "@centre:v normal:v x_axis:v major_radius:f minor_radius:f",
    ),
    (38, "@surface:p[2] chart:p start:p end:p"),
    (
        40,
        "base_parameter:f base_scale:f chart_count:d chordal_error:f angular_error:f \
         parameter_error:f[2] hvec:h[]",
    ),
    (41, "type:c hvec:h[]"),
    (45, "vertices:f[]"),
    (50, "@pvec:v normal:v x_axis:v"),
    (51, "@pvec:v axis:v radius:f x_axis:v"),
    (
        52,
        "@pvec:v axis:v radius:f sin_half_angle:f cos_half_angle:f x_axis:v",
    ),
    (53, "@centre:v radius:f axis:v x_axis:v"),
    (
        54,
        "@centre:v axis:v major_radius:f minor_radius:f x_axis:v",
    ),
    (
        56,
        "@blend_type:c surface:p[2] spine:p range:f[2] thumb_weight:f[2] boundary:p[2] start:p \
         end:p",
    ),
    (59, "@boundary:n blend:p"),
    (60, "@check:c true_offset:l surface:p offset:f scale:f"),
    (67, "@section:p sweep:v scale:f"),
    (
        68,
        "@profile:p base:v axis:v start:v end:v start_param:f end_param:f x_axis:v scale:f",
    ),
    (
        70,
        "node_id:d owner:p next:p previous:p unused_1:p list_length:d block_length:d unused_2:p \
         list_block:p",
    ),
    (74, "n_entries:d next_block:p entries:p[]"),
    (79, "string:c[]"),
    (
        80,
        "next:p identifier:p type_id:d actions:u[8] field_names:p legal_owners:l[14] fields:u[]",
    ),
    (
        81,
        "node_id:d definition:p owner:p next:p previous:p next_of_type:p previous_of_type:p \
         fields:p[]",
    ),
    (82, "values:d[]"),
    (83, "values:f[]"),
    (84, "values:c[]"),
    (85, "values:v[]"),
    (86, "values:v[]"),
    (87, "values:v[]"),
    (88, "values:d[]"),
    (89, "values:v[]"),
    (
        90,
        "node_id:d attributes:p owner:p next:p previous:p type:c first_member:p",
    ),
    (
        91,
        "dummy_node_id:d owning_group:p owner:p next:p previous:p next_member:p \
         previous_member:p",
    ),
    (98, "values:w[]"),
    (99, "names:p[]"),
    (
        100,
        "node_id:d owner:p next:p previous:p rotation_matrix:f[9] translation_vector:v scale:f \
         flag:d perspective_vector:v",
    ),
    (
        101,
        "assembly:p attribute:p body:p transform:p surface:p curve:p point:p alive:l attrib_def:p highest_id:d current_id:d",
    ),
    (102, "string:c[]"),
    (120, "@type:c data:p tranf:p internal_geom:p[]"),
    (124, "@nurbs:p data:p"),
    (
        125,
        "original_uint:i original_vint:i extended_uint:i extended_vint:i self_int:u \
         original_u_start:c original_u_end:c original_v_start:c original_v_end:c \
         extended_u_start:c extended_u_end:c extended_v_start:c extended_v_end:c \
         analytic_form_type:c swept_form_type:c spun_form_type:c blend_form_type:c \
         analytic_form:p swept_form:p spun_form:p blend_form:p",
    ),
    (
        126,
        "u_periodic:l v_periodic:l u_degree:n v_degree:n n_u_vertices:d n_v_vertices:d \
         u_knot_type:u v_knot_type:u n_u_knots:d n_v_knots:d rational:l u_closed:l v_closed:l \
         surface_form:u vertex_dim:n bspline_vertices:p u_knot_mult:p v_knot_mult:p u_knots:p \
         v_knots:p",
    ),
    (127, "mult:n[]"),
    (128, "knots:f[]"),
    (130, "@type:c data:p tranf:p internal_geom:p[]"),
    (133, "@basis_curve:p point_1:v point_2:v parm_1:f parm_2:f"),
    (134, "@nurbs:p data:p"),
    (135, "self_int:u analytic_form:p"),
    (
        136,
        "degree:n n_vertices:d vertex_dim:n n_knots:d knot_type:u periodic:l closed:l rational:l \
         curve_form:u bspline_vertices:p knot_mult:p knots:p",
    ),
    (
        137,
        "@surface:p b_curve:p original:p tolerance_to_original:f",
    ),
    (141, "owner:p next:p previous:p shared_geometry:p"),
];

fn field(text: &str) -> Field {
    let (name, rest) = text.split_once(':').expect("a field has a kind");
    let kind = Kind::of(rest.as_bytes()[0]).expect("a known kind");
    let count = match rest[1..].trim_matches(['[', ']']) {
        "" if rest.len() > 1 => Count::Variable,
        "" => Count::Fixed(1),
        n => Count::Fixed(n.parse().expect("a count")),
    };
    Field {
        name: name.to_owned(),
        kind,
        count,
    }
}

/// The fields of node type `node` in the base schema.
pub fn base(node: u16) -> Option<Vec<Field>> {
    let (_, text) = BASE.iter().find(|(n, _)| *n == node)?;
    let (start, rest) = match text.strip_prefix('@') {
        Some(rest) => (GEOMETRY, rest),
        None => ("", *text),
    };
    Some(
        start
            .split_whitespace()
            .chain(rest.split_whitespace())
            .map(field)
            .collect(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_base_type_reads() {
        for (node, _) in BASE {
            let fields = base(*node).unwrap();
            assert!(!fields.is_empty());
            // Only the last field may be of the node's own length.
            let last = fields.len() - 1;
            assert!(fields[..last].iter().all(|f| f.count != Count::Variable));
        }
        let plane = base(50).unwrap();
        assert_eq!(plane.len(), 10);
        assert_eq!(plane[7].kind, Kind::Doubles(3));
        assert_eq!(base(9999), None);
    }
}
