"""MitCad (.mitcad, JSON v2) dosyası okuma/yazma: yayınlanmış parametreler ve meridyen profilleri.

Yanma odası modeli sözleşmesi (AeroJET-CC-R02 ile uyumlu):
- Yayınlanmış parametreler (published=True) tasarım arayüzüdür:
    OL{i}_x / OL{i}_d / OL{i}_N, IL{i}_x / IL{i}_d / IL{i}_N   (delik sıraları, x kubbe ön yüzünden)
    FT_r_OL, FT_r_IL, FT_r_exit, FT_l, FT_OL_div_angle           (alev tüpü)
    SW_r_tip, SW_r_hub, SW_Vane_angle, SW_Vane_N, ...             (swirler)
    Diff_r_hub, Diff_r_tip, ST_r, NGV_r_hub, NGV_r_tip, ...       (zarf)
- Sketch 'FT' alev tüpü (liner) meridyen profili, sketch 'ANN' kasa/akış hacmi profilidir (x eksenel, y yarıçap, mm).
- Revolve 'FT_Body' sektör açısı (symmetric, toplam = d1) -> enjektör sayısı = 360 / açı.

Dosyayı yazarken yalnız parametre ifadeleri değişir; MitCad açılışta modeli yeniden hesaplar.
"""
from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path


def _feature(d, name=None, uid=None):
    for f in d["features"]:
        if (name and f.get("name") == name) or (uid and f.get("uid") == uid):
            return f
    return None


def _segments(sketch: dict, n_arc: int = 24):
    """Sketch'in (yapı çizgisi olmayan) doğru ve yaylarını nokta dizilerine çevirir (mm)."""
    P = {e["id"]: e["at"] for e in sketch["entities"] if e["type"] == "point"}
    segs = []
    for e in sketch["entities"]:
        if e.get("construction"):
            continue
        if e["type"] == "line":
            segs.append([tuple(P[e["start"]]), tuple(P[e["end"]])])
        elif e["type"] == "arc":
            c, s, t = P[e["center"]], P[e["start"]], P[e["end"]]
            R = math.dist(c, s)
            a0 = math.atan2(s[1] - c[1], s[0] - c[0])
            a1 = math.atan2(t[1] - c[1], t[0] - c[0])
            da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi  # kısa yay
            segs.append([(c[0] + R * math.cos(a0 + da * k / n_arc), c[1] + R * math.sin(a0 + da * k / n_arc))
                         for k in range(n_arc + 1)])
    return segs


def _radius_at(segs, x, pick, r_lo=-1e9, r_hi=1e9):
    """x konumunda segmentlerin kestiği yarıçaplardan seçim (pick=max/min), [r_lo, r_hi] aralığında."""
    rs = []
    for pts in segs:
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if abs(x1 - x0) < 1e-9:
                continue
            if min(x0, x1) - 1e-9 <= x <= max(x0, x1) + 1e-9:
                y = y0 + (y1 - y0) * (x - x0) / (x1 - x0)
                if r_lo <= y <= r_hi:
                    rs.append(y)
    return pick(rs) if rs else None


def read(path) -> dict:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if d.get("format") != "mitcad":
        raise ValueError("MitCad dosyası değil")
    params, meta = {}, {}
    for p in d["parameters"]:
        v = p["value"]
        if p.get("unit") == "deg":
            v = math.degrees(v)
        params[p["name"]] = v
        meta[p["name"]] = {"expression": p["expression"], "unit": p.get("unit"), "comment": p.get("comment"),
                           "published": bool(p.get("published"))}
    published = {k: params[k] for k in params if meta[k]["published"]}
    suppressed = [f.get("name") for f in d["features"] if f.get("suppressed")]
    out = {"path": str(path), "params": params, "published": published, "meta": meta, "suppressed": suppressed,
           "raw": d}
    ft = _feature(d, name="FT")
    ann = _feature(d, name="ANN")
    out["ft_segments"] = _segments(ft) if ft else []
    out["ann_segments"] = _segments(ann) if ann else []
    body = _feature(d, name="FT_Body")
    sector = None
    if body:
        ext = body.get("extent", {})
        a = ext.get("angle")
        val = params.get(a) if isinstance(a, str) else (math.degrees(a) if isinstance(a, (int, float)) else None)
        if val is not None:
            sector = 2 * val if ext.get("type") == "symmetric" else val
    out["sector_deg"] = sector
    return out


