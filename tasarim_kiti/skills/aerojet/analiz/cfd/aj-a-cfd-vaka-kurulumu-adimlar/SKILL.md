---
name: aj-a-cfd-vaka-kurulumu-adimlar
description: "CFD vaka kurulumu: Adımlar. Ağı hazır bir yanma odası sektörü için MiHAD CFD vakasını (periyodik sektör, sınır koşulları, türbülans, FGM, sprey, ışınım, CHT) kurmak ya da var olan kurulumu denetlemek gerektiğinde kullan."
---

# CFD vaka kurulumu — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cfd-vaka-kurulumu-amac`, `aj-a-cfd-vaka-kurulumu-girdiler`, `aj-a-cfd-vaka-kurulumu-kabul-olcutleri`, `aj-a-cfd-vaka-kurulumu-kurulumun-guvenilm`, `aj-a-cfd-vaka-kurulumu-sik-hatalar`, `aj-a-cfd-vaka-kurulumu-ornek-ornek-sayila`.

1. **Durumu oku.** `ui_state` (hangi vaka açık, yazılmamış değişiklik var mı, açık iletişim kutusu var mı), sonra `case_get`
   (sınırlar, malzemeler, çözücü uygulaması, çözüm başlatılmış mı). Proje düzeyinde `describe_project` hangi hücrenin hangi
   ağa bağlı olduğunu gösterir.
2. **Yeni hücre gerekiyorsa** (Workbench): `add_system` ile ağ kaynağı ve CFD sistemi, `connect_cells` ile ağ → Kurulum bağı,
   `set_cell_settings` ile koşu ayarları (çekirdek sayısı, iterasyon, başlangıç kaynağı), sonra `save_project`. Şablon adlarını
   `describe_project` çıktısından ya da kullanıcıdan öğren; uydurma. Var olan bir turun hücresini değiştirme: yeni tur yeni
   hücredir.
3. **Alan adlarını katalogdan al.** Her bölüm için `settings_catalog(section)` çağır; alan yolu, türü ve seçenekleri oradan
   gelir (yol sözdizimi örneği: `general.time`, `models.viscous.model`, `boundaries[inlet].vel_mag`, `run.cores`). Katalogda
   görmediğin yolu yazma.
4. **Sektör ve periyodiklik.** İki yan yüz dönel periyodik (cyclic) çift olmalı; dönme ekseni motor eksenidir, açı
   360/sektör sayısıdır. `case_get` ile iki yüzün birbirinin komşusu olduğunu ve yüz sayılarının eşit olduğunu doğrula.
5. **Sınır koşulları** (`settings_get` ile oku, `settings_set` ile yaz):
   - Giriş: kütle debisi girişi, T3. Sektör debisi = tam halka debisi / sektör sayısı; bu bölmeyi bir araç ya da ister
     dosyası verir, asistan elle yapmaz.
   - Çıkış: basınç çıkışı. Geri akış sıcaklığı ve karışım oranı gerçekçi olmalı (reaktifte çıkıştan soğuk hava çekilmesi
     T4'ü bozar).
   - Duvarlar: kaymaz. Temel reaktif vakada adyabatik; ışınım açılacaksa duvarlara sıcaklık ya da yayıcılık verilir (aşağıda).
   - Türbülans girişi: şiddet ve uzunluk ölçeği isterlerden.
6. **Modeller.** Türbülans (ör. k-ω SST ya da realizable k-ε; seçimi kayda yaz). Soğuk aşamada yanma ve sprey kapalı.
   Reaktif aşamada: FGM tablosu, ayrık faz (sprey enjektörü `settings_add_item` ile eklenir), istenirse ışınım (WSGG, P1),
   emisyon ve is modelleri. Model pencerelerini kullanıcıya göstermek için `outline_open`.
7. **Işınım açılacaksa.** Duvarlara sıcaklık ver ya da hiç ısı kaybetmemesi istenen duvarın yayıcılığını 0 yap; ısı akısı 0
   olan duvar gazdan ışınımla ısı çeker. `check_case` bu duvarları listeler.
8. **CHT ise.** Her metal bölgeye malzeme ata (atanmazsa çelik varsayılır ve uyarı çıkar), ortak duvarların *Coupled*
   kaldığını doğrula, dış duvar koşulunu (taşınım/ışınım) gir. CHT ağında WSGG ışınımı, emisyon ve is modeli kullanılamaz.
9. **Koşu ayarları.** İterasyon sayısı, kayıt aralığı, çekirdek sayısı, sprey başlangıç iterasyonu, iterasyon ortalaması
   (salınan akışta OTDF ve liner için gerekir).
10. **Denetle.** `check_case` çağır; her hata ve uyarıyı kullanıcıya aktar. Hata varken ilerleme.
11. **Yaz (onay gerekir).** `case_write` vakayı diske yazar. Süren ya da bitmiş bir koşunun Kurulum'unu yeniden yazmak
    koşuyu baştan başlatır; bu yüzden önce kullanıcıya ne olacağını söyle ve onay al.
12. **Kayıt düş.** Hangi ayarı neden seçtiğini, varsayımları ve `check_case` uyarılarını turun plan notuna yaz.
    `ui_screenshot` ile kurulum ekranını kullanıcıya göster.

### Araçlar
`ui_state`, `case_get`, `case_open`, `settings_catalog`, `settings_get`, `settings_set`, `settings_add_item`,
`settings_remove_item` (onay), `check_case`, `case_write` (onay), `outline_open`, `ui_screenshot`, `ui_watch`, `undo`, `redo`;
Workbench: `describe_project`, `add_system`, `connect_cells`, `set_cell_settings`, `save_project`; hedefler için `kurallar`.
