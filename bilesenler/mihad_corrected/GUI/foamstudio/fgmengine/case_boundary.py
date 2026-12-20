"""Read mesh patch topology and prepare temperature-driven FGM field boundaries.

No OpenFOAM directives are evaluated and no mesh files are copied or modified.
"""
import hashlib
import warnings
import json
import re
from pathlib import Path
import numpy as np
from openfoam.tools.table_query import Table

SPECIAL={'empty','wedge','symmetry','symmetryPlane','cyclic','cyclicAMI'}
NAME=re.compile(r'[A-Za-z_][A-Za-z0-9_.:-]*\Z')

def read_boundary(path):
    raw=Path(path).read_bytes()
    try:text=raw.decode('utf-8-sig')
    except UnicodeDecodeError:raise ValueError('Boundary dosyası UTF-8/ASCII metin olmalı.')
    text=re.sub(r'/\*.*?\*/|//[^\n]*','',text,flags=re.S)
    if re.search(r'format\s+binary\s*;',text):raise ValueError('Binary boundary desteklenmiyor; ASCII boundary seçin.')
    if '#' in text or '$' in text:raise ValueError('Boundary içinde include/makro var. Önce OpenFOAM ile genişletilmiş dosyayı kullanın.')
    tokens=re.findall(r'"[^"\n]*"|[{}();]|[^\s{}();]+',text);i=0
    def take():
        nonlocal i
        if i>=len(tokens):raise ValueError('Boundary dosyası eksik veya bozuk.')
        t=tokens[i];i+=1;return t
    def expect(t):
        if take()!=t:raise ValueError('Boundary sözdizimi hatası: '+t+' bekleniyor.')
    if tokens and tokens[0]=='FoamFile':
        take();expect('{');depth=1
        while depth:
            t=take();depth+=(t=='{')-(t=='}')
    try:count=int(take())
    except ValueError:raise ValueError('Boundary patch sayısı okunamadı.')
    if count<1:raise ValueError('Boundary dosyasında patch yok.')
    expect('(');patches=[]
    for _ in range(count):
        name=take().strip('"')
        if not NAME.fullmatch(name):raise ValueError('Desteklenmeyen patch adı: '+name)
        expect('{');attrs={}
        while i<len(tokens) and tokens[i]!='}':
            key=take();parts=[];depth=0
            while True:
                t=take()
                if t==';' and not depth:break
                if t=='}' and not depth:raise ValueError('Boundary girdisinde noktalı virgül eksik.')
                depth+=(t in ('(', '{'))-(t in (')','}'));parts.append(t)
            attrs[key]=' '.join(parts).strip('"')
        expect('}')
        typ=attrs.get('type','')
        if not NAME.fullmatch(typ):raise ValueError(name+': geçerli mesh türü yok.')
        try:n=int(attrs['nFaces']);start=int(attrs['startFace'])
        except (ValueError,KeyError):raise ValueError(name+': nFaces/startFace eksik veya geçersiz.')
        if n<0 or start<0:raise ValueError(name+': negatif yüz indeksi/sayısı.')
        patches.append(dict(name=name,mesh_type=typ,nFaces=n,startFace=start,attributes=attrs))
    expect(')')
    if i!=len(tokens) or len({p['name'] for p in patches})!=count:raise ValueError('Tekrarlanan patch veya dosya sonunda beklenmeyen içerik.')
    return dict(source=str(Path(path).resolve()),sha256=hashlib.sha256(raw).hexdigest(),patches=patches)

def state_defaults():
    return dict(T=300.,Zmean=0.,Zvar=0.,C=0.,U='0 0 0',p=101325.,k=.01,epsilon=.01)

def import_boundary(path):
    data=read_boundary(path);data['initial']=state_defaults()
    for p in data['patches']:
        p.update(state_defaults(),role='special' if p['mesh_type'] in SPECIAL else '',thermal='adiabatic',emissivity=.8)
    return data

class TemperatureTable(Table):
    def state(self,s,label='Alan'):
        z,v,C,T=[float(s[k]) for k in ('Zmean','Zvar','C','T')]
        if not np.isfinite([z,v,C,T]).all() or not 0<=z<=1 or not 0<=v<=z*(1-z)+1e-14 or T<=0:
            raise ValueError(label+': T>0, 0≤Z≤1 ve 0≤Zvar≤Z(1−Z) gerekli.')
        g=v/(z*(1-z)) if z*(1-z)>1e-14 else 0.
        g=min(g,1.)
        c=self.progress_coordinate(z,g,C)
        rows=np.array([self.at(z,g,c,e) for e in self.axes[3]])
        ts=rows[:,self.names.index('T_K')];hs=rows[:,self.names.index('h_J_kg')]
        if np.any(np.diff(ts)<-1e-7):raise ValueError(label+': T(eta) monoton değil.')
        if T<ts[0]-1e-6 or T>ts[-1]+1e-6:raise ValueError(f'{label}: {T:g} K tablo dışında; aralık [{ts[0]:.6g}, {ts[-1]:.6g}] K.')
        for i in range(len(ts)-1):
            if ts[i]-1e-6<=T<=ts[i+1]+1e-6:
                f=float(np.clip((T-ts[i])/(ts[i+1]-ts[i]),0,1)) if ts[i+1]-ts[i]>1e-10 else 0.
                return dict(s,ha=float(hs[i]+f*(hs[i+1]-hs[i])),c=c,g=g,Tmin=float(ts[0]),Tmax=float(ts[-1]))
        raise ValueError(label+': sıcaklık ters sorgusu başarısız.')

