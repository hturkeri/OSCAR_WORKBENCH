"""tablo.py: sonuclar/*.json dosyalarından tek özet tablo üretir: SONUCLAR.md ve sonuclar.csv (Excel'de açılır). Hesap yapmaz, yalnız dizer."""
import csv, json, sys
from pathlib import Path
K = Path(__file__).resolve().parent; TUR = json.loads((K / 'turlar.json').read_text('utf-8')); D = K.parent
S = {t: json.loads(y.read_text('utf-8')) for t in TUR if (y := D / 'sonuclar' / (t.replace(' ', '_') + '.json')).exists()}
def al(d, y):
    for k in y.split('/'):
        if d is None: return None
        d = d.get(k) if isinstance(d, dict) else d[int(k)] if int(k) < len(d) else None
    return d
SATIR = [('KOŞU', None),
 ('Tür', 'tip'), ('Hava (g/s, 45° sektör)', 'hava_g_s'), ('Yakıt (g/s, 45° sektör)', 'yakıt_g_s'), ('Giriş sıcaklığı (K)', 'T3_K'), ('Çıkış basıncı (Pa)', 'p_çıkış_Pa'), ('İterasyon', 'h13_ag_yakinsama/iterasyon'), ('Hücre sayısı', 'h13_ag_yakinsama/hücre'),
 ('Basınç oynaması, son 200 it. (%)', 'h13_ag_yakinsama/basınç_oynaması_%'), ('Kütle farkı (%)', 'h13_ag_yakinsama/kütle_farkı_%'), ('Debi ve basınç oturmuş mu?', 'h13_ag_yakinsama/oturmuş'),
 ('DEBİ DAĞILIMI (h01)', None), ('Swirler (g/s)', 'h01_debi_dagilimi/swirler_g_s'), ('Swirler payı (%)', 'h01_debi_dagilimi/swirler_payı_%'), ('Birincil delikler (%)', 'h01_debi_dagilimi/birincil_payı_%'), ('İkincil delikler (%)', 'h01_debi_dagilimi/ikincil_payı_%'), ('Seyreltme (%)', 'h01_debi_dagilimi/seyreltme_payı_%'), ('Son sıralar (%)', 'h01_debi_dagilimi/son_payı_%'),
 ('φ, yalnız swirler havasıyla', 'h01_debi_dagilimi/fi_yalnız_swirler'), ('φ, swirler + birincil havayla', 'h01_debi_dagilimi/fi_swirler_birincil'), ('φ, bütün hava', 'h01_debi_dagilimi/fi_genel'),
 ('BASINÇ KAYBI (h02)', None), ('Statik kayıp (%)', 'h02_basinc_kaybi/statik_kayıp_%'), ('Statik kayıp, son 200 it. (%)', 'h02_basinc_kaybi/statik_kayıp_son200_%'), ('Toplam basınç kaybı (%)', 'h02_basinc_kaybi/toplam_kayıp_%'), ('Liner iki yanı farkı (%)', 'h02_basinc_kaybi/liner_dp_%'),
 ('SWIRL (h03)', None), ('Swirl sayısı, x = -2 mm', 'h03_swirl_sayisi/S_x-2'), ('Swirl sayısı, x = 0,9 mm', 'h03_swirl_sayisi/S_x0,9'), ('Geometrik swirl sayısı', 'h03_swirl_sayisi/S_geometrik'), ('Akış açısı, x = -2 mm (°)', 'h03_swirl_sayisi/akış_açısı_x-2_derece'),
 ('KUBBEYE YAPIŞMA (h04)', None), ('Yapışık yay, 0,5 mm (%)', 'h04_kubbe_yapisma/yapışık_yay_%_0.5mm'), ('Yapışık yay, 1,0 mm (%)', 'h04_kubbe_yapisma/yapışık_yay_%_1.0mm'), ('Dışa giden akışın kubbeye yapışan payı (%)', 'h04_kubbe_yapisma/akışın_kubbeye_yapışan_payı_%'), ('Kubbe boyunca hız, 0,5 mm (m/s)', 'h04_kubbe_yapisma/duvar_hızı_ort_m_s_0.5mm'),
 ('GERİ AKIŞ (h05)', None), ('Eksende geri akış x (mm)', 'h05_geri_akis/eksen_geri_akış_x_mm'), ('Eksende en küçük u_x (m/s)', 'h05_geri_akis/eksen_min_ux_m_s'), ('Geri akış hacmi, x 0–30 (%)', 'h05_geri_akis/geri_akış_hacmi_x0-30_%'), ('En büyük geri debi, x < 30 (g/s)', 'h05_geri_akis/en_büyük_geri_debi_x<30_g_s'), ('Swirler kanalına geri debi, x = -2 (g/s)', 'h05_geri_akis/kanala_geri_debi_x-2_g_s'),
 ('SİMETRİ (h11)', None), ('Üst/alt vorteks farkı (%)', 'h11_simetri_duzgunluk/ayna_farkı_%'), ('Çıkış hızı düzgünlüğü γ', 'h11_simetri_duzgunluk/düzgünlük_gama_x-2'), ('Dilim debisi değişimi (%)', 'h11_simetri_duzgunluk/CoV_45°_dilim_%'),
 ('ALEV (h06)', None), ('Karar', 'h06_alev_tutunma/karar'), ('En yüksek sıcaklık (K)', 'h06_alev_tutunma/T_maks_K')] + [('Ortalama T, x %s mm (K)' % r, 'h06_alev_tutunma/dilimler/%d/T_ort_K' % i) for i, r in enumerate(('0–10', '10–20', '20–30', '30–40', '40–50', '50–65'))] + [('1500 K üstü hacim, x 10–30 (%)', 'h06_alev_tutunma/sıcak_pay_x10-30_%'), ('1500 K üstü hacim, x 30–50 (%)', 'h06_alev_tutunma/sıcak_pay_x30-50_%'), ('Alev merkezi x (mm)', 'h06_alev_tutunma/alev_merkezi_x_mm'),
 ('YAKIT DENGESİ (h16)', None), ('Verilen yakıt (g/s)', 'h16_yakit_dengesi/verilen_g_s'), ('Buharlaşan (g/s)', 'h16_yakit_dengesi/buharlaşan_g_s'), ('Çıkıştan geçen, Z ile (g/s)', 'h16_yakit_dengesi/çıkan_Z_g_s'), ('Yakıt dengesi kapanıyor mu?', 'h16_yakit_dengesi/kapanıyor'),
 ('KARIŞIM (h07, yakıt dengesi kapanmıyorsa fazla zengin)', None), ('φ, x 0–30 mm', 'h07_karisim/fi_x0-30_kütle_ort'), ('Fazla zengin hacim, x 10–20 (%)', 'h07_karisim/zengin_hacim_x10-20_%'), ('Buharlaşma merkezi x (mm)', 'h07_karisim/buharlaşma_merkezi_x_mm'), ('φ > 4 yerde buharlaşan (%)', 'h07_karisim/buharlaşma_fi>4_%'), ('Yerel karışmamışlık', 'h07_karisim/yerel_karışmamışlık'),
 ('SPREY (h08)', None), ('Buharlaşan/verilen kütle (%)', 'h08_sprey/buharlaşan_%'), ('Parsel kaybı (%)', 'h08_sprey/parsel_kaybı_%'), ('D32 (mikron)', 'h08_sprey/D32_mikron'), ('Sıvı nüfuzu, %95 (mm)', 'h08_sprey/sıvı_nüfuzu_%95_mm'),
 ('ÇIKIŞ (h09)', None), ('Çıkış sıcaklığı T4 (K)', 'h09_cikis/T4_K'), ('Mach', 'h09_cikis/Mach_ort'), ('Desen katsayısı PF', 'h09_cikis/PF'), ('CO (g/kg yakıt)', 'h09_cikis/EI_CO_g_kg'), ('Yanma verimi (%)', 'h09_cikis/yanma_verimi_%'), ('Çıkış değerleri kullanılabilir mi?', 'h09_cikis/güvenilir'),
 ('LİNER METALİ, KORELASYONLA TAHMİN (h17)', None), ('Dış liner, ortalama (K)', 'h17_liner_sicakligi/dış/ort_K'), ('Dış liner, en sıcak (K)', 'h17_liner_sicakligi/dış/maks_K'), ('Dış liner, en sıcak yer x (mm)', 'h17_liner_sicakligi/dış/maks_yeri_x_mm'), ('İç liner, ortalama (K)', 'h17_liner_sicakligi/iç/ort_K'), ('İç liner, en sıcak (K)', 'h17_liner_sicakligi/iç/maks_K'), ('Kubbe, en sıcak (K)', 'h17_liner_sicakligi/kubbe/maks_K'), ('Dış liner YSZ yüzeyi, en sıcak (K)', 'h17_liner_sicakligi/dış/YSZ_yüzeyi_maks_K'), ('İç liner YSZ yüzeyi, en sıcak (K)', 'h17_liner_sicakligi/iç/YSZ_yüzeyi_maks_K'), ('Dış liner bağ kaplaması, en sıcak (K)', 'h17_liner_sicakligi/dış/YSZ_bağ_arayüzü_maks_K'), ('İç liner bağ kaplaması, en sıcak (K)', 'h17_liner_sicakligi/iç/YSZ_bağ_arayüzü_maks_K'),
 ('SÜRELER VE YÜKLEME (h12)', None), ('Kalış süresi, alev tüpü (ms)', 'h12_sureler_yukleme/kalış_süresi_tüm_ms'), ('Kalış süresi, x < 30 (ms)', 'h12_sureler_yukleme/kalış_süresi_birincil_x<30_ms'), ('Isı yoğunluğu (MW/m³·atm)', 'h12_sureler_yukleme/ısı_yoğunluğu_MW_m3_atm'), ('Türbülans şiddeti, x < 30 (%)', 'h12_sureler_yukleme/türbülans_şiddeti_x<30_%'), ('Karışma süresi k/ε, x < 30 (ms)', 'h12_sureler_yukleme/karışma_süresi_x<30_ms'), ('Damköhler (ortanca)', 'h12_sureler_yukleme/Damköhler_ortanca')]
