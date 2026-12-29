"""Kurulum sonrası araç sınaması: ajanların sayı aldığı araçlar bu makinede gerçekten çalışıyor mu?

    <kit .venv python> araclar/sina.py [--workbench <klasör>]

Her sınama gerçek aracı çağırır; biri bile başarısızsa dönüş kodu 1 olur ve kur.bat bunu HATA olarak gösterir.
Araç çalışmazken modelin formülleri kendisi koda dökmesi bu kitin istemediği şeydir; sorun burada yakalanmalı.
"""
import argparse
import json
import os
import sys
from pathlib import Path

LLM = Path(__file__).resolve().parent / "yanma_ajan" / "llm"
sys.path.insert(0, str(LLM))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workbench", default=None)
    a = ap.parse_args()
    if a.workbench:
        os.environ["ANSYS_WORKBENCH"] = a.workbench
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sonuclar = []

    def sina(ad, fn, zorunlu=True):
        try:
            r = fn()
            ok = isinstance(r, dict) and "hata" not in r
            ayrinti = "" if ok else str(r.get("hata") if isinstance(r, dict) else r)[:200]
        except Exception as e:
            ok, ayrinti = False, f"{type(e).__name__}: {e}"[:200]
        sonuclar.append((ad, ok, zorunlu))
        print(f"  {'TAMAM' if ok else ('HATA ' if zorunlu else 'UYARI')}  {ad}" + (f"  -> {ayrinti}" if ayrinti else ""))

    try:
        import araclar, cli_araci, aerojet_araclar, atolye_araclar  # noqa: E401
    except Exception as e:
        print(f"  HATA  araç modülleri yüklenemedi: {type(e).__name__}: {e}")
        print("        Paketleri kurun: .venv\\Scripts\\python.exe -m pip install -r araclar\\gereksinimler.txt")
        return 1
    sina("yanma-hesap: alev_sicakligi", lambda: araclar.calistir("alev_sicakligi", {"FAR": 0.02, "T3_K": 800,
                                                                                    "P3_Pa": 1e6}))
    sina("yanma-hesap: aerojet_ister_analiz (combustor + R02 modeli)",
         lambda: araclar.calistir("aerojet_ister_analiz", {"degisiklikler": {}}))
    sina("yanma-hesap: combustor mitcad-info", lambda: cli_araci.combustor("mitcad-info",
                                                                          ["models/AeroJET-CC-R02.mitcad"]))
    sina("yanma-hesap: combustor run (örnek ister)", lambda: cli_araci.combustor(
        "run", ["requirements/ornek_annular_turbofan.json", "-o", "runs/_sinama"]))
    sina("yanma-cfd: kayitlar (Workbench CFD kayıtları)", lambda: aerojet_araclar.calistir("kayitlar", {}),
         zorunlu=False)
    sina("yanma-atolye: Workbench MCP tanımları", lambda: {"sunucular": list(atolye_araclar.SUNUCULAR)}
         if atolye_araclar.SUNUCULAR else {"hata": "opencode.json yok"}, zorunlu=False)
    eksik = [ad for ad, ok, z in sonuclar if z and not ok]
    print(json.dumps({"basarili": sum(ok for _, ok, _ in sonuclar), "toplam": len(sonuclar), "zorunlu_hata": eksik},
                     ensure_ascii=False))
    return 1 if eksik else 0


if __name__ == "__main__":
    sys.exit(main())
