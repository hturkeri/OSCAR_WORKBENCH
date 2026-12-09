"""Parsers and Turkish texts for the backend log lines of the volume size field, the volume transition, face planarity
and the surface size options (no Qt: unit-testable).  bl_log.BLLog calls these for every line.

Consumed lines (formats checked on real logs of the current backend, docs/hacim_buyume.md section 12,
docs/duzlem_yuzler.md section 4, docs/yuzey_iyilestirme.md section 11):
  [SURF] <tur> ...                      egrilik, yakinlik, yakinlik h_min_engeli, dar_yuz, yuz_ici_buyume, alan,
                                        iyilestirme (+ ucgen_kalite), ozellik_kenari, periyodik
  [VOLRATIO] ozet ... tau=<t>|kapali tau_ustu_yuz= ...
  [VOLRATIO] olcu=R_yuz|SC_hucre kapsam=... n= p50= p90= p95= p99= p99.9= max= ort= tau_ustu= ust_*=
  [VOLRATIO] iyilestirme ...            (three lines, only with maxVolumeRatio)
  [IFACE] bl_core_arayuz_yuzu=<n> d_n p50=.. | d_n/t_N p10=.. | d_t p50=.. | d_t/h_kap p10=..
  [PLANAR] yuz= tolerans= ustu_once= tasima_sonrasi_ustu= ustu_sonra= ...
A log from an older backend simply has none of them: every view function then returns an empty result."""
import re

from .bl_log import parse_kv  # noqa: F401  (re-exported for callers)

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def fmt(v, sig=4):
    """Short number text: ints as is, floats with ``sig`` significant digits, None -> '–'."""
    if v is None:
        return "–"
    if isinstance(v, bool):
        return "evet" if v else "hayır"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != v:
            return "–"
        if abs(v) >= 1e6 or (v != 0 and abs(v) < 1e-3):
            return f"{v:.{max(sig - 1, 1)}e}"
        return f"{v:.{sig}g}"
    return str(v)


def _f(text, key):
    """First number after ``key=`` or None."""
    m = re.search(re.escape(key) + r"=(" + _NUM + ")", text)
    if not m:
        return None
    s = m.group(1)
    return int(s) if re.fullmatch(r"[-+]?\d+", s) else float(s)


def _pair(text, key):
    """('a -> b') pair of numbers following ``key`` (with or without '='), or None."""
    m = re.search(re.escape(key) + r"[= ](" + _NUM + r")\s*->\s*(" + _NUM + ")", text)
    if not m:
        return None
    return tuple(int(x) if re.fullmatch(r"[-+]?\d+", x) else float(x) for x in m.groups())


# ----------------------------------------------------------------------------------------------------- [SURF]
def parse_surf_line(line):
    """dict {'tip': kind, ..., 'raw': text} for a '[SURF] ...' line, None for other lines. Missing fields are absent
    (never an exception): a newer backend may add fields."""
    s = line.strip()
    if not s.startswith("[SURF]"):
        return None
    body = s[len("[SURF]"):].strip()
    kind = body.split(None, 1)[0] if body else ""
    rest = body[len(kind):].strip()
    d = {"tip": kind, "raw": s}
    d.update({k: v for k, v in parse_kv(rest).items() if k not in d})
    if kind == "yakinlik" and rest.startswith("h_min_engeli"):
        d["tip"] = "yakinlik_h_min"
    elif kind == "iyilestirme" and rest.startswith("ucgen_kalite"):
        d["tip"] = "iyilestirme_kalite"
        d["q_min"] = _pair(rest, "min")
        d["q_p5"] = _pair(rest, "p5")
    elif kind == "ozellik_kenari" and re.match(r"^(yalniz_|\()", rest):
        d["tip"] = "ozellik_kenari_liste"
    elif kind == "egrilik":
        m = re.search(r"dugum=(\d+)\s*/\s*(\d+)", rest)
        if m:
            d["dugum"], d["dugum_toplam"] = int(m.group(1)), int(m.group(2))
    elif kind == "iyilestirme":
        m = re.search(r"tasinan=(\d+)", rest)
        if m:
            d["tasinan"] = int(m.group(1))
    return d


