"""tahminler.py: CFD'den gelmeyen, elle yapılmış ön tasarım TAHMİNLERİ. Sonuç değildir.
1) φ (yalnız swirler havası) = yakıt/hava / f_st.   f_st: hesaplarda 1/14,92 = 0,0670 (n-dodekan).
2) Alan oranı: C_d ve Δp dağılımı sabit → debi ∝ alan;  pay' = pay·k/(1 + pay·(k − 1)),  k = A'/A.
   (Bütün delikleri içeren biçimi: orijinal/tur7_11/kopma/alan_orani.py.)
3) Kanat arası alan yalnız halka alanıyla: k = (r_uç'² − r_g²)/(r_uç² − r_g²); kanat kalınlığı ve açı değişmez kabul edilir."""
F = 1 / 14.92
fi = lambda yakit, hava: yakit / hava / F
if __name__ == '__main__':
    import sys; sys.stdout.reconfigure(encoding='utf-8')
    print('φ, Tur 9 swirler havası 11,6 g/s (it. 500 ölçümü)      : %.2f' % fi(1.75, 11.6))
    print('φ, Tur 10 planı, tahmini 20,3 g/s                       : %.2f' % fi(1.75, 20.3))
    print('φ, Tur 11 planı, tahmini 20,1 g/s                       : %.2f' % fi(1.75, 20.1))
    print('φ, Tur 11 ölçülen 17,74 g/s (it. 557)                   : %.2f' % fi(1.75, 17.74))
    p, rg = .209, 4.6; k = (9.5 ** 2 - rg ** 2) / (9.0 ** 2 - rg ** 2); q = p * k / (1 + p * (k - 1))
    print('Uç yarıçapı 9,0 → 9,5 mm: alan oranı %.3f, swirler payı %%20,9 → %%%.1f, φ %.2f (kaba tahmin, ±%%10)' % (k, 100 * q, fi(1.75, 85 * q)))
