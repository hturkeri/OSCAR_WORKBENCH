---
name: aj-a-workbench-proje-se-denetimler
description: "Workbench proje şeması: Denetimler. MiHAD Workbench proje şemasını (sistemler, hücreler, bağlar, durumlar, canlı kip ve dosya kipi) MCP araçlarıyla okuyup doğru hedefe ve doğru hücre başvurusuna karar verme."
---

# Workbench proje şeması — Denetimler

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-workbench-proje-se-amac`, `aj-a-workbench-proje-se-kavramlar`, `aj-a-workbench-proje-se-hucre-basvurusu`, `aj-a-workbench-proje-se-hucre-durumlari-st`, `aj-a-workbench-proje-se-kipler-ve-hedef`, `aj-a-workbench-proje-se-yontem`, `aj-a-workbench-proje-se-ornek`.

- Yanıttaki `mode` (`live` / `file`) beklediğin kip mi?
- `sessions[].busy` true ise değişiklik yapma; `dirty` true ise kaydedilmemiş değişiklik var, öğrenciye bildir.
- Silme sonrası her yanıttaki `relettered` eşlemesini (`{"B": "A"}`) uygula ya da `sid` / `cid` kullan.
- `describe_project` çıktısında `job_running` varsa proje kilitlidir.

### Sık hatalar
- Şemayı okumadan `A2` varsaymak: harfler projeye göre değişir.
- Silmeden sonra eski harfi kullanmak.
- Açık penceredeki projeye dosya kipinde yazmaya çalışmak (`[conflict]`): aynı yolu ya da `session` ver.
- `detail="full"` ile bağlamı doldurmak.
- Emekli şablonu önermek.
