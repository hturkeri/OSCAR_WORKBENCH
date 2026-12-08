"""Validated CHEMKIN to Cantera YAML conversion."""
import os
import re
import tempfile
from pathlib import Path

def safe_name(value):
    value=value.strip()
    if (not value or value in ('.','..') or re.search(r'[<>:"/\\|?*\x00-\x1f]',value)
            or value.endswith(('.', ' ')) or value.split('.')[0].upper() in
            {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}):
        raise ValueError('Geçerli bir Windows dosya/klasör adı girin.')
    return value

def convert_yaml(project_dir,name,chemistry,thermo='',transport='',overwrite=False):
    import cantera as ct
    from cantera import ck2yaml
    root=Path(project_dir).resolve()
    if not root.is_dir():raise ValueError('Önce bir proje oluşturun veya açın.')
    name=safe_name(name)
    if not name.lower().endswith(('.yaml','.yml')):name+='.yaml'
    target=root/name
    if target.is_symlink():raise ValueError('Çıktı bir sembolik bağlantı olamaz.')
    if target.exists() and not overwrite:raise FileExistsError('YAML zaten var. Farklı ad girin veya üzerine yazmayı seçin.')
    inputs=[]
    for label,value in [('Kimyasal mekanizma',chemistry),('Thermo',thermo),('Transport',transport)]:
        if not value and label!='Kimyasal mekanizma':inputs.append(None);continue
        path=Path(value).resolve()
        if not value or not path.is_file():raise ValueError(label+' dosyası bulunamadı.')
        if path==target:raise ValueError('Çıktı, giriş dosyasının üzerine yazamaz.')
        inputs.append(str(path))
    with tempfile.TemporaryDirectory(prefix='.yaml-',dir=root) as tmp:
        candidate=Path(tmp)/name
        normalizations=[]
        # Some CHEMKIN exporters use ENDOFDATA as the section terminator.
        # Normalize only a complete, non-commented marker; retain NASA columns
        # and all scientific data byte-for-byte, without modifying user files.
        for index in (0,1):
            if inputs[index] is None:continue
            source=Path(inputs[index]);raw=source.read_bytes()
            normalized,count=re.subn(rb'^([ \t]*)ENDOFDATA([ \t]*(?:![^\r\n]*)?)(\r?)$',
                                     rb'\g<1>END\g<2>\g<3>',raw,flags=re.MULTILINE|re.IGNORECASE)
            if count:
                prepared=Path(tmp)/('input-'+str(index)+'.inp');prepared.write_bytes(normalized)
                inputs[index]=str(prepared)
                normalizations.append(f'{source.name}: ENDOFDATA → END ({count})')
        ck2yaml.convert(inputs[0],thermo_file=inputs[1],transport_file=inputs[2],out_name=str(candidate),quiet=True,permissive=False)
        gas=ct.Solution(str(candidate))
        if inputs[2]:
            _=gas.viscosity;_=gas.thermal_conductivity
        if overwrite:os.replace(candidate,target)
        else:
            # Windows rename refuses an existing destination, including races.
            os.rename(candidate,target)
        return {'path':str(target),'species':gas.n_species,'reactions':gas.n_reactions,'normalizations':normalizations}
