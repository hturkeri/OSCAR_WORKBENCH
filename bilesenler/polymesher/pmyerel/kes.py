"""Kesim: STEP'i tasarım bölgesi düzlemleriyle böler (polyMesher --split, Gmsh'siz) ve bölge cfg'lerini yazar.

Bölge STEP'i yeniden okunduğunda yüz numaraları değişir; her bölge yüzü `--split` çıktısındaki köken kaydına geometrik
imzayla (alan, merkez, kutu) eşlenir: köken asıl yüzse asıl yamasını (yoksa defaultPatch) alır, kesim düzlemiyse
`arayuz_<k>` yamasına girer (type patch). Ad taşıyan asıl yüzlerin adları bölge STEP'ine de yazılır.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import fark as _fark
from . import surec
from .bolge import BolgePlani
from .cfg import Cfg


class KesimHatasi(RuntimeError):
    """Kesim yapılamadı ya da bölge cfg'si kurulamadı (neden iletide); çağıran tam ağa döner."""


# bölge cfg'sine aktarılmayan anahtarlar (yeniden yazılır ya da bölgeli koşuda anlamı yok)
_ATLANAN = {"geometry", "output", "patch", "periodic", "defaultPatch", "regionName", "interfaceWrite", "interfaceRead",
            "a0InterfaceWrite", "a0InterfaceRead", "surfaceLoad", "surfaceSave", "surfaceOnly", "blRecord", "runRecord",
            "capRecord", "debugFile", "minSize", "maxSize", "layers", "faceSize", "gapCells", "surfaceImprove", "boiBody"}


def _koken_esle(yuzler, kayit, L, tol):
    """Bölge STEP'i yüzü -> `--split` köken kaydı. Önce sıkı ölçüt (alan, merkez, kutu). Kalan yüzler (torus, BSpline, tam
    silindir: `--split` kutusu gevşek yazılır, alan ve merkez aynıdır) yalnız alan + merkezle KARŞILIKLI TEK adaysa eşlenir;
    belirsiz yüz eşlenmeden kalır, çağıran tam ağa döner."""
    es = _fark._esle(yuzler, kayit, L, tol, [("area", 1, 2), ("bbox", 6, 1)], tur=False)
    a = [i for i in range(len(yuzler)) if i not in es]
    dolu = set(es.values())
    b = [j for j in range(len(kayit)) if j not in dolu]
    if not a or not b:
        return es

    def dizi(q, ix):
        return np.array([[*q[i]["centre"], q[i]["area"] / L] for i in ix], float)

    uyar = np.abs(dizi(yuzler, a)[:, None] - dizi(kayit, b)[None]).max(axis=-1) <= tol * L
    for i, j in zip(*np.nonzero(uyar)):
        if uyar[i].sum() == 1 and uyar[:, j].sum() == 1:
            es[a[i]] = b[j]
    return es


@dataclass
class Bolge:
    sira: int
    ad: str
    step: Path
    yuzler: dict                     # --faces-json çıktısı
    yama: dict                       # yüz numarası -> yama adı
    koken: dict                      # yüz numarası -> asıl yüz numarası (arayüz yüzü: 0)
    arayuzler: list = field(default_factory=list)   # bu bölgedeki arayüz yama adları
    hacim: float = 0.0

    def imza(self) -> dict:
        return _fark.yuz_imzasi(self.yuzler, self.yama)

    def arayuz_imzasi(self, ad: str) -> dict:
        d = {"bbox": self.yuzler["bbox"], "faces": [f for f in self.yuzler["faces"] if self.yama.get(f["id"]) == ad]}
        return _fark.yuz_imzasi(d, self.yama)


@dataclass
class Kesim:
    plan: BolgePlani
    bolgeler: list
    uyarilar: list = field(default_factory=list)


def yama_haritasi(cfg: Cfg, yz: dict) -> dict:
    """Tam model: yüz numarası -> yama adı (hiçbir yamada olmayan yüz defaultPatch'e)."""
    h = {}
    for y in cfg.yamalar:
        for f in y.yuzler:
            h[f] = y.ad
    vars_ = cfg.varsayilan_yama
    return {f["id"]: h.get(f["id"], vars_) for f in yz["faces"]}


def on_kosullar(cfg: Cfg, yz: dict) -> list:
    """Bölgeli ağın desteklemediği cfg içeriği: ret nedenleri (boş liste = uygun)."""
    neden = []
    if len(yz.get("volumes", [])) != 1:
        neden.append(f"geometride {len(yz.get('volumes', []))} katı var (v1: tek katı)")
    for y in cfg.yamalar:
        if y.diger:
            neden.append(f"yama '{y.ad}' label / near ile seçilmiş (bölgelere taşınamaz; yüz numarasıyla verin)")
    for _, t, _ in cfg.hepsi("boiBody"):
        if t and t[0] == "volume":
            neden.append("boiBody volume bölgeli ağda desteklenmiyor")
    for _, t, _ in cfg.hepsi("bodySize"):
        if t and t[0] != "1":
            neden.append("bodySize: 1 dışındaki hacim numarası bölgeli ağda desteklenmiyor")
    k = cfg.katman()
    lm = cfg.son("layerMethod")
    if lm and lm[0] == "legacy" and k["n"] > 0 and k["yamalar"]:
        neden.append("layerMethod legacy arayüz anahtarlarıyla birlikte kullanılamaz")
    if cfg.son("surfaceOnly"):
        neden.append("surfaceOnly koşusu bölgelenmez")
    if cfg.cikis_fluent:
        neden.append("'output fluent' bölgeli ağda desteklenmiyor (birleşik Fluent .msh yazılmaz)")
    return neden


