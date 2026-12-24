// mimesh/mm_cht.hpp - cok bolgeli (CHT) ag: bolge katilarini ortak yuzlu hale getirme (OCCT) ve alt surec calistirma.
//
// mimesh/mm_occ.cpp derleme biriminin sonunda eklenir; arayuz ve anlam pm_chtprep.hpp, belge docs/cht_cok_bolge.md.
//   * Okuma OccGeom ile: yuz / hacim numaralari --list ile aynidir.
//   * Ayni bolgenin birden cok katisi once kendi icinde birlestirilir (aralarindaki yuz kalkar), sonra butun bolgeler
//     genel birlestirmeden (BRepAlgoAPI_BuilderAlgo) gecer: degen yuzler tek ortak yuz olur, kismi ortusme bolunur.
//   * Her yuzun kokeni iki islemin gecmisinden (Modified) izlenir.
//   * Bolge .brep olarak yazilir: iki tarafin ortak yuzu ayni egri ve yuzey tanimini tasir (STEP cevrimi yok), yuz
//     numaralari yazan ve okuyan surecte aynidir (TopExp::MapShapes sirasi; yazdiktan sonra yeniden okunup denetlenir).
#pragma once
#include "../pm_chtprep.hpp"
#include "mm_geom.hpp"

#include <BRepAlgoAPI_Fuse.hxx>
#include <BRepClass_FaceClassifier.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepGProp_Face.hxx>
#include <BRepTools.hxx>
#include <IntCurvesFace_ShapeIntersector.hxx>
#include <gp_Lin.hxx>

#ifdef _WIN32
#include <windows.h>
#else
#include <climits>
#include <sys/wait.h>
#include <unistd.h>
#ifdef __linux__
#include <csignal>
#include <sys/prctl.h>
#endif
#endif

