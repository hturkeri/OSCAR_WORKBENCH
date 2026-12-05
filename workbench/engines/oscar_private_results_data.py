# KULLANIM DIŞI: OSCAR Private artık FoamStudio kopyasını (bilesenler/oscar_private/GUI) kullanır; bu modül yalnız geriye dönük uyumluluk/testler için durur.
"""OSCAR Private sonuç görüntüleyicisinin Qt'siz VERİ katmanı (İP-7).

`summary.json` (oscar-private-result/1), `residuals.csv` ve VTK XML dosyalarının başlıklarını okur; özet/yama tablosu
satırlarını, denge uyarılarını, alan seçeneklerini ve rapor PNG'sini üretir. Qt / vtk / pyvista GEREKTİRMEZ (rapor PNG'si
için matplotlib gerekir; yoksa `ReportUnavailable` atılır). Arayüz (`workbench.ui.oscar_private_results`) yalnızca bu
modülün çıktılarını gösterir; tablodaki her değer summary.json'dan birebir gelir (`raw`), ekran metni `fmt_num` ile.

Sözleşme: bilesenler/oscar_private/docs/SOZLESME.md (b), (c), (d).
"""
from __future__ import annotations

import csv
import json
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA = "oscar-private-result/1"
SUMMARY_NAME = "summary.json"
RESIDUALS_NAME = "residuals.csv"
VTU_NAME = "result.vtu"
VTP_NAME = "boundary.vtp"

# yakınsama/denge uyarı eşikleri (bağıl)
MASS_IMBALANCE_TOL = 1e-3
HEAT_IMBALANCE_TOL = 1e-2

STATUS_TEXT = {"converged": "Yakınsadı", "stopped": "Kullanıcı durdurdu",
               "max_iterations": "İterasyon sınırına ulaştı", "error": "Hata"}


class ResultsDataError(Exception):
    """Okunamayan / geçersiz sonuç dosyası (iletisi Türkçe, kullanıcıya gösterilir)."""


# ============================================================================================== biçimlendirme
def fmt_num(v, digits: int = 6) -> str:
    """Ekran metni: 6 anlamlı basamak; tamsayı olanlar tamsayı; None/NaN -> '—'."""
    if v is None or isinstance(v, bool):
        return "—" if v is None else ("Evet" if v else "Hayır")
    if isinstance(v, str):
        return v
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(f):
        return "—"
    if f == int(f) and abs(f) < 1e12:
        return str(int(f))
    return f"{f:.{digits}g}"


def fmt_vec(v, digits: int = 4) -> str:
    if not isinstance(v, (list, tuple)):
        return fmt_num(v)
    return "(" + ", ".join(fmt_num(x, digits) for x in v) + ")"


def exact_text(v) -> str:
    """Tam (kısaltmasız) metin; ipucu (tooltip) için."""
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(exact_text(x) for x in v) + "]"
    return repr(v) if isinstance(v, float) else str(v)


def fmt_duration(s) -> str:
    try:
        s = float(s)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(s):
        return "—"
    if s < 60:
        return f"{s:.3g} s"
    m, sec = divmod(int(round(s)), 60)
    h, m = divmod(m, 60)
    return f"{h} sa {m:02d} dk {sec:02d} s" if h else f"{m} dk {sec:02d} s"


# ============================================================================================== dosya çözümleme
@dataclass
class ResultFiles:
    results_dir: Path
    summary: Path | None = None
    residuals_csv: Path | None = None
    result_vtu: Path | None = None
    boundary_vtp: Path | None = None
    log: Path | None = None

    def any(self) -> bool:
        return any((self.summary, self.residuals_csv, self.result_vtu, self.boundary_vtp))


def _isfile(p) -> Path | None:
    if not p:
        return None
    p = Path(str(p))
    return p if p.is_file() else None


