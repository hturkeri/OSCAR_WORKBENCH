"""Bounded, standalone SAB token/record reader (no Ansys runtime).

The binary tags are cross-checked against the MIT-licensed ezdxf SAB format
reference: https://github.com/mozman/ezdxf/blob/master/src/ezdxf/acis/const.py
Geometry semantics are decoded separately; opaque records are never presented
as reconstructed geometry. Byte offsets are retained for investigation.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import struct


class SabError(ValueError):
    pass


@dataclass(frozen=True)
class Token:
    tag: int
    value: object
    offset: int


@dataclass(frozen=True)
class Record:
    index: int
    name: str
    tokens: tuple[Token, ...]
    offset: int


@dataclass
class SabDocument:
    header: dict
    records: list[Record]

    def inventory(self):
        return dict(sorted(Counter(r.name for r in self.records).items()))

    def validate_references(self):
        for r in self.records:
            for t in r.tokens:
                if t.tag == 12 and not (-1 <= t.value < len(self.records)):
                    raise SabError(f"Invalid reference {t.value} at byte {t.offset}, record {r.index}")


class _Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.pos = 0
        self.compressed_names = False
        self.name_dictionary = {}

    def take(self, size):
        if size < 0 or size > len(self.data) - self.pos:
            raise SabError(f"Truncated SAB at byte {self.pos}: need {size} bytes")
        start = self.pos
        self.pos += size
        return self.data[start:self.pos]

    def number(self, fmt):
        return struct.unpack('<' + fmt, self.take(struct.calcsize('<' + fmt)))[0]

    def token(self):
        offset = self.pos
        tag = self.number('B')
        if tag in (4, 12, 21):
            value = self.number('i')
        elif tag in (6, 23):
            value = self.number('d')
        elif tag in (7, 13, 14, 18):
            size = self.number('i' if tag == 18 else 'B')
            value = bytes(self.take(size)).decode('utf-8', errors='surrogateescape')
            raw = value.encode('utf-8', errors='surrogateescape')
            if self.compressed_names and tag in (13, 14) and len(raw) >= 5 and raw[-5] == 37:
                key = struct.unpack('<I', raw[-4:])[0]
                prefix = raw[:-5].decode('utf-8', errors='surrogateescape')
                if prefix:
                    if key in self.name_dictionary and self.name_dictionary[key] != prefix:
                        raise SabError(f'Conflicting name dictionary key {key}')
                    self.name_dictionary[key] = prefix
                elif key not in self.name_dictionary:
                    raise SabError(f'Unknown name dictionary key {key} at byte {offset}')
                value = self.name_dictionary[key]
        elif tag in (10, 11):
            value = tag == 10
        elif tag in (15, 16, 17):
            value = None
        elif tag in (19, 20):
            value = struct.unpack('<3d', self.take(24))
        else:
            raise SabError(f"Unsupported SAB tag 0x{tag:02x} at byte {offset}")
        if isinstance(value, float) and not math.isfinite(value):
            raise SabError(f"Non-finite number at byte {offset}")
        if isinstance(value, tuple) and not all(math.isfinite(x) for x in value):
            raise SabError(f"Non-finite vector at byte {offset}")
        return Token(tag, value, offset)

    def expected(self, tag):
        t = self.token()
        if t.tag != tag:
            raise SabError(f"Expected tag {tag}, found {t.tag} at byte {t.offset}")
        return t.value


def read_sab(data: bytes, *, max_records: int = 1_000_000) -> SabDocument:
    reader = _Reader(data)
    if bytes(reader.take(len(b'ACIS BinaryFile'))) != b'ACIS BinaryFile':
        raise SabError('Expected ACIS BinaryFile signature (ASM is not supported)')
    header = dict(zip(('version', 'record_count', 'entity_count', 'flags'),
                      (reader.number('i') for _ in range(4))))
    for key in ('product', 'kernel_version', 'date'):
        header[key] = reader.expected(7)
    for key in ('units_mm', 'absolute_tolerance', 'normal_tolerance'):
        header[key] = reader.expected(6)
    if header['flags'] != 0:
        raise SabError('SAB history/flagged streams are not supported')
    if header['absolute_tolerance'] <= 0 or header['normal_tolerance'] <= 0:
        raise SabError('CAD tolerances must be positive')
    # Modern ACIS header extension: retain rather than interpreting its payload.
    if reader.pos < len(data) and data[reader.pos] in (10, 11):
        header['extended_flag'] = reader.token().value
        header['extended_string'] = reader.expected(7)
        reader.compressed_names = bool(header['extended_flag'])
    records = []
    while reader.pos < len(data):
        offset = reader.pos
        names = []
        while True:
            t = reader.token()
            if t.tag not in (13, 14):
                raise SabError(f'Expected entity name at byte {t.offset}')
            names.append(t.value)
            if t.tag == 13:
                break
        name = '-'.join(names)
        if name == 'End-of-ACIS-data':
            if reader.pos < len(data) and data[reader.pos] == 17:
                reader.pos += 1
            if reader.pos != len(data):
                raise SabError(f'History/trailing data unsupported at byte {reader.pos}')
            doc = SabDocument(header, records)
            doc.validate_references()
            return doc
        tokens = []
        depth = 0
        while True:
            t = reader.token()
            if t.tag == 17:
                if depth:
                    raise SabError(f'Unclosed subtype in record {len(records)}')
                break
            if t.tag == 15:
                depth += 1
            elif t.tag == 16:
                depth -= 1
                if depth < 0:
                    raise SabError(f'Unmatched subtype terminator at byte {t.offset}')
            tokens.append(t)
        records.append(Record(len(records), name, tuple(tokens), offset))
        if len(records) > max_records:
            raise SabError('SAB record limit exceeded')
    raise SabError('Missing End-of-ACIS-data marker')
