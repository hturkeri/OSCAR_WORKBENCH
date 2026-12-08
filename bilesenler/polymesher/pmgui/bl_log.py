"""Parser of the backend log lines about the pipeline stages, the boundary layers and the separate tet / poly quality
lines (no Qt: unit-testable, fed incrementally while a job runs).

Consumed lines (format of polyMesher.cpp / pm_blhost.hpp, see docs/bl_once_mimari.md):
  [STAGE] <NAME> begin | end <s>s <k=v ...> | skip <reason> | fail <reason>
  [BL] patch=<name> n_istenen= ... sikistirilan= sonlandirilan=          (request / BL-stage summary per patch)
  [BL] final patch=<name> n_istenen= yuz= tam= gecis= katmansiz= d1= ... r21= ... T= ... pozitif_olmayan_izdusum=
  [TETQ] metric=... yon=high min= max= esik= esik_alti=
  [POLYQ] metric=orthogonal_quality yon=high min= esik= esik_alti=
  [PLANAR] yuz= tolerans= olcut= ustu_once= tasinan_nokta= tasima_sonrasi_ustu= bolunen_yuz= eklenen_yuz= ustu_sonra= en_kotu= ...
  [BLRECORD] <path>, [RECORD] <path>
  [AUTO-BL] ... (v31: automatic BL repairs; 'ozet k=v ...' summary; '... built again' starts a new pass;
                v33: '... pass 1 is restored ...' brings the summaries of the first pass back)
  [AUTO-SURF] ... (v32: CAD micro features collapsed after a failed pass; 'ozet k=v ...' summary; '... built again'
                  starts a new pass)
  NOTE: ..., WARNING: ..., [1]..[7] headers, RESULT: ...
Unknown lines are ignored; a log without [STAGE] lines (older backend) leaves ``has_stages`` False."""
import re

# pipeline order of the BL-first method and the Turkish names shown in the GUI
STAGES = (
    ("SURFACE", "Yüzey"),
    ("REGIONS", "Bölgeler"),
    ("BL", "Sınır tabakası"),
    ("TET", "Çekirdek tet"),
    ("TETREFINE", "Tet iyileştirme"),
    ("POLY", "Poly dönüşüm"),
    ("BLJOIN", "BL birleşimi"),
    ("POLYQUALITY", "Poly kalite"),
    ("PLANAR", "Yüz düzleştirme"),
    ("AUTOREPAIR", "Otomatik onarım"),
    ("CHECK", "Denetim"),
    ("WRITE", "Yazma"),
)
STAGE_NAMES = tuple(n for n, _ in STAGES)
STAGE_TR = dict(STAGES)
STAGE_HELP = {
    "SURFACE": "CAD okunur, boyut alanı kurulur ve üçgensel yüzey ağı üretilir.",
    "REGIONS": "Yüzey ağı denetlenir (kapalılık, manifold, yönlendirme); katman uygulanacak duvar yamaları seçilir.",
    "BL": "Duvar yamalarında prizma sütunları (sınır tabakası) üretilir; BL kaydı yazılır.",
    "TET": "Katmanların bıraktığı çekirdek hacim tetrahedronlarla örülür.",
    "TETREFINE": "Çekirdek tetleri doğrulanır (sınır uyumu, hacim, sliver) ve tet kalitesi ölçülür.",
    "POLY": "Çekirdek tetlerinden dual çokyüzlü (poly) hücreler kurulur.",
    "BLJOIN": "Prizma katmanları çekirdek poly ağıyla nokta nokta birleştirilir.",
    "POLYQUALITY": "Birleşik ağın kalitesi iyileştirilir (nokta taşıma, orthogonal quality cilası).",
    "PLANAR": "Yüz eğriliği (W = d / D_h) ölçülür; iç noktalar kalite denetimi altında taşınır, toleransın üstünde kalan "
              "yüzler mevcut köşeleri arasındaki köşegenlerle parçalara bölünür.",
    "AUTOREPAIR": "Ağ kalite sınırlarını tutturamazsa otomatik onarım: ters dönen katmanlar geri kaldırılır, kötü yüzlerin "
                  "çevresi yerel olarak onarılır; gerekirse ağ (kısa CAD kenarları temizlenerek ya da BL inceltilerek) "
                  "yeniden kurulur ve aşamalar baştan dolar.",
    "CHECK": "Topoloji, hacim, kalite, etiket ve katman denetimleri; katmanlar nihai ağda yeniden ölçülür.",
    "WRITE": "OpenFOAM / Fluent dosyaları ve kayıtlar yazılır.",
}
# stage states shown in the GUI
WAITING, RUNNING, DONE, SKIPPED, FAILED, CANCELLED = "bekliyor", "calisiyor", "bitti", "atlandi", "hata", "iptal"
SKIP_TR = {"katman-istenmedi": "katman istenmedi", "katman-icin-duvar-secilmedi": "duvar seçilmedi",
           "katman-yok": "katman yok", "legacy": "eski yöntem", "kapali": "kapalı"}
