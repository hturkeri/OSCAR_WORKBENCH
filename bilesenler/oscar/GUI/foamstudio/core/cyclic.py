"""Prepare reciprocal cyclic patches in an isolated case for createPatch."""
from pathlib import Path
import math
import re
import shutil
from . import polymesh

COUPLING_KEYS = {'neighbourPatch','transform','separationVector','rotationAxis',
                 'rotationCentre','rotationAngle','matchTolerance','inGroups','physicalType'}

def vector(value):
    if isinstance(value, str):
        value=value.strip('() ').split()
    result=[float(x) for x in value]
    if len(result)!=3 or not all(math.isfinite(x) for x in result):
        raise ValueError('Enter three finite vector components.')
    return result

def settings(transform, separation, axis, centre, tolerance):
    if transform not in ('unknown','translational','rotational'):
        raise ValueError('Choose automatic, translational or rotational periodicity.')
    tolerance=float(tolerance)
    if not math.isfinite(tolerance) or not 0 < tolerance <= .01:
        raise ValueError('Match tolerance must be greater than zero and at most 0.01.')
    attrs={'type':'cyclic','transform':transform,'matchTolerance':format(tolerance,'.17g')}
    fmt=lambda v: '('+' '.join(format(x,'.17g') for x in v)+')'
    if transform=='translational':attrs['separationVector']=fmt(vector(separation))
    if transform=='rotational':
        ax=vector(axis); length=math.sqrt(sum(x*x for x in ax))
        if length<1e-15:raise ValueError('Rotation axis must be nonzero.')
        attrs['rotationAxis']=fmt([x/length for x in ax])
        attrs['rotationCentre']=fmt(vector(centre))
    return attrs

def prepare_case(case, stage, first, second, attrs):
    case,stage=Path(case),Path(stage)
    if first==second:raise ValueError('Select two different patches.')
    patches=polymesh.read_boundary(case);by_name={p.name:p for p in patches}
    a,b=by_name[first],by_name[second]
    if a.n_faces==0 or a.n_faces!=b.n_faces:
        raise ValueError('Conformal cyclic patches must have equal, nonzero face counts.')
    for p,other in ((a,b),(b,a)):
        if p.is_constraint and p.type not in ('cyclic','symmetry','symmetryPlane'):
            raise ValueError(f'{p.name} is a {p.type} constraint and cannot be paired here.')
        if p.type=='cyclic' and str(p.entries.get('neighbourPatch'))!=other.name:
            raise ValueError(f'{p.name} already belongs to another periodic pair.')
    shutil.copytree(case/'constant/polyMesh',stage/'constant/polyMesh')
    (stage/'system').mkdir(parents=True,exist_ok=True)
    header='FoamFile\n{ version 2.0; format ascii; class dictionary; object %s; }\n'
    (stage/'system/controlDict').write_text(header%'controlDict'+
        'application createPatch; startFrom startTime; startTime 0; stopAt endTime; endTime 1; deltaT 1; writeControl timeStep; writeInterval 1; writePrecision 17;\n',encoding='utf-8')
    (stage/'system/fvSchemes').write_text(header%'fvSchemes'+
        'ddtSchemes { default steadyState; } gradSchemes { default Gauss linear; } '
        'divSchemes { default none; } laplacianSchemes { default Gauss linear corrected; } '
        'interpolationSchemes { default linear; } snGradSchemes { default corrected; }\n',encoding='utf-8')
    (stage/'system/fvSolution').write_text(header%'fvSolution'+'solvers {}\n',encoding='utf-8')
    # Existing names are not retyped by createPatch. Rename only in the staged mesh.
    names=set(by_name);temporary=[]
    for i,p in enumerate((a,b)):
        tmp=f'oscarCyclicSource{i}'
        while tmp in names:tmp+='x'
        names.add(tmp);temporary.append(tmp);p.name=tmp;p.type='patch'
        p.entries={k:v for k,v in p.entries.items() if k not in COUPLING_KEYS}
    polymesh.write_boundary(stage,patches)
    entries=[]
    for i,(name,other) in enumerate(((first,second),(second,first))):
        info=dict(attrs,neighbourPatch=other)
        if i and info['transform']=='translational':
            info['separationVector']='('+' '.join(format(-x,'.17g') for x in vector(info['separationVector']))+')'
        body=' '.join(f'{k} {v};' for k,v in info.items())
        entries.append(f'{{ name {name}; patchInfo {{ {body} }} constructFrom patches; patches ({temporary[i]}); }}')
    (stage/'system/createPatchDict').write_text(header%'createPatchDict'+
        'pointSync false;\npatches\n(\n'+'\n'.join(entries)+'\n);\n',encoding='utf-8')

def check_result(stage, first, second):
    patches={p.name:p for p in polymesh.read_boundary(stage)}
    for name,other in ((first,second),(second,first)):
        p=patches.get(name)
        if p is None or p.type!='cyclic' or p.entries.get('neighbourPatch')!=other:
            raise ValueError('OpenFOAM did not create the requested reciprocal cyclic pair.')

def publish_case(stage,case):
    stage,case=Path(stage).resolve(),Path(case).resolve()
    if stage.parent!=case or not stage.name.startswith('.cyclic-'):
        raise ValueError('Invalid cyclic staging directory.')
    src=stage/'constant/polyMesh';dst=case/'constant/polyMesh';backup=stage/'previous-polyMesh'
    dst.rename(backup)
    try:src.rename(dst)
    except OSError:
        backup.rename(dst)
        raise
