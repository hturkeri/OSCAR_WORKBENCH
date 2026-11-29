"""Hücre durumları (SPEC §3)."""
from __future__ import annotations

from enum import Enum


class CellState(str, Enum):
    """Şema hücresi durumu."""

    UNFULFILLED = "unfulfilled"        # ? giriş verisi yok
    ATTENTION = "attention"            # ! eksik ayar (validate uyarısı)
    REFRESH_REQUIRED = "refresh"       # ↻ üst veri değişti, yalnız aktarım
    UPDATE_REQUIRED = "update"         # ⚡ yeniden hesap
    UP_TO_DATE = "uptodate"            # ✓
    FAILED = "failed"                  # ✗
    INTERRUPTED = "interrupted"        # ⏸
    PENDING = "pending"                # ⧗

    def __str__(self) -> str:  # json/log dostu
        return self.value


STATE_SYMBOLS: dict[CellState, str] = {
    CellState.UNFULFILLED: "?",
    CellState.ATTENTION: "!",
    CellState.REFRESH_REQUIRED: "↻",
    CellState.UPDATE_REQUIRED: "⚡",
    CellState.UP_TO_DATE: "✓",
    CellState.FAILED: "✗",
    CellState.INTERRUPTED: "⏸",
    CellState.PENDING: "⧗",
}

STATE_TITLES: dict[CellState, str] = {
    CellState.UNFULFILLED: "Giriş verisi yok",
    CellState.ATTENTION: "Dikkat gerekiyor",
    CellState.REFRESH_REQUIRED: "Yenileme gerekli",
    CellState.UPDATE_REQUIRED: "Güncelleme gerekli",
    CellState.UP_TO_DATE: "Güncel",
    CellState.FAILED: "Güncelleme başarısız",
    CellState.INTERRUPTED: "Kesildi",
    CellState.PENDING: "Çalışıyor / kuyrukta",
}


def needs_work(state: CellState) -> bool:
    """Güncelleme ile ele alınması gereken durum mu."""
    return state in (
        CellState.REFRESH_REQUIRED,
        CellState.UPDATE_REQUIRED,
        CellState.FAILED,
        CellState.INTERRUPTED,
        CellState.ATTENTION,
        CellState.PENDING,
    )
