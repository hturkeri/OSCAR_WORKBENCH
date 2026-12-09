#!/usr/bin/env python3
"""mimesh/mm_profile.hpp ureticisi: pm_kernel.hpp'deki her arayuz yontemi icin sure / cagri / oge sayaci.

Kullanim: python3 mimesh/tools/profil_uret.py   (polymesher kokunden)
Profil katmani env MIMESH_PROFIL=<dosya> ile etkin cekirdegin (gmsh ya da mimesh) onune takilir; program sonunda
her yontemin cagri sayisi, toplam suresi ve islenen oge sayisi (koordinat / parametre / dugum / eleman) yazilir.
"""
import re
src=open('pm_kernel.hpp').read()
out=['// mimesh/mm_profile.hpp - pm::kern arayuzleri icin profil katmani (env MIMESH_PROFIL=<dosya>)',
'// mimesh/tools/profil_uret.py ile pm_kernel.hpp\'den uretildi; elle degistirmeyin.',
'#pragma once','#include <atomic>','#include <chrono>','#include <cstdio>','#include <cstdlib>','#include <map>','#include <mutex>','#include "../pm_kernel.hpp"','',
'namespace pm { namespace mimesh {','using kern::vectorpair;','',
'struct ProfEntry { std::atomic<unsigned long long> calls{0}, ns{0}, items{0}; };',
'struct ProfTable',
'{',
'    std::map<std::string, ProfEntry> e;',
'    std::mutex mu;',
'    ProfEntry& at(const char* k) { std::lock_guard<std::mutex> l(mu); return e[k]; }',
'    void dump(const char* kernel, const char* file)',
'    {',
'        FILE* f = std::fopen(file, "w");',
'        if (!f) return;',
'        std::fprintf(f, "# cekirdek %s\\n# islem cagri toplam_s oge\\n", kernel);',
'        for (auto& [k, v] : e) if (v.calls) std::fprintf(f, "%s %llu %.6f %llu\\n", k.c_str(), v.calls.load(), double(v.ns.load()) * 1e-9, v.items.load());',
'        std::fclose(f);',
'    }',
'};',
'inline ProfTable& profTable() { static ProfTable t; return t; }',
'struct ProfScope',
'{',
'    ProfEntry& e;',
'    std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now();',
'    unsigned long long items = 0;',
'    explicit ProfScope(ProfEntry& x) : e(x) {}',
'    ~ProfScope() { e.calls++; e.items += items; e.ns += (unsigned long long)std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - t0).count(); }',
'};','']
# items: size of the first of these output/input vectors present (in this order)
ITEM=['closestCoord','coord','parametricCoord','normals','curvatures','derivatives','surfaceParametricCoord','nodeTags','elementTags','outDimTags','dimTags']
for m in re.finditer(r'struct (\w+)\n\{\n    virtual ~\w+\(\) = default;\n(.*?)\n\};',src,re.S):
    name,body=m.group(1),m.group(2)
    out.append(f'struct Prof{name} : kern::{name}')
    out.append('{')
    out.append(f'    kern::{name}& in;')
    out.append(f'    explicit Prof{name}(kern::{name}& x) : in(x) {{}}')
    for ln in body.split('\n'):
        mm=re.match(r'\s*virtual (.*?) (\w+)\((.*)\) = 0; // (.*)',ln)
        if not mm: continue
        ret,meth,args,gm=mm.groups()
        params=[]; names=[]
        depth=0; cur=''
        for ch in args:
            if ch in '<(': depth+=1
            if ch in '>)': depth-=1
            if ch==',' and depth==0: params.append(cur); cur=''
            else: cur+=ch
        if cur.strip(): params.append(cur)
        clean=[]
        for p in params:
            p=p.split('=')[0].strip(); clean.append(p); names.append(re.findall(r'(\w+)$',p)[0])
        sig=', '.join(clean)
        call=', '.join(names)
        key=f'{name}.{meth}'
        if meth=='generate': keyexpr=f'(std::string("{key}") + std::to_string(dim)).c_str()'
        elif 'dim' in names and name=='Geom' and meth in ('getClosestPoint','getValue','getParametrization','getCurvature','getDerivative','reparametrizeOnSurface','getBoundingBox','getType','getMass','getBoundary'):
            keyexpr=f'(std::string("{key}") + "@" + std::to_string(dim)).c_str()'
        elif meth=='getBoundary': keyexpr=f'"{key}"'
        else: keyexpr=f'"{key}"'
        it=next((n for n in ITEM if n in names),None)
        out.append(f'    {ret} {meth}({sig}) override')
        out.append('    {')
        out.append(f'        ProfScope s(profTable().at({keyexpr}));')
        if ret=='void':
            out.append(f'        in.{meth}({call});')
            if it: out.append(f'        s.items = {it}.size();')
        else:
            out.append(f'        auto r = in.{meth}({call});')
            if it: out.append(f'        s.items = {it}.size();')
            out.append('        return r;')
        out.append('    }')
    out.append('};'); out.append('')
out.append('inline const char* profileRequested() { return std::getenv("MIMESH_PROFIL"); }')
out.append('')
out.append('}} // namespace pm::mimesh')
open('mimesh/mm_profile.hpp','w').write('\n'.join(out)+'\n')
print('yazildi: mimesh/mm_profile.hpp')
