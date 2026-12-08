"""Guided OpenCFD field BCs; literal parsing never evaluates directives."""
import copy, math, re
from turbulence_boundary import choices as turbulence_choices, parameters as turbulence_parameters, dictionary_body

FIELDS=('T','U','p','k','epsilon')
def choices(field):
    if field in ('k','epsilon'):return turbulence_choices(field)
    scalar=0. if field=='p' else 300.
    val='0 0 0' if field=='U' else scalar
    d={'auto':{},'fixedValue':{},'zeroGradient':{},'calculated':{},
       'inletOutlet':{'inletValue':val,'phi':'phi'},
       'fixedGradient':{'gradient':'0 0 0' if field=='U' else 0.},
       'mixed':{'refValue':val,'refGradient':'0 0 0' if field=='U' else 0.,'valueFraction':.5},
       'uniformFixedValue':{'uniformValue':val}}
    if field=='U':d.update(noSlip={},slip={},movingWallVelocity={},
        pressureInletOutletVelocity={'phi':'phi'},
        flowRateInletVelocity={'flowRateMode':'volumetricFlowRate','flowRate':.001,'rho':'rho','rhoInlet':1.},
        pressureDirectedInletVelocity={'inletDirection':'1 0 0','phi':'phi','rho':'rho'})
    if field=='p':d.update(totalPressure={'p0':101325.,'U':'U','phi':'phi','rho':'rho','psi':'none','gamma':1.4},
        fixedFluxPressure={})
    return d

def parameters(field,kind,value):
    if field in ('k','epsilon'):return turbulence_parameters(field,kind,value)
    d=copy.deepcopy(choices(field).get(kind) or {})
    for key in ('inletValue','refValue','uniformValue','p0'):
        if key in d:d[key]=value
    return d

def entries(text):
    """Return ordered (key, value, dictionary, start, end) entries with offsets."""
    # Comments are masked to retain offsets for patch-only updates.
    clean=re.sub(r'/\*.*?\*/|//[^\n]*',lambda m:' '*len(m[0]),text,flags=re.S)
    if re.search(r'#|\$',clean):raise ValueError('Include/makro içeren alanı önce OpenFOAM ile genişletin; dosya değiştirilmedi.')
    toks=list(re.finditer(r'"(?:\\.|[^"\\])*"|[{}();]|[^\s{}();]+',clean))
    i=0;result=[]
    while i<len(toks):
        start=toks[i].start();key=toks[i][0];i+=1
        if i>=len(toks):raise ValueError('Eksik OpenFOAM girdisi: '+key)
        value_start=toks[i].start();nested=toks[i][0]=='{';stack=[]
        while i<len(toks):
            token=toks[i][0]
            if token in ('{','('):stack.append(token)
            elif token in ('}',')'):
                if not stack or stack.pop()!=('{' if token=='}' else '('):raise ValueError('OpenFOAM parantezleri eşleşmiyor.')
                if nested and not stack:
                    end=toks[i].end();value=text[value_start+1:toks[i].start()];i+=1
                    if i<len(toks) and toks[i][0]==';':end=toks[i].end();i+=1
                    break
            elif token==';' and not stack:
                end=toks[i].end();value=text[value_start:toks[i].start()].strip();i+=1;break
            i+=1
        else:raise ValueError('Eksik noktalı virgül veya kapanmamış sözlük: '+key)
        result.append((key,value,nested,start,end))
    return result

def plain(value,vector=False):
    value=re.sub(r'^(uniform|constant)\s+','',value.strip())
    if vector:
        values=value.strip('() ').split()
        if len(values)!=3:raise ValueError('Üç hız bileşeni gerekli.')
        nums=[float(v) for v in values]
        if not all(math.isfinite(v) for v in nums):raise ValueError('Sonlu vektör gerekli.')
        return ' '.join(values)
    x=float(value)
    if not math.isfinite(x):raise ValueError('Sonlu sayı gerekli.')
    return x

