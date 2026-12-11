"""MitCad tasarımı (.mitcad) -> adlı yüzlü STEP + adlandırılmış seçimler (polyMesher yamaları).

MitCad'de yüzlere "Seçim Kümesi" (Selection Set, SpaceClaim'deki Named Selection karşılığı) verilir: yüzler
topolojik adlarıyla tutulur, bu yüzden sonraki CAD işlemlerinden (uzatma, kesme, kenar yuvarlatma, parametre
değişikliği...) sonra da aynı yüzlerde kalır. MitCad STEP dışa aktarımı bu yüzlere kümenin adını yazar
(``ADVANCED_FACE('inlet', ...)``); polyMesher hücresi bu adları yama adı olarak kullanır
(``mesh_polymesher._geometric_match`` / ``step_faces``).

Burada ``mitcad-cli`` arayüzsüz çalıştırılır::

    mitcad-cli run betik.json --open tasarim.mitcad --query sorgu.json cevap.json

``betik.json`` = ``[{"cmd": "export", "path": "<geometry.step>"}]``, ``sorgu.json`` = ``{"query": "selection_sets"}``.

``mitcad-cli`` yolu: Seçenekler > Ek seçenekler (JSON) ``{"mitcad_cli": "..."}``, ``MTAGWB_MITCAD_CLI`` ortam
değişkeni ya da gömülü ``bilesenler/mitcad`` klasöründe (ve alt klasörlerinde) bulunan ``mitcad-cli[.exe]``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .base import EngineError, run_process, tool_setting

CLI_NAMES = ("mitcad-cli.exe", "mitcad-cli")


def find_cli(settings=None) -> str:
    """mitcad-cli yolu; bulunamazsa boş dize."""
    given = tool_setting(settings, "mitcad_cli", default="")
    if given:
        return given
    from workbench.core.settings import bundled_dir
    root = bundled_dir("mitcad")
    if not root.is_dir():
        return ""
    for name in CLI_NAMES:                 # önce bilinen yerler: kök, uygulama/, bin/, build/*/bin
        for sub in ("", "uygulama", "bin", "uygulama/bin"):
            p = root / sub / name
            if p.is_file():
                return str(p)
    for dirpath, _dirs, files in os.walk(root):
        if any(part in {"core", "app", "geometry", "docs", "tools", "third_party", ".git"}
               for part in Path(dirpath).relative_to(root).parts[:1]):
            continue                          # kaynak ağacı: derlenmiş araç orada aranmaz
        for name in CLI_NAMES:
            if name in files:
                return str(Path(dirpath) / name)
    return ""


def face_selections(answer: dict) -> list[dict]:
    """``selection_sets`` sorgusunun cevabından yüz içeren kümeler: [{"name", "kind": "face", "faces"}].

    Yüzü olmayan kümeler (yalnız gövde, bileşen, unsur) yama vermez ve listelenmez. Etkin olmayan (bastırılmış ya
    da zaman çizelgesi işaretinden sonraki) üyeler sayılmaz.
    """
    sets = answer.get("selection_sets") if isinstance(answer, dict) else None
    if sets is None and isinstance(answer, list):
        sets = answer
    out: list[dict] = []
    for s in sets or []:
        if not isinstance(s, dict):
            continue
        faces = [m for m in s.get("members") or []
                 if isinstance(m, dict) and m.get("kind") == "face" and m.get("exists", True)
                 and m.get("active", True)]
        if faces and s.get("name"):
            out.append({"name": str(s["name"]), "kind": "face", "faces": len(faces)})
    return out


def export_design(cli: str, design: Path, workdir: Path, *, log=None, cancel=None) -> dict:
    """``design`` -> ``workdir/geometry.step`` (yüz adlarıyla) ve yüz seçim kümeleri.

    Döner: {"step": yol, "named_selections": [...]}. Hata: EngineError.
    """
    if not cli or not os.path.isfile(cli):
        raise EngineError("mitcad-cli bulunamadı: MitCad'i derleyip 'bilesenler/mitcad' altına koyun ya da "
                          "Seçenekler > Ek seçenekler'de {\"mitcad_cli\": \"...\\\\mitcad-cli.exe\"} verin.")
    workdir.mkdir(parents=True, exist_ok=True)
    step = workdir / "geometry.step"
    script = workdir / "mitcad_disa_aktar.json"
    query = workdir / "mitcad_sorgu.json"
    answer = workdir / "mitcad_kumeler.json"
    for p in (step, answer):
        p.unlink(missing_ok=True)
    script.write_text(json.dumps([{"cmd": "export", "path": str(step)}]), encoding="utf-8")
    query.write_text(json.dumps({"query": "selection_sets"}), encoding="utf-8")
    cmd = [cli, "run", str(script), "--open", str(design), "--query", str(query), str(answer)]
    rc = run_process(cmd, cwd=workdir, log=log, cancel=cancel)
    if rc != 0 or not step.is_file():
        raise EngineError(f"MitCad STEP dışa aktarımı başarısız (çıkış kodu {rc}): {design.name}")
    sels: list[dict] = []
    if answer.is_file():
        try:
            sels = face_selections(json.loads(answer.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            if log:
                log(f"UYARI: MitCad seçim kümeleri okunamadı: {exc}")
    return {"step": str(step), "named_selections": sels}
