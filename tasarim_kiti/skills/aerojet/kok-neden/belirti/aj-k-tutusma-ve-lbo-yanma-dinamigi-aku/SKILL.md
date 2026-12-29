---
name: aj-k-tutusma-ve-lbo-yanma-dinamigi-aku
description: "Tutuşma, alev tutunma ve zayıf sönme (LBO): Yanma dinamiği / akustik (nitel; etiket `dinamik` — yeni etiket önerisi). Alev tutunmuyor, aşağı akışa kayıyor, tutuşmuyor ya da zayıf sönme (LBO) payı yetersiz olduğunda geri akış bölgesi, birincil bölge karışım oranı, sprey ve yükleme kanıtlarıyla nedeni"
---

# Tutuşma, alev tutunma ve zayıf sönme (LBO) — Yanma dinamiği / akustik (nitel; etiket `dinamik` — yeni etiket önerisi)

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-tutusma-ve-lbo-belirti-tanimi`, `aj-k-tutusma-ve-lbo-kanit-tablosu`, `aj-k-tutusma-ve-lbo-fiziksel-mekanizma`, `aj-k-tutusma-ve-lbo-atesleme-fizigi-ve`, `aj-k-tutusma-ve-lbo-aday-tasarim-degis`, `aj-k-tutusma-ve-lbo-sik-akil-yurutme-h`, `aj-k-tutusma-ve-lbo-kisa-ornek-ogretic`.

- Kararlı RANS çözümüyle **hesaplanamaz**; LES/URANS ya da ölçüm gerekir. Sayı verme.
- Şüphe işaretleri: oturmayan ve periyodik oynayan basınç (`h13.basınç_oynaması_%`), kayıttan kayda yer değiştiren
  alev (`karsilastir` → h06 alanları), LBO'ya yakın fakir çalışma.
- Nitel mekanizma: ısı salımı dalgalanması ile oda akustiğinin aynı fazda bağlaşması; φ dalgalanması ve girdap
  kopması tipik sürücülerdir. Öneri düzeyi: alev tutunmasını sağlamlaştır, fakir sınırdan uzaklaş; kesin tanı için
  zamana bağlı çözüm iste.
- Dikkat: oynayan basınç önce `oturmamis` şüphesidir; dinamik diyebilmek için oynamanın iterasyonla sönmediği ve
  düzenli olduğu gösterilmelidir.

### Doğrulama ölçüsü
- `h06.karar` alevin birincil bölgede/kubbeye yakın tutunduğunu söylemeli; `h06.sıcak_pay_x10-30_%` ≥ 30;
  `h06.alev_merkezi_x_mm` < 30.
- `h01.swirler_payı_%` 22–27; PZ φ yaklaşık 0.9–1.2 (`hava_dagilimi` → `bolgeler`).
- `h05.kanala_geri_debi_x-2_g_s` ~0; `h03.S_x-2` 0.6 üzerinde.
- İki ardışık kayıtta alev yeri değişmiyor (`karsilastir`).
