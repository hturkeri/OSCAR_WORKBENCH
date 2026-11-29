"""Load the admitted standalone SAB/SCDOC subset without display facets."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

from .acis_sab import SabError, read_sab
from .acis_step import ExactWriter


def _xml(data):
    root=ET.fromstring(data)
    for el in root.iter():
        el.tag=el.tag.rsplit('}',1)[-1]
    return root


def convert_exact_source(path: str | Path) -> tuple[str, dict]:
    """Return STEP text and provenance, failing closed outside the tested subset.

    SCDOC support requires one visible body instance, one SAB member, identity
    placement and no external relationships. Multi-part assemblies are rejected.
    """
    path=Path(path)
    if path.stat().st_size>128*1024*1024:
        raise SabError('Source exceeds the 128 MiB reader limit')
    source_bytes=path.read_bytes()
    metadata={};member=None
    if path.suffix.lower()=='.sab':
        data=source_bytes
    elif path.suffix.lower() in ('.scdoc', '.scdocx'):
        with zipfile.ZipFile(io.BytesIO(source_bytes)) as z:
            entries=z.infolist();names=[i.filename for i in entries]
            if len(set(names))!=len(names):
                raise SabError('Duplicate archive members')
            members=[n for n in names if n.startswith('SpaceClaim/Geometry/') and Path(n).suffix.lower() in ('.sab','.sat','.x_b','.x_t')]
            if len(members)!=1 or not members[0].lower().endswith('.sab'):
                raise SabError('Exactly one SAB member required; mixed/multiple CAD streams unsupported')
            member=members[0]
            def read(name):
                info=z.getinfo(name)
                if info.file_size>64*1024*1024:
                    raise SabError(f'Archive member exceeds reader limit: {name}')
                return z.read(name)
            data=read(member)
            doc=_xml(read('SpaceClaim/document.xml'))
            render=_xml(read('SpaceClaim/Graphics/renderlist.xml'))
            for name in names:
                if name.endswith('.rels'):
                    if any(el.get('TargetMode','').lower()=='external' and not el.get('Type','').endswith('/external/importSource') for el in _xml(read(name)).iter()):
                        raise SabError('External references unsupported')
            bodies=list(doc.iter('NominalBodyDef'))
            if len(bodies)!=1 or (bodies[0].findtext('type') or '').lower()!='solid':
                raise SabError('Exactly one solid body definition required')
            views=render.findall('View')
            if not views: raise SabError('Missing assembly placement information')
            instances=[]
            for item in views[-1].findall('Item'):
                for body in item.findall('Body'):
                    transform=[float(n) for n in item.get('Transform','').split(',') if n]
                    identity=[1.0 if i%5==0 else 0.0 for i in range(16)]
                    if len(transform)!=16 or any(not abs(a-b)<=1e-12 for a,b in zip(transform,identity)):
                        raise SabError('Non-identity component placement unsupported')
                    if body.get('Visible','1')!='1': raise SabError('Hidden body unsupported')
                    instances.append(body.get('Id'))
            if len(instances)!=1: raise SabError('Exactly one body instance required')
            groups={}
            for ns in doc.iter('NamedSelectionDef'):
                name=ns.findtext('name') or ns.get('Id')
                refs=[]
                objects=ns.find('objects')
                if objects is None: raise SabError('Missing named-selection objects')
                for item in objects.iter('item'):
                    ref=item.get('refId','')
                    if not ref:
                        continue
                    match=re.fullmatch(r'(.+):(\d+)',ref)
                    if match:
                        section='0' if len(match[1])>4 else match[1]
                        refs.append(section+':'+match[2])
                    else: raise SabError('Unsupported named-selection reference')
                if name in groups: raise SabError('Duplicate named-selection name')
                groups[name]=refs
            captions = {el.findtext('subjectId'): el.findtext('name') for el in doc.iter()
                        if el.tag in ('CaptionDef', 'RootCaptionDef') and el.findtext('name')}
            body_element = next(b for item in views[-1].findall('Item') for b in item.findall('Body'))
            color = int(body_element.get('Color', '0')) & 0xffffffff
            metadata={'named_selections':groups,'body_moniker':instances[0],
                      'body_name': captions.get(instances[0], 'Solid'),
                      'body_color': [(color >> shift & 255)/255 for shift in (16,8,0)],
                      'captions': captions,
                      'document_units': doc.findtext('.//lengthProperties/type') or 'm'}
    else:
        raise SabError('Standalone reader accepts .sab and .scdoc')
    document=read_sab(data)
    writer=ExactWriter(document)
    text=writer.write()
    faces={r.index:writer.cad_ids.get(r.index) for r in document.records if r.name=='face'}
    if member:
        if any(v is None for v in faces.values()) or len(set(faces.values()))!=len(faces):
            raise SabError('Missing or duplicate SCDOC face monikers')
        known=set(faces.values())
        body_record=next(r for r in document.records if r.name=='body')
        if writer.cad_ids.get(body_record.index)!=metadata['body_moniker']:
            raise SabError('SAB body and SCDOC instance monikers do not match')
        if {f.get('Id') for f in bodies[0].iter('NominalFaceDef')}!=known:
            raise SabError('SCDOC document faces do not match the SAB faces')
        for name,refs in metadata['named_selections'].items():
            if not set(refs)<=known:
                raise SabError(f'Non-face or unresolved named selection: {name}')
    manifest={
        'source':str(path.resolve()),'source_sha256':hashlib.sha256(source_bytes).hexdigest(),
        'sab_member':member,'sab_sha256':hashlib.sha256(data).hexdigest(),
        'reader':'FoamMesher independent SAB 2900 subset',
        'geometry':'analytic CAD; no display facets used',
        'spaceclaim_runtime_required':False,
        'step_sha256':hashlib.sha256(text.encode('ascii')).hexdigest(),
        'inventory':document.inventory(),'header':document.header,
        'face_record_monikers':faces,**metadata,
        'face_identities': {moniker: writer.face_identity(index) for index, moniker in faces.items()},
        'validation':'topology and curve endpoints checked; STEP kernel validation not run',
    }
    return text,manifest
