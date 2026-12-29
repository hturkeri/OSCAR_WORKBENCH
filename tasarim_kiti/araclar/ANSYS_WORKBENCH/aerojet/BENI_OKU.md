# Aerojet hesap klasörü

## Tasarım turu komutları (Claude Code)

Bir kez `komutlari_kur.bat` dosyasını çalıştır: komutları `komut/skills/` klasöründen `.claude/skills/` klasörüne kopyalar. Sonra `basla.bat` dosyasına çift tıkla (ya da bu klasörde `claude` yaz) ve komutu yaz. MiHAD penceresi açıksa değişiklikler orada görünür. İlk açılışta klasöre güven ve MCP sunucuları için onay sorulur.

| Komut | Ne yapar |
|---|---|
| `/tasarla <istek>` | Bütün turu yürütür: kural, CAD, kesit onayı, ağ, soğuk, reaktif, ölçüm, sonraki öneri. `/tasarla devam 13` yarım turu sürdürür |
| `/durum` | Turlar hangi aşamada, koşu nerede, diskte ne kadar yer var |
| `/oner <sorun>` | Son sonuçlardan yeni ölçüler önerir, bir şey başlatmaz |
| `/cad 13 <ölçüler>` | Yeni CAD, kural ölçümü ve kesit resmi |
| `/kural 13` | Zorunlu kuralları STEP dosyasından ölçer |
| `/ag 13` | Ağı önceki turun ayarlarıyla üretir ve denetler |
| `/soguk 13` | CFD hücresini kurar, koşuyu başlatır, it. 500'de soğuk akışı ölçer |
| `/reaktif 13` | Aynı koşunun spreyli bölümünü izler, yakıt dengesini ve alevi ölçer |
| `/olc 13 500` | 16 hesap, özet tablo ve kesit resimleri |
| `/degerlendir "Tur 12 it500" "Tur 13 it500"` | İki kaydı karşılaştırır |

Komutların metni `komut/skills/` (değiştirince `komutlari_kur.bat` yeniden çalıştırılır), betikleri `komut/`, ortak kurallar `CLAUDE.md`, sayısal sınırlar `komut/kurallar.json` içindedir. `kurallar.json` içindeki "hedef" bölümü Claude'un seçimidir, zorunlu kural değildir.

## Hesaplar

| Ne arıyorsan | Dosya |
|---|---|
| Tur tur bütün sonuçlar | `SONUCLAR.md`, Excel için `sonuclar.csv` |
| Her hesabın tanımı ve formülü, yapılamayanlar | `HESAPLAR.md` |
| Sohbetteki Tur 9–11 yorumlarının sayıları nereden geldi | `YORUMLAR.md` |
| Hesapları yapan kod | `hesap/` |
| Tur komutlarının betikleri | `komut/` |
| Bütün ayrıntılı sayılar (kesitler, delik sıraları, dilimler) | `sonuclar/*.json` |
| Bugüne kadarki betiklerin değiştirilmemiş kopyaları ve eski ölçüm çıktıları | `orijinal/` |

## Çalıştırma

Sayıları Python betikleri hesaplar; yapay zekâ yalnız kodu yazar ve sonucu yorumlar. Gereken: Python 3, numpy, scipy. `ANSYS_WORKBENCH` klasöründe:

```bat
.venv\Scripts\python.exe aerojet\hesap\hepsi.py --tur "Tur 10"
.venv\Scripts\python.exe aerojet\hesap\tablo.py
```

- Yeni bir tur ya da kayıt eklemek için `hesap/turlar.json` içine bir satır ekle (vaka klasörü, zaman, hava, yakıt, sıcaklık, basınç, swirler ölçüsü).
- İki kayıt arasındaki değişim için `hesap/zaman_degisimi.py "Tur 11 it1257" "Tur 11 it1657"`.
- Tur 12 kesit resmi: `py -3.11 aerojet\hesap\kesit_ciz.py`. CAD'in STEP dosyalarını OCP (`cadquery-ocp`, OpenCASCADE) ile z = 0'da keser, matplotlib ile çizer; sonuç `sonuclar/tur12_kesit.png`. OCP 7.9 ile denendi, 8 sürümünde çalışmaz.
- **Liner metal sıcaklığı:** `hesap/h17_liner_sicakligi.py` (ısı taşınımı ve ışınım korelasyonları + sac içinde iletim), resimler `hesap/liner_ciz.py`:
  `.venv\Scripts\python.exe aerojet\hesap\hepsi.py --tur "Tur 12 it1200" --hesap h17` ve `.venv\Scripts\python.exe aerojet\hesap\liner_ciz.py "Tur 12 it1200"`. İki kaydı karşılaştırmak için `hesap/liner_karsilastir.py "Tur 12 it1200" "Tur 12 it2000"`. Malzeme, yayıcılık ve is varsayımları h17'nin başındaki `VARSAYIM` sözlüğündedir; gerçek değerleri öğrenince oradan değiştir. MiHAD eski kayıtları sildiği için yeni bir koşuda `turlar.json`'a güncel kaydı ekle. Çözücü iterasyon ortalaması yazdıysa kayda `"ortalama": true` ekle (örnek: "Tur 13 ortalama"); o zaman TMean, UMean, phiMean ... okunur. Üç boyutlu resim: `hesap/liner_3b.py "Tur 13 ortalama"` (önce `pip install pyvista`). Kaplama (TBC): kayda `"h17": {"ysz_mm": 0.4, "bag_mm": 0.1}` ekle (örnek: "Tur 13 ortalama TBC"); kaplamalı–kaplamasız karşılaştırma `hesap/liner_tbc.py "Tur 13 ortalama TBC"`.
- **Liner yapısal analizi (gerilme, kalıcı şekil değişimi, kaplama soyulması, ısıl burkulma):** `hesap/yapisal/` (CalculiX; açıklama ve kaynaklar oradaki `BENI_OKU.md`). Sonuçlar `sonuclar/Tur_13_yapisal*`, `Tur_14_yapisal*`, `Tur_13_14_burkulma.txt`, `Tur_14_burkulma.png`. Bulutta koşuldu, bu bilgisayarda denenmedi.
- Tek hesap için `--hesap h03,h04`. Tur başına bir dakikadan kısa sürer, yaklaşık 2 GB bellek ister.
- Kod, vakaların kopyaları üzerinde bulutta denendi; `hepsi.py` bu bilgisayarda henüz çalıştırılmadı (Tur 11 koşusu sürüyordu).
- Vaka dosyaları yalnız okunur. MiHAD son iki kaydı tuttuğundan `Tur 11 it1257` ve `it1657` diskten silinmiş olabilir; sonuçları `sonuclar/` içinde durur.

## orijinal/ içindeki bilinen hatalar (dosyalar değiştirilmedi)

- `tur7_11/debip.py`: x ≥ 57 mm deliklerini eğik duvarda çift sayar, toplam 92 g/s çıkar. Swirler, x = 13/27 ve x = 40 değerleri doğrudur. h01'de düzeltildi, toplam 85 g/s'ye kapanıyor.
- `tur7_11/pay10.py`: yalnız Tur 10–11 için geçerlidir. h01 bütün turlarda geçerlidir.
- `tur7_11/karisim.py`: geri debiyi basamaklı yüzeyden aldığı için dönen akışta olduğundan büyük verir. h05 hücre hızından alır.
- Çoğu eski betikte dosya yolları sabittir; kayıt olarak saklandılar, yeni işte `hesap/` kullanılmalı.
