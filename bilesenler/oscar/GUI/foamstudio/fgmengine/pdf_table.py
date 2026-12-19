"""Presumed beta(Z) delta(c) delta(dh) integration and generic OpenFOAM export."""
import argparse
import csv
import json
from functools import partial
from pathlib import Path
import numpy as np
from scipy.special import betainc, betaincc
from output_files import output_directory
from parallel_utils import ordered_thread_map, worker_count


def beta_weights(z, mean, segregation):
    """Exact integrals of linear hat functions against beta PDF; g=var/(m*(1-m))."""
    z = np.asarray(z, dtype=float)
    if z.ndim != 1 or len(z) < 2 or z[0] != 0 or z[-1] != 1 or np.any(np.diff(z) <= 0) or not np.isfinite(z).all():
        raise ValueError('Z must be strictly increasing and cover [0,1]')
    if not np.isfinite([mean, segregation]).all() or not (0 <= mean <= 1 and 0 <= segregation <= 1):
        raise ValueError('Mean and normalized variance must be in [0,1]')
    w = np.zeros(len(z))
    if mean in (0., 1.):
        w[0 if mean == 0 else -1] = 1
    elif segregation == 0:
        i = min(np.searchsorted(z, mean, side='right')-1, len(z)-2)
        t = (mean-z[i])/(z[i+1]-z[i])
        w[i:i+2] = [1-t, t]
    elif segregation == 1:
        w[0], w[-1] = 1-mean, mean
    else:
        concentration = (1-segregation)/segregation
        a, b = mean*concentration, (1-mean)*concentration
        if not np.isfinite([a,b]).all() or min(a,b) <= 0:
            raise ValueError('Beta parameters cannot be represented; use an exact limiting variance')
        def interval_mass(aa, bb):
            lower = betainc(aa, bb, z)
            upper = betaincc(aa, bb, z)
            return np.where(lower[:-1] < .5, np.diff(lower), -np.diff(upper))
        mass = interval_mass(a,b)
        first = mean * interval_mass(a+1,b)
        dz = np.diff(z)
        w[:-1] += (z[1:]*mass-first)/dz
        w[1:] += (first-z[:-1]*mass)/dz
        if not np.isfinite(w).all() or w.min() < -1e-7 or abs(w.sum()-1) > 1e-7:
            raise ValueError('Beta integration lost precision; adjust variance grid')
        w = np.maximum(w, 0)
        w /= w.sum()
    return w


# Columns every project FGM solver reads besides the integrated manifold
# (FGMThermo: R, Cv, formation enthalpy; FGMSprayThermo: hc check).
THERMO_AUXILIARY = ('R_J_kg_K', 'cv_J_kg_K', 'hc_J_kg')
# Every column the solver readers look up by name (FGMTable, FGMThermo, FGMCombustion).
SOLVER_FIELDS = ('C', 'C_u', 'C_b', 'h_J_kg', 'h_ad_J_kg', 'h_min_J_kg', 'h_max_J_kg',
                 'T_K', 'rho_kg_m3', 'cp_J_kg_K', 'mu_Pa_s', 'lambda_W_m_K',
                 'omega_C_kg_m3_s') + THERMO_AUXILIARY
FGM_SOLVERS = ('reactingFGMFoam', 'sprayFGMFoam', 'simpleSprayFGMFOAM',
               'chtMultiRegionReactingFGMFoam', 'chtMultiRegionSimpleSprayFGMFoam')


def load_mechanism(config, mechanism=None, search=()):
    """Cantera mechanism of the manifold; tries the stored path, then by file name
    next to the manifold, in the engine mechanisms folder and Cantera's data path."""
    import cantera as ct
    stored = str(mechanism or config['mechanism'])
    candidates = [stored]
    name = Path(stored.replace('\\', '/')).name
    here = Path(__file__).resolve().parent
    for folder in (*map(Path, search), here / 'mechanisms', here):
        candidates += [str(folder / name), *map(str, sorted(folder.glob('*/' + name)))]
    if name != stored:
        candidates.append(name)
    errors = []
    for candidate in dict.fromkeys(candidates):
        try:
            return ct.Solution(candidate)
        except Exception as error:  # Cantera raises CanteraError / OSError / ValueError
            errors.append(f'{candidate}: {str(error).splitlines()[0] if str(error) else error}')
    raise ValueError('FGM mechanism cannot be loaded for the solver thermo fields '
                     f'(R, Cv, hc): {stored}. Tried: ' + '; '.join(errors[:4]))