def resolve_files(path) -> ResultFiles:
    """Sonuç dizini (ya da içindeki bir dosya ya da vaka dizini -> `results/`) için dosya yollarını bul.

    Çözüm hücresi çıktılarındaki `results_dir` / `summary` / `result_vtu` değerlerinden herhangi biri verilebilir."""
    p = Path(str(path))
    if p.is_file():
        p = p.parent
    if not (p / SUMMARY_NAME).is_file() and not (p / RESIDUALS_NAME).is_file() and (p / "results").is_dir():
        p = p / "results"
    rf = ResultFiles(results_dir=p, summary=_isfile(p / SUMMARY_NAME), residuals_csv=_isfile(p / RESIDUALS_NAME),
                     result_vtu=_isfile(p / VTU_NAME), boundary_vtp=_isfile(p / VTP_NAME))
    if rf.summary:       # summary.files adları farklıysa onları kullan
        try:
            files = (json.loads(rf.summary.read_text(encoding="utf-8-sig")) or {}).get("files") or {}
        except (OSError, ValueError, AttributeError):
            files = {}
        for key, attr in (("volume", "result_vtu"), ("boundary", "boundary_vtp"), ("history", "residuals_csv")):
            if files.get(key) and not getattr(rf, attr):
                setattr(rf, attr, _isfile(p / str(files[key])))
    return rf


def files_from_outputs(outputs: dict | None) -> ResultFiles | None:
    """Çözüm hücresi `outputs` sözlüğünden (İP-5 anahtarları) ResultFiles; hiçbir dosya yoksa None."""
    o = outputs or {}
    for key in ("results_dir", "summary", "residuals_csv", "result_vtu", "boundary_vtp"):
        if o.get(key):
            rf = resolve_files(o[key])
            for attr in ("summary", "residuals_csv", "result_vtu", "boundary_vtp"):
                if o.get(attr) and _isfile(o[attr]):      # açık verilen yol öncelikli
                    setattr(rf, attr, Path(str(o[attr])))
            if o.get("log"):
                rf.log = _isfile(o["log"])
            return rf if rf.any() else None
    return None


# ============================================================================================== summary.json
def load_summary(path) -> dict:
    """summary.json'u oku. Dosya yok/bozuk -> ResultsDataError. `status=error` özeti de döner (arayüz iletiyi gösterir)."""
    p = Path(str(path))
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ResultsDataError(f"summary.json yok: {p}") from None
    except (OSError, ValueError) as exc:
        raise ResultsDataError(f"summary.json okunamadı ({p}): {exc}") from exc
    if not isinstance(data, dict):
        raise ResultsDataError(f"summary.json beklenen biçimde değil: {p}")
    sch = str(data.get("schema", ""))
    if sch and not sch.startswith("oscar-private-result/"):
        raise ResultsDataError(f"summary.json şeması tanınmadı: {sch!r}")
    return data


@dataclass
class Row:
    key: str
    label: str
    raw: object
    text: str
    unit: str = ""
    exact: str = ""


def _row(key, label, raw, unit="", text=None) -> Row:
    return Row(key, label, raw, text if text is not None else fmt_num(raw), unit, exact_text(raw))


def overview_sections(s: dict) -> list[tuple[str, list[Row]]]:
    """Özet sekmesi için bölümler: (başlık, satırlar). Yalnız summary'de olan anahtarlar görünür."""
    secs: list[tuple[str, list[Row]]] = []
    st = s.get("status")
    rows = [_row("status", "Durum", st, text=STATUS_TEXT.get(st, str(st)))]
    if st == "error":
        rows.append(_row("message", "İleti", s.get("message", ""), text=str(s.get("message", ""))))
        return [("Durum", rows)]
    if "converged" in s:
        rows.append(_row("converged", "Yakınsadı mı", s["converged"]))
    if "iterations" in s:
        rows.append(_row("iterations", "İterasyon", s["iterations"]))
    if "elapsed_s" in s:
        rows.append(_row("elapsed_s", "Süre", s["elapsed_s"], "s", text=fmt_duration(s["elapsed_s"])))
    if "turbulence" in s:
        rows.append(_row("turbulence", "Türbülans", s["turbulence"]))
    if "energy" in s:
        rows.append(_row("energy", "Enerji denklemi", s["energy"]))
    secs.append(("Durum", rows))
    m = s.get("mesh") or {}
    if m:
        units = {"volume": "m³", "min_volume": "m³", "max_non_orthogonality_deg": "°"}
        names = {"cells": "Hücre", "faces": "Yüz", "points": "Nokta", "volume": "Hacim",
                 "max_non_orthogonality_deg": "Maks. non-ortogonallik", "max_skewness": "Maks. çarpıklık",
                 "min_volume": "Min. hücre hacmi"}
        secs.append(("Ağ", [_row(f"mesh.{k}", names.get(k, k), m[k], units.get(k, "")) for k in names if k in m]))
    g = s.get("global") or {}
    if g:
        names = [("inlet_mass_flow", "Giriş kütle debisi", "kg/s"), ("mass_imbalance", "Kütle dengesizliği", "kg/s"),
                 ("mass_imbalance_rel", "Kütle dengesizliği (bağıl)", ""), ("p_inlet_avg", "Giriş ort. basıncı", "Pa"),
                 ("p_outlet_avg", "Çıkış ort. basıncı", "Pa"), ("pressure_drop", "Basınç düşüşü", "Pa"),
                 ("heat_imbalance", "Isı dengesizliği", "W"), ("heat_source_total", "Toplam ısı kaynağı", "W")]
        secs.append(("Global büyüklükler", [_row(f"global.{k}", n, g[k], u) for k, n, u in names if k in g]))
    r = s.get("residuals") or {}
    if r:
        secs.append(("Son kalıntılar", [_row(f"residuals.{k}", k, v) for k, v in r.items()]))
    return secs


