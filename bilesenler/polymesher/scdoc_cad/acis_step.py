"""Experimental exact ACIS 2900 -> STEP writer, independent of Ansys.

Supported: one untransformed closed shell, lines, ellipses, planes, circular
cones/cylinders, ring tori and ellipse-generated surfaces of revolution.
Unsupported geometry raises an error; no faceted substitution is performed.
"""
from __future__ import annotations

import math
from .acis_sab import SabDocument, SabError


def _length(v):
    return math.sqrt(sum(x*x for x in v))


class _Step:
    def __init__(self):
        self.lines = []

    def add(self, expression):
        self.lines.append(f'#{len(self.lines)+1}={expression};')
        return f'#{len(self.lines)}'

    @staticmethod
    def num(value):
        if not math.isfinite(value):
            raise SabError('Non-finite STEP number')
        text = format(value, '.17g').upper()
        if '.' not in text.split('E')[0]:
            text = text.replace('E', '.E') if 'E' in text else text + '.'
        return text

    def point(self, v):
        return self.add("CARTESIAN_POINT('',(" + ','.join(self.num(x) for x in v) + '))')

    def direction(self, v):
        length = _length(v)
        if length <= 1e-15:
            raise SabError('Zero CAD direction')
        return self.add("DIRECTION('',(" + ','.join(self.num(x/length) for x in v) + '))')

    def axis(self, p, n, x):
        if abs(sum(a*b for a,b in zip(n,x))) > 1e-8*_length(n)*_length(x):
            raise SabError('Non-orthogonal CAD frame')
        return self.add(f"AXIS2_PLACEMENT_3D('',{self.point(p)},{self.direction(n)},{self.direction(x)})")


