---
name: aj-a-workbench-ag-hucre-sik-yapilan-hatala
description: "Workbench ağ hücresi: Sık yapılan hatalar. polyMesher ağını MiHAD Workbench projesindeki Ağ (mesh) hücresi üzerinden kurar; cfg'yi hücre ayarına yazar, boyutları parametreleştirir, güncellemeyi başlatıp izler ve çıktı parametrelerini okur."
---

# Workbench ağ hücresi — Sık yapılan hatalar

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-workbench-ag-hucre-amac`, `aj-a-workbench-ag-hucre-araclar`, `aj-a-workbench-ag-hucre-hucre-ayarlari-ve`, `aj-a-workbench-ag-hucre-prosedur`, `aj-a-workbench-ag-hucre-kontroller`.

- Hücrenin yazdığı `mesh.cfg` dosyasını elle düzenlemek: sonraki güncellemede `cfg_text`'ten yeniden yazılır.
  Kaynak `cfg_text`'tir.
- Canlı kipte çalışıp `save_project` çağırmamak.
- Güncelleme sürerken ayar değiştirmek (`locked`).
- Tasarım noktalarında yalnız `maxSize`'ı değiştirip bunu "seviye" saymak (bkz. seviye skill'i).
- Workbench'in başlattığı ağ işini `polymesher` `cancel_job` ile durdurmaya çalışmak: o yalnız kendi başlattığı
  işi durdurur; `cancel_update` kullan.

### Örnek (gerçek proje yapısı: aerojet_rans)
Ağ hücresi dosyası `aerojet_rans_files/dp0/Mesh-2/mesh/mesh.cfg`; hücre ayarındaki `cfg_text` şu satırla biter:

```
layers n 3 growth 1.2 transition 0.272 patches @walls
```

Workbench bunu yazarken `@walls` yerine bütün duvar yamalarını koyar
(`patches wall_jets wall_swirler_body wall_swirler_blade walls`) ve `geometry`, `patch`, `output openfoam foamCase`
satırlarını ekler.
