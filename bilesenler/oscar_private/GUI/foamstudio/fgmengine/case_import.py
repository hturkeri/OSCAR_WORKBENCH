"""Read a case and update only its five edited field boundaries, with backups."""
from pathlib import Path
import copy,datetime,hashlib,re,shutil,uuid
from case_boundary import import_boundary,SPECIAL,state_defaults
from field_boundary import FIELDS,entries,plain,imported_selection,condition

def read_field(path):
    text=Path(path).read_text(encoding='utf-8-sig')
    if re.search(r'\bformat\s+binary\s*;',text):raise ValueError(str(path)+': ASCII alan dosyası gerekli.')
    e=entries(text);d={k:(v,n,a,b) for k,v,n,a,b in e}
    if 'boundaryField' not in d or not d['boundaryField'][1]:raise ValueError(str(path)+': boundaryField bulunamadı.')
    return text,d,entries(d['boundaryField'][0])

def matched(p,blocks):
    exact=[v for k,v,n,_,_ in blocks if n and k==p['name']]
    if exact:return exact[0]
    groups=p['attributes'].get('inGroups','').replace('(',' ').replace(')',' ').split()
    for k,v,n,_,_ in reversed(blocks):
        if not n:continue
        if k in groups or (k.startswith('"') and re.fullmatch(k.strip('"'),p['name'])):return v
    return None

def import_case(path,region=''):
    root=Path(path).resolve()
    if region and (Path(region).name!=region or region in ('.','..')):raise ValueError('Geçersiz bölge adı.')
    mesh=root/'constant'/region/'polyMesh/boundary'
    if not mesh.is_file():raise ValueError(str(mesh)+' bulunamadı. Case kök klasörünü seçin.')
    config=import_boundary(mesh);config.update(case_root=str(root),region=region,field_sources={},import_warnings=[])
    for p in config['patches']:
        if p['mesh_type'] in ('wall','mappedWall'):p['role']='wall'
        elif p['mesh_type'] not in SPECIAL:p['role']='outlet' if re.search('outlet|outflow|exit',p['name'],re.I) else 'inlet'
        p['field_bc']={};p['turbulence_bc']={}
    for field in state_defaults():
        file=root/'0'/region/field
        if not file.exists():
            config['import_warnings'].append(f'0/{region+"/" if region else ""}{field} yok; varsayılan değer kullanıldı.');continue
        text,d,blocks=read_field(file)
        config['field_sources'][field]={'path':str(file),'sha256':hashlib.sha256(file.read_bytes()).hexdigest()}
        try:config['initial'][field]=plain(d['internalField'][0],field=='U')
        except (ValueError,KeyError):
            config['import_warnings'].append(field+': nonuniform internalField korunur; başlangıç kutusunda temsil değeri gösterilir.')
        for p in config['patches']:
            body=matched(p,blocks)
            if body is None:
                config['import_warnings'].append(p['name']+'/'+field+': sınır girdisi yok.');continue
            if field in FIELDS:
                selection,val=imported_selection(field,body,config['initial'][field])
                p['turbulence_bc' if field in ('k','epsilon') else 'field_bc'][field]=selection;p[field]=val
                if field=='U' and selection['type'] in ('pressureInletOutletVelocity','inletOutlet') and p['role']!='wall' and p['mesh_type'] not in SPECIAL:p['role']='outlet'
                if field=='T' and selection['type']=='fixedValue':p['thermal']='fixed'
            else:
                ed={k:v for k,v,_,_,_ in entries(body)}
                try:p[field]=plain(ed.get('value',str(config['initial'][field])))
                except ValueError:config['import_warnings'].append(p['name']+'/'+field+': nonuniform değer; kaynak dosyada korunur.')
    config['imported_initial']=copy.deepcopy(config['initial'])
    return config

def save_case_fields(config,model='kEpsilon'):
    """All validation precedes writes. Preserve internal data unless explicitly edited."""
    root=Path(config['case_root']).resolve();changes={}
    from case_boundary import read_boundary
    if read_boundary(config['source'])['sha256']!=config['sha256']:raise ValueError('Mesh değişti; case yeniden okunmalı.')
    for field in FIELDS:
        source=config['field_sources'].get(field)
        if not source:continue
        path=Path(source['path']).resolve()
        if not path.is_relative_to(root/'0'):raise ValueError('Alan yolu seçilen case dışında.')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=source['sha256']:raise ValueError(str(path)+' değişti; üzerine yazmadan önce case yeniden okunmalı.')
        text,d,blocks=read_field(path);new=[]
        for p in config['patches']:
            old=matched(p,blocks)
            if p['mesh_type'] in SPECIAL:body=old or ('type '+p['mesh_type']+';')
            else:
                selection=p.get('turbulence_bc' if field in ('k','epsilon') else 'field_bc',{}).get(field,{})
                if selection.get('type','auto')=='auto':body=old
                else:body=condition(p,field,model)
            if body is None:raise ValueError(p['name']+'/'+field+': koşul seçin.')
            new.append('    '+p['name']+' {\n        '+body.replace('\n','\n        ')+'\n    }')
        _,_,a,b=d['boundaryField'];replacements=[(a,b,'boundaryField\n{\n'+'\n'.join(new)+'\n}')]
        old=config['imported_initial'][field];value=config['initial'][field]
        if plain(str(value),field=='U')!=plain(str(old),field=='U'):
            value=plain(str(value),field=='U');value='('+value+')' if field=='U' else str(value)
            _,_,a,b=d['internalField'];replacements.append((a,b,'internalField uniform '+value+';'))
        for a,b,value in sorted(replacements,reverse=True):text=text[:a]+value+text[b:]
        changes[path]=text
    if not changes:raise ValueError('Düzenlenebilecek T/U/p/k/epsilon dosyası bulunamadı.')
    backup=root/('boundary-backup-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    for path in changes:
        dst=backup/path.relative_to(root);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dst)
    try:
        for path,text in changes.items():path.write_text(text,encoding='utf-8')
    except Exception:
        for path in changes:shutil.copy2(backup/path.relative_to(root),path)
        raise
    for field in FIELDS:
        if field in config['field_sources']:
            s=config['field_sources'][field];s['sha256']=hashlib.sha256(Path(s['path']).read_bytes()).hexdigest()
            config['imported_initial'][field]=copy.deepcopy(config['initial'][field])
    return backup
