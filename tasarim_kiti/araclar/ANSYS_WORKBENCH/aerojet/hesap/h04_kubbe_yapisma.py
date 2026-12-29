"""Swirler jetinin kubbeye (dome) yapışması. İki ayrı ölçü:
1) YAPIŞIK YAY % (projede kullanılan tanım, soguk10.py): kubbe duvarından eksen yönünde 0,5 ve 1,0 mm uzakta, swirler ekseninden
   r = 13,5–19 mm'de 12 yarıçap × 120 açı (3° aralık). Duvara paralel dışa hız s = cosα·u_r + sinα·u_x, yarıçap boyunca ortalama;
   ortalaması > 0 olan açıların yüzdesi yapışık yaydır. Sektör açısı 22°'yi geçen noktalar sayılmaz.
   Duvar: Tur 10–11'de x = 2,57 + (r − 13,01)·tan10°; öteki turlarda aynı ölçü için duvar yeri ağın duvar yüzlerinden bulunur.
2) AKIŞIN KUBBEYE YAPIŞAN YÜZDESİ (bu klasörde eklenen tanım): swirler ekseni çevresinde rs = 16 mm silindirinden dışa geçen kütle debisinin,
   kubbe duvarından en çok 4 mm uzakta geçen payı:  100·Σ_{h<4mm} max(ρu_r,0) / Σ_{h<25mm} max(ρu_r,0)
   100 = dışa giden akışın tamamı kubbeyi izliyor. Swirler havasına oranı da ayrıca verilir (sürüklenen gaz yüzünden 100'ü geçebilir)."""
import numpy as np
from aero_oku import YS

def duvar(s, r, th):
    """Swirler ekseninden r uzaklıkta kubbenin sıcak yüzünün x'i: duvar yüzleri arasından, alev tüpü tarafında, eksene bakan yüzler."""
    from scipy.spatial import cKDTree
    k = np.concatenate([np.arange(b, b + n) for a, (n, b) in s.yama.items() if a.startswith('wall')]); f = s.fc[k]; n = s.Sf[k] / np.linalg.norm(s.Sf[k], axis=1)[:, None]
    m = s.tup[s.own[k]] & (n[:, 0] < -.7) & (f[:, 0] > -1) & (f[:, 0] < 9); f = f[m]; assert m.sum() > 50
    P = np.stack([YS + r * np.cos(th), r * np.sin(th)], -1); d, i = cKDTree(f[:, 1:]).query(P.reshape(-1, 2), k=4); w = 1 / (d + .05); return ((f[i, 0] * w).sum(1) / w.sum(1)).reshape(P.shape[:-1])

def hesapla(s):
    U, rho = s.al('U', 3), s.al('rho'); th = np.radians(np.arange(0, 360, 3)); d = {}; r = np.linspace(13.5, 19, 12); Rg, Tg = np.meshgrid(r, th, indexing='ij'); xa = duvar(s, Rg, Tg)
    x0 = np.median(xa, 1); eg = np.polyfit(r, x0, 1)[0]
    if s.bilgi.get('kubbe') == '10°': xw = 2.57 + (Rg - 13.01) * np.tan(np.radians(10)); al = np.radians(10); d['duvar'] = 'formül (10°)'; d['duvar_ağdan_fark_mm'] = float(np.abs(xw - xa).mean())
    else: xw = np.broadcast_to(np.polyval(np.polyfit(r, x0, 2), r)[:, None], Rg.shape); al = np.arctan(eg); d['duvar'] = 'ağdan'
    d['duvar_eğimi_derece'] = float(np.degrees(al)); e = np.stack([0 * th, np.cos(th), np.sin(th)], 1)
    for of in (.5, 1.):
        P = Rg[..., None] * e[None] + np.stack([xw + of, 0 * xw + YS, 0 * xw], -1); V, _ = s.nokta(P.reshape(-1, 3)); V = V.reshape(P.shape)
        u = np.cos(al) * (V * e[None]).sum(-1) + np.sin(al) * V[..., 0]; u[np.abs(np.degrees(np.arctan2(P[..., 2], P[..., 1]))) > 22] = np.nan
        o = np.nanmean(u, 0); a = '%.1fmm' % of; d['yapışık_yay_%_' + a] = 100 * float((o > 0).mean()); d['duvar_hızı_ort_m_s_' + a] = float(o.mean()); d['duvar_hızı_min_m_s_' + a] = float(o.min())
        d['kopuk_açılar_' + a] = np.degrees(th[o <= 0]).round().astype(int).tolist()
    # akış payı: rs = 16 mm silindiri
    h = np.arange(.125, 25, .25); xw16 = np.interp(16, r, xw.mean(1)); P = 16 * e[:, None] + np.stack([xw16 + h, 0 * h + YS, 0 * h], 1)[None]; i = s.agac().query(P.reshape(-1, 3))[1]
    g = np.maximum(rho[i] * (U[i] * np.repeat(e, len(h), 0)).sum(1), 0).reshape(len(th), -1); q = g * 16e-3 * np.radians(3) * .25e-3 * 1e3
    d['dışa_akış_rs16_g_s'] = float(q.sum()); d['akışın_kubbeye_yapışan_payı_%'] = float(100 * q[:, h < 4].sum() / q.sum()); d['kubbeye_yakın_akış_g_s'] = float(q[:, h < 4].sum())
    d['kubbeye_yakın_akış_swirler_oranı_%'] = float(100 * q[:, h < 4].sum() / s.kes_q[s.kes_tip == 'swirler'].sum())
    return d
