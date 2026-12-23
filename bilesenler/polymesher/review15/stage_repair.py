"""Only called on freshly generated staging cases, never on imported or solver files."""
import json
from pathlib import Path
import os
import pm_gate
from repair import repair,foam_binary

def check_stage(case,logs):
    case=Path(case)
    before=pm_gate.check(case,logs)
    # The new targets are aspirational. If optional polishing fails, keep
    # the verified mesh instead of treating a good case as invalid.
    def misses(r):
        return [max(0,r['metrics'][k]-goal) for k,goal in (('maxNonOrtho',65),('maxSkewness',3))]
    optional=before['status']=='PASS' and any(misses(before))
    if not optional and (before['status']!='FAIL' or before['checks'].get('basic',{}).get('status')!='PASS'):
        return before
    if not optional and not any(before['sets'].get(k,{}).get('count') for k in ('concaveCells','lowQualityTetFaces')):return before
    source=case/'constant/polyMesh'
    if not foam_binary.is_binary_polymesh(str(case)):return before
    if any(x.name not in ('points','faces','owner','neighbour','boundary','sets') for x in source.iterdir()):
        return before
    run=Path(before['path']).parent
    candidate=run/'candidate'
    try:
        after=repair(case,candidate,steps=150,limit=.8)
    except (ValueError,RuntimeError,OSError) as exc:
        before['reasons'].insert(0,"Onarım uygulanamadı: "+str(exc))
        Path(before['path']).write_text(json.dumps(before,indent=2,ensure_ascii=False),encoding='utf8')
        return before
    if optional:
        if pm_gate.digest(source)!=before['sha256']:raise RuntimeError("Mesh changed during polish")
        if after['status']!='PASS' or any(a>b for a,b in zip(misses(after),misses(before))) or misses(after)==misses(before):
            before['polishSkipped']=after['path']
            Path(before['path']).write_text(json.dumps(before,indent=2),encoding='utf8')
            return before
    before['candidate']=after['path']
    if after['status']!='PASS':
        if after['status']=='FAIL' and 'sha256' in after:
            try:
                from residual import export
                export(candidate,after,run/'diagnostics')
                before['diagnostics']=str(run/'diagnostics')
            except Exception as exc:
                before['diagnosticError']=str(exc)
        before['reasons'].append("Onarım adayı kabul edilmedi")
        Path(before['path']).write_text(json.dumps(before,indent=2,ensure_ascii=False),encoding='utf8')
        return before
    if pm_gate.digest(source)!=before['sha256']:raise RuntimeError("Mesh changed during repair")
    new=candidate/'constant/polyMesh'
    if pm_gate.digest(new)!=after['sha256']:raise RuntimeError("Candidate changed")
    old=run/'original_polyMesh'
    stats=json.loads((candidate/'repair.json').read_text(encoding='utf8'))
    mapping=case/'duzlem_parcalar.json'
    retire=mapping.exists() and (stats['merged'] or stats['internalJoined'] or stats['topology'] or stats['junction'].get('repartitionedPairs'))
    os.replace(source,old)
    try:
        if retire:os.replace(mapping,run/mapping.name)
        os.replace(new,source)
    except Exception:
        os.replace(old,source)
        if retire and (run/mapping.name).exists():os.replace(run/mapping.name,mapping)
        raise
    after['original']=before['path']
    after['case']=str(case)
    Path(after['path']).write_text(json.dumps(after,indent=2,ensure_ascii=False),encoding='utf8')
    return after