STATE_TR = {WAITING: "bekliyor", RUNNING: "çalışıyor", DONE: "bitti", SKIPPED: "atlandı", FAILED: "hata",
            CANCELLED: "iptal"}

_STAGE_RE = re.compile(r"^\[STAGE\]\s+(\S+)\s+(begin|end|skip|fail)\b\s*(.*)$")
_KV_RE = re.compile(r"(\S+?)=(\S*)")
_NUM_RE = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")


def _num(v):
    if _NUM_RE.match(v):
        f = float(v)
        return int(f) if re.match(r"^[-+]?\d+$", v) else f
    return v


def parse_kv(text):
    """'a=1 b=0.5 c=x' -> {'a': 1, 'b': 0.5, 'c': 'x'} (ints stay ints)."""
    return {k: _num(v) for k, v in _KV_RE.findall(text or "")}


class Stage:
    __slots__ = ("name", "state", "seconds", "info", "reason")

    def __init__(self, name):
        self.name, self.state, self.seconds, self.info, self.reason = name, WAITING, None, {}, ""

    @property
    def title(self):
        return STAGE_TR.get(self.name, self.name)

    def state_text(self):
        """Turkish state text with the duration / reason: 'bitti 1.2 s', 'atlandı (katman-yok)'."""
        t = STATE_TR[self.state]
        if self.state == DONE and self.seconds is not None:
            reuse = {"evet": " (yeniden kullanıldı)", "hayir": " (yeniden üretildi)"}.get(
                str(self.info.get("yeniden_kullanim", ""))) if self.name == "SURFACE" else None
            return f"{t} {format_seconds(self.seconds)}" + (reuse or "")
        if self.state == SKIPPED and self.reason:
            return f"{t} ({SKIP_TR.get(self.reason, self.reason)})"
        if self.state == FAILED:
            return t  # the (possibly long) reason is in the tooltip / summary
        return t

    def as_dict(self):
        return {"name": self.name, "state": self.state, "seconds": self.seconds, "info": dict(self.info),
                "reason": self.reason}


def format_seconds(s):
    if s is None:
        return ""
    if s < 10:
        return f"{s:.2f} s" if s < 1 else f"{s:.1f} s"
    if s < 60:
        return f"{s:.0f} s"
    return f"{int(s // 60)}:{int(s % 60):02d} dk"