def surf_lines_tr(surf):
    """Readable Turkish lines (list of (text, warn)) for the parsed [SURF] dicts of a run; the feature-edge decision
    ([SURF] ozellik_kenari, made in the volume run) is left to ``feature_edge_text``."""
    out = []
    for d in surf:
        t = d.get("tip")
        g = d.get
        if t == "egrilik":
            tot = f" / {g('dugum_toplam')}" if g("dugum_toplam") is not None else ""
            out.append((f"Eğrilik: {fmt(g('dugum'))}{tot} yüzey düğümünde CAD eğriliği boyut isteği koyuyor "
                        f"(normal açısı {fmt(g('aci'))}°, istenen h {g('h_istek', '–')}); minSize altında kalıp "
                        f"minSize'a yükseltilen istek: {fmt(g('minSize_altinda'))}", False))
        elif t == "yakinlik":
            txt = (f"Yakınlık (gapCells {fmt(g('N'))}, açı {fmt(g('aci'))}°): {fmt(g('kaynak_ucgen'))} kaynak "
                   f"üçgenden karşı duvar bulunan {fmt(g('karsi_duvar'))} (eğik {fmt(g('egik'))}, açık sınır "
                   f"{fmt(g('acik_sinir'))}), isabet yok {fmt(g('isabet_yok'))}; boyut isteği verilen düğüm "
                   f"{fmt(g('istek_dugum'))}")
            if isinstance(g("D_min"), (int, float)) and g("D_min"):
                txt += f"; en dar aralık D_min {fmt(g('D_min'))} (geometri birimi)"
            out.append((txt, isinstance(g("gecersiz"), (int, float)) and g("gecersiz") > 0))
        elif t == "yakinlik_h_min":
            n = g("dugum")
            out.append((f"Yakınlık: minSize nedeniyle istenen boyuta inemeyen düğüm {fmt(n)}",
                        isinstance(n, (int, float)) and n > 0))
        elif t == "dar_yuz":
            n = g("h_min_engeli_dugum")
            out.append((f"Dar yüz (narrowFaceCells {fmt(g('N'))}): yüzü kateden üçgen {fmt(g('yuzu_kateden_ucgen'))}, "
                        f"boyut isteği verilen düğüm {fmt(g('istek_dugum'))}"
                        + (f", en dar genişlik {fmt(g('genislik_min'))} (geometri birimi)" if g("genislik_min") else "")
                        + f"; minSize nedeniyle inemeyen düğüm {fmt(n)}",
                        isinstance(n, (int, float)) and n > 0))
        elif t == "yuz_ici_buyume":
            out.append((f"Yüz içi büyüme (g = {fmt(g('g'))}): azaltılan düğüm {fmt(g('azaltilan_dugum'))}; en büyük "
                        f"eğim {fmt(g('once'))} (önce) → {fmt(g('sonra'))} (sonra)", False))
        elif t == "alan":
            out.append((f"Yüzey boyut alanı: {fmt(g('dugum'))} düğüm, {fmt(g('ucgen'))} üçgen, eğri parçası "
                        f"{fmt(g('egri_parcasi'))}; h {g('h', '–')}; minSize altındaki istek "
                        f"{fmt(g('minSize_altindaki_istek'))}", False))
        elif t == "iyilestirme":
            out.append((f"Yüzey iyileştirme (BL öncesi): {fmt(g('tur'))} tur, aday {fmt(g('aday'))}, taşınan "
                        f"{fmt(g('tasinan'))}, değişen düğüm {fmt(g('dugum_degisen'))}; geri alınan: izdüşüm "
                        f"{fmt(g('izdusum'))}, sapma {fmt(g('sapma'))}, kazanç yok {fmt(g('kazanc_yok'))}", False))
        elif t == "iyilestirme_kalite":
            qa, qb = d.get("q_min"), d.get("q_p5")
            if qa and qb:
                out.append((f"Üçgen kalitesi q: en küçük {fmt(qa[0])} → {fmt(qa[1])}, P5 {fmt(qb[0])} → {fmt(qb[1])}"
                            f"; en büyük taşınma {fmt(g('en_buyuk_tasinma'))}", False))
        elif t == "periyodik":
            out.append((f"Periyodik düğüm çifti: {fmt(g('dugum_cifti'))}", False))
    return out