def validate_setup(config,table,options,case=None):
    if not config or not config.get('patches'):raise ValueError('Önce boundary dosyasını okuyun.')
    current=read_boundary(config['source'])
    if current['sha256']!=config['sha256']:raise ValueError('Boundary dosyası değişti; yeniden okuyun ve koşulları kontrol edin.')
    if [(p['name'],p['mesh_type'],p['nFaces'],p['startFace']) for p in config['patches']]!=[(p['name'],p['mesh_type'],p['nFaces'],p['startFace']) for p in current['patches']]:
        raise ValueError('Kaydedilen patch listesi boundary ile uyuşmuyor.')
    if case:
        target=Path(case)/'constant'/options.region/'polyMesh/boundary'
        if target.exists():
            other=read_boundary(target)
            if [p['attributes']|{'name':p['name']} for p in other['patches']]!=[p['attributes']|{'name':p['name']} for p in current['patches']]:
                raise ValueError('Hedef case mesh patch listesi seçilen boundary ile uyuşmuyor.')
    def numeric(s,label,initial=False):
        from openfoam_case import vector
        vector(str(s['U']).replace(',',' '))
        for k in ('p','k','epsilon'):
            x=float(s[k])
            if not np.isfinite(x) or x<0 or ((initial or k=='p') and x==0):raise ValueError(label+': '+k+' geçersiz; başlangıç değerleri/basınç pozitif, sınır k/epsilon negatif olmayan sonlu sayı olmalı.')
        # Only the initial field and prescribed static patch values are known.
        spec=s.get('field_bc',{}).get('p',{})
        kind=spec.get('type','auto')
        if not initial and (spec.get('mode')=='dictionary' or not (
                kind in ('fixedValue','uniformFixedValue') or
                (kind=='auto' and s.get('role')=='outlet'))):
            return
        absolute=float(spec['parameters']['uniformValue'] if
                       not initial and kind=='uniformFixedValue' else s['p'])
        if not np.isfinite(absolute) or absolute<=0:
            raise ValueError(label+': mutlak basınç pozitif ve sonlu olmalı.')
        span=options.pressure * options.pressure_tolerance
        if not options.pressure-span <= absolute <= options.pressure+span:
            msg=f'{label} için {absolute:.12g} Pa mutlak basınç FGM tablo toleransını aşıyor.'
            if options.enforce_pressure_tolerance:
                raise ValueError(msg)
            warnings.warn(msg+' Çözücü bu nedenle durmayacak. Tablo uygunluğunu kontrol edin.',
                          UserWarning,stacklevel=2)
    numeric(config['initial'],'Başlangıç',True);initial=table.state(config['initial'],'Başlangıç')
    result=[]
    for p in config['patches']:
        name=p['name'];typ=p['mesh_type'];role=p['role']
        if typ in SPECIAL:
            if role!='special':raise ValueError(name+': özel mesh türü değiştirilemez.')
            result.append(dict(p));continue
        if role not in ('inlet','outlet','wall'):raise ValueError(name+': giriş/çıkış/duvar rolünü seçin.')
        if typ not in ('patch','wall','mappedWall'):raise ValueError(name+': desteklenmeyen mesh türü '+typ)
        if role=='wall' and typ not in ('wall','mappedWall'):raise ValueError(name+': duvar rolü için mesh türü wall olmalı.')
        if role!='wall' and typ!='patch':raise ValueError(name+': giriş/çıkış için mesh türü patch olmalı.')
        numeric(p,name)
        from field_boundary import condition as field_condition
        for field in ('T','U','p'):field_condition(p,field,options.turbulence)
        temperature_bc=p.get('field_bc',{}).get('T',{})
        if temperature_bc.get('type','auto') not in ('auto','fixedValue','zeroGradient','calculated') or temperature_bc.get('mode')=='dictionary':
            raise ValueError(name+': bu T koşulu case düzenleyicisinden kaydedilebilir; FGM dışa aktarımında ha eşlemesi desteklenmiyor. T için auto/fixedValue/zeroGradient/calculated kullanın veya mevcut ha koşulunu case içinde ayrıca düzenleyin.')
        if options.turbulence!='laminar':
            from turbulence_boundary import condition
            for field in ('k','epsilon'):condition(p,field,options.turbulence)
        if role!='wall':result.append(table.state(p,name));continue
        thermal=p['thermal']
        if thermal not in ('fixed','adiabatic','cht'):raise ValueError(name+': ısıl koşul seçin.')
        if thermal=='cht':
            if not options.solver.startswith('cht') or typ!='mappedWall':raise ValueError(name+': CHT için CHT solver ve mappedWall mesh gerekir.')
            attrs=p['attributes']
            if not attrs.get('sampleRegion') or not attrs.get('samplePatch'):raise ValueError(name+': mesh içinde sampleRegion/samplePatch eşleşmesi eksik.')
        if not 0<=float(p['emissivity'])<=1:raise ValueError(name+': emissivite 0–1 aralığında olmalı.')
        # Initial wall enthalpy uses the initial composition; runtime uses local composition.
        r=dict(p)
        if thermal=='fixed':r.update(ha=table.state(dict(initial,T=p['T']),name)['ha'])
        result.append(r)
    return initial,result

