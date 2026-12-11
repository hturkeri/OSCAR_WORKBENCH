"""Ortak hata türü. server.py bunu ToolError'a çevirir (mesaj Türkçe)."""
from __future__ import annotations

from typing import Any


class OscarMcpError(Exception):
    """Kullanıcıya gösterilecek Türkçe mesajlı hata (`code`: makine kodu, `details`: ek bilgi)."""

    def __init__(self, message_tr: str, *, code: str = "error", details: dict[str, Any] | None = None) -> None:
        super().__init__(message_tr)
        self.message_tr = message_tr
        self.code = code
        self.details = dict(details or {})

    def __str__(self) -> str:  # pragma: no cover
        return self.message_tr