def feature_edge_text(surf):
    """One line for the 'featureEdges wall' decision ([SURF] ozellik_kenari kaynak=duvar ...) or ""."""
    for d in surf:
        if d.get("tip") == "ozellik_kenari" and "kaynak" in d:
            diff_a, diff_b = d.get("yalniz_kapakta"), d.get("yalniz_duvarda")
            cad = ""
            if d.get("cad_siniri") is not None:  # v33.2 'cadFeatures on' (only when the CAD face rule did something)
                cad = (f"; CAD yüz sınırı: {fmt(d.get('cad_siniri'))} kenar özellik oldu, iğne koruması "
                       f"{fmt(d.get('igne_korumasi'))} kenar")
            return (f"Özellik kenarı kararı ({'duvar yüzeyi' if d.get('kaynak') == 'duvar' else d.get('kaynak')}): "
                    f"{fmt(d.get('kenar'))} kenardan {fmt(d.get('ozellik'))} özellik; kapakta ve duvarda farklı karar: "
                    f"yalnız kapakta {fmt(diff_a)}, yalnız duvarda {fmt(diff_b)}{cad}")
    return ""


# -------------------------------------------------------------------------------------------- [VOLRATIO] / [IFACE]
R_SCOPES = (("tum", "tümü"), ("core-core", "core–core"), ("BL-core", "BL–core"), ("BL-BL", "BL–BL"))
SC_SCOPES = (("tum", "tümü"), ("core", "core"), ("BL", "BL"))
SCOPE_TIPS = {  # Turkish explanation of every row label
    "tum": "Bütün ortak yüzler / bütün hücreler.",
    "core-core": "İki çekirdek (tet-dual) hücresi arasındaki yüzler.",
    "BL-core": "BL üst katman hücresi ile çekirdek hücresi arasındaki arayüz yüzleri.",
    "BL-BL": "İki BL prizma hücresi arasındaki yüzler.",
    "core": "Çekirdek hücreleri (komşuları BL hücresi olabilir).",
    "BL": "BL prizma hücreleri.",
}
STAT_COLUMNS = (("n", "Sayı"), ("p50", "Medyan"), ("p90", "P90"), ("p99", "P99"), ("max", "Maks"))


class VolRatio:
    """Volume-transition measurements of one run (all dicts empty for a backend without the lines)."""

    def __init__(self):
        self.ozet = {}
        self.r = {}  # scope -> stats dict   (olcu=R_yuz: one value per shared face)
        self.sc = {}  # scope -> stats dict  (olcu=SC_hucre: one value per cell)
        self.iface = {}
        self.improve = {}  # merged fields of the three 'iyilestirme' lines (only with maxVolumeRatio)
        self.worst = []

    @property
    def present(self):
        return bool(self.ozet or self.r or self.sc or self.iface)

    @property
    def tau(self):
        """The limit used in the run (float) or None when it was report-only."""
        t = self.ozet.get("tau")
        return float(t) if isinstance(t, (int, float)) else None


def parse_volratio_line(line, vr):
    """Feed one '[VOLRATIO] ...' / '[IFACE] ...' line into ``vr``; True when the line was consumed."""
    s = line.strip()
    if s.startswith("[IFACE]"):
        d = parse_iface_line(s)
        if d:
            vr.iface = d
        return True
    if not s.startswith("[VOLRATIO]"):
        return False
    body = s[len("[VOLRATIO]"):].strip()
    if body.startswith("ozet "):
        vr.ozet = parse_kv(body[5:])
    elif body.startswith("olcu="):
        d = parse_kv(body)
        kind, scope = d.get("olcu"), str(d.get("kapsam", ""))
        if kind == "R_yuz":
            vr.r[scope] = d
        elif kind == "SC_hucre":
            vr.sc[scope] = d
    elif body.startswith("iyilestirme"):
        vr.improve.update(_parse_improve(body))
    elif body.startswith("en_kotu"):
        vr.worst.append(parse_kv(body[7:]))
    return True


