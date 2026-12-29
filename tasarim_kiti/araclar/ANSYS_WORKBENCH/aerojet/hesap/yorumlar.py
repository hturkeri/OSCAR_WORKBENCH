"""yorumlar.py: sohbette yazılan Tur 9–11 değerlendirmelerindeki sayıları kaynağıyla eşler -> YORUMLAR.md
    python yorumlar.py --kok <ANSYS_WORKBENCH>
'Yeniden hesap' sütunu elle yazılmaz: sonuclar/*.json'dan ya da koşu günlüğünden okunur."""
import argparse, json, re
from pathlib import Path
import sys
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')
from tablo import S, al, yaz
D = Path(__file__).resolve().parent.parent; E = 'orijinal/tur7_11/'
a = argparse.ArgumentParser(); a.add_argument('--kok', default=str(D.parent)); a = a.parse_args(); V = Path(a.kok) / 'proje_files/dp0'
def kayip(n, it):
    L = np.concatenate([np.loadtxt(f, comments='#', ndmin=2)[:, :2] for f in sorted((V / ('MCFD-%d/solution/case/postProcessing/p_inlet' % n)).glob('*/*.dat'), key=lambda f: float(f.parent.name))]); return 100 * (1 - 370000 / L[np.round(L[:, 0] * 1e5) == it, 1][0])
def tmaks(n, it):
    T = (V / ('MCFD-%d/solution/case/log.simpleSprayFGMFOAM' % n)).read_text('latin1'); return float(re.search(r'^Time = (?:%s)$.*?^T gas min/max = \S+, (\S+)$' % ('0.%05d' % it).rstrip('0').replace('.', r'\.'), T, re.M | re.S)[1])
c = lambda i, k='T_ort_K': 'h06_alev_tutunma/dilimler/%d/%s' % (i, k)
P, SW, Y5, Y1 = 'h02_basinc_kaybi/statik_kayıp_%', 'h01_debi_dagilimi/swirler_payı_%', 'h04_kubbe_yapisma/yapışık_yay_%_0.5mm', 'h04_kubbe_yapisma/yapışık_yay_%_1.0mm'
ESKI = 'eski çıktı dosyası; bu ara kayıt diskte kalmadı'
R = [ # koşu, yorumdaki ifade, yorumdaki değer, kaynak (yol | (koşu, yol) | işlev | None), eski betik/dosya, not
 ('Tur 9 it.500', 'Basınç kaybı (%)', '7,1', lambda: kayip(16, 500), 'soguk10.py', 'giriş basıncı serisinden'),
 ('Tur 9', 'Birincil bölgede φ', '≈0,75', 'h01_debi_dagilimi/fi_swirler_birincil', 'debip.py', 'yakıt / (swirler + birincil hava)'),
 ('Tur 9', 'En yüksek sıcaklık (K)', '2417', 'h06_alev_tutunma/T_maks_K', 'alev.py', ''), ('Tur 9', 'Ortalama T, x 30–40 (K)', '1861', c(3), 'alev.py', ''),
 ('Tur 9 it.1200', 'Ortalama T, x 10–20 / 20–30 / 30–40 / 40–50 / 50–65 (K)', '1404 / 1633 / 1701 / 1651 / 1559', None, E + 'ciktilar/tur9_reaktif_0.012.txt (alev.py)', 'eski çıktı dosyası; burada yeniden koşulmadı'),
 ('Tur 9 it.1000', 'Ortalama T, x 30–40 (K)', '1870', None, 'alev.py', 'çıktısı da kaydı da saklanmamış: yeniden üretilemez'), ('Tur 9', 'Aşağı akışın soğuması (K)', '≈210', None, 'bulunamadı', 'bu sayıyı veren betik ya da çıktı bulunamadı; dayanak olarak kullanılmamalı'),
 ('Tur 10 it500', 'Yapışık yay, 0,5 mm (%)', '95', Y5, 'soguk10.py', ''), ('Tur 10 it800', 'Swirler payı (%)', '21,6', SW, 'pay10.py', ''), ('Tur 10 it800', 'Basınç kaybı (%)', '4,5', P, 'soguk10.py', ''), ('Tur 10 it800', 'Yapışık yay, 0,5 mm (%)', '65', Y5, 'soguk10.py', ''),
 ('Tur 10', 'Swirler payı (%)', '21,5', SW, 'pay10.py', ''), ('Tur 10', 'Birincil pay (%)', '19,5', 'h01_debi_dagilimi/birincil_payı_%', 'pay10.py', ''), ('Tur 10', 'İkincil pay (%)', '23,4', 'h01_debi_dagilimi/ikincil_payı_%', 'pay10.py', ''), ('Tur 10', 'Basınç kaybı (%)', '4,48', P, 'soguk10.py', ''),
 ('Tur 10', 'Yapışık yay, 0,5 mm (%)', '64', Y5, 'soguk10.py', '120 açıda bir açı = %0,8'), ('Tur 10', 'Yapışık yay, 1,0 mm (%)', '77', Y1, 'soguk10.py', ''), ('Tur 10', 'Eksende geri akış (mm)', '1,5–45', 'h05_geri_akis/eksen_geri_akış_x_mm', 'soguk10.py', ''),
 ('Tur 10', 'Komşu jetle çarpışma yeri (sektör açısı)', '+19° (it. 500), +15° (it. 600)', None, E + 'kopma/z4.py + carpisma.py; çıktı kopma/ciktilar/carpisma_tur10.txt', 'betik sonradan yeniden yazıldı; o işte yeniden koşulup aynı değerler bulundu, burada koşulmadı'),
 ('Tur 11 it.500', 'Basınç kaybı (%)', '4,2', lambda: kayip(18, 500), 'soguk10.py', 'giriş basıncı serisinden'), ('Tur 11 it.500', 'Swirler payı (%)', '20,5', None, 'pay10.py', 'kayıt diskte yok: yeniden üretilemez'),
 ('Tur 11 soğuk', 'Swirler payı (%)', '20,9', SW, 'debip.py / pay10.py', 'it. 557'), ('Tur 11 soğuk', 'Basınç kaybı (%)', '4,3', P, 'soguk10.py', 'it. 557'),
 ('Tur 11 it.571', 'En yüksek sıcaklık (K)', '1328', lambda: tmaks(18, 571), 'çözücü günlüğü, "T gas min/max"', ''),
 ('Tur 11 it.1057', 'Ortalama T, x 10–20 / 20–30 / 30–40 / 40–50 / 50–65 (K)', '1256 / 1428 / 1701 / 1823 / 1738', None, E + 'ciktilar/r11_0.01057.txt (alev.py)', ESKI + ' (patch biterken)')] + [
 ('Tur 11 it1257', 'Ortalama T, x %s (K)' % r, v, c(i), 'alev.py', '') for i, r, v in ((1, '10–20', '990'), (2, '20–30', '1162'), (3, '30–40', '1534'), (4, '40–50', '1719'), (5, '50–65', '1710'))] + [
 ('Tur 11 it1257', 'Yanamayacak kadar zengin hacim, x 10–20 (%)', '84', 'h07_karisim/zengin_hacim_x10-20_%', 'karisim.py', 'yakıt dengesi kapanmıyor: olduğundan zengin'), ('Tur 11 it1257', 'Basınç kaybı (%)', '6,95', P, 'soguk10.py', ''),
 ('Tur 11 it.1457', 'Swirler kanalında ters akış: derinlik (mm), hız (m/s), sıcaklık (K)', '≈4; ≈12; 610–740', None, E + 'kopma/kanal/kanal_oku.py + karsilastir.py; çıktı kopma/kanal/ciktilar/karsilastir.txt', ESKI),
 ('Tur 11 it.1757', 'Yakıt: buharlaşan / verilen / çıkan (g/s)', '1,67 / 1,75 / 2,52', None, 'hesap/h16_yakit_dengesi.py', 'bu kayıt için h16 burada koşulmadı; en yakın kayıt it. 1657: ' + ' / '.join(yaz(al(S['Tur 11 it1657'], 'h16_yakit_dengesi/' + k)) for k in ('buharlaşan_g_s', 'verilen_g_s', 'çıkan_Z_g_s'))),
 ('Tur 9', 'Yakıt buharı debisi, damlacık kaybı (%)', '0', 'h08_sprey/parsel_kaybı_%', 'çözücü günlüğü, "Parcel fate"', ''),
 ('Tur 8 it.1300', 'φ ve buharlaşmanın yeri', '(φ 4,2; %84’ü φ > 4’te)', None, E + 'kopma/z.py, z2.py', 'it. 1300 kaydı diskte yok: yeniden üretilemez. Betiklerin it. 1600 çıktısı kopma/ciktilar içinde')]
