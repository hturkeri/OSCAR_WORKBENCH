"""Offline frozen dependency, plotting, flame and multiprocessing check."""
def main():
    import tempfile
    import json
    from pathlib import Path
    import numpy as np
    import cantera as ct
    import tkinter as tk
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from fgm import Config, _flame_job, stream_enthalpies, defect_grid
    from parallel_utils import ordered_map
    from pdf_table import generate
    root = tk.Tk(); root.withdraw(); root.update(); root.destroy()
    gas = ct.Solution('gri30.yaml')
    cfg = Config(flame_type='counterflow-premixed', c_count=3, defect_number=3)
    hf, ho = stream_enthalpies(gas, cfg)
    weights = {gas.species_index(s):1. for s in ('CO2','H2O','CO')}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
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
        from openfoam_case import CaseOptions, export_case, cloud_dictionary
        from case_panel import CasePanel
        export_case(path/'pdf',path/'case',CaseOptions())
        assert 'sprayCloud' in cloud_dictionary(CaseOptions(),False)
        window=tk.Tk();window.withdraw()
        panel=CasePanel(window,tk.StringVar(value=str(path/'pdf')))
        assert panel.options().solver=='reactingFGMFoam'
        window.update();window.destroy()
        fig=Figure(); FigureCanvasAgg(fig); fig.add_subplot().plot([0,1],[0,1])
        fig.savefig(path/'plot.png')
    print('PASS: Tk, Cantera data/DLLs, two-process flames, PDF integration, plot export, OpenFOAM case export/panel/templates')