def kes(exe, step, cfg: Cfg, plan: BolgePlani, yz_tam: dict, *, onek: str = "bolge", cekirdek: str = "mimesh",
        tolerans: float = _fark.VARSAYILAN_TOLERANS, iptal=None) -> Kesim:
    """step'i (çalışma dizinindeki kopya) plan düzlemleriyle böler. Çıktılar step'in dizinine: <onek>_<i>.step."""
    step = Path(step)
    try:
        d = surec.bol(exe, step, onek, plan.duzlemler(), iptal=iptal)
    except surec.SurecHatasi as e:
        raise KesimHatasi(str(e)) from e
    bolgeler_js = d.get("regions", [])
    n = plan.n_bolge
    if len(bolgeler_js) != n:
        raise KesimHatasi(f"düzlemler geometriyi {len(bolgeler_js)} bölgeye ayırdı ({n} bekleniyor)")
    # sıra: pozitif tarafta kalınan düzlem sayısı (paralel düzlemler)
    bolgeler_js = sorted(bolgeler_js, key=lambda r: sum(int(x) for x in r["signs"]))
    for i, r in enumerate(bolgeler_js):
        if sum(int(x) for x in r["signs"]) != i:
            raise KesimHatasi("bölgeler düzlem sırasına oturmuyor (beklenmeyen kesim sonucu)")
        if int(r.get("n_solids", 1)) != 1:
            raise KesimHatasi(f"bölge {i + 1} kesimden sonra {r['n_solids']} ayrı katıdan oluşuyor (v1: tek katı)")
    tam_yama = yama_haritasi(cfg, yz_tam)
    L = _fark.model_kosegeni(yz_tam)
    out = []
    for i, r in enumerate(bolgeler_js):
        sp = step.with_name(Path(r["step"]).name)
        try:
            yz = surec.yuzler_json(exe, sp, cekirdek=cekirdek, iptal=iptal)
        except surec.SurecHatasi as e:
            raise KesimHatasi(str(e)) from e
        kay = r["faces"]
        if len(kay) != len(yz["faces"]):
            raise KesimHatasi(f"bölge {i + 1}: STEP yeniden okununca yüz sayısı değişti ({len(kay)} -> {len(yz['faces'])})")
        es = _koken_esle(yz["faces"], kay, L, tolerans)
        if len(es) != len(kay):
            raise KesimHatasi(f"bölge {i + 1}: {len(kay) - len(es)} yüz köken kaydıyla eşlenemedi")
        yama, koken, ar = {}, {}, []
        for a, b in es.items():
            f, k = yz["faces"][a], kay[b]
            if int(k["origin"]) > 0:
                if int(k["origin"]) not in tam_yama:
                    raise KesimHatasi(f"bölge {i + 1}: köken yüz {k['origin']} asıl modelde yok")
                yama[f["id"]] = tam_yama[int(k["origin"])]
                koken[f["id"]] = int(k["origin"])
            else:
                ad = f"arayuz_{int(k['plane']) + 1}"
                yama[f["id"]] = ad
                koken[f["id"]] = 0
                if ad not in ar:
                    ar.append(ad)
        bek = [f"arayuz_{j + 1}" for j in (i - 1, i) if 0 <= j < n - 1]
        if sorted(ar) != sorted(bek):
            raise KesimHatasi(f"bölge {i + 1}: arayüzler {sorted(ar)}, beklenen {sorted(bek)}")
        out.append(Bolge(i, f"b{i + 1}", sp, yz, yama, koken, bek, float(r.get("volume", 0.0))))
    # arayüz kesiti iki tarafta aynı olmalı
    for j in range(n - 1):
        ad = f"arayuz_{j + 1}"
        if not _fark.imzalar_ayni(out[j].arayuz_imzasi(ad), out[j + 1].arayuz_imzasi(ad), tolerans):
            raise KesimHatasi(f"{ad}: kesit iki bölgede farklı")
    return Kesim(plan, out)


def _tirnakli_sozcukler(ham: str) -> list:
    out, i = [], 0
    while i < len(ham):
        if ham[i].isspace():
            i += 1
            continue
        if ham[i] == '"':
            e = ham.find('"', i + 1)
            if e < 0:
                raise KesimHatasi("cfg: kapanmamış tırnak: " + ham)
            out.append(ham[i + 1:e])
            i = e + 1
        else:
            j = i
            while j < len(ham) and not ham[j].isspace():
                j += 1
            out.append(ham[i:j])
            i = j
    return out


