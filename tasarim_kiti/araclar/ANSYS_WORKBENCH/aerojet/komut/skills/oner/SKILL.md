---
name: oner
description: Ölçülen sonuçlardan bir sonraki Aerojet turu için ölçü değişikliği önerir; kuralları önceden hesaplar, hiçbir şey çizmez ya da başlatmaz.
argument-hint: "[çözülmesi istenen sorun]"
---
# /oner

İstek: $ARGUMENTS

1. Son turun sonuçlarını (`SONUCLAR.md`, `sonuclar\*.json`), `plan.md` dosyasını ve kesit resimlerini oku. Sorunu bir ölçümle tanımla.
2. Tek ana fikir seç, en çok üç ölçü değiştir; yoksa hangi değişikliğin işe yaradığı anlaşılmaz.
3. Etkiyi alan oranıyla kabaca hesapla ve hesabı göster. Yöntem: bir açıklığın debisi C_d · A ile orantılıdır, C_d son turun h01 çıktısındadır; yeni payları toplam 85 g/s'ye normalize et, kaybı (ΣC_d·A) oranının karesiyle ölçekle. Bunun tahmin olduğunu yaz.
4. Zorunlu kuralları öneri üzerinde sayıyla denetle (delik x sınırı, kubbe kalınlığı, 45°, göbek, tek parça baskı).
5. Yazılacaklar: sorun, değişecek ölçüler tablosu (şimdi / öneri / neden), beklenen sayılar, risk, önerinin yanlış olduğunu hangi ölçümün göstereceği. Varsa bir yedek seçenek.

Literatüre dayanan bir sayı kullanırsan ara ve kaynağını ver. Öneriyi uygulamak için kullanıcıya `/tasarla` komutunu söyle; kendin başlatma.
