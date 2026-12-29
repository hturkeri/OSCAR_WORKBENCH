# Yanma odası tasarım kiti (AeroJET · turbofan · turboşaft)

Gaz türbini yanma odalarında ortaya çıkan **tasarım, analiz, CAD, değişiklik ve kök neden** işlerini kurum içi bir model
sunucusu (vLLM ya da başka bir OpenAI uyumlu sunucu) ve opencode ile yürüten skill / ajan / hook / RAG sistemi.
Kit model kurmaz, eğitmez: yalnız sunucunun adresine bağlanır. `yanma_tasarimci_kiti`nin devamıdır; farkları:

| | Tasarımcı kiti | Tasarım kiti |
|---|---|---|
| Mimari | AeroJET (+ genel 1D) | AeroJET, turbofan çekirdeği, turboşaft (ters akışlı) |
| Skill | 54 büyük skill (7 kategori) | **401 mikro skill** (mimari → 5 grup → alt grup) |
| Ajan | 7 (şef + 6 uzman) | **23**: şef, 5 grup lideri, 16 alt uzman, denetçi |
| Ortak karar | şef birleştirir | **konsey**: alt uzmanlar ≤ 8 satırlık görüş kartı, lider sentez, denetçi vetosu |
| Örnek bankası | 38 280 örnek, tek BM25 JSON | **≈ 3,83 milyon örnek (100×)**, mimari başına SQLite FTS5 + eski 38 280'lik banka |
| Turboşaft hesabı | yok | `reverse-flow` komutu, `ters_akis_tasarla` ve `ters_akis_donus` araçları |

## Düşük token'lı sistem için yapı

```
Öğrenci ──> sef ──(mimari + grup)──> lider-tasarim ─┬─> t-isterler  t-boyut  t-hava-delik  t-swirler
                │                    lider-analiz  ─┼─> a-1d  a-cfd  a-ag  a-workbench
                │                    lider-cad     ─┼─> c-mitcad
                │                    lider-degisiklik ─> d-delik  d-donus
                │                    lider-kok-neden ──> k-yontem  k-belirti
                └──> denetci (ONAY / VETO)           (t-sogutma, t-performans, t-aerojet da lider-tasarim altında)
```

- **Mikro skill:** her biri tek bir bölüm (amaç, girdiler, adımlar, kabul ölçütleri, sık hatalar, örnek ...), çoğu
  50–300 kelime. Bir alt uzman yalnız kendi alt grubunun mikro skill'lerini görür; bağlam küçük kalır (8–32 bin token
  modeller için). Kimlik öneki mimariyi söyler: `or-` ortak, `aj-` AeroJET, `tf-` turbofan, `ts-` turboşaft; ikinci
  harf grup (`t` tasarım, `a` analiz, `c` CAD, `d` değişiklik, `k` kök neden, `y` yöntem). Tam liste:
  `SKILL_HARITASI.md`.
- **Konsey (`or-y-konsey-protokolu`, `or-y-gorus-karti`):** lider soruyu en çok 3 uzmana böler; her uzman
  `karar / kanit / guven / itiraz / soru` satırlarından oluşan kartı döner; araç kanıtlı görüş üstündür, çelişkide tek
  soruluk ikinci tur, yine çelişkide iki seçenek ödünleşimiyle şefe gider. Denetçi kanıtsız sayı, birim tutarsızlığı,
  geçerlilik dışı korelasyon ya da onaysız adım görürse veto eder.
- **Örnek bankası:** ajan işe başlamadan `rag_ornek_ara(sorgu, mimari=..., grup=..., tur=...)` ile yalnız kendi
  mimarisinin ve grubunun örneklerini, kısaltılmış (≤ 600 karakter cevap) alır.

## Örnek bankası (100×)

`uretim/` altındaki üreticiler bütün sayıları araçlardan alır; metinler kural tablolarından seçilir, aynı tohum aynı
veriyi verir.

1. `uretim/havuz.py` — pahalı 1D koşuları aileler hâlinde bir kez hesaplar (turbofan `yanma_odasi_tasarla`, turboşaft
   `ters_akis_tasarla`, AeroJET `aerojet_ister_analiz`; her aile bir taban ve tek değişkeni değişen 3 üye).
   Çıktı `veri/havuz/<mimari>.jsonl.gz` (kitle gelir).