def thermo_auxiliary(gas, names, values, pressure):
    """Append R, Cv=Cp-R and formation enthalpy hc(298.15 K), all linear in Favre Y.

    Existing auxiliary columns are replaced, so the call is idempotent."""
    keep = [i for i, n in enumerate(names) if n not in THERMO_AUXILIARY]
    names = [names[i] for i in keep]
    if len(keep) != values.shape[-1]:
        values = values[..., keep]
    missing = [s for s in gas.species_names if 'Y_' + s not in names]
    if missing:
        raise ValueError('Table lacks mechanism species columns: ' + ', '.join(missing[:8]))
    import cantera as ct
    y = values[..., [names.index('Y_' + s) for s in gas.species_names]]
    R = np.einsum('...i,i->...', y, ct.gas_constant / gas.molecular_weights)
    gas.TP = 298.15, pressure
    hf = gas.standard_enthalpies_RT * ct.gas_constant * gas.T / gas.molecular_weights
    hc = np.einsum('...i,i->...', y, hf)
    cv = values[..., names.index('cp_J_kg_K')] - R
    if np.any(cv <= 0):
        raise ValueError('Nonpositive Cv')
    return names + list(THERMO_AUXILIARY), np.concatenate(
        [values, np.stack([R, cv, hc], axis=-1)], axis=-1)


def export_foam(path, axes, columns, values, reference_pressure=None):
    """Versioned dictionary contract independent of any solver ABI."""
    def scalar_list(f, name, x):
        f.write(f'{name}\n{len(x)}\n(\n')
        for value in x:
            f.write(f'{float(value):.16g}\n')
        f.write(');\n')
    with Path(path).open('w', encoding='ascii') as f:
        f.write('FoamFile\n{\n version 2.0;\n format ascii;\n class dictionary;\n object fgmTable;\n}\n')
        version = 3 if 'h_max_J_kg' in columns else (2 if 'eta' in axes else 1)
        f.write(f'schemaVersion {version};\npdfWeighting Favre;\n')
        f.write('axisOrder (' + ' '.join(axes) + ');\n')
        if 'eta' in axes:
            f.write(f'enthalpyCoordinate normalizedHeatLossGain;\netaBounds (-1 {axes["eta"][-1]:g});\n')
        f.write('shape (' + ' '.join(str(len(x)) for x in axes.values()) + ');\n')
        for name, axis in axes.items():
            scalar_list(f, name, axis)
        aliases = [f'f{i:03d}' for i in range(len(columns))]
        f.write('fieldKeys (' + ' '.join(aliases) + ');\nfieldNames (')
        f.write(' '.join('"'+str(n)+'"' for n in columns))
        f.write(');\nfields\n{\n')
        for i, alias in enumerate(aliases):
            scalar_list(f, alias, values[..., i].ravel(order='C'))
        f.write('}\n')
        if reference_pressure is not None:
            f.write(f'referencePressure {float(reference_pressure):.17g};\n')


def _pdf_job(mean, *, work, z, g, rho_i, sources, frozen_source_eta_index=None):
    block = np.empty((len(g), *work.shape[1:]))
    for ig, seg in enumerate(g):
        # Direct C reduction avoids nested BLAS thread pools in each PDF worker.
        averaged = np.einsum('i,i...->...', beta_weights(z, mean, seg), work,
                             optimize=False)
        averaged[..., rho_i] = 1 / averaged[..., rho_i]
        for i in sources:
            averaged[..., i] *= averaged[..., rho_i]
            if frozen_source_eta_index is not None:
                # Preserve the requested volumetric S_C closure after PDF
                # integration; eta-dependent density must not reintroduce it.
                averaged[..., i] = averaged[:, frozen_source_eta_index, i][:, None]
        block[ig] = averaged
    return block


