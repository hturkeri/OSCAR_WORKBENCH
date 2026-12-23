"""Bölge önbelleği: parmak izi, durum dosyası ve bölge artefaktlarının bütünlüğü.

Parmak izi = program (SHA-256 + sürüm), çekirdek, bölge cfg'sinin etkin satırları (yüz numarası taşıyan `patch` ve
`geometry` satırları hariç: yama ataması geometri imzasındadır), bölgenin GEOMETRİK imzası (STEP baytları değil: kesim
çıktısının baytları koşudan koşuya kararlı değildir) ve okunan `.pmif` kayıtlarının SHA-256'ları.
Parmak izi değişmeyen ve artefaktı yerinde duran bölge yeniden ağlanmaz.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import fark as _fark
from . import surec

DURUM_SEMASI = "pmyerel-durum/1"
IZ_SEMASI = "pmyerel-parmakizi/1"
_AG_DOSYALARI = ("points", "faces", "owner", "neighbour", "boundary")


def cfg_etkin_satirlari(metin: str) -> list:
    out = []
    for ham in metin.splitlines():
        s = ham.split("#", 1)[0].split()
        if not s or s[0] in ("patch", "geometry", "output"):
            continue
        out.append(" ".join(s))
    return out


def parmak_izi(exe, cekirdek: str, cfg_metni: str, imza: dict, pmif: dict | None = None, boyut=None) -> dict:
    """pmif: {arayüz adı: okunan .pmif dosyasının yolu}; boyut: bölgenin okuduğu boyut kaydı (`sizeRecordRead`; yoksa None)."""
    sat = cfg_etkin_satirlari(cfg_metni)
    iz = _parmak_izi(exe, cekirdek, sat, imza, pmif)
    if boyut is not None:      # yalnız kayıt varken eklenir: kayıtsız (eski) parmak izleri değişmez
        iz["boyut_sha256"] = surec.dosya_sha(boyut)
    return iz


def _parmak_izi(exe, cekirdek, sat, imza, pmif) -> dict:
    return {"sema": IZ_SEMASI, "program_sha256": surec.program_sha(exe), "cekirdek": cekirdek, "cfg": sat,
            "cfg_sha256": hashlib.sha256("\n".join(sat).encode("utf-8")).hexdigest(),
            "pmif_sha256": {ad: (surec.dosya_sha(p) if Path(p).is_file() else None) for ad, p in sorted((pmif or {}).items())},
            "geometri": imza}


def iz_farki(eski: dict | None, yeni: dict, tolerans: float = _fark.VARSAYILAN_TOLERANS) -> str | None:
    """None: aynı; değilse farkın nedeni (kullanıcıya gösterilir)."""
    if not eski or eski.get("sema") != IZ_SEMASI:
        return "önceki parmak izi yok"
    if eski.get("program_sha256") != yeni["program_sha256"]:
        return "polyMesher programı değişti"
    if eski.get("cekirdek") != yeni["cekirdek"]:
        return "ağ çekirdeği değişti"
    if eski.get("cfg_sha256") != yeni["cfg_sha256"]:
        e, y = set(eski.get("cfg", [])), set(yeni["cfg"])
        fark = sorted({s.split()[0] for s in e ^ y})
        return "ağ ayarları değişti (" + ", ".join(fark[:6]) + ("..." if len(fark) > 6 else "") + ")"
    if eski.get("pmif_sha256") != yeni["pmif_sha256"]:
        return "okunan arayüz kaydı (.pmif) değişti"
    if eski.get("boyut_sha256") != yeni.get("boyut_sha256"):
        return "bölgenin boyut kaydı değişti"
    if not _fark.imzalar_ayni(eski.get("geometri", {"faces": [], "bbox": [0] * 6}), yeni["geometri"], tolerans):
        return "bölge geometrisi değişti"
    return None


def ag_izi(vaka) -> dict | None:
    """Bölge ağı dosyalarının boyutları (ucuz bütünlük denetimi); eksik dosya varsa None."""
    pm = Path(vaka) / "constant" / "polyMesh"
    out = {}
    for ad in _AG_DOSYALARI:
        try:
            out[ad] = os.stat(pm / ad).st_size
        except OSError:
            return None
    return out


def durum_oku(dizin) -> dict | None:
    p = Path(dizin) / "durum.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("sema") == DURUM_SEMASI else None


def json_yaz(yol, veri) -> None:
    p = Path(yol)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def durum_yaz(dizin, durum: dict) -> None:
    durum = dict(durum)
    durum["sema"] = DURUM_SEMASI
    json_yaz(Path(dizin) / "durum.json", durum)