def hole_rows(md: dict) -> list:
    """Yayınlanmış OL/IL sıraları. Bastırılmış (suppressed) desenler uyarı olarak işaretlenir."""
    pub = md["published"]
    rows = []
    for k in sorted(pub):
        m = re.match(r"^(OL|IL)(\d+)_x$", k)
        if not m:
            continue
        w, i = m.group(1), m.group(2)
        name = f"{w}{i}"
        if f"{name}_d" in pub and f"{name}_N" in pub:
            supp = f"{name} Pattern" in md["suppressed"]
            phase = 0.0
            sk = _feature(md["raw"], name=name)
            if sk and sk.get("plane") not in (None, "xy"):
                pl = _feature(md["raw"], uid=sk["plane"])
                a = (pl or {}).get("definition", {}).get("angle")
                if isinstance(a, str) and a in md["params"]:
                    phase = md["params"][a]
            rows.append({"ad": name, "duvar": "dis" if w == "OL" else "ic", "x_mm": pub[k], "d_mm": pub[f"{name}_d"],
                         "N": int(round(pub[f"{name}_N"])), "desen_bastirilmis": supp,
                         "N_modelde": 1 if supp else int(round(pub[f"{name}_N"])), "faz_deg": phase})
    rows.sort(key=lambda r: (r["x_mm"], r["duvar"]))
    return rows


def liner_profile(md: dict, n: int = 91) -> dict:
    """Alev tüpü ve kasa yarıçapları (mm) x boyunca: dış liner soğuk/sıcak yüz, iç liner soğuk/sıcak yüz,
    dış kasa, iç kasa (mil tüpü)."""
    pub = md["published"]
    L = pub.get("FT_l", 90.0)
    r_mid = 0.5 * (pub.get("FT_r_OL", 68) + pub.get("FT_r_IL", 28))
    ft, ann = md["ft_segments"], md["ann_segments"]
    xs = [L * i / (n - 1) for i in range(n)]
    prof = {"x": xs, "OL_soguk": [], "OL_sicak": [], "IL_soguk": [], "IL_sicak": [], "kasa_dis": [], "kasa_ic": []}
    for x in xs:
        xx = min(max(x, 0.5), L - 0.5)
        prof["OL_soguk"].append(_radius_at(ft, xx, max, r_mid))
        prof["OL_sicak"].append(_radius_at(ft, xx, min, r_mid))
        prof["IL_soguk"].append(_radius_at(ft, xx, min, 0.5, r_mid))
        prof["IL_sicak"].append(_radius_at(ft, xx, max, 0.5, r_mid))
        prof["kasa_dis"].append(_radius_at(ann, xx, max, r_mid))
        prof["kasa_ic"].append(_radius_at(ann, xx, min, 1.0, r_mid))
    return prof


def write(md: dict, updates: dict, dst, note: str | None = None) -> dict:
    """Parametre değerlerini güncelleyip yeni .mitcad dosyası yazar. updates: {ad: değer} (mm, deg, adet).
    Yalnız var olan parametreler değişir; dönen sözlük önce/sonra değerlerini içerir."""
    d = copy.deepcopy(md["raw"])
    changed = {}
    for p in d["parameters"]:
        if p["name"] in updates:
            v = float(updates[p["name"]])
            unit = p.get("unit") or ""
            old = p["expression"]
            if unit == "deg":
                p["expression"] = f"{v:g} deg"
                p["value"] = math.radians(v)
            elif unit == "mm":
                p["expression"] = f"{v:.4g} mm"
                p["value"] = v
            else:
                v = round(v)
                p["expression"] = f"{v:d}"
                p["value"] = float(v)
            changed[p["name"]] = {"once": old, "sonra": p["expression"]}
    missing = [k for k in updates if k not in changed]
    if missing:
        raise KeyError(f"MitCad dosyasında olmayan parametre(ler): {missing}")
    if note:
        d.setdefault("statistics", {})["note"] = note
    Path(dst).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return changed


