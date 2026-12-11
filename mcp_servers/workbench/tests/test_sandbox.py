"""Yol sanal alanı: kökler, yasaklı klasörlere yazma reddi, kaçış, Windows yol sözdizimi."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from wbmcp_support import REPO
from workbench_mcp.config import DENY_SUBDIRS
from workbench_mcp.errors import WbMcpError
from workbench_mcp.sandbox import Sandbox, check_path_syntax


def _code(fn):
    with pytest.raises(WbMcpError) as ei:
        fn()
    return ei.value.code


def test_relative_resolves_to_work_dir(cfg, sandbox):
    p = sandbox.resolve("vaka/proje.wbpj", write=True)
    assert p == Path(os.path.realpath(cfg.work_dir / "vaka" / "proje.wbpj"))


def test_repo_writable_except_protected(sandbox):
    # depo kökü yazılabilir (ör. kullanıcı projeleri depo altında)
    assert sandbox.writable(REPO / "projelerim" / "a.wbpj")
    assert sandbox.resolve(REPO / "projelerim" / "a.wbpj", write=True)
    for d in DENY_SUBDIRS:
        assert _code(lambda d=d: sandbox.resolve(REPO / d / "x.wbpj", write=True)) == "path_readonly", d
        assert not sandbox.writable(REPO / d / "x.wbpj")
    # okunabilir
    assert sandbox.resolve(REPO / "docs" / "SPEC.md", must_exist=True, kind="file")


def test_state_dir_not_user_writable(cfg, sandbox):
    assert _code(lambda: sandbox.resolve(cfg.state_dir / "jobs" / "x.txt", write=True)) in ("path_readonly",
                                                                                             "path_denied")


def test_traversal_and_outside_denied(cfg, sandbox):
    assert _code(lambda: sandbox.resolve("../../../../../../etc/passwd")) == "path_denied"
    assert _code(lambda: sandbox.resolve("/etc/passwd")) == "path_denied"


def test_symlink_escape(cfg, sandbox, tmp_path):
    outside = tmp_path / "disari"
    outside.mkdir()
    link = cfg.work_dir / "kacis"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:  # Windows: sembolik bağ için Geliştirici Modu / yönetici yetkisi gerekir
        pytest.skip(f"sembolik bağ oluşturulamadı: {exc}")
    assert _code(lambda: sandbox.resolve("kacis/yeni.wbpj", write=True)) == "path_denied"
    link2 = cfg.work_dir / "wb"
    link2.symlink_to(REPO / "workbench", target_is_directory=True)
    assert _code(lambda: sandbox.resolve("wb/x.py", write=True)) == "path_readonly"


def test_extra_root_readonly(make_cfg, tmp_path):
    ro_dir = tmp_path / "ro"
    ro_dir.mkdir()
    (ro_dir / "a.wbpj").write_text("{}")
    cfg = make_cfg(["--allow-root", f"{ro_dir}:ro"])
    sb = Sandbox(cfg)
    assert sb.resolve(ro_dir / "a.wbpj", must_exist=True)
    assert _code(lambda: sb.resolve(ro_dir / "b.wbpj", write=True)) == "path_readonly"


def test_must_exist_and_kind(cfg, sandbox):
    assert _code(lambda: sandbox.resolve("yok.wbpj", must_exist=True)) == "not_found"
    (cfg.work_dir / "d").mkdir()
    assert _code(lambda: sandbox.resolve("d", kind="file")) == "invalid"


def test_absolute_skips_root_check(sandbox):
    assert sandbox.absolute("/etc/x.wbpj") == Path(os.path.realpath("/etc/x.wbpj"))
    assert _code(lambda: sandbox.absolute("a\x00b")) == "invalid"


def test_nul_and_prefix_rejected(sandbox):
    assert _code(lambda: sandbox.resolve("a\x00b")) == "invalid"
    assert _code(lambda: sandbox.resolve("")) == "invalid"
    assert _code(lambda: sandbox.resolve("\\\\?\\C:\\x")) == "invalid"
    assert _code(lambda: sandbox.resolve("\\\\server\\share\\x")) in ("path_denied", "invalid")


@pytest.mark.parametrize("p", [
    r"\\server\share\a.wbpj", "//server/share/a.wbpj",
    r"C:\work\a.wbpj:gizli", r"C:\work\a.wbpj::$DATA", r"work\a:b.txt",
    r"\\?\C:\work\a.wbpj", r"\\.\PhysicalDrive0", r"C:\work\nul.txt", r"C:\work\COM1", r"C:\work\con\a.txt",
    r"C:\Users\hasret\Downloads\ANSYS_WORKBENCH\aux.wbpj",
])
def test_windows_syntax_rejected(p):
    with pytest.raises(WbMcpError):
        check_path_syntax(p, windows=True)


@pytest.mark.parametrize("p", [r"C:\Users\hasret\Downloads\ANSYS_WORKBENCH\calisma_mcp\a.wbpj",
                               r"C:/work/a b/çalışma ğüşıö.wbpj", r"..\x\y.step", r"d:\x\console.txt"])
def test_windows_syntax_ok(p):
    check_path_syntax(p, windows=True)


def test_windows_unc_allowed_when_unc_root():
    check_path_syntax(r"\\server\share\a.wbpj", windows=True, unc_allowed=True)
    with pytest.raises(WbMcpError):
        check_path_syntax(r"\\server\share\a.wbpj:ads", windows=True, unc_allowed=True)


def test_describe(sandbox):
    names = {x["name"]: x for x in sandbox.describe()}
    assert names["work"]["writable"] and names["repo"]["writable"]


def test_repo_root_existing_files_not_overwritable(cfg, sandbox):
    # depo kökündeki var olan dosyalar (başlatıcı, istemci yapılandırması...) ezilemez; yeni dosya ve proje serbest
    assert _code(lambda: sandbox.resolve(REPO / "run_workbench.py", write=True, kind="file")) == "path_readonly"
    assert _code(lambda: sandbox.resolve(REPO / "README.md", write=True, kind="file")) == "path_readonly"
    assert sandbox.resolve(REPO / "yeni_gunluk.py", write=True, kind="file")
    assert sandbox.resolve(REPO / "run_workbench.py", must_exist=True, kind="file")      # okuma serbest
