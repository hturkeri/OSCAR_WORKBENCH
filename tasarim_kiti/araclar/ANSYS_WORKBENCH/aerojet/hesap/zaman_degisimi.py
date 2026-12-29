"""zaman_degisimi.py: iki kayıt arasındaki değişim (alev güçleniyor mu, sönüyor mu?). Yalnız sonuclar/*.json okur.
    python zaman_degisimi.py "Tur 11 it1257" "Tur 11 it1657"      fark = ikinci − birinci"""
import sys
from tablo import S, SATIR, al, yaz
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8'); a, b = sys.argv[1:3]
    print('%-48s %12s %12s %12s' % ('', a, b, 'fark'))
    for ad, y in SATIR:
        u, v = (al(S[t], y) if y else None for t in (a, b))
        if all(isinstance(q, (int, float)) and not isinstance(q, bool) for q in (u, v)) and u != v: print('%-48s %12s %12s %12s' % (ad, yaz(u), yaz(v), yaz(v - u)))
