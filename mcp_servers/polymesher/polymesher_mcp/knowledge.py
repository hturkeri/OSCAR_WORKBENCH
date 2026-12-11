"""Belgeler, sürüm notları ve vaka (örnek / kabul / çalışma klasörü) bilgisi (WP3).

* ``list_docs`` / ``read_doc``: ``docs/**/*.md``, ``DERLEME.txt``, ``SURUM_NOTLARI_v*.txt``
* ``release_version`` / ``release_notes``
* ``list_cases``: ``ornek/**`` (örnekler), ``run/accept/kabul_listesi.json`` (kabul), ``work_dir`` (çalışma)
* ``prepare_case``: salt okunur bir örneği ``work_dir/<ad>`` altına kopyalar (cfg + okunan dosyalar)

Qt, ``mcp`` ve pmgui içe aktarılmaz.
"""
from __future__ import annotations

import json
import re
import shutil
import os
from pathlib import Path, PureWindowsPath
from typing import Any

try:  # WP1
    from .errors import PmMcpError
except ImportError:  # pragma: no cover
    class PmMcpError(Exception):  # type: ignore[no-redef]
        def __init__(self, message_tr: str = "", **_kw: Any) -> None:
            super().__init__(message_tr)
            self.message_tr = message_tr

from .keyref import fold

RELEASE_RE = re.compile(r"^SURUM_NOTLARI_v([0-9]+(?:\.[0-9]+)*)\.txt$", re.IGNORECASE)
MAX_RECORD_BYTES = 8 * 1024 * 1024