def _parse_improve(body):
    d = {}
    m = re.search(r"core-core\s+tau_ustu_yuz\s+(" + _NUM + r")\s*->\s*(" + _NUM + ")", body)
    if m:
        d["core_tau_ustu_yuz"] = (int(float(m.group(1))), int(float(m.group(2))))
    for key in ("SC_max", "asim_toplami"):
        p = _pair(body, key)
        if p:
            d[key] = p
    m = re.search(r"tum yuzlerde tau_ustu\s+(" + _NUM + r")\s*->\s*(" + _NUM + ")", body)
    if m:
        d["tum_tau_ustu_yuz"] = (int(float(m.group(1))), int(float(m.group(2))))
    for key in ("tau", "aday_once", "aday_sonra", "tur_kabul", "tur_geri_alinan", "tasinan_nokta", "kalan_aday",
                "islenen_hucre"):
        v = _f(body, key)
        if v is not None:
            d[key] = v
    for key in ("sinir_alti_hucre", "non-ortho max", "skewness max", "orthogonal quality min"):
        p = _pair(body, key)
        if p:
            d[key] = p
    m = re.search(r"SC\(core komsu\) once p50=(" + _NUM + r") p90=(" + _NUM + r") max=(" + _NUM + r") -> sonra p50=(" +
                  _NUM + r") p90=(" + _NUM + r") max=(" + _NUM + ")", body)
    if m:
        v = [float(x) for x in m.groups()]
        d["SC_core_once"], d["SC_core_sonra"] = tuple(v[:3]), tuple(v[3:])
    return d


def parse_iface_line(line):
    """'[IFACE] bl_core_arayuz_yuzu=N d_n p50=.. | d_n/t_N p10=.. p50=.. ... | d_t p50=.. | d_t/h_kap ...' ->
    {'yuz': N, 'd_n': {...}, 'd_n/t_N': {...}, 'd_t': {...}, 'd_t/h_kap': {...}}; ring lines ('halka=') -> None."""
    s = line.strip()
    if not s.startswith("[IFACE]"):
        return None
    body = s[len("[IFACE]"):].strip()
    if not body.startswith("bl_core_arayuz_yuzu="):
        return None
    out = {}
    for i, seg in enumerate(body.split("|")):
        seg = seg.strip()
        if i == 0:
            m = re.match(r"bl_core_arayuz_yuzu=(\d+)\s+(\S+)\s*(.*)$", seg)
            if not m:
                out["yuz"] = int(re.match(r"bl_core_arayuz_yuzu=(\d+)", seg).group(1))
                continue
            out["yuz"] = int(m.group(1))
            out[m.group(2)] = parse_kv(m.group(3))
        else:
            parts = seg.split(None, 1)
            if parts:
                out[parts[0]] = parse_kv(parts[1] if len(parts) > 1 else "")
    return out


