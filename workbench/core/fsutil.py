"""Windows dosya kilitlerine dayanıklı dosya sistemi yardımcıları (Qt'siz; çekirdek ve motorlar ortak kullanır).

Windows'ta virüs tarayıcı, arama dizinleyicisi, Gezgin önizlemesi ya da açık bir ParaView, yeni yazılmış bir dosyayı
kısa süre kilitleyebilir; ``os.replace``/``rename``/``rmtree`` bu durumda ``PermissionError`` (WinError 5/32) verir.
Bu yardımcılar kısa, artan beklemeyle yeniden dener; kalıcı kilitte anlaşılır bir ileti ile hata verir.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Callable, TypeVar

T = TypeVar("T")

ATTEMPTS = 10
FIRST_DELAY = 0.1
MAX_DELAY = 1.0

LOCK_HINT = "ParaView/Gezgin açık olabilir"


class FileLockedError(PermissionError):
    """Yeniden denemelere rağmen kilitli kalan dosya/dizin."""


def _delays(attempts: int, first: float, max_delay: float):
    d = first
    for _ in range(max(0, attempts - 1)):
        yield d
        d = min(max_delay, d * 2)


def retry_on_lock(fn: Callable[..., T], *args, attempts: int = ATTEMPTS, first: float = FIRST_DELAY,
                  max_delay: float = MAX_DELAY, sleep: Callable[[float], None] | None = None, **kwargs) -> T:
    """fn(*args, **kwargs) — PermissionError'da (0.1, 0.2, 0.4, 0.8, 1, 1 … s) beklemeyle en çok `attempts` kez dener."""
    sleep = sleep or time.sleep
    last: PermissionError | None = None
    for delay in list(_delays(attempts, first, max_delay)) + [None]:
        try:
            return fn(*args, **kwargs)
        except PermissionError as exc:
            last = exc
            if delay is None:
                break
            sleep(delay)
    assert last is not None
    raise last


def replace(src: str | os.PathLike, dst: str | os.PathLike, **kw) -> None:
    """os.replace — kilitte yeniden dener; sonunda FileLockedError (anlaşılır ileti)."""
    try:
        retry_on_lock(os.replace, src, dst, **kw)
    except PermissionError as exc:
        raise FileLockedError(f"Dosya kilitli: {dst} — {LOCK_HINT} ({exc})") from exc


def rmtree(path: str | os.PathLike, what: str = "dizin", **kw) -> None:
    """Dizini sil; kilitte yeniden dener. Silinemezse FileLockedError: 'dizin kilitli: … — ParaView/Gezgin açık olabilir'."""
    p = Path(path)

    def _rm():
        if not p.exists():
            return
        errors: list[tuple[str, BaseException]] = []

        def onerr(_fn, fpath, exc):
            errors.append((fpath, exc if isinstance(exc, BaseException) else exc[1]))

        try:
            shutil.rmtree(p, onexc=onerr)              # Python ≥ 3.12
        except TypeError:                               # pragma: no cover - eski Python
            shutil.rmtree(p, onerror=lambda f, fp, ei: onerr(f, fp, ei))
        if p.exists():
            first_path, first_exc = errors[0] if errors else (str(p), None)
            raise PermissionError(f"{first_path}: {first_exc}")

    try:
        retry_on_lock(_rm, **kw)
    except PermissionError as exc:
        raise FileLockedError(f"{what} kilitli: {p} — {LOCK_HINT} ({exc})") from exc
    except OSError as exc:
        raise FileLockedError(f"{what} silinemedi: {p} — {LOCK_HINT} ({exc})") from exc
