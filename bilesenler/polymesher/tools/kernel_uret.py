#!/usr/bin/env python3
"""pm_kernel.hpp ve pm_kernel_gmsh.hpp ureticisi (MiMesh Faz 0).

Kullanim: python3 tools/kernel_uret.py <gmsh-sdk>/include/gmsh.h <polymesher_kok>
M tablosu polyMesher'in kullandigi her Gmsh islevini bir arayuze (Session, Geom, MeshStore, Mesher) ve yontem adina esler;
imzalar gmsh.h'den okunur. Yeni bir Gmsh islevi gerekirse once buraya eklenir, sonra uretilir.
"""
import re,sys
def read_sigs(path, want):
    src=open(path).read(); ns=[]; out={}; buf=None; name=None
    for ln in src.split('\n'):
        m=re.match(r'\s*namespace (\w+) \{',ln)
        if m:
            ind=len(ln)-len(ln.lstrip()); ns=ns[:ind//2]; ns.append(m.group(1)); continue
        if re.match(r'\s*\} // namespace',ln): ns.pop(); continue
        if buf is None:
            m=re.match(r'\s*GMSH_API (.*?)\b(\w+)\(',ln)
            if not m: continue
            name=m.group(2); buf=ln.strip()
        else: buf+=' '+ln.strip()
        if ';' in ln:
            full='::'.join(ns+[name])
            if full in want: out[full]=re.sub(r'\s+',' ',buf)
            buf=None
    return out
# (qualified, iface, method)
M=[
('gmsh::initialize','Session','initialize'),('gmsh::finalize','Session','finalize'),('gmsh::clear','Session','clearAll'),
('gmsh::merge','Session','merge'),('gmsh::write','Session','write'),
('gmsh::logger::start','Session','logStart'),('gmsh::logger::stop','Session','logStop'),('gmsh::logger::get','Session','logGet'),
('gmsh::option::setNumber','Session','setOptionNumber'),('gmsh::option::getNumber','Session','getOptionNumber'),('gmsh::option::getString','Session','getOptionString'),
('gmsh::model::add','Session','addModel'),('gmsh::model::remove','Session','removeModel'),('gmsh::model::setCurrent','Session','setCurrentModel'),('gmsh::model::getCurrent','Session','getCurrentModel'),
('gmsh::model::occ::importShapes','Geom','importShapes'),('gmsh::model::occ::synchronize','Geom','synchronize'),('gmsh::model::occ::getMass','Geom','getMass'),
('gmsh::model::occ::getCenterOfMass','Geom','getCenterOfMass'),('gmsh::model::occ::addPoint','Geom','addPoint'),('gmsh::model::occ::fragment','Geom','fragment'),
('gmsh::model::occ::remove','Geom','removeShapes'),('gmsh::model::getEntities','Geom','getEntities'),('gmsh::model::getBoundary','Geom','getBoundary'),
('gmsh::model::getAdjacencies','Geom','getAdjacencies'),('gmsh::model::getBoundingBox','Geom','getBoundingBox'),('gmsh::model::getType','Geom','getType'),
('gmsh::model::getEntityName','Geom','getEntityName'),('gmsh::model::getClosestPoint','Geom','getClosestPoint'),('gmsh::model::getParametrization','Geom','getParametrization'),
('gmsh::model::getParametrizationBounds','Geom','getParametrizationBounds'),('gmsh::model::getValue','Geom','getValue'),('gmsh::model::getCurvature','Geom','getCurvature'),
('gmsh::model::getPrincipalCurvatures','Geom','getPrincipalCurvatures'),('gmsh::model::getDerivative','Geom','getDerivative'),
('gmsh::model::getNormal','Geom','getNormal'),('gmsh::model::reparametrizeOnSurface','Geom','reparametrizeOnSurface'),('gmsh::model::removeEntities','Geom','removeEntities'),('gmsh::model::setVisibility','Geom','setVisibility'),
('gmsh::model::addDiscreteEntity','MeshStore','addDiscreteEntity'),('gmsh::model::mesh::addNodes','MeshStore','addNodes'),('gmsh::model::mesh::addElementsByType','MeshStore','addElementsByType'),
('gmsh::model::mesh::preallocateElementsByType','MeshStore','preallocateElementsByType'),('gmsh::model::mesh::getNodes','MeshStore','getNodes'),
('gmsh::model::mesh::getElements','MeshStore','getElements'),('gmsh::model::mesh::getElementsByType','MeshStore','getElementsByType'),
('gmsh::model::mesh::getMaxNodeTag','MeshStore','getMaxNodeTag'),('gmsh::model::mesh::getMaxElementTag','MeshStore','getMaxElementTag'),
('gmsh::model::mesh::setNode','MeshStore','setNode'),('gmsh::model::mesh::rebuildNodeCache','MeshStore','rebuildNodeCache'),
('gmsh::model::mesh::rebuildElementCache','MeshStore','rebuildElementCache'),('gmsh::model::mesh::clear','MeshStore','clearMesh'),
('gmsh::model::mesh::getPeriodic','MeshStore','getPeriodic'),('gmsh::model::mesh::getPeriodicNodes','MeshStore','getPeriodicNodes'),
('gmsh::model::mesh::generate','Mesher','generate'),('gmsh::model::mesh::setSizeCallback','Mesher','setSizeCallback'),('gmsh::model::mesh::removeSizeCallback','Mesher','removeSizeCallback'),
('gmsh::model::mesh::embed','Mesher','embed'),('gmsh::model::mesh::removeEmbedded','Mesher','removeEmbedded'),('gmsh::model::mesh::setPeriodic','Mesher','setPeriodic'),
('gmsh::model::mesh::field::add','Mesher','fieldAdd'),('gmsh::model::mesh::field::setNumber','Mesher','fieldSetNumber'),
('gmsh::model::mesh::field::setNumbers','Mesher','fieldSetNumbers'),('gmsh::model::mesh::field::setAsBackgroundMesh','Mesher','fieldSetAsBackgroundMesh'),
]
sigs=read_sigs(sys.argv[1], set(q for q,_,_ in M))
missing=set(q for q,_,_ in M)-set(sigs)
assert not missing, missing
OUT=sys.argv[2]
DOC={'Session':'oturum, secenekler, gunluk, model yonetimi','Geom':'CAD ice aktarma, topoloji ve geometri sorgulari','MeshStore':'dugum / eleman deposu (asamalar arasi veri)','Mesher':'boyut alani, kisitlar ve ag uretimi (1B/2B yuzey, 3B tet)'}
def parse(d):
    m=re.match(r'GMSH_API (.*?)\b(\w+)\((.*)\);$',d); ret,name,params=m.group(1).strip(),m.group(2),m.group(3)
    ps=[];depth=0;cur=''
    for ch in params:
        if ch in '<(':depth+=1
        if ch in '>)':depth-=1
        if ch==',' and depth==0: ps.append(cur.strip()); cur=''
        else: cur+=ch
    if cur.strip(): ps.append(cur.strip())
    out=[]
    for p in ps:
        decl,_,dflt=p.partition('=')
        decl=decl.strip(); argn=re.findall(r'(\w+)\s*$',decl)[0]
        out.append((decl,dflt.strip(),argn))
    return ret,out
fix=lambda s:s.replace('gmsh::vectorpair','vectorpair')
iface=["// pm_kernel.hpp - polyMesher ag cekirdegi arayuzleri (MiMesh Faz 0)",
"// polyMesher'in Gmsh'e yaptigi her cagri bu dort arayuzden gecer. Iki uygulama vardir: GmshKernel (pm_kernel_gmsh.hpp,",
"// Gmsh 4.15'e birebir iletir, bugunku davranis bayt bayt ayni) ve MiMesh (ozgun cekirdek, fazlar halinde gelir).",
"// Secim cfg'deki 'mesher gmsh|mimesh' anahtariyla yapilir (varsayilan gmsh). Bu dosya Gmsh basligini icermez.",
"// Imzalar gmsh.h 4.15.2'deki karsiliklariyla ayni (varsayilan degerler dahil), boylece cagri yerleri yalniz on ek degistirir.",
"// Bu dosya tools/kernel_uret.py ile uretildi (python3 tools/kernel_uret.py <gmsh.h> .); elle degistirmeyin.",
"#pragma once","#include <cstddef>","#include <functional>","#include <string>","#include <utility>","#include <vector>","",
"namespace pm { namespace kern {","","using vectorpair = std::vector<std::pair<int, int> >;",""]
impl=["// pm_kernel_gmsh.hpp - pm_kernel.hpp arayuzlerinin Gmsh uygulamasi: her yontem ayni adli Gmsh islevine birebir iletir.",
"// Bu dosya tools/kernel_uret.py ile uretildi (python3 tools/kernel_uret.py <gmsh.h> .); elle degistirmeyin.","#pragma once","#include <gmsh.h>","#include \"pm_kernel.hpp\"","",
"namespace pm { namespace kern {",""]
for I in ['Session','Geom','MeshStore','Mesher']:
    iface.append(f"// {I}: {DOC[I]}")
    iface.append(f"struct {I}\n{{\n    virtual ~{I}() = default;")
    impl.append(f"struct Gmsh{I} final : {I}\n{{")
    for q,i,meth in M:
        if i!=I: continue
        ret,ps=parse(sigs[q])
        a=', '.join(fix(d)+(' = '+fix(df) if df else '') for d,df,_ in ps)
        b=', '.join(fix(d) for d,_,_ in ps)
        call=', '.join(n for _,_,n in ps)
        iface.append(f"    virtual {ret} {meth}({a}) = 0; // {q}")
        impl.append(f"    {ret} {meth}({b}) override {{ {'return ' if ret!='void' else ''}{q}({call}); }}")
    iface.append("};\n"); impl.append("};\n")
iface+=["// Etkin cekirdek. Cagri yerleri: pm::kern::geom().importShapes(...) gibi.","Session& session();","Geom& geom();","MeshStore& store();","Mesher& mesher();","",
"// Etkin cekirdegin adi (\"gmsh\" | \"mimesh\") ve secimi. select() bilinmeyen ad icin false dondurur, secimi degistirmez.",
"const std::string& name();","// why: secim yapilamadiginda nedeni (kullaniciya gosterilir).","bool select(const std::string& kernelName, std::string& why);","","}} // namespace pm::kern",""]
impl+=["struct GmshKernel","{","    GmshSession s; GmshGeom g; GmshMeshStore m; GmshMesher h;","};","",
"inline GmshKernel& gmshKernel() { static GmshKernel k; return k; }","","}} // namespace pm::kern",""]
open(OUT+'/pm_kernel.hpp','w').write('\n'.join(iface))
open(OUT+'/pm_kernel_gmsh.hpp','w').write('\n'.join(impl))