TAH = [('Swirler havasına göre φ: 2,3 → 1,3 (Tur 10/11 planı)', 'hesap/tahminler.py'), ('Tur 10 payı %24, kayıp %4,7; Tur 11 payı %23,7, kayıp %4,65', E + 'kopma/alan_orani.py (sonradan yeniden yazıldı; ilk hesap kaydedilmemişti)'), ('Tur 11’de φ ≈ 1,5 (yakıt 1,75 g/s, swirler havası 17,74 g/s)', 'hesap/tahminler.py'), ('Uç yarıçapı 9,0 → yaklaşık 9,5 mm', 'hesap/tahminler.py (kaba alan oranı); CAD işinin hesabı: ' + E + 'kopma/kanal/oneri12.py'), ('Tur 12 swirler payı %22–23, kanala geri akış yok', E + 'kopma/kanal/oneri12.py (sürtünmesiz akım tüpü hesabı)')]
L = ['# Sohbetteki Tur 9–11 yorumlarının sayıları nereden geldi?', '', '"Yeniden hesap" sütunu bu klasördeki `hesap/` koduyla bulut kopyasında yeniden üretildi. "Eski betik" yorum yazılırken kullanılan betiktir (`orijinal/tur7_11/`).', '**Uyarı:** Tur 7–11 reaktif koşularında yakıt dengesi kapanmıyor (`SONUCLAR.md`, h16). Karışım ve sıcaklık sayıları bu yüzden kesin değildir.', '', '| Koşu | Yorumdaki sayı | Değer | Yeniden hesap | Betik (yeni) | Eski betik / dosya | Not |', '|---|---|---|---|---|---|---|']
for t, ad, v, k, eski, n in R:
    if k is None: y, b = '–', '–'
    elif callable(k): y, b = yaz(k()), 'yorumlar.py'
    else: y, b = yaz(al(S[t], k)), next(f.name for f in (D / 'hesap').glob(k[:3] + '_*.py'))
    L.append('| ' + ' | '.join((t, ad, v, y, b, eski, n)) + ' |')
L += ['', '## Tahminler (CFD sonucu değil)', '', '| Tahmin | Hesaplayan |', '|---|---|'] + ['| %s | %s |' % q for q in TAH]
(D / 'YORUMLAR.md').write_text('\n'.join(L) + '\n', 'utf-8'); print(len(R), 'satır: YORUMLAR.md')
