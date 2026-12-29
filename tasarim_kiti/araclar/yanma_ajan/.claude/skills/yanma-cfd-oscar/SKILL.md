---
name: yanma-cfd-oscar
description: OSCAR / MiHAD CFD (MiHAD Workbench MCP sunucusu workbench) ile yanma odası sektör CFD kurulumu, çözümü ve 1D tahminlerle karşılaştırma (PF, ΔP, duvar sıcaklığı, delik debileri, NOx).
---
# OSCAR / MiHAD CFD

Workbench MCP: `server_info` → `read_doc` (KULLANIM, ISTERLER, SPEC) → `open_workbench`/`create_project` → `add_system` (şablon `fluid_flow` = MiHAD CFD/OpenFOAM+FGM, `fluid_flow_private` = OSCAR Private C++ çözücü; geometri için `geometry_mitcad` veya `external_data` STEP) → `connect_cells` → `set_cell_settings` → `update` → `get_update_status(wait_sec)` döngüsü → `save_project`.

## Kurulum
- Sınır koşulları: sentezde `oscar_plan.json` (sektör başına delik debileri). Mevcut geometride tam akış hacmi (CC) kullanılır: giriş = difüzör çıkışı kütle debisi ṁ/n_inj, T3; çıkış = statik basınç P3(1−ΔP3-4/P3); periyodik 360/n_inj.
- Yakıt: swirler merkezinden sprey (SMD isterden) veya ön buharlaşmış; yanma FGM tablosu (bilesenler/oscar/fgm).
- Sıra: (1) soğuk akış → delik debilerini `analiz.json → siralar[].m` ile kıyasla (hedef ±%5; sapma Cd modelini kalibre eder), (2) yanmalı.

## Karşılaştırma
Sonuçlardan `cfd_results.json` üret (`T4_mean_K`, `T_exit_max_K`, `dP34_P3`, `T_wall_max_K{dis,ic}`, `EI_NOx`) → `python -m combustor compare-cfd runs/<ad>/tasarim.json cfd_results.json`. Korelasyon sabiti değişikliğini kullanıcıya öner; onaysız `correlations.json`'u değiştirme.