def volratio_view(vr):
    """Everything the 'Hacim geçişi' summary shows, as plain data:
      tau          limit (float) or None
      r_header / sc_header   column headers (with the 'τ üstü' column only when a limit was used)
      r_rows / sc_rows       [(label, [cells], tau_count)]  tau_count: int count above the limit or None
      r_keys / sc_keys       scope keys of the rows (same order)
      iface        [(label, text, tooltip)]
      improve      [str] lines about the local improvement (only with a limit)
    The numbers are NOT classified good / bad: only ``tau_count`` (above the user's limit) can be flagged."""
    out = {"tau": vr.tau, "r_rows": [], "sc_rows": [], "iface": [], "improve": [], "present": vr.present,
           "r_keys": [k for k, _l in R_SCOPES if k in vr.r], "sc_keys": [k for k, _l in SC_SCOPES if k in vr.sc]}
    cols = [h for _k, h in STAT_COLUMNS]
    if vr.tau is not None:
        cols = cols + ["τ üstü"]
    out["r_header"], out["sc_header"] = ["Kapsam"] + cols, ["Kapsam"] + cols

    def rows(src, scopes):
        res = []
        for key, label in scopes:
            d = src.get(key)
            if not d:
                continue
            cells = [fmt(d.get(k)) for k, _h in STAT_COLUMNS]
            tc = None
            if vr.tau is not None:
                tc = d.get("tau_ustu")
                cells.append(fmt(tc))
            res.append((label, cells, tc if isinstance(tc, (int, float)) else None))
        return res
    out["r_rows"] = rows(vr.r, R_SCOPES)
    out["sc_rows"] = rows(vr.sc, SC_SCOPES)
    f = vr.iface
    if f:
        n = f.get("yuz")
        for key, label, tip in (
                ("d_n/t_N", "d_n / t_N",
                 "Çekirdek hücre merkezinin BL üst katman hücre merkezine kapak normali yönündeki uzaklığı d_n, "
                 "üst katman hücresinin gerçek ortalama kalınlığı t_N'ye bölünmüş (BL-çekirdek arayüz yüzü başına)."),
                ("d_t/h_kap", "d_t / h_kap",
                 "İki hücre merkezinin kapak yüzü yönündeki (teğet) kayması d_t, poly kapak yüzünün eşdeğer çapı "
                 "h_kap = 2·√(A/π)'ye bölünmüş (BL-çekirdek arayüz yüzü başına)."),
        ):
            st = f.get(key)
            if st:
                txt = " · ".join(f"{name} {fmt(st.get(k))}" for k, name in
                                 (("p10", "P10"), ("p50", "medyan"), ("p90", "P90"), ("p99", "P99"), ("max", "maks"))
                                 if k in st)
                out["iface"].append((label, txt, tip + (f" Arayüz yüzü sayısı: {n}." if n is not None else "")))
    im = vr.improve
    if im:
        lines = []
        if "core_tau_ustu_yuz" in im:
            a, b = im["core_tau_ustu_yuz"]
            lines.append(f"Yerel iyileştirme (τ = {fmt(im.get('tau'))}): çekirdek-çekirdek τ üstü yüz {a} → {b}")
        if "tum_tau_ustu_yuz" in im:
            a, b = im["tum_tau_ustu_yuz"]
            lines.append(f"tüm yüzlerde τ üstü {a} → {b} (BL-BL ve BL-çekirdek yalnız raporlanır, işlenmez)")
        if "SC_max" in im:
            a, b = im["SC_max"]
            lines.append(f"SC en büyük {fmt(a)} → {fmt(b)}")
        if "kalan_aday" in im:
            lines.append(f"kalan aday hücre {fmt(im['kalan_aday'])}")
        if "orthogonal quality min" in im:
            a, b = im["orthogonal quality min"]
            lines.append(f"orthogonal quality en küçük {fmt(a)} → {fmt(b)}")
        out["improve"] = lines
    return out


# ------------------------------------------------------------------------------------------------------ [PLANAR]
def planar_view(p):
    """Structured view of one [PLANAR] dict: counts before / after the point motion / final, cut and added faces,
    worst value, why faces were left. ``warn`` is True when faces remain above the tolerance."""
    if not p:
        return {}
    g = p.get
    left = g("ustu_sonra")
    reasons = []
    q, a, over = g("kesilmeyen_kalite"), g("kesilemeyen_alan"), g("kalite_siniri_asan")
    if isinstance(q, (int, float)) and q:
        reasons.append(("Kalite sınırı", q, "Kesim bir hücrenin kalite sınırını aşırtacağı veya hücreyi "
                                            "geçersiz kılacağı için yapılmadı."))
    if isinstance(a, (int, float)) and a:
        reasons.append(("Alan / köşegen", a, "Pozitif alanlı iki parça veren bir köşegen yoktu veya parça alan payı "
                                              "sınırı (planarMinPieceArea) engelledi."))
    return {"tolerans": g("tolerans"), "once": g("ustu_once"), "tasima_sonrasi": g("tasima_sonrasi_ustu"),
            "sonra": left, "bolunen": g("bolunen_yuz"), "eklenen": g("eklenen_yuz"),
            "tasinan_nokta": g("tasinan_nokta"), "en_kotu_once": g("en_kotu_once"), "en_kotu": g("en_kotu"),
            "flatness_once": g("min_flatness_once"), "flatness": g("min_flatness"), "nedenler": reasons,
            "kalite_asan": over if isinstance(over, (int, float)) and over else 0,
            "warn": isinstance(left, (int, float)) and left != 0}
