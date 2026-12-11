#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MiHAD (workbench) MCP sunucusunu Claude Code, Codex ve opencode yapılandırmalarına kaydeder.

Yalnızca standart kütüphane kullanır (Python 3.11 uyumlu).

Kullanım:
    python -I istemci_kaydet.py --client {claude,codex,codex-global,opencode}
        --python ABS --script ABS --repo ABS [--opencode-format v1|v2|auto] [--dry-run]

Dosyalar:
    claude        <repo>/.mcp.json                  (mcpServers.workbench)
    claude-desktop %APPDATA%/Claude/claude_desktop_config.json (mcpServers.workbench)
    codex         <repo>/.codex/config.toml         ([mcp_servers.workbench] ve .env)
    codex-global  %USERPROFILE%/.codex/config.toml  (aynı tablolar)
    opencode      <repo>/opencode.json              (v2: mcp.servers.workbench, v1: mcp.workbench)

Davranış:
    * Mevcut diğer girdiler (ör. aynı dosyadaki başka MCP sunucuları) korunur.
    * Dosya değiştirilecekse önce <dosya>.bak yedeği alınır.
    * Aynı komut ikinci kez çalıştırılırsa dosya değişmez.
    * Yorumlu (JSONC) opencode.json asla yeniden yazılmaz; birleştirilemiyorsa reddedilir.

Çıkış kodları:
    0  yazıldı veya dosya zaten güncel
    1  kullanım veya girdi hatası (argparse hataları da 1)
    2  mevcut dosya güvenle birleştirilemedi; hiçbir şey yazılmadı
    3  opencode sürümü belirlenemedi; hiçbir şey yazılmadı
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, Optional

SERVER_NAME = "workbench"
OPENCODE_SCHEMA = "https://opencode.ai/config.json"
TEMPLATE_DIR = Path(__file__).resolve().parent / "istemci_ornekleri"

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_REFUSED = 2
EXIT_OPENCODE_UNKNOWN = 3


class Stop(Exception):
    """İşlemi durdurur; mesaj Türkçedir ve hiçbir dosya değiştirilmez."""

    def __init__(self, message: str, code: int = EXIT_REFUSED) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


# ---------------------------------------------------------------------------
# Girdi kontrolü
# ---------------------------------------------------------------------------

def _check_abs(name: str, value: str) -> str:
    if not value or any(ch in value for ch in "\r\n\x00"):
        raise Stop(f"Hata: {name} boş veya geçersiz karakter içeriyor.", EXIT_USAGE)
    if not os.path.isabs(value):
        raise Stop(f"Hata: {name} mutlak yol olmalı: {value}", EXIT_USAGE)
    return value


# ---------------------------------------------------------------------------
# Girdi kayıtları (tek kaynak: şablonlar bunların karşılığıdır)
# ---------------------------------------------------------------------------

def server_args(script: str, repo: str) -> list[str]:
    return ["-I", script, "--repo", repo]


def claude_entry(python: str, script: str, repo: str) -> dict[str, Any]:
    return {
        "type": "stdio",
        "command": python,
        "args": server_args(script, repo),
        "env": {},
        "timeout": 600000,
    }


# Codex, MCP sunucularına yalnız sabit bir ortam değişkeni beyaz listesi aktarır; sunucunun okuduğu değişkenlerin
# Codex ortamından sunucuya geçmesi için `env_vars` ile açıkça listelenir (APPDATA: MiHAD ayar dosyası için gerekir).
CODEX_ENV_VARS = [
    "WB_MCP_STATE_DIR", "WB_MCP_WORK_DIR", "WB_MCP_ROOTS", "WB_MCP_MAX_JOBS", "WB_MCP_MAX_WAIT",
    "WB_MCP_GUI_TIMEOUT", "WB_MCP_KEEP_DAYS", "WB_MCP_REPO", "MTAGWB_FAKE_ENGINES", "MTAGWB_SETTINGS", "MTAGWB_APP_ROOT", "MTAGWB_ENGINE_FACTORY",
    "APPDATA",
]
# istemci_kaydet'in yönettiği anahtarlar (geri kalan kullanıcı anahtarları korunur)
CODEX_MANAGED_KEYS = ("command", "args", "startup_timeout_sec", "tool_timeout_sec", "default_tools_approval_mode",
                      "env_vars")