class BLLog:
    """Incremental parser. feed(text) accepts arbitrary chunks (partial lines are kept until their newline);
    finish() flushes the last line and closes stages left running."""

    def __init__(self):
        self.stages = {n: Stage(n) for n in STAGE_NAMES}
        self.stage_order = []  # names in the order they first appeared in the log
        self.has_stages = False
        self.bl_request = []  # [BL] patch=... dicts (BL stage summary)
        self.bl_final = []  # [BL] final patch=... dicts
        self.bl_decision = ""
        self.tetq = []
        self.polyq = []
        self.planar = []  # [PLANAR] dicts (face planarity stage)
        self.surf = []  # [SURF] dicts (surface size options; pmgui.run_log.parse_surf_line)
        self.surface_reuse = None  # [SURFACE] yeniden_kullanim=... (saved surface mesh: surfaceLoad), see parse_surface_reuse
        from . import run_log  # local import: run_log itself uses parse_kv of this module
        self.volratio = run_log.VolRatio()  # [VOLRATIO] / [IFACE] measurements
        self.bl_record = ""
        self.run_record = ""
        self.notes = []
        self.warnings = []
        self.headers = []  # numbers of the [1]..[7] headers seen
        self.result = ""
        self.errors = []
        self.auto_bl = {}  # [AUTO-BL] ozet k=v (what the automatic BL repairs did; empty: nothing was needed)
        self.auto_surf = {}  # [AUTO-SURF] ozet k=v (CAD micro features collapsed after a failed pass; empty: not needed)
        self._auto_bl_pass1 = None  # summaries of the first pass while the automatic junction-thinning pass runs (v33)
        self.tag_lines = []  # the recognised machine-readable lines (stored with a project to show the result again)
        self._buf = ""

    # -- feeding
    def feed(self, text):
        self._buf += text
        *lines, self._buf = self._buf.split("\n")
        for line in lines:
            self.line(line.rstrip("\r"))
        return self

    def finish(self, cancelled=False, ok=None):
        """End of the job. A stage still running becomes 'iptal' (cancelled) or 'hata' (the process ended without
        an end / fail line, e.g. killed or crashed). ok=False marks a running stage as failed too."""
        if self._buf:
            self.line(self._buf.rstrip("\r"))
            self._buf = ""
        for st in self.stages.values():
            if st.state == RUNNING:
                st.state = CANCELLED if cancelled else FAILED
                if not cancelled and not st.reason:
                    st.reason = "süreç sonlandı"
        return self

    def line(self, line):
        s = line.strip()
        if not s:
            return
        if s.startswith(TAG_PREFIXES + ("NOTE:", "WARNING:", "RESULT:")):
            self.tag_lines.append(s)
        m = _STAGE_RE.match(s)
        if m:
            return self._stage(m.group(1), m.group(2), m.group(3).strip())
        if s.startswith(("[JT] pass ", "[AUTO-BL] ", "[AUTO-SURF] ")) and "built again" in s:
            # layerJunctionThinning (on / automatic pass): the backend starts the next pass; the summaries of the
            # finished pass are dropped (v33: those of the first pass are kept aside: the automatic pass may restore it)
            if s.startswith("[AUTO-BL] "):
                self._auto_bl_pass1 = (list(self.bl_request), list(self.tetq), list(self.polyq), list(self.planar), list(self.bl_final))
            self.bl_request.clear(), self.tetq.clear(), self.polyq.clear(), self.planar.clear(), self.bl_final.clear()
            return
        if s.startswith("[AUTO-BL] ") and "pass 1 is restored" in s and self._auto_bl_pass1 is not None:
            # v33: the junction-thinning pass was not better and the first pass (kept by the backend, not built again)
            # goes on to CHECK: its summaries are shown again
            self.bl_request, self.tetq, self.polyq, self.planar, self.bl_final = (list(x) for x in self._auto_bl_pass1)
            self._auto_bl_pass1 = None
            return
        if s.startswith("[AUTO-SURF] ozet "):
            self.auto_surf = parse_kv(s[len("[AUTO-SURF] ozet "):].split(" reddedildi:")[0])
            return
        if s.startswith("[AUTO-BL] ozet "):
            self.auto_bl = parse_kv(s[len("[AUTO-BL] ozet "):])
            return
        if s.startswith("[BL] final "):
            d = parse_kv(s[len("[BL] final "):])
            if "patch" in d:
                d["patch"] = str(d["patch"])
                self.bl_final.append(d)
            return
        if s.startswith("[BL] patch="):
            d = parse_kv(s[len("[BL] "):])
            d["patch"] = str(d["patch"])
            self.bl_request.append(d)
            return
        if s.startswith("[BL] decision:"):
            self.bl_decision = s[len("[BL] decision:"):].strip()
            return
        if s.startswith("[TETQ]"):
            self.tetq.append(parse_kv(s[6:]))
            return
        if s.startswith("[POLYQ]"):
            self.polyq.append(parse_kv(s[7:]))
            return
        if s.startswith("[PLANAR]"):
            self.planar.append(parse_kv(s[8:]))
            return
        if s.startswith("[SURFACE] yeniden_kullanim="):
            self.surface_reuse = parse_surface_reuse(s)
            return
        if s.startswith("[SURF]"):
            from . import run_log
            d = run_log.parse_surf_line(s)
            if d is not None:
                self.surf.append(d)
            return
        if s.startswith(("[VOLRATIO]", "[IFACE]")):
            from . import run_log
            run_log.parse_volratio_line(s, self.volratio)
            return
        if s.startswith("[BLRECORD]"):
            self.bl_record = s[len("[BLRECORD]"):].strip()
            return
        if s.startswith("[RECORD]"):
            self.run_record = s[len("[RECORD]"):].strip()
            return
        if s.startswith("NOTE:"):
            self.notes.append(s[5:].strip())
            return
        if s.startswith("WARNING:"):
            self.warnings.append(s[8:].strip())
            return
        if s.startswith("RESULT:"):
            self.result = s[7:].strip()
            return
        if s.startswith("error:"):
            self.errors.append(s[6:].strip())
            return
        m = re.match(r"^\[(\d)\]", s)
        if m:
            self.headers.append(int(m.group(1)))

    def _stage(self, name, verb, rest):
        self.has_stages = True
        st = self.stages.get(name)
        if st is None:  # a stage this GUI does not know: keep it (shown after the known ones)
            st = self.stages[name] = Stage(name)
        if name not in self.stage_order:
            self.stage_order.append(name)
        if verb == "begin":
            st.state, st.seconds, st.reason = RUNNING, None, ""
        elif verb == "end":
            parts = rest.split(None, 1)
            sec = parts[0] if parts else ""
            try:
                st.seconds = float(sec[:-1]) if sec.endswith("s") else float(sec)
            except ValueError:
                st.seconds = None
            st.info = parse_kv(parts[1] if len(parts) > 1 else "")
            st.state = DONE
        elif verb == "skip":
            st.state, st.reason = SKIPPED, rest
        elif verb == "fail":
            st.state, st.reason = FAILED, rest

    # -- views
    def ordered_stages(self):
        """Known stages in pipeline order, then any unknown stage in log order."""
        out = [self.stages[n] for n in STAGE_NAMES]
        out += [self.stages[n] for n in self.stage_order if n not in STAGE_NAMES]
        return out

    def running_stage(self):
        return next((s for s in self.stages.values() if s.state == RUNNING), None)

    def failed_stage(self):
        return next((s for s in self.ordered_stages() if s.state == FAILED), None)

    def legacy_order(self):
        """True when the BL stage ran after POLY (layerMethod legacy)."""
        o = self.stage_order
        return "BL" in o and "POLY" in o and o.index("BL") > o.index("POLY")

    def records(self):
        return [(k, p) for k, p in (("bl", self.bl_record), ("run", self.run_record)) if p]


