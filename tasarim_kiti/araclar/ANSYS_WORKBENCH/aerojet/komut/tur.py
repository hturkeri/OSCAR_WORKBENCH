"""tur.py: turların durumu ve kaydı.
  durum [tur]                   her turun hangi aşamada olduğu (yalnız okur)
  yeni <tur> --onceki <tur>     turN klasörünü açar: önceki çizim betiğinin kopyası + plan.md (var olanın üzerine yazmaz)
  bekle <tur> --it 500 [--dk 9] istenen iterasyonun kaydı yazılana kadar bekler (0 yazıldı, 3 koşu durdu, 4 süre doldu)
  kayit <tur> [--it 500]        ölçülecek kaydı hesap/turlar.json'a ekler (varsayılan: son kayıt)
  karsilastir "<kayıt A>" "<kayıt B>"  iki kaydın hesaplarını yan yana, hedeflerle birlikte yazar"""
import argparse, json, re, time
from ortak import AERO, DP, DT, KOK, KURAL, TURLAR, bos_gb, dur, kayitlar, kosu, mcfd, model_oku, son_iterasyon, sys, tur_klasoru, tur_no, vaka
K, C = KURAL['kosu'], KURAL['calisma_sarti']; TJ = AERO / 'hesap/turlar.json'

def durum(a):
    L = [tur_no(a.tur)] if a.tur else sorted({int(m[1]) for p in TURLAR.glob('tur*') if (m := re.fullmatch(r'tur(\d+)', p.name)) and int(m[1]) >= 7})
    T = json.loads(TJ.read_text('utf-8'))
    for n in L:
        d = tur_klasoru(n); f = d / 'ag/foamCase/constant/polyMesh/faces'; k = d / 'kural.json'; q = []
        q.append('CAD ' + ('var' if (d / 'cc.step').is_file() else 'yok')); u = None
        if k.is_file(): u = [a for a, v in json.loads(k.read_text('utf-8'))['kurallar'].items() if not v['uygun']]; q.append('kurallar ' + ('uygun' if not u else 'UYMUYOR: %s' % u))
        q.append('ağ ' + ('var' if f.is_file() else 'ayarı hazır' if (d / 'ag/mesh.cfg').is_file() else 'yok')); s = ''
        for v in mcfd(n):
            c = v / 'solution/case'; z = kayitlar(c); q.append('%s %s, it. %s, kayıtlar %s' % (v.name, kosu(c)[0], son_iterasyon(c), [i for i, _ in z][-4:] or 'yok'))
        o = [t for t in T if re.match(r'Tur %d\b' % n, t)]; q.append('ölçülen: %s' % (', '.join(o) or 'yok')); print('Tur %d  %s' % (n, ' | '.join(q)))
    print('C: diskinde boş yer %.1f GB' % bos_gb())

def yeni(a):
    n, m = tur_no(a.tur), tur_no(a.onceki); d, e = TURLAR / ('tur%d' % n), tur_klasoru(m)
    if d.exists(): dur('%s zaten var' % d)
    b = e / ('tur%d_yap.py' % m)
    if not b.is_file(): dur('önceki çizim betiği yok: %s' % b)
    s = b.read_text('utf-8'); s = re.sub(r'\btur%d(?=[_.])' % m, 'tur%d' % n, s); s = re.sub(r'\bTur %d\b(?= yanma)' % m, 'Tur %d' % n, s)
    d.mkdir(parents=True); (d / ('tur%d_yap.py' % n)).write_text(s, 'utf-8')
    Z = KURAL['zorunlu']; (d / 'plan.md').write_text('# Tur %d planı\n\nÖnceki tur: Tur %d\n\n## Ölçülen sorun\n\n## Değişecek ölçüler\n\n| Ölçü | Tur %d | Tur %d | Neden |\n|---|---|---|---|\n\n## Beklenen sonuç (sayıyla)\n\n## Zorunlu kurallar\n\n- Kubbe sacı %.1f mm; birincil delik uzaklığı ≥ %.1f × kubbe yüksekliği; köşe duvarı ≤ %.0f°; göbek r = %.1f mm düz; tek parça, katmanlı imalat.\n\n## Sonuç\n' % (n, m, m, n, Z['kubbe_kalinligi_mm']['değer'], Z['birincil_uzaklik_orani']['değer'], Z['kose_duvari_acisi_derece']['en_çok'], Z['gobek_yaricapi_mm']['değer']), 'utf-8')
    print('açıldı:', d); print('Betikte "Tur %d" geçen açıklamaları ve değişecek ölçüleri elle düzeltin.' % m)

def bekle(a):
    c = vaka(tur_no(a.tur)) / 'solution/case'; son = time.time() + a.dk * 60; goz = 0
    while True:
        z = [i for i, _ in kayitlar(c)]
        if z and z[-1] >= a.it: time.sleep(12); print('kayıt hazır: it. %s (istenen %d)%s' % (z[-1], a.it, '' if a.it in z else '; istenen kayıt silinmiş, en yakını alınmalı')); return
        d = kosu(c)[0]; goz = 0 if d == 'çalışıyor' else goz + 1
        if goz > 3: print('koşu ilerlemiyor: %s, it. %s' % (d, son_iterasyon(c))); sys.exit(3)
        if time.time() > son: print('süre doldu: it. %s, kayıtlar %s' % (son_iterasyon(c), z)); sys.exit(4)
        time.sleep(15)

