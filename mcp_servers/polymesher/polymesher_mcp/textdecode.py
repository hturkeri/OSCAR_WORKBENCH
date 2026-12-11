"""Araç çıktısı çözme (workbench/engines/base.py `decode_line` mantığının kopyası; içe aktarılmaz).

Önce UTF-8; olmazsa yerel ANSI kod sayfası (Türkçe Windows'ta cp1254); son çare UTF-8 + 'replace'.
"""
from __future__ import annotations

import locale
import os
from pathlib import Path

_UTF8_LIKE = ("utf8", "ascii", "ansix3.41968", "usascii")


def _fallback_encoding() -> str:
    enc = locale.getpreferredencoding(False) or "cp1254"
    if enc.lower().replace("-", "").replace("_", "") in _UTF8_LIKE:
        enc = "cp1254"  # UTF-8 yereli ama girdi UTF-8 değil: Türkçe Windows aracı varsay
    return enc


def decode_line(raw: bytes) -> str:
    """Tek satırı çöz; sondaki \\r\\n atılır."""
    try:
        return raw.decode("utf-8").rstrip("\r\n")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode(_fallback_encoding()).rstrip("\r\n")
    except (UnicodeDecodeError, LookupError):
        return raw.decode("utf-8", errors="replace").rstrip("\r\n")


def split_lines(data: bytes) -> list[str]:
    """Bayt bloğunu satırlara ayırıp her satırı ayrı çöz (karışık kodlamalı loglar için).

    Sondaki yeni satırdan sonraki boş parça satır sayılmaz."""
    if not data:
        return []
    parts = data.split(b"\n")
    if parts and parts[-1] == b"":
        parts.pop()
    return [decode_line(p) for p in parts]


def read_lines(path: str | os.PathLike, max_bytes: int | None = None) -> list[str]:
    """Dosyayı satır satır çöz. `max_bytes` verilirse yalnız son max_bytes bayt okunur (ilk yarım satır atılır)."""
    p = Path(path)
    with open(p, "rb") as fh:
        if max_bytes is not None:
            size = fh.seek(0, os.SEEK_END)
            if size > max_bytes:
                fh.seek(size - max_bytes)
                data = fh.read()
                nl = data.find(b"\n")
                data = data[nl + 1:] if nl >= 0 else data
                return split_lines(data)
            fh.seek(0)
        return split_lines(fh.read())


def read_text(path: str | os.PathLike) -> str:
    """Bütün dosyayı metin olarak çöz (UTF-8, olmazsa satır satır yedek kodlama)."""
    data = Path(path).read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return "\n".join(split_lines(data))
