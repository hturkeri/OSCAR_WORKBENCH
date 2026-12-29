"""hepsi.py: bütün hesapları seçilen turlarda çalıştırır.
    python hepsi.py --kok C:/Users/ogrenci/Downloads/ANSYS_WORKBENCH --tur "Tur 11 it1657" [--cikti ../sonuclar]
    python hepsi.py --kok ... --tur hepsi          (turlar.json'daki her kayıt)
    python hepsi.py --kok ... --tur "Tur 10" --hesap h03,h04
Her tur için sonuclar/<ad>.json yazar. Vaka dosyalarına yazmaz."""
import argparse, importlib, json, sys, time
from pathlib import Path
import numpy as np
K = Path(__file__).resolve().parent; sys.path.insert(0, str(K))
from aero_oku import Vaka
HESAP = [f.stem for f in sorted(K.glob('h[0-9][0-9]_*.py'))]

def sade(q):
    if isinstance(q, dict): return {k: sade(v) for k, v in q.items()}
    if isinstance(q, (list, tuple)): return [sade(v) for v in q]
    if isinstance(q, np.generic): q = q.item()
    return float('%.5g' % q) if isinstance(q, float) else q

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    a = argparse.ArgumentParser(); a.add_argument('--kok', default=str(K.parents[1])); a.add_argument('--tur', default='hepsi'); a.add_argument('--hesap', default=''); a.add_argument('--cikti', default=str(K.parent / 'sonuclar')); a = a.parse_args()
    TUR = json.loads((K / 'turlar.json').read_text('utf-8')); sec = list(TUR) if a.tur == 'hepsi' else [t.strip() for t in a.tur.split(',')]; H = [h for h in HESAP if not a.hesap or any(h.startswith(x) for x in a.hesap.split(','))]; Path(a.cikti).mkdir(exist_ok=True)
    for t in sec:
        t0 = time.time(); s = Vaka(a.kok, TUR[t]); R = {'tur': t, **TUR[t]}; y = Path(a.cikti) / (t.replace(' ', '_') + '.json')
        if y.exists() and a.hesap: R = json.loads(y.read_text('utf-8'))
        for h in H:
            try: R[h] = sade(importlib.import_module(h).hesapla(s))
            except Exception as e: R[h] = {'HATA': '%s: %s' % (type(e).__name__, e)}; print('HATA', t, h, repr(e))
        y.write_text(json.dumps(R, ensure_ascii=False, indent=1), 'utf-8'); print(t, 'tamam, %.0f s' % (time.time() - t0), y)
