"""Hücre tipleri, sistem şablonları, araç kutusu ve bağlantı kuralları (SPEC §4)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class CellType(str, Enum):
    """Hücre tipi."""

    GEOMETRY = "geometry"
    MESH = "mesh"
    SETUP = "setup"
    SOLUTION = "solution"
    RESULTS = "results"
    EXTERNAL_DATA = "external_data"
    PARAMETERS = "parameters"
    DOE = "doe"
    OPTIMIZATION = "optimization"
    SWIRLER_DESIGN = "swirler_design"      # Tasarım Araçları: Swirler Designer (geometri + isterler üretir)
    REQUIREMENTS = "requirements"          # Tasarım Araçları: İsterler (tasarım araçlarına ister sınırları verir)

    def __str__(self) -> str:
        return self.value


CELL_TITLES: dict[CellType, str] = {
    CellType.GEOMETRY: "Geometri",
    CellType.MESH: "Ağ",
    CellType.SETUP: "Kurulum",
    CellType.SOLUTION: "Çözüm",
    CellType.RESULTS: "Sonuçlar",
    CellType.EXTERNAL_DATA: "Dış Veri",
    CellType.PARAMETERS: "Parametreler",
    CellType.DOE: "Deney Tasarımı",
    CellType.OPTIMIZATION: "Optimizasyon",
    CellType.SWIRLER_DESIGN: "Swirler Tasarımı",
    CellType.REQUIREMENTS: "İsterler",
}


@dataclass(frozen=True)
class CellTypeInfo:
    """Tipe özgü davranış bayrakları.

    multi_input: birden çok kaynak alabilir (Setup, Results).
    root_capable: üst kaynak olmadan çalışabilir; bu durumda settings'te
        root_keys anahtarlarından biri dolu olmalı (aksi halde UNFULFILLED).
    dx: Tasarım Keşfi hücresi (Parametre Kümesi'ne "dx" bağı ile bağlanır).
    self_contained: kendi belgesini kendisi üretir (Tasarım Araçları): üst kaynağı ve ayarı olmadan da karşılanmış
        sayılır (motor eksik belgeyi güncellemede/düzenlemede oluşturur).
    """

    multi_input: bool = False
    root_capable: bool = False
    root_keys: tuple[str, ...] = ()
    dx: bool = False
    self_contained: bool = False


ROOT_KEYS: tuple[str, ...] = ("file", "path", "pcad", "mitcad", "step", "source_file", "fluent_msh", "foam_case")

CELL_INFO: dict[CellType, CellTypeInfo] = {
    CellType.GEOMETRY: CellTypeInfo(root_capable=True, root_keys=ROOT_KEYS),
    CellType.MESH: CellTypeInfo(),
    CellType.SETUP: CellTypeInfo(multi_input=True),
    CellType.SOLUTION: CellTypeInfo(),
    CellType.RESULTS: CellTypeInfo(multi_input=True),
    CellType.EXTERNAL_DATA: CellTypeInfo(root_capable=True, root_keys=ROOT_KEYS),
    CellType.PARAMETERS: CellTypeInfo(),
    CellType.DOE: CellTypeInfo(dx=True),
    CellType.OPTIMIZATION: CellTypeInfo(dx=True),
    CellType.SWIRLER_DESIGN: CellTypeInfo(root_capable=True, self_contained=True),
    CellType.REQUIREMENTS: CellTypeInfo(root_capable=True, self_contained=True),
}


def multi_input(cell_type: CellType) -> bool:
    """Hücre tipi birden çok kaynak kabul eder mi."""
    return CELL_INFO[CellType(cell_type)].multi_input


@dataclass
class SystemTemplate:
    """Sistem şablonu (araç kutusu öğesi)."""

    id: str
    title: str
    group: str
    cells: list[CellType]
    engine_ids: dict[CellType, str]
    dirname: str = "SYS"          # proje_files/dpN/<dirname>[-k]/ (ANSYS 'FFF' benzeri)
    description: str = ""
    cell_titles: dict[CellType, str] = field(default_factory=dict)
    #: araç kutusundan bir hücrenin ÜZERİNE bırakılınca bu sistem o hücreye veri VEREN üst sistem olur
    #: (Tasarım Araçları: Swirler Designer → Geometri). Project.valid_drop_targets "feed" anahtarı.
    feeds_on_drop: bool = False

    def cell_title(self, ct: CellType) -> str:
        return self.cell_titles.get(ct) or CELL_TITLES[ct]

    @property
    def is_dx(self) -> bool:
        return any(CELL_INFO[c].dx for c in self.cells)

    @property
    def retired(self) -> bool:
        """Emekli çözücü şablonu mu (yalnız eski projeler için; bkz. RETIRED_SOLVER_TEMPLATES)."""
        return self.id in RETIRED_SOLVER_TEMPLATES


DEFAULT_ENGINE_IDS: dict[CellType, str] = {
    CellType.GEOMETRY: "persistcad",
    CellType.MESH: "polymesher",
    CellType.SETUP: "oscar_setup",
    CellType.SOLUTION: "oscar_solution",
    CellType.RESULTS: "oscar_results",
    CellType.EXTERNAL_DATA: "external_data",
    CellType.DOE: "doe",
    CellType.OPTIMIZATION: "direct_opt",
    CellType.SWIRLER_DESIGN: "swirler_design",
    CellType.REQUIREMENTS: "requirements",
}

#: OSCAR Private (özgün C++ çözücü) motorları: hücre TİPİ aynı (Kurulum/Çözüm/Sonuçlar), yalnız engine_id farklı.
#: Gerekçe: UI (simge, düzenleyici, DX izleme, günlük tahmini) hücre tipine göre dallanır; yeni tip, hepsini çoğaltırdı.
#: OpenFOAM ↔ Private karışmasını motorların accepts() kuralı engeller (bkz. engines/oscar_private_common.py).
OSCAR_PRIVATE_ENGINE_IDS: dict[CellType, str] = {
    CellType.SETUP: "oscar_private_setup",
    CellType.SOLUTION: "oscar_private_solution",
    CellType.RESULTS: "oscar_private_results",
}
PRIVATE_ENGINE_PREFIX = "oscar_private"


def is_private_engine(engine_id: str) -> bool:
    """engine_id OSCAR Private motorlarından biri mi."""
    return str(engine_id or "").startswith(PRIVATE_ENGINE_PREFIX)


GROUP_ANALYSIS = "Analiz Sistemleri"
GROUP_COMPONENT = "Bileşen Sistemleri"
GROUP_DX = "Tasarım Keşfi"
GROUP_TOOLS = "Tasarım Araçları"


def _tmpl(tid: str, title: str, group: str, cells: list[CellType], dirname: str, desc: str = "") -> SystemTemplate:
    return SystemTemplate(
        id=tid, title=title, group=group, cells=list(cells),
        engine_ids={c: DEFAULT_ENGINE_IDS[c] for c in cells}, dirname=dirname, description=desc,
    )


C = CellType
TEMPLATES: dict[str, SystemTemplate] = {
    t.id: t
    for t in [
        _tmpl("fluid_flow", "Akış Analizi (MiHAD CFD)", GROUP_ANALYSIS,
              [C.GEOMETRY, C.MESH, C.SETUP, C.SOLUTION, C.RESULTS], "FFF",
              "persistCAD → MiHAD Mesher → MiHAD CFD/OpenFOAM tam akış analizi"),
        _tmpl("fluid_flow_private", "Akış Analizi (OSCAR Private)", GROUP_ANALYSIS,
              [C.GEOMETRY, C.MESH, C.SETUP, C.SOLUTION, C.RESULTS], "FFP",
              "persistCAD → MiHAD Mesher → OSCAR Private (özgün C++ çözücü) tam akış analizi"),
        _tmpl("geometry", "Geometri (persistCAD)", GROUP_COMPONENT, [C.GEOMETRY], "Geom",
              "persistCAD parametrik geometri"),
        _tmpl("geometry_mitcad", "Geometri (MitCad)", GROUP_COMPONENT, [C.GEOMETRY], "GeomMC",
              "MitCad parametrik geometri (MIT lisanslı; .mitcad, STEP / IGES / f3d / FCStd / ipt içe aktarma)"),
        _tmpl("mesh", "Ağ (MiHAD Mesher)", GROUP_COMPONENT, [C.GEOMETRY, C.MESH], "Mesh",
              "MiHAD Mesher ağ üretimi"),
        _tmpl("oscar", "MiHAD CFD Çözücü", GROUP_COMPONENT, [C.SETUP, C.SOLUTION, C.RESULTS], "OSCAR",
              "MiHAD CFD kurulum, çözüm ve sonuçlar"),
        _tmpl("mihad_corrected", "MiHAD", GROUP_COMPONENT, [C.SETUP, C.SOLUTION, C.RESULTS],
              "MCFD", "MiHAD CFD (OpenCFD v2106 • DEV-021 FGM, CHT1 ve oscarCellPoint) kurulum, çözüm ve sonuçlar"),
        _tmpl("fluid_flow_corrected", "Akış Analizi (MiHAD)", GROUP_ANALYSIS,
              [C.GEOMETRY, C.MESH, C.SETUP, C.SOLUTION, C.RESULTS], "FFMC",
              "MitCad → MiHAD Mesher → MiHAD (v2106) tam akış analizi"),
        _tmpl("oscar_private", "OSCAR Private Çözücü", GROUP_COMPONENT, [C.SETUP, C.SOLUTION, C.RESULTS], "OPRV",
              "OSCAR Private (özgün C++ sonlu hacim çözücüsü) kurulum, çözüm ve sonuçlar; ağ OpenFOAM polyMesh"),
        _tmpl("results", "Sonuçlar", GROUP_COMPONENT, [C.RESULTS], "Post",
              "Sonuç görüntüleme / karşılaştırma"),
        _tmpl("external_data", "Dış Veri", GROUP_COMPONENT, [C.EXTERNAL_DATA], "ExtData",
              "STEP / .pcad / Fluent .msh / polyMesh dizini içe aktarma"),
        _tmpl("doe", "Deney Tasarımı (DOE)", GROUP_DX, [C.DOE], "DOE",
              "Tam faktöriyel / LHS / merkez-kompozit tasarım noktaları"),
        _tmpl("direct_opt", "Doğrudan Optimizasyon", GROUP_DX, [C.OPTIMIZATION], "DOPT",
              "Nelder–Mead / tarama ile doğrudan optimizasyon"),
        _tmpl("requirements", "İsterler", GROUP_TOOLS, [C.REQUIREMENTS], "REQ",
              "Tasarım isterleri (kimlik, sınır, kaynak, gerekçe): bağlı tasarım araçlarına sınırları verir, "
              "sağlanma durumunu toplar, optimizasyon kısıtlarını kurar. Bir Swirler Tasarımı hücresinin üzerine "
              "bırakın (bağlanır) ya da boş alana bırakın (bağımsız)."),
        _tmpl("swirler_designer", "Swirler Designer", GROUP_TOOLS, [C.SWIRLER_DESIGN], "SWRL",
              "Radyal–radyal swirler tasarım aracı: geometrik ve çalışma zarfı isterleri, CFD akış alanı STEP'i. "
              "Bir Akış Analizi sisteminin Geometri hücresine bırakın: geometri ve parametreler buradan gelir."),
    ]
}
# Yeni sistemlerde CAD MitCad'dir (persistCAD araç kutusundan kaldırıldı; eski projelerdeki persistCAD hücreleri
# kayıtlı engine_id'leriyle açılmaya devam eder).
for _tid in ("geometry_mitcad", "mesh", "fluid_flow_corrected"):
    TEMPLATES[_tid].engine_ids[CellType.GEOMETRY] = "mitcad"
for _tid in ("oscar_private", "fluid_flow_private"):
    for _ct, _eid in OSCAR_PRIVATE_ENGINE_IDS.items():
        if _ct in TEMPLATES[_tid].engine_ids:
            TEMPLATES[_tid].engine_ids[_ct] = _eid
del _tid, _ct, _eid
TEMPLATES["swirler_designer"].feeds_on_drop = True
TEMPLATES["requirements"].feeds_on_drop = True
for _tid in ("mihad_corrected", "fluid_flow_corrected", "results"):
    for _ct in (C.SETUP, C.SOLUTION, C.RESULTS):
        if _ct in TEMPLATES[_tid].engine_ids:
            TEMPLATES[_tid].engine_ids[_ct] = "oscar_corrected_" + _ct.value
del _tid, _ct
del C

# Araç kutusu sırası: (grup başlığı, [şablon id'leri])
TOOLBOX: list[tuple[str, list[str]]] = [
    (GROUP_ANALYSIS, ["fluid_flow_corrected"]),
    (GROUP_COMPONENT, ["geometry_mitcad", "mesh", "mihad_corrected", "results", "external_data"]),
    (GROUP_TOOLS, ["requirements", "swirler_designer"]),
    (GROUP_DX, ["doe", "direct_opt"]),
]

CONNECTION_RULES: dict[CellType, set[CellType]] = {
    CellType.GEOMETRY: {CellType.GEOMETRY, CellType.MESH},
    CellType.EXTERNAL_DATA: {CellType.GEOMETRY, CellType.MESH, CellType.SETUP},
    CellType.MESH: {CellType.MESH, CellType.SETUP},
    CellType.SETUP: {CellType.SETUP, CellType.SOLUTION},
    CellType.SOLUTION: {CellType.SOLUTION, CellType.RESULTS},
    CellType.RESULTS: {CellType.RESULTS},
    CellType.SWIRLER_DESIGN: {CellType.GEOMETRY},   # yalnız Geometri hücresine (CFD STEP + isimli yüzler)
    CellType.REQUIREMENTS: {CellType.SWIRLER_DESIGN},  # ister akışı: İsterler → tasarım aracı (docs/ISTERLER.md)
}

#: Araç kutusundan kaldırılan eski şablonlar (MiHAD CFD Çözücü, OSCAR Private, persistCAD). Kayıtlı projeler bunlarla
#: açılmaya ve güncellenmeye devam eder; yalnız yeni sistem eklenecek listelerde (araç kutusu, şerit, Yeni Sisteme
#: Veri Aktar, MCP list_templates) görünmezler.
LEGACY_TEMPLATES: tuple[str, ...] = ("fluid_flow", "fluid_flow_private", "geometry", "oscar", "oscar_private")

#: Emekli CFD çözücüleri → yerine kullanılacak şablon. Etkin tek CFD çözücüsü MiHAD Corrected'dır
#: (bilesenler/mihad_corrected). Emekli şablonlarla yeni sistem önerilmez, MCP add_system bunları reddeder; kodları ve
#: motorları durur, bu çözücülerle yapılmış projeler açılır, düzenlenir ve güncellenir.
RETIRED_SOLVER_TEMPLATES: dict[str, str] = {
    "fluid_flow": "fluid_flow_corrected",
    "fluid_flow_private": "fluid_flow_corrected",
    "oscar": "mihad_corrected",
    "oscar_private": "mihad_corrected",
}


def is_retired_engine(engine_id: str) -> bool:
    """engine_id emekli bir çözücünün (MiHAD CFD / OSCAR, OSCAR Private) motoru mu."""
    e = str(engine_id or "")
    return e.startswith("oscar_") and not e.startswith("oscar_corrected_")


#: İsterler hücresinden beslenebilen tasarım aracı hücre tipleri (bağlantı çizgisi kesik turuncu)
REQUIREMENT_CONSUMERS: set[CellType] = {CellType.SWIRLER_DESIGN}


def get_template(template_id: str) -> SystemTemplate:
    """Şablonu id ile döndür (yoksa KeyError, anlaşılır mesajla)."""
    try:
        return TEMPLATES[template_id]
    except KeyError:
        raise KeyError(f"Bilinmeyen sistem şablonu: {template_id!r}") from None


def can_flow(src_type: CellType, dst_type: CellType) -> bool:
    """CONNECTION_RULES'a göre src tipinin çıktısı dst tipine akabilir mi."""
    return CellType(dst_type) in CONNECTION_RULES.get(CellType(src_type), set())


def toolbox_templates() -> list[SystemTemplate]:
    """Araç kutusu sırasıyla tüm şablonlar."""
    return [TEMPLATES[t] for _, ids in TOOLBOX for t in ids]
