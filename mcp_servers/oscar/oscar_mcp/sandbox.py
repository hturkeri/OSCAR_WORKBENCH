"""Yol sanal alanı (polyMesher MCP sandbox.py ile aynı kurallar).

Her araç yolu `Sandbox.resolve` üzerinden geçer:
* NUL, `\\\\?\\` / `\\\\.\\` önekleri, (kök UNC değilse) UNC yolları, NTFS alternatif veri akışları ve Windows aygıt adları
  reddedilir;
* `~` açılır; göreli yollar `base`'e (verilmezse work_dir'e) eklenir;
* `os.path.realpath` (sembolik bağ / junction izlenir) + `normcase` sonrası köklerle `commonpath` denetimi yapılır;
* yazmada yol yazılabilir bir kökte olmalı ve `bilesenler/`, state_dir içinde olmamalıdır.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Literal

from .config import ServerConfig
from .errors import OscarMcpError as PmMcpError

IS_WINDOWS = sys.platform == "win32"

_DEVICE_NAMES = {"con", "prn", "aux", "nul", "conin$", "conout$",
                 *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def is_unc(s: str) -> bool:
    return (s.startswith("\\\\") or s.startswith("//")) and not s.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./"))


def check_path_syntax(s: str, *, windows: bool = IS_WINDOWS, unc_allowed: bool = False) -> None:
    """Yol metnini (çözmeden) denetle; uygunsuzsa PmMcpError.

    `windows=True` Windows kurallarını uygular (testlerde Linux'ta da çağrılabilir)."""
    if not s or not s.strip():
        raise PmMcpError("Boş yol verildi.", code="path_invalid")
    if "\x00" in s:
        raise PmMcpError("Yol NUL karakteri içeriyor.", code="path_invalid")
    if s.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./", "\\??\\")):
        raise PmMcpError(f"Aygıt / uzun yol önekli yollar kabul edilmez: {s}", code="path_invalid")
    if windows:
        if is_unc(s) and not unc_allowed:
            raise PmMcpError(f"Ağ (UNC) yolları yalnız UNC bir kök tanımlıysa kabul edilir: {s}", code="path_denied")
        rest = s[2:] if _DRIVE_RE.match(s) else s
        if ":" in rest:
            raise PmMcpError(f"NTFS alternatif veri akışı (':') içeren yollar kabul edilmez: {s}", code="path_invalid")
        for part in re.split(r"[\\/]+", rest):
            base = part.split(".")[0].strip().lower()
            if base in _DEVICE_NAMES:
                raise PmMcpError(f"Windows aygıt adı içeren yol kabul edilmez: {s}", code="path_invalid")
    else:
        if s.startswith("\\\\"):
            raise PmMcpError(f"Ağ (UNC) yolları kabul edilmez: {s}", code="path_denied")


def unc_allowed_for_roots(resolved_roots) -> bool:
    """UNC yollarına izin: çözülmüş (realpath) köklerden biri UNC ise. Eşlenmiş sürücü (ör. Z:) realpath ile UNC'ye
    açılabildiği için ham kök metnine değil çözülmüş köke bakılır."""
    return any(is_unc(str(rn)) for rn in resolved_roots)


def _norm(p: str | os.PathLike) -> str:
    return os.path.normcase(os.path.realpath(os.fspath(p)))


def _within(child: str, parent: str) -> bool:
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:  # farklı sürücüler
        return False


class Sandbox:
    def __init__(self, cfg: ServerConfig) -> None:
        self.cfg = cfg
        self._roots = [(_norm(r.path), r) for r in cfg.roots]
        self._deny = [_norm(d) for d in cfg.deny_write]
        self._unc_allowed = unc_allowed_for_roots(rn for rn, _ in self._roots)

    # ----------------------------------------------------------------------------- denetimler
    def _root_for(self, n: str) -> list:
        return [r for rn, r in self._roots if _within(n, rn)]

    def readable(self, p: Path) -> bool:
        """Çözülmüş (realpath) yol bir kökün içinde mi?"""
        return bool(self._root_for(_norm(p)))

    def writable(self, p: Path) -> bool:
        """Çözülmüş yol yazılabilir bir kökün içinde ve yasaklı bölgelerin dışında mı?"""
        n = _norm(p)
        if any(_within(n, d) for d in self._deny):
            return False
        return any(r.writable for r in self._root_for(n))

    def describe(self) -> list[dict]:
        out = []
        for r in self.cfg.roots:
            out.append({"path": str(r.path), "writable": bool(r.writable), "name": r.name,
                        "exists": r.path.is_dir()})
        return out

    # ----------------------------------------------------------------------------- çözümleme
    def resolve(self, p: str | os.PathLike, *, base: Path | None = None, must_exist: bool = False,
                write: bool = False, kind: Literal["file", "dir", "any"] = "any") -> Path:
        s = os.fspath(p)
        if not isinstance(s, str):
            raise PmMcpError("Yol metin olmalı.", code="path_invalid")
        check_path_syntax(s, unc_allowed=self._unc_allowed)
        q = Path(s).expanduser()
        if not q.is_absolute():
            b = Path(base) if base is not None else self.cfg.work_dir
            if not b.is_absolute():
                b = self.cfg.work_dir / b
            q = b / q
        real = Path(os.path.realpath(q))
        n = os.path.normcase(str(real))
        if not self._root_for(n):
            raise PmMcpError(f"Yol izin verilen köklerin dışında: {s} -> {real}. İzinli kökler: "
                             + ", ".join(str(r.path) for r in self.cfg.roots), code="path_denied",
                             details={"path": str(real)})
        if write:
            if any(_within(n, d) for d in self._deny):
                raise PmMcpError(f"Bu konuma yazılamaz (bilesenler/ ve sunucu durum klasörü "
                                 f"salt okunurdur): {real}. Önce vakayı çalışma klasörüne kopyalayın (copy_case).",
                                 code="path_readonly", details={"path": str(real)})
            if not any(r.writable for r in self._root_for(n)):
                raise PmMcpError(f"Bu konum salt okunur bir kökte: {real}. Yazılabilir kökler: "
                                 + ", ".join(str(r.path) for r in self.cfg.roots if r.writable),
                                 code="path_readonly", details={"path": str(real)})
        if must_exist and not real.exists():
            raise PmMcpError(f"Bulunamadı: {real}", code="not_found", details={"path": str(real)})
        if real.exists():
            if kind == "file" and not real.is_file():
                raise PmMcpError(f"Bir dosya bekleniyordu: {real}", code="path_invalid")
            if kind == "dir" and not real.is_dir():
                raise PmMcpError(f"Bir klasör bekleniyordu: {real}", code="path_invalid")
        return real
