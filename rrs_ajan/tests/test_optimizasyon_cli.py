import json
import subprocess
import sys
from pathlib import Path

from rrs import optimizasyon, on_tasarim

AJAN = Path(__file__).resolve().parents[1]


def test_analitik_optimizasyon(on, ist, tmp_path):
    p = on_tasarim.tasarim_yukle(on["dosyalar"]["tasarim"])
    problem = {"degiskenler": [{"ad": "sec_angle", "alt": 45, "ust": 70}, {"ad": "sec_b", "alt": 4, "ust": 9}],
               "amac": {"metrik": "dp_req", "yon": "min"},
               "kisitlar": [{"metrik": "S_mw", "alt": 1.0, "ust": 1.6}, {"metrik": "split_p", "alt": 25, "ust": 55},
                            {"metrik": "kural_hata_sayisi", "ust": 0}],
               "butce": 30, "baslangic_ornek": 10, "tohum": 3}
    r = optimizasyon.optimize(problem, p, ist["imalat"], tmp_path)
    assert r["durum"] == "tamam" and r["degerlendirme_sayisi"] == 30
    gecmis = json.loads(Path(r["gecmis"]).read_text())
    uygun = [g for g in gecmis if g["gecerli"] and g["ihlal"] <= 1e-9]
    assert r["en_iyi"]["amac"] == min(g["amac"] for g in uygun)
    assert r["en_iyi"]["amac"] <= gecmis[0]["amac"] + 1e-12 or gecmis[0]["ihlal"] > 0   # başlangıçtan kötü değil
    assert 1.0 <= r["en_iyi"]["metrikler"]["S_mw"] <= 1.6


def _rrs(*a):
    r = subprocess.run([sys.executable, "-m", "rrs", *a], cwd=AJAN, capture_output=True, text=True)
    return r.returncode, json.loads(r.stdout)


def test_cli_zinciri_ve_denetim(tmp_path):
    ist = str(AJAN / "ornekler" / "isterler_ornek.json")
    kod, o = _rrs("on-tasarim", "--isterler", ist, "--calisma", str(tmp_path))
    assert kod == 0 and o["durum"] == "tamam"
    kod, h = _rrs("hesapla", "--calisma", str(tmp_path), "--set", "sec_angle=55")
    assert kod == 0 and h["degerler"]["S_mw"] < o["sonuc"]["S_mw"]
    kod, c = _rrs("ciz", "--calisma", str(tmp_path), "--yalniz-betik")
    assert kod == 0 and Path(c["betik"]).is_file()
    kod, r = _rrs("rapor", "--calisma", str(tmp_path))
    assert kod == 0
    rapor = Path(r["rapor"]).read_text(encoding="utf-8")
    yorum = tmp_path / "yorum.md"
    yorum.write_text(rapor + "\nAyrıca verim 0.987 bekleniyor.\n", encoding="utf-8")
    kod, d = _rrs("denetle", "--calisma", str(tmp_path), "--metin", str(yorum))
    assert kod == 2 and [k["sayi"] for k in d["kaynaksiz"]] == ["0.987"]


def test_cli_eksik_ister(tmp_path):
    f = tmp_path / "i.json"
    f.write_text(json.dumps({"isterler": {"P3_kPa": 101.325}}))
    kod, d = _rrs("isterler-dogrula", "--isterler", str(f))
    assert kod == 2 and d["durum"] == "eksik_ister"