def _uid_yeni(d):
    n = max(int(m.group(1)) for f in d["features"] for m in [re.match(r"^F(\d+)$", f.get("uid", ""))] if m)
    return f"F{n + 1}"


def move_rows(md: dict, moves: dict, dst, note: str | None = None, min_aralik_mm: float = 1.0) -> dict:
    """Delik sıralarını eksenel (x) ve/veya çevresel (θ) yönde kaydırıp yeni .mitcad yazar.

    moves: {"OL3": {"dx": 2.0} | {"x": 48.0}, ve/veya {"dtheta": 5.625} | {"theta": 0.0} | {"dtheta_adim": 0.5}}
      dx/x mm (kubbe ön yüzünden), dtheta/theta derece (motor ekseni etrafında, xy düzleminden),
      dtheta_adim = sıra adımı (360/N) cinsinden kaydırma (0.5: yarım adım, delikler eski deliklerin arasına).
    Eksenel: {sıra}_x parametresi. Çevresel: sıraya kendi yapı düzlemi (Plane_{sıra}, açı = yeni yayınlanmış
    parametre {sıra}_theta) verilir, sıra çizimi bu düzleme taşınır; çizimi döndürülmüş düzlemde bozabilecek izdüşüm
    bağları (çakışık) kaldırılır ve delik çizgisinin uçları yeni x'te liner cidarını keserek uzatılır.
    Denetimler: x liner üzerinde mi, delik çizgisi cidarı kesiyor mu, aynı duvardaki sıralarla delik kenarı aralığı.
    Orijinal dosyaya dokunmaz; var olan hedefin üzerine yazmaz."""
    dst = Path(dst)
    if dst.exists():
        raise FileExistsError(f"{dst} zaten var; yeni revizyon adı verin")
    d = copy.deepcopy(md["raw"])
    P = {p["name"]: p for p in d["parameters"]}
    satirlar = {r["ad"]: r for r in hole_rows(md)}
    prof = liner_profile(md)
    sonuc, uyari = {}, []

    def r_cidar(duvar, x):
        xs = prof["x"]
        if not (xs[0] <= x <= xs[-1]):
            return None
        i = min(range(len(xs)), key=lambda k: abs(xs[k] - x))
        a = prof["OL_soguk" if duvar == "dis" else "IL_soguk"][i]
        b = prof["OL_sicak" if duvar == "dis" else "IL_sicak"][i]
        return None if a is None or b is None else (min(a, b), max(a, b))

    yeni = {}
    for ad, m in moves.items():
        if ad not in satirlar:
            raise KeyError(f"delik sırası yok: {ad} (var olanlar: {sorted(satirlar)})")
        r = satirlar[ad]
        x0, f0, N = r["x_mm"], r["faz_deg"], r["N"]
        x1 = m["x"] if "x" in m else x0 + m.get("dx", 0.0)
        adim = 360.0 / N
        if "theta" in m:
            f1 = m["theta"]
        else:
            f1 = f0 + m.get("dtheta", 0.0) + m.get("dtheta_adim", 0.0) * adim
        yeni[ad] = (x1, f1)
        cid = r_cidar(r["duvar"], x1)
        if cid is None:
            uyari.append(f"{ad}: x = {x1:g} mm liner üzerinde değil (liner 0-{prof['x'][-1]:g} mm)")
        sk = _feature(d, name=ad)
        if abs(x1 - x0) > 1e-9:
            p = P[f"{ad}_x"]
            p["expression"], p["value"] = f"{x1:.4g} mm", float(x1)
        if abs(f1 - f0) > 1e-9:
            th = f"{ad}_theta"
            if th not in P:
                pl_uid = _uid_yeni(d)
                p = {"name": th, "expression": f"{f1:g} deg", "unit": "deg", "value": math.radians(f1),
                     "comment": f"{ad} hole row: angular position of the first hole about the engine axis",
                     "published": True, "owner": pl_uid}
                d["parameters"].append(p)
                P[th] = p
                pl = {"uid": pl_uid, "name": f"Plane_{ad}", "type": "construction_plane",
                      "definition": {"type": "angle", "line": {"direction": [1.0, 0.0, 0.0], "origin": [0.0, 0.0, 0.0]},
                                     "angle": th, "plane": "xy"}}
                d["features"].insert(d["features"].index(sk), pl)
                sk["plane"] = pl_uid
                izd = {e for pr in sk.get("projections", []) for e in pr.get("entities", [])}
                sk["constraints"] = [k for k in sk.get("constraints", []) if
                                     not (k.get("type") == "coincident" and k.get("entity") in izd)]
            else:
                P[th]["expression"], P[th]["value"] = f"{f1:g} deg", math.radians(f1)
        # delik çizgisi uçları: yeni x'te cidarı 1 mm payla kessin (bağsız uçlar)
        if sk and cid:
            bagli = {k.get("point") for k in sk.get("constraints", []) if k.get("type") == "coincident"}
            ent = {e["id"]: e for e in sk["entities"]}
            hat = next((e for e in sk["entities"] if e["type"] == "line" and not e.get("fixed")
                        and not e.get("construction")), None)
            if hat:
                a_, b_ = ent[hat["start"]], ent[hat["end"]]
                ust, alt = (a_, b_) if a_["at"][1] >= b_["at"][1] else (b_, a_)
                kes = (alt["id"] in bagli or alt["at"][1] <= cid[0] - 0.2) and \
                      (ust["id"] in bagli or ust["at"][1] >= cid[1] + 0.2)   # bağlı uç liner yüzüne bağlıdır
                if not kes:
                    for e, y in ((ust, cid[1] + 1.0), (alt, cid[0] - 1.0)):
                        if e["id"] not in bagli:
                            e["at"] = [x1, y]
                    kes = all(e["id"] not in bagli for e in (ust, alt))
                    if not kes:
                        uyari.append(f"{ad}: delik çizgisi yeni x'te cidarı tam kesmeyebilir (uç noktası bağlı); "
                                     "MitCad'de denetleyin")
        sonuc[ad] = {"x_mm": [x0, x1], "theta_deg": [f0, f1], "N": N, "adim_deg": adim, "d_mm": r["d_mm"],
                     "duvar": r["duvar"], "cidar_r_mm": cid}
    # aynı duvardaki sıralarla çakışma (delik kenarları arası en kısa uzaklık)
    for ad, (x1, f1) in yeni.items():
        r = satirlar[ad]
        for b, rb in satirlar.items():
            if b == ad or rb["duvar"] != r["duvar"]:
                continue
            xb, fb = yeni.get(b, (rb["x_mm"], rb["faz_deg"]))
            cid = r_cidar(r["duvar"], x1) or (60.0, 60.0)
            rad = 0.5 * (cid[0] + cid[1])
            en = 1e9
            for i in range(r["N"]):
                a1 = f1 + i * 360.0 / r["N"]
                for j in range(rb["N"]):
                    da = abs((a1 - fb - j * 360.0 / rb["N"] + 180) % 360 - 180)
                    s = math.hypot(x1 - xb, math.radians(da) * rad)
                    en = min(en, s)
            bosluk = en - 0.5 * (r["d_mm"] + rb["d_mm"])
            if bosluk < min_aralik_mm:
                uyari.append(f"{ad} ile {b}: delik kenarları arası {bosluk:.2f} mm (< {min_aralik_mm:g} mm)")
                sonuc[ad].setdefault("cakisma", {})[b] = round(bosluk, 3)
    if note:
        d.setdefault("statistics", {})["note"] = note
    dst.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"dosya": str(dst), "siralar": sonuc, "uyarilar": uyari}
