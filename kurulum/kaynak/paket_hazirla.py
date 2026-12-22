"""Cihazda calisir: kurulum paketi icin bilesenleri secip tar.gz parcalarina koyar (stdlib).
Kullanim: python3 paket_hazirla.py <ANSYS_WORKBENCH koku> <clang64 koku> <cikti klasoru>
"""
import fnmatch
import os
import struct
import sys
import tarfile
from pathlib import Path

KOK, CLANG, CIKTI = (Path(a) for a in sys.argv[1:4])
GRUP = sys.argv[4]
CIKTI.mkdir(parents=True, exist_ok=True)

GENEL_DISLA = ["__pycache__", ".pytest_cache", ".git", ".venv", "*.pyc", "*.pyo", ".mypy_cache"]


def dislanir(rel: str, ek=()):
    parcalar = rel.replace("\\", "/").split("/")
    for desen in list(GENEL_DISLA) + list(ek):
        if any(fnmatch.fnmatch(p, desen) for p in parcalar) or fnmatch.fnmatch(rel, desen):
            return True
    return False


def topla(taban: Path, ek_disla=(), en_buyuk=None, uzantilar=None):
    for p in sorted(taban.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(KOK).as_posix()
        if dislanir(p.relative_to(taban).as_posix(), ek_disla):
            continue
        if en_buyuk and p.stat().st_size > en_buyuk:
            continue
        if uzantilar and p.suffix.lower() not in uzantilar:
            continue
        yield p, rel


# ---------------------------------------------------------------- PE ithalat okuyucu (persistCAD DLL kapanisi)
def pe_ithalatlari(yol: Path):
    try:
        b = yol.read_bytes()
        pe = struct.unpack_from("<I", b, 0x3C)[0]
        if b[pe:pe + 4] != b"PE\0\0":
            return []
        nsec = struct.unpack_from("<H", b, pe + 6)[0]
        optsz = struct.unpack_from("<H", b, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", b, opt)[0]
        dd = opt + (112 if magic == 0x20B else 96)
        imp_rva = struct.unpack_from("<I", b, dd + 8)[0]
        secs = []
        so = opt + optsz
        for i in range(nsec):
            o = so + 40 * i
            vsz, va, rsz, rptr = struct.unpack_from("<IIII", b, o + 8)
            secs.append((va, max(vsz, rsz), rptr))

        def r2o(rva):
            for va, sz, rp in secs:
                if va <= rva < va + sz:
                    return rva - va + rp
            return None

        o = r2o(imp_rva)
        adlar = []
        while o is not None:
            ilt, _, _, name_rva, iat = struct.unpack_from("<IIIII", b, o)
            if name_rva == 0:
                break
            no = r2o(name_rva)
            ad = b[no:b.index(b"\0", no)].decode("ascii", "replace")
            adlar.append(ad)
            o += 20
        return adlar
    except Exception:  # noqa: BLE001
        return []


def persistcad_kapanisi():
    bindir = KOK / "bilesenler/persistcad/bin"
    src = CLANG / "bin"
    mevcut = {p.name.lower(): p for p in src.glob("*.dll")}
    eklenti_kok = CLANG / "share/qt6/plugins"
    secilen = {}
    eklentiler = []
    for alt, desen in (("platforms", "qwindows.dll"), ("styles", "*.dll"), ("imageformats", "*.dll"),
                       ("iconengines", "*.dll"), ("tls", "*.dll")):
        for p in (eklenti_kok / alt).glob(desen):
            eklentiler.append((p, f"bilesenler/persistcad/bin/{alt}/{p.name}"))
    yapilacak = list(bindir.glob("*.exe")) + [p for p, _ in eklentiler]
    goruldu = set()
    while yapilacak:
        f = yapilacak.pop()
        for d in pe_ithalatlari(f):
            k = d.lower()
            if k in goruldu:
                continue
            goruldu.add(k)
            if k in mevcut and not (bindir / mevcut[k].name).exists():
                secilen[k] = mevcut[k]
                yapilacak.append(mevcut[k])
    eksik = sorted(k for k in goruldu if k not in mevcut and not (bindir / k).exists())
    print(f"persistCAD: {len(secilen)} DLL + {len(eklentiler)} Qt eklentisi; sistem/eksik: {' '.join(eksik)}")
    for k, p in sorted(secilen.items()):
        yield p, f"bilesenler/persistcad/bin/{p.name}"
    yield from eklentiler


# ---------------------------------------------------------------- secimler
def kaynak():
    for ad in ["run_workbench.py", "README.md", "ornek_boru_calistir.bat", "ornek_swirler_calistir.bat",
               "requirements.txt", "requirements-foamstudio.txt", "requirements-swirler.txt"]:
        p = KOK / ad
        if p.exists():
            yield p, ad
    for d in ["workbench", "docs"]:
        yield from topla(KOK / d)
    yield from topla(KOK / "mcp_servers", ek_disla=["tests", "*.bak"])
    yield from topla(KOK / "ornekler", en_buyuk=8_000_000,
                     uzantilar={".md", ".pcad", ".wbpj", ".py", ".png", ".csv", ".step", ".stp", ".json", ".txt", ".cfg", ".mitcad", ".bat"},
                     ek_disla=["*_files", "foamCase*", "processor*", "postProcessing", "polyMesh", "_sonuc", "sonuc*", "calisma*", "*.wbpj.bak*"])
    p = KOK / "kurulum/kaynak/wb.ico"
    yield p, "wb.ico"


def grup_oscar():
    b = KOK / "bilesenler"
    for ad in ["OKUBENI.md", "bilesenleri_guncelle.bat"]:
        yield b / ad, f"bilesenler/{ad}"
    # etkin çözücü; yoksa kurulum çözücüsüz kalır (oscar ve oscar_private emekli: yalnız eski projeler için)
    if not (b / "mihad_corrected/openfoam/bin/reactingFGMFoam.exe").is_file():
        sys.exit("bilesenler/mihad_corrected eksik: MiHAD Corrected ikilileri olmadan paket hazırlanmaz")
    yield from topla(b / "mihad_corrected", ek_disla=["backup", "_yedek_*"])
    yield from topla(b / "oscar")
    yield from topla(b / "oscar_private")
    yield from topla(b / "swirler", ek_disla=["_yedek_*"])


def grup_persistcad():
    yield from topla(KOK / "bilesenler" / "persistcad", ek_disla=["build-clang64", "logs"])


def grup_polymesher():
    pm = KOK / "bilesenler" / "polymesher"
    for p in sorted(pm.iterdir()):
        if p.is_file() and not dislanir(p.name, ["polyMesher_v33.4_yedek.exe", "*.log", "*.bak"]):
            yield p, f"bilesenler/polymesher/{p.name}"
    for alt in ["pmgui", "scdoc_cad", "tools", "docs", "run", "bench", "tests"]:
        if (pm / alt).exists():
            yield from topla(pm / alt, ek_disla=["*Case", "foamCase*", "_sonuc", "*.msh", "*.vtk"])
    yield from topla(pm / "ornek", en_buyuk=12_000_000, uzantilar={".step", ".stp", ".cfg", ".md", ".txt"},
                     ek_disla=["*_polyMesher", "foamCase*", "SSAM_Gen5", "CRM_v31"])


def grup_mitcad():
    m = KOK / "bilesenler" / "mitcad"
    for p in sorted(m.iterdir()):
        if p.is_file() and p.suffix.lower() in {".bat", ".md"} and not p.name.endswith(".yedek"):
            yield p, f"bilesenler/mitcad/{p.name}"
    yield from topla(m / "uygulama")


def yaz(ad, akim, parca_mb=380):
    """tar.gz yazar; parca_mb'i asinca yeni parcaya gecer (her parca kendi basina acilabilir)."""
    no, boy, tf, sayi, toplam = 0, 0, None, 0, 0
    sinir = parca_mb * 1024 * 1024  # sikistirilmamis boy: sikismayan veride de parca <= parca_mb
    for p, rel in akim:
        if tf is None or boy > sinir:
            if tf:
                tf.close()
            tf = tarfile.open(CIKTI / f"{ad}_{no:02d}.tgz", "w:gz", compresslevel=1)
            no, boy = no + 1, 0
        tf.add(p, arcname=rel, recursive=False)
        sz = p.stat().st_size
        boy += sz
        toplam += sz
        sayi += 1
    if tf:
        tf.close()
    print(f"{ad}: {sayi} dosya, {toplam / 1e6:.0f} MB, {no} parca")


GRUPLAR = {"kaynak": kaynak, "oscar": grup_oscar, "persistcad": grup_persistcad, "polymesher": grup_polymesher,
           "mitcad": grup_mitcad, "persistcad_dll": persistcad_kapanisi}
yaz(GRUP, GRUPLAR[GRUP]())
for f in sorted(CIKTI.glob(GRUP + "_*.tgz")):
    print(f.name, round(f.stat().st_size / 1e6, 1), "MB")