def bolge_cfg_metni(cfg: Cfg, b: Bolge, rol: list, boyut: dict, *, pmif_dizini: str = "..", vaka: str = "vaka",
                    kaynak_dizin: Path | None = None, step_adi: str = "bolge.step") -> tuple:
    """Bölge cfg metni ve uyarılar. rol: [(arayüz adı, 'yaz' | 'oku'[, kayıt dosya adı])]; boyut: Cfg.boyutlar(tam model kutusu).

    Dosya adları görelidir (koşu bölgenin kendi dizininde yapılır): geometry <step adı>, arayüz kayıtları
    <pmif_dizini>/<ad>.pmif, çıktı <vaka>."""
    uyari = []
    var_yama = cfg.varsayilan_yama
    yuz_listesi = {}
    for fid, ad in b.yama.items():
        yuz_listesi.setdefault(ad, []).append(fid)
    s = [f"# pmyerel: bölge {b.ad} (yerel yeniden ağ; elle düzenlemeyin)", f"geometry {step_adi}"]
    for a, t, ham in cfg.satirlar:
        if a in _ATLANAN:
            continue
        s.append(" ".join([a] + t))
    # boyutlar: verilmemişse TAM modelin kutusundan (bölgenin kendi kutusundan türetilmesin)
    s.append(f"minSize {boyut['min']!r}")
    s.append(f"maxSize {boyut['max']!r}")
    si = cfg.son("surfaceImprove")
    if si and si[0] == "on":
        uyari.append("surfaceImprove on bölgeli ağda kapatıldı (dondurulmuş arayüz düğümlerini oynatır)")
    for anahtar in ("surfaceLoad", "surfaceSave"):
        if cfg.son(anahtar):
            uyari.append(f"{anahtar} bölgeli ağda kullanılmaz (satır atlandı)")
    for _, t, ham in cfg.hepsi("boiBody"):
        w = _tirnakli_sozcukler(ham)
        if len(w) >= 4 and w[1] == "file":
            p = Path(w[2])
            if not p.is_absolute() and kaynak_dizin is not None:
                p = (kaynak_dizin / p).resolve()
            s.append(f'boiBody file "{p}" {w[3]}')
    # yamalar: asıl cfg sırası, sonra defaultPatch (ayrı tanımlı değilse), sonra arayüzler
    tanimli = []
    for y in cfg.yamalar:
        if y.ad in tanimli:
            continue
        tanimli.append(y.ad)
        fl = sorted(yuz_listesi.get(y.ad, []))
        if fl:
            s.append(f"patch {y.ad}" + (f" type {y.tip}" if y.tip else "") + " faces " + " ".join(map(str, fl)))
    if var_yama not in tanimli and yuz_listesi.get(var_yama):
        s.append(f"patch {var_yama} type wall faces " + " ".join(map(str, sorted(yuz_listesi[var_yama]))))
    s.append(f"defaultPatch {var_yama}")
    for ad in b.arayuzler:
        s.append(f"patch {ad} type patch faces " + " ".join(map(str, sorted(yuz_listesi[ad]))))
    var = set(yuz_listesi)
    for p in cfg.periyodikler:
        ia, ib = p.a in var, p.b in var
        if ia != ib:
            raise KesimHatasi(f"periyodik çift {p.a}/{p.b} bölge {b.ad} içinde yarım kalıyor (kesim ekseni periyodiklikle bağdaşmıyor)")
        if ia:
            s.append(" ".join(p.ham.split()))
    lay = cfg.son("layers")
    if lay:
        if "patches" in lay:
            i = lay.index("patches")
            kalan = [w for w in lay[i + 1:] if w in var]
            s.append(" ".join(["layers"] + lay[:i] + ["patches"] + kalan))
        else:
            s.append(" ".join(["layers"] + lay))
    for _, t, _ in cfg.hepsi("faceSize"):
        if t and t[0] in var:
            s.append(" ".join(["faceSize"] + t))
    for _, t, _ in cfg.hepsi("gapCells"):
        if "patches" in t:
            i = t.index("patches")
            kalan = [w for w in t[i + 1:] if w in var]
            if kalan:
                s.append(" ".join(["gapCells"] + t[:i] + ["patches"] + kalan))
        else:
            s.append(" ".join(["gapCells"] + t))
    s.append(f"regionName {b.ad}")
    for r in rol:
        ad, ne = r[0], r[1]
        dosya = r[2] if len(r) > 2 else f"{ad}.pmif"
        s.append(f"{'interfaceWrite' if ne == 'yaz' else 'interfaceRead'} {ad} {pmif_dizini}/{dosya}")
    s.append(f"output openfoam {vaka}")
    return "\n".join(s) + "\n", uyari