def parametre(n):
    y = tur_klasoru(n) / ('tur%d.mitcad' % n)
    if not y.is_file(): dur('CAD dosyası yok: %s' % y)
    P = {p['name']: p for p in json.loads(y.read_text('utf-8'))['parameters']}; f = lambda ad: float(re.match(r'\s*([\d.]+)', P[ad]['expression'])[1])
    return f('SW_r_tip'), f('SW_Vane_angle')

def kayit(a):
    n = tur_no(a.tur); v = vaka(n); z = dict(kayitlar(v / 'solution/case'))
    if not z: dur('%s içinde eksiksiz kayıt yok' % v.name)
    it = a.it or max(z)
    if it not in z: dur('it. %d kaydı yok; var olanlar: %s' % (it, sorted(z)))
    r, w = parametre(n); f = model_oku(v)['models']; sicak = f['dpm']['enabled'] and it * DT > min(i['start_time'] for i in f['dpm']['injections']) + 1e-9
    ad = 'Tur %d it%d' % (n, it); T = json.loads(TJ.read_text('utf-8'))
    T[ad] = {'vaka': (v / 'solution/case').relative_to(KOK).as_posix(), 'zaman': z[it], 'tip': 'reaktif' if sicak else 'soğuk', 'yakıt_g_s': C['sektor_yakit_kg_s'] * 1000 if sicak else 0, 'hava_g_s': C['sektor_hava_kg_s'] * 1000, 'T3_K': C['T3_K'], 'p_çıkış_Pa': C['p_Pa'], 'r_uç_mm': r, 'kanat_açısı': w, 'kubbe': '10°'}
    TJ.write_text('{\n' + ',\n'.join(' %s: %s' % (json.dumps(k, ensure_ascii=False), json.dumps(q, ensure_ascii=False)) for k, q in T.items()) + '\n}\n', 'utf-8')
    print('eklendi: "%s" (%s)' % (ad, T[ad]['tip'])); print('Sıradaki: hepsi.py --tur "%s", tablo.py, sekil.py "%s"' % (ad, ad))

def karsilastir(a):
    sys.path.insert(0, str(AERO / 'hesap'))
    from tablo import S, SATIR, al, yaz
    for t in (a.tur, a.ikinci):
        if t not in S: dur('"%s" için sonuç yok; ölçülenler: %s' % (t, list(S)))
    A, B = S[a.tur], S[a.ikinci]; print('| Büyüklük | %s | %s | Fark |\n|---|---|---|---|' % (a.tur, a.ikinci)); bas = None
    for ad, y in SATIR:
        if y is None: bas = ad; continue
        p, q = al(A, y), al(B, y)
        if p is None and q is None: continue
        if bas: print('| **%s** | | | |' % bas); bas = None
        say = all(isinstance(k, (int, float)) and not isinstance(k, bool) for k in (p, q)); print('| %s | %s | %s | %s |' % (ad, yaz(p) or '–', yaz(q) or '–', yaz(q - p) if say else ''))
    print('\nÇalışma hedefleri (Claude\'un seçimi, zorunlu kural değil), %s:' % a.ikinci); H = KURAL['hedef']; pay = al(B, 'h01_debi_dagilimi/swirler_payı_%')
    if pay is not None: h = H['swirler_payi_%']; print('- swirler payı %%%.1f, hedef %%%g–%g: %s' % (pay, h['en_az'], h['en_çok'], 'içinde' if h['en_az'] <= pay <= h['en_çok'] else 'DIŞINDA'))
    k = al(B, 'h02_basinc_kaybi/statik_kayıp_%')
    if k is not None: h = H['statik_kayip_soguk_%']; print('- statik kayıp %%%.2f, soğukta hedef < %%%g: %s' % (k, h['en_çok'], ('içinde' if k < h['en_çok'] else 'DIŞINDA') if B['tip'] == 'soğuk' else 'bu kayıt reaktif, soğuk kayıtla karşılaştırın'))
    d = al(B, 'h16_yakit_dengesi/kapanıyor')
    if B['tip'] == 'reaktif': print('- yakıt dengesi: %s' % ('kapanıyor' if d is True else 'KAPANMIYOR; φ ve sıcaklık değerlerinden kesin sonuç çıkarmayın' if d is False else 'hesaplanamadı'))

if __name__ == '__main__':
    A = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = A.add_subparsers(dest='is_', required=True)
    p = s.add_parser('durum'); p.add_argument('tur', nargs='?')
    p = s.add_parser('yeni'); p.add_argument('tur'); p.add_argument('--onceki', required=True)
    p = s.add_parser('bekle'); p.add_argument('tur'); p.add_argument('--it', type=int, required=True); p.add_argument('--dk', type=float, default=9)
    p = s.add_parser('kayit'); p.add_argument('tur'); p.add_argument('--it', type=int)
    p = s.add_parser('karsilastir'); p.add_argument('tur'); p.add_argument('ikinci')
    A = A.parse_args(); globals()[A.is_](A)