# ----------------------------------------------------------------------------------------------- summary rows
BL_COLUMNS = (  # (key, short header, tooltip)
    ("patch", "Yama", "Katman uygulanan duvar yaması"),
    ("yuz", "Yüz", "Yamadaki duvar yüzü sayısı (nihai ağ)"),
    ("tam", "Tam", "İstenen katman sayısının tamamına sahip duvar yüzleri"),
    ("gecis", "Geçiş", "Geçiş hücresi olan yüzler: katmanı eksik veya kenarı çökmüş (BL yok demek değildir)"),
    ("katmansiz", "Katmansız", "Hiç katman hücresi olmayan duvar yüzleri"),
    ("d1", "d1", "İlk katman kalınlığı (geometri birimi; yüz medyanlarının medyanı)"),
    ("T", "T", "Toplam katman kalınlığı (geometri birimi)"),
    ("r", "Büyüme", "Ardışık katman kalınlıkları oranı (r21, r32, ...; eşitse tek değer)"),
    ("pozitif_olmayan_izdusum", "İzdüşüm ≤ 0",
     "Duvar yüzü normaline izdüşümü pozitif olmayan katman adımı sayısı (0 olmalı)"),
    ("sira_ihlali", "Sıra ihlali", "Katman sırası bozulan adım sayısı (0 olmalı)"),
)
WARN_KEYS = ("pozitif_olmayan_izdusum", "sira_ihlali")


