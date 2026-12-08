"""Offline frozen dependency, plotting, flame and multiprocessing check."""
def main():
    import tempfile
    import json
    from pathlib import Path
    import numpy as np
    import cantera as ct
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from fgm import Config, _flame_job, stream_enthalpies, defect_grid
    from parallel_utils import ordered_map
    from pdf_table import generate
    example=Path(__file__).resolve().parent/'examples/SK54/SK54.yaml'
    sk=ct.Solution(str(example));assert sk.n_species==54
    assert sk.viscosity>0 and sk.thermal_conductivity>0
    gas = ct.Solution('gri30.yaml')
    cfg = Config(flame_type='counterflow-premixed', fuel='CH3OH:1', c_count=3, defect_number=3)
    hf, ho = stream_enthalpies(gas, cfg)
    weights = {gas.species_index(s):1. for s in ('CO','CO2')}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        from project_yaml import convert_yaml
        converted=convert_yaml(path,'SK54-converted',str(example.with_name('SK54.inp')),
                               str(example.with_name('therm.dat')),str(example.with_name('tran.dat')))
        # Conversion is validated by convert_yaml before it publishes the file.
        assert (path/'SK54-converted.yaml').is_file()
        jobs = [(cfg,i,z,weights,hf,ho,np.linspace(0,1,3),defect_grid(3),path)
                for i,z in enumerate((0.,1.))]
        results = list(ordered_map(_flame_job, jobs, 2))
        assert all(r[1] is not None for r in results), str([r[3] for r in results])
        names = ['T_K','rho_kg_m3','cp_J_kg_K','mu_Pa_s','lambda_W_m_K',
                 'omega_c_kg_m3_s','omega_C_kg_m3_s','h_J_kg','C','C_u','C_b']
        names += ['Y_'+s for s in gas.species_names] + ['h_ad_J_kg','h_min_J_kg','h_max_J_kg']
        np.savez(path/'manifold.npz',Z=[0.,1.],c=[0.,.5,1.],eta=[-1.,0.,1.],
                 values=np.array([r[1] for r in results]),columns=names)
        from dataclasses import asdict
        (path/'metadata.json').write_text(json.dumps({'schema':'fgm-manifold-4','config':asdict(cfg)}))
        generate(path,path/'pdf',3,[0.,.5,1.],max_cpu=2)
        from openfoam_case import CaseOptions, export_case, cloud_dictionary, SOLVERS
        for solver in SOLVERS:
            cht=solver.startswith('cht')
            case=path/solver
            options=CaseOptions(solver=solver,platform='windows',region='gas' if cht else '')
            solids=[dict(region='wall',rho=7800,Cp=500,kappa=15,Hf=0,molWeight=56)] if cht else []
            export_case(path/'pdf',case,options,solids=solids,write_case_files=True)
            assert (case/'system/controlDict').is_file()
            assert (case/'0'/options.region/'ha').is_file()
            assert (case/'constant'/options.region/'thermophysicalProperties').is_file()
        assert 'sprayCloud' in cloud_dictionary(CaseOptions(),False)
        fig=Figure(); FigureCanvasAgg(fig); fig.add_subplot().plot([0,1],[0,1])
        fig.savefig(path/'plot.png')
    print('PASS: SK54, Cantera data/DLLs, two-process flames, PDF integration, plot export, OpenFOAM case export/templates')
