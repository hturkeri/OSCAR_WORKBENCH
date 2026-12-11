# -*- coding: utf-8 -*-
"""istemci_kaydet.py testleri: geçici dizinlerde çalışır, dış bağımlılık yoktur."""

import importlib.util
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = ROOT / "istemci_kaydet.py"
TEMPLATES = ROOT / "istemci_ornekleri"

_spec = importlib.util.spec_from_file_location("istemci_kaydet", SCRIPT_PATH)
kaydet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kaydet)

PY = "/opt/venv/Scripts/python.exe"
SCRIPT = "/opt/repo/mcp_servers/polymesher/run_polymesher_mcp.py"


def _args(repo, client, *extra):
    return [
        "--client", client,
        "--python", PY,
        "--script", SCRIPT,
        "--repo", str(repo),
        *extra,
    ]


def _run(repo, client, *extra):
    return kaydet.main(_args(repo, client, *extra))


# ---------------------------------------------------------------- Claude Code

def test_claude_fresh_file_created(tmp_path, capsys):
    assert _run(tmp_path, "claude") == 0
    data = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    entry = data["mcpServers"]["polymesher"]
    assert entry["type"] == "stdio"
    assert entry["command"] == PY
    assert entry["args"] == ["-I", SCRIPT, "--repo", str(tmp_path)]
    assert entry["env"] == {"PM_MCP_MAX_JOBS": "1"}
    assert entry["timeout"] == 600000
    assert not (tmp_path / ".mcp.json.bak").exists()


def test_claude_merge_keeps_other_servers_and_backs_up(tmp_path):
    original = json.dumps(
        {"mcpServers": {"other": {"command": "node", "args": ["x.js"]}}, "keep": 1},
        indent=2,
    ) + "\n"
    (tmp_path / ".mcp.json").write_text(original, encoding="utf-8")
    assert _run(tmp_path, "claude") == 0
    data = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    assert data["keep"] == 1
    assert data["mcpServers"]["other"] == {"command": "node", "args": ["x.js"]}
    assert "polymesher" in data["mcpServers"]
    bak = tmp_path / ".mcp.json.bak"
    assert bak.read_text(encoding="utf-8") == original


def test_claude_idempotent(tmp_path):
    assert _run(tmp_path, "claude") == 0
    first = (tmp_path / ".mcp.json").read_bytes()
    assert _run(tmp_path, "claude") == 0
    assert (tmp_path / ".mcp.json").read_bytes() == first
    assert not (tmp_path / ".mcp.json.bak").exists()


def test_claude_invalid_json_refused_and_untouched(tmp_path):
    (tmp_path / ".mcp.json").write_text("{ bozuk", encoding="utf-8")
    assert _run(tmp_path, "claude") == 2
    assert (tmp_path / ".mcp.json").read_text(encoding="utf-8") == "{ bozuk"
    assert not (tmp_path / ".mcp.json.bak").exists()


# --------------------------------------------------------------------- Codex

