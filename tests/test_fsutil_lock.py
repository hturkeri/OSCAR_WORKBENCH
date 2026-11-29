"""Windows dosya kilidi yardımcıları: PermissionError'da geri çekilmeli yeniden deneme ve anlaşılır ileti."""
from __future__ import annotations

import os
import shutil

import pytest

from workbench.core import fsutil


def test_replace_retries_then_succeeds(tmp_path, monkeypatch):
    src, dst = tmp_path / "a.tmp", tmp_path / "a.json"
    src.write_text("1")
    real = os.replace
    calls, sleeps = [], []

    def flaky(a, b):
        calls.append(1)
        if len(calls) < 4:
            raise PermissionError(32, "Başka bir işlem kullanıyor")
        return real(a, b)
    monkeypatch.setattr(fsutil.os, "replace", flaky)
    monkeypatch.setattr(fsutil.time, "sleep", sleeps.append)
    fsutil.replace(src, dst)
    assert dst.read_text() == "1" and len(calls) == 4
    assert sleeps == [0.1, 0.2, 0.4]


def test_replace_gives_up_with_message(tmp_path, monkeypatch):
    sleeps = []

    def locked(a, b):
        raise PermissionError(5, "Erişim engellendi")
    monkeypatch.setattr(fsutil.os, "replace", locked)
    monkeypatch.setattr(fsutil.time, "sleep", sleeps.append)
    with pytest.raises(fsutil.FileLockedError, match="kilitli.*ParaView/Gezgin açık olabilir"):
        fsutil.replace(tmp_path / "x", tmp_path / "y")
    assert len(sleeps) == 9 and max(sleeps) == 1.0


def test_rmtree_locked_message(tmp_path, monkeypatch):
    d = tmp_path / "case"
    (d / "constant").mkdir(parents=True)
    (d / "constant" / "f").write_text("x")
    monkeypatch.setattr(fsutil.time, "sleep", lambda s: None)
    monkeypatch.setattr(fsutil.shutil, "rmtree", lambda p, **kw: None)   # hiçbir şey silinemiyor (kilit)
    with pytest.raises(fsutil.FileLockedError, match=r"Vaka dizini kilitli: .*case — ParaView/Gezgin açık olabilir"):
        fsutil.rmtree(d, what="Vaka dizini")


def test_rmtree_ok_and_missing(tmp_path):
    d = tmp_path / "x" / "y"
    d.mkdir(parents=True)
    fsutil.rmtree(tmp_path / "x")
    assert not (tmp_path / "x").exists()
    fsutil.rmtree(tmp_path / "yok")


def test_write_json_atomic_and_project_save_use_retry(tmp_path, monkeypatch):
    from workbench.core.project import Project
    from workbench.engines.base import write_json_atomic
    real = os.replace
    n = {"c": 0}

    def flaky(a, b):
        n["c"] += 1
        if n["c"] % 2:
            raise PermissionError(32, "kilitli")
        return real(a, b)
    monkeypatch.setattr(fsutil.os, "replace", flaky)
    monkeypatch.setattr(fsutil.time, "sleep", lambda s: None)
    write_json_atomic(tmp_path / "a.json", {"k": 1})
    assert (tmp_path / "a.json").exists()
    p = Project()
    p.add_system("geometry")
    p.save(tmp_path / "p.wbpj")
    assert Project.load(tmp_path / "p.wbpj").systems["A"].template_id == "geometry"
    assert shutil is not None