def codex_entry(python: str, script: str, repo: str) -> dict[str, Any]:
    return {
        "command": python,
        "args": server_args(script, repo),
        "startup_timeout_sec": 30,
        "tool_timeout_sec": 300,
        "default_tools_approval_mode": "writes",
        "env_vars": list(CODEX_ENV_VARS),
    }


def opencode_entry(python: str, script: str, repo: str, fmt: str) -> dict[str, Any]:
    command = [python, *server_args(script, repo)]
    if fmt == "v2":
        return {
            "type": "local",
            "command": command,
            "timeout": {"startup": 30000, "execution": 600000},
        }
    if fmt == "v1":
        return {
            "type": "local",
            "command": command,
            "enabled": True,
            "timeout": 600000,
        }
    raise ValueError(f"bilinmeyen opencode biçimi: {fmt}")


# ---------------------------------------------------------------------------
# TOML (Codex)
# ---------------------------------------------------------------------------

def toml_str(value: str) -> str:
    """Windows yolları için TOML dizgisi: mümkünse literal ('...'), değilse temel dizgi."""
    plain = all(ch == "\t" or (0x20 <= ord(ch) and ord(ch) != 0x7F) for ch in value)
    if plain and "'" not in value:
        return "'" + value + "'"
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append("\\u%04X" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def render_codex_block(entry: dict[str, Any]) -> str:
    """Yönetilen anahtarlarla `[mcp_servers.<SERVER_NAME>]` tablosu. Ortam değeri (`env`) yazılmaz: değişkenler
    `env_vars` ile Codex ortamından aktarılır."""
    lines = [
        f"[mcp_servers.{SERVER_NAME}]",
        f"command = {toml_str(entry['command'])}",
        "args = [" + ", ".join(toml_str(a) for a in entry["args"]) + "]",
        f"startup_timeout_sec = {entry['startup_timeout_sec']}",
        f"tool_timeout_sec = {entry['tool_timeout_sec']}",
        f'default_tools_approval_mode = "{entry["default_tools_approval_mode"]}"',
        "env_vars = [" + ", ".join(toml_str(v) for v in entry["env_vars"]) + "]",
    ]
    return "\n".join(lines) + "\n"


_CODEX_HDR = re.compile(
    r'^\s*\[\s*mcp_servers\s*\.\s*(?:"' + re.escape(SERVER_NAME) + r'"|\'' + re.escape(SERVER_NAME) + r'\'|'
    + re.escape(SERVER_NAME) + r')\s*(?:\.\s*(?P<sub>[^\]]+?))?\s*\]\s*(?:#.*)?$'
)
_KEY_RE = re.compile(r'^\s*(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z0-9_-]+))\s*=')
_LEGACY_ENV_RE = re.compile(r'^\s*PYTHONUTF8\s*=\s*(?:"1"|\'1\')\s*(?:#.*)?$')


def _scan_line(line: str, depth: int, ml: str | None) -> tuple[int, str | None]:
    """Bir satırı tarayıp köşeli/süslü parantez derinliğini ve açık çok satırlı dizgiyi günceller."""
    i, n = 0, len(line)
    while i < n:
        if ml:
            j = line.find(ml, i)
            if j < 0:
                return depth, ml
            i = j + 3
            ml = None
            continue
        c = line[i]
        if c == "#":
            break
        if line.startswith('"""', i) or line.startswith("'''", i):
            ml = line[i:i + 3]
            i += 3
            continue
        if c == '"':
            i += 1
            while i < n and line[i] != '"':
                i += 2 if line[i] == "\\" else 1
        elif c == "'":
            j = line.find("'", i + 1)
            i = n if j < 0 else j
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
    return depth, ml


def _split_codex_sections(old: str) -> tuple[list[str], list[tuple[str | None, str, list[str]]]]:
    """Metni (bu sunucunun dışındaki satırlar, [(alt_ad, satırlar)...]) olarak böler; alt_ad None -> ana tablo, 'env',
    'tools.x'. Çok satırlı değerlerin içindeki `[` satırları başlık sayılmaz. Diğer bölümler (başka sunucular dahil)
    yerinde kalır; bu sunucunun ilk bölümünün yerine `\0` işaret satırı konur."""
    others: list[str] = []
    secs: list[tuple[str | None, str, list[str]]] = []
    cur: list[str] | None = None
    depth, ml = 0, None
    marker = False
    for line in old.splitlines(keepends=True):
        header = depth == 0 and ml is None and line.lstrip().startswith("[")
        if header:
            m = _CODEX_HDR.match(line.rstrip("\r\n"))
            if m:
                sub = m.group("sub")
                sub = re.sub(r'\s*\.\s*', ".", sub.replace('"', "").strip()) if sub else None
                cur = []
                secs.append((sub, line if line.endswith("\n") else line + "\n", cur))
                if not marker:
                    others.append("\0")
                    marker = True
                continue
            cur = None
        if cur is not None:
            cur.append(line)
        else:
            others.append(line)
        depth, ml = _scan_line(line, depth, ml)
    return others, secs


def _drop_managed_keys(body: list[str], managed: tuple[str, ...]) -> list[str]:
    """Gövdeden yönetilen anahtarların satırlarını (çok satırlı değerleriyle) çıkarır; diğerleri korunur."""
    out: list[str] = []
    depth, ml = 0, None
    skipping = False
    for line in body:
        if not skipping and depth == 0 and ml is None:
            m = _KEY_RE.match(line)
            key = (m.group(1) or m.group(2) or m.group(3)) if m else None
            skipping = key in managed
        depth, ml = _scan_line(line, depth, ml)
        if skipping:
            skipping = not (depth <= 0 and ml is None)
            continue
        out.append(line)
    return out


def _trim_blank(lines: list[str]) -> list[str]:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def replace_codex_blocks(old: str, block: str) -> str:
    """`[mcp_servers.<SERVER_NAME>]` tablosunu yönetilen anahtarlarla yeniler. Kullanıcının eklediği anahtarlar,
    `.env` içindeki kendi değişkenleri ve diğer alt tablolar (`.tools.X` vb.) korunur; eski sürümün yazdığı
    `PYTHONUTF8 = "1"` ortam girdisi (etkisiz) kaldırılır."""
    others, secs = _split_codex_sections(old)
    main_extra: list[str] = []
    env_body: list[str] = []
    rest: list[tuple[str, str, list[str]]] = []
    for sub, hdr, body in secs:
        if sub is None:
            main_extra += _trim_blank(_drop_managed_keys(body, CODEX_MANAGED_KEYS))
        elif sub == "env":
            env_body += _trim_blank([ln for ln in body if not _LEGACY_ENV_RE.match(ln)])
        else:
            rest.append((sub, hdr, body))
    parts = [block]
    if main_extra:
        parts.append("".join(x if x.endswith("\n") else x + "\n" for x in main_extra))
    if any(x.strip() and not x.lstrip().startswith("#") for x in env_body):
        parts.append(f"\n[mcp_servers.{SERVER_NAME}.env]\n" + "".join(x if x.endswith("\n") else x + "\n" for x in env_body))
    for _sub, hdr, body in rest:  # diğer alt tablolar (tools.X ...) başlık satırıyla aynen
        parts.append("\n" + hdr + "".join(x if x.endswith("\n") else x + "\n" for x in _trim_blank(list(body))))
    new_block = "".join(parts)
    out: list[str] = []
    inserted = False
    for line in others:
        if line == "\0":
            out.append(new_block + "\n")
            inserted = True
        else:
            out.append(line)
    if not inserted:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        if out and out[-1].strip():
            out.append("\n")
        out.append(new_block)
    return "".join(out).rstrip("\n") + "\n"


def _without_server(data: dict[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(data)
    servers = copied.get("mcp_servers")
    if isinstance(servers, dict):
        servers.pop(SERVER_NAME, None)
        if not servers:
            del copied["mcp_servers"]
    return copied


def _merged_env_vars(current: dict[str, Any]) -> list[str]:
    """Bizim liste + kullanıcının eklediği (bizde olmayan) env_vars girdileri."""
    ours = list(CODEX_ENV_VARS)
    user = current.get("env_vars")
    if isinstance(user, list):
        ours += [v for v in user if isinstance(v, str) and v not in ours]
    return ours


def run_codex(path: Path, python: str, script: str, repo: str, dry: bool) -> int:
    old = _read_text(path)
    current: dict[str, Any] = {}
    if old is not None and old.strip():
        try:
            current = tomllib.loads(old)
        except tomllib.TOMLDecodeError as exc:
            raise Stop(f"Hata: {path} geçerli TOML değil ({exc}). Dosya değiştirilmedi; düzeltip yeniden çalıştırın.")
    cur_ps = current.get("mcp_servers", {}).get(SERVER_NAME, {}) if isinstance(current.get("mcp_servers"), dict) else {}
    if not isinstance(cur_ps, dict):
        cur_ps = {}
    expected = codex_entry(python, script, repo)
    expected["env_vars"] = _merged_env_vars(cur_ps)
    new_text = replace_codex_blocks(old or "", render_codex_block(expected))
    try:
        merged = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as exc:
        raise Stop(f"Hata: birleştirilmiş TOML doğrulanamadı ({exc}). Dosya değiştirilmedi.")
    mer_ps = merged.get("mcp_servers", {}).get(SERVER_NAME, {})
    if any(mer_ps.get(k) != expected[k] for k in CODEX_MANAGED_KEYS):
        raise Stop(f"Hata: {SERVER_NAME} girdisi TOML içinde beklenen gibi yazılamadı. Dosya değiştirilmedi.")
    # kullanıcının kendi anahtarları / alt tabloları (tools.*, env içindeki değişkenler) aynen korunmalı
    user_cur = {k: v for k, v in cur_ps.items() if k not in CODEX_MANAGED_KEYS}
    user_mer = {k: v for k, v in mer_ps.items() if k not in CODEX_MANAGED_KEYS}
    if isinstance(user_cur.get("env"), dict):
        env_cur = {k: v for k, v in user_cur["env"].items() if not (k == "PYTHONUTF8" and v == "1")}
        if env_cur:
            user_cur["env"] = env_cur
        else:
            user_cur.pop("env")
    if user_cur != user_mer:
        raise Stop(f"Hata: {SERVER_NAME} tablosundaki kullanıcı anahtarları birleştirme sırasında değişecekti. "
                   "Dosya değiştirilmedi.")
    if _without_server(current) != _without_server(merged):
        raise Stop("Hata: diğer Codex ayarları birleştirme sırasında değişecekti. Dosya değiştirilmedi.")
    if old is not None and new_text == old:
        print(f"Değişiklik yok, dosya zaten güncel: {path}")
        return EXIT_OK
    code = _apply(path, old, new_text, dry)
    if code == EXIT_OK and not dry:
        print("Not: Codex yalnızca güvenilir projelerde proje config'ini okur; projeyi Codex'te güvenilir işaretleyin.")
    return code


# ---------------------------------------------------------------------------
# JSON (Claude Code, opencode)
# ---------------------------------------------------------------------------

def strip_jsonc(text: str) -> tuple[str, bool]:
    """JSONC yorumlarını (// ve /* */) dizgi dışında kaldırır. (metin, yorum_var) döndürür."""
    out: list[str] = []
    i = 0
    n = len(text)
    had = False
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            had = True
            j = text.find("\n", i)
            i = n if j == -1 else j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            had = True
            j = text.find("*/", i + 2)
            if j == -1:
                raise Stop("Hata: kapanmamış /* ... */ yorumu var. Dosya değiştirilmedi.")
            i = j + 2
            continue
        out.append(c)
        i += 1
    return "".join(out), had


def _expect_dict(data: Any, path: Path) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise Stop(f"Hata: {path} bir JSON nesnesi olmalı. Dosya değiştirilmedi.")
    return data


def _parse_json_strict(text: Optional[str], path: Path) -> dict[str, Any]:
    if text is None or not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Stop(
            f"Hata: {path} geçerli JSON değil (satır {exc.lineno}: {exc.msg}). "
            "Dosya değiştirilmedi; düzeltip yeniden çalıştırın."
        )
    return _expect_dict(data, path)


def _parse_jsonc_object(text: str, path: Path) -> tuple[dict[str, Any], bool]:
    """(veri, yorum_var). Yorumlu dosya yalnızca okunur, bu fonksiyon asla yazmaz."""
    try:
        return _expect_dict(json.loads(text), path), False
    except json.JSONDecodeError:
        pass
    stripped, had = strip_jsonc(text)
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise Stop(
            f"Hata: {path} JSON/JSONC olarak okunamadı (satır {exc.lineno}: {exc.msg}). "
            "Dosya değiştirilmedi; düzeltip yeniden çalıştırın."
        )
    return _expect_dict(data, path), had


def dump_json(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _write_json_if_changed(path: Path, old: Optional[str], current: dict[str, Any],
                           merged: dict[str, Any], dry: bool) -> int:
    if old is not None and merged == current:
        print(f"Değişiklik yok, dosya zaten güncel: {path}")
        return EXIT_OK
    return _apply(path, old, dump_json(merged), dry)


def merge_claude(data: dict[str, Any], python: str, script: str, repo: str) -> dict[str, Any]:
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise Stop("Hata: .mcp.json içindeki 'mcpServers' bir nesne değil. Dosya değiştirilmedi.")
    servers[SERVER_NAME] = claude_entry(python, script, repo)
    return data


def claude_desktop_config_path() -> Path:
    """Claude masaüstü uygulamasının yapılandırma dosyası (WB_MCP_CLAUDE_DESKTOP_CONFIG ile değiştirilebilir)."""
    env = os.environ.get("WB_MCP_CLAUDE_DESKTOP_CONFIG")
    if env:
        return Path(env)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) / "Claude" / "claude_desktop_config.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def claude_desktop_entry(python: str, script: str, repo: str) -> dict[str, Any]:
    # Masaüstü uygulaması yalnız command / args / env okur (type / timeout yok).
    return {"command": python, "args": server_args(script, repo), "env": {}}


def run_claude_desktop(python: str, script: str, repo: str, dry: bool) -> int:
    path = claude_desktop_config_path()
    old = _read_text(path)
    current = _parse_json_strict(old, path)
    merged = copy.deepcopy(current)
    servers = merged.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise Stop(f"Hata: {path} içindeki 'mcpServers' bir nesne değil. Dosya değiştirilmedi.")
    servers[SERVER_NAME] = claude_desktop_entry(python, script, repo)
    rc = _write_json_if_changed(path, old, current, merged, dry)
    if rc == EXIT_OK and not dry:
        print("Claude masaüstü uygulamasını tamamen kapatıp yeniden açın (tepsi simgesinden Quit); "
              f"{SERVER_NAME} araçları ondan sonra görünür.")
    return rc


def run_claude(repo_dir: Path, python: str, script: str, repo: str, dry: bool) -> int:
    path = repo_dir / ".mcp.json"
    old = _read_text(path)
    current = _parse_json_strict(old, path)
    merged = merge_claude(copy.deepcopy(current), python, script, repo)
    return _write_json_if_changed(path, old, current, merged, dry)


def merge_opencode(data: dict[str, Any], fmt: str, python: str, script: str, repo: str) -> dict[str, Any]:
    entry = opencode_entry(python, script, repo, fmt)
    mcp = data.setdefault("mcp", {})
    if not isinstance(mcp, dict):
        raise Stop("Hata: opencode.json içindeki 'mcp' bir nesne değil. Dosya değiştirilmedi.")
    if fmt == "v2":
        servers = mcp.setdefault("servers", {})
        if not isinstance(servers, dict):
            raise Stop("Hata: opencode.json içindeki 'mcp.servers' bir nesne değil. Dosya değiştirilmedi.")
        servers[SERVER_NAME] = entry
    else:
        mcp[SERVER_NAME] = entry
    return data


def detect_opencode_major() -> Optional[int]:
    """`opencode --version` çıktısından ana sürümü okur; belirlenemezse None."""
    exe = shutil.which("opencode")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=20,
            shell=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    text = (proc.stdout + b"\n" + proc.stderr).decode("utf-8", errors="replace")
    match = re.search(r"(\d+)\.(\d+)", text)
    return int(match.group(1)) if match else None


def resolve_opencode_format(fmt_arg: str) -> Optional[str]:
    if fmt_arg in ("v1", "v2"):
        return fmt_arg
    major = detect_opencode_major()
    if major is None:
        return None
    return "v2" if major >= 2 else "v1"


def run_opencode(repo_dir: Path, python: str, script: str, repo: str,
                 fmt_arg: str, dry: bool) -> int:
    cfg = repo_dir / "opencode.json"
    if not cfg.exists() and (repo_dir / "opencode.jsonc").exists():
        raise Stop(
            "Hata: opencode.jsonc var, opencode.json yok. Bu betik .jsonc dosyasını değiştirmez; "
            f"şablonu elle ekleyin: {TEMPLATE_DIR / 'opencode_v2.jsonc'}"
        )
    fmt = resolve_opencode_format(fmt_arg)
    if fmt is None:
        print("Uyarı: opencode sürümü belirlenemedi (`opencode --version` çalışmadı). Hiçbir dosya yazılmadı.")
        print("Yapılandırmayı elle ekleyin:")
        print(f"  v2 (güncel sürüm): {TEMPLATE_DIR / 'opencode_v2.jsonc'}")
        print(f"  v1 (eski sürüm):   {TEMPLATE_DIR / 'opencode_v1.json'}")
        return EXIT_OPENCODE_UNKNOWN
    old = _read_text(cfg)
    if old is None or not old.strip():
        current: dict[str, Any] = {"$schema": OPENCODE_SCHEMA}
        commented = False
    else:
        current, commented = _parse_jsonc_object(old, cfg)
    merged = merge_opencode(copy.deepcopy(current), fmt, python, script, repo)
    if commented:
        if merged == current:
            print(f"Değişiklik yok, dosya zaten güncel: {cfg}")
            return EXIT_OK
        template = TEMPLATE_DIR / ("opencode_v2.jsonc" if fmt == "v2" else "opencode_v1.json")
        raise Stop(
            "Hata: opencode.json yorum içeriyor. Betik yorumları koruyarak birleştiremediği için "
            f"dosya değiştirilmedi. Aşağıdaki bloğu elle ekleyin: {template}"
        )
    return _write_json_if_changed(cfg, old, current, merged, dry)


# ---------------------------------------------------------------------------
# Ortak yazma
# ---------------------------------------------------------------------------

def _read_text(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    try:
        return path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Stop(f"Hata: {path} UTF-8 değil. Dosya değiştirilmedi.") from exc


def _apply(path: Path, old: Optional[str], new: str, dry: bool) -> int:
    if old == new:
        print(f"Değişiklik yok, dosya zaten güncel: {path}")
        return EXIT_OK
    if dry:
        print(f"[kuru çalıştırma] {path} dosyasına yazılacak içerik:")
        print(new, end="")
        return EXIT_OK
    path.parent.mkdir(parents=True, exist_ok=True)
    if old is not None:
        backup = path.with_name(path.name + ".bak")
        shutil.copy2(path, backup)
        print(f"Yedek alındı: {backup}")
    tmp = path.with_name(path.name + ".tmp-istemci")
    tmp.write_bytes(new.encode("utf-8"))
    os.replace(tmp, path)
    print(f"Yazıldı: {path}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # argparse varsayılanı 2 kullanır; biz 1 kullanırız
        self.print_usage(sys.stderr)
        sys.stderr.write(f"Hata: {message}\n")
        sys.exit(EXIT_USAGE)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(description=f"{SERVER_NAME} (MiHAD) MCP sunucusunu istemci yapılandırmalarına kaydeder.")
    p.add_argument("--client", required=True, choices=["claude", "claude-desktop", "codex", "codex-global", "opencode"])
    p.add_argument("--python", required=True, help="Venv python.exe mutlak yolu")
    p.add_argument("--script", required=True, help="run_workbench_mcp.py mutlak yolu")
    p.add_argument("--repo", required=True, help="Depo kökü mutlak yolu")
    p.add_argument("--opencode-format", default="auto", choices=["v1", "v2", "auto"])
    p.add_argument("--dry-run", action="store_true", help="Dosyaya yazmadan içeriği göster")
    return p


def _force_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv: Optional[list[str]] = None) -> int:
    _force_utf8_stdio()
    args = build_parser().parse_args(argv)
    try:
        python = _check_abs("--python", args.python)
        script = _check_abs("--script", args.script)
        repo = _check_abs("--repo", args.repo)
        repo_dir = Path(repo)
        if not repo_dir.is_dir():
            raise Stop(f"Hata: depo kökü bulunamadı: {repo}", EXIT_USAGE)
        if args.client == "claude":
            return run_claude(repo_dir, python, script, repo, args.dry_run)
        if args.client == "claude-desktop":
            return run_claude_desktop(python, script, repo, args.dry_run)
        if args.client == "codex":
            return run_codex(repo_dir / ".codex" / "config.toml", python, script, repo, args.dry_run)
        if args.client == "codex-global":
            return run_codex(Path.home() / ".codex" / "config.toml", python, script, repo, args.dry_run)
        return run_opencode(repo_dir, python, script, repo, args.opencode_format, args.dry_run)
    except Stop as exc:
        print(exc.message, file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
