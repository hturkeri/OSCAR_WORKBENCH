"""Frozen-worker production-path audit for progress/source/grid policies."""
def main(destination):
    from pathlib import Path
    import json
    import numpy as np
    from fgm import Config,generate
    from pdf_table import generate as generate_pdf
    root=Path(destination);root.mkdir(parents=True,exist_ok=True)
    defaults=Config()
    assert (defaults.z_count,defaults.c_count,defaults.defect_number)==(32,101,11)
    assert defaults.progress=='CO:1,CO2:1'
    # Small flame grid exercises the same packed production code, with a real
    # reactive interior flame. Full requested dimensions are checked in the UI.
    cfg=Config(z_count=3,c_count=7,defect_number=5,max_cpu=2,
               slope=.15,curve=.25,flame_timeout=120.)
    generate(cfg,root/'manifold')
    segregations=[0,.01,.025,.05,.1,.2,.35,.5,.75,1]
    generate_pdf(root/'manifold',root/'pdf',32,segregations,max_cpu=2,mean_grid_mode='exact')
    checks={}
    for kind,filename in [('manifold','manifold.npz'),('pdf','table.npz')]:
        with np.load(root/kind/filename) as a:
            names=list(a['columns']);v=a['values'];e=int(np.flatnonzero(a['eta']==0)[0])
            f=lambda name:v[...,names.index(name)]
            error=float(np.max(abs(f('C')-f('Y_CO')-f('Y_CO2'))))
            assert error<1e-12
            for name in ('omega_C_kg_m3_s','omega_c_kg_m3_s'):
                s=f(name)
                assert np.max(abs(s[..., [0,-1],:]))==0
                assert np.max(abs(s-s[...,e:e+1]))==0
            assert np.max(f('omega_C_kg_m3_s'))>0,'No positive interior reaction source'
            assert np.max(np.ptp(f('rho_kg_m3'),axis=-1))>0,'Thermo unexpectedly frozen'
            checks[kind]={'shape':list(v.shape),'C_identity_error':error,'zero_endpoints':True,'source_eta_invariant':True,'positive_interior_source':True}
    assert checks['pdf']['shape'][:4]==[32,10,7,5]
    result={'passed':True,'default_flamelet_dimensions':[32,101,11],
            'default_pdf_dimensions':[32,10,101,11],'smoke_tables':checks}
    (root/'policy-result.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