PATCH_COLUMNS = [("name", "Yama", ""), ("type", "Tip", ""), ("area", "Alan", "m²"), ("mass_flow", "Debi", "kg/s"),
                 ("p_avg", "Ort. basınç", "Pa"), ("U_avg", "Ort. hız", "m/s"), ("T_avg_area", "T (alan ort.)", "K"),
                 ("T_avg_mass", "T (debi ort.)", "K"), ("heat_rate", "Isı akışı", "W"), ("yplus_avg", "y+ ort.", ""),
                 ("yplus_max", "y+ maks.", ""), ("force", "Kuvvet", "N")]


@dataclass
class PatchTable:
    columns: list[tuple[str, str, str]]       # (anahtar, başlık, birim) — yalnız bir yamada bile varsa
    rows: list[dict]                          # her yama: summary.json'daki nesne (birebir, ham)

    def header(self, i: int) -> str:
        _, t, u = self.columns[i]
        return f"{t} [{u}]" if u else t

    def raw(self, r: int, c: int):
        return self.rows[r].get(self.columns[c][0])

    def text(self, r: int, c: int) -> str:
        v = self.raw(r, c)
        if v is None:
            return "—"
        return fmt_vec(v) if isinstance(v, list) else fmt_num(v)

    def exact(self, r: int, c: int) -> str:
        v = self.raw(r, c)
        return "" if v is None else exact_text(v)


def patch_table(s: dict) -> PatchTable:
    patches = [p for p in (s.get("patches") or []) if isinstance(p, dict)]
    cols = [c for c in PATCH_COLUMNS if any(c[0] in p for p in patches)]
    return PatchTable(cols, patches)


@dataclass
class Notice:
    level: str        # "error" | "warning" | "info"
    text: str


def notices(s: dict, mass_tol: float = MASS_IMBALANCE_TOL, heat_tol: float = HEAT_IMBALANCE_TOL) -> list[Notice]:
    """Uyarılar: hata özeti, yakınsama, kütle/ısı dengesi, summary `warnings`."""
    out: list[Notice] = []
    st = s.get("status")
    if st == "error":
        return [Notice("error", f"Çözüm hata ile bitti: {s.get('message', '')}")]
    if st == "max_iterations":
        out.append(Notice("warning", f"Çözüm {s.get('iterations', '?')} iterasyonda yakınsamadı (iterasyon sınırı)."))
    elif st == "stopped":
        out.append(Notice("info", f"Çözüm kullanıcı isteğiyle {s.get('iterations', '?')}. iterasyonda durduruldu."))
    g = s.get("global") or {}
    if "mass_imbalance" in g or "mass_imbalance_rel" in g:
        rel = g.get("mass_imbalance_rel")
        if rel is None:
            inl = abs(float(g.get("inlet_mass_flow") or 0.0))
            rel = abs(float(g["mass_imbalance"])) / inl if inl > 0 else abs(float(g["mass_imbalance"]))
        if isinstance(rel, (int, float)) and math.isfinite(rel) and abs(rel) > mass_tol:
            out.append(Notice("warning", f"Kütle dengesi bozuk: bağıl dengesizlik {fmt_num(rel, 3)} (> {mass_tol:g}); "
                                         f"mutlak {fmt_num(g.get('mass_imbalance'), 3)} kg/s."))
    if "heat_imbalance" in g:
        scale = sum(abs(float(p.get("heat_rate", 0.0))) for p in (s.get("patches") or []) if isinstance(p, dict))
        scale = max(scale, abs(float(g.get("heat_source_total") or 0.0)))
        hi = abs(float(g["heat_imbalance"]))
        rel = hi / scale if scale > 0 else hi
        if math.isfinite(rel) and rel > heat_tol:
            out.append(Notice("warning", f"Isı dengesi bozuk: {fmt_num(hi, 3)} W dengesizlik "
                                         f"(bağıl {fmt_num(rel, 3)} > {heat_tol:g})."))
    for w in s.get("warnings") or []:
        out.append(Notice("info", f"Çözücü uyarısı: {w}"))
    return out