def write_boundaries(stage,case,o,report,config):
    from openfoam_case import foam,vector
    from case_boundary_examples import boundary_examples
    stage,case=Path(stage),Path(case);base=stage/'constant'/o.region
    table=TemperatureTable(base/'table.npz');initial,patches=validate_setup(config,table,o,case)
    fields={'U':('0 1 -1 0 0 0 0','('+vector(initial['U'].replace(',',' '))+')'),
      'p':('1 -1 -2 0 0 0 0',initial['p']),'T':('0 0 0 1 0 0 0',initial['T']),
      'ha':('0 2 -2 0 0 0 0',initial['ha']),'C':('0 0 0 0 0 0 0',initial['C']),
      'Zmean':('0 0 0 0 0 0 0',initial['Zmean']),'Zvar':('0 0 0 0 0 0 0',initial['Zvar']),
      'alphat':('1 -1 -1 0 0 0 0',0)}
    if o.turbulence!='laminar':fields.update(k=('0 2 -2 0 0 0 0',initial['k']),epsilon=('0 2 -3 0 0 0 0',initial['epsilon']),nut=('0 2 -1 0 0 0 0',0))
    if 'Spray' in o.solver or o.solver=='sprayFGMFoam':
        ns=sum(n.startswith('Y_') for n in table.names);fields['Ydefault.carrier']=('0 0 0 0 0 0 0',1/ns)
    if o.radiation:fields['G']=('1 0 -3 0 0 0 0',4*5.670374419e-8*float(initial['T'])**4)
    def bc(kind,val,extra=''):return f'type {kind}; {extra} value uniform {val};'
    for name,(dim,value) in fields.items():
        entries=[]
        for p in patches:
            role=p['role'];val=p.get(name,value)
            if name=='U':val='('+vector(p['U'].replace(',',' '))+')'
            if role=='special':condition='type '+p['mesh_type']+';'
            elif name in ('k','epsilon'):
                from turbulence_boundary import condition as turbulence_condition
                condition=turbulence_condition(p,name,o.turbulence)
            elif role=='wall':
                thermal=p['thermal']
                if name=='T' and thermal=='fixed':condition=bc('fixedValue',p['T'])
                elif name=='ha' and thermal=='fixed':condition=bc('fixedValue',p['ha'])
                elif name=='T' and thermal=='cht':condition=bc('compressible::fgmCoupledTemperature',value,'Tnbr T; kappaMethod fluidThermo; '+('qr qr; qrNbr none;' if o.radiation else ''))
                elif name=='ha' and thermal=='cht':condition=bc('fgmCoupledEnthalpy',value,f'refValue uniform {value}; refGradient uniform 0; valueFraction uniform .5;')
                else:
                    examples=boundary_examples(o,o.region,name,value,[{},{}],[])
                    condition=re.search(r'\bwalls \{([^}]+)\}',examples)[1]
            elif name in ('nut','alphat','Ydefault.carrier'):condition=bc('calculated',value)
            elif name=='G':condition=bc('zeroGradient',value)
            elif name=='T':condition=bc('fixedValue',val) if role=='inlet' else bc('calculated',value)
            elif name=='p':condition=bc('zeroGradient',val) if role=='inlet' else bc('fixedValue',val)
            elif role=='inlet':condition=bc('fixedValue',val)
            elif name=='U':condition=bc('pressureInletOutletVelocity',value)
            else:condition=bc('inletOutlet',val,f'inletValue uniform {val};')
            if role!='special' and name in ('T','U','p'):
                from field_boundary import condition as field_condition
                condition=field_condition(p,name,o.turbulence) or condition
            if role!='special' and name=='ha':
                temperature_kind=p.get('field_bc',{}).get('T',{}).get('type','auto')
                if temperature_kind=='zeroGradient':condition='type zeroGradient;'
                elif temperature_kind=='fixedValue':
                    state=p if role!='wall' else dict(initial,T=p['T'])
                    condition=bc('fixedValue',table.state(state,p['name'])['ha'])
            entries.append(f"    {p['name']} {{ {condition} }}")
        rel=Path('0')/o.region/name
        foam(stage/rel,f'dimensions [{dim}];\ninternalField uniform {value};\nboundaryField {{\n'+ '\n'.join(entries)+'\n}', 'volVectorField' if name=='U' else 'volScalarField')
        if rel.as_posix() not in report['case_setup']['created']:report['case_setup']['created'].append(rel.as_posix())
        if rel.as_posix() in report['case_setup']['preserved']:report['case_setup']['preserved'].remove(rel.as_posix())
    if o.radiation:
        foam(base/'boundaryRadiationProperties','\n'.join(p['name']+f" {{ type lookup; emissivity {p.get('emissivity',1)}; absorptivity {p.get('emissivity',1)}; }}" for p in patches if p['role']!='special'))
    # Validate reciprocal mapped interfaces. Other solid fields remain user-controlled.
    for p in patches:
        if p.get('thermal')!='cht' or p['role']!='wall':continue
        region=p['attributes']['sampleRegion'];other=p['attributes']['samplePatch']
        if not NAME.fullmatch(region) or not NAME.fullmatch(other):raise ValueError('Geçersiz CHT eşleşmesi.')
        bp=case/'constant'/region/'polyMesh/boundary'
        if not bp.exists():raise ValueError(f'CHT: hedef case içinde {region}/polyMesh/boundary gerekli.')
        solid=read_boundary(bp);match=next((x for x in solid['patches'] if x['name']==other),None)
        if not match or match['mesh_type']!='mappedWall' or match['attributes'].get('sampleRegion')!=o.region or match['attributes'].get('samplePatch')!=p['name']:
            raise ValueError(p['name']+': karşılıklı CHT mesh eşleşmesi bulunamadı.')
        target=case/'0'/region/'T'
        if not target.exists():raise ValueError(f'CHT: {target} katı T sınırları önce tanımlanmalı.')
        text=target.read_text(encoding='utf-8');pattern=r'\b'+re.escape(other)+r'\s*\{[^{}]*\}'
        replacement=other+' { '+bc('compressible::fgmCoupledTemperature',initial['T'],'Tnbr T; kappaMethod solidThermo; '+('qr none; qrNbr qr;' if o.radiation else ''))+' }'
        text,count=re.subn(pattern,lambda _:replacement,text)
        if count!=1:raise ValueError(other+': katı T dosyasında tek açık patch girdisi gerekli.')
        rel=Path('0')/region/'T';(stage/rel).parent.mkdir(parents=True,exist_ok=True);(stage/rel).write_text(text,encoding='utf-8')
        if rel.as_posix() not in report['case_setup']['created']:report['case_setup']['created'].append(rel.as_posix())
        if rel.as_posix() in report['case_setup']['preserved']:report['case_setup']['preserved'].remove(rel.as_posix())
    report['boundary_setup']=dict(source=config['source'],patch_count=len(patches),initial=initial,patches=patches,
        note='Sabit T duvarlarında ha runtime içinde yerel bileşimle güncellenir. Mesh kopyalanmadı. Fiziksel değerler kullanıcı girdileridir.')
    (base/'fgmBoundarySetup.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    report['case_setup']['initial_state']=initial
    report['case_setup']['boundary_conditions']='Imported mesh patches; temperature-driven enthalpy'
    report['required_actions']=[
        '0 akışkan alanları seçilen boundary patch adlarıyla ve kullanıcı değerleriyle oluşturuldu. Üzerine yazılan dosyalar seçilen yedekleme politikasına tabidir.',
        'Mesh dosyaları kopyalanmadı. Tam polyMesh klasörünü hedef case/bölge içine yerleştirin; yalnızca boundary dosyası bir mesh değildir.',
        'Mevcut system dosyaları korundu; solver ve kütüphaneleri seçilen solver ile eşleştirin.',
        'Sabit T duvarında ha yerel bileşime göre runtime içinde güncellenir. Gelecekteki yerel sıcaklık erişilebilirliği çözüm sırasında da kontrol edilir.',
        'CHT için karşılıklı mappedWall mesh ve mevcut katı T alanı doğrulanır; katı tarafın diğer sınır koşulları korunur.']
