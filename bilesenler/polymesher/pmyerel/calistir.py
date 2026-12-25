"""Yerel yeniden ağ orkestratörü: tek çağrıyla tam / bölgeli / yerel ağ kararı, koşu, birleştirme ve hücre eşlemesi.

Kipler:
  tam          tek parça ağ (önceki durum yok, yerel koşul sağlanmadı ya da bölgeli koşu başarısız oldu)
  bolgeli_ilk  bütün bölgeler ağlanır (tek seferlik kuruluş: önceki ağ tek parçaydı / bölge sabitlendi / bölgeler yeniden seçildi)
  yerel        yalnız parmak izi değişen bölge(ler) ağlanır, diğerleri önbellekten; birleşik ağ + hücre eşlemesi
  ayni         hiçbir şey değişmedi; çıktıya dokunulmaz
Başarısız her ön koşul ve her polyMesher hatası nedeniyle birlikte tam ağa döner (`yerel=hayir neden=...`); eski ağ sessizce
yerinde bırakılmaz.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import numpy as np

from . import birlestir as _bir
from . import bolge as _bolge
from . import boyut as _boy
from . import cfg as _cfg
from . import denetim as _den
from . import fark as _fark
from . import kes as _kes
from . import onbellek as _on
from . import pmif as _pmif
from . import polymesh as _pm
from . import surec

YEREL_SEMASI = "pmyerel-yerel/1"
BOLGE_ADI = "yenidenAglanan"
ESLESME_DOSYASI = "hucreEslesme"
_TEK_PARCA_KAYITLARI = ("bl_kayit.json", "duzlem_parcalar.json", "polyMesher_kayit.json", "kap_arayuz.csv", "bolge_artefakt.json")


class _TamaDon(Exception):
    """Yerel / bölgeli yol bırakılır, tam ağ yapılır."""


def _sil(p: Path) -> None:
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p, ignore_errors=True)
    elif p.exists() or p.is_symlink():
        try:
            p.unlink()
        except OSError:
            pass


def _metin_yaz(yol: Path, metin: str) -> None:
    with open(yol, "w", encoding="utf-8", newline="\n") as f:   # Windows'ta da LF
        f.write(metin)


def _polymesh_yer_ac(cikis: Path, onceki_sakla: bool) -> Path | None:
    """Var olan constant/polyMesh'i polyMesh.onceki'ye taşır (ya da siler). Dönüş: saklanan önceki ağın yolu."""
    pm = cikis / "constant" / "polyMesh"
    eski = cikis / "constant" / "polyMesh.onceki"
    (cikis / "constant").mkdir(parents=True, exist_ok=True)
    if not pm.exists():
        return None
    _sil(eski)
    if onceki_sakla:
        os.replace(pm, eski)
        return eski
    _sil(pm)
    return None


class _Kosu:
    def __init__(self, exe, cfg_yolu, durum, step, cikis, sec):
        self.exe = Path(exe)
        self.cfg_yolu = Path(cfg_yolu).resolve()
        self.durum = Path(durum).resolve()
        self.sec = sec
        self.t0 = time.monotonic()
        self.sure = {}
        self.uyari = []
        self.neden = []
        self.cfg = _cfg.oku(self.cfg_yolu)
        kok = self.cfg_yolu.parent
        g = step or self.cfg.geometri
        if not g:
            raise _cfg.CfgHatasi("cfg'de 'geometry' yok ve STEP verilmedi")
        self.step = (kok / g).resolve() if not Path(g).is_absolute() else Path(g)
        if not self.step.is_file():
            raise _cfg.CfgHatasi(f"geometri dosyası yok: {self.step}")
        c = cikis or self.cfg.cikis_openfoam
        self.cikis = None if not c else ((kok / c).resolve() if not Path(c).is_absolute() else Path(c))
        f = self.cfg.cikis_fluent
        self.cikis_fluent = None if not f else ((kok / f).resolve() if not Path(f).is_absolute() else Path(f))
        self.cekirdek = sec.get("cekirdek") or self.cfg.mesher
        self.yeni = self.durum / "yeni"
        self.bolge_dizini = self.durum / "bolgeler"

    # ------------------------------------------------------------------ yardımcılar
    def yaz(self, s: str) -> None:
        g = self.sec.get("gunluk")
        if g:
            g(s)

    def olc(self, ad: str, t: float) -> None:
        self.sure[ad] = round(self.sure.get(ad, 0.0) + (time.monotonic() - t), 3)

    def iptal(self):
        return self.sec.get("iptal")

    def hazirla(self) -> None:
        self.durum.mkdir(parents=True, exist_ok=True)
        _sil(self.yeni)
        self.yeni.mkdir(parents=True)
        shutil.copyfile(self.step, self.yeni / "geometri.step")
        t = time.monotonic()
        self.yz, self.yz_hatasi = None, None
        try:
            self.yz = surec.yuzler_json(self.exe, self.yeni / "geometri.step", cekirdek=self.cekirdek, iptal=self.iptal())
        except surec.SurecHatasi as e:   # ör. --faces-json kipi olmayan eski polyMesher: yine de tek parça ağ yapılır
            self.yz_hatasi = str(e)
        self.olc("yuz_imzasi", t)
        self.onceki_yz = None
        self.fark = None
        self.boyut_kaydi = None
        if self.yz is None:
            self.onceki = None
            return
        self.yama = _kes.yama_haritasi(self.cfg, self.yz)
        self.imza = _fark.yuz_imzasi(self.yz, self.yama)
        self.boyut = self.cfg.boyutlar(self.yz["bbox"])
        self.onceki = _on.durum_oku(self.durum)

    def tam_cfg_metni(self) -> str:
        kok = self.cfg_yolu.parent
        s = ["# pmyerel: tek parça ağ (asıl cfg: %s)" % self.cfg_yolu.name, "geometry geometri.step"]
        for a, t, ham in self.cfg.satirlar:
            if a in ("geometry", "output"):
                continue
            if a in ("surfaceLoad", "surfaceSave") or (a == "boiBody" and len(t) >= 2 and t[0] == "file"):
                w = _kes._tirnakli_sozcukler(ham)
                i = 2 if a == "boiBody" else 1
                yol = " ".join(w[1:]) if a != "boiBody" else w[2]
                p = Path(yol)
                if not p.is_absolute():
                    p = (kok / p).resolve()
                s.append(f'{a} "{p}"' if a != "boiBody" else f'boiBody file "{p}" ' + " ".join(w[i + 1:]))
                continue
            s.append(" ".join([a] + t))
        if self.cikis is not None:
            s.append("output openfoam tam_vaka")
        if self.cikis_fluent is not None:
            s.append("output fluent tam.msh")
        return "\n".join(s) + "\n"

    def tam_izi(self) -> dict:
        return _on.parmak_izi(self.exe, self.cekirdek, self.tam_cfg_metni(), self.imza)

    # ------------------------------------------------------------------ karar
    def sabit_plan(self, kutu=None):
        s = self.sec.get("sabit_duzlemler")
        if not s:
            return None
        plan = _bolge.sabit_plan(s.get("eksen", "x"), s["konumlar"], s.get("tasarim"), kutu)
        izinli, neden = _bolge.izinli_eksenler(self.cfg)
        if plan.eksen not in izinli:
            raise _bolge.BolgeReddi(f"sabitlenen {_bolge.EKSEN_ADI[plan.eksen]} ekseni periyodiklikle bağdaşmıyor (" + "; ".join(neden) + ")")
        e = plan.eksen
        if not all(self.yz["bbox"][e] < x < self.yz["bbox"][e + 3] for x in plan.konumlar):
            raise _bolge.BolgeReddi("sabitlenen düzlem geometrinin dışında")
        return plan

    def otomatik_plan(self, kutu):
        alan = list(self.yz["bbox"])
        if self.onceki_yz is not None:
            b = self.onceki_yz["bbox"]
            alan = [min(alan[i], b[i]) for i in range(3)] + [max(alan[i + 3], b[i + 3]) for i in range(3)]
        return _bolge.bolge_sec(kutu, alan, self.cfg, eksenler=self.sec.get("eksenler"), k=self.sec["k"], ek_pay=self.sec["ek_pay"],
                                en_cok_oran=self.sec["en_cok_oran"])

    def kes(self, plan):
        t = time.monotonic()
        try:
            return _kes.kes(self.exe, self.yeni / "geometri.step", self.cfg, plan, self.yz, cekirdek=self.cekirdek,
                            tolerans=self.sec["tolerans"], iptal=self.iptal())
        finally:
            self.olc("kesim", t)

    def kesit_denetle(self, plan, kesim) -> None:
        """Kesim düzlemindeki kesit eski ve yeni CAD'de aynı olmalı (değişiklik düzlemi kesmiyor)."""
        eski_step = self.durum / "geometri.step"
        if not eski_step.is_file() or self.onceki_yz is None:
            return
        shutil.copyfile(eski_step, self.yeni / "eski.step")
        t = time.monotonic()
        try:
            d = surec.bol(self.exe, self.yeni / "eski.step", "eski_bolge", plan.duzlemler(), iptal=self.iptal())
        except surec.SurecHatasi as e:
            raise _TamaDon(f"eski CAD aynı düzlemlerle kesilemedi: {e}") from e
        finally:
            self.olc("kesim", t)
        L = _fark.model_kosegeni(self.yz, self.onceki_yz)
        for j in range(plan.n_bolge - 1):
            ad = f"arayuz_{j + 1}"
            eski = [f for r in d.get("regions", []) for f in r["faces"] if f.get("name") == ad and int(r["signs"][j]) == 0]
            b = kesim.bolgeler[j]
            yeni = [f for f in b.yuzler["faces"] if b.yama.get(f["id"]) == ad]
            es = _fark._esle(eski, yeni, L, self.sec["tolerans"], [("area", 1, 2), ("bbox", 6, 1)], tur=False)
            if len(eski) != len(yeni) or len(es) != len(yeni):
                raise _TamaDon(f"{ad}: kesim düzlemindeki kesit eski ve yeni CAD'de farklı")

    def okunan_kayit(self, b, ad: str) -> Path:
        """Bölgenin `ad` arayüzü için okuyacağı kayıt: karşı taraf yazdıysa kaydın kendisi, kendisi yazdıysa ayna kopyası."""
        asil = self.bolge_dizini / f"{ad}.pmif"
        if not asil.is_file():
            return asil
        try:
            ayni_taraf = _pmif.baslik_oku(asil).get("region") == b.ad
        except _pmif.PmifHatasi:
            return asil
        if not ayni_taraf:
            return asil
        ayna = self.bolge_dizini / f"{ad}.ayna.pmif"
        iz = self.bolge_dizini / f"{ad}.ayna.sha"
        sha = surec.dosya_sha(asil)
        try:
            guncel = ayna.is_file() and iz.read_text(encoding="utf-8").strip() == sha
        except OSError:
            guncel = False
        if not guncel:
            try:
                _pmif.ayna_yaz(asil, ayna)
            except _pmif.PmifHatasi as e:
                raise surec.SurecHatasi(str(e)) from e
            iz.write_text(sha, encoding="utf-8")
        return ayna

    # ------------------------------------------------------------------ bölgeden bağımsız boyut alanı (boyut.py)
    def boyut_destekli(self) -> bool:
        fs = self.cfg.son("faceSizing")
        return bool(self.sec.get("boyut", True)) and _boy.acik() and (fs[0] if fs else None) in _boy.DESTEKLENEN

    def boyut_dosyasi(self, b) -> Path:
        return self.yeni / f"boyut_{b.ad}.pmb"

    def boyut_bolgeleri_yaz(self, kesim, kayit) -> None:
        plan = kesim.plan
        e = plan.eksen
        alan = (self.yz["bbox"][e], self.yz["bbox"][e + 3])
        egim = max((self.cfg.sayi("growthRate", 1.2) or 1.2) - 1.0, 1e-6)
        h_ust = max(self.boyut["max"], self.boyut["hucre"])
        for b in kesim.bolgeler:
            _boy.yaz(self.boyut_dosyasi(b), _boy.bolge_kaydi(kayit, b.koken, e, plan.aralik(b.sira, alan), h_ust, egim))
        self.boyut_kaydi = kayit

    def boyut_temizle(self, kesim) -> None:
        self.boyut_kaydi = None
        for b in kesim.bolgeler:
            _sil(self.boyut_dosyasi(b))

    def boyut_tasinan(self, kesim) -> None:
        """Yerel koşu: durumdaki kayıt yeni geometrinin yüz numaralarına taşınır (korunan bölgelerin kaydı aynı kalır)."""
        self.boyut_temizle(kesim)
        yol = self.durum / "boyut.pmb"
        if not self.boyut_destekli() or not yol.is_file() or self.fark is None:
            return
        try:
            eski = _boy.oku(yol)
        except _boy.BoyutHatasi as e:
            self.uyari.append(str(e))
            return
        say = {}
        for b in kesim.bolgeler:
            for kk in set(b.koken.values()):
                say[kk] = say.get(kk, 0) + 1
        self.boyut_bolgeleri_yaz(kesim, _boy.tasi(eski, self.fark, {kk for kk, n in say.items() if kk > 0 and n > 1}))

    def boyut_uret(self, kesim) -> None:
        """Tek seferlik kuruluş: tek parça modelin boyut kaydı (yalnız yüzey geçiş-1; ağ üretilmez)."""
        self.boyut_temizle(kesim)
        if not self.boyut_destekli():
            return
        t = time.monotonic()
        atla = ("output", "surfaceLoad", "surfaceSave", "surfaceOnly", "sizeRecordWrite", "sizeRecordRead", "sizeRecordOnly")
        s = [x for x in self.tam_cfg_metni().splitlines() if not x.split() or x.split()[0] not in atla]
        s += ["sizeRecordWrite boyut_tam.pmb", "sizeRecordOnly on"]
        _metin_yaz(self.yeni / "boyut.cfg", "\n".join(s) + "\n")
        gunluk = self.yeni / "boyut_gunluk.txt"
        _sil(self.yeni / "boyut_tam.pmb")
        self.yaz("polyMesher: tek parça modelin boyut kaydı ...")
        try:
            rc, _ = surec.calistir(self.exe, ["boyut.cfg"], self.yeni, gunluk=gunluk, zaman_asimi=self.sec.get("zaman_asimi"), iptal=self.iptal())
            if rc != 0 or not surec.gunluk_sonucu(gunluk).startswith("size record written"):
                raise _boy.BoyutHatasi("boyut kaydı üretilemedi: " + (surec.gunluk_hatasi(gunluk) or f"çıkış {rc}"))
            self.boyut_bolgeleri_yaz(kesim, _boy.oku(self.yeni / "boyut_tam.pmb"))
        except (_boy.BoyutHatasi, surec.SurecHatasi) as e:
            self.boyut_temizle(kesim)
            self.uyari.append(f"bölgeden bağımsız boyut alanı kullanılamadı (bölgeler kendi boyutlarını hesaplar): {e}")
        finally:
            self.olc("boyut_kaydi", t)

    def rol_dosyalari(self, b, rol) -> list:
        return [(ad, ne, self.okunan_kayit(b, ad).name if ne == "oku" else f"{ad}.pmif") for ad, ne in rol]

    def bolge_cfg(self, b, rol):
        metin, uy = _kes.bolge_cfg_metni(self.cfg, b, self.rol_dosyalari(b, rol), self.boyut, kaynak_dizin=self.cfg_yolu.parent)
        for u in uy:
            if u not in self.uyari:
                self.uyari.append(u)
        ek = []
        if self.boyut_dosyasi(b).is_file():
            ek.append("sizeRecordRead boyut.pmb")
        ab = self.sec.get("arayuz_boyut")
        if ab and any(ne == "oku" for _, ne in rol):
            ek.append(f"interfaceSizing {ab}")
        if ek:
            sat = metin.rstrip("\n").split("\n")
            metin = "\n".join(sat[:-1] + ek + sat[-1:]) + "\n"      # 'output' son satır kalır
        return metin

    def bolge_izi(self, b, rol):
        pmif = {ad: self.bolge_dizini / dosya for ad, ne, dosya in self.rol_dosyalari(b, rol) if ne == "oku"}
        by = self.boyut_dosyasi(b)
        return _on.parmak_izi(self.exe, self.cekirdek, self.bolge_cfg(b, rol), b.imza(), pmif, boyut=by if by.is_file() else None)

    def degisenleri_bul(self, kesim) -> tuple:
        """Önceki bölgeli duruma göre yeniden ağlanması gereken bölgeler: ({sıra: neden}, roller)."""
        on = self.onceki
        n = kesim.plan.n_bolge
        self.boyut_tasinan(kesim)
        kay = {k["ad"]: k for k in on.get("bolgeler", [])}
        onceki_rol = [[tuple(x) for x in r] for r in on.get("roller", [])]
        if len(onceki_rol) != n or any(b.ad not in kay for b in kesim.bolgeler):
            return {b.sira: "önceki bölge kaydı yok" for b in kesim.bolgeler}, _bolge.roller(n, kesim.plan.tasarim)
        neden = {}
        for b in kesim.bolgeler:
            k = kay[b.ad]
            vaka = self.bolge_dizini / b.ad / "vaka"
            if _on.ag_izi(vaka) is None or _on.ag_izi(vaka) != k.get("ag_izi"):
                neden[b.sira] = "önbellekteki bölge ağı eksik ya da değişmiş"
                continue
            bozuk = [ad for ad, sha in (k.get("yazilan_pmif") or {}).items()
                     if not (self.bolge_dizini / f"{ad}.pmif").is_file() or surec.dosya_sha(self.bolge_dizini / f"{ad}.pmif") != sha]
            if bozuk:
                neden[b.sira] = f"yazdığı arayüz kaydı eksik ya da değişmiş ({', '.join(bozuk)})"
                continue
            f = _on.iz_farki(k.get("parmakizi"), self.bolge_izi(b, onceki_rol[b.sira]), self.sec["tolerans"])
            if f:
                neden[b.sira] = f
        if len(neden) >= n:
            return neden, _bolge.roller(n, kesim.plan.tasarim)
        return neden, _bolge.roller(n, kesim.plan.tasarim, set(neden), onceki_rol)

    def karar(self) -> dict:
        sec, on = self.sec, self.onceki
        if self.yz is None:
            raise _TamaDon(f"yüz imzaları alınamadı: {self.yz_hatasi}")
        if sec.get("zorla_tam"):
            raise _TamaDon("istek üzerine tam ağ")
        if self.cikis is None:
            raise _TamaDon("cfg'de 'output openfoam' yok")
        sabit = sec.get("sabit_duzlemler")
        if on is not None:
            try:
                import json
                self.onceki_yz = json.loads((self.durum / "geometri.yuzler.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                on = self.onceki = None
        if on is None and not sabit:
            raise _TamaDon("önceki ağ durumu yok (ilk ağ)")
        engel = _kes.on_kosullar(self.cfg, self.yz)
        if on is not None:
            eski_yama = {int(k): v for k, v in (on.get("yama") or {}).items()}
            self.fark = _fark.yuz_farki(self.onceki_yz, self.yz, eski_yama=eski_yama, yeni_yama=self.yama, tolerans=sec["tolerans"])
        kutu = self.fark["degisen_kutu"] if self.fark else None
        if on is None:
            if engel:
                raise _TamaDon("; ".join(engel))
            plan = self.sabit_plan()
            return {"kip": "bolgeli_ilk", "plan": plan, "kesim": self.kes(plan), "neden": "bölge kullanıcı tarafından sabitlendi", "hepsi": True}
        if on.get("kip") != "bolgeli":
            degisti = self.fark["geometri_degisti"]
            if not degisti and not sabit:
                f = _on.iz_farki(on.get("parmakizi"), self.tam_izi(), sec["tolerans"])
                if f is None and self.cikis is not None and _on.ag_izi(self.cikis) is not None and _on.ag_izi(self.cikis) == on.get("ag_izi") \
                        and str(self.cikis) == on.get("cikis"):
                    return {"kip": "ayni"}
                raise _TamaDon(f or "çıktı ağı yerinde değil ya da değişmiş")
            if engel:
                raise _TamaDon("; ".join(engel))
            plan = self.sabit_plan(kutu) if sabit else self.otomatik_plan(kutu)
            kesim = self.kes(plan)
            if degisti:
                self.kesit_denetle(plan, kesim)
            return {"kip": "bolgeli_ilk", "plan": plan, "kesim": kesim, "hepsi": True,
                    "neden": "önceki ağ tek parçaydı: tek seferlik bölgeli kuruluş" if degisti else "bölge kullanıcı tarafından sabitlendi"}
        # önceki durum bölgeli
        if engel:
            raise _TamaDon("; ".join(engel))
        plan = _bolge.BolgePlani.sozlukten(on["plan"])
        if sabit:
            sp = self.sabit_plan(kutu) if sabit.get("tasarim") is None else self.sabit_plan()
            ayni_plan = sp.eksen == plan.eksen and len(sp.konumlar) == len(plan.konumlar) and \
                all(abs(a - b) <= 1e-9 * max(1.0, abs(a)) for a, b in zip(sp.konumlar, plan.konumlar))
            if not ayni_plan:
                return {"kip": "bolgeli_ilk", "plan": sp, "kesim": self.kes(sp), "hepsi": True, "neden": "sabitlenen düzlemler değişti"}
        yeniden_sec = None
        if kutu is not None:
            mesafe = _bolge.duzlem_mesafesi(plan, kutu)
            pay_y = _bolge.pay_hesapla(self.cfg, self.yz["bbox"], sec["yerel_k"], 0.0)["pay"]
            if mesafe < 0:
                yeniden_sec = "değişiklik önceki kesim düzlemini kesiyor"
            elif mesafe < pay_y and not sabit:
                yeniden_sec = f"değişiklik kesim düzlemine {mesafe:.4g} uzaklıkta (en az {pay_y:.4g})"
            elif mesafe < pay_y:
                self.uyari.append(f"değişiklik sabitlenmiş kesim düzlemine {mesafe:.4g} uzaklıkta (önerilen en az {pay_y:.4g})")
        kesim = None
        if yeniden_sec is None:
            try:
                kesim = self.kes(plan)
            except _kes.KesimHatasi as e:
                yeniden_sec = f"önceki düzlemlerle kesim yapılamadı: {e}"
        if yeniden_sec is not None:
            if sabit:
                raise _TamaDon(yeniden_sec)
            plan = self.otomatik_plan(kutu)   # BolgeReddi -> tam
            kesim = self.kes(plan)
            self.kesit_denetle(plan, kesim)
            return {"kip": "bolgeli_ilk", "plan": plan, "kesim": kesim, "hepsi": True, "neden": yeniden_sec + ": bölgeler yeniden seçildi"}
        neden, rol = self.degisenleri_bul(kesim)
        if not neden:
            if _on.ag_izi(self.cikis) is not None and _on.ag_izi(self.cikis) == on.get("ag_izi") and str(self.cikis) == on.get("cikis"):
                return {"kip": "ayni"}
            return {"kip": "yerel", "plan": plan, "kesim": kesim, "degisen": {}, "roller": rol, "neden": "çıktı ağı yerinde değil: önbellekten yeniden birleştirildi"}
        if len(neden) >= plan.n_bolge:
            return {"kip": "bolgeli_ilk", "plan": plan, "kesim": kesim, "hepsi": True, "bolge_nedeni": neden,
                    "neden": "bütün bölgelerin parmak izi değişti (" + "; ".join(sorted(set(neden.values()))) + ")"}
        return {"kip": "yerel", "plan": plan, "kesim": kesim, "degisen": neden, "roller": rol, "neden": ""}

    def basarisiz_sakla(self) -> None:
        """Başarısız bölgeli koşunun dosyaları (cfg, günlük, .pmif) tanı için durum/basarisiz altında saklanır (yalnız sonuncusu)."""
        hedef = self.durum / "basarisiz"
        _sil(hedef)
        try:
            if self.bolge_dizini.is_dir():
                os.replace(self.bolge_dizini, hedef)
        except OSError:
            pass

    # ------------------------------------------------------------------ koşular
    def ag_kos(self, dizin: Path, cfg_adi: str, etiket: str) -> tuple:
        gunluk = dizin / "gunluk.txt"
        self.yaz(f"polyMesher: {etiket} ...")
        rc, sure = surec.calistir(self.exe, [cfg_adi], dizin, gunluk=gunluk, zaman_asimi=self.sec.get("zaman_asimi"), iptal=self.iptal())
        sonuc = surec.gunluk_sonucu(gunluk)
        if rc != 0 or not sonuc.startswith("mesh valid"):
            raise surec.SurecHatasi(f"{etiket}: polyMesher başarısız (çıkış {rc}): {sonuc or surec.gunluk_hatasi(gunluk)}")
        if "some cells exceed" in sonuc:
            self.uyari.append(f"{etiket}: ağ geçerli, bazı hücreler kalite sınırlarını aşıyor")
        self.yaz(f"polyMesher: {etiket} tamam ({sure:.1f} s): {sonuc}")
        return sure, sonuc

    def tam_kos(self) -> dict:
        _metin_yaz(self.yeni / "tam.cfg", self.tam_cfg_metni())
        _sil(self.yeni / "tam_vaka")
        t = time.monotonic()
        sure, sonuc = self.ag_kos(self.yeni, "tam.cfg", "tek parça ağ")
        self.olc("ag", t)
        t = time.monotonic()
        bilgi = {"sure_s": round(sure, 3), "sonuc": sonuc, "onceki_ag": None}
        n_h = None
        if self.cikis is not None:
            kaynak = self.yeni / "tam_vaka"
            if _on.ag_izi(kaynak) is None:
                raise surec.SurecHatasi("tek parça ağ: polyMesh dosyaları yazılmamış")
            eski = _polymesh_yer_ac(self.cikis, self.sec["onceki_sakla"])
            bilgi["onceki_ag"] = str(eski) if eski else None
            shutil.move(str(kaynak / "constant" / "polyMesh"), str(self.cikis / "constant" / "polyMesh"))
            for p in kaynak.iterdir():
                if p.is_file():
                    _sil(self.cikis / p.name)
                    shutil.move(str(p), str(self.cikis / p.name))
            own = _pm.etiket_listesi_oku(self.cikis / "constant" / "polyMesh" / "owner")
            n_h = int(own.max()) + 1 if len(own) else 0
            self.esleme_yaz(np.full(n_h, -1, np.int64), n_h, ikili=True)
        if self.cikis_fluent is not None and (self.yeni / "tam.msh").is_file():
            self.cikis_fluent.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(self.yeni / "tam.msh"), str(self.cikis_fluent))
        self.olc("yazma", t)
        bilgi["hucre"] = n_h
        # durum
        _sil(self.bolge_dizini)
        _sil(self.durum / "boyut.pmb")
        if self.yz is None:   # imza yok: sonraki koşu karşılaştırma yapamaz, eski durum da geçersiz
            _sil(self.durum / "durum.json")
            return bilgi
        shutil.copyfile(self.yeni / "geometri.step", self.durum / "geometri.step")
        shutil.copyfile(self.yeni / "geometri.yuzler.json", self.durum / "geometri.yuzler.json")
        _on.durum_yaz(self.durum, {"kip": "tam", "parmakizi": self.tam_izi(), "yama": {str(k): v for k, v in self.yama.items()},
                                   "cikis": str(self.cikis) if self.cikis else None, "ag_izi": _on.ag_izi(self.cikis) if self.cikis else None,
                                   "hucre": n_h, "cfg": str(self.cfg_yolu), "zaman": time.strftime("%Y-%m-%dT%H:%M:%S")})
        return bilgi

    def esleme_yaz(self, esleme: np.ndarray, n_hucre: int, ikili: bool) -> None:
        pm = self.cikis / "constant" / "polyMesh"
        _pm.etiket_listesi_yaz(pm / ESLESME_DOSYASI, esleme, nesne=ESLESME_DOSYASI, ikili=ikili,
                               not_="pmyerel: yeni hucre -> onceki birlesik agdaki hucre (-1: yeniden aglandi)")
        _pm.hucre_bolgesi_yaz(pm / "cellZones", {BOLGE_ADI: np.flatnonzero(esleme < 0)})

    def bolgeli_kos(self, kr: dict) -> dict:
        plan, kesim = kr["plan"], kr["kesim"]
        n = plan.n_bolge
        on = self.onceki if (self.onceki and self.onceki.get("kip") == "bolgeli") else None
        hepsi = bool(kr.get("hepsi"))
        if hepsi:
            rol = _bolge.roller(n, plan.tasarim)
            aglanacak = {b.sira: (kr.get("bolge_nedeni") or {}).get(b.sira, kr.get("neden") or "ilk bölgeli ağ") for b in kesim.bolgeler}
            _sil(self.bolge_dizini)
            self.boyut_uret(kesim)
        else:
            rol, aglanacak = kr["roller"], dict(kr["degisen"])
        self.bolge_dizini.mkdir(parents=True, exist_ok=True)
        kay_eski = {k["ad"]: k for k in (on.get("bolgeler", []) if on else [])}
        kayit = {}
        sira = _bolge.ag_sirasi(rol, aglanacak)
        for r in sira:
            b = kesim.bolgeler[r]
            d = self.bolge_dizini / b.ad
            _sil(d)
            d.mkdir(parents=True)
            for ad, ne in rol[r]:
                if ne == "yaz":
                    for uz in (".pmif", ".ayna.pmif", ".ayna.sha"):
                        _sil(self.bolge_dizini / f"{ad}{uz}")
                elif not (self.bolge_dizini / f"{ad}.pmif").is_file():
                    raise surec.SurecHatasi(f"bölge {b.ad}: okunacak arayüz kaydı yok ({ad}.pmif)")
            shutil.copyfile(b.step, d / "bolge.step")
            if self.boyut_dosyasi(b).is_file():
                shutil.copyfile(self.boyut_dosyasi(b), d / "boyut.pmb")
            metin = self.bolge_cfg(b, rol[r])
            _metin_yaz(d / "bolge.cfg", metin)
            t = time.monotonic()
            sure, sonuc = self.ag_kos(d, "bolge.cfg", f"bölge {b.ad} ({'tasarım bölgesi' if r == plan.tasarim else 'sabit bölge'})")
            self.olc("ag", t)
            art = self.artefakt_denetle(d / "vaka", b.ad)
            iz = self.bolge_izi(b, rol[r])
            _on.json_yaz(d / "parmakizi.json", iz)
            kayit[b.ad] = {"ad": b.ad, "parmakizi": iz, "ag_izi": _on.ag_izi(d / "vaka"), "hucre": int(art.get("n_cells", 0)),
                           "yazilan_pmif": {ad: surec.dosya_sha(self.bolge_dizini / f"{ad}.pmif") for ad, ne in rol[r] if ne == "yaz"},
                           "sure_s": round(sure, 3), "sonuc": sonuc}
        for b in kesim.bolgeler:
            if b.sira not in aglanacak:
                kayit[b.ad] = dict(kay_eski[b.ad])
        # birleştirme sırası: korunan bölgeler önceki sırayla, sonra yeniden ağlananlar (korunan hücrelerin numarası kaymasın)
        onceki_sira = [a for a in (on.get("birlesik", {}).get("sira", []) if on else []) if a in kayit]
        sira_no = {b.ad: b.sira for b in kesim.bolgeler}
        korunan = [a for a in onceki_sira if sira_no[a] not in aglanacak]
        korunan += [b.ad for b in kesim.bolgeler if b.sira not in aglanacak and b.ad not in korunan]
        yeni_sira = korunan + [b.ad for b in kesim.bolgeler if b.sira in aglanacak]
        t = time.monotonic()
        aglar = [_pm.oku(self.bolge_dizini / ad / "vaka") for ad in yeni_sira]
        yer = {ad: i for i, ad in enumerate(yeni_sira)}
        arayuzler = [_bir.Arayuz(f"arayuz_{j + 1}", yer[f"b{j + 1}"], yer[f"b{j + 2}"]) for j in range(n - 1)]
        M, bb = _bir.birlestir(aglar, arayuzler, bicim=self.sec.get("bicim"))
        del aglar
        self.olc("birlestirme", t)
        t = time.monotonic()
        dn = None
        ar_hucre = bb.pop("arayuz_hucreleri")
        if self.sec["denetim"]:
            dn = _den.denetle(M, kenar_hucreleri=None if self.sec["denetim"] == "tam" else ar_hucre,
                              max_non_ortho=self.cfg.sayi("maxNonOrtho", 70.0), max_carpiklik=self.cfg.sayi("maxSkewness", 4.0))
            if not dn["gecerli"]:
                raise _bir.BirlestirmeHatasi("birleşik ağ denetimi başarısız: " + "; ".join(dn["hatalar"][:4]))
            self.uyari += [u for u in dn["uyarilar"]]
        self.olc("denetim", t)
        # hücre eşlemesi (önceki birleşik ağa göre)
        esleme = np.full(M.n_hucre, -1, np.int64)
        ofs = dict(zip(yeni_sira, bb["hucre_ofsetleri"]))
        eski_ofs = {}
        if on and not hepsi:
            o = 0
            for ad in on.get("birlesik", {}).get("sira", []):
                eski_ofs[ad] = o
                o += int(kay_eski[ad]["hucre"])
            for ad in korunan:
                nh = int(kayit[ad]["hucre"])
                esleme[ofs[ad]:ofs[ad] + nh] = eski_ofs[ad] + np.arange(nh, dtype=np.int64)
        t = time.monotonic()
        eski_ag = _polymesh_yer_ac(self.cikis, self.sec["onceki_sakla"])
        for ad in _TEK_PARCA_KAYITLARI:   # tek parça koşudan kalan kayıtlar birleşik ağı anlatmaz
            _sil(self.cikis / ad)
        _pm.yaz(self.cikis, M)
        self.esleme_yaz(esleme, M.n_hucre, ikili=M.bicim != "ascii")
        self.olc("yazma", t)
        # durum
        shutil.copyfile(self.yeni / "geometri.step", self.durum / "geometri.step")
        shutil.copyfile(self.yeni / "geometri.yuzler.json", self.durum / "geometri.yuzler.json")
        if self.boyut_kaydi is not None:
            _boy.yaz(self.durum / "boyut.pmb", self.boyut_kaydi)
        else:
            _sil(self.durum / "boyut.pmb")
        _on.durum_yaz(self.durum, {"kip": "bolgeli", "plan": plan.sozluk(), "roller": rol, "yama": {str(k): v for k, v in self.yama.items()},
                                   "bolgeler": [kayit[b.ad] for b in kesim.bolgeler], "birlesik": {"sira": yeni_sira, "hucre": M.n_hucre},
                                   "cikis": str(self.cikis), "ag_izi": _on.ag_izi(self.cikis), "cfg": str(self.cfg_yolu),
                                   "zaman": time.strftime("%Y-%m-%dT%H:%M:%S")})
        bolge_ozet = []
        for b in kesim.bolgeler:
            yeniden = b.sira in aglanacak
            bolge_ozet.append({"ad": b.ad, "tasarim_bolgesi": b.sira == plan.tasarim, "yeniden_kullanildi": not yeniden,
                               "neden": aglanacak.get(b.sira, "parmak izi değişmedi"), "hucre": int(kayit[b.ad]["hucre"]),
                               "ofset": int(ofs[b.ad]), "sure_s": kayit[b.ad].get("sure_s") if yeniden else 0.0,
                               "aralik": list(plan.aralik(b.sira, (self.yz["bbox"][plan.eksen], self.yz["bbox"][plan.eksen + 3]))),
                               "roller": [list(x) for x in rol[b.sira]]})
        n_kor = int((esleme >= 0).sum())
        return {"hucre": M.n_hucre, "korunan": n_kor, "yeni": M.n_hucre - n_kor, "bolgeler": bolge_ozet, "denetim": dn,
                "birlestirme": bb, "onceki_ag": str(eski_ag) if eski_ag else None, "ozet": M.ozet()}

    def artefakt_denetle(self, vaka: Path, ad: str) -> dict:
        import json
        try:
            a = json.loads((vaka / "bolge_artefakt.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise surec.SurecHatasi(f"bölge {ad}: bolge_artefakt.json okunamadı ({e})") from e
        if not a.get("valid"):
            raise surec.SurecHatasi(f"bölge {ad}: bölge ağı geçersiz")
        for i in a.get("interfaces", []):
            if i.get("role") == "read":
                if not i.get("conformal", False):
                    raise surec.SurecHatasi(f"bölge {ad}: arayüz {i.get('patch')} uyumlu değil")
                if int(i.get("snapped_points", 0)) > 0:
                    self.uyari.append(f"bölge {ad}: arayüz {i.get('patch')} üzerinde {i['snapped_points']} nokta kayda oturtuldu (bit-aynılık snap ile)")
        return a


def calistir(exe, cfg, durum, *, step=None, cikis=None, sabit_duzlemler: dict | None = None, eksenler=None, k: float = 2.0,
             yerel_k: float = 1.0, ek_pay: float = 0.0, en_cok_oran: float = 0.6, tolerans: float = _fark.VARSAYILAN_TOLERANS,
             zorla_tam: bool = False, onceki_sakla: bool = True, denetim="arayuz", bicim: str | None = None, cekirdek: str | None = None,
             zaman_asimi: float | None = None, gunluk=None, iptal=None, boyut: bool = True, arayuz_boyut: str | None = None) -> dict:
    """Tek çağrı: yeni cfg + yeni STEP -> güncel ağ (tam / bölgeli / yerel).

    exe              polyMesher yürütülebilir dosyası (--faces-json / --split kipleri olan sürüm)
    cfg              ağ ayar dosyası; `geometry` ve `output openfoam` satırları cfg dizinine göre çözülür
    durum            durum / önbellek dizini (yoksa oluşturulur): önceki STEP, yüz imzaları, bölge ağları, .pmif kayıtları
    step, cikis      cfg'deki geometry / output openfoam yerine kullanılacak yollar
    sabit_duzlemler  {"eksen": "x"|"y"|"z", "konumlar": [..], "tasarim": sıra | None}: kullanıcının sabitlediği bölge
    eksenler         otomatik seçimde denenecek eksenler (vars. üçü de; periyodiklik ayrıca kısıtlar)
    k, ek_pay        ilk kuruluşta pay = k x en büyük hücre boyu + sınır tabakası kalınlığı + ek_pay
    yerel_k          sonraki koşularda değişikliğin düzleme en az yakınlığı (aynı formül); altındaysa bölgeler yeniden seçilir
    en_cok_oran      tasarım bölgesinin eksen boyunca en büyük payı (üstü: tam ağ)
    onceki_sakla     üzerine yazılan ağ constant/polyMesh.onceki olarak saklanır (çözücünün alan aktarması için)
    denetim          birleşik ağın bağımsız denetimi: "arayuz" (vars.: bütün ağda sıra / yama / kapalılık / hacim / kalite,
                     kenar-yüz topolojisi yalnız arayüze komşu hücrelerde), "tam" (kenar-yüz topolojisi bütün hücrelerde),
                     False (denetim yok)
    boyut            True (vars.): bölgelerin yüz boyları ve dış boyut kaynakları tek parça modelin kaydından (boyut.py); False ya da
                     PMYEREL_BOYUT=0: her bölge boyutunu kendi parçasından hesaplar (eski davranış)
    arayuz_boyut     None (polyMesher varsayılanı: off) | "on" | "buffer" | "off": okuyan bölgenin cfg'sine `interfaceSizing` yazılır
                     (dondurulmuş arayüzün gerçek kenar boyları boyut kaynağı; buffer = tampon halka; docs/yerel_yeniden_ag.md 2.7)
    gunluk(str)      ilerleme satırları; iptal() -> True: koşu durdurulur (IptalEdildi)
    Dönüş: sonuç sözlüğü (durum, kip, yerel, neden, uyarilar, hucre, bolgeler, plan, fark, sureler, cikis, ozet)."""
    sec = {"sabit_duzlemler": sabit_duzlemler, "eksenler": eksenler, "k": k, "yerel_k": yerel_k, "ek_pay": ek_pay, "en_cok_oran": en_cok_oran,
           "tolerans": tolerans, "zorla_tam": zorla_tam, "onceki_sakla": onceki_sakla, "denetim": denetim, "bicim": bicim, "cekirdek": cekirdek,
           "zaman_asimi": zaman_asimi, "gunluk": gunluk, "iptal": iptal, "boyut": boyut, "arayuz_boyut": arayuz_boyut}
    t0 = time.monotonic()
    sonuc = {"sema": YEREL_SEMASI, "durum": "hata", "kip": None, "yerel": "hayir", "neden": [], "uyarilar": [], "cikis": None}
    try:
        K = _Kosu(exe, cfg, durum, step, cikis, sec)
    except _cfg.CfgHatasi as e:
        sonuc["neden"].append(str(e))
        sonuc["ozet"] = f"durum=hata neden={e}"
        return sonuc
    sonuc["cikis"] = str(K.cikis) if K.cikis else None
    kr, ag = None, None
    try:
        try:
            K.hazirla()
            kr = K.karar()
        except (_TamaDon, _bolge.BolgeReddi, _kes.KesimHatasi, _cfg.CfgHatasi) as e:
            K.neden.append(str(e))
            kr = {"kip": "tam"}
        except surec.IptalEdildi:
            raise
        except Exception as e:  # noqa: BLE001 - karar aşamasındaki her hata: nedeniyle tam ağ (eski ağ sessizce kalmaz)
            K.neden.append(f"yerel karar aşaması başarısız ({type(e).__name__}: {e})")
            kr = {"kip": "tam"}
        if kr["kip"] == "ayni":
            sonuc.update(durum="tamam", kip="ayni", yerel="evet", neden=["geometri, ayarlar ve program değişmedi: ağ yeniden üretilmedi"])
        else:
            if kr["kip"] in ("bolgeli_ilk", "yerel"):
                if kr.get("neden"):
                    K.neden.append(kr["neden"])
                try:
                    K.yaz(f"kip: {kr['kip']} ({kr['plan'].aciklama})")
                    ag = K.bolgeli_kos(kr)
                    sonuc.update(durum="tamam", kip=kr["kip"], yerel="evet" if kr["kip"] == "yerel" else "hayir")
                except surec.IptalEdildi:
                    raise
                except Exception as e:  # noqa: BLE001 - polyMesher / birleştirme / denetim / beklenmeyen hata: tam ağ
                    ad = "" if isinstance(e, (surec.SurecHatasi, _bir.BirlestirmeHatasi, _pm.PolyMeshHatasi, _bolge.BolgeReddi, _kes.KesimHatasi)) \
                        else f"{type(e).__name__}: "
                    K.neden.append(f"bölgeli ağ başarısız, tam ağa dönüldü: {ad}{e}")
                    K.basarisiz_sakla()
                    kr = dict(kr, kip="tam", basarisiz=True)
                    ag = None
            if kr["kip"] == "tam":
                K.yaz("kip: tam (" + "; ".join(K.neden) + ")")
                tam = K.tam_kos()
                sonuc.update(durum="tamam", kip="tam", yerel="hayir")
                ag = {"hucre": tam["hucre"], "korunan": 0, "yeni": tam["hucre"], "bolgeler": [], "denetim": None, "onceki_ag": tam["onceki_ag"]}
    except surec.IptalEdildi:
        sonuc.update(durum="iptal", neden=K.neden + ["iptal edildi"])
        sonuc["ozet"] = "durum=iptal"
        return sonuc
    except (surec.SurecHatasi, _pm.PolyMeshHatasi, OSError) as e:
        K.neden.append(str(e))
        sonuc.update(durum="hata", kip=kr["kip"] if kr else None)
    K.sure["toplam"] = round(time.monotonic() - t0, 3)
    if sonuc["kip"] != "ayni":
        sonuc["neden"] = K.neden
    sonuc["uyarilar"] = K.uyari
    sonuc["sureler"] = K.sure
    if K.fark is not None:
        f = K.fark
        sonuc["fark"] = {"ayni": len(f["ayni"]), "degisen": [[d["eski"], d["yeni"]] for d in f["degisen"]], "eklenen": f["eklenen"],
                         "silinen": f["silinen"], "degisen_kutu": f["degisen_kutu"], "yama_degisti": f["yama_degisti"]}
    if kr and kr.get("plan") is not None and sonuc["kip"] in ("bolgeli_ilk", "yerel"):
        sonuc["plan"] = kr["plan"].sozluk()
        sonuc["kesim_duzlemleri"] = kr["plan"].duzlemler()
    if ag is not None:
        sonuc["hucre"] = {"toplam": ag["hucre"], "korunan": ag["korunan"], "yeni": ag["yeni"]}
        sonuc["bolgeler"] = ag["bolgeler"]
        sonuc["onceki_ag"] = ag.get("onceki_ag")
        if ag.get("denetim"):
            sonuc["denetim"] = ag["denetim"]
    sonuc["ozet"] = "durum=%s kip=%s yerel=%s" % (sonuc["durum"], sonuc["kip"], sonuc["yerel"]) + \
        ((" neden=" + " | ".join(sonuc["neden"])) if sonuc["neden"] else "")
    if sonuc["durum"] == "tamam" and sonuc["kip"] != "ayni" and K.cikis is not None:
        kayit = dict(sonuc)
        kayit.update(hucre_eslesme=f"constant/polyMesh/{ESLESME_DOSYASI}", hucre_bolgesi=BOLGE_ADI, zaman=time.strftime("%Y-%m-%dT%H:%M:%S"))
        _on.json_yaz(K.cikis / "yerel_yeniden_ag.json", kayit)
    return sonuc