# ============================================================================================== residuals.csv
@dataclass
class Residuals:
    iterations: list[int] = field(default_factory=list)
    series: dict[str, list[float]] = field(default_factory=dict)       # Ux,Uy,Uz,p,cont,k,omega,T (sütun sırasıyla)
    pit: list[int] = field(default_factory=list)                       # pIt (kalıntı değil; ayrı)

    def __bool__(self):
        return bool(self.iterations)


def load_residuals(path) -> Residuals:
    p = Path(str(path))
    try:
        with open(p, newline="", encoding="utf-8-sig") as fh:
            rd = csv.reader(fh)
            head = next(rd, None)
            if not head or head[0].strip() != "iteration":
                raise ResultsDataError(f"residuals.csv başlığı tanınmadı: {p}")
            names = [h.strip() for h in head]
            res = Residuals(series={n: [] for n in names[1:] if n != "pIt"})
            for row in rd:
                if len(row) < len(names) or not row[0].strip():
                    continue            # yarım yazılmış son satır
                try:
                    it = int(float(row[0]))
                    vals = [float(x) for x in row[1:len(names)]]
                except ValueError:
                    continue
                res.iterations.append(it)
                for n, v in zip(names[1:], vals):
                    if n == "pIt":
                        res.pit.append(int(v))
                    else:
                        res.series[n].append(v)
    except OSError as exc:
        raise ResultsDataError(f"residuals.csv okunamadı ({p}): {exc}") from exc
    return res


def log_series(res: Residuals) -> dict[str, tuple[list[int], list[float]]]:
    """Log ölçek çizimi için alan -> (iterasyonlar, değerler); sıfır/negatif/NaN noktalar atılır."""
    out = {}
    for n, vals in res.series.items():
        xs, ys = [], []
        for it, v in zip(res.iterations, vals):
            if v > 0 and math.isfinite(v):
                xs.append(it)
                ys.append(v)
        if xs:
            out[n] = (xs, ys)
    return out


# ============================================================================================== VTK başlıkları
@dataclass
class VtkArray:
    name: str
    ncomp: int
    location: str     # "point" | "cell"


def list_vtk_arrays(path) -> list[VtkArray]:
    """VTK XML (.vtu/.vtp) dizi adları + bileşen sayıları; vtk GEREKMEZ (yalnız XML başlığı okunur; ham veri atlanır)."""
    p = Path(str(path))
    try:
        with open(p, "rb") as fh:
            head = fh.read(4 << 20)
    except OSError as exc:
        raise ResultsDataError(f"VTK dosyası okunamadı ({p}): {exc}") from exc
    k = head.find(b"<AppendedData")
    if k >= 0:
        head = head[:k] + b"</VTKFile>"
    try:
        root = ET.fromstring(head)
    except ET.ParseError as exc:
        raise ResultsDataError(f"VTK başlığı çözümlenemedi ({p}): {exc}") from exc
    out: list[VtkArray] = []
    for tag, loc in (("PointData", "point"), ("CellData", "cell")):
        for node in root.iter(tag):
            for da in node.findall("DataArray"):
                out.append(VtkArray(da.get("Name", ""), int(da.get("NumberOfComponents", "1")), loc))
    return out


@dataclass
class FieldChoice:
    name: str
    label: str
    location: str       # "point" | "cell"
    ncomp: int
    unit: str = ""


