"""Ortak hata türü. server.py bunu ToolError'a çevirir (mesaj Türkçe)."""
from __future__ import annotations

from typing import Any


class PmMcpError(Exception):
    """Kullanıcıya gösterilecek Türkçe mesajlı hata.

    `code`: makine tarafından okunabilir kısa kod (ör. "path_denied", "max_jobs", "lock_conflict", "not_found").
    `details`: isteğe bağlı JSON-serileştirilebilir ek bilgi.
    """

    def __init__(self, message_tr: str, *, code: str = "error", details: dict[str, Any] | None = None) -> None:
        super().__init__(message_tr)
        self.message_tr = message_tr
        self.code = code
        self.details = dict(details or {})

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message_tr

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message_tr": self.message_tr, "details": self.details}
