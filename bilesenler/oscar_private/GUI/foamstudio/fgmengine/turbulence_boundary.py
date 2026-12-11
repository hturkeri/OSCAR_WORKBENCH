"""OpenCFD v2106 k/epsilon boundary selections and dictionary serialization."""
import math,re

# Simple controls use numbers; Function1/mapping/expression definitions use an
# explicit dictionary editor, without interpreting directives in this program.
COMMON={
 'auto':{},'fixedValue':{},'zeroGradient':{},
 'inletOutlet':{'inletValue':.01,'phi':'phi'},
 'outletInlet':{'outletValue':.01,'phi':'phi'},
 'fixedGradient':{'gradient':0.},
 'mixed':{'refValue':.01,'refGradient':0.,'valueFraction':.5},
 'freestream':{'freestreamValue':.01,'phi':'phi'},
 'uniformFixedValue':{'uniformValue':.01},
 'uniformFixedGradient':{'uniformGradient':0.},
 'uniformInletOutlet':{'uniformInletValue':.01,'phi':'phi'},
 'fixedMean':{'meanValue':.01},
}
WALL={'kqRWallFunction':{},'kLowReWallFunction':{'Cmu':.09,'kappa':.41,'E':9.8,'Ceps2':1.9,'Ck':-.416,'Bk':8.366,'C':11.},
 'epsilonWallFunction':{'Cmu':.09,'kappa':.41,'E':9.8,'lowReCorrection':False,'blending':'stepwise','n':2.}}
SPECIFIC={'k':{'turbulentIntensityKineticEnergyInlet':{'intensity':.05,'U':'U','phi':'phi'},'kqRWallFunction':WALL['kqRWallFunction'],'kLowReWallFunction':WALL['kLowReWallFunction']},
 'epsilon':{'turbulentMixingLengthDissipationRateInlet':{'mixingLength':.007,'k':'k','phi':'phi'},'epsilonWallFunction':WALL['epsilonWallFunction']}}
ADVANCED=('fixedInternalValue','fixedProfile','fixedMeanOutletInlet','scaledFixedValue',
 'uniformMixed','turbulentInlet','timeVaryingMappedFixedValue','mapped','mappedField',
 'mappedMixed','mappedMixedField','mappedFixedInternalValue','mappedFixedPushedInternalValue',
 'outletMappedUniformInlet','advective','waveTransmissive','exprFixedValue','exprMixed',
 'codedFixedValue','codedMixed')
UNIFORM={'inletValue','outletValue','gradient','refValue','refGradient','valueFraction','freestreamValue'}
FUNCTION={'uniformValue','uniformGradient','uniformInletValue','meanValue'}
BLENDING=('stepwise','max','binomial','exponential','tanh')

def choices(field):return {**COMMON,**SPECIFIC[field],**{k:None for k in ADVANCED}}

def default_bc(p,field,model):
    if p['role']=='wall':return ('kqRWallFunction' if field=='k' else 'epsilonWallFunction') if model=='kEpsilon' else 'zeroGradient'
    return 'fixedValue' if p['role']=='inlet' else 'inletOutlet'

def parameters(field,kind,value=.01):
    d=choices(field).get(kind)
    if d is None:return {}
    d=dict(d)
    for k in ('inletValue','outletValue','refValue','freestreamValue','uniformValue','uniformInletValue','meanValue'):
        if k in d:d[k]=value
    return d

def dictionary_body(text):
    """Check literal dictionary structure only; never run embedded OpenFOAM code."""
    clean=re.sub(r'/\*.*?\*/|//[^\n]*','',text,flags=re.S)
    # Preserve code blocks verbatim, but do not mistake their braces for Foam braces.
    clean=re.sub(r'#\{.*?#\}','CODE',clean,flags=re.S)
    clean=re.sub(r'"(?:\\.|[^"\\])*"','STRING',clean)
    depth=0;stack=[]
    for token in re.findall(r'[{}()]|[A-Za-z_][\w:]*|;',clean):
        if token in ('{','('):stack.append(token)
        elif token in ('}',')'):
            if not stack or stack.pop()!=('{' if token=='}' else '('):raise ValueError('Gelişmiş katsayılarda parantezler eşleşmiyor.')
        elif token=='type' and not stack:raise ValueError('type ayrı seçilir; katsayılara ikinci bir type eklemeyin.')
    if stack:raise ValueError('Gelişmiş katsayılarda kapanmamış parantez var.')
    if re.search(r'#(?:include|inputMode|remove|calc|eval|codeStream)\b',clean) or '$' in clean:
        raise ValueError('Gelişmiş girdiler bağımsız olmalı; include/makro/dinamik sözlük direktifi kullanmayın.')
    return text.strip()