def write_failure(log):
    """The reason of a failed WRITE stage ("[STAGE] WRITE fail <reason>"), None when the files were written (or the
    run failed elsewhere).  A write failure is not an invalid mesh: the mesh passed CHECK, only the files could not be
    written (disk full, file locked, folder missing)."""
    st = log.stages.get("WRITE") if log is not None else None
    if st is None or st.state != FAILED:
        return None
    return st.reason or "?"


def write_failure_text(reason):
    """Turkish message for a write failure (see write_failure)."""
    r = reason or ""
    hint = []
    low = r.lower()
    if "no space" in low or "enospc" in low or "disk full" in low:
        hint.append("Disk dolu görünüyor: hedef klasörün bulunduğu diskte yer açın (13 milyon hücrelik bir ağın Fluent "
                    ".msh dosyası ve OpenFOAM dosyaları birlikte birkaç GB tutar).")
    if "permission" in low or "access" in low or "cannot open" in low:
        hint.append("Dosya başka bir programda açık (Fluent, ParaView, Excel ...) ya da klasöre yazma izni yok olabilir.")
    if not hint:
        hint.append("Diskteki boş alanı ve dosyaların başka bir programda açık olup olmadığını kontrol edin.")
    return ("Ağ üretildi ve denetimden geçti, ancak dosyalar diske YAZILAMADI (bu bir ağ kalitesi sorunu değil).\n"
            "Neden: " + r + "\n\n" + "\n".join(hint) + "\nSonra işi yeniden çalıştırın. Önceki geçerli ağ korunuyor.")


def _fmt(v, sig=4):
    if isinstance(v, float):
        return f"{v:.{sig}g}"
    return "" if v is None else str(v)


def growth_ratios(d):
    """[(name, value)] of the r21, r32, ... keys in layer order."""
    rs = [(k, v) for k, v in d.items() if re.match(r"^r\d+$", k) and isinstance(v, (int, float))]
    return sorted(rs, key=lambda kv: int(kv[0][1:]))


def growth_text(d):
    rs = [v for _, v in growth_ratios(d)]
    if not rs:
        return ""
    lo, hi = min(rs), max(rs)
    return f"{lo:.3f}" if abs(hi - lo) < 5e-4 else f"{lo:.3f}–{hi:.3f}"


def bl_rows(log):
    """Per patch: (cells [str], warn {key: True}) in BL_COLUMNS order, from the [BL] final lines."""
    rows = []
    for d in log.bl_final:
        cells, warn = [], {}
        for key, _h, _t in BL_COLUMNS:
            if key == "r":
                cells.append(growth_text(d))
                continue
            v = d.get(key)
            cells.append(_fmt(v))
            if key in WARN_KEYS and isinstance(v, (int, float)) and v != 0:
                warn[key] = True
        rows.append((cells, warn))
    return rows


def quality_text(q, kind):
    """One line for a [TETQ] / [POLYQ] dict and whether it is a warning (esik_alti > 0)."""
    better = {"high": "büyük daha iyi", "low": "küçük daha iyi"}.get(str(q.get("yon", "")), str(q.get("yon", "")))
    name = {"tet": "Tet kalitesi", "poly": "Poly kalitesi"}[kind]
    parts = [f"{name} ({q.get('metric', '?')}, {better}): min {_fmt(q.get('min'))}"]
    if "max" in q:
        parts.append(f"maks {_fmt(q.get('max'))}")
    below = q.get("esik_alti")
    parts.append(f"eşik {_fmt(q.get('esik'))} altı {_fmt(below)}")
    warn = isinstance(below, (int, float)) and below != 0
    return ", ".join(parts), warn


