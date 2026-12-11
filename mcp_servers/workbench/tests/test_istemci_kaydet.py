# -*- coding: utf-8 -*-
"""istemci_kaydet.py testleri: dört istemci biçimi; aynı dosyadaki polymesher girdisi korunur; ikinci koşuda dosya
değişmez; .bak yedeği; JSONC reddi; kopyada 'polymesher' kalıntısı yok."""

import importlib.util
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = ROOT / "istemci_kaydet.py"
TEMPLATES = ROOT / "istemci_ornekleri"

_spec = importlib.util.spec_from_file_location("wb_istemci_kaydet", SCRIPT_PATH)
kaydet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kaydet)

if sys.platform == "win32":
    _BASE = r"C:\Users\hasret\Downloads\ANSYS_WORKBENCH"
    PY = _BASE + r"\.venv\Scripts\python.exe"
    SCRIPT = _BASE + r"\mcp_servers\workbench\run_workbench_mcp.py"
    PM_SCRIPT = _BASE + r"\mcp_servers\polymesher\run_polymesher_mcp.py"
else:
    PY = "/opt/ANSYS_WORKBENCH/.venv/Scripts/python.exe"
    SCRIPT = "/opt/ANSYS_WORKBENCH/mcp_servers/workbench/run_workbench_mcp.py"
    PM_SCRIPT = "/opt/ANSYS_WORKBENCH/mcp_servers/polymesher/run_polymesher_mcp.py"

PM_CLAUDE = {"type": "stdio", "command": PY, "args": ["-I", PM_SCRIPT, "--repo", "R"],
             "env": {"PM_MCP_MAX_JOBS": "1"}, "timeout": 600000}


def _args(repo, client, *extra):
    return ["--client", client, "--python", PY, "--script", SCRIPT, "--repo", str(repo), *extra]


def _run(repo, client, *extra):
    return kaydet.main(_args(repo, client, *extra))


# ---------------------------------------------------------------- kalıntı denetimi

def test_no_polymesher_leftovers_in_copy():
    text = SCRIPT_PATH.read_text(encoding="utf-8")
    assert "polymesher" not in text.lower()
    assert "PM_MCP" not in text
    assert kaydet.SERVER_NAME == "workbench"
    for f in TEMPLATES.iterdir():
        assert "polymesher" not in f.read_text(encoding="utf-8").lower(), f.name


def test_codex_header_regex_only_matches_own_server():
    hdr = kaydet._CODEX_HDR
    assert hdr.match("[mcp_servers.workbench]") and hdr.match('[mcp_servers."workbench".env]')
    assert hdr.match("[ mcp_servers . workbench . tools.x ]")
    for other in ("[mcp_servers.polymesher]", "[mcp_servers.workbench2]", "[mcp_servers.my_workbench]",
                  "[mcp_servers.polymesher.env]"):
        assert not hdr.match(other), other


# ---------------------------------------------------------------- Claude Code

def test_claude_fresh_file_created(tmp_path):
    assert _run(tmp_path, "claude") == 0
    data = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    entry = data["mcpServers"]["workbench"]
    assert entry == {"type": "stdio", "command": PY, "args": ["-I", SCRIPT, "--repo", str(tmp_path)], "env": {},
                     "timeout": 600000}
    assert not (tmp_path / ".mcp.json.bak").exists()


def test_claude_keeps_polymesher_entry_and_backs_up(tmp_path):
    original = json.dumps({"mcpServers": {"polymesher": PM_CLAUDE, "other": {"command": "node"}}, "keep": 1},
                          indent=2) + "\n"
    (tmp_path / ".mcp.json").write_text(original, encoding="utf-8")
    assert _run(tmp_path, "claude") == 0
    data = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    assert data["mcpServers"]["polymesher"] == PM_CLAUDE
    assert data["mcpServers"]["other"] == {"command": "node"} and data["keep"] == 1
    assert data["mcpServers"]["workbench"]["command"] == PY
    assert (tmp_path / ".mcp.json.bak").read_text(encoding="utf-8") == original
    # ikinci koşu: dosya değişmez
    first = (tmp_path / ".mcp.json").read_bytes()
    (tmp_path / ".mcp.json.bak").unlink()
    assert _run(tmp_path, "claude") == 0
    assert (tmp_path / ".mcp.json").read_bytes() == first
    assert not (tmp_path / ".mcp.json.bak").exists()