def imported_selection(field,body,fallback):
    parsed=entries(body);d={k:v for k,v,_,_,_ in parsed};kind=d.get('type','')
    if not kind:raise ValueError(field+': type eksik.')
    val=fallback
    try:val=plain(d.get('value',str(fallback)),field=='U')
    except ValueError:pass
    schema=choices(field).get(kind);pars=parameters(field,kind,val)
    raw='\n'.join(body[a:b].strip() for k,_,_,a,b in parsed if k!='type')
    if kind=='flowRateInletVelocity':
        rates=[key for key in ('volumetricFlowRate','massFlowRate') if key in d]
        if len(rates)==1:
            d['flowRateMode']=rates[0];d['flowRate']=d.pop(rates[0])
    try:
        if schema is None or set(d)-{'type','value'}-set(schema):raise ValueError()
        if 'value' in d:plain(d['value'],field=='U')
        for key,default in pars.items():
            if key not in d:continue
            if isinstance(default,bool):
                if d[key] not in ('true','false','yes','no','on','off'):raise ValueError()
                pars[key]=d[key] in ('true','yes','on')
            elif isinstance(default,(int,float)):pars[key]=plain(d[key])
            elif key in ('inletValue','refValue','refGradient','gradient','uniformValue','inletDirection') and field=='U':pars[key]=plain(d[key],True)
            else:pars[key]=d[key]
        return dict(type=kind,parameters=pars,mode='guided',dictionary=''),val
    except (ValueError,TypeError):
        return dict(type=kind,parameters={},mode='dictionary',dictionary=raw),val

def condition(p,field,model='kEpsilon'):
    if field in ('k','epsilon'):
        from turbulence_boundary import condition as turbulence_condition
        return turbulence_condition(p,field,model)
    s=p.get('field_bc',{}).get(field,{});kind=s.get('type','auto')
    if kind=='auto':return None
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_:]*',kind):raise ValueError('Geçersiz BC tipi: '+kind)
    if s.get('mode')=='dictionary' or choices(field).get(kind) is None:
        body=s.get('dictionary','')
        if not body.strip():raise ValueError(kind+': OpenFOAM parametrelerini girin veya hazır alanlara dönün.')
        return 'type '+kind+';\n'+dictionary_body(body)
    if kind in ('noSlip','slip','movingWallVelocity') and p['mesh_type'] not in ('wall','mappedWall'):raise ValueError(kind+' duvar patch gerektirir.')
    pars=s.get('parameters',{});schema=choices(field)[kind]
    if set(schema)-set(pars):raise ValueError(kind+': eksik parametre.')
    val=plain(str(p[field]),field=='U');value='('+val+')' if field=='U' else f'{val:.17g}'
    result=['type '+kind+';']
    for key,default in schema.items():
        if key=='flowRateMode':continue
        raw=pars[key];prefix='';output_key=key
        if kind=='flowRateInletVelocity' and key in ('rho','rhoInlet') and pars['flowRateMode']=='volumetricFlowRate':continue
        if key=='flowRate':
            output_key=pars['flowRateMode']
            if output_key not in ('volumetricFlowRate','massFlowRate'):raise ValueError('Debi türü geçersiz.')
            prefix='constant '
        if isinstance(default,(int,float)):
            x=plain(str(raw));raw=f'{x:.17g}'
            if key=='valueFraction' and not 0<=x<=1:raise ValueError('valueFraction 0–1 olmalı.')
            if key in ('gamma','rhoInlet') and x<=0:raise ValueError(key+' pozitif olmalı.')
        elif field=='U' and key in ('inletValue','refValue','refGradient','gradient','uniformValue','inletDirection'):raw='('+plain(str(raw),True)+')'
        else:
            raw=str(raw)
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.:]*',raw):raise ValueError(key+': geçersiz alan adı.')
        if key in ('inletValue','refValue','refGradient','gradient','valueFraction','p0'):prefix='uniform '
        if key=='uniformValue':prefix='constant '
        result.append(f'{output_key} {prefix}{raw};')
    if kind not in ('zeroGradient','noSlip','slip'):result.append('value uniform '+value+';')
    return ' '.join(result)