def mean_grid(z, count, extra, mode, z_st, power=3.):
    """Exact mode preserves endpoint/Zst/explicit anchors within the requested count."""
    if mode=='augmented':return np.unique(np.r_[np.linspace(0.,1.,count),z,extra])
    if mode!='exact':raise ValueError('mean_grid_mode must be exact or augmented')
    from fgm import clustered_z_grid
    required=np.unique(np.r_[0.,z_st,1.,extra])
    if len(required)>count:raise ValueError('Exact Zmean count is smaller than the required endpoint/Zst/extra anchors')
    axis=np.unique(np.r_[clustered_z_grid(count,z_st,power),required])
    while len(axis)>count:
        candidates=[i for i in range(1,len(axis)-1) if axis[i] not in required]
        i=min(candidates,key=lambda i:axis[i+1]-axis[i-1])
        axis=np.delete(axis,i)
    return axis


def generate(folder, output='output/pdf_table', mean_count=51,
             segregations=(0., .01, .05, .1, .25, .5, .9, 1.), log=print, overwrite=False, extra_means=(), max_cpu=10, mean_grid_mode='augmented',
             write_csv=False):
    worker_count(max_cpu, mean_count)
    if Path(folder).resolve() == Path(output).resolve():
        raise ValueError('Manifold input and PDF output folders must be different')
    with output_directory(output, 'pdf', overwrite) as stage:
        _generate(folder, stage, mean_count, segregations, log, extra_means, max_cpu, mean_grid_mode, write_csv)
    log(f'Completed: {Path(output).resolve()}')
    return Path(output)