def test_claude_invalid_json_refused_and_untouched(tmp_path):
    (tmp_path / ".mcp.json").write_text("{ bozuk", encoding="utf-8")
    assert _run(tmp_path, "claude") == 2
    assert (tmp_path / ".mcp.json").read_text(encoding="utf-8") == "{ bozuk"


def test_claude_desktop_merges_and_is_idempotent(tmp_path):
    cfgp = tmp_path / "Claude" / "claude_desktop_config.json"
    cfgp.parent.mkdir()
    cfgp.write_text(json.dumps({"preferences": {"x": 1}, "mcpServers": {"polymesher": {"command": "c"}}}),
                    encoding="utf-8")
    env = dict(os.environ, WB_MCP_CLAUDE_DESKTOP_CONFIG=str(cfgp))
    args = [sys.executable, "-I", str(SCRIPT_PATH), *_args(tmp_path, "claude-desktop")]
    r1 = subprocess.run(args, env=env, capture_output=True, text=True, encoding="utf-8")
    assert r1.returncode == 0, r1.stderr
    d = json.loads(cfgp.read_text(encoding="utf-8"))
    assert d["preferences"] == {"x": 1} and d["mcpServers"]["polymesher"] == {"command": "c"}
    e = d["mcpServers"]["workbench"]
    assert e == {"command": PY, "args": ["-I", SCRIPT, "--repo", str(tmp_path)], "env": {}}
    assert "workbench araçları" in r1.stdout
    first = cfgp.read_text(encoding="utf-8")
    r2 = subprocess.run(args, env=env, capture_output=True, text=True, encoding="utf-8")
    assert r2.returncode == 0 and cfgp.read_text(encoding="utf-8") == first


# --------------------------------------------------------------------- Codex

PM_CODEX = (
    'model = "gpt-x"\n'
    "\n"
    "[mcp_servers.polymesher]\n"
    f"command = '{PY}'\n"
    f"args = ['-I', '{PM_SCRIPT}', '--repo', 'R']\n"
    "startup_timeout_sec = 30\n"
    'env_vars = ["PM_MCP_WORK_DIR"]\n'
    "\n"
    "[mcp_servers.polymesher.env]\n"
    'PM_MCP_MAX_JOBS = "1"\n'
    "\n"
    "[mcp_servers.polymesher.tools.start_mesh_job]\n"
    'approval_mode = "approve"\n'
)


