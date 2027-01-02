// SPDX-License-Identifier: MIT
//! The nodes of a binary transmit file.
//!
//! | Bytes | Contents |
//! |---|---|
//! | 1 or 4 | `B` (little-endian, lengths of the texts u32), or `PS` and two zeros (big-endian, lengths u16) |
//! | n | a comment after its length: `: TRANSMIT FILE created by modeller version <n>` |
//! | n | the schema after its length: `SCH_<version>_<schema>_<base>` |
//! | u16 | the number of node types |
//! | u32 | the size of the user fields (0) |
//! | | the nodes, up to a node of type 1 |
//!
//! A node: u16 type; the first of its type then describes the type (below);
//! a u32 length when the type's last field is of variable length; its index;
//! its fields. An index or pointer below 32767 is an i16; a larger one the
//! i16 `-(n % 32767 + 1)` and the u16 `n / 32767`. Pointer 1 is none.
//!
//! The description of a type is 255 when it is as in the base schema (13006),
//! else the number of its fields and one letter per edit of the base type's
//! fields: `C` keeps the next, `D` drops it, `I` inserts a new one before it,
//! `A` adds one at the end, `Z` ends. A new field is its name (u8 length), a
//! u16 pointer class, a u16 count (1 for a single value, 2 for the variable
//! length of the node, n + 1 for n values) and, for class 0, the type (u8
//! length). A type the base schema lacks is described by the number of its
//! fields, its name and a text (u8 lengths), its fields as new ones, and a
//! byte that is 1 when the last is of variable length.

use std::collections::HashMap;
use std::fmt;

use crate::schema::{self, Count, Field, Kind};

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct XtError(pub String);

impl fmt::Display for XtError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for XtError {}

pub type Result<T> = std::result::Result<T, XtError>;

pub(crate) fn error<T>(message: impl Into<String>) -> Result<T> {
    Err(XtError(message.into()))
}

/// The values of a field.
#[derive(Clone, Debug, PartialEq)]
pub enum Values {
    Ints(Vec<i64>),
    Doubles(Vec<f64>),
    Text(Vec<u8>),
}

/// The type of a node: its number and its fields in this file.
#[derive(Clone, Debug)]
pub struct NodeType {
    pub number: u16,
    pub fields: Vec<Field>,
}

#[derive(Clone, Debug)]
pub struct Node {
    /// Index in [`File::types`].
    kind: usize,
    values: Vec<Values>,
}

/// A parsed transmit file.
pub struct File {
    pub schema: String,
    pub types: Vec<NodeType>,
    pub nodes: HashMap<u32, Node>,
    /// The nodes' indices in file order.
    pub order: Vec<u32>,
}

/// The value the format writes for an unset double.
pub const NULL_DOUBLE: f64 = -3.14158e13;

struct Reader<'a> {
    data: &'a [u8],
    pos: usize,
    big: bool,
}

macro_rules! number {
    ($name:ident, $type:ty, $size:expr) => {
        fn $name(&mut self) -> Result<$type> {
            let mut a = [0u8; $size];
            a.copy_from_slice(self.take($size)?);
            Ok(if self.big {
                <$type>::from_be_bytes(a)
            } else {
                <$type>::from_le_bytes(a)
            })
        }
    };
}

