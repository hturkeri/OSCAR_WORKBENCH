"""Required generated inputs of the five project FGM solvers (OpenFOAM v2106)."""
from pathlib import Path
import numpy as np

THERMO_FIELDS=('T_K','rho_kg_m3','cp_J_kg_K','mu_Pa_s','lambda_W_m_K',
    'omega_C_kg_m3_s','C','C_u','C_b','h_J_kg','h_min_J_kg','h_ad_J_kg',
    'h_max_J_kg','R_J_kg_K','cv_J_kg_K','hc_J_kg')

def verify_generated_inputs(stage,options,solid_names=()):
    stage=Path(stage);cht=options.solver.startswith('cht')
    spray='Spray' in options.solver or options.solver=='sprayFGMFoam'
    base=Path('constant')/options.region if cht else Path('constant')
    required=[base/name for name in ('fgmTable','table.npz','tableMetadata.json',
        'fgmProperties','thermophysicalProperties','turbulenceProperties',
        'radiationProperties','fgmControlDict.inc')]
    if spray:required += [base/'fgmCarrierThermo',base/'fgmCarrierThermo.json',base/'sprayCloudProperties']
    if spray or cht:required.append(Path('constant/g'))
    required += [Path('constant')/name/'thermophysicalProperties' for name in solid_names]
    missing=[str(p) for p in required if not (stage/p).is_file() or not (stage/p).stat().st_size]
    if missing:raise ValueError('Eksik solver girdileri: '+', '.join(missing))
    with np.load(stage/base/'table.npz',allow_pickle=False) as data:
        fields=list(map(str,data['columns']))
        if len(fields)!=len(set(fields)):raise ValueError('Tekrarlanan solver tablo alanı')
        missing=set(THERMO_FIELDS)-set(fields)
        if missing:raise ValueError('Eksik solver thermo alanları: '+', '.join(sorted(missing)))
    external=['mesh ve patch sınır koşulları','0: Zmean, Zvar, C, ha, T, p, U',
        'system/controlDict, fvSchemes, fvSolution ve kütüphane yükleme girdileri']
    if spray:external.append('0/Ydefault.carrier ve OpenFOAM sıvı özellik modeli')
    if cht:external.append('constant/regionProperties, tüm bölgelerin mesh/alanları, arayüz eşleşmeleri; korunacak katı thermo/radyasyon ayarları')
    if options.radiation:external.append('0/G, G çözücü ayarları ve radyasyon sınır koşulları')
    if options.turbulence!='laminar':external.append('0/k, epsilon, nut, alphat ve duvar koşulları')
    return dict(generated_inputs_verified=True,files=[p.as_posix() for p in required],
        thermo_fields=list(THERMO_FIELDS),external_case_inputs=external,
        scope='Generated FGM/thermo inputs only; not a complete runnable case or solver validation.')