def test_codex_fresh_toml(tmp_path):
    assert _run(tmp_path, "codex") == 0
    data = tomllib.loads((tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8"))
    e = data["mcp_servers"]["workbench"]
    assert e["command"] == PY and e["args"] == ["-I", SCRIPT, "--repo", str(tmp_path)]
    assert (e["startup_timeout_sec"], e["tool_timeout_sec"], e["default_tools_approval_mode"]) == (30, 300, "writes")
    assert e["env_vars"] == kaydet.CODEX_ENV_VARS
    for v in ("WB_MCP_STATE_DIR", "WB_MCP_WORK_DIR", "WB_MCP_ROOTS", "WB_MCP_MAX_JOBS", "WB_MCP_MAX_WAIT",
              "WB_MCP_GUI_TIMEOUT", "MTAGWB_FAKE_ENGINES", "MTAGWB_SETTINGS", "MTAGWB_APP_ROOT",
              "MTAGWB_ENGINE_FACTORY", "APPDATA"):
        assert v in e["env_vars"]


def test_codex_keeps_polymesher_tables_and_is_idempotent(tmp_path):
    cfg_dir = tmp_path / ".codex"
    cfg_dir.mkdir()
    path = cfg_dir / "config.toml"
    path.write_text(PM_CODEX, encoding="utf-8")
    assert _run(tmp_path, "codex") == 0
    text = path.read_text(encoding="utf-8")
    new, old = tomllib.loads(text), tomllib.loads(PM_CODEX)
    assert new["mcp_servers"]["polymesher"] == old["mcp_servers"]["polymesher"]
    assert new["model"] == "gpt-x"
    assert new["mcp_servers"]["workbench"]["command"] == PY
    assert text.startswith(PM_CODEX.rstrip("\n"))               # polymesher bölümleri metin olarak aynen
    assert (cfg_dir / "config.toml.bak").read_text(encoding="utf-8") == PM_CODEX
    (cfg_dir / "config.toml.bak").unlink()
    assert _run(tmp_path, "codex") == 0
    assert path.read_text(encoding="utf-8") == text
    assert not (cfg_dir / "config.toml.bak").exists()


def test_codex_updates_existing_workbench_keeps_user_keys(tmp_path):
    cfg_dir = tmp_path / ".codex"
    cfg_dir.mkdir()
    path = cfg_dir / "config.toml"
    path.write_text(PM_CODEX + "\n[mcp_servers.workbench]\ncommand = 'eski'\nargs = [\n  'a',\n]\n"
                    'my_key = "keep"\n\n[mcp_servers.workbench.env]\nFOO = "bar"\n', encoding="utf-8")
    assert _run(tmp_path, "codex") == 0
    new = tomllib.loads(path.read_text(encoding="utf-8"))
    wb = new["mcp_servers"]["workbench"]
    assert wb["command"] == PY and wb["my_key"] == "keep" and wb["env"] == {"FOO": "bar"}
    assert new["mcp_servers"]["polymesher"] == tomllib.loads(PM_CODEX)["mcp_servers"]["polymesher"]
    assert path.read_text(encoding="utf-8").count("[mcp_servers.workbench]") == 1


def test_codex_global_writes_under_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    repo = tmp_path / "repo"
    repo.mkdir()
    assert _run(repo, "codex-global") == 0
    assert "workbench" in tomllib.loads((home / ".codex" / "config.toml").read_text(encoding="utf-8"))["mcp_servers"]
    assert not (repo / ".codex").exists()


def test_codex_invalid_toml_refused(tmp_path):
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "config.toml").write_text("[mcp_servers\n", encoding="utf-8")
    assert _run(tmp_path, "codex") == 2
    assert (tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8") == "[mcp_servers\n"


# ------------------------------------------------------------------ opencode

def test_opencode_v2_keeps_polymesher(tmp_path):
    pm = {"type": "local", "command": [PY, "-I", PM_SCRIPT, "--repo", "R"],
          "timeout": {"startup": 30000, "execution": 600000}}
    (tmp_path / "opencode.json").write_text(json.dumps({"$schema": kaydet.OPENCODE_SCHEMA,
                                                        "mcp": {"servers": {"polymesher": pm}}}), encoding="utf-8")
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 0
    data = json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    assert data["mcp"]["servers"]["polymesher"] == pm
    e = data["mcp"]["servers"]["workbench"]
    assert e == {"type": "local", "command": [PY, "-I", SCRIPT, "--repo", str(tmp_path)],
                 "timeout": {"startup": 30000, "execution": 600000}}
    assert (tmp_path / "opencode.json.bak").exists()
    first = (tmp_path / "opencode.json").read_bytes()
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 0
    assert (tmp_path / "opencode.json").read_bytes() == first


def test_opencode_v1_keeps_polymesher(tmp_path):
    pm = {"type": "local", "command": ["x"], "enabled": True, "timeout": 600000}
    (tmp_path / "opencode.json").write_text(json.dumps({"mcp": {"polymesher": pm}, "model": "m"}), encoding="utf-8")
    assert _run(tmp_path, "opencode", "--opencode-format", "v1") == 0
    data = json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    assert data["mcp"]["polymesher"] == pm and data["model"] == "m"
    assert data["mcp"]["workbench"]["enabled"] is True and data["mcp"]["workbench"]["command"][0] == PY


def test_opencode_auto_unknown_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(kaydet, "detect_opencode_major", lambda: None)
    assert _run(tmp_path, "opencode") == 3
    assert not (tmp_path / "opencode.json").exists()


def test_opencode_jsonc_comments_refused_and_untouched(tmp_path):
    original = '// benim ayarım\n{\n  "mcp": {"servers": {"polymesher": {"type": "local"}}} // yorum\n}\n'
    (tmp_path / "opencode.json").write_text(original, encoding="utf-8")
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 2
    assert (tmp_path / "opencode.json").read_text(encoding="utf-8") == original
    assert not (tmp_path / "opencode.json.bak").exists()


def test_opencode_jsonc_file_only_refused(tmp_path):
    (tmp_path / "opencode.jsonc").write_text("{}", encoding="utf-8")
    assert _run(tmp_path, "opencode", "--opencode-format", "v2") == 2


# ------------------------------------------------------------ genel

def test_dry_run_writes_nothing(tmp_path, capsys):
    assert _run(tmp_path, "claude", "--dry-run") == 0
    assert not (tmp_path / ".mcp.json").exists()
    assert '"workbench"' in capsys.readouterr().out


def test_relative_path_rejected(tmp_path):
    argv = ["--client", "claude", "--python", "python", "--script", SCRIPT, "--repo", str(tmp_path)]
    assert kaydet.main(argv) == 1


@pytest.mark.parametrize("client", ["claude", "codex", "opencode"])
def test_hepsi_sequence_keeps_polymesher(tmp_path, client, monkeypatch):
    """kur_windows.bat hepsi: polymesher zaten kayıtlıyken workbench eklenir, polymesher dokunulmaz."""
    monkeypatch.setattr(kaydet, "detect_opencode_major", lambda: 2)
    pm_names = {"claude": ".mcp.json", "codex": ".codex/config.toml", "opencode": "opencode.json"}
    target = tmp_path / pm_names[client]
    target.parent.mkdir(parents=True, exist_ok=True)
    if client == "claude":
        target.write_text(json.dumps({"mcpServers": {"polymesher": PM_CLAUDE}}), encoding="utf-8")
    elif client == "codex":
        target.write_text(PM_CODEX, encoding="utf-8")
    else:
        target.write_text(json.dumps({"mcp": {"servers": {"polymesher": {"type": "local", "command": ["x"]}}}}),
                          encoding="utf-8")
    assert _run(tmp_path, client) == 0
    text = target.read_text(encoding="utf-8")
    assert "polymesher" in text and "workbench" in text


def test_toml_str_literal_for_windows_path():
    value = r"C:\Users\hasret\Downloads\ANSYS_WORKBENCH\.venv\Scripts\python.exe"
    text = kaydet.toml_str(value)
    assert text.startswith("'") and tomllib.loads(f"x = {text}")["x"] == value


def test_templates_match_generated_entries(tmp_path):
    def fill(text):
        return text.replace("{PYTHON}", "/py").replace("{SCRIPT}", "/s.py").replace("{REPO}", "/r")

    claude = json.loads(fill((TEMPLATES / "claude_mcp.json").read_text(encoding="utf-8")))
    assert claude["mcpServers"]["workbench"] == kaydet.claude_entry("/py", "/s.py", "/r")
    codex = tomllib.loads(fill((TEMPLATES / "codex_config.toml").read_text(encoding="utf-8")))
    assert codex["mcp_servers"]["workbench"] == kaydet.codex_entry("/py", "/s.py", "/r")
    v1 = json.loads(fill((TEMPLATES / "opencode_v1.json").read_text(encoding="utf-8")))
    assert v1["mcp"]["workbench"] == kaydet.opencode_entry("/py", "/s.py", "/r", "v1")
    v2_text, _ = kaydet.strip_jsonc(fill((TEMPLATES / "opencode_v2.jsonc").read_text(encoding="utf-8")))
    assert json.loads(v2_text)["mcp"]["servers"]["workbench"] == kaydet.opencode_entry("/py", "/s.py", "/r", "v2")
