"""istemci_kaydet.py (oscar): Claude / Codex kaydı, diğer sunucular korunur, kopyada workbench kalıntısı yok."""
import importlib.util
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("oscar_istemci_kaydet", ROOT / "istemci_kaydet.py")
kaydet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kaydet)

PY, SCRIPT = "/opt/r/.venv/Scripts/python.exe", "/opt/r/mcp_servers/oscar/run_oscar_mcp.py"


def _run(repo: Path, client: str) -> int:
    return kaydet.main(["--client", client, "--python", PY, "--script", SCRIPT, "--repo", str(repo)])


def test_no_foreign_names():
    for p in [ROOT / "istemci_kaydet.py", ROOT / "kur_windows.bat", *(ROOT / "istemci_ornekleri").iterdir()]:
        t = p.read_text(encoding="utf-8").lower()
        assert "workbench" not in t.replace("ansys_workbench", ""), p
        assert "wb_mcp" not in t and "pm_mcp" not in t and "run_polymesher" not in t, p
    assert kaydet.SERVER_NAME == "oscar"


def test_claude_keeps_other_servers(tmp_path):
    (tmp_path / ".mcp.json").write_text(json.dumps({"mcpServers": {"polymesher": {"command": "x"}}}), encoding="utf-8")
    assert _run(tmp_path, "claude") == 0
    d = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    assert d["mcpServers"]["polymesher"] == {"command": "x"}
    assert d["mcpServers"]["oscar"]["args"] == ["-I", SCRIPT, "--repo", str(tmp_path)]
    before = (tmp_path / ".mcp.json").read_text(encoding="utf-8")
    assert _run(tmp_path, "claude") == 0
    assert (tmp_path / ".mcp.json").read_text(encoding="utf-8") == before


def test_codex_env_vars(tmp_path):
    assert _run(tmp_path, "codex") == 0
    d = tomllib.loads((tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8"))
    e = d["mcp_servers"]["oscar"]
    assert "OSCAR_MCP_FOAM_ROOT" in e["env_vars"] and e["command"] == PY