class ExactWriter:
    def __init__(self, document: SabDocument):
        self.doc = document
        if document.header['version'] != 2900:
            raise SabError('Exact geometry schema currently supports ACIS version 2900 only')
        if document.header['units_mm'] <= 0:
            raise SabError('Explicit positive CAD unit required')
        self.s = _Step()
        self.scale = document.header['units_mm'] / 1000.0
        self.cache = {}
        self.cad_ids = {}
        attr_names = {}
        for r in document.records:
            if r.name not in ('string_attrib-name_attrib-gen-attrib','wstring_attrib-name_attrib-gen-attrib'):
                continue
            t=r.tokens
            if len(t)!=8 or t[6].tag!=7 or t[7].tag!=7 or t[4].tag!=12:
                raise SabError('Unsupported naming attribute layout')
            label=t[6].value
            prefix,sep,key=label.rpartition('%')
            if sep and key.isdigit():
                if prefix:
                    attr_names[key]=prefix
                label=attr_names.get(key,label)
            if label=='ATTRIB_XACIS_NAME':
                value=t[7].value
                if not all(part.isdigit() for part in value.split(':')) or value.count(':')!=1:
                    continue  # Display/product names are not face monikers.
                self.cad_ids[t[4].value]=value
        self.subtypes = {}
        for r in document.records:
            # Subtype IDs are explicit and shared across records, including
            # surface definitions embedded inside pcurves.
            for i, t in enumerate(r.tokens[:-2]):
                if t.tag == 15 and r.tokens[i+1].tag == 13 and r.tokens[i+1].value == 'rotsur':
                    key = r.tokens[i+2]
                    if key.tag != 4 or key.value in self.subtypes:
                        raise SabError('Invalid/duplicate rotation surface subtype ID')
                    depth = 1
                    j = i+1
                    while depth and j < len(r.tokens):
                        depth += (r.tokens[j].tag == 15) - (r.tokens[j].tag == 16)
                        j += 1
                    if depth:
                        raise SabError('Unclosed rotation surface subtype')
                    self.subtypes[key.value] = r.tokens[i+3:j-1]

    def record(self, index, kind=None):
        if not 0 <= index < len(self.doc.records):
            raise SabError(f'Invalid record index {index}')
        r = self.doc.records[index]
        if kind and r.name != kind:
            raise SabError(f'Record {index}: expected {kind}, found {r.name}')
        return r

    @staticmethod
    def val(tokens, index, tag):
        if index >= len(tokens) or tokens[index].tag not in (tag if isinstance(tag, tuple) else (tag,)):
            raise SabError(f'Unexpected token layout at field {index}')
        return tokens[index].value

    def fields(self, index, kind=None):
        r = self.record(index, kind)
        for i, tag in enumerate((12,4,4,12)):
            self.val(r.tokens,i,tag)
        if r.tokens[3].value != -1:
            raise SabError(f'Patterned record {index} unsupported')
        return r.tokens[4:]

    def pos(self, v):
        return tuple(x*self.scale for x in v)

    def ellipse(self, t, offset=0):
        p=self.val(t,offset,19); n=self.val(t,offset+1,20); major=self.val(t,offset+2,20)
        ratio=self.val(t,offset+3,6)
        if not 0 < ratio <= 1.0:
            raise SabError('Unsupported ellipse axis ratio')
        axis=self.s.axis(self.pos(p),n,major)
        radius=_length(major)*self.scale
        if abs(ratio-1) < 1e-14:
            return self.s.add(f"CIRCLE('',{axis},{self.s.num(radius)})")
        return self.s.add(f"ELLIPSE('',{axis},{self.s.num(radius)},{self.s.num(radius*ratio)})")

    def geometry(self, index):
        if ('geom',index) in self.cache:
            return self.cache['geom',index]
        r=self.record(index);t=self.fields(index);s=self.s;v=self.val
        if r.name=='straight-curve':
            p=v(t,0,19);d=v(t,1,20)
            vector=s.add(f"VECTOR('',{s.direction(d)},{s.num(_length(d)*self.scale)})")
            out=s.add(f"LINE('',{s.point(self.pos(p))},{vector})")
        elif r.name=='ellipse-curve':
            out=self.ellipse(t)
        elif r.name=='plane-surface':
            out=s.add(f"PLANE('',{s.axis(self.pos(v(t,0,19)),v(t,1,20),v(t,2,20))})")
        elif r.name=='cone-surface':
            p=v(t,0,19);n=v(t,1,20);major=v(t,2,20)
            if abs(v(t,3,6)-1)>1e-12:
                raise SabError('Elliptical cone unsupported')
            sine=v(t,6,6);cosine=v(t,7,6)
            if abs(sine*sine+cosine*cosine-1)>1e-8:
                raise SabError('Invalid cone angle')
            # STEP requires a positive cone semi-angle. Reverse the axis for
            # ACIS cones whose radius decreases along their stored normal.
            if sine < 0:
                n=tuple(-x for x in n)
            axis=s.axis(self.pos(p),n,major);radius=s.num(_length(major)*self.scale)
            if abs(sine)<1e-14:
                out=s.add(f"CYLINDRICAL_SURFACE('',{axis},{radius})")
            else:
                out=s.add(f"CONICAL_SURFACE('',{axis},{radius},{s.num(abs(math.atan2(sine,cosine)))})")
        elif r.name=='torus-surface':
            p=v(t,0,19);n=v(t,1,20);major=v(t,2,6);minor=v(t,3,6);x=v(t,4,20)
            if not major>minor>0:
                raise SabError('Only positive ring tori are supported')
            out=s.add(f"TOROIDAL_SURFACE('',{s.axis(self.pos(p),n,x)},{s.num(major*self.scale)},{s.num(minor*self.scale)})")
        elif r.name=='spline-surface':
            if v(t,0,(10,11)) or v(t,1,15) is not None or v(t,2,13)!='ref':
                raise SabError('Only forward referenced rotation surfaces supported')
            subtype=v(t,3,4)
            if subtype not in self.subtypes:
                raise SabError(f'Unsupported spline subtype {subtype}')
            q=self.subtypes[subtype]
            if v(q,0,13)!='ellipse':
                raise SabError('Only ellipse-generated rotation surfaces supported')
            curve=self.ellipse(q,1)
            # ellipse: location, axis, major, ratio, two interval flags.
            if v(q,5,(10,11)) or v(q,6,(10,11)):
                raise SabError('Trimmed generating ellipse unsupported')
            # The stored rotation surface domain is carried by its accompanying
            # NURBS representation. Retain its generating-curve interval;
            # an untrimmed periodic ellipse can select the complementary face.
            if v(q,10,13)!='nurbs' or v(q,13,13)!='both':
                raise SabError('Unsupported rotation surface domain encoding')
            count=v(q,18,4)
            if count<2 or count>100000:
                raise SabError('Invalid rotation surface knot count')
            knots=[v(q,20+2*k,6) for k in range(count)]
            for k in range(count):
                if v(q,21+2*k,4)<1:
                    raise SabError('Invalid knot multiplicity')
            if any(a>=b for a,b in zip(knots,knots[1:])):
                raise SabError('Unordered rotation surface knots')
            curve=s.add(f"TRIMMED_CURVE('',{curve},(PARAMETER_VALUE({s.num(knots[0])})),(PARAMETER_VALUE({s.num(knots[-1])})),.T.,.PARAMETER.)")
            axis=s.add(f"AXIS1_PLACEMENT('',{s.point(self.pos(v(q,7,19)))},{s.direction(v(q,8,20))})")
            out=s.add(f"SURFACE_OF_REVOLUTION('',{curve},{axis})")
        else:
            raise SabError(f'Unsupported geometry record {index}: {r.name}')
        self.cache['geom',index]=out
        return out

    def vertex(self,index):
        if ('vertex',index) not in self.cache:
            t=self.fields(index,'vertex');p=self.fields(self.val(t,1,12),'point')
            self.cache['vertex',index]=self.s.add(f"VERTEX_POINT('',{self.s.point(self.pos(self.val(p,0,19)))})")
        return self.cache['vertex',index]

    def edge(self,index):
        if ('edge',index) not in self.cache:
            t=self.fields(index,'edge');v=self.val
            start=self.vertex(v(t,0,12));end=self.vertex(v(t,2,12))
            geom=self.geometry(v(t,5,12));sense='.F.' if v(t,6,(10,11)) else '.T.'
            self.check_edge_parameters(index,t)
            self.cache['edge',index]=self.s.add(f"EDGE_CURVE('sab:{index}',{start},{end},{geom},{sense})")
        return self.cache['edge',index]

    def check_edge_parameters(self,index,t):
        """Do not silently discard non-standard trim intervals in STEP edges."""
        v=self.val;curve=self.record(v(t,5,12));g=self.fields(curve.index)
        start=v(t,1,6);end=v(t,3,6);reversed_=v(t,6,(10,11))
        if reversed_:
            # This branch needs a separately verified reversed ACIS parameter
            # convention. Refuse it instead of guessing a trim direction.
            raise SabError(f'Reversed ACIS curve parameterization unsupported: edge {index}')
        if end<=start:
            raise SabError(f'Non-increasing edge parameters: {index}')
        if curve.name=='ellipse-curve' and end-start>2*math.pi+1e-9:
            raise SabError(f'Multiple-turn edge unsupported: {index}')
        for param,vertex in [(start,v(t,0,12)),(end,v(t,2,12))]:
            pt=self.fields(v(self.fields(vertex,'vertex'),1,12),'point')
            actual=v(pt,0,19);origin=v(g,0,19)
            if curve.name=='straight-curve':
                direction=v(g,1,20);expected=tuple(p+param*d for p,d in zip(origin,direction))
            elif curve.name=='ellipse-curve':
                axis=v(g,1,20);major=v(g,2,20);ratio=v(g,3,6);norm=_length(axis)
                n=tuple(x/norm for x in axis)
                minor=(n[1]*major[2]-n[2]*major[1],n[2]*major[0]-n[0]*major[2],n[0]*major[1]-n[1]*major[0])
                expected=tuple(p+math.cos(param)*a+math.sin(param)*ratio*b for p,a,b in zip(origin,major,minor))
            else:
                raise SabError(f'Unsupported edge trim validation: {curve.name}')
            error=_length(tuple(a-b for a,b in zip(actual,expected)))*self.scale
            if error>max(5*self.doc.header['absolute_tolerance']*self.scale,1e-9):
                raise SabError(f'Edge {index} parameter/vertex mismatch: {error:g} m')

    def chain(self,start,kind,next_field,circular=False):
        items=[];seen=set();index=start
        while index!=-1:
            if index in seen:
                if circular and index==start:
                    return items
                raise SabError(f'Invalid {kind} cycle at {index}')
            seen.add(index);items.append(index)
            index=self.val(self.fields(index,kind),next_field,12)
        if circular:
            raise SabError(f'Open {kind} chain')
        return items

    def face_identity(self, index):
        """Exact boundary samples for matching CAD identities after STEP import.

        OCC can add periodic seams and does not expose STEP face names through
        gmsh. Match original analytic boundaries, never display tessellation.
        """
        f = self.fields(index, 'face')
        surface = self.record(self.val(f, 4, 12))
        kind = surface.name
        if kind == 'cone-surface':
            kind = 'cylinder' if abs(self.val(self.fields(surface.index), 6, 6)) < 1e-14 else 'cone'
        kind = {'plane-surface': 'plane', 'torus-surface': 'torus',
                'spline-surface': 'surfaceofrevolution'}.get(kind, kind)
        points = []
        for loop in self.chain(self.val(f, 1, 12), 'loop', 0):
            for coedge in self.chain(self.val(self.fields(loop), 1, 12), 'coedge', 0, True):
                edge = self.fields(self.val(self.fields(coedge), 3, 12), 'edge')
                curve = self.record(self.val(edge, 5, 12))
                g = self.fields(curve.index)
                p = self.val(g, 0, 19)
                a, b = self.val(edge, 1, 6), self.val(edge, 3, 6)
                for fraction in (0., .125, .25, .5, .75, .875, 1.):
                    t = a + (b-a)*fraction
                    if curve.name == 'straight-curve':
                        xyz = tuple(x+t*y for x, y in zip(p, self.val(g, 1, 20)))
                    elif curve.name == 'ellipse-curve':
                        n, major, ratio = self.val(g, 1, 20), self.val(g, 2, 20), self.val(g, 3, 6)
                        n = tuple(x/_length(n) for x in n)
                        minor = (n[1]*major[2]-n[2]*major[1], n[2]*major[0]-n[0]*major[2], n[0]*major[1]-n[1]*major[0])
                        xyz = tuple(x+math.cos(t)*u+math.sin(t)*ratio*v for x,u,v in zip(p,major,minor))
                    else:
                        raise SabError('Unsupported CAD identity curve')
                    points.append(self.pos(xyz))
        return {'kind': kind, 'boundary_points_m': points}

    def face(self,index):
        t=self.fields(index,'face');v=self.val;s=self.s
        bounds=[]
        for loop in self.chain(v(t,1,12),'loop',0):
            q=self.fields(loop,'loop')
            if v(q,2,12)!=index:
                raise SabError('Loop owner mismatch')
            edges=[]
            for coedge in self.chain(v(q,1,12),'coedge',0,True):
                c=self.fields(coedge,'coedge')
                if v(c,5,12)!=loop:
                    raise SabError('Coedge owner mismatch')
                e=self.edge(v(c,3,12));sense='.F.' if v(c,4,(10,11)) else '.T.'
                edges.append(s.add(f"ORIENTED_EDGE('',*,*,{e},{sense})"))
            wire=s.add("EDGE_LOOP('',("+','.join(edges)+'))')
            bounds.append(s.add(f"FACE_BOUND('',{wire},.T.)"))
        if not bounds or v(t,6,(10,11)):
            raise SabError('Empty or double-sided face unsupported')
        surface=self.geometry(v(t,4,12));sense='.F.' if v(t,5,(10,11)) else '.T.'
        label='scdoc:'+self.cad_ids[index] if index in self.cad_ids else 'sab:'+str(index)
        return s.add(f"ADVANCED_FACE('{label}',("+','.join(bounds)+f'),{surface},{sense})')

    def write(self):
        inv=self.doc.inventory()
        if any(inv.get(k)!=1 for k in ('body','lump','shell')):
            raise SabError('Currently supports exactly one body, lump and shell')
        body=next(r for r in self.doc.records if r.name=='body')
        b=self.fields(body.index,'body');v=self.val
        if v(b,2,12)!=-1 or v(b,3,12)!=-1:
            raise SabError('Body wires/transforms unsupported')
        lump=v(b,1,12);l=self.fields(lump,'lump')
        if v(l,0,12)!=-1 or v(l,2,12)!=body.index:
            raise SabError('Unsupported lump topology')
        shell=v(l,1,12);sh=self.fields(shell,'shell')
        if any(v(sh,k,12)!=-1 for k in (0,1,3)) or v(sh,4,12)!=lump:
            raise SabError('Unsupported shell topology')
        faces=self.chain(v(sh,2,12),'face',0)
        if set(faces)!={r.index for r in self.doc.records if r.name=='face'}:
            raise SabError('Shell does not own every face')
        self.check_topology(faces)
        face_refs=[self.face(i) for i in faces]
        s=self.s
        closed=s.add("CLOSED_SHELL('',("+','.join(face_refs)+'))')
        solid=s.add(f"MANIFOLD_SOLID_BREP('SAB exact geometry',{closed})")
        length=s.add('(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT($,.METRE.))')
        angle=s.add('(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))')
        sr=s.add('(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())')
        tol=max(self.doc.header['absolute_tolerance']*self.scale,1e-10)
        uncertainty=s.add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE({s.num(tol)}),{length},'distance_accuracy_value','')")
        context=s.add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({uncertainty}))GLOBAL_UNIT_ASSIGNED_CONTEXT(({length},{angle},{sr}))REPRESENTATION_CONTEXT('','3D'))")
        rep=s.add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('',({solid}),{context})")
        app=s.add("APPLICATION_CONTEXT('configuration controlled 3d designs of mechanical parts and assemblies')")
        s.add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','config_control_design',1994,{app})")
        pc=s.add(f"PRODUCT_CONTEXT('',{app},'mechanical')")
        product=s.add(f"PRODUCT('SAB','SAB exact geometry','',({pc}))")
        formation=s.add(f"PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE('','',{product},.NOT_KNOWN.)")
        dc=s.add(f"PRODUCT_DEFINITION_CONTEXT('part definition',{app},'design')")
        definition=s.add(f"PRODUCT_DEFINITION('design','',{formation},{dc})")
        shape=s.add(f"PRODUCT_DEFINITION_SHAPE('','',{definition})")
        s.add(f'SHAPE_DEFINITION_REPRESENTATION({shape},{rep})')
        return "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('Exact analytic SAB conversion'),'2;1');\nFILE_NAME('','',(''),(''),'FoamMesher independent SAB reader','','');\nFILE_SCHEMA(('CONFIG_CONTROL_DESIGN'));\nENDSEC;\nDATA;\n"+'\n'.join(s.lines)+'\nENDSEC;\nEND-ISO-10303-21;\n'

    def check_topology(self,faces):
        v=self.val;uses={};coedges=set();loops=set();vertices=set()
        for face in faces:
            f=self.fields(face,'face')
            for loop in self.chain(v(f,1,12),'loop',0):
                if loop in loops: raise SabError('Multiply owned loop')
                loops.add(loop);lp=self.fields(loop,'loop')
                chain=self.chain(v(lp,1,12),'coedge',0,True)
                endpoints=[]
                for i,coedge in enumerate(chain):
                    if coedge in coedges: raise SabError('Multiply owned coedge')
                    coedges.add(coedge);c=self.fields(coedge,'coedge')
                    if v(c,1,12)!=chain[i-1]: raise SabError('Broken previous-coedge link')
                    partner=v(c,2,12);pc=self.fields(partner,'coedge');edge=v(c,3,12)
                    if v(pc,2,12)!=coedge or v(pc,3,12)!=edge or v(pc,4,(10,11))==v(c,4,(10,11)):
                        raise SabError('Non-manifold or inconsistent edge partner')
                    uses[edge]=uses.get(edge,0)+1;e=self.fields(edge,'edge')
                    ends=(v(e,0,12),v(e,2,12));vertices.update(ends)
                    endpoints.append(ends[::-1] if v(c,4,(10,11)) else ends)
                if any(a[1]!=b[0] for a,b in zip(endpoints,endpoints[1:]+endpoints[:1])):
                    raise SabError('Disconnected loop vertices')
        for kind,used in [('edge',set(uses)),('coedge',coedges),('loop',loops),('vertex',vertices)]:
            if used!={r.index for r in self.doc.records if r.name==kind}:
                raise SabError(f'Unowned {kind} records')
        if any(n!=2 for n in uses.values()): raise SabError('Shell is not two-manifold')


def sab_to_step(document: SabDocument) -> str:
    return ExactWriter(document).write()