impl<'a> Reader<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        match self
            .pos
            .checked_add(n)
            .and_then(|e| self.data.get(self.pos..e))
        {
            Some(s) => {
                self.pos += n;
                Ok(s)
            }
            None => error(format!("the data ends at byte {}", self.pos)),
        }
    }

    number!(u16, u16, 2);
    number!(i16, i16, 2);
    number!(u32, u32, 4);
    number!(i32, i32, 4);
    number!(f64, f64, 8);

    fn byte(&mut self) -> Result<u8> {
        Ok(self.take(1)?[0])
    }

    /// The length of one of the file's first texts.
    fn length(&mut self) -> Result<usize> {
        Ok(if self.big {
            usize::from(self.u16()?)
        } else {
            self.u32()? as usize
        })
    }

    fn index(&mut self) -> Result<u32> {
        let low = i32::from(self.i16()?);
        if low >= 0 {
            return Ok(low.unsigned_abs());
        }
        let high = u32::from(self.u16()?);
        Ok(high * 32767 + (-low - 1).unsigned_abs())
    }

    fn short_text(&mut self) -> Result<String> {
        let n = usize::from(self.byte()?);
        Ok(String::from_utf8_lossy(self.take(n)?).into_owned())
    }

    /// A new field of an edited type.
    fn field(&mut self) -> Result<Field> {
        let name = self.short_text()?;
        let class = self.u16()?;
        let count = self.u16()?;
        let kind = if class == 0 {
            let text = self.short_text()?;
            text.bytes()
                .next()
                .and_then(Kind::of)
                .ok_or_else(|| XtError(format!("field {name} of unknown type {text:?}")))?
        } else {
            Kind::Pointer
        };
        Ok(Field {
            name,
            kind,
            count: match count {
                0 | 1 => Count::Fixed(1),
                2 => Count::Variable,
                n => Count::Fixed(usize::from(n) - 1),
            },
        })
    }

    /// The fields of a type at its first node.
    fn node_type(&mut self, number: u16) -> Result<NodeType> {
        let count = self.byte()?;
        let base = schema::base(number);
        if count == 255 {
            return match base {
                Some(fields) => Ok(NodeType { number, fields }),
                None => error(format!("node type {number} is not described")),
            };
        }
        let Some(base) = base else {
            self.short_text()?; // the type's name
            self.short_text()?; // and what it is
            let mut fields = (0..count)
                .map(|_| self.field())
                .collect::<Result<Vec<_>>>()?;
            if self.byte()? != 0
                && let Some(last) = fields.last_mut()
            {
                last.count = Count::Variable;
            }
            return Ok(NodeType { number, fields });
        };
        let mut old = base.into_iter();
        let mut fields = Vec::new();
        loop {
            let at = self.pos;
            match self.byte()? {
                b'C' => match old.next() {
                    Some(f) => fields.push(f),
                    None => return error(format!("node type {number} keeps an unknown field")),
                },
                b'D' => {
                    old.next();
                }
                b'I' | b'A' => fields.push(self.field()?),
                b'Z' => break,
                other => {
                    return error(format!(
                        "node type {number}: unknown edit {other} at byte {at}"
                    ));
                }
            }
        }
        if fields.len() != usize::from(count) {
            return error(format!(
                "node type {number} has {} fields instead of {count}",
                fields.len()
            ));
        }
        Ok(NodeType { number, fields })
    }

    fn values(&mut self, field: &Field, length: usize) -> Result<Values> {
        let n = match field.count {
            Count::Fixed(n) => n,
            Count::Variable => length,
        };
        let size = match field.kind {
            Kind::Char | Kind::Byte | Kind::Logical => 1,
            Kind::Short | Kind::Wide | Kind::Pointer => 2,
            Kind::Int => 4,
            Kind::Double => 8,
            Kind::Doubles(k) => 8 * k,
        };
        // Checked before anything is reserved for it.
        if n.checked_mul(size)
            .is_none_or(|b| b > self.data.len() - self.pos)
        {
            return error(format!("field {} is longer than the data", field.name));
        }
        Ok(match field.kind {
            Kind::Char => Values::Text(self.take(n)?.to_vec()),
            Kind::Byte | Kind::Logical => {
                Values::Ints(self.take(n)?.iter().map(|&b| i64::from(b)).collect())
            }
            Kind::Short => Values::Ints(
                (0..n)
                    .map(|_| Ok(i64::from(self.i16()?)))
                    .collect::<Result<_>>()?,
            ),
            Kind::Wide => Values::Ints(
                (0..n)
                    .map(|_| Ok(i64::from(self.u16()?)))
                    .collect::<Result<_>>()?,
            ),
            Kind::Int => Values::Ints(
                (0..n)
                    .map(|_| Ok(i64::from(self.i32()?)))
                    .collect::<Result<_>>()?,
            ),
            Kind::Pointer => Values::Ints(
                (0..n)
                    .map(|_| Ok(i64::from(self.index()?)))
                    .collect::<Result<_>>()?,
            ),
            Kind::Double => Values::Doubles((0..n).map(|_| self.f64()).collect::<Result<_>>()?),
            Kind::Doubles(k) => {
                Values::Doubles((0..n * k).map(|_| self.f64()).collect::<Result<_>>()?)
            }
        })
    }
}