2. `uretim/ornek_uret.py` — havuz ve ucuz araçlarla (FAR, alev sıcaklığı, A_ref, θ, hava dağılımı, swirler, Cd,
   burkulma, PF, dönüş kanalı) 11 örnek türü üretir: `arac`, `zincir`, `kok_neden`, `degisiklik` (önce–sonra),
   `konsey_kart`, `konsey_sentez`, `eksik_veri`, `onay`, `yonlendirme`, `kapsam` (geçerlilik dışı korelasyon), `kural`
   (ağ kalite kabulü). Çıktı `veri/ornekler/<mimari>/p*.jsonl.gz`.
3. `rag/ornek_fts.py kur` — `veri/ornek_dizin/ornek_<mimari>.sqlite` (FTS5, bm25).

Kök neden örnekleri `uretim/kok_neden_kurallari.py` tablosundan gelir: kontrol adı → belirti, kanıt alanları, en çok 3
neden, tek değişkenli öneri, beklenen etki **ve yan etki**, doğrulama ölçütü. Ölçülen değer ve sınır araç çıktısının
`kontrol_ayrinti` alanından okunur.

Örnekler depoya girmez (birkaç GB). **Veri paketi:** deponun Releases sayfasındaki `tasarim_kiti_veri.zip`
(520 MB, 80 parça dosya). İndirip kit klasörünün **üst** klasöründe açın; dosyalar `tasarim_kiti/veri/ornekler/`
altına gelir (depoyu `tasarim_kiti` adıyla klonlayın ya da zip'teki `tasarim_kiti/` önekini kendi klasör adınıza
göre açın). Kurulum iki yoldan birini izler:
- `veri/ornekler/` varsa (ayrı veri paketi) `kur.py` dizini kurar;
- yoksa `kur.py --uret` örnekleri kitle gelen havuzdan üretir (12 çekirdekte yaklaşık yarım saat), sonra dizinler.

## Kurulum

```
kur.bat vllm/Qwen/Qwen3-32B http://llm.kurum.local:8000/v1 VLLM_API_KEY D:\ANSYS_WORKBENCH
```
ya da doğrudan `python kur.py --hedef calisma --model ... --url ... [--uret]`. Anahtar dosyaya yazılmaz
(`{env:VLLM_API_KEY}`). vLLM'de araç çağırma açık olmalı (`--enable-auto-tool-choice --tool-call-parser hermes`).

## Araçlar

`araclar/yanma_ajan/` kitle gelir (combustor paketi + MCP sunucuları). Yeni araçlar:

| Araç | Ne yapar |
|---|---|
| `yanma-hesap_ters_akis_tasarla` | Turboşaft ters akışlı oda: örnek turboşaft isterinin tasarım noktası değiştirilerek 1D sentez + dönüş kanalı; zarf debinin kareköküyle ölçeklenir (varsayım çıktıda yazılır) |
| `yanma-hesap_ters_akis_donus` | 180° dönüş kanalı: hacim, sıcak yüzey, S/V, dönüş yüzey payı, K (yaklaşık), ΔP |
| `yanma-hesap_combustor` `reverse-flow` | Aynı dönüş hesabı komut satırından |
| bütün tasarım araçları | `kontrol_ayrinti`: geçmeyen kontrollerin değeri, sınırı, birimi, önemi |

Dönüş kanalı kayıp katsayısı (`combustor/data/reverse_flow.json`) **yaklaşık**tır; CFD ile doğrulanmalı.

## Testler

```
python -m unittest discover -s testler
```

## Bilinen sınırlar

- 1D korelasyonlar ön tasarım içindir ve `dogrulanmali`/`yaklasik` işaretlidir; kalibrasyon değişikliği onayla yapılır.
- Turboşaft tasarımı düz annular liner sentezine dönüş kanalı eklenerek yapılır; santrifüj difüzör ve deswirl ayrı
  hesaplanmaz (`dP_diffuser_over_P3` girdisiyle alınır). Ters akışlı MitCad geometri okuyucusu yoktur.
- Turbofan RQL/LPP ve SAF için kitte sayısal korelasyon yoktur; ajanlar yalnız nitel eğilim verir.
- Örnek bankası çözüm yolunu öğretir; örnekteki sayılar başka bir isteğe aittir (hook kopyayı yakalar).