def _generate(folder, output, mean_count, segregations, log, extra_means=(), max_cpu=10, mean_grid_mode='augmented',
              write_csv=False):
    folder, out = Path(folder), Path(output)
    if isinstance(mean_count, bool) or not isinstance(mean_count, int) or mean_count < 2:
        raise ValueError('mean_count must be an integer >= 2')
    g = np.asarray(segregations, dtype=float)
    if g.ndim != 1 or not len(g) or not np.isfinite(g).all() or np.any(np.diff(g) <= 0) or g[0] < 0 or g[-1] > 1:
        raise ValueError('Normalized variances must be increasing in [0,1]')
    meta = json.loads((folder / 'metadata.json').read_text(encoding='utf-8'))
    if meta.get('schema') not in ('fgm-manifold-2','fgm-manifold-3','fgm-manifold-4'):
        raise ValueError('Legacy phi-c library. Regenerate using fgm.py (Z,c,dh).')
    gain = meta['schema'] == 'fgm-manifold-4'
    normalized = meta['schema'] in ('fgm-manifold-3','fgm-manifold-4')
    h_key = 'eta' if normalized else 'enthalpy_defect'
    with np.load(folder / 'manifold.npz', allow_pickle=False) as a:
        z, c, h, v, columns = [a[k].copy() for k in ('Z','c',h_key,'values','columns')]
    if v.shape != (len(z),len(c),len(h),len(columns)) or not np.isfinite(v).all():
        raise ValueError('Invalid manifold shape or values')
    for axis in (c,h):
        if axis.ndim != 1 or not len(axis) or not np.isfinite(axis).all() or np.any(np.diff(axis) <= 0):
            raise ValueError('Invalid c or enthalpy axis')
    if c[0] != 0 or c[-1] != 1:
        raise ValueError('Normalized progress must cover [0,1]')
    if normalized and (h[0] != -1 or h[-1] != (1 if gain else 0) or not np.any(h==0)):
        raise ValueError('Normalized enthalpy axis must include its bounds and adiabatic zero')
    names = list(columns)
    config = meta.get('config') or {}
    # Load the mechanism before the long integration so a missing file fails early.
    gas = load_mechanism(config, search=(folder,)) if config.get('mechanism') else None
    if gas is None:
        log('Solver thermo fields skipped: manifold metadata has no mechanism '
            '(fgmTable is not solver-ready; run openfoam/tools/prepare_table.py)')
    rho_i = names.index('rho_kg_m3')
    if np.any(v[..., rho_i] <= 0):
        raise ValueError('Density must be positive')
    work = v.copy()
    rho = v[..., rho_i].copy()
    work[..., rho_i] = 1/rho
    source_indices = [names.index(n) for n in ('omega_c_kg_m3_s', 'omega_C_kg_m3_s')]
    for i in source_indices:
        work[..., i] /= rho
    # Keep flame nodes: a uniform grid alone can miss the narrow reactive Z band.
    extra=np.asarray(extra_means,dtype=float)
    if extra.ndim!=1 or not np.isfinite(extra).all() or np.any((extra<0)|(extra>1)):
        raise ValueError('extra_means must be finite values in [0,1]')
    means = mean_grid(z,mean_count,extra,mean_grid_mode,meta.get('Z_st',.5),meta.get('config',{}).get('z_cluster_power',3.))
    result = np.empty((len(means),len(g),len(c),len(h),len(columns)))
    workers = worker_count(max_cpu, len(means))
    log(f'PDF CPU workers: {workers} (requested maximum: {max_cpu})')
    # All jobs share immutable integrands; each owns its result block.
    # In particular, Windows does not need spawned-process queue semaphores.
    work.setflags(write=False)
    source_policy=meta.get('source_enthalpy_policy','temperature-dependent')
    frozen_index=int(np.flatnonzero(h==0)[0]) if source_policy=='adiabatic-volumetric-frozen' else None
    job = partial(_pdf_job, work=work, z=z, g=g, rho_i=rho_i, sources=source_indices,
                  frozen_source_eta_index=frozen_index)
    for im, block in enumerate(ordered_thread_map(job, means, workers)):
        result[im] = block
        log(f'PDF Zmean={means[im]:.5f} ({im+1}/{len(means)})')
    if not np.isfinite(result).all():
        raise ValueError('Nonfinite integrated table')
    out.mkdir(parents=True, exist_ok=True)
    if any((out / name).exists() for name in ('table.npz','table.csv','fgmTable','metadata.json')):
        raise FileExistsError('Choose a new PDF output directory')
    axes = dict(Zmean=means,Zseg=g,c=c)
    axes['eta' if normalized else 'enthalpyDefect'] = h
    pressure = float(config['pressure']) if gas is not None else None
    if gas is not None:
        # Solver-ready in place: FGMThermo needs R, Cv, hc and referencePressure.
        names, result = thermo_auxiliary(gas, names, result, pressure)
        columns = np.array(names)
    np.savez_compressed(out/'table.npz', **axes, values=result, columns=columns)
    if write_csv:
        # Nothing reads table.csv; at production size it is ~1 GB and the
        # slowest step of this stage, so it is written only on request.
        with (out/'table.csv').open('w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([*axes, *names])
            for index in np.ndindex(result.shape[:-1]):
                writer.writerow([*[axis[i] for axis,i in zip(axes.values(),index)], *result[index]])
    export_foam(out/'fgmTable',axes,columns,result,pressure)
    info = dict(schema='fgm-pdf-3' if gain else ('fgm-pdf-2' if normalized else 'fgm-pdf-1'), axes=list(axes), shape=list(result.shape), columns=names,
        source=str(folder.resolve()), source_metadata=meta, extra_means=extra.tolist(), mean_grid_mode=mean_grid_mode,
        max_cpu=max_cpu, workers=workers, parallel_backend='shared-memory-threads',
        pdf=f'Favre beta(Z;Zmean,Zseg) * delta(c-cmean) * delta({h_key}-{h_key}_mean)',
        variance='Zseg=Zvariance/(Zmean*(1-Zmean)); endpoint variance=0; Zseg=1 uses Bernoulli limit',
        averaging='All fields Favre averaged except rho_bar=1/E_F[1/rho] and volumetric sources=rho_bar*E_F[omega/rho]',
        interpolation='Exact beta integration of piecewise linear integrands in Z; c and dh retained at manifold nodes',
        flattening=f'C order: {list(axes)[-1]} fastest, then c, then Zseg, then Zmean; separate array per field',
        openfoam='Generic dictionary contract; solver reader must be implemented for this schema')
    info['source_enthalpy_policy']=source_policy
    info['source_endpoint_policy']=meta.get('source_endpoint_policy','raw')
    if frozen_index is not None:
        info['averaging'] += '; progress sources use the eta=0 PDF integral at every eta (adiabatic-volumetric-frozen closure)'
    if normalized:
        info['enthalpy_lookup'] = 'h_mean=h_ad_mean+eta*(h_ad_mean-h_min_mean). At fixed c,eta, physical h varies with Z; delta is on eta, not physical h. Bounds are Favre averaged fields.'
        if gain:
            info['enthalpy_lookup'] += ' For eta>0 use h_mean=h_ad_mean+eta*(h_max_mean-h_ad_mean) instead.'
    if gas is not None:
        info['thermo_auxiliary'] = ('R and hFormation(298.15 K) linear in Favre Y; Cv=Cp-R. '
                                    'No chemistry reevaluation at mean T.')
        info['openfoam'] = ('fgmTable is solver-ready (schemaVersion 3, referencePressure, '
                            'R/Cv/hc); fgmCarrierThermo is the spray carrier thermo')
    (out/'metadata.json').write_text(json.dumps(info, indent=2),encoding='utf-8')
    if gas is not None:
        info['solver_ready'] = _solver_ready(out, info, names, pressure, log)
        (out/'metadata.json').write_text(json.dumps(info, indent=2),encoding='utf-8')
    return out


def _solver_ready(out, info, names, pressure, log):
    """Write the spray carrier thermo next to the table and report solver coverage."""
    missing = [n for n in SOLVER_FIELDS if n not in names]
    if missing:
        log('WARNING: fgmTable is not solver-ready, missing fields: ' + ', '.join(missing))
        return dict(referencePressure=pressure, solvers=[], missing_fields=missing)
    spray = dict(fgmCarrierThermo=False)
    try:
        from openfoam.tools.prepare_spray_thermo import prepare as prepare_carrier
        prepare_carrier(out, metadata=out/'metadata.json')
        spray['fgmCarrierThermo'] = True
    except Exception as error:  # spray only: gas-phase solvers still use the table
        spray['error'] = str(error)
        log(f'WARNING: spray carrier thermo (fgmCarrierThermo) not written: {error}')
    solvers = [s for s in FGM_SOLVERS if spray['fgmCarrierThermo'] or 'Spray' not in s
               and s != 'sprayFGMFoam']
    log(f'Solver-ready fgmTable: referencePressure {pressure:.12g} Pa, '
        f'{len(names)} columns; solvers: {", ".join(solvers)}')
    return dict(referencePressure=pressure, solvers=solvers, **spray,
                required_fields=list(SOLVER_FIELDS))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder')
    parser.add_argument('--output', default='output/pdf_table')
    parser.add_argument('--overwrite', action='store_true', help='Replace existing generated files after successful computation')
    parser.add_argument('--max-cpu',type=int,default=10)
    parser.add_argument('--mean-count',type=int,default=51)
    parser.add_argument('--mean-grid-mode',choices=['exact','augmented'],default='augmented')
    parser.add_argument('--extra-means',default='',help='Comma-separated additional Zmean nodes')
    parser.add_argument('--segregations',default='0,0.01,0.05,0.1,0.25,0.5,0.9,1')
    parser.add_argument('--csv',action='store_true',help='Also write table.csv (large; not read by any solver)')
    args = parser.parse_args()
    generate(args.folder,args.output,args.mean_count,[float(x) for x in args.segregations.split(',')], overwrite=args.overwrite,
             max_cpu=args.max_cpu, extra_means=[float(x) for x in args.extra_means.split(',') if x.strip()],mean_grid_mode=args.mean_grid_mode,write_csv=args.csv)


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