_VOL_LABELS = [("p", "Basınç p", "Pa"), ("U", "Hız |U|", "m/s"), ("magU", "Hız büyüklüğü magU", "m/s"),
               ("T", "Sıcaklık T", "K"), ("k", "Türb. kinetik enerji k", "m²/s²"), ("omega", "omega", "1/s"),
               ("nut", "nut", "m²/s"), ("wallDistance", "Duvar mesafesi", "m"), ("cellVolume", "Hücre hacmi", "m³"),
               ("massImbalance", "Kütle dengesizliği", "kg/s")]
_BND_LABELS = [("p", "Basınç p", "Pa"), ("U", "Hız |U|", "m/s"), ("wallShearStress", "Duvar kayma gerilmesi |τ|", "Pa"),
               ("magWallShearStress", "Duvar kayma gerilmesi büyüklüğü", "Pa"), ("yPlus", "y+", ""),
               ("T", "Sıcaklık T", "K"), ("wallHeatFlux", "Duvar ısı akısı", "W/m²"), ("patchId", "Yama no", "")]


def field_choices(arrays: list[VtkArray], kind: str) -> list[FieldChoice]:
    """Alan seçenekleri (kind: 'volume' | 'boundary'); yalnız dosyada bulunan diziler. Nokta verisi (düzgün gölgeleme)
    varsa o, yoksa hücre verisi kullanılır; sıra: sözleşmedeki sıra, sonra kalan diziler."""
    labels = _VOL_LABELS if kind == "volume" else _BND_LABELS
    by_name: dict[str, dict[str, VtkArray]] = {}
    for a in arrays:
        by_name.setdefault(a.name, {})[a.location] = a
    out, seen = [], set()
    for name, label, unit in labels:
        locs = by_name.get(name)
        if not locs:
            continue
        a = locs.get("point") or locs["cell"]
        out.append(FieldChoice(name, label, a.location, a.ncomp, unit))
        seen.add(name)
    for name, locs in by_name.items():
        if name not in seen and name:
            a = locs.get("point") or locs["cell"]
            out.append(FieldChoice(name, name, a.location, a.ncomp))
    return out


# ============================================================================================== bütün sonuç
@dataclass
class ResultsData:
    files: ResultFiles
    summary: dict | None = None
    residuals: Residuals | None = None
    errors: list[str] = field(default_factory=list)       # okunamayan dosya iletileri

    @property
    def title(self) -> str:
        return self.files.results_dir.name if self.files.results_dir.name != "results" else self.files.results_dir.parent.name

    def overview(self) -> list[tuple[str, list[Row]]]:
        return overview_sections(self.summary) if self.summary else []

    def patches(self) -> PatchTable:
        return patch_table(self.summary or {})

    def notices(self) -> list[Notice]:
        out = [Notice("error", e) for e in self.errors]
        return out + (notices(self.summary) if self.summary else [])

    def volume_fields(self) -> list[FieldChoice]:
        return field_choices(list_vtk_arrays(self.files.result_vtu), "volume") if self.files.result_vtu else []

    def boundary_fields(self) -> list[FieldChoice]:
        return field_choices(list_vtk_arrays(self.files.boundary_vtp), "boundary") if self.files.boundary_vtp else []


def load_results(path_or_files) -> ResultsData:
    """Bir sonuç dizinini (ya da ResultFiles) yükle. Eksik dosya hata değildir (özet/kalıntı/VTK bağımsız); okunamayan
    dosya `errors`'a yazılır. Hiçbir şey bulunamazsa ResultsDataError."""
    rf = path_or_files if isinstance(path_or_files, ResultFiles) else resolve_files(path_or_files)
    if not rf.any():
        raise ResultsDataError(f"Sonuç dosyası bulunamadı (summary.json / residuals.csv / result.vtu): {rf.results_dir}")
    d = ResultsData(files=rf)
    if rf.summary:
        try:
            d.summary = load_summary(rf.summary)
        except ResultsDataError as exc:
            d.errors.append(str(exc))
    if rf.residuals_csv:
        try:
            d.residuals = load_residuals(rf.residuals_csv)
        except ResultsDataError as exc:
            d.errors.append(str(exc))
    return d


# ============================================================================================== rapor PNG
class ReportUnavailable(Exception):
    """matplotlib yok: rapor PNG'si üretilemez."""