impl File {
    pub fn parse(data: &[u8]) -> Result<File> {
        let big = match data {
            [b'P', b'S', 0, 0, ..] => true,
            [b'B', ..] => false,
            _ => return error("not a binary transmit file"),
        };
        let mut r = Reader {
            data,
            pos: if big { 4 } else { 1 },
            big,
        };
        let comment = r.length()?;
        if !r.take(comment)?.starts_with(b": TRANSMIT FILE") {
            return error("not a binary transmit file");
        }
        let n = r.length()?;
        let schema = String::from_utf8_lossy(r.take(n)?).into_owned();
        // Files without their own node types (before version 14) end in the
        // schema's number alone.
        if !schema.ends_with("_13006") || schema.split('_').count() != 4 {
            return error(format!("unsupported schema {schema}"));
        }
        r.u16()?; // the number of node types
        if r.u32()? != 0 {
            return error("transmit files with user fields are not supported");
        }
        let mut file = File {
            schema,
            types: Vec::new(),
            nodes: HashMap::new(),
            order: Vec::new(),
        };
        let mut known: HashMap<u16, usize> = HashMap::new();
        loop {
            let at = r.pos;
            let number = r.u16()?;
            if number == 1 {
                break;
            }
            let kind = match known.get(&number) {
                Some(&kind) => kind,
                None => {
                    let t = r
                        .node_type(number)
                        .map_err(|e| XtError(format!("{e} (at byte {at})")))?;
                    file.types.push(t);
                    known.insert(number, file.types.len() - 1);
                    file.types.len() - 1
                }
            };
            let fields = &file.types[kind].fields;
            let length = if fields.iter().any(|f| f.count == Count::Variable) {
                r.u32()? as usize
            } else {
                0
            };
            let index = r.index()?;
            let values = fields
                .iter()
                .map(|f| r.values(f, length))
                .collect::<Result<Vec<_>>>()
                .map_err(|e| XtError(format!("node {index} of type {number}: {e}")))?;
            if file.nodes.insert(index, Node { kind, values }).is_some() {
                return error(format!("node {index} occurs twice (at byte {at})"));
            }
            file.order.push(index);
        }
        Ok(file)
    }

    /// The type number of node `index`; `None` when there is no such node
    /// (1 is none).
    pub fn type_of(&self, index: u32) -> Option<u16> {
        self.nodes.get(&index).map(|n| self.types[n.kind].number)
    }

    /// The indices of the nodes of type `number`, in file order.
    pub fn of_type(&self, number: u16) -> impl Iterator<Item = u32> {
        self.order
            .iter()
            .copied()
            .filter(move |i| self.type_of(*i) == Some(number))
    }

    pub fn values(&self, index: u32, field: &str) -> Result<&Values> {
        let Some(node) = self.nodes.get(&index) else {
            return error(format!("there is no node {index}"));
        };
        let kind = &self.types[node.kind];
        match kind.fields.iter().position(|f| f.name == field) {
            Some(i) => Ok(&node.values[i]),
            None => error(format!(
                "node {index} of type {} has no field {field}",
                kind.number
            )),
        }
    }

    pub fn ints(&self, index: u32, field: &str) -> Result<&[i64]> {
        match self.values(index, field)? {
            Values::Ints(v) => Ok(v),
            _ => error(format!("field {field} of node {index} holds no integers")),
        }
    }

    pub fn int(&self, index: u32, field: &str) -> Result<i64> {
        self.ints(index, field)?
            .first()
            .copied()
            .ok_or_else(|| XtError(format!("field {field} of node {index} is empty")))
    }

    pub fn doubles(&self, index: u32, field: &str) -> Result<&[f64]> {
        match self.values(index, field)? {
            Values::Doubles(v) => Ok(v),
            _ => error(format!("field {field} of node {index} holds no doubles")),
        }
    }

    pub fn double(&self, index: u32, field: &str) -> Result<f64> {
        self.doubles(index, field)?
            .first()
            .copied()
            .ok_or_else(|| XtError(format!("field {field} of node {index} is empty")))
    }

    pub fn vector(&self, index: u32, field: &str) -> Result<[f64; 3]> {
        match self.doubles(index, field)? {
            [x, y, z, ..] => Ok([*x, *y, *z]),
            _ => error(format!("field {field} of node {index} is no vector")),
        }
    }

    pub fn character(&self, index: u32, field: &str) -> Result<u8> {
        match self.values(index, field)? {
            Values::Text(v) if !v.is_empty() => Ok(v[0]),
            _ => error(format!("field {field} of node {index} is no character")),
        }
    }

    pub fn text(&self, index: u32, field: &str) -> Result<String> {
        match self.values(index, field)? {
            Values::Text(v) => Ok(String::from_utf8_lossy(v).into_owned()),
            _ => error(format!("field {field} of node {index} is no text")),
        }
    }

    /// The nodes a field points to, `None` for the pointer 1.
    pub fn pointers(&self, index: u32, field: &str) -> Result<Vec<Option<u32>>> {
        Ok(self
            .ints(index, field)?
            .iter()
            .map(|&p| u32::try_from(p).ok().filter(|p| *p > 1))
            .collect())
    }

    pub fn pointer(&self, index: u32, field: &str) -> Result<Option<u32>> {
        Ok(self.pointers(index, field)?.first().copied().flatten())
    }

    /// The nodes of the list from `first` on, linked by `next`.
    pub fn list(&self, first: Option<u32>, next: &str) -> Result<Vec<u32>> {
        let mut out = Vec::new();
        let mut at = first;
        while let Some(i) = at {
            if out.len() >= self.nodes.len() {
                return error(format!("a list of nodes linked by {next} does not end"));
            }
            out.push(i);
            at = self.pointer(i, next)?;
        }
        Ok(out)
    }
}