def yaz(v):
    if v is None: return ''
    if isinstance(v, bool): return 'evet' if v else 'HAYIR'
    if isinstance(v, list): return '…'.join(yaz(x) for x in v)
    if isinstance(v, (int, float)): return ('%d' % round(v) if abs(v) >= 1000 or v == int(v) else '%.1f' % v if abs(v) >= 10 else '%.2f' % v if abs(v) >= .1 else '%.3f' % v if abs(v) >= .001 else '0').replace('.', ',')
    return str(v)
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    T = list(S); G = ('PF', 'EI_CO_g_kg', 'yanma_verimi_%')
    R = [(a, ['geçersiz' if y.split('/')[-1] in G and al(S[t], 'h09_cikis/güvenilir') is False else yaz(al(S[t], y)) for t in T] if y else None) for a, y in SATIR]
    with open(D / 'sonuclar.csv', 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, delimiter=';'); w.writerow(['Büyüklük'] + T); [w.writerow([a] + (v or [''] * len(T))) for a, v in R]
    def tab(T1):
        i = [T.index(t) for t in T1 if t in T]; L = ['| Büyüklük | ' + ' | '.join(T[j] for j in i) + ' |', '|---|' + '---|' * len(i)]
        for a, v in R:
            if v is None: L.append('| **%s** |' % a + ' |' * len(i))
            elif any(v[j] for j in i): L.append('| %s | ' % a + ' | '.join(v[j] or '–' for j in i) + ' |')
        return '\n'.join(L)
    e = [t for t in T if t.split()[1] in ('1', '2', '4', '5', '6')]; y = [t for t in T if t not in e]; bas = (K / 'sonuclar_bas.md').read_text('utf-8') if (K / 'sonuclar_bas.md').exists() else ''
    d = ['## Delik sıraları', '', '| Koşu | Liner | x (mm) | Bölge | Sektörde delik | Çap (mm) | Debi (g/s) | Pay (%) | Hız (m/s) | C_d | J | Ölçülen nüfuz (mm) |', '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for t in dict.fromkeys(('Tur 1', 'Tur 8', 'Tur 9', 'Tur 10', 'Tur 11 it1657', *T[-1:])):
        J = {(z['liner'], z['x_mm']): z for z in al(S.get(t), 'h10_jet_nufuzu/sıralar') or []}
        for z in al(S.get(t), 'h01_debi_dagilimi/sıralar') or []:
            j = J.get((z['liner'], z['x_mm']), {}); d.append('| ' + ' | '.join([t] + [yaz(q) for q in (z['liner'], z['x_mm'], z['bölge'], z['sektörde_delik'], z['çap_mm'], z['debi_g_s'], z['pay_%'], z['jet_hızı_m_s'], z['Cd'], j.get('J'), j.get('nüfuz_ölçülen_mm'))]) + ' |')
    (D / 'SONUCLAR.md').write_text(bas + '\n## Tur 1–6 (soğuk, 22 g/s, 300 K, 101 325 Pa)\n\n' + tab(e) + '\n\n## Tur 7 ve sonrası\n\n' + tab(y) + '\n\n' + '\n'.join(d) + '\n', 'utf-8'); print(len(R), 'satır,', len(T), 'koşu')
