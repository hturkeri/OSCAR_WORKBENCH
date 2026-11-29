"""Audit the generated table and the written short CFD run (not validation)."""
from pathlib import Path
import json,re
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
base=ROOT/'output/SydneyEtF6';case=base/'axisymmetric2D'
execution=json.loads((case/'execution.json').read_text())
assert execution['simpleSprayFGMFOAM']['returncode']==0
log=(case/'log.simpleSprayFGMFOAM').read_text()
assert '\nEnd\n' in log and 'FOAM FATAL' not in log
times=sorted((p for p in case.iterdir() if p.is_dir() and re.fullmatch(r'[0-9.]+',p.name)),key=lambda p:float(p.name))
last=times[-1]; fields={}
for name in ['T','p','U','Zmean','Zvar','C','ha','rho','massSource','ZSource','CSource','fgm_hResidual','fgm_CResidual']:
    path=last/name
    if not path.exists():continue
    text=path.read_text()
    m=re.search(r'internalField\s+nonuniform\s+List<(\w+)>\s+(\d+)\s*\((.*?)\)\s*;',text,re.S)
    if m:
        values=np.fromstring(m[3].replace('(',' ').replace(')',' '),sep=' ')
        assert values.size==int(m[2])*(3 if m[1]=='vector' else 1)
    else:
        m=re.search(r'internalField\s+uniform\s+([^;]+);',text)
        assert m,path
        values=np.fromstring(m[1].replace('(',' ').replace(')',' '),sep=' ')
    assert values.size and np.isfinite(values).all(),path
    fields[name]={'min':float(values.min()),'max':float(values.max()),'finite':True}
meta=json.loads((base/'manifold-marinov/metadata.json').read_text())
assert all(f['status']=='solved' for f in meta['flame_attempts'])
table=json.loads((case/'constant/fgmCaseReport.json').read_text())
data=np.load(base/'pdf-marinov/table.npz');values=data['values'];columns=data['columns'].tolist()
assert np.isfinite(values).all()
states=json.loads((case/'case_summary.json').read_text())['states']
for name in ('jet','pilot'):
    assert np.min(np.abs(data['Zmean']-states[name]['Z']))<1e-12
species=[i for i,n in enumerate(columns) if n.startswith('Y_')]
ys=values[...,species]
sum_error=float(np.max(np.abs(ys.sum(axis=-1)-1)))
assert len(species)==57 and ys.min()>=-1e-12 and sum_error<1e-8
transfers=[float(x) for x in re.findall(r'FGM spray transfer \[kg/s\]: ([^;]+)',log)]
assert transfers and max(transfers)>0,'No evaporation coupled to FGM'
bounds=re.findall(r'FGM bounded queries .*?: (\d+), max \|h residual\|=([^,]+), max \|C residual\|=([^\s]+)',log)
report={'purpose':'Short integration smoke test, not converged or experimentally validated',
        'last_iteration':float(last.name),'execution':execution,'internal_fields':fields,
        'table_shape_Z_g_c_eta_fields':table['shape'], 'carrier_conservation':table['carrier_conservation'],
        'table_audit':{'all_finite':True,'species':len(species),'min_Y':float(ys.min()),'max_sum_Y_error':sum_error,'jet_and_pilot_Z_nodes_present':True},
        'flame_attempts':meta['flame_attempts'],
        'FGM_spray_transfer_kg_s_first_last':[transfers[0],transfers[-1]],
        'last_bounded_query':{'count':int(bounds[-1][0]),'max_h_residual_J_kg':float(bounds[-1][1]),'max_C_residual':float(bounds[-1][2])} if bounds else None,
        'limitations':['Coarse seven-Z manifold; grid sensitivity not established',
        'Adiabatic ethanol/air surrogate pilot replaces experimental acetylene/hydrogen pilot',
        'No downstream experimental comparison or steady convergence claim',
        'Original mechanism third-body overlap warnings retained without changing reaction rates']}
(case/'smoke_report.json').write_text(json.dumps(report,indent=2))
(case/'SONUC.txt').write_text(
    'Sydney EtF6 — kısa FGM entegrasyon denemesi\n\n'
    f'Mekanizma: LLNL Marinov etanol, 57 tür / 383 reaksiyon.\n'
    f'Üretici: bu projenin fgm.py ve pdf_table.py kodları.\n'
    f'Alev dilimleri: 7/7 çözüldü; zaman aşımı ve interpolasyonla doldurma yok.\n'
    f'PDF boyutu: 23 Zmean x 4 Zseg x 41 c x 7 eta.\n'
    f'Hesap: {last.name} SIMPLE iterasyonu; solver dönüş kodu 0.\n'
    f'Süre: {execution["simpleSprayFGMFOAM"]["elapsed_s"]:.1f} s.\n'
    f'İç hücre T aralığı: {fields["T"]["min"]:.2f}–{fields["T"]["max"]:.2f} K.\n'
    f'Son FGM sprey kütle kaynağı (5 derece): {transfers[-1]:.6g} kg/s.\n'
    f'Son sorguda sınırlandırılan hücre/yüz sayısı: {bounds[-1][0]}.\n'
    f'Maksimum C sınır aşımı: {float(bounds[-1][2]):.6g}.\n\n'
    'Bu sonuç bağlantının çalıştığını gösterir; yakınsamış veya deneyle\n'
    'doğrulanmış bir alev değildir. İç hücrelerde sıcak ve sürdürülen bir\n'
    'alev bu kısa koşuda gösterilemedi. C sınır aşımı ve tablo çözünürlüğü incelenmeden\n'
    'nicel FGM doğrulaması olarak kullanılmamalıdır. Pilot, deneydeki\n'
    'C2H2/H2 yerine etanol/hava ürün vekilidir. Wedge yanlarında damlacıklar\n'
    'için e=1, mu=0 elastik yansıma kullanılmıştır.\n',encoding='utf-8')
print(json.dumps(report,indent=2))