def planar_text(p):
    """One line for a [PLANAR] dict and whether it is a warning (faces left above the tolerance)."""
    left = p.get("ustu_sonra")
    parts = [f"Yüz düzlemselliği (W = d/D_h, tolerans {_fmt(p.get('tolerans'))}): tolerans üstü yüz {_fmt(p.get('ustu_once'))} → {_fmt(left)}",
             f"taşınan nokta {_fmt(p.get('tasinan_nokta'))}", f"bölünen yüz {_fmt(p.get('bolunen_yuz'))} (+{_fmt(p.get('eklenen_yuz'))} yüz)",
             f"en kötü W {_fmt(p.get('en_kotu_once'))} → {_fmt(p.get('en_kotu'))}"]
    if "min_flatness" in p:
        parts.append(f"en düşük flatness {_fmt(p.get('min_flatness_once'))} → {_fmt(p.get('min_flatness'))}")
    warn = isinstance(left, (int, float)) and left != 0
    return ", ".join(parts), warn


def summary_warnings(log):
    """Short Turkish warning texts for the result summary."""
    out = []
    for d in log.bl_final:
        for key, label in (("pozitif_olmayan_izdusum", "pozitif olmayan izdüşüm"), ("sira_ihlali", "sıra ihlali")):
            v = d.get(key)
            if isinstance(v, (int, float)) and v:
                out.append(f"{d['patch']}: {label} {v}")
    for q, kind in [(q, "tet") for q in log.tetq] + [(q, "poly") for q in log.polyq]:
        v = q.get("esik_alti")
        if isinstance(v, (int, float)) and v:
            out.append(f"{'tet' if kind == 'tet' else 'poly'} kalitesi: eşik {_fmt(q.get('esik'))} altında {v} hücre")
    a = getattr(log, "auto_bl", {}) or {}
    if a:
        parts = []
        if a.get("sira_onarilan_sutun"):
            parts.append(f"{a['sira_onarilan_sutun']} sütunda sırası bozulan katman adımı düzeltildi")
        if a.get("tutulan"):
            parts.append(f"yerel onarım {a.get('yerel_nokta', 0)} nokta taşıdı")
        if a.get("birlesim_inceltme") == "evet":
            parts.append("birleşimlerde inceltmeli ikinci geçiş kullanıldı")
        if parts:
            out.append("otomatik BL onarımı: " + ", ".join(parts))
    sf = getattr(log, "auto_surf", {}) or {}
    if sf:
        if sf.get("tutulan") == "temiz":
            out.append(f"CAD mikro kenarları: {sf.get('bolge', 0)} bölgede {sf.get('mikro_kenar', 0)} mikro kenar / {sf.get('kanat', 0)} kanat "
                       f"bulundu, ilk geçiş başarısız olduğu için yüzey ağında çökertildi ({sf.get('cokertilen_mikro', 0)} + "
                       f"{sf.get('cokertilen_kanat', 0)} kenar); CAD modelinde küçük kenar onarımı önerilir")
        else:
            out.append(f"CAD mikro kenarları: {sf.get('mikro_kenar', 0)} mikro kenar / {sf.get('kanat', 0)} kanat; çökertilmiş yüzey daha iyi "
                       f"olmadığı için ham yüzey kullanıldı; CAD modelinde küçük kenar onarımı önerilir")
    for p in getattr(log, "planar", [])[-1:]:
        v = p.get("ustu_sonra")
        if isinstance(v, (int, float)) and v:
            out.append(f"yüz düzlemselliği: {v} yüz toleransın ({_fmt(p.get('tolerans'))}) üstünde kaldı "
                       f"(kalite sınırı nedeniyle kesilmeyen {_fmt(p.get('kesilmeyen_kalite'))}, kesilemeyen {_fmt(p.get('kesilemeyen_alan'))})")
    return out