namespace pm { namespace mimesh {
namespace {

// sonuc yuzleri -> asil yuz numarasi: s'nin islem sonundaki parcalari
template <class Op>
void chtImages(Op& op, const TopoDS_Shape& s, TopTools_ListOfShape& out)
{
    const TopTools_ListOfShape& L = op.Modified(s);
    if (!L.IsEmpty())
        for (TopTools_ListIteratorOfListOfShape it(L); it.More(); it.Next()) out.Append(it.Value());
    else if (!op.IsDeleted(s)) out.Append(s);
}

double chtVolume(const TopoDS_Shape& s)
{
    GProp_GProps p;
    BRepGProp::VolumeProperties(s, p);
    return p.Mass();
}

// yuzden katinin icine dogru, karsi yuze olan uzaklik (yuz uzerindeki orneklerin alt %10'luk degeri); karsi yuz yoksa 0
double chtThickness(const TopoDS_Face& f, IntCurvesFace_ShapeIntersector& sec, double diag)
{
    constexpr int n = 9;
    constexpr double cosFacing = 0.7; // karsi yuz: normaller arasindaki aci 180 dereceden en cok ~45 derece sapar
    double u0, u1, v0, v1;
    BRepTools::UVBounds(f, u0, u1, v0, v1);
    BRepGProp_Face gf(f);
    std::vector<double> d;
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j)
        {
            const double u = u0 + (u1 - u0) * (i + 0.5) / n, v = v0 + (v1 - v0) * (j + 0.5) / n;
            if (BRepClass_FaceClassifier(f, gp_Pnt2d(u, v), 1e-9).State() != TopAbs_IN) continue;
            gp_Pnt p;
            gp_Vec nrm;
            gf.Normal(u, v, p, nrm); // yuzun yonune gore: katidan disari
            if (nrm.Magnitude() < 1e-30) continue;
            const gp_Dir in(nrm.Reversed());
            sec.Perform(gp_Lin(p, in), 1e-6 * diag, 2 * diag);
            if (!sec.IsDone()) continue;
            int best = 0;
            for (int k = 1; k <= sec.NbPnt(); ++k)
                if (!best || sec.WParameter(k) < sec.WParameter(best)) best = k;
            if (!best) continue;
            gp_Pnt q;
            gp_Vec nq;
            BRepGProp_Face(sec.Face(best)).Normal(sec.UParameter(best), sec.VParameter(best), q, nq);
            if (nq.Magnitude() < 1e-30 || gp_Dir(nq).Dot(in) < cosFacing) continue;
            d.push_back(sec.WParameter(best));
        }
    if (d.empty()) return 0;
    std::sort(d.begin(), d.end());
    return d[d.size() / 10];
}

bool chtPrepareImpl(const std::string& cad, const std::vector<ChtPrepRegion>& regions, const std::vector<std::pair<int, std::string>>& boi,
                    double tol, ChtPrepResult& out, std::string& err)
{
    out = ChtPrepResult();
    const std::size_t nR = regions.size();
    OccGeom g;
    kern::vectorpair dt;
    g.importShapes(cad, dt, true, "");
    for (auto& [v, file] : boi)
        if (!BRepTools::Write(g.entityShape(3, v), file.c_str())) { err = "yazilamadi: " + file; return false; }

    // 1) bolge ici birlestirme; faceNow: birlestirme sonundaki yuz -> asil yuz numarasi
    std::vector<std::vector<TopoDS_Shape>> solids(nR);
    std::vector<std::vector<std::pair<TopoDS_Shape, int>>> faceNow(nR);
    for (std::size_t r = 0; r < nR; ++r)
    {
        std::vector<std::pair<TopoDS_Shape, int>> own;
        for (int v : regions[r].volumes)
        {
            kern::vectorpair bf;
            g.getBoundary({{3, v}}, bf, false, false, false);
            for (auto& [d, t] : bf) own.push_back({g.entityShape(2, std::abs(t)), std::abs(t)});
        }
        if (regions[r].volumes.size() == 1)
        {
            solids[r].push_back(g.entityShape(3, regions[r].volumes[0]));
            faceNow[r] = own;
            continue;
        }
        BRepAlgoAPI_Fuse fuse;
        TopTools_ListOfShape a, b;
        for (std::size_t k = 0; k < regions[r].volumes.size(); ++k) (k ? b : a).Append(g.entityShape(3, regions[r].volumes[k]));
        fuse.SetArguments(a), fuse.SetTools(b);
        if (tol > 0) fuse.SetFuzzyValue(tol);
        fuse.Build();
        if (!fuse.IsDone() || fuse.HasErrors()) { err = "bolge " + regions[r].name + ": katilari birlestirilemedi (OCCT)"; return false; }
        TopTools_IndexedMapOfShape m;
        TopExp::MapShapes(fuse.Shape(), TopAbs_SOLID, m);
        for (int i = 1; i <= m.Extent(); ++i) solids[r].push_back(m(i));
        for (auto& [s, t] : own)
        {
            TopTools_ListOfShape im;
            chtImages(fuse, s, im);
            for (TopTools_ListIteratorOfListOfShape it(im); it.More(); it.Next()) faceNow[r].push_back({it.Value(), t});
        }
    }

    // 2) bolgeler arasi genel birlestirme
    BRepAlgoAPI_BuilderAlgo gf;
    TopTools_ListOfShape args;
    for (auto& l : solids)
        for (auto& s : l) args.Append(s);
    gf.SetArguments(args);
    if (tol > 0) gf.SetFuzzyValue(tol);
    gf.Build();
    if (!gf.IsDone() || gf.HasErrors()) { err = "bolgelerin ortak yuzleri kurulamadi (OCCT genel birlestirme)"; return false; }
    TopTools_IndexedMapOfShape cells; // sonuc katilari
    std::vector<int> cellRegion(1, -1);
    std::vector<TopoDS_Compound> shape(nR);
    BRep_Builder bb;
    for (std::size_t r = 0; r < nR; ++r)
    {
        bb.MakeCompound(shape[r]);
        TopTools_IndexedMapOfShape mine;
        for (auto& s : solids[r])
        {
            TopTools_ListOfShape im;
            chtImages(gf, s, im);
            for (TopTools_ListIteratorOfListOfShape it(im); it.More(); it.Next()) mine.Add(it.Value());
        }
        double vol = 0;
        for (int i = 1; i <= mine.Extent(); ++i)
        {
            const double v = chtVolume(mine(i));
            if (const int k = cells.FindIndex(mine(i)))
            {
                std::ostringstream o;
                o << "bolge " << regions[std::size_t(cellRegion[std::size_t(k)])].name << " ile bolge " << regions[r].name << " ic ice geciyor (ortak hacim "
                  << std::abs(v) << "); katilar yalniz yuzeyden degmeli";
                err = o.str();
                return false;
            }
            cells.Add(mine(i));
            cellRegion.push_back(int(r));
            bb.Add(shape[r], mine(i));
            vol += v;
        }
        out.nSolids.push_back(mine.Extent());
        out.volume.push_back(vol);
        if (!mine.Extent()) { err = "bolge " + regions[r].name + ": birlestirmeden sonra kati kalmadi"; return false; }
    }

    // 3) yuzler: bolge dosyasindaki sira, koken, ortak yuz
    std::vector<TopTools_IndexedMapOfShape> fm(nR);
    std::vector<std::map<int, int>> org(nR);
    std::map<int, int> pieces; // asil yuz -> parca sayisi (bolge basina en cok)
    for (std::size_t r = 0; r < nR; ++r)
    {
        TopExp::MapShapes(shape[r], TopAbs_FACE, fm[r]);
        std::map<int, std::set<int>> n;
        for (auto& [s, t] : faceNow[r])
        {
            TopTools_ListOfShape im;
            chtImages(gf, s, im);
            for (TopTools_ListIteratorOfListOfShape it(im); it.More(); it.Next())
                if (const int i = fm[r].FindIndex(it.Value())) org[r][i] = t, n[t].insert(i);
        }
        for (auto& [t, s] : n)
            if (s.size() > 1) out.split.push_back(t);
    }
    std::sort(out.split.begin(), out.split.end());
    out.split.erase(std::unique(out.split.begin(), out.split.end()), out.split.end());
    Bnd_Box box;
    for (auto& s : shape) BRepBndLib::Add(s, box);
    const double diag = std::sqrt(box.SquareExtent());
    out.faces.resize(nR);
    for (std::size_t r = 0; r < nR; ++r)
    {
        IntCurvesFace_ShapeIntersector sec;
        TopTools_IndexedMapOfShape em;
        TopExp::MapShapes(shape[r], TopAbs_EDGE, em);
        if (regions[r].thickness) sec.Load(shape[r], 1e-7 * diag);
        for (int i = 1; i <= fm[r].Extent(); ++i)
        {
            ChtFace f;
            const auto it = org[r].find(i);
            if (it == org[r].end()) { err = "bolge " + regions[r].name + ": kokeni bulunamayan yuz (OCCT gecmisi eksik)"; return false; }
            f.origin = it->second;
            for (std::size_t q = 0; q < nR; ++q)
                if (q != r)
                    if (const int j = fm[q].FindIndex(fm[r](i)))
                    {
                        if (f.other >= 0) { err = "bir yuz ucten cok bolgeye ait"; return false; }
                        f.other = int(q), f.otherFace = j - 1;
                    }
            for (TopExp_Explorer x(fm[r](i), TopAbs_EDGE); x.More(); x.Next()) f.edges.push_back(em.FindIndex(x.Current()));
            GProp_GProps p;
            BRepGProp::SurfaceProperties(fm[r](i), p);
            f.area = p.Mass();
            const gp_Pnt c = p.CentreOfMass();
            f.centre = {c.X(), c.Y(), c.Z()};
            if (regions[r].thickness)
            {
                // yon katidaki kullanima gore: bilesikteki yuz sirasi yonu korumaz, gezginden alinir
                for (TopExp_Explorer x(shape[r], TopAbs_FACE); x.More(); x.Next())
                    if (x.Current().IsSame(fm[r](i))) { f.thickness = chtThickness(TopoDS::Face(x.Current()), sec, diag); break; }
            }
            out.faces[r].push_back(f);
        }
        bool touches = false;
        for (auto& f : out.faces[r]) touches = touches || f.other >= 0;
        if (!touches && nR > 1)
        {
            double best = 1e300;
            std::string who;
            for (std::size_t q = 0; q < nR; ++q)
                if (q != r)
                    if (BRepExtrema_DistShapeShape d(shape[r], shape[q]); d.IsDone() && d.Value() < best) best = d.Value(), who = regions[q].name;
            std::ostringstream o;
            o << "bolge " << regions[r].name << " baska hicbir bolgeyle ortak yuz paylasmiyor (en yakin: " << who << ", uzaklik " << best
              << " CAD birimi). Kucuk bir CAD boslugu ise 'regionTolerance' bu uzakligin biraz ustunde verilebilir";
            err = o.str();
            return false;
        }
    }

    // 4) yaz, yeniden oku, sirayi denetle
    for (std::size_t r = 0; r < nR; ++r)
    {
        if (!BRepTools::Write(shape[r], regions[r].file.c_str())) { err = "yazilamadi: " + regions[r].file; return false; }
        OccGeom h;
        kern::vectorpair o2, hf;
        h.importShapes(regions[r].file, o2, true, "");
        h.getEntities(hf, 2);
        bool ok = hf.size() == out.faces[r].size();
        for (std::size_t i = 0; ok && i < hf.size(); ++i)
        {
            const ChtFace& f = out.faces[r][i];
            double a, x, y, z;
            h.getMass(2, int(i) + 1, a);
            h.getCenterOfMass(2, int(i) + 1, x, y, z);
            ok = std::abs(a - f.area) <= 1e-6 * (f.area + 1e-12 * diag * diag) &&
                 std::max({std::abs(x - f.centre[0]), std::abs(y - f.centre[1]), std::abs(z - f.centre[2])}) <= 1e-6 * diag;
        }
        if (!ok) { err = "bolge " + regions[r].name + ": yazilan CAD yeniden okununca yuz sirasi degisti"; return false; }
    }
    return true;
}
} // namespace

bool chtPrepare(const std::string& cad, const std::vector<ChtPrepRegion>& regions, const std::vector<std::pair<int, std::string>>& boi,
                double tol, ChtPrepResult& out, std::string& err)
{
    try
    {
        return chtPrepareImpl(cad, regions, boi, tol, out, err);
    }
    catch (const Standard_Failure& e)
    {
        err = std::string("OCCT: ") + e.GetMessageString();
    }
    catch (const std::exception& e)
    {
        err = e.what();
    }
    return false;
}

#ifdef _WIN32
int chtRunSelf(const std::vector<std::string>& args, const std::string& cwd)
{
    char exe[32768];
    const DWORD n = GetModuleFileNameA(nullptr, exe, DWORD(sizeof exe));
    if (!n || n >= sizeof exe) return -1;
    std::string cmd = "\"" + std::string(exe, n) + "\"";
    for (auto& a : args) cmd += " \"" + a + "\"";
    // is nesnesi: bu surec sonlanirsa (iptal) son tutamak kapanir ve alt surec de sonlandirilir
    static HANDLE job = [] {
        HANDLE j = CreateJobObjectA(nullptr, nullptr);
        if (j)
        {
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION li = {};
            li.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(j, JobObjectExtendedLimitInformation, &li, sizeof li);
        }
        return j;
    }();
    STARTUPINFOA si = {};
    si.cb = sizeof si;
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = GetStdHandle(STD_INPUT_HANDLE), si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE), si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    for (HANDLE h : {si.hStdOutput, si.hStdError})
        if (h && h != INVALID_HANDLE_VALUE) SetHandleInformation(h, HANDLE_FLAG_INHERIT, HANDLE_FLAG_INHERIT);
    PROCESS_INFORMATION pi = {};
    const DWORD fl = CREATE_SUSPENDED | (GetConsoleWindow() ? 0 : CREATE_NO_WINDOW);
    if (!CreateProcessA(exe, cmd.data(), nullptr, nullptr, TRUE, fl, nullptr, cwd.c_str(), &si, &pi)) return -1;
    if (job) AssignProcessToJobObject(job, pi.hProcess);
    ResumeThread(pi.hThread);
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD rc = 1;
    GetExitCodeProcess(pi.hProcess, &rc);
    CloseHandle(pi.hThread), CloseHandle(pi.hProcess);
    return int(rc);
}
#else
int chtRunSelf(const std::vector<std::string>& args, const std::string& cwd)
{
    std::vector<char> self(PATH_MAX + 1, 0);
    if (readlink("/proc/self/exe", self.data(), PATH_MAX) <= 0) return -1;
    std::vector<char*> av{self.data()};
    for (auto& a : args) av.push_back(const_cast<char*>(a.c_str()));
    av.push_back(nullptr);
    const pid_t parent = getpid(), pid = fork();
    if (pid < 0) return -1;
    if (pid == 0) // yalniz async-signal-safe cagrilar
    {
#ifdef __linux__
        prctl(PR_SET_PDEATHSIG, SIGKILL);
#endif
        if (getppid() != parent || chdir(cwd.c_str()) != 0) _exit(127);
        execv(self.data(), av.data());
        _exit(127);
    }
    int st = 0;
    while (waitpid(pid, &st, 0) < 0)
        if (errno != EINTR) return -1;
    return WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st);
}
#endif

}} // namespace pm::mimesh
