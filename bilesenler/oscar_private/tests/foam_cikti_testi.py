#!/usr/bin/env python3
"""OSCAR Private — OpenFOAM biçiminde alan çıktısı testi (İP-F1, vaka anahtarı output.foam).

Kullanım:
    python3 -B tests/foam_cikti_testi.py <cozucu_yolu> [calisma_dizini] [--openfoam <bashrc>] [--vtk-yok]

  cozucu_yolu     derlenmiş oscar_private (Linux) — Windows .exe için de çalışır (Windows'ta python ile)
  calisma_dizini  test vakalarının kurulduğu dizin (varsayılan $HOME/op_runs_foam; OP/ DIŞINDA olmalı, silinip kurulur)
  --openfoam B    OpenFOAM bashrc yolu (varsayılan /usr/share/openfoam/etc/bashrc; yoksa OpenFOAM adımı ATLANDI)
  --vtk-yok       pyvista/vtk OpenFOAM okuyucu adımını atla

Her senaryoda: kutu ağı --write-mesh ile <vaka>/constant/polyMesh'e yazılır, boundary'ye 0 yüzlü bir yama
('bos') eklenir, 0/ (uniform alanlar), system/ (controlDict functions bloğu YOK, fvSchemes, fvSolution) ve
case.foam kurulur; vaka JSON'u polyMesh'i okuyacak biçimde koşulur.

Denetimler:
  F1  <N>/ dizini oluştu, N = summary.iterations; beklenen alan dosyaları var (U p [k omega nut] [T] yPlus [wallHeatFlux])
  F2  FoamFile başlığı: format, (binary ise) arch "LSB;label=32;scalar=64", class, location "N", object; dimensions
  F3  bağımsız okuyucu: iç alan = result.vtu hücre değerleri (ascii 1e-7 bağıl, binary birebir); p kinematik = p/rho,
      absolute = p + operating_pressure
  F4  boundaryField: yama adları/sırası polyMesh/boundary ile aynı; empty -> 'empty', symmetryPlane -> 'symmetryPlane'
      (değersiz), diğerleri calculated + gerçek yüz değerleri = boundary.vtp (U, p, T, k-ω yok); duvarda U = 0,
      girişte uygulanan hız; wallHeatFlux duvarda = vtp, diğer yamalarda 0; yPlus türbülanslıda = vtp yPlus,
      laminerde = y·sqrt(|tau_w|/rho)/nu (vtp kayma gerilmesinden); 0 yüzlü yama 0() olarak okunur
  F5  0/ dizini değişmedi (içerik özeti aynı)
  F6  pyvista/vtk OpenFOAMReader: 0 ve N zamanları görünür; N'de iç alan U = result.vtu; sınır blokları okunur
  F7  (OpenFOAM varsa) foamToVTK -latestTime başarılı ve U = result.vtu; postProcess -func
      "patchAverage(name=outlet,p)" -latestTime değeri = alan ağırlıklı yüz ortalaması
  F8  anahtar yokken N/ yazılmaz ve result.vtu birebir aynı (çözüm etkilenmez)
  F9  vaka kökünde 0/ yoksa yazılmaz, summary.warnings içinde uyarı
  F10 kutu ağı + output.foam.case_dir ile yazım
  F11 geçersiz output.foam.format -> çıkış kodu 1
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vturead  # noqa: E402

SONUC = []


def kayit(senaryo, ad, gecti, ayrinti=""):
    SONUC.append((senaryo, ad, bool(gecti), ayrinti))
    print(f"  [{'GEÇTI' if gecti else 'KALDI'}] {senaryo:14s} {ad}" + (f"  ({ayrinti})" if ayrinti else ""), flush=True)


# ------------------------------------------------------------------------------------------- vaka kurulumu
def kutu(turb):
    return {"type": "box", "n": [30, 8, 1], "min": [0, 0, 0], "max": [0.3, 0.02, 0.002],
            "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "heated", "ymax": "top",
                      "zmin": "frontBack", "zmax": "frontBack"},
            "types": {"heated": "wall", "top": "symmetryPlane", "frontBack": "empty"}}


def vaka_json(turb, foam, mesh=None, iterations=120):
    j = {"schema": "oscar-private-case/1",
         "mesh": mesh or {"type": "polyMesh", "path": "constant/polyMesh"},
         "physics": {"flow": True, "energy": True, "turbulence": "k-omega-sst" if turb else "laminar"},
         "fluid": {"rho": 1.2, "mu": 1.8e-05, "cp": 1006.0, "k": 0.026} if turb else
                  {"rho": 1.0, "mu": 0.001, "cp": 1000.0, "k": 0.6},
         "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 5.0 if turb else 0.05,
                                  "temperature": 300},
                        "outlet": {"type": "pressure-outlet", "pressure": 0, "temperature": 300},
                        "heated": {"type": "wall", "thermal": "heat-flux", "heat_flux": 2000}},
         "initial": {"velocity": [5.0 if turb else 0.05, 0, 0], "temperature": 300},
         "control": {"iterations": iterations, "log_interval": 1000},
         "output": {"dir": "results"}}
    if turb:
        j["turbulence"] = {"intensity": 0.05, "length_scale": 0.002}
    if foam is not None:
        j["output"]["foam"] = foam
    return j


def calistir(cozucu, args, cwd):
    r = subprocess.run([cozucu] + args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return r.returncode, r.stdout.decode("utf-8", "replace")


def patch_listesi(boundary_file):
    """polyMesh/boundary (ascii, OSCAR yazıcısı) -> [(ad, tip, nFaces, startFace)]"""
    txt = open(boundary_file).read()
    govde = txt[txt.index("(", txt.index("}")) + 1:txt.rindex(")")]
    out, i = [], 0
    toks = govde.replace("{", " { ").replace("}", " } ").replace(";", " ; ").split()
    while i < len(toks):
        ad = toks[i]
        i += 2   # ad {
        d = {}
        while toks[i] != "}":
            k = toks[i]
            v = []
            i += 1
            while toks[i] != ";":
                v.append(toks[i])
                i += 1
            d[k] = " ".join(v)
            i += 1
        i += 1
        out.append((ad, d["type"], int(d["nFaces"]), int(d["startFace"])))
    return out


def sifir_yuzlu_yama_ekle(boundary_file):
    txt = open(boundary_file).read()
    p = patch_listesi(boundary_file)
    nf = p[-1][3] + p[-1][2]
    bas = txt.index("(", txt.index("}"))
    sayi_bas = txt.rindex("\n", 0, bas - 1) + 1
    yeni = (txt[:sayi_bas] + f"{len(p) + 1}\n" + txt[bas:txt.rindex(")")] +
            f"    bos\n    {{\n        type            patch;\n        nFaces          0;\n"
            f"        startFace       {nf};\n    }}\n)\n")
    open(boundary_file, "w").write(yeni)


def sifir_dizini_yaz(kok, patches, turb):
    d = os.path.join(kok, "0")
    os.makedirs(d, exist_ok=True)
    alanlar = [("U", "volVectorField", "[0 1 -1 0 0 0 0]", "(0 0 0)"), ("p", "volScalarField", "[0 2 -2 0 0 0 0]", "0"),
               ("T", "volScalarField", "[0 0 0 1 0 0 0]", "300")]
    if turb:
        alanlar += [("k", "volScalarField", "[0 2 -2 0 0 0 0]", "0.1"),
                    ("omega", "volScalarField", "[0 0 -1 0 0 0 0]", "100"),
                    ("nut", "volScalarField", "[0 2 -1 0 0 0 0]", "0")]
    for ad, cls, dim, val in alanlar:
        s = [f'FoamFile\n{{\n    version 2.0;\n    format ascii;\n    class {cls};\n    location "0";\n'
             f'    object {ad};\n}}\ndimensions {dim};\ninternalField uniform {val};\nboundaryField\n{{\n']
        for (pn, pt, _, _) in patches:
            if pt in ("empty", "symmetryPlane", "symmetry"):
                s.append(f"    {pn} {{ type {pt}; }}\n")
            else:
                s.append(f"    {pn} {{ type calculated; value uniform {val}; }}\n")
        s.append("}\n")
        open(os.path.join(d, ad), "w").write("".join(s))


def system_yaz(kok):
    d = os.path.join(kok, "system")
    os.makedirs(d, exist_ok=True)
    h = 'FoamFile\n{{\n    version 2.0;\n    format ascii;\n    class dictionary;\n    location "system";\n' \
        '    object {};\n}}\n'
    open(os.path.join(d, "controlDict"), "w").write(
        h.format("controlDict") + "application simpleFoam;\nstartFrom latestTime;\nstartTime 0;\nstopAt endTime;\n"
        "endTime 100000;\ndeltaT 1;\nwriteControl timeStep;\nwriteInterval 100000;\nwriteFormat ascii;\n"
        "writePrecision 12;\nwriteCompression off;\ntimeFormat general;\ntimePrecision 6;\nrunTimeModifiable false;\n")
    open(os.path.join(d, "fvSchemes"), "w").write(
        h.format("fvSchemes") + "ddtSchemes { default steadyState; }\ngradSchemes { default Gauss linear; }\n"
        "divSchemes { default none; }\nlaplacianSchemes { default Gauss linear corrected; }\n"
        "interpolationSchemes { default linear; }\nsnGradSchemes { default corrected; }\n")
    open(os.path.join(d, "fvSolution"), "w").write(h.format("fvSolution") + "solvers { }\nSIMPLE { }\n")


def dizin_ozeti(d):
    hs = hashlib.sha256()
    for kokd, _, dosyalar in sorted(os.walk(d)):
        for f in sorted(dosyalar):
            p = os.path.join(kokd, f)
            hs.update(os.path.relpath(p, d).encode())
            hs.update(open(p, "rb").read())
            hs.update(str(os.stat(p).st_mtime_ns).encode())
    return hs.hexdigest()


def vaka_kur(cozucu, kok, turb, sifir=True):
    if os.path.exists(kok):
        shutil.rmtree(kok)
    os.makedirs(kok)
    kj = {"schema": "oscar-private-case/1", "mesh": kutu(turb), "physics": {"flow": True}, "output": {"dir": "x"}}
    json.dump(kj, open(os.path.join(kok, "kutu.json"), "w"))
    rc, log = calistir(cozucu, ["kutu.json", "--check-mesh", "--write-mesh", "constant/polyMesh"], kok)
    if rc != 0:
        raise RuntimeError("ağ yazılamadı:\n" + log)
    os.remove(os.path.join(kok, "kutu.json"))
    bf = os.path.join(kok, "constant", "polyMesh", "boundary")
    sifir_yuzlu_yama_ekle(bf)
    patches = patch_listesi(bf)
    if sifir:
        sifir_dizini_yaz(kok, patches, turb)
    system_yaz(kok)
    open(os.path.join(kok, "case.foam"), "w").close()
    return patches


# ------------------------------------------------------------------------------------- bağımsız okuyucu
class FoamOkuyucu:
    """OpenFOAM alan dosyası (ascii/binary, nonuniform List<scalar|vector>) için bağımsız, küçük ayrıştırıcı."""

    def __init__(self, yol):
        self.b = open(yol, "rb").read()
        self.i = 0
        self.ikili = False
        self.baslik = {}
        self._baslik_oku()

    def _bosluk(self):
        b = self.b
        while self.i < len(b):
            c = b[self.i:self.i + 1]
            if c.isspace():
                self.i += 1
            elif b.startswith(b"//", self.i):
                self.i = b.index(b"\n", self.i) + 1
            elif b.startswith(b"/*", self.i):
                self.i = b.index(b"*/", self.i) + 2
            else:
                break

    def tok(self):
        self._bosluk()
        b = self.b
        c = b[self.i:self.i + 1]
        if c in (b"{", b"}", b";", b"(", b")"):
            self.i += 1
            return c.decode()
        if c == b'"':
            j = b.index(b'"', self.i + 1)
            s = b[self.i + 1:j].decode()
            self.i = j + 1
            return '"' + s
        j = self.i
        while j < len(b) and not b[j:j + 1].isspace() and b[j:j + 1] not in (b"{", b"}", b";", b"(", b")"):
            j += 1
        s = b[self.i:j].decode()
        self.i = j
        return s

    def bekle(self, t):
        g = self.tok()
        if g != t:
            raise ValueError(f"'{t}' bekleniyordu, '{g}' bulundu (konum {self.i})")

    def _baslik_oku(self):
        if self.tok() != "FoamFile":
            raise ValueError("FoamFile başlığı yok")
        self.bekle("{")
        while True:
            k = self.tok()
            if k == "}":
                break
            v = self.tok()
            self.bekle(";")
            self.baslik[k] = v.lstrip('"')
        self.ikili = self.baslik.get("format") == "binary"

    def liste(self, ncomp):
        """'nonuniform' sonrası: List<T> N ( ... ) ;"""
        tip = self.tok()
        beklenen = "List<scalar>" if ncomp == 1 else "List<vector>"
        if tip != beklenen:
            raise ValueError(f"{beklenen} bekleniyordu: {tip}")
        self._bosluk()
        # "0()" (boş liste) ya da N
        j = self.i
        while self.b[j:j + 1].isdigit():
            j += 1
        n = int(self.b[self.i:j])
        self.i = j
        if n == 0:
            self.bekle("(")
            self.bekle(")")
            t = self.tok()
            if t == "(":   # OpenFOAM v1912 ascii yazıcısı boş vektör listesini "0() ( )" yazabiliyor
                self.bekle(")")
                t = self.tok()
            if t != ";":
                raise ValueError("';' bekleniyordu: " + t)
            return np.zeros((0,) if ncomp == 1 else (0, 3))
        self._bosluk()
        if self.b[self.i:self.i + 1] == b"{":   # OpenFOAM'un tekdüze liste kısaltması N{değer}
            self.i += 1
            if ncomp == 1:
                v = [float(self.tok())]
            else:
                self.bekle("(")
                v = [float(self.tok()) for _ in range(3)]
                self.bekle(")")
            self.bekle("}")
            self.bekle(";")
            a = np.tile(np.array(v), n)
            return a.reshape(-1, 3) if ncomp == 3 else a
        self.bekle("(")
        if self.ikili:
            nb = n * ncomp * 8
            a = np.frombuffer(self.b[self.i:self.i + nb], "<f8").copy()
            self.i += nb
            self.bekle(")")
        else:
            vals = []
            if ncomp == 1:
                for _ in range(n):
                    vals.append(float(self.tok()))
            else:
                for _ in range(n):
                    self.bekle("(")
                    vals += [float(self.tok()) for _ in range(3)]
                    self.bekle(")")
            self.bekle(")")
            a = np.array(vals)
        self.bekle(";")
        return a.reshape(-1, 3) if ncomp == 3 else a

    def alan(self):
        ncomp = 3 if self.baslik.get("class") == "volVectorField" else 1
        out = {"dimensions": None, "internal": None, "boundary": []}
        while True:
            k = self.tok()
            if k == "dimensions":
                self._bosluk()
                j = self.b.index(b"]", self.i)
                out["dimensions"] = self.b[self.i:j + 1].decode()
                self.i = j + 1
                self.bekle(";")
            elif k == "internalField":
                if self.tok() != "nonuniform":
                    raise ValueError("internalField nonuniform değil")
                out["internal"] = self.liste(ncomp)
            elif k == "boundaryField":
                self.bekle("{")
                while True:
                    ad = self.tok()
                    if ad == "}":
                        break
                    self.bekle("{")
                    yama = {"name": ad, "type": None, "value": None, "keys": []}
                    while True:
                        kk = self.tok()
                        if kk == "}":
                            break
                        yama["keys"].append(kk)
                        if kk == "value":
                            if self.tok() != "nonuniform":
                                raise ValueError("value nonuniform değil")
                            yama["value"] = self.liste(ncomp)
                        else:
                            v = self.tok()
                            self.bekle(";")
                            if kk == "type":
                                yama["type"] = v
                    out["boundary"].append(yama)
                break
            elif k == "":
                break
            else:
                raise ValueError("beklenmeyen anahtar " + k)
        return out


# ------------------------------------------------------------------------------------------- karşılaştırma
def esit(a, b, ikili):
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    if a.shape != b.shape:
        return False, f"boyut {a.shape} != {b.shape}"
    if a.size == 0:
        return True, "boş"
    if ikili:
        ok = np.array_equal(a, b)
        return ok, "birebir" if ok else f"en büyük fark {np.max(np.abs(a - b)):.3e}"
    olcek = max(np.max(np.abs(b)), 1e-300)
    rel = np.max(np.abs(a - b) / np.maximum(np.abs(b), 1e-12 * olcek))
    return rel <= 1e-7, f"bağıl {rel:.2e}"


BOYUT = {"U": "[0 1 -1 0 0 0 0]", "k": "[0 2 -2 0 0 0 0]", "omega": "[0 0 -1 0 0 0 0]", "nut": "[0 2 -1 0 0 0 0]",
         "T": "[0 0 0 1 0 0 0]", "yPlus": "[0 0 0 0 0 0 0]", "wallHeatFlux": "[1 0 -3 0 0 0 0]"}


def senaryo_dogrula(ad, kok, vj, patches, turb, ikili, mutlak, pop, sifir_ozet_once):
    sm = json.load(open(os.path.join(kok, "results", "summary.json")))
    N = sm["iterations"]
    td = os.path.join(kok, str(N))
    beklenen = ["U", "p"] + (["k", "omega", "nut"] if turb else []) + ["T", "yPlus", "wallHeatFlux"]
    kayit(ad, f"F1 {N}/ dizini ve alanlar ({' '.join(beklenen)})",
          os.path.isdir(td) and all(os.path.isfile(os.path.join(td, f)) for f in beklenen) and
          not any(f.endswith(".oscar_tmp") for f in os.listdir(td)), td)
    vtu = vturead.read(os.path.join(kok, "results", "result.vtu"))
    vtp = vturead.read(os.path.join(kok, "results", "boundary.vtp"))
    rho = vj["fluid"]["rho"]
    mu = vj["fluid"]["mu"]
    # vtp yüzleri: empty olmayan yamalar, yüz sırasıyla
    bnd_vtp = {}
    ofs = 0
    for (pn, pt, nf, _) in patches:
        if pt == "empty":
            continue
        bnd_vtp[pn] = slice(ofs, ofs + nf)
        ofs += nf
    hc = {"U": vtu["cell"]["U"], "T": vtu["cell"]["T"]}
    hc["p"] = vtu["cell"]["p"] + pop if mutlak else vtu["cell"]["p"] * (1.0 / rho)
    if turb:
        hc["k"] = vtu["cell"]["k"]
        hc["omega"] = vtu["cell"]["omega"]
        hc["nut"] = vtu["cell"]["nut"]
    nC = len(vtu["cell"]["cellVolume"])
    hc["yPlus"] = np.zeros(nC)
    hc["wallHeatFlux"] = np.zeros(nC)
    # laminer y+ referansı: kutu ağında duvar uzaklığı = dy/2
    dy = (0.02 / 8) / 2
    for alan in beklenen:
        try:
            f = FoamOkuyucu(os.path.join(td, alan))
            h = f.baslik
            d = f.alan()
        except Exception as e:  # noqa: BLE001
            kayit(ad, f"F2-F4 {alan} okunamadı", False, str(e))
            continue
        cls = "volVectorField" if alan == "U" else "volScalarField"
        dim = BOYUT.get(alan) or ("[1 -1 -2 0 0 0 0]" if mutlak else "[0 2 -2 0 0 0 0]")
        bok = (h.get("format") == ("binary" if ikili else "ascii") and h.get("class") == cls and
               h.get("location") == str(N) and h.get("object") == alan and h.get("version") == "2.0" and
               (h.get("arch") == "LSB;label=32;scalar=64" if ikili else "arch" not in h) and
               " ".join(d["dimensions"].split()) == dim)
        kayit(ad, f"F2 {alan} başlık/dimensions", bok, f"{h.get('format')} {h.get('class')} loc={h.get('location')} {d['dimensions']}")
        ok, ay = esit(d["internal"], hc[alan], ikili)
        kayit(ad, f"F3 {alan} iç alan = result.vtu", ok, ay)
        # sınır
        adlar = [y["name"] for y in d["boundary"]]
        kayit(ad, f"F4 {alan} yama adları/sırası = polyMesh/boundary", adlar == [p[0] for p in patches], " ".join(adlar))
        tum_ok, notlar = True, []
        for y, (pn, pt, nf, _) in zip(d["boundary"], patches):
            if pt in ("empty", "symmetryPlane", "symmetry"):
                if y["type"] != pt or y["value"] is not None:
                    tum_ok = False
                    notlar.append(f"{pn}: tip {y['type']}")
                continue
            if y["type"] != "calculated" or y["value"] is None or len(y["value"]) != nf:
                tum_ok = False
                notlar.append(f"{pn}: tip {y['type']} / değer")
                continue
            if nf == 0:
                continue
            sl = bnd_vtp[pn]
            if alan == "U":
                ref = vtp["cell"]["U"][sl]
            elif alan == "p":
                ref = vtp["cell"]["p"][sl] + pop if mutlak else vtp["cell"]["p"][sl] * (1.0 / rho)
            elif alan == "T":
                ref = vtp["cell"]["T"][sl]
            elif alan == "wallHeatFlux":
                ref = vtp["cell"]["wallHeatFlux"][sl] if pn == "heated" else np.zeros(nf)
            elif alan == "yPlus":
                if pn != "heated":
                    ref = np.zeros(nf)
                elif turb:
                    ref = vtp["cell"]["yPlus"][sl]
                else:
                    tau = vtp["cell"]["magWallShearStress"][sl]
                    ref = dy * np.sqrt(tau / rho) * rho / mu
                    o2, a2 = esit(y["value"], ref, False)   # bağımsız yoldan hesap: bağıl 1e-7
                    if not o2:
                        tum_ok = False
                    notlar.append(f"{pn} {a2}")
                    continue
            else:
                continue   # k, omega, nut: yüz değerleri vtp'de yok; yalnız tip/uzunluk denetlenir
            o2, a2 = esit(y["value"], ref, ikili)
            if not o2:
                tum_ok = False
            notlar.append(f"{pn} {a2}")
        kayit(ad, f"F4 {alan} sınır tipleri ve yüz değerleri", tum_ok, "; ".join(notlar))
    # fiziksel sınır denetimleri
    U = FoamOkuyucu(os.path.join(td, "U")).alan()
    yb = {y["name"]: y for y in U["boundary"]}
    umag = vj["boundaries"]["inlet"]["velocity_magnitude"]
    kayit(ad, "F4 duvarda U = 0, girişte U = (Uin,0,0)",
          np.all(yb["heated"]["value"] == 0.0) and np.allclose(yb["inlet"]["value"], [umag, 0, 0], rtol=0, atol=1e-12))
    kayit(ad, "F4 0 yüzlü yama 'bos' -> calculated 0()", yb["bos"]["type"] == "calculated" and len(yb["bos"]["value"]) == 0)
    kayit(ad, "F5 0/ dizini değişmedi", dizin_ozeti(os.path.join(kok, "0")) == sifir_ozet_once)
    return N, vtu, td


def vtk_dogrula(ad, kok, N, vtu):
    try:
        import pyvista as pv
    except Exception as e:  # noqa: BLE001
        kayit(ad, "F6 pyvista/vtk", True, f"ATLANDI ({e})")
        return
    try:
        r = pv.OpenFOAMReader(os.path.join(kok, "case.foam"))
        zamanlar = [float(t) for t in r.time_values]
        kayit(ad, "F6 OpenFOAMReader zamanları 0 ve N", 0.0 in zamanlar and float(N) in zamanlar, str(zamanlar))
        r.enable_all_patch_arrays()
        r.cell_to_point_creation = False
        r.set_active_time_value(float(N))
        mb = r.read()
        ic = mb["internalMesh"]
        ok, ay = esit(np.asarray(ic.cell_data["U"]), vtu["cell"]["U"], False)
        ok2, ay2 = esit(np.asarray(ic.cell_data["p"]), FoamOkuyucu(os.path.join(kok, str(N), "p")).alan()["internal"], False)
        kayit(ad, "F6 OpenFOAMReader internalMesh U = result.vtu, p = N/p", ok and ok2, f"U {ay}; p {ay2}")
        bl = mb["boundary"]
        adlar = [bl.get_block_name(i) for i in range(bl.n_blocks)]
        gerek = {"inlet", "outlet", "heated", "top"}
        ok3 = gerek.issubset(adlar)
        if ok3:
            inl = bl["inlet"]
            ok3 = inl.n_cells == 8 and "U" in inl.cell_data and np.allclose(np.asarray(inl.cell_data["U"])[:, 0],
                                                                          float(np.asarray(inl.cell_data["U"])[0, 0]))
            hv = bl["heated"]
            ok3 = ok3 and np.all(np.asarray(hv.cell_data["U"]) == 0) and "wallHeatFlux" in hv.cell_data
        kayit(ad, "F6 OpenFOAMReader sınır blokları (inlet/outlet/heated/top)", ok3, " ".join(adlar))
        r.set_active_time_value(0.0)
        mb0 = r.read()
        kayit(ad, "F6 OpenFOAMReader t=0 okunur", mb0["internalMesh"].n_cells == len(vtu["cell"]["cellVolume"]))
    except Exception as e:  # noqa: BLE001
        kayit(ad, "F6 OpenFOAMReader", False, repr(e))


def openfoam_dogrula(ad, kok, N, vtu, bashrc, patches, mutlak, pop, rho):
    if not bashrc or not os.path.isfile(bashrc):
        kayit(ad, "F7 OpenFOAM foamToVTK/postProcess", True, "ATLANDI (OpenFOAM yok)")
        return

    def of(cmd):
        r = subprocess.run(["bash", "-c", f"source '{bashrc}' >/dev/null 2>&1; cd '{kok}' && {cmd}"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return r.returncode, r.stdout.decode("utf-8", "replace")

    rc, log = of("foamToVTK -latestTime -noFunctionObjects")
    vtkd = os.path.join(kok, "VTK")
    adaylar = []
    for kd, _, fs in os.walk(vtkd):
        for f in fs:
            if f.endswith((".vtu", ".vtk")) and ("internal" in f or f.startswith(os.path.basename(kok))) \
                    and os.sep + "boundary" not in kd and "bos" not in f:
                adaylar.append(os.path.join(kd, f))
    ok = rc == 0 and "FOAM FATAL" not in log and len(adaylar) > 0
    ay = f"rc={rc}"
    if ok:
        try:
            import pyvista as pv
            m = pv.read(sorted(adaylar, key=len)[0])
            ok, ay = esit(np.asarray(m.cell_data["U"]), vtu["cell"]["U"], False)
        except Exception as e:  # noqa: BLE001
            ay = f"okunamadı: {e}"
            ok = "pyvista" in str(e)
    else:
        ay += " " + log[-400:]
    kayit(ad, "F7 foamToVTK -latestTime (U = result.vtu)", ok, ay)
    # foamFormatConvert (kopyada): OpenFOAM tüm alanları (ascii/binary, 0() yama dahil) okuyup ascii yeniden yazar
    kopya = kok + "_ffc"
    if os.path.exists(kopya):
        shutil.rmtree(kopya)
    shutil.copytree(kok, kopya, ignore=shutil.ignore_patterns("VTK", "results"))
    r = subprocess.run(["bash", "-c", f"source '{bashrc}' >/dev/null 2>&1; cd '{kopya}' && foamFormatConvert -latestTime"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    flog = r.stdout.decode("utf-8", "replace")
    ok = r.returncode == 0 and "FATAL" not in flog
    ay = f"rc={r.returncode}"
    if ok:
        try:
            fu = FoamOkuyucu(os.path.join(kopya, str(N), "U"))
            ok = fu.baslik.get("format") == "ascii"
            ok2, ay = esit(fu.alan()["internal"], vtu["cell"]["U"], False)
            ok = ok and ok2
        except Exception as e:  # noqa: BLE001
            ok, ay = False, str(e)
    else:
        ay += " " + flog[-400:]
    kayit(ad, "F7 foamFormatConvert -latestTime (tüm alanlar okunur; yeniden yazılan U = result.vtu)", ok, ay)
    shutil.rmtree(kopya, ignore_errors=True)
    rc, log = of('postProcess -noFunctionObjects -latestTime -func "patchAverage(name=outlet,p)"')
    if rc != 0 and "sha1" in log:
        # bu apt OpenFOAM v1912 paketinde tüm function object'ler (el yazımı 0/ alanlarında da) 'sha1' IOstream
        # hatasıyla çöküyor: paket hatası, alan dosyalarından bağımsız
        kayit(ad, "F7 postProcess patchAverage(name=outlet,p)", True,
              "ATLANDI (OpenFOAM paketi function object hatası 'sha1'; foamToVTK/foamFormatConvert ile okundu)")
        return
    val = None
    for line in log.splitlines():
        if "of p" in line and "=" in line:
            try:
                val = float(line.split("=")[-1])
            except ValueError:
                pass
    pfile = FoamOkuyucu(os.path.join(kok, str(N), "p")).alan()
    pout = [y for y in pfile["boundary"] if y["name"] == "outlet"][0]["value"]
    beklenen = float(np.mean(pout))   # kutu ağı: eşit yüz alanları
    ok = rc == 0 and val is not None and abs(val - beklenen) <= 1e-6 * max(abs(beklenen), 1e-12) + 1e-12
    kayit(ad, "F7 postProcess patchAverage(name=outlet,p)", ok,
          f"OpenFOAM {val} / beklenen {beklenen:.12g}" + ("" if rc == 0 else " " + log[-400:]))


def main(argv):
    if not argv or argv[0].startswith("--"):
        print(__doc__)
        return 2
    cozucu = os.path.abspath(argv[0])
    calisma = os.path.join(os.path.expanduser("~"), "op_runs_foam")
    bashrc = "/usr/share/openfoam/etc/bashrc"
    vtk = True
    i = 1
    while i < len(argv):
        if argv[i] == "--openfoam" and i + 1 < len(argv):
            bashrc = argv[i + 1]
            i += 1
        elif argv[i] == "--vtk-yok":
            vtk = False
        elif not argv[i].startswith("--"):
            calisma = os.path.abspath(argv[i])
        i += 1
    op = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    if os.path.realpath(calisma).startswith(op + os.sep) or os.path.realpath(calisma) == op:
        print("HATA: çalışma dizini OP/ içinde olamaz")
        return 2
    os.makedirs(calisma, exist_ok=True)

    senaryolar = [("lam_ascii", False, {"enabled": True, "format": "ascii"}),
                  ("lam_binary_abs", False, {"enabled": True, "format": "binary", "pressure": "absolute",
                                             "operating_pressure": 101325}),
                  ("turb_ascii", True, {"format": "ascii", "pressure": "kinematic"}),
                  ("turb_binary", True, {"enabled": True, "format": "binary"})]
    vtu_lam = None
    for ad, turb, foam in senaryolar:
        print(f"--- {ad}", flush=True)
        kok = os.path.join(calisma, ad)
        patches = vaka_kur(cozucu, kok, turb)
        vj = vaka_json(turb, foam)
        json.dump(vj, open(os.path.join(kok, "oscar.json"), "w"), indent=1)
        once = dizin_ozeti(os.path.join(kok, "0"))
        rc, log = calistir(cozucu, ["oscar.json"], kok)
        if rc != 0:
            kayit(ad, "çözücü koşusu", False, log[-500:])
            continue
        kayit(ad, "çözücü koşusu (rc=0, 'OpenFOAM biçiminde alanlar' satırı)", "OpenFOAM biçiminde alanlar" in log)
        mutlak = foam.get("pressure") == "absolute"
        pop = float(foam.get("operating_pressure", 101325)) if mutlak else 0.0
        N, vtu, _ = senaryo_dogrula(ad, kok, vj, patches, turb, foam.get("format") == "binary", mutlak, pop, once)
        if ad == "lam_ascii":
            vtu_lam = open(os.path.join(kok, "results", "result.vtu"), "rb").read()
        if vtk:
            vtk_dogrula(ad, kok, N, vtu)
        openfoam_dogrula(ad, kok, N, vtu, bashrc, patches, mutlak, pop, vj["fluid"]["rho"])

    # F8 anahtar yok
    print("--- anahtar_yok", flush=True)
    kok = os.path.join(calisma, "anahtar_yok")
    vaka_kur(cozucu, kok, False)
    json.dump(vaka_json(False, None), open(os.path.join(kok, "oscar.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["oscar.json"], kok)
    zd = [d for d in os.listdir(kok) if d.isdigit() and d != "0"]
    kayit("anahtar_yok", "F8 zaman dizini yazılmadı", rc == 0 and not zd, " ".join(zd))
    kayit("anahtar_yok", "F8 result.vtu = lam_ascii result.vtu (birebir)",
          vtu_lam is not None and open(os.path.join(kok, "results", "result.vtu"), "rb").read() == vtu_lam)

    # F9 0/ yok
    print("--- sifir_yok", flush=True)
    kok = os.path.join(calisma, "sifir_yok")
    vaka_kur(cozucu, kok, False, sifir=False)
    json.dump(vaka_json(False, {"enabled": True}), open(os.path.join(kok, "oscar.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["oscar.json"], kok)
    sm = json.load(open(os.path.join(kok, "results", "summary.json")))
    zd = [d for d in os.listdir(kok) if d.isdigit()]
    kayit("sifir_yok", "F9 yazılmadı + summary uyarısı", rc == 0 and not zd and
          any("0/ dizini yok" in w for w in sm["warnings"]), "; ".join(sm["warnings"]))

    # F10 kutu ağı + case_dir
    print("--- kutu_case_dir", flush=True)
    kok = os.path.join(calisma, "kutu_case_dir")
    vaka_kur(cozucu, kok, False)
    js = os.path.join(calisma, "kutu_case_dir_vaka")
    os.makedirs(js, exist_ok=True)
    k = kutu(False)
    vj = vaka_json(False, {"enabled": True, "format": "binary", "case_dir": "../kutu_case_dir"}, mesh=k, iterations=7)
    json.dump(vj, open(os.path.join(js, "oscar.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["oscar.json"], js)
    U7 = os.path.join(kok, "7", "U")
    ok = rc == 0 and os.path.isfile(U7)
    if ok:
        u = FoamOkuyucu(U7).alan()
        ok = np.array_equal(u["internal"], vturead.read(os.path.join(js, "results", "result.vtu"))["cell"]["U"])
    kayit("kutu_case_dir", "F10 kutu ağı + output.foam.case_dir -> 7/U = result.vtu", ok, f"rc={rc}")
    # kutu ağı, case_dir yok -> uyarı
    vj = vaka_json(False, {"enabled": True}, mesh=k, iterations=3)
    json.dump(vj, open(os.path.join(js, "oscar2.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["oscar2.json"], js)
    kayit("kutu_case_dir", "F10 kutu ağı, case_dir yok -> uyarı, yazım yok", rc == 0 and "vaka kökü çözülemedi" in log)

    # F11 geçersiz biçim
    vj = vaka_json(False, {"enabled": True, "format": "xml"}, mesh=k, iterations=3)
    json.dump(vj, open(os.path.join(js, "oscar3.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["oscar3.json"], js)
    kayit("gecersiz", "F11 format=xml -> çıkış kodu 1", rc == 1 and "output.foam.format" in log)

    n_ok = sum(1 for s in SONUC if s[2])
    print(f"\nToplam {len(SONUC)} denetim, {n_ok} geçti, {len(SONUC) - n_ok} kaldı")
    print("GENEL:", "GEÇTI" if n_ok == len(SONUC) else "KALDI")
    return 0 if n_ok == len(SONUC) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