def test_codex_fresh_toml_reparses(tmp_path):
    assert _run(tmp_path, "codex") == 0
    data = tomllib.loads((tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8"))
    entry = data["mcp_servers"]["polymesher"]
    assert entry["command"] == PY
    assert entry["args"] == ["-I", SCRIPT, "--repo", str(tmp_path)]
    assert entry["startup_timeout_sec"] == 30
    assert entry["tool_timeout_sec"] == 300
    assert entry["default_tools_approval_mode"] == "writes"
    assert entry["env_vars"] == kaydet.CODEX_ENV_VARS
    assert "env" not in entry


def test_codex_merge_replaces_only_polymesher_tables(tmp_path):
    cfg_dir = tmp_path / ".codex"
    cfg_dir.mkdir()
    original = (
        'model = "gpt-x"\n'
        "\n"
        "[mcp_servers.other]\n"
        'command = "uvx"\n'
        "\n"
        "[mcp_servers.polymesher]\n"
        "command = '/eski/python'\n"
        "args = ['eski']\n"
        "\n"
        "[mcp_servers.polymesher.env]\n"
        'ESKI = "1"\n'
        "\n"
        "[profiles.fast]\n"
        'approval_policy = "never"\n'
    )
    (cfg_dir / "config.toml").write_text(original, encoding="utf-8")
    assert _run(tmp_path, "codex") == 0

    new_text = (cfg_dir / "config.toml").read_text(encoding="utf-8")
    new = tomllib.loads(new_text)
    old = tomllib.loads(original)
    assert new["model"] == "gpt-x"
    assert new["mcp_servers"]["other"] == old["mcp_servers"]["other"]
    assert new["profiles"] == old["profiles"]
    assert new["mcp_servers"]["polymesher"]["command"] == PY
    # kullanıcının .env değişkeni korunur (yalnız yönetilen anahtarlar yenilenir)
    assert new["mcp_servers"]["polymesher"]["env"] == {"ESKI": "1"}
    assert (cfg_dir / "config.toml.bak").read_text(encoding="utf-8") == original


def test_codex_idempotent(tmp_path):
    assert _run(tmp_path, "codex") == 0
    path = tmp_path / ".codex" / "config.toml"
    first = path.read_bytes()
    assert _run(tmp_path, "codex") == 0
    assert path.read_bytes() == first
    assert not (tmp_path / ".codex" / "config.toml.bak").exists()


def test_codex_global_writes_under_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    repo = tmp_path / "repo"
    repo.mkdir()
    assert _run(repo, "codex-global") == 0
    assert (home / ".codex" / "config.toml").exists()
    assert not (repo / ".codex").exists()


def test_codex_invalid_toml_refused(tmp_path):
    cfg_dir = tmp_path / ".codex"
    cfg_dir.mkdir()
    (cfg_dir / "config.toml").write_text("[mcp_servers\n", encoding="utf-8")
    assert _run(tmp_path, "codex") == 2
    assert (cfg_dir / "config.toml").read_text(encoding="utf-8") == "[mcp_servers\n"


def test_toml_str_literal_for_windows_path():
    value = r"C:\Users\hasret\Downloads\ANSYS_WORKBENCH\.venv\Scripts\python.exe"
    text = kaydet.toml_str(value)
    assert text.startswith("'") and text.endswith("'")
    assert tomllib.loads(f"x = {text}")["x"] == value


def test_toml_str_basic_for_apostrophe_path():
    value = r"C:\Users\O'Brien\proje"
    text = kaydet.toml_str(value)
    assert text.startswith('"')
    assert tomllib.loads(f"x = {text}")["x"] == value


# ------------------------------------------------------------------ opencode

def test_opencode_v2_shape(tmp_path):
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 0
    data = json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    assert data["$schema"] == kaydet.OPENCODE_SCHEMA
    entry = data["mcp"]["servers"]["polymesher"]
    assert entry["type"] == "local"
    assert entry["command"] == [PY, "-I", SCRIPT, "--repo", str(tmp_path)]
    assert "environment" not in entry
    assert entry["timeout"] == {"startup": 30000, "execution": 600000}
    assert "polymesher" not in data["mcp"]


def test_opencode_v1_shape(tmp_path):
    assert _run(tmp_path, "opencode", "--opencode-format", "v1") == 0
    data = json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    entry = data["mcp"]["polymesher"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["timeout"] == 600000
    assert entry["command"][0] == PY
    assert "servers" not in data["mcp"]


def test_opencode_auto_picks_v2_for_major_2(tmp_path, monkeypatch):
    monkeypatch.setattr(kaydet, "detect_opencode_major", lambda: 2)
    assert _run(tmp_path, "opencode") == 0
    data = json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    assert "servers" in data["mcp"]


def test_opencode_auto_picks_v1_for_major_1(tmp_path, monkeypatch):
    monkeypatch.setattr(kaydet, "detect_opencode_major", lambda: 1)
    assert _run(tmp_path, "opencode") == 0
    data = json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    assert "polymesher" in data["mcp"]


def test_opencode_auto_unknown_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(kaydet, "detect_opencode_major", lambda: None)
    assert _run(tmp_path, "opencode") == 3
    assert not (tmp_path / "opencode.json").exists()
    out = capsys.readouterr().out
    assert "opencode_v2.jsonc" in out and "opencode_v1.json" in out


def test_opencode_merge_keeps_other_keys(tmp_path):
    original = {"model": "x/y", "mcp": {"other": {"type": "local", "command": ["uvx"]}}}
    (tmp_path / "opencode.json").write_text(json.dumps(original), encoding="utf-8")
    assert _run(tmp_path, "opencode", "--opencode-format", "v1") == 0
    data = json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    assert data["model"] == "x/y"
    assert data["mcp"]["other"] == original["mcp"]["other"]
    assert "polymesher" in data["mcp"]
    assert (tmp_path / "opencode.json.bak").exists()


def test_opencode_idempotent(tmp_path):
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 0
    path = tmp_path / "opencode.json"
    first = path.read_bytes()
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 0
    assert path.read_bytes() == first
    assert not (tmp_path / "opencode.json.bak").exists()


def test_opencode_jsonc_comments_refused_and_untouched(tmp_path):
    original = '// bu benim ayarım\n{\n  "model": "x" // yorum\n}\n'
    (tmp_path / "opencode.json").write_text(original, encoding="utf-8")
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 2
    assert (tmp_path / "opencode.json").read_text(encoding="utf-8") == original
    assert not (tmp_path / "opencode.json.bak").exists()


def test_opencode_jsonc_with_entry_already_present_is_ok(tmp_path):
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 0
    path = tmp_path / "opencode.json"
    commented = "// kullanıcı yorumu\n" + path.read_text(encoding="utf-8")
    path.write_text(commented, encoding="utf-8")
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 0
    assert path.read_text(encoding="utf-8") == commented


def test_strip_jsonc_keeps_slashes_inside_strings():
    text = '{"$schema": "https://opencode.ai/config.json"} // son\n'
    stripped, had = kaydet.strip_jsonc(text)
    assert had is True
    assert json.loads(stripped)["$schema"] == "https://opencode.ai/config.json"


# ------------------------------------------------------------ genel kurallar

def test_dry_run_writes_nothing(tmp_path, capsys):
    assert _run(tmp_path, "claude", "--dry-run") == 0
    assert not (tmp_path / ".mcp.json").exists()
    assert '"polymesher"' in capsys.readouterr().out


def test_relative_path_rejected(tmp_path):
    argv = ["--client", "claude", "--python", "python", "--script", SCRIPT, "--repo", str(tmp_path)]
    assert kaydet.main(argv) == 1
    assert not (tmp_path / ".mcp.json").exists()


def test_missing_repo_rejected(tmp_path):
    assert _run(tmp_path / "yok", "claude") == 1


def test_templates_match_generated_entries(tmp_path):
    """Şablonlar, betiğin ürettiği girdilerle aynı şekildedir."""
    def fill(text):
        return (
            text.replace("{PYTHON}", PY).replace("{SCRIPT}", SCRIPT).replace("{REPO}", str(tmp_path))
        )

    claude = json.loads(fill((TEMPLATES / "claude_mcp.json").read_text(encoding="utf-8")))
    assert claude["mcpServers"]["polymesher"] == kaydet.claude_entry(PY, SCRIPT, str(tmp_path))

    codex = tomllib.loads(fill((TEMPLATES / "codex_config.toml").read_text(encoding="utf-8")))
    assert codex["mcp_servers"]["polymesher"] == kaydet.codex_entry(PY, SCRIPT, str(tmp_path))

    v1 = json.loads(fill((TEMPLATES / "opencode_v1.json").read_text(encoding="utf-8")))
    assert v1["mcp"]["polymesher"] == kaydet.opencode_entry(PY, SCRIPT, str(tmp_path), "v1")

    v2_text, _ = kaydet.strip_jsonc(fill((TEMPLATES / "opencode_v2.jsonc").read_text(encoding="utf-8")))
    v2 = json.loads(v2_text)
    assert v2["mcp"]["servers"]["polymesher"] == kaydet.opencode_entry(PY, SCRIPT, str(tmp_path), "v2")


def test_cli_subprocess_smoke(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-I", str(SCRIPT_PATH), *_args(tmp_path, "claude")],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / ".mcp.json").exists()


# ------------------------------------------------------------------ codex: env_vars, kullanıcı anahtarları, PYTHONUTF8 yok

CODEX_USER_CFG = (
    'model = "x"\n'
    "[mcp_servers.polymesher]\n"
    "command = 'eski'\n"
    "args = [\n  'a',\n  'b',\n]\n"
    'my_key = "keep"   # yorum\n'
    'enabled_tools = ["a"]\n'
    "env_vars = ['KULLANICI_DEGISKENI', 'PM_MCP_WORK_DIR']\n"
    "\n"
    "[mcp_servers.polymesher.env]\n"
    'PYTHONUTF8 = "1"\n'
    'FOO = "bar"\n'
    "\n"
    "[mcp_servers.polymesher.tools.run_mesh]\n"
    'approval_mode = "approve"\n'
    "\n"
    '[mcp_servers.polymesher.tools."odd.name"]\n'
    'approval_mode = "prompt"\n'
    "\n"
    "[other]\n"
    "a = 1\n"
)


def test_codex_block_has_env_vars():
    entry = kaydet.codex_entry(PY, SCRIPT, "/r")
    block = kaydet.render_codex_block(entry)
    parsed = tomllib.loads(block)["mcp_servers"]["polymesher"]
    assert parsed["env_vars"] == kaydet.CODEX_ENV_VARS
    for name in ("POLYMESHER", "PM_MCP_POLYMESHER", "PM_MCP_WORK_DIR", "PM_MCP_STATE_DIR", "PM_MCP_ROOTS",
                 "PM_MCP_MAX_JOBS", "PM_MCP_MAX_LIGHT_JOBS", "PM_MCP_MAX_THREADS", "PM_MCP_PRIORITY",
                 "MTAGWB_MESHER_DIR"):
        assert name in parsed["env_vars"]
    assert "PYTHONUTF8" not in block


def test_codex_merge_preserves_user_keys_and_subtables_and_is_idempotent(tmp_path):
    cfg_dir = tmp_path / ".codex"
    cfg_dir.mkdir()
    path = cfg_dir / "config.toml"
    path.write_text(CODEX_USER_CFG, encoding="utf-8")
    assert _run(tmp_path, "codex") == 0
    first = path.read_text(encoding="utf-8")
    new = tomllib.loads(first)
    old = tomllib.loads(CODEX_USER_CFG)
    ps = new["mcp_servers"]["polymesher"]
    assert ps["command"] == PY and ps["args"] == ["-I", SCRIPT, "--repo", str(tmp_path)]
    assert ps["my_key"] == "keep" and ps["enabled_tools"] == ["a"]
    assert ps["tools"] == old["mcp_servers"]["polymesher"]["tools"]
    assert ps["tools"]["odd.name"] == {"approval_mode": "prompt"}
    assert ps["env"] == {"FOO": "bar"}                       # eski etkisiz PYTHONUTF8 kalkar, kullanıcının değişkeni kalır
    assert ps["env_vars"][:len(kaydet.CODEX_ENV_VARS)] == kaydet.CODEX_ENV_VARS
    assert "KULLANICI_DEGISKENI" in ps["env_vars"] and ps["env_vars"].count("PM_MCP_WORK_DIR") == 1
    assert new["other"] == old["other"] and new["model"] == "x"
    assert "# yorum" in first
    # yeniden çalıştırma dosyayı değiştirmez ve reddedilmez (tools alt tabloları eşitlik denetimini bozmaz)
    assert _run(tmp_path, "codex") == 0
    assert path.read_text(encoding="utf-8") == first


def test_codex_multiline_managed_args_replaced_cleanly(tmp_path):
    cfg_dir = tmp_path / ".codex"
    cfg_dir.mkdir()
    (cfg_dir / "config.toml").write_text(CODEX_USER_CFG, encoding="utf-8")
    assert _run(tmp_path, "codex") == 0
    text = (cfg_dir / "config.toml").read_text(encoding="utf-8")
    assert "'a'" not in text and text.count("[mcp_servers.polymesher]") == 1


def test_templates_have_no_pythonutf8():
    for f in TEMPLATES.iterdir():
        assert "PYTHONUTF8" not in f.read_text(encoding="utf-8"), f.name
    assert "PYTHONUTF8" not in json.dumps(kaydet.claude_entry(PY, SCRIPT, "/r"))
    assert "PYTHONUTF8" not in json.dumps(kaydet.codex_entry(PY, SCRIPT, "/r"))
    for fmt in ("v1", "v2"):
        assert "PYTHONUTF8" not in json.dumps(kaydet.opencode_entry(PY, SCRIPT, "/r", fmt))


def test_codex_template_has_env_vars(tmp_path):
    text = (TEMPLATES / "codex_config.toml").read_text(encoding="utf-8")
    parsed = tomllib.loads(text.replace("{PYTHON}", PY).replace("{SCRIPT}", SCRIPT).replace("{REPO}", "/r"))
    assert parsed["mcp_servers"]["polymesher"]["env_vars"] == kaydet.CODEX_ENV_VARS


def test_claude_desktop_registration_merges_and_is_idempotent(tmp_path, monkeypatch):
    import json, subprocess, sys
    from pathlib import Path
    cfgp = tmp_path / "Claude" / "claude_desktop_config.json"
    cfgp.parent.mkdir()
    cfgp.write_text(json.dumps({"preferences": {"x": 1}, "mcpServers": {"baska": {"command": "c"}}}), encoding="utf-8")
    script = Path(__file__).resolve().parents[1] / "istemci_kaydet.py"
    env = dict(__import__("os").environ, PM_MCP_CLAUDE_DESKTOP_CONFIG=str(cfgp))
    py, sc, repo = str(tmp_path / "py.exe"), str(tmp_path / "run.py"), str(tmp_path)
    args = [sys.executable, "-I", str(script), "--client", "claude-desktop", "--python", py, "--script", sc, "--repo", repo]
    r1 = subprocess.run(args, env=env, capture_output=True, text=True, encoding="utf-8")
    assert r1.returncode == 0, r1.stderr
    d = json.loads(cfgp.read_text(encoding="utf-8"))
    assert d["preferences"] == {"x": 1} and "baska" in d["mcpServers"]
    e = d["mcpServers"]["polymesher"]
    assert e["command"] == py and e["args"] == ["-I", sc, "--repo", repo] and "type" not in e
    first = cfgp.read_text(encoding="utf-8")
    r2 = subprocess.run(args, env=env, capture_output=True, text=True, encoding="utf-8")
    assert r2.returncode == 0 and cfgp.read_text(encoding="utf-8") == first
