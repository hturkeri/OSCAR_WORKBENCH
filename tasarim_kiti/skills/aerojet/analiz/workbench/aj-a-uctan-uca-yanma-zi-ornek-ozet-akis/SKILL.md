---
name: aj-a-uctan-uca-yanma-zi-ornek-ozet-akis
description: "Uçtan uca yanma odası zinciri: Örnek (özet akış). Yanma odası için MitCad STEP dışa aktarımından polyMesher ağına, MiHAD Corrected çözüm hücresine ve ölçüme kadar uzanan çok araçlı Workbench iş akışını onay kapılarıyla yürütme."
---

# Uçtan uca yanma odası zinciri — Örnek (özet akış)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-uctan-uca-yanma-zi-amac`, `aj-a-uctan-uca-yanma-zi-zincir`, `aj-a-uctan-uca-yanma-zi-adimlar-ve-kapilar`, `aj-a-uctan-uca-yanma-zi-sema-kurulumu-4-ad`, `aj-a-uctan-uca-yanma-zi-cozum-hucresi-ayar`, `aj-a-uctan-uca-yanma-zi-denetimler`, `aj-a-uctan-uca-yanma-zi-sik-hatalar`.

```
tur_durum()                                  -> koşan iş yok, boş disk yeterli
(CAD + kural + ağ: ilgili skill setleri; ağ sonucu kabul)
apply_operations(dry_run=true, operations=[biçim A])   -> önizleme: 2 yeni sistem
(öğrenci: evet) apply_operations(dry_run=false, ...)   -> sistemler E, F
hucre_ayarla("F2", {"run_mode": "parallel", "nprocs": 6, "init_source": "none"})
vaka("hazirla", "19", "18"); vaka("kontrol", "19")     -> 0
(öğrenci: evet) proje_kaydet()
plan_update(scope="cell", target="F2")
(öğrenci: evet) guncelle("F2")                         -> update_id
guncelleme_durumu(update_id)  ... finished=true
tur_bekle("19", 500); tur_kayit("19", 500); olc("Tur 19 it500")
```
Örnekteki tur numaraları, harfler ve ayar değerleri biçimi göstermek içindir.
