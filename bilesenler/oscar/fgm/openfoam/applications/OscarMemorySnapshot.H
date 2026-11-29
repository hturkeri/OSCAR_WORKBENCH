// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef OSCAR_MEMORY_SNAPSHOT_H
#define OSCAR_MEMORY_SNAPSHOT_H
#ifdef _WIN32
#include <sstream>
#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <cstddef>
// Keep windows.h macros (DebugInfo, ico1, ...) out of OpenFOAM headers.
namespace OscarWin
{
using HANDLE=void*;
using DWORD=unsigned long;
extern "C" {
__declspec(dllimport) HANDLE __stdcall CreateFileMappingA(HANDLE,void*,DWORD,DWORD,DWORD,const char*);
__declspec(dllimport) void* __stdcall MapViewOfFile(HANDLE,DWORD,DWORD,DWORD,std::size_t);
__declspec(dllimport) int __stdcall UnmapViewOfFile(const void*);
__declspec(dllimport) int __stdcall CloseHandle(HANDLE);
__declspec(dllimport) DWORD __stdcall GetLastError();
__declspec(dllimport) DWORD __stdcall GetCurrentProcessId();
__declspec(dllimport) void __stdcall Sleep(DWORD);
}
}

namespace Foam
{
namespace OscarMemory
{
using namespace OscarWin;
// VTK legacy binary uses network byte order, independent of label/scalar size.
template<class T> inline void be(std::ostream& out, T value)
{
    unsigned char bytes[sizeof(T)];
    std::memcpy(bytes, &value, sizeof(T));
    for (int i = sizeof(T)-1; i >= 0; --i) out.put(bytes[i]);
}
inline void i32(std::ostream& out, label value) { be(out, std::int32_t(value)); }
inline void real(std::ostream& out, scalar value) { be(out, double(value)); }
inline void header(std::ostream& out, const char* type)
{ out << "# vtk DataFile Version 3.0\nOSCAR live snapshot\nBINARY\nDATASET " << type << '\n'; }
template<class Points> inline void points(std::ostream& out, const Points& pts)
{
    out << "POINTS " << pts.size() << " double\n";
    for (const auto& p : pts) for (int c=0; c<3; ++c) real(out, p[c]);
    out << '\n';
}
template<class Type> inline void fields(std::ostream& out, const fvMesh& mesh, label patch)
{
    const wordList names = mesh.sortedNames<GeometricField<Type, fvPatchField, volMesh>>();
    for (const auto& name : names)
    {
        const auto& field = mesh.lookupObject<GeometricField<Type, fvPatchField, volMesh>>(name);
        const label size = patch < 0 ? mesh.nCells() : mesh.boundary()[patch].size();
        out << "FIELD FieldData 1\n" << name << ' ' << pTraits<Type>::nComponents << ' ' << size << " double\n";
        for (label i=0; i<size; ++i)
        {
            const Type& value = patch < 0 ? field[i] : field.boundaryField()[patch][i];
            for (direction c=0; c<pTraits<Type>::nComponents; ++c) real(out, component(value,c));
        }
        out << '\n';
    }
}
inline void allFields(std::ostream& out, const fvMesh& mesh, label patch)
{
    out << "CELL_DATA " << (patch < 0 ? mesh.nCells() : mesh.boundary()[patch].size()) << '\n';
    fields<scalar>(out,mesh,patch); fields<vector>(out,mesh,patch);
    fields<symmTensor>(out,mesh,patch); fields<tensor>(out,mesh,patch);
}
inline std::string volume(const fvMesh& mesh)
{
    std::ostringstream out(std::ios::binary);
    header(out,"UNSTRUCTURED_GRID"); points(out,mesh.points());
    std::uint64_t count=0;
    for (const auto& cell : mesh.cells())
    {
        count += 2; // record length and number of faces
        for (label f : cell) count += 1 + mesh.faces()[f].size();
    }
    if (count > 2147483647ULL) throw std::runtime_error("Live VTK connectivity exceeds 32-bit limit");
    out << "CELLS " << mesh.nCells() << ' ' << count << '\n';
    forAll(mesh.cells(), c)
    {
        const auto& cell=mesh.cells()[c]; label n=1;
        for (label f : cell) n += 1+mesh.faces()[f].size();
        i32(out,n); i32(out,cell.size());
        for (label f : cell)
        {
            const auto& face=mesh.faces()[f]; i32(out,face.size());
            forAll(face,j) i32(out, face[mesh.faceOwner()[f]==c ? j : face.size()-1-j]);
        }
    }
    out << "\nCELL_TYPES " << mesh.nCells() << '\n';
    for (label c=0; c<mesh.nCells(); ++c) i32(out,42); // VTK_POLYHEDRON
    out << '\n'; allFields(out,mesh,-1); return out.str();
}
inline std::string boundary(const fvMesh& mesh, label patch)
{
    const auto& pp=mesh.boundaryMesh()[patch];
    std::ostringstream out(std::ios::binary); header(out,"POLYDATA"); points(out,pp.localPoints());
    label count=pp.size(); for (const auto& f : pp.localFaces()) count+=f.size();
    out << "POLYGONS " << pp.size() << ' ' << count << '\n';
    for (const auto& f : pp.localFaces()) { i32(out,f.size()); for (label p : f) i32(out,p); }
    out << '\n'; allFields(out,mesh,patch); return out.str();
}
template<class Cloud> inline std::string cloud(const Cloud& parcels)
{
    std::ostringstream out(std::ios::binary); header(out,"POLYDATA");
    const label n=parcels.size(); out << "POINTS " << n << " double\n";
    for (const auto& p : parcels) for (int c=0;c<3;++c) real(out,p.position()[c]);
    out << "\nVERTICES " << n << ' ' << 2*n << '\n';
    for (label i=0;i<n;++i) { i32(out,1); i32(out,i); }
    out << "\nPOINT_DATA " << n << "\nFIELD FieldData 8\n";
    const char* names[]={"d","T","rho","nParticle","age","origId","origProcId"};
    for (int f=0;f<7;++f)
    {
        out << names[f] << " 1 " << n << " double\n";
        for (const auto& p : parcels)
        {
            scalar value=0;
            switch(f) { case 0:value=p.d();break;case 1:value=p.T();break;
                case 2:value=p.rho();break;case 3:value=p.nParticle();break;
                case 4:value=p.age();break;case 5:value=p.origId();break;case 6:value=p.origProc();break; }
            real(out,value);
        }
        out << '\n';
    }
    out << "U 3 " << n << " double\n";
    for (const auto& p : parcels) for (int c=0;c<3;++c) real(out,p.U()[c]);
    out << '\n'; return out.str();
}
inline void record(std::ostream& out, const std::string& name, const std::string& data)
{
    const std::uint64_t a=name.size(), b=data.size();
    out.write(reinterpret_cast<const char*>(&a),8); out.write(reinterpret_cast<const char*>(&b),8);
    out.write(name.data(),a); out.write(data.data(),b);
}
class Snapshot
{
    HANDLE mapping_=NULL;
    void* view_=nullptr;
public:
    Snapshot() = default;
    Snapshot(const Snapshot&)=delete;
    ~Snapshot() { if(view_) UnmapViewOfFile(view_); if(mapping_) CloseHandle(mapping_); }
    template<class Cloud> void publish(const word& token, const fvMesh& mesh, const Cloud& parcels)
    {
        std::ostringstream out(std::ios::binary);
        record(out,"internal",volume(mesh));
        forAll(mesh.boundaryMesh(), p)
            if (mesh.boundary()[p].size() &&
                (!mesh.boundaryMesh()[p].coupled() || mesh.boundaryMesh()[p].type().find("processor") != 0))
                record(out,"patch/"+mesh.boundaryMesh()[p].name(),boundary(mesh,p));
        if (parcels.size()) record(out,"cloud/"+parcels.name(),cloud(parcels));
        const std::string bytes=out.str(); const std::uint64_t size=16+bytes.size();
        const std::string name="Local\\OSCAR-"+token+"-"+std::to_string(Pstream::myProcNo());
        mapping_=CreateFileMappingA(reinterpret_cast<HANDLE>(-1),NULL,4,DWORD(size>>32),DWORD(size),name.c_str());
        if (!mapping_ || GetLastError()==183) throw std::runtime_error("Cannot create unique live snapshot mapping");
        view_=MapViewOfFile(mapping_,0xf001f,0,0,size);
        if (!view_) throw std::runtime_error("Cannot map live snapshot");
        std::memcpy(view_,&size,8);
        *reinterpret_cast<volatile long*>(static_cast<char*>(view_)+8)=0;
        const std::uint32_t pid=GetCurrentProcessId();
        std::memcpy(static_cast<char*>(view_)+12,&pid,4);
        std::memcpy(static_cast<char*>(view_)+16,bytes.data(),bytes.size());
        __sync_synchronize();
    }
    long command() const { return __atomic_load_n(reinterpret_cast<long*>(static_cast<char*>(view_)+8),__ATOMIC_ACQUIRE); }
};
}
template<class Cloud> inline bool oscarMemoryPause(Time& runTime, const word& token, const fvMesh& mesh, const Cloud& parcels)
{
    const fileName request=runTime.globalPath()/token;
    bool requested=Pstream::master() && isFile(request,false); reduce(requested,orOp<bool>());
    if (!requested) return false;
    OscarMemory::Snapshot snapshot;
    bool ok=true;
    try { snapshot.publish(token,mesh,parcels); }
    catch (const std::exception& e) { Pout << "Live snapshot failed: " << e.what() << endl; ok=false; }
    reduce(ok,andOp<bool>());
    if (!ok)
    {
        if(Pstream::master()) rm(request);
        Info << "OSCAR_MEMORY_ERROR " << token << endl;
        return false;
    }
    Info << "OSCAR_MEMORY_PAUSED " << token << ' ' << runTime.timeName() << ' ' << Pstream::nProcs() << endl;
    label command=0;
    while (!command)
    {
        if(Pstream::master())
        {
            command=snapshot.command();
            if(isFile(fileName(request+"-stop"),false)) command=2;
        }
        reduce(command,maxOp<label>());
        if (!command) OscarWin::Sleep(10);
    }
    if(Pstream::master()) rm(request);
    if(command==2)
    {
        runTime.writeNow(); fileHandler().flush(); runTime.setEndTime(runTime.value());
    }
    else Info << "OSCAR_RESUMED " << token << endl;
    return true;
}
}
#endif
#endif
