"""Yakıt dengesi (yalnız yakıtlı koşular), g/s:
  verilen     = enjektör debisi (sprayCloudProperties)
  buharlaşan  = Σ ZSource·V  (gaza kütle olarak geçen yakıt; günlükteki "FGM spray transfer" ile aynı olmalı)
  çıkan       = çıkış yamasında Σ phi·Zmean ;  çıkan_kütle = çıkış debisi − hava debisi (süreklilik denkleminden)
Oturmuş ve korunumlu bir çözümde çıkan = buharlaşan olur. fark = çıkan − buharlaşan.
  fark > 0 : ya biriken eski yakıt boşalıyordur (zamanla azalır) ya da Z denklemi yakıt üretiyordur.
x kesitlerindeki net Z akısı, buharlaşmanın bittiği yerden sonra artıyorsa üretim oradadır.
Kütle dengesi kapanıp Z dengesi kapanmıyorsa sorun yalnız Z denklemindedir. Proje bulgusu (24.12.2026, alev işi): Z taşınımındaki `bounded` şeması."""

def hesapla(s):
    y = s.bilgi.get('yakıt_g_s') or 0; Z = s.al('Zmean')
    if not y or Z is None: return None
    S = s.al('ZSource'); k = s.yama_yuz('outlet'); b = float((S * s.V).sum() * 1e-6) if S is not None else None; c = float((s.phi[k] * Z[s.own[k]]).sum())
    d = {'verilen_g_s': y, 'buharlaşan_g_s': b, 'çıkan_Z_g_s': c, 'çıkan_kütle_g_s': s.cikis - s.giris, 'çıkan/verilen': c / y, 'gazdaki_yakıt_mg': float((s.al('rho') * Z * s.V).sum() * 1e-3)}
    if b: d['fark_g_s'] = c - b
    N = []
    for x0 in (10, 20, 30, 50, 70, 100):
        f, i = s.kesit(x0); N.append({'x_mm': x0, 'net_Z_akısı_g_s': float((s.phi[f] * i * Z[s.yukari(f)]).sum())})
    d['kesitler'] = N; d['kapanıyor'] = bool(abs(c / y - 1) < .1); return d
