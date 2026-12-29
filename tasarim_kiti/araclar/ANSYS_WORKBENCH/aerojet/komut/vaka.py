"""vaka.py: yeni turun CFD hücresini hazırlar ve denetler. Hiçbir çözücü başlatmaz.
  hazirla <tur> --onceki <tur>  projedeki 'Tur N' MiHAD Corrected sistemine önceki turun ayarlarını ve FGM tablosunu koyar
                                (Kurulum hücresi güncellenmeden önce, yalnız boş klasöre)
  kontrol <tur>                 çalışma şartlarını, sprey / patch zamanını, FGM dosyalarını ve ayarları denetler
  bounded <tur>                 ÇÖZÜM vakasında Zmean, Zvar, C, ha taşınımından 'bounded' sözcüğünü kaldırır.
                                Çözücü başladıktan sonra, sprey başlamadan (it. 500) önce; her devam ettirmede yeniden yapılmalı"""
import argparse, json, re, shutil
from ortak import DP, DT, KURAL, PROJE, dur, gunluk, model_oku, son_iterasyon, sys, tur_no, vaka
K, C = KURAL['kosu'], KURAL['calisma_sarti']
FGM = ('fgmTable', 'fgmCarrierThermo', 'fgmCarrierThermo.json', 'table.npz', 'tableMetadata.json', 'foamstudio_fgm.json')

def hazirla(n, m):
    src = vaka(m); d = model_oku(src)
    S = [s for s in json.loads(PROJE.read_text('utf-8'))['systems'] if s['template_id'] == 'mihad_corrected' and re.match(r'Tur %d\b' % n, s['title'])]
    if len(S) != 1: dur('proje.wbpj içinde başlığı "Tur %d" ile başlayan %d MiHAD Corrected sistemi var, bir tane olmalı. Sistemi ekleyip projeyi kaydedin.' % (n, len(S)))
    D = DP / S[0]['dirname'] / 'setup/case'
    if (D / 'foamstudio.json').exists() or (D / 'constant/fgmTable').exists(): dur('%s dolu; üzerine yazılmadı' % D)
    q = [f for f in FGM if not (src / 'setup/case/constant' / f).is_file()]
    if q or not (src / 'setup/case/mechanism.yaml').is_file(): dur("kaynak vakada FGM dosyaları eksik: %s" % (q or 'mechanism.yaml'))
    yer = sum((src / 'setup/case/constant' / f).stat().st_size for f in FGM)
    if shutil.disk_usage(DP).free < 4 * yer + 3e9: dur('diskte yer az: %.1f GB boş' % (shutil.disk_usage(DP).free / 1e9))
    t = K['sprey_baslangic_it'] * DT; f = d['models']; f['dpm']['enabled'] = True; f['ignition'].update(enabled=True, start_time=t, duration=K['patch_sure_it'] * DT)
    for i in f['dpm']['injections']: i['start_time'] = t
    d['live']['droplets'] = True; d['run'].update(iterations=K['toplam_it'], cores=K['cekirdek']); d['iteration_count'] = 0
    d['title'] = 'Tur %d: %d kPa, %g g/s %d K, %s g/s %d K; sprey ve patch it. %d' % (n, C['p_Pa'] / 1000, C['sektor_hava_kg_s'] * 1000, C['T3_K'], ('%g' % (C['sektor_yakit_kg_s'] * 1000)).replace('.', ','), C['yakit_T_K'], K['sprey_baslangic_it'])
    f['fgm']['mechanism'] = (D / 'mechanism.yaml').as_posix()
    (D / 'constant').mkdir(parents=True, exist_ok=True)
    for a in FGM: shutil.copy2(src / 'setup/case/constant' / a, D / 'constant' / a)
    shutil.copy2(src / 'setup/case/mechanism.yaml', D / 'mechanism.yaml')
    (D / 'foamstudio.json').write_text(json.dumps(d, ensure_ascii=False, indent=2), 'utf-8')      # en son: yarım kalırsa tur bulunmasın
    print('hazır:', D, '| kaynak', src.name, '|', d['title']); print('Sıradaki: Kurulum hücresini güncelleyin, sonra vaka.py kontrol %d' % n)