# ------------------------------------------------------------------------------------- saved surface mesh re-use
_REUSE_RE = re.compile(r'^\[SURFACE\] yeniden_kullanim=(evet|hayir)(.*?)(?:\s+neden="([^"]*)")?\s*$')
# reasons of the backend (ASCII, pm_surfreuse.hpp) -> Turkish text
_REUSE_REASON_TR = (
    ("dosya yok", "kayıtlı yüzey ağı dosyası yok"),
    ("dosya okunamadi", "kayıtlı yüzey ağı dosyası okunamadı"),
    ("dosya bicimi taninmadi", "kayıtlı yüzey ağı dosyasının biçimi tanınmadı"),
    ("dosya bozuk", "kayıtlı yüzey ağı dosyası bozuk"),
    ("kayit bicimi farkli", "kayıt biçimi farklı"),
    ("program farkli", "arka uç programı (MiHAD Mesher / Gmsh) değişti"),
    ("geometri dosyasi degismis", "geometri dosyası değişti"),
    ("ayar degismis: ", "yüzey ayarları değişti: "),
    ("gecici ag dosyasi", "geçici ağ dosyası yazılamadı"),
    ("ag okunamadi", "kayıtlı ağ Gmsh'e yüklenemedi"),
    ("yuklenen ag", "yüklenen ağ kayıttakiyle aynı değil"),
    ("dugum tablosu", "yüklenen ağ kayıttakiyle aynı değil"),
    ("yukleme Gmsh", "yükleme Gmsh modelini değiştirdi"),
    ("dugum / eleman", "Gmsh numara sayaçları kayıttakine getirilemedi"),
)


def reuse_reason_tr(reason):
    """Turkish text of a backend reason ('ayar degismis: minSize,patch' -> 'yüzey ayarları değişti: minSize, patch')."""
    r = (reason or "").strip()
    for pre, tr in _REUSE_REASON_TR:
        if r.startswith(pre):
            if pre.endswith(": "):
                return tr + ", ".join(x for x in r[len(pre):].split(",") if x)
            return tr
    return r


def parse_surface_reuse(line):
    """'[SURFACE] yeniden_kullanim=evet dosya="..." dugum=.. ucgen=.. neden="..."' -> dict or None."""
    m = _REUSE_RE.match(line.strip())
    if not m:
        return None
    d = parse_kv(m.group(2).replace('"', ""))
    return {"kullanildi": m.group(1) == "evet", "neden": m.group(3) or "", "ucgen": d.get("ucgen"),
            "dosya": (re.search(r'dosya="([^"]*)"', line) or [None, ""])[1]}


def surface_reuse_text(d):
    """One Turkish line for the log / stage list."""
    if not d:
        return ""
    if d["kullanildi"]:
        n = d.get("ucgen")
        return "Yüzey ağı yeniden kullanıldı" + (f" ({n} üçgen, kayıtlı yüzey ağı ayarlarla aynı)" if n else "")
    return "Yüzey ağı yeniden üretildi: " + reuse_reason_tr(d.get("neden", ""))


TAG_PREFIXES = ("[STAGE]", "[BL] ", "[SURFACE] yeniden_kullanim=", "[TETQ]", "[POLYQ]", "[PLANAR]", "[BLRECORD]", "[RECORD]", "[SURF]", "[VOLRATIO]",
                "[IFACE]", "[AUTO-BL]", "[AUTO-SURF]")
_MACHINE_TAG = re.compile(r"^\[[A-Z][A-Z0-9_]*\]")  # [OQ], [TOPO], [FACEGEOM], [SIZE], [BLCAP], [DUAL], [SMOOTH] ...


def strip_tag_lines(lines):
    """Report lines without the machine-readable tag lines (they are shown in the stage list / result summaries; the
    other diagnostic tags of the backend ([OQ], [TOPO], ...) are not part of the quality report either)."""
    return [l for l in lines if not l.lstrip().startswith(TAG_PREFIXES) and not _MACHINE_TAG.match(l.lstrip())]
