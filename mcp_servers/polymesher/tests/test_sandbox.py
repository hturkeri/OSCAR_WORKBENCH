from __future__ import annotations

import os
from pathlib import Path

import pytest

from conftest import MESHER_DIR, REPO
from polymesher_mcp.errors import PmMcpError
from polymesher_mcp.sandbox import Sandbox, check_path_syntax


def _code(fn):
    with pytest.raises(PmMcpError) as ei:
        fn()
    return ei.value.code


def test_relative_resolves_to_work_dir(cfg, sandbox):
    p = sandbox.resolve("vaka/case.cfg", write=True)
    assert p == Path(os.path.realpath(cfg.work_dir / "vaka" / "case.cfg"))
    base = cfg.work_dir / "vaka"
    assert sandbox.resolve("geometry.step", base=base) == Path(os.path.realpath(base / "geometry.step"))


def test_repo_readable_not_writable(sandbox):
    cpp = sandbox.resolve(MESHER_DIR / "polyMesher.cpp", must_exist=True, kind="file")
    assert sandbox.readable(cpp) and not sandbox.writable(cpp)
    assert _code(lambda: sandbox.resolve(REPO / "workbench" / "yeni.txt", write=True)) == "path_readonly"


def test_traversal_denied(cfg, sandbox):
    assert _code(lambda: sandbox.resolve("../../../../../../etc/passwd")) == "path_denied"
    assert _code(lambda: sandbox.resolve("/etc/passwd")) == "path_denied"
    # cfg içi göreli referans kaçışı
    case = cfg.work_dir / "vaka"
    case.mkdir(parents=True)
    assert _code(lambda: sandbox.resolve("../../../../../../../tmp/x.msh", base=case, write=True)) == "path_denied"


def test_symlink_escape(cfg, sandbox, tmp_path):
    outside = tmp_path / "disari"
    outside.mkdir()
    (outside / "gizli.txt").write_text("x")
    link = cfg.work_dir / "kacis"
    link.symlink_to(outside, target_is_directory=True)
    assert _code(lambda: sandbox.resolve("kacis/gizli.txt")) == "path_denied"
    assert _code(lambda: sandbox.resolve("kacis/yeni.txt", write=True)) == "path_denied"
    # çalışma klasöründen bilesenler'e bağ: okunur ama yazılamaz
    link2 = cfg.work_dir / "pm"
    link2.symlink_to(MESHER_DIR, target_is_directory=True)
    p = sandbox.resolve("pm/polyMesher.cpp", must_exist=True)
    assert sandbox.readable(p)
    assert _code(lambda: sandbox.resolve("pm/yeni.cfg", write=True)) == "path_readonly"


def test_bilesenler_write_denied_even_if_repo_writable(make_cfg):
    cfg = make_cfg(["--allow-root", f"{REPO}:rw"])
    sb = Sandbox(cfg)
    # repo artık yazılabilir kök ...
    assert sb.writable(REPO / "calisma_test.txt")
    # ... ama bilesenler/ ve state_dir asla
    assert _code(lambda: sb.resolve(MESHER_DIR / "x.cfg", write=True)) == "path_readonly"
    assert _code(lambda: sb.resolve(REPO / "bilesenler" / "yeni" / "a.txt", write=True)) == "path_readonly"
    assert not sb.writable(MESHER_DIR / "polyMesher.cpp")


def test_state_dir_not_user_writable(cfg, sandbox):
    assert _code(lambda: sandbox.resolve(cfg.state_dir / "jobs" / "x.txt", write=True)) in ("path_readonly",
                                                                                             "path_denied")
    # ama okunabilir (geo_cache vb.)
    assert sandbox.readable(cfg.state_dir / "jobs")


def test_must_exist_and_kind(cfg, sandbox):
    assert _code(lambda: sandbox.resolve("yok.cfg", must_exist=True)) == "not_found"
    (cfg.work_dir / "d").mkdir()
    assert _code(lambda: sandbox.resolve("d", kind="file")) == "path_invalid"
    (cfg.work_dir / "f.txt").write_text("x")
    assert _code(lambda: sandbox.resolve("f.txt", kind="dir")) == "path_invalid"
    assert sandbox.resolve("d", kind="dir", must_exist=True).is_dir()


def test_nul_and_prefix_rejected(sandbox):
    assert _code(lambda: sandbox.resolve("a\x00b")) == "path_invalid"
    assert _code(lambda: sandbox.resolve("")) == "path_invalid"
    assert _code(lambda: sandbox.resolve("\\\\?\\C:\\x")) == "path_invalid"
    assert _code(lambda: sandbox.resolve("\\\\server\\share\\x")) in ("path_denied", "path_invalid")


@pytest.mark.parametrize("p", [
    r"\\server\share\a.cfg", "//server/share/a.cfg",
    r"C:\work\a.cfg:gizli", r"C:\work\a.cfg::$DATA", r"work\a:b.txt",
    r"\\?\C:\work\a.cfg", r"\\.\PhysicalDrive0", r"C:\work\nul.txt", r"C:\work\COM1", r"C:\work\con\a.txt",
])
def test_windows_syntax_rejected(p):
    with pytest.raises(PmMcpError):
        check_path_syntax(p, windows=True)


@pytest.mark.parametrize("p", [r"C:\work\a.cfg", r"C:/work/a b/ç.cfg", r"..\x\y.step", r"d:\x\console.txt"])
def test_windows_syntax_ok(p):
    check_path_syntax(p, windows=True)


def test_windows_unc_allowed_when_unc_root():
    check_path_syntax(r"\\server\share\a.cfg", windows=True, unc_allowed=True)
    with pytest.raises(PmMcpError):
        check_path_syntax(r"\\server\share\a.cfg:ads", windows=True, unc_allowed=True)


def test_describe(cfg, sandbox):
    d = sandbox.describe()
    names = {x["name"]: x for x in d}
    assert names["work"]["writable"] and not names["repo"]["writable"]
    assert all({"path", "writable", "name"} <= set(x) for x in d)