def kontrol(n):
    V = vaka(n); d = model_oku(V); c = V / 'setup/case'; f = d['models']; B = {b['name']: b for b in d['boundaries']}; hata = 0
    def bak(ad, olan, ist):
        nonlocal hata
        iyi = abs(olan - ist) <= 1e-9 + 1e-6 * abs(ist) if isinstance(ist, float) else olan == ist; hata += not iyi; print('  %s  %-34s %s%s' % ('UYGUN  ' if iyi else 'UYMUYOR', ad, olan, '' if iyi else '   (istenen %s)' % ist))
    print('Vaka denetimi: %s, %s' % (V.name, d['title'])); I = f['dpm']['injections']; t = K['sprey_baslangic_it'] * DT
    bak('hava (kg/s, sektör)', B['inlet']['mass_flow'], float(C['sektor_hava_kg_s'])); bak('hava sıcaklığı (K)', float(B['inlet']['temperature']), float(C['T3_K']))
    bak('yakıt (kg/s, sektör)', float(sum(i['mass_flow'] for i in I)), float(C['sektor_yakit_kg_s'])); bak('yakıt sıcaklığı (K)', float(I[0]['temperature']), float(C['yakit_T_K']))
    p = [float(x) for x in re.findall(r'"operating_pressure": ([\d.e+]+)', json.dumps(d))]; bak('çalışma basıncı (Pa)', p[0] if p else None, float(C['p_Pa']))
    bak('sprey açık', f['dpm']['enabled'], True); bak('sprey başlangıcı (s)', float(I[0]['start_time']), t); bak('patch açık', f['ignition']['enabled'], True); bak('patch başlangıcı (s)', float(f['ignition']['start_time']), t)
    bak('damlacıklar canlı izlemede', d['live']['droplets'], True); bak('toplam iterasyon', d['run']['iterations'], K['toplam_it']); bak('tür modeli', f['species'], 'fgm')
    bak('eksik FGM dosyası', [a for a in FGM if not (c / 'constant' / a).is_file()], []); bak('ağ yazılmış', (c / 'constant/polyMesh/faces').is_file(), True); bak('başlangıç alanı yazılmış (0/U)', (c / '0/U').is_file(), True)
    sys.exit(2 if hata else 0)

def bounded(n):
    case = vaka(n) / 'solution/case'; y = case / 'system/fvSchemes'
    if not y.is_file(): dur('çözüm vakası daha kurulmamış; önce Çözüm hücresini başlatın')
    s = y.read_text('latin1'); r = re.compile(r'^(\s*div\(phi,(?:Zmean|Zvar|C|ha)\)\s+)bounded\s+(?=Gauss)', re.M); s2, k = r.subn(r'\1', s); it = son_iterasyon(case)
    if k: y.write_bytes(s2.encode('latin1'))
    print('%s: %s' % (y, '%d satırdan bounded kaldırıldı' % k if k else 'zaten kaldırılmış')); print('\n'.join(q for q in s2.splitlines() if re.search(r'div\(phi,', q)))
    if it is None: print('UYARI: çözücü günlüğü yok. Çözüm hücresi başlarken bu dosyayı yeniden yazar; başladıktan sonra komutu yineleyin.')
    elif it >= K['sprey_baslangic_it']: print('UYARI: koşu it. %d, sprey başlamış. Bu ana kadarki yakıt dengesi eski ayarla hesaplandı.' % it)
    g = gunluk(case)
    if g and 'fvSchemes' in g.read_text('latin1'): print("günlükte fvSchemes'in yeniden okunduğu görülüyor")
    else: print('Birkaç iterasyon sonra günlükte "Re-reading object fvSchemes" satırını arayın; yoksa çözücü değişikliği okumamıştır.')

if __name__ == '__main__':
    A = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); A.add_argument('is_', metavar='iş', choices=('hazirla', 'kontrol', 'bounded')); A.add_argument('tur'); A.add_argument('--onceki'); A = A.parse_args(); n = tur_no(A.tur)
    if A.is_ == 'hazirla': hazirla(n, tur_no(A.onceki)) if A.onceki else dur('--onceki gerekli')
    else: {'kontrol': kontrol, 'bounded': bounded}[A.is_](n)