# ------------------------------------------------------------------------------------------------ okuma
def _read_text(path: Path) -> str:
    data = Path(path).read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    for enc in ("utf-8", "cp1254"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _vkey(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


# ------------------------------------------------------------------------------------------------ sürüm notları
def _release_files(mesher_dir: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    d = Path(mesher_dir)
    if d.is_dir():
        for p in d.iterdir():
            m = RELEASE_RE.match(p.name)
            if m and p.is_file():
                out["v" + m.group(1)] = p
    return dict(sorted(out.items(), key=lambda kv: _vkey(kv[0][1:])))


def release_version(mesher_dir: Path) -> str:
    """En son ``SURUM_NOTLARI_v*.txt`` dosyasının sürümü (ör. ``v33.2``); yoksa ``bilinmiyor``."""
    files = _release_files(mesher_dir)
    return list(files)[-1] if files else "bilinmiyor"


def release_notes_file(mesher_dir: Path, version: str = "latest") -> Path | None:
    files = _release_files(mesher_dir)
    if not files:
        return None
    if version in (None, "", "latest"):
        return files[list(files)[-1]]
    v = version.strip()
    if not v.lower().startswith("v"):
        v = "v" + v
    return files.get(v)


def release_notes(mesher_dir: Path, version: str = "latest") -> str:
    p = release_notes_file(mesher_dir, version)
    if p is None:
        have = ", ".join(_release_files(mesher_dir)) or "(hiç sürüm notu yok)"
        raise PmMcpError(f"Sürüm notu bulunamadı: '{version}'. Mevcut sürümler: {have}.")
    return _read_text(p)


# ------------------------------------------------------------------------------------------------ belgeler
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def _doc_title(text: str, fallback: str) -> str:
    in_fence = False
    for ln in text.splitlines()[:80]:
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _HEADING.match(ln)
        if m:
            return m.group(2).strip()
    for ln in text.splitlines()[:10]:
        if ln.strip():
            return ln.strip()[:120]
    return fallback


def _doc_index(mesher_dir: Path) -> list[dict[str, Any]]:
    d = Path(mesher_dir)
    out: list[dict[str, Any]] = []
    docs = d / "docs"
    if docs.is_dir():
        for p in sorted(docs.rglob("*.md")):
            if not p.is_file():
                continue
            rel = p.relative_to(docs).as_posix()
            name = rel[:-3]
            out.append({"name": name, "uri_name": name.replace("/", "--"), "kind": "doc", "path": p})
    for fname, nm, kind in (("DERLEME.txt", "DERLEME", "build_notes"),):
        p = d / fname
        if p.is_file():
            out.append({"name": nm, "uri_name": nm, "kind": kind, "path": p})
    for v, p in reversed(list(_release_files(d).items())):
        out.append({"name": p.stem, "uri_name": p.stem, "kind": "release_notes", "path": p})
    return out


def list_docs(mesher_dir: Path) -> list[dict[str, Any]]:
    """[{name, uri_name, kind, path, title, bytes}]; ``path`` mesher_dir'e göredir."""
    d = Path(mesher_dir)
    res: list[dict[str, Any]] = []
    for e in _doc_index(d):
        p: Path = e["path"]
        try:
            with open(p, "rb") as f:
                head = f.read(4096)
            title = _doc_title(head.decode("utf-8", errors="replace"), e["name"])
            size = p.stat().st_size
        except OSError:
            continue
        res.append({"name": e["name"], "uri_name": e["uri_name"], "kind": e["kind"],
                    "path": p.relative_to(d).as_posix(), "title": title, "bytes": size})
    return res


def _norm_doc_name(name: str) -> str:
    n = (name or "").strip().replace("\\", "/").replace("--", "/")
    if n.lower().startswith("docs/"):
        n = n[5:]
    for suf in (".md", ".txt"):
        if n.lower().endswith(suf):
            n = n[: -len(suf)]
    return n.strip("/").lower()


def _headings(text: str, is_md: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    lines = text.splitlines()
    if is_md:
        in_fence = False
        for i, ln in enumerate(lines):
            if ln.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            m = _HEADING.match(ln)
            if m:
                out.append({"line": i, "level": len(m.group(1)), "title": m.group(2).strip()})
    else:
        for i, ln in enumerate(lines):
            if re.match(r"^\d+[.)]\s+\S", ln):
                out.append({"line": i, "level": 1, "title": ln.strip()})
            elif i + 1 < len(lines) and ln.strip() and not ln.startswith(" ") and re.fullmatch(r"[=\-]{4,}", lines[i + 1].strip() or "x"):
                out.append({"line": i, "level": 1, "title": ln.strip()})
    return out


def read_doc(mesher_dir: Path, name: str, section: str | None = None, max_chars: int = 20000) -> dict[str, Any]:
    """Belge metni. ``section``: başlığı bu metni içeren (büyük/küçük harf ve Türkçe harf duyarsız) bölüm."""
    d = Path(mesher_dir)
    idx = _doc_index(d)
    want = _norm_doc_name(name)
    hit = next((e for e in idx if _norm_doc_name(e["name"]) == want), None)
    if hit is None:  # 'latest' / 'surum_notlari' kısayolları
        if want in ("latest", "surum_notlari", "release_notes", "release-notes"):
            p = release_notes_file(d, "latest")
            hit = next((e for e in idx if p is not None and e["path"] == p), None)
    if hit is None:
        close = [e["name"] for e in idx if want and want in _norm_doc_name(e["name"])][:8]
        hint = f" Benzer adlar: {', '.join(close)}." if close else " list_docs ile mevcut belgeleri görün."
        raise PmMcpError(f"Belge bulunamadı: '{name}'.{hint}")
    text = _read_text(hit["path"])
    is_md = hit["path"].suffix.lower() == ".md"
    heads = _headings(text, is_md)
    lines = text.splitlines()
    matched: str | None = None
    if section:
        q = fold(section.strip())
        pos = next((i for i, h in enumerate(heads) if q in fold(h["title"])), None)
        if pos is None:
            avail = [h["title"] for h in heads][:25]
            more = "Bu belgede bölüm başlığı yok." if not heads else "Mevcut bölümler: " + "; ".join(avail) + "."
            raise PmMcpError(f"'{section}' başlığını içeren bölüm bulunamadı ({hit['name']}). {more}")
        h = heads[pos]
        end = len(lines)
        for h2 in heads[pos + 1:]:
            if h2["level"] <= h["level"]:
                end = h2["line"]
                break
        text = "\n".join(lines[h["line"]:end])
        matched = h["title"]
    max_chars = max(500, int(max_chars or 20000))
    total = len(text)
    truncated = total > max_chars
    if truncated:
        text = text[:max_chars]
        text = text[: text.rfind("\n")] if "\n" in text[max_chars // 2:] else text
    return {"name": hit["name"], "kind": hit["kind"], "path": hit["path"].relative_to(d).as_posix(),
            "title": _doc_title(text if matched is None else _read_text(hit["path"])[:4096], hit["name"]),
            "section": matched, "total_chars": total, "returned_chars": len(text), "truncated": truncated,
            "headings": [h["title"] for h in heads][:60] if not matched else [],
            "hint_tr": ("Metin kırpıldı: 'section' ile belirli bir bölümü isteyin." if truncated else ""),
            "text": text}


# ------------------------------------------------------------------------------------------------ vakalar
def _cfg_geometry(cfg_path: Path) -> str | None:
    try:
        for ln in _read_text(cfg_path).splitlines():
            s = ln.split("#", 1)[0].split()
            if s and s[0] == "geometry" and len(s) > 1:
                return s[1]
    except OSError:
        return None
    return None


def _cfg_outputs(cfg_path: Path) -> list[str]:
    out: list[str] = []
    try:
        for ln in _read_text(cfg_path).splitlines():
            s = ln.split("#", 1)[0].split()
            if len(s) >= 3 and s[0] == "output":
                out.append(s[2])
    except OSError:
        pass
    return out


def _last_result(case_dir: Path, outputs: list[str]) -> dict[str, Any] | None:
    """Çıktı klasöründeki ``polyMesher_kayit.json`` ``sonuc`` alanı ya da log.txt'nin son ``RESULT:`` satırı."""
    cands = [case_dir / o / "polyMesher_kayit.json" for o in outputs if not o.lower().endswith(".msh")]
    cands += [case_dir / "foamCase" / "polyMesher_kayit.json", case_dir / "polyMesher_kayit.json"]
    for p in cands:
        try:
            if p.is_file() and p.stat().st_size <= MAX_RECORD_BYTES:
                rec = json.loads(p.read_text(encoding="utf-8"))
                sonuc = rec.get("sonuc")
                if sonuc is not None:
                    return {"source": "run_record", "path": str(p), "sonuc": sonuc}
        except (OSError, ValueError):
            continue
    for nm in ("log.txt", "polyMesher.log", "mesh.log"):
        p = case_dir / nm
        try:
            if p.is_file():
                last = None
                with open(p, "rb") as f:
                    for raw in f:
                        if raw.startswith(b"RESULT:"):
                            last = raw.decode("utf-8", errors="replace").strip()
                if last:
                    return {"source": "log", "path": str(p), "result_line": last}
        except OSError:
            continue
    return None


def _case_info(name: str, source: str, case_dir: Path, cfgs: list[str], sandbox: Any, desc: str = "",
               extra: dict[str, Any] | None = None, geometry: str | None = None) -> dict[str, Any]:
    pref = next((c for c in ("mesh.cfg", "surface.cfg") if c in cfgs), cfgs[0] if cfgs else None)
    geom_raw = geometry or (_cfg_geometry(case_dir / pref) if pref else None)
    geom_present = bool(geom_raw and (case_dir / geom_raw).is_file())
    outputs: list[str] = []
    for c in cfgs:
        outputs += [o for o in _cfg_outputs(case_dir / c) if o not in outputs]
    has_out = False
    for o in outputs + ["foamCase", "polyCase"]:
        q = case_dir / o
        try:
            if q.is_file() or (q.is_dir() and any(q.iterdir())):
                has_out = True
                break
        except OSError:
            continue
    if not has_out and (case_dir / "polyMesher_kayit.json").is_file():
        has_out = True
    writable = None
    if sandbox is not None:
        try:
            writable = bool(sandbox.writable(case_dir))
        except Exception:  # noqa: BLE001
            writable = None
    info = {"name": name, "source": source, "dir": str(case_dir), "cfgs": cfgs,
            "geometry": geom_raw, "geometry_present": geom_present, "has_outputs": has_out,
            "last_result": _last_result(case_dir, outputs),
            "read_only": (not writable) if writable is not None else None, "description_tr": desc}
    if extra:
        info.update(extra)
    return info


def _example_desc(d: Path, cfgs: list[str], name: str) -> str:
    for nm in ("KAYNAK.txt",):
        p = d / nm
        if p.is_file():
            first = [l.strip() for l in _read_text(p).splitlines() if l.strip()]
            if first:
                return first[0][:160]
    kg = _kaynak_geometri(d)
    if kg:
        return f"{name}: kaynak geometri {kg.replace(chr(92), '/').rsplit('/', 1)[-1]}"
    for c in cfgs[:1]:
        try:
            for ln in _read_text(d / c).splitlines()[:6]:
                s = ln.strip()
                if s.startswith("#") and len(s) > 3 and "written by" not in s:
                    return s.lstrip("# ").strip()[:160]
        except OSError:
            pass
    return f"Örnek vaka: {name}"


def _scan_example_dirs(root: Path, max_depth: int = 3) -> list[tuple[Path, list[str]]]:
    found: list[tuple[Path, list[str]]] = []

    def walk(d: Path, depth: int) -> None:
        try:
            entries = sorted(d.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return
        cfgs = [p.name for p in entries if p.is_file() and p.suffix.lower() == ".cfg"]
        if cfgs and d != root:
            found.append((d, cfgs))
        if depth >= max_depth:
            return
        for p in entries:
            if p.is_dir() and not p.name.startswith(".") and p.name not in ("constant", "system", "0", "foamCase",
                                                                          "gorseller", "__pycache__"):
                walk(p, depth + 1)

    walk(root, 1)
    return found


def _examples(cfg: Any, sandbox: Any) -> list[dict[str, Any]]:
    md = Path(cfg.mesher_dir)
    ornek = md / "ornek"
    out: list[dict[str, Any]] = []
    if ornek.is_dir():
        # ornek/ kökündeki gevşek cfg dosyaları: her biri bir vaka
        for p in sorted(ornek.glob("*.cfg")):
            out.append(_case_info(p.stem, "examples", ornek, [p.name], sandbox, _example_desc(ornek, [p.name], p.stem)))
        for d, cfgs in _scan_example_dirs(ornek):
            rel = d.relative_to(ornek).as_posix()
            out.append(_case_info(rel, "examples", d, cfgs, sandbox, _example_desc(d, cfgs, rel)))
    sw = md / "swirler.cfg"
    if sw.is_file():
        out.append(_case_info("swirler", "examples", md, ["swirler.cfg"], sandbox,
                              "Swirler + yanma odası kutusu (kök dizindeki örnek cfg)."))
    return out


def _acceptance(cfg: Any, sandbox: Any) -> list[dict[str, Any]]:
    d = Path(cfg.mesher_dir) / "run" / "accept"
    lst = d / "kabul_listesi.json"
    out: list[dict[str, Any]] = []
    if not lst.is_file():
        return out
    try:
        data = json.loads(_read_text(lst))
    except ValueError:
        return out
    for t in data.get("testler", []):
        variants = dict(t.get("cfg") or {})
        cfgs = [v for v in variants.values() if isinstance(v, str)]
        geom = t.get("geometri")
        extra = {"kind": t.get("tur"), "cfg_variants": variants, "bl": t.get("bl"), "bl_ar": t.get("bl_ar"),
                 "scale": t.get("olcek"), "note_tr": "Geometri tools/kabul_geometrileri.py ile üretilir; yoksa önce üretilmelidir."}
        info = _case_info(str(t.get("ad")), "acceptance", d, cfgs, sandbox, str(t.get("aciklama") or ""), extra, geom)
        info["has_outputs"] = False  # kabul cfg'lerinin çıktı klasörleri arşivde tutulmaz
        info["last_result"] = None
        out.append(info)
    return out


def _workdir(cfg: Any, sandbox: Any) -> list[dict[str, Any]]:
    wd = Path(cfg.work_dir)
    out: list[dict[str, Any]] = []
    if not wd.is_dir():
        return out
    for d, cfgs in _scan_example_dirs(wd, max_depth=3):
        rel = d.relative_to(wd).as_posix()
        out.append(_case_info(rel, "workdir", d, cfgs, sandbox, f"Çalışma klasörü vakası: {rel}"))
    return out


def list_cases(cfg: Any, sandbox: Any, source: str = "all") -> dict[str, Any]:
    """Vaka listesi. ``source``: examples | acceptance | workdir | all."""
    if source not in ("examples", "acceptance", "workdir", "all"):
        raise PmMcpError(f"Geçersiz kaynak '{source}': examples, acceptance, workdir ya da all olmalı.")
    cases: list[dict[str, Any]] = []
    if source in ("examples", "all"):
        cases += _examples(cfg, sandbox)
    if source in ("acceptance", "all"):
        cases += _acceptance(cfg, sandbox)
    if source in ("workdir", "all"):
        cases += _workdir(cfg, sandbox)
    return {"cases": cases, "count": len(cases),
            "hint_tr": "Örnek ve kabul vakaları salt okunurdur: ağlamadan önce prepare_case ile çalışma klasörüne kopyalayın."}


# ------------------------------------------------------------------------------------------------ prepare_case
_DEST_RE = re.compile(r"^[\w][\w.\-]*$", re.UNICODE)


def _find_case_cfg(cfg: Any, sandbox: Any, source_cfg: str) -> Path:
    """``source_cfg``: cfg yolu ya da list_cases vaka adı (``ad`` ya da ``ad:dosya.cfg``)."""
    try:
        p = sandbox.resolve(source_cfg, base=Path(cfg.work_dir), must_exist=True, kind="file")
        return p
    except PmMcpError as first:
        name, _, variant = str(source_cfg).partition(":")
        for c in list_cases(cfg, sandbox, "all")["cases"]:
            if c["name"] == name and c["cfgs"]:
                pick = variant if variant in c["cfgs"] else next((x for x in ("mesh.cfg",) if x in c["cfgs"]), c["cfgs"][0])
                return sandbox.resolve(str(Path(c["dir"]) / pick), must_exist=True, kind="file")
        raise first


def _kaynak_geometri(src_dir: Path) -> str | None:
    p = src_dir / "kaynak_geometri.txt"
    if not p.is_file():
        return None
    for ln in _read_text(p).splitlines():
        if ln.strip():
            return ln.strip()
    return None


def _geometry_fallback(src_dir: Path, mesher_dir: Path) -> Path | None:
    """cfg'deki geometri yoksa ``kaynak_geometri.txt`` içindeki özgün dosya adını yakın klasörlerde ara."""
    raw = _kaynak_geometri(src_dir)
    if not raw:
        return None
    base = raw.replace("\\", "/").rsplit("/", 1)[-1]
    for d in (src_dir, src_dir.parent, mesher_dir / "ornek", mesher_dir):
        q = d / base
        if q.is_file():
            return q
    return None


def prepare_case(cfg: Any, sandbox: Any, source_cfg: str, dest_name: str, include_outputs: bool = False) -> dict[str, Any]:
    """cfg + okunan dosyalar (geometry, boiBody file, surfaceLoad, face_identities.txt, kaynak_geometri.txt) ve
    istenirse çıktılar ``work_dir/<dest_name>`` altına kopyalanır. Hedef varsa reddedilir."""
    from . import cfgtools  # gecikmeli

    if not _DEST_RE.match(dest_name or "") or dest_name in (".", ".."):
        raise PmMcpError("Hedef ad yalnız harf, rakam, '_', '-', '.' içerebilir ve bir yol olamaz "
                         f"(verilen: '{dest_name}').")
    src = _find_case_cfg(cfg, sandbox, source_cfg)
    src_dir = src.parent
    dest = sandbox.resolve(Path(cfg.work_dir) / dest_name, write=True)
    if dest.exists():
        raise PmMcpError(f"Hedef zaten var: {dest}. Başka bir ad seçin (varolan klasör üzerine yazılmaz).")
    text = _read_text(src)
    parsed = cfgtools.parse_cfg_text(text)
    refs = cfgtools.file_refs(parsed, src_dir)
    copied: list[str] = []
    missing: list[dict[str, Any]] = []
    notes: list[str] = []
    kept_abs: list[str] = []
    new_text = text
    dest.mkdir(parents=True, exist_ok=False)
    try:
        shutil.copy2(src, dest / src.name)
        copied.append(src.name)
        done: set[str] = set()
        for r in refs:
            if r["mode"] != "r":
                continue
            raw = r["raw"]
            if raw in done:
                continue
            rp = Path(raw)
            srcf = Path(r["resolved"])
            wp = PureWindowsPath(raw)
            if not rp.is_absolute() and (wp.drive or wp.root):
                # '\\x.step' (sürücüsüz kök) ya da 'C:x.step' (sürücüye göreli): dest/rel ile hedef dışına çıkar
                missing.append({"role": r["role"], "raw": raw, "expected": str(srcf),
                                "reason_tr": "kök / sürücüye göreli yol kabul edilmez"})
                continue
            if rp.is_absolute():
                if srcf.is_file() and sandbox.readable(srcf):
                    kept_abs.append(raw)
                    done.add(raw)
                    continue
                missing.append({"role": r["role"], "raw": raw, "expected": str(srcf), "reason_tr": "mutlak yol bulunamadı"})
                continue
            if not srcf.is_file():
                fb = _geometry_fallback(src_dir, Path(cfg.mesher_dir)) if r["role"] == "geometry" else None
                if fb is None:
                    if r["role"] == "surfaceLoad":
                        notes.append(f"'{raw}' yok: motor yüzeyi yeniden ağlar (surfaceLoad isteğe bağlıdır).")
                    missing.append({"role": r["role"], "raw": raw, "expected": str(srcf),
                                    "reason_tr": "kaynak klasörde yok", "optional": r["role"] == "surfaceLoad"})
                    continue
                srcf = fb
                notes.append(f"'{raw}' yok; kaynak_geometri.txt'teki özgün dosya ({fb.name}) bulundu ve '{raw}' adıyla kopyalandı.")
            if not sandbox.readable(srcf):
                missing.append({"role": r["role"], "raw": raw, "expected": str(srcf), "reason_tr": "okuma izni yok"})
                continue
            rel = Path(raw)
            if ".." in rel.parts:  # yukarı kaçan göreli ad: temel ada indir ve cfg satırını yaz
                newname = rel.name
                new_text = re.sub(r"(?m)^(\s*(?:geometry|boiBody\s+file|surfaceLoad)\s+\"?)" + re.escape(raw), r"\g<1>" + newname.replace("\\", "\\\\"),
                                  new_text)
                notes.append(f"'{raw}' proje dışına çıkıyordu; '{newname}' olarak kopyalandı ve cfg güncellendi.")
                rel = Path(newname)
            try:
                tgt = sandbox.resolve(dest / rel, write=True)
                nd, nt = os.path.normcase(str(dest)), os.path.normcase(str(tgt))
                if nt != nd and not nt.startswith(nd.rstrip(os.sep) + os.sep):
                    raise PmMcpError(f"Hedef dosya vaka klasörünün dışına çıkıyor: {raw}")
            except PmMcpError as exc:
                missing.append({"role": r["role"], "raw": raw, "expected": str(srcf),
                                "reason_tr": f"hedef yol reddedildi: {exc}"})
                continue
            tgt.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(srcf, tgt)
            copied.append(rel.as_posix())
            done.add(raw)
        for nm in ("face_identities.txt", "kaynak_geometri.txt"):
            if (src_dir / nm).is_file() and nm not in copied:
                shutil.copy2(src_dir / nm, dest / nm)
                copied.append(nm)
        if new_text != text:
            (dest / src.name).write_text(new_text, encoding="utf-8")
        if include_outputs:
            outs: list[str] = []
            for r in refs:
                if r["mode"] == "w" and r["role"] in ("output_openfoam", "output_fluent", "blRecord", "runRecord", "capRecord"):
                    outs.append(r["raw"])
            outs += ["foamCase", "mesh.msh", "log.txt", "polyMesher.log", "surface.vtk", "surface.pmsurf"]
            for o in dict.fromkeys(outs):
                op = Path(o)
                if op.is_absolute() or ".." in op.parts:
                    continue
                s = src_dir / op
                if s.is_dir():
                    shutil.copytree(s, dest / op, dirs_exist_ok=True)
                    copied.append(op.as_posix() + "/")
                elif s.is_file() and op.as_posix() not in copied:
                    (dest / op).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(s, dest / op)
                    copied.append(op.as_posix())
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    req = [m for m in missing if not m.get("optional")]
    return {"dir": str(dest), "cfg_path": str(dest / src.name), "copied": copied, "missing": missing,
            "kept_absolute": kept_abs, "notes_tr": notes,
            "hint_tr": (("Eksik girdi var: " + ", ".join(m["raw"] for m in req) + ". Bunları '" + str(dest) +
                         "' altına koyun (geometri için örn. STEP dosyası).") if req else "Vaka hazır.")}
