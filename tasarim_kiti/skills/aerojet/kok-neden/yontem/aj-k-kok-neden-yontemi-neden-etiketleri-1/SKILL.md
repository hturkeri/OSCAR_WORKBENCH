---
name: aj-k-kok-neden-yontemi-neden-etiketleri-1
description: "Kök neden yöntemi: Neden etiketleri (14 etiketlik sınıflandırma). Bir ister sağlanmadığında belirtiden kök nedene giden ortak yöntemi (belirti → güvenilirlik kapısı → kanıt → en çok üç sıralı neden → tek değişkenli tasarım değişikliği → doğrulama ölçüsü) uygular ve hangi konu skill'ine geçileceğini "
---

# Kök neden yöntemi — Neden etiketleri (14 etiketlik sınıflandırma)

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-kok-neden-yontemi-ne-zaman-kullanili`, `aj-k-kok-neden-yontemi-temel-kurallar`, `aj-k-kok-neden-yontemi-adimlar`, `aj-k-kok-neden-yontemi-cevap-bicimi`, `aj-k-kok-neden-yontemi-sik-akil-yurutme-h`, `aj-k-kok-neden-yontemi-kisa-ornek-ogretic`.

| Etiket | Anlamı | Tipik kanıt | Konu skill'i |
|---|---|---|---|
| `seyreltme` | Seyreltme jetleri yetersiz nüfuz ediyor | h09 `PF` yüksek, seyreltme `nüfuz/kanal` düşük | cikis-profili-otdf |
| `dengesiz` | Dış ve iç liner hava dağılımı dengesiz | dış/iç `nüfuz/kanal` ve pay farkı, `profil_katsayısı` yüksek | cikis-profili-otdf |
| `kapanma` | Yakıt/kütle dengesi kapanmıyor | h16 `kapanıyor` hayır, h09 `güvenilir` hayır | sayisal-guvenilirlik |
| `sw_dusuk` | Swirler payı hedefin altında (PZ zengin) | h01 `swirler_payı_%` düşük, PZ φ yüksek | birincil-bolge-ve-hava-dagilimi |
| `sw_yuksek` | Swirler payı hedefin üstünde (PZ fakir) | `swirler_payı_%` yüksek, PZ φ düşük, h06 alev aşağıda | birincil-bolge-ve-hava-dagilimi |
| `kubbe` | Kubbe akışı yüzeyden kopuyor | h04 `yapışık_yay_%_0.5mm` düşük | liner-sicakligi |
| `liner` | Liner metal sıcaklığı sınırı aşıyor | h17 `maks_K`, `>1200K_alan_%` | liner-sicakligi |
| `kayip_yuksek` | Açıklık alanı küçük, kayıp yüksek | h02 `statik_kayıp_%` hedef üstü | basinc-kaybi |
| `kayip_dusuk` | Liner basınç düşümü düşük, nüfuz/karışım zayıf | h02 `liner_dp_%` düşük, `nüfuz/kanal` düşük | basinc-kaybi |
| `oturmamis` | Çözüm oturmamış | h13 `oturmuş` hayır | sayisal-guvenilirlik |
| `co` | İkincil bölgede CO oksidasyonu tamamlanmıyor | h09 `yanma_verimi_%` düşük, `EI_CO_g_kg` yüksek | yanma-verimi-co |
| `cd` | Delik C_d düşük | `delik_siralari` içinde bir sıranın `Cd` değeri | karisim-ve-jet-nufuzu |
| `gobek` | Swirler göbeğinden kanala geri akış | h05 `kanala_geri_debi_x-2_g_s` | tutusma-ve-lbo |
| `saglikli` | Belirgin arıza yok | bütün hedefler sağlanıyor, koşu oturmuş | — |

### Yeni etiket önerileri (mevcut 14'lü sette yok; derste eklenebilir)

| Etiket | Durum | Anlamı | Not |
|---|---|---|---|
| `tutusma` | yeni etiket önerisi | Ateşleme koşulunda alev çekirdeği oluşmuyor / yayılmıyor | tek kayıttan kesinleşmez |
| `lbo` | yeni etiket önerisi | Zayıf sönme payı yetersiz | ek reaktif koşular gerekir |
| `sprey` | yeni etiket önerisi | Atomizasyon/buharlaşma yetersiz, duvar ıslanması (UHC) | h08 |
| `nox` | yeni etiket önerisi | Birincil bölge sıcak ve uzun kalışlı; NOx eğilimi yüksek | bu CFD modeliyle hesaplanamaz, yalnız eğilim |
| `dinamik` | yeni etiket önerisi | Yanma kararsızlığı / akustik bağlaşım şüphesi | RANS ile hesaplanamaz, nitel |

### Önerinin iki yönlü değerlendirmesi <!-- kit-ek-2026-12 -->
Öğrencinin ya da kendi önerini değerlendirirken olumlu ve olumsuz etkileri birlikte yaz (ör. delik büyütme: tek jette
nüfuz ↑, toplam alan ↑ → liner ΔP ve J ↓). Net etkiyi kafadan değil `sweep`/`tune` ya da `aerojet_ister_analiz`
çıktısıyla söyle. Alternatif hipotezi verilerle ele ve ayırt edici ölçümü (ör. çıkışta Z dağılımı) öner.