def draw_residuals(ax, res: Residuals | None, title: str = "Kalıntılar") -> None:
    """Log ölçek kalıntı grafiği (alan başına çizgi) — Qt tuvali ve rapor PNG'si ortak kullanır."""
    ser = log_series(res) if res else {}
    for n, (xs, ys) in ser.items():
        ax.plot(xs, ys, label=n, linewidth=1.3)
    if ser:
        ax.set_yscale("log")
        ax.grid(True, which="both", alpha=0.25)
        ax.legend(loc="upper right", fontsize=8, ncol=2)
    else:
        ax.text(0.5, 0.5, "Kalıntı verisi yok", ha="center", va="center", transform=ax.transAxes)
    ax.set_xlabel("İterasyon")
    ax.set_ylabel("Kalıntı")
    ax.set_title(title, fontsize=10)


def report_lines(d: ResultsData) -> list[str]:
    """Rapor PNG'sindeki metin bloğu (özet + uyarılar)."""
    lines: list[str] = []
    for title, rows in d.overview():
        lines.append(f"{title}:")
        for r in rows:
            lines.append(f"  {r.label}: {r.text}" + (f" {r.unit}" if r.unit and r.text != "—" and r.key != "elapsed_s" else ""))
    for n in d.notices():
        lines.append(("! " if n.level != "info" else "i ") + n.text)
    return lines


def build_report_figure(d: ResultsData, title: str | None = None):
    """Kalıntı grafiği + özet metni + yama tablosu içeren matplotlib Figure (Agg; Qt gerekmez)."""
    try:
        from matplotlib.figure import Figure
    except ImportError as exc:
        raise ReportUnavailable("matplotlib kurulu değil; rapor PNG'si üretilemez.") from exc
    fig = Figure(figsize=(11.7, 8.3), dpi=110)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.0, 1.0], width_ratios=[1.0, 1.1], hspace=0.38, wspace=0.12,
                          left=0.07, right=0.98, top=0.93, bottom=0.04)
    fig.suptitle(title or f"OSCAR Private — {d.title}", fontsize=13, fontweight="bold")
    draw_residuals(fig.add_subplot(gs[0, 0]), d.residuals, "Kalıntılar")
    ax_t = fig.add_subplot(gs[0, 1])
    ax_t.axis("off")
    ax_t.text(0.0, 1.0, "\n".join(report_lines(d)) or "Özet yok", va="top", ha="left", fontsize=7.2,
              family="monospace", transform=ax_t.transAxes)
    ax_p = fig.add_subplot(gs[1, :])
    ax_p.axis("off")
    pt = d.patches()
    if pt.rows:
        cells = [[pt.text(r, c) for c in range(len(pt.columns))] for r in range(len(pt.rows))]
        tb = ax_p.table(cellText=cells, colLabels=[pt.header(i) for i in range(len(pt.columns))], loc="upper center",
                        cellLoc="center")
        tb.auto_set_font_size(False)
        tb.set_fontsize(7)
        tb.auto_set_column_width(list(range(len(pt.columns))))
        tb.scale(1.0, 1.5)
    else:
        ax_p.text(0.5, 0.5, "Yama tablosu yok", ha="center", va="center", transform=ax_p.transAxes)
    return fig


def save_report_png(d: ResultsData, path, title: str | None = None) -> Path:
    """Rapor PNG'sini yaz (kalıntı grafiği + özet + yama tablosu). matplotlib yoksa ReportUnavailable."""
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
    except ImportError as exc:
        raise ReportUnavailable("matplotlib kurulu değil; rapor PNG'si üretilemez.") from exc
    fig = build_report_figure(d, title)
    FigureCanvasAgg(fig)
    p = Path(str(path))
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(p), format="png")
    return p


__all__ = ["ResultsDataError", "ReportUnavailable", "ResultFiles", "ResultsData", "Residuals", "Row", "Notice",
           "PatchTable", "VtkArray", "FieldChoice", "resolve_files", "files_from_outputs", "load_results",
           "load_summary", "load_residuals", "log_series", "overview_sections", "patch_table", "notices",
           "list_vtk_arrays", "field_choices", "fmt_num", "fmt_vec", "fmt_duration", "exact_text", "draw_residuals",
           "build_report_figure", "save_report_png", "report_lines", "PATCH_COLUMNS", "STATUS_TEXT"]
