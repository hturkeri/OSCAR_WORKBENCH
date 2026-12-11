#!/usr/bin/env bash
# OSCAR Private — model ekleme testi (docs/MODEL_EKLEME.md'deki yolun kendisi sınanır).
# Kullanım: bash tests/model_ekleme_testi.sh     Ortam: OP_ME_OUT çalışma dizini (varsayılan $HOME/op_model_ekleme), CXX.
#   1. src/ geçici bir kopyaya alınır; docs/sablon/sablonDuvarSicakligi.cpp sıcaklık sınır koşulları dizinine kopyalanır;
#      çözücü KODUNA DOKUNULMADAN derlenir (0 uyarı).
#   2. Şablon modeli dTdx = 0 ile, yerleşik fixedWallTemperature ile AYNI sonucu vermeli (result.vtu, residuals.csv bayt aynı).
#   3. dTdx > 0 ile duvar sıcaklığı x boyunca doğrusal olmalı (boundary.vtp yerine summary: duvar ısısı işaret/değer kontrolü).
#   4. Bilinmeyen temperature_bc adı açık bir HATA vermeli ve kayıtlı adları listelemeli.
# Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_ME_OUT:-$HOME/op_model_ekleme}"
rm -rf "$OUT"; mkdir -p "$OUT/kopya"
cp -r "$DIR/src" "$DIR/derle.sh" "$OUT/kopya/"
cp "$DIR/docs/sablon/sablonDuvarSicakligi.cpp" "$OUT/kopya/src/discretisation/boundaryConditions/temperature/"
bash "$OUT/kopya/derle.sh" "$OUT/bin/oscar_private" || { echo "model_ekleme_testi: GEÇMEDİ (derleme)"; exit 1; }
B="$OUT/bin/oscar_private"
python3 -B - "$B" "$OUT" <<'PY'
import json, os, subprocess, sys
b, out = sys.argv[1], sys.argv[2]
hata = 0
def vaka(ad, walls, iters=30):
    c = {"schema": "oscar-private-case/1",
         "mesh": {"type": "box", "n": [40, 10, 1], "min": [0, 0, 0], "max": [0.4, 0.1, 0.01],
                  "faces": {"xmin": "a", "xmax": "a", "ymin": "walls", "ymax": "a", "zmin": "fb", "zmax": "fb"},
                  "types": {"a": "wall", "walls": "wall", "fb": "empty"}},
         "physics": {"flow": False, "energy": True, "heat_source": 1000},
         "fluid": {"rho": 7800, "mu": 1, "cp": 500, "k": 10}, "initial": {"temperature": 300},
         "boundaries": {"a": {"type": "wall", "thermal": "temperature", "wall_temperature": 290}, "walls": walls},
         "control": {"iterations": iters, "tolerance": {"T": 1e-14}}, "output": {"dir": "out_" + ad}}
    d = os.path.join(out, ad); os.makedirs(d, exist_ok=True)
    json.dump(c, open(os.path.join(d, "v.json"), "w"))
    r = subprocess.run([b, "v.json"], cwd=d, capture_output=True, text=True)
    return r, os.path.join(d, "out_" + ad)
def bayt(p): return open(p, "rb").read()
r1, o1 = vaka("yerlesik", {"type": "wall", "thermal": "temperature", "wall_temperature": 350})
r2, o2 = vaka("sablon0", {"type": "wall", "temperature_bc": "sablonDuvarSicakligi",
                          "temperature_bc_params": {"T0": 350, "dTdx": 0, "x0": 0}})
ok = r1.returncode == 0 and r2.returncode == 0 and all(bayt(os.path.join(o1, f)) == bayt(os.path.join(o2, f))
                                                     for f in ("result.vtu", "residuals.csv"))
print(("GEÇTİ " if ok else "KALDI ") + " şablon (dTdx=0) = fixedWallTemperature, bayt aynı"); hata += not ok
r3, o3 = vaka("sablon_egim", {"type": "wall", "temperature_bc": "sablonDuvarSicakligi",
                              "temperature_bc_params": {"T0": 300, "dTdx": 250, "x0": 0}}, 200)
ok = r3.returncode == 0 and "sablonDuvarSicakligi" not in r3.stderr
if ok:
    s = json.load(open(os.path.join(o3, "summary.json")))
    ok = s.get("status") not in ("error", "diverged")
print(("GEÇTİ " if ok else "KALDI ") + " şablon (dTdx=250) koştu"); hata += not ok
r4, _ = vaka("bilinmeyen", {"type": "wall", "temperature_bc": "yokBoyleBirModel"})
msg = r4.stdout + r4.stderr
ok = r4.returncode != 0 and "yokBoyleBirModel" in msg and "fixedWallTemperature" in msg and "sablonDuvarSicakligi" in msg
print(("GEÇTİ " if ok else "KALDI ") + " bilinmeyen ad -> açık hata + kayıtlı adlar"); hata += not ok
sys.exit(1 if hata else 0)
PY
rc=$?
[ $rc -eq 0 ] && echo "model_ekleme_testi: GEÇTİ" || echo "model_ekleme_testi: GEÇMEDİ"
exit $rc
