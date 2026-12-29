---
name: aj-a-soguk-akis-analizi-adimlar
description: "Soğuk akış analizi: Adımlar. Yanmasız (soğuk) sektör çözümünü çalıştırıp hava debisi dağılımını, basınç kaybını, etkin Cd'yi, swirl sayısını, geri dolaşımı ve kubbe yapışmasını ölçmek ve reaktif aşamaya geçilip geçilmeyeceğine karar vermek gerektiğinde kullan."
---

# Soğuk akış analizi — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-soguk-akis-analizi-amac`, `aj-a-soguk-akis-analizi-girdiler`, `aj-a-soguk-akis-analizi-kabul-olcutleri`, `aj-a-soguk-akis-analizi-sonucun-guvenilmez`, `aj-a-soguk-akis-analizi-sik-hatalar`, `aj-a-soguk-akis-analizi-fizik-hatirlatmasi`, `aj-a-soguk-akis-analizi-ornek-ornek-sayila`.

1. **Başlatmadan önce.** `ui_state` / `describe_project` ile başka koşu olmadığını gör. `case_get` çözümün başlatılmış olup
   olmadığını söyler.
2. **Onay al.** "Çözücüyü başlatacağım; `initialize` var olan çözümü siler. Onaylıyor musunuz?" Onay yoksa durup bekle.
3. **Başlat.** MiHAD CFD penceresinden: `initialize` → `calculate`. Workbench hücresinden: Çözüm hücresinde `update`.
4. **İzle.** `job_wait` (ya da `get_update_status`) `finished=true` olana kadar yinelenir; arada `solver_log` /
   `tail_cell_log` ile kalıntılara bak. Kalıntı sonsuz ya da nan ise kullanıcıya bildir (durdurma kararı kullanıcınındır).
5. **Kaydı ölç.** Soğuk bölümün son kaydı için `olc(kayit)`; kayıt adını `kayitlar` verir. Aynı adla ölçülmüş kayıt varsa
   üzerine yazılacağını söyle ve onay al.
6. **Önce güvenilirlik.** `ozet(kayit, "h13")`: `oturmuş`, `kütle_farkı_%`, `basınç_oynaması_%`. Oturmamışsa aşağıdaki
   sayılar "ön değer" diye sunulur (bkz. `yakinsama-ve-guvenilirlik`).
7. **Hava dağılımı.** `ozet(kayit, "h01")` (swirler, birincil, ikincil, seyreltme, son payları; sıra sıra debi, çap, Cd) ve
   geometri değişmişse `hava_dagilimi(kayit)` (açıklıkları ağdan kendisi bulur; her sıranın PZ'ye geri dönen payı).
8. **Basınç kaybı.** `ozet(kayit, "h02")`: statik, toplam ve liner kaybı.
9. **Swirl ve geri dolaşım.** `ozet(kayit, "h03")` (swirler çıkışında S, akış açısı, geometrik S), `ozet(kayit, "h05")`
   (eksende geri akış aralığı, geri akış hacmi, swirler kanalına geri debi).
10. **Kubbe yapışması ve simetri.** `ozet(kayit, "h04")`, `ozet(kayit, "h11")`.
11. **Jetler.** `ozet(kayit, "h10")`: momentum akısı oranı J, nüfuz/kanal yüksekliği, Holdeman C.
12. **Resim.** `ciz(kayit, "kesit")` ya da `cfd_kesitler(kayit, alanlar="Ux,p")`; resim yolunu kullanıcıya ver, yorumu dönen
    sayılarla yap.
13. **Karşılaştır ve karar ver.** Önceki turla `karsilastir(a, b)` (soğuk soğukla). Hedef dışı kalanları yaz; reaktife geçiş
    önerisini gerekçesiyle sun.

### Araçlar
`initialize` (onay), `calculate` (onay), `update` (onay), `job_wait`, `get_update_status`, `solver_log`, `tail_cell_log`,
`watch_cell`, `kayitlar`, `olc`, `ozet`, `hava_dagilimi`, `ciz`, `cfd_kesitler`, `karsilastir`, `kurallar`.