def condition(p,field,model):
    selection=p.get('turbulence_bc',{}).get(field,{'type':'auto'})
    kind=selection.get('type','auto')
    if kind=='auto':kind=default_bc(p,field,model);pars=parameters(field,kind,p[field]);body=''
    else:pars=selection.get('parameters',{});body=selection.get('dictionary','')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_:]*',kind):raise ValueError(field+': geçersiz sınır koşulu adı.')
    if kind in WALL:
        if kind not in SPECIFIC[field]:raise ValueError(kind+' '+field+' alanına ait değil.')
        if p['mesh_type'] not in ('wall','mappedWall') or p['role']!='wall':raise ValueError(kind+' duvar mesh gerektirir.')
        if model=='fgmEWTKEpsilon':raise ValueError('fgmEWTKEpsilon kendi iki katman modelini kullanır; k/epsilon için auto veya zeroGradient seçin.')
    if kind=='turbulentIntensityKineticEnergyInlet' and field!='k':raise ValueError('Türbülans şiddeti koşulu yalnız k içindir.')
    if kind=='turbulentMixingLengthDissipationRateInlet' and field!='epsilon':raise ValueError('Karışım uzunluğu koşulu yalnız epsilon içindir.')
    if kind in ('turbulentIntensityKineticEnergyInlet','turbulentMixingLengthDissipationRateInlet') and p['role']=='wall':raise ValueError(kind+' giriş/çıkış patch için kullanılmalı.')
    if kind in ('calculated','extrapolatedCalculated','empty','wedge','symmetry','symmetryPlane','cyclic','cyclicAMI','processor','processorCyclic'):
        raise ValueError(kind+': çözülen k/epsilon için genel patch seçeneği değil; özel mesh koşulları boundary üzerinden korunur.')
    if kind.endswith('WallFunction') and kind not in SPECIFIC[field]:raise ValueError(kind+' bu alan için uygun değil.')
    val=float(p[field])
    if not math.isfinite(val) or val<0:raise ValueError(field+': başlangıç/sınır değeri sonlu ve negatif olmayan sayı olmalı.')
    schema=choices(field).get(kind)
    if schema is None or selection.get('mode')=='dictionary':
        if not body.strip():raise ValueError(kind+': gelişmiş OpenFOAM katsayılarını girin; zorunlu alanları koşul dokümanından kontrol edin.')
        return 'type '+kind+';\n'+dictionary_body(body)
    if body.strip():raise ValueError(kind+': hazır alanlarla gelişmiş sözlük birlikte kullanılamaz.')
    missing=set(schema)-set(pars)
    if missing:raise ValueError(kind+': eksik katsayılar '+', '.join(sorted(missing)))
    entries=[]
    for key,default in schema.items():
        value=pars[key]
        if isinstance(default,bool):
            if value not in (True,False,'true','false'):raise ValueError(key+': true/false gerekli.')
            raw='true' if value in (True,'true') else 'false'
        elif isinstance(default,str):
            raw=str(value)
            if key=='blending' and raw not in BLENDING:raise ValueError('Geçersiz blending yöntemi.')
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.:]*',raw):raise ValueError(key+': geçersiz alan adı.')
        else:
            x=float(value)
            if not math.isfinite(x):raise ValueError(key+': sonlu sayı gerekli.')
            if key in ('intensity','valueFraction') and not 0<=x<=1:raise ValueError(key+': 0–1 aralığında olmalı (0.05 = %5).')
            if key in ('mixingLength','Cmu','kappa','E','Ceps2','C','n') and x<=0:raise ValueError(key+': pozitif olmalı.')
            if key in ('inletValue','outletValue','refValue','freestreamValue','uniformValue','uniformInletValue','meanValue') and x<0:raise ValueError(key+': negatif olamaz.')
            raw=f'{x:.17g}'
        entries.append(f'{key} '+('uniform ' if key in UNIFORM else 'constant ' if key in FUNCTION else '')+raw+';')
    if kind=='epsilonWallFunction' and pars.get('lowReCorrection') in (True,'true') and pars.get('blending')!='stepwise':
        raise ValueError('lowReCorrection yalnız stepwise blending ile etkilidir; uyumlu seçim yapın.')
    return f'type {kind}; '+' '.join(entries)+f' value uniform {val:.17g};'
