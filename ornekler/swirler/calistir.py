"""Swirler örneğinin tüm tasarım noktalarını başsız çalıştırır ve sonuç tablosunu yazar.

    .venv\\Scripts\\python.exe run_workbench.py -B -R ornekler\\swirler\\calistir.py ornekler\\swirler\\swirler_ornek.wbpj
Çıktı: ornekler\\swirler\\sonuclar.csv (her DP için girdi ve çıktı parametreleri)
"""
import csv
import time
from pathlib import Path

names = [dp.name for dp in wb.design_points]          # noqa: F821
t0 = time.time()
res = update_design_points(names)                      # noqa: F821
save()                                                 # noqa: F821
params = sorted(wb.parameters.values(), key=lambda p: int(p.id[1:]))   # noqa: F821
out = Path(__file__).with_name("sonuclar.csv")
with open(out, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["DP", "durum"] + [f"{p.id} {p.name} [{p.unit}]" if p.unit else f"{p.id} {p.name}" for p in params])
    for dp in wb.design_points:                        # noqa: F821
        vals = wb.dp_values(dp.name)                   # noqa: F821
        w.writerow([dp.name, dp.state] + [vals.get(p.id, "") for p in params])
print({k: ("tamam" if v else "HATA") for k, v in res.items()}, f"{(time.time() - t0) / 60:.1f} dk")
print("Tablo:", out)
