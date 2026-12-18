// mimesh/mm_yerel.hpp - yerel yeniden ag (tasarim bolgesi): STEP'i duzlemlerle bolme ve bolge STEP'lerini yazma (OCCT)
//
// polyMesher --split (pm_yerel.hpp) buraya gelir; mimesh/mm_occ.cpp derleme biriminin sonunda eklenir. Gmsh kullanilmaz.
//   * Okuma OccGeom ile yapilir: yuz numaralari --list / cfg 'patch ... faces' numaralariyla aynidir.
//   * Kesim: BRepAlgoAPI_Splitter (katilar = nesne, duzlem yuzleri = arac). Her sonuc yuzunun kokeni bolme gecmisinden
//     (Modified) alinir: asil yuz numarasi ya da kesim duzleminin sirasi; gecmis bos kalirsa duzlem uzerinde olma denetimi.
//   * Bolge = butun duzlemlere gore ayni tarafta kalan katilar; sira isaret vektorunun sozluk sirasi ('-' < '+').
//   * Yazma: STEPControl_Writer; asil yuzun ADVANCED_FACE adi parcalarina, kesim yuzlerine 'arayuz_<k>' adi yazilir.
//   * <onek>.json: bolge basina yuz listesi {origin, plane, name, area, centre, bbox}. Bolge STEP'i yeniden okundugunda
//     yuz numaralari degisebilir; pmyerel (Python) --faces-json ciktisini bu listeyle geometrik imzadan esler.
#pragma once
#include "../pm_yerel.hpp"
#include "mm_geom.hpp"

#include <BRepAlgoAPI_Splitter.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <Message.hxx>
#include <Message_Messenger.hxx>
#include <Message_PrinterOStream.hxx>
#include <STEPCAFControl_Controller.hxx>
#include <STEPConstruct.hxx>
#include <STEPControl_Writer.hxx>
#include <StepRepr_RepresentationItem.hxx>
#include <TCollection_HAsciiString.hxx>
#include <Transfer_FinderProcess.hxx>
#include <XSControl_TransferWriter.hxx>
#include <XSControl_WorkSession.hxx>
#include <gp_Pln.hxx>

#include <array>
#include <fstream>

namespace pm { namespace mimesh {

// ADVANCED_FACE adlarinin XCAF alt sekil etiketlerine aktarilmasi OCCT'de varsayilan olarak kapalidir; yalniz bu
// kiplerin surecinde acilir (ag ureten yol degismez). OCCT'nin aktarim istatistikleri stdout'a yazilmasin.
static void yerelPrepare()
{
    STEPCAFControl_Controller::Init();
    Interface_Static::SetIVal("read.stepcaf.subshapes.name", 1);
    Message::DefaultMessenger()->RemovePrinters(STANDARD_TYPE(Message_PrinterOStream));
}

std::map<int, std::string> yerelFaceNames(const std::string& stepIn)
{
    yerelPrepare();
    OccGeom g;
    kern::vectorpair out;
    g.importShapes(stepIn, out, true, "");
    g.resolveFaceNames();
    return g.stepFaceNames();
}

int yerelSplit(const std::string& stepIn, const std::string& prefix, const std::vector<std::array<double, 6>>& planes, std::string& err)
{
    try
    {
        yerelPrepare();
        OccGeom g;
        kern::vectorpair out, vols, faces;
        g.importShapes(stepIn, out, true, "");
        g.resolveFaceNames();
        g.getEntities(vols, 3);
        g.getEntities(faces, 2);
        if (vols.empty()) { err = "geometride kati yok"; return 1; }
        const std::map<int, std::string>& names = g.stepFaceNames();
        Bnd_Box box;
        TopTools_ListOfShape args, tools;
        for (auto& [d, t] : vols)
        {
            BRepBndLib::Add(g.entityShape(3, t), box);
            args.Append(g.entityShape(3, t));
        }
        double x0, y0, z0, x1, y1, z1;
        box.Get(x0, y0, z0, x1, y1, z1);
        const gp_Pnt mid(0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1));
        const double diag = gp_Pnt(x0, y0, z0).Distance(gp_Pnt(x1, y1, z1));
        const double tol = 1e-7 * std::max(diag, 1e-30);
        std::vector<gp_Pln> pln;
        std::vector<TopoDS_Face> toolFace;
        for (auto& p : planes)
        {
            const double nn = std::sqrt(p[3] * p[3] + p[4] * p[4] + p[5] * p[5]);
            if (!(nn > 0)) { err = "duzlem normali sifir"; return 1; }
            gp_Pln pl(gp_Pnt(p[0], p[1], p[2]), gp_Dir(p[3] / nn, p[4] / nn, p[5] / nn));
            const double R = 2.0 * (diag + pl.Location().Distance(mid));
            TopoDS_Face f = BRepBuilderAPI_MakeFace(pl, -R, R, -R, R).Face();
            pln.push_back(pl), toolFace.push_back(f), tools.Append(f);
        }
        BRepAlgoAPI_Splitter sp;
        sp.SetArguments(args);
        sp.SetTools(tools);
        sp.SetRunParallel(false);
        sp.Build();
        if (!sp.IsDone() || sp.HasErrors()) { err = "OCCT bolme islemi basarisiz"; return 1; }
        const TopoDS_Shape R = sp.Shape();
        TopTools_IndexedMapOfShape rf;
        TopExp::MapShapes(R, TopAbs_FACE, rf);
        std::vector<int> origin(std::size_t(rf.Extent()) + 1, 0), plane(std::size_t(rf.Extent()) + 1, -1);
        for (auto& [d, t] : faces)
        {
            const TopoDS_Shape& s = g.entityShape(2, t);
            if (int i = rf.FindIndex(s)) { origin[std::size_t(i)] = t; continue; }
            const TopTools_ListOfShape& L = sp.Modified(s);
            for (TopTools_ListIteratorOfListOfShape it(L); it.More(); it.Next())
                if (int i = rf.FindIndex(it.Value())) origin[std::size_t(i)] = t;
        }
        for (std::size_t k = 0; k < toolFace.size(); ++k)
        {
            if (int i = rf.FindIndex(toolFace[k])) plane[std::size_t(i)] = int(k);
            const TopTools_ListOfShape& L = sp.Modified(toolFace[k]);
            for (TopTools_ListIteratorOfListOfShape it(L); it.More(); it.Next())
                if (int i = rf.FindIndex(it.Value()); i && !origin[std::size_t(i)]) plane[std::size_t(i)] = int(k);
        }
        struct FInfo { double area, c[3], b[6]; };
        auto finfo = [](const TopoDS_Shape& f) {
            FInfo q;
            GProp_GProps pr;
            BRepGProp::SurfaceProperties(f, pr);
            q.area = pr.Mass();
            gp_Pnt c = pr.CentreOfMass();
            q.c[0] = c.X(), q.c[1] = c.Y(), q.c[2] = c.Z();
            Bnd_Box bb;
            BRepBndLib::Add(f, bb);
            bb.Get(q.b[0], q.b[1], q.b[2], q.b[3], q.b[4], q.b[5]);
            return q;
        };
        // gecmisin vermedigi yuzler: bir kesim duzleminin uzerindeyse o duzlemin arayuzu
        for (int i = 1; i <= rf.Extent(); ++i)
        {
            if (origin[std::size_t(i)] || plane[std::size_t(i)] >= 0) continue;
            Bnd_Box bb;
            BRepBndLib::Add(rf(i), bb);
            double b[6];
            bb.Get(b[0], b[1], b[2], b[3], b[4], b[5]);
            for (std::size_t k = 0; k < pln.size() && plane[std::size_t(i)] < 0; ++k)
            {
                double dmax = 0;
                for (int c = 0; c < 8; ++c)
                    dmax = std::max(dmax, pln[k].Distance(gp_Pnt(b[(c & 1) ? 3 : 0], b[(c & 2) ? 4 : 1], b[(c & 4) ? 5 : 2])));
                if (dmax <= 100 * tol + 2 * bb.GetGap()) plane[std::size_t(i)] = int(k);
            }
            if (plane[std::size_t(i)] < 0) { err = "bolme sonucunda kokeni bulunamayan yuz var"; return 1; }
        }
        // bolgeler
        std::map<std::vector<int>, std::vector<TopoDS_Shape>> reg;
        for (TopExp_Explorer x(R, TopAbs_SOLID); x.More(); x.Next())
        {
            GProp_GProps pr;
            BRepGProp::VolumeProperties(x.Current(), pr);
            const gp_Pnt c = pr.CentreOfMass();
            std::vector<int> sg;
            for (auto& pl : pln)
            {
                const gp_Dir n = pl.Axis().Direction();
                const gp_Pnt o = pl.Location();
                sg.push_back(((c.X() - o.X()) * n.X() + (c.Y() - o.Y()) * n.Y() + (c.Z() - o.Z()) * n.Z()) > 0 ? 1 : 0);
            }
            reg[sg].push_back(x.Current());
        }
        if (reg.size() < 2) { err = "duzlemler geometriyi bolmuyor (tek bolge)"; return 1; }
        std::ostringstream js;
        js << "{\n \"schema\": \"polymesher-split/1\",\n \"source\": " << pmyerel::jsStr(stepIn) << ",\n \"planes\": [";
        for (std::size_t k = 0; k < planes.size(); ++k)
        {
            const gp_Dir n = pln[k].Axis().Direction();
            const double q[6] = {planes[k][0], planes[k][1], planes[k][2], n.X(), n.Y(), n.Z()};
            js << (k ? ", " : "") << pmyerel::jsArr(q, q + 6);
        }
        js << "],\n \"regions\": [";
        int ri = 0;
        for (auto& [sg, solids] : reg)
        {
            ++ri;
            TopoDS_Shape shp;
            double vol = 0;
            for (auto& s : solids)
            {
                GProp_GProps pr;
                BRepGProp::VolumeProperties(s, pr);
                vol += pr.Mass();
            }
            if (solids.size() == 1) shp = solids[0];
            else
            {
                TopoDS_Compound c;
                BRep_Builder bb;
                bb.MakeCompound(c);
                for (auto& s : solids) bb.Add(c, s);
                shp = c;
            }
            const std::string file = prefix + "_" + std::to_string(ri) + ".step";
            STEPControl_Writer w;
            if (w.Transfer(shp, STEPControl_AsIs) != IFSelect_RetDone) { err = "STEP aktarimi basarisiz: " + file; return 1; }
            TopTools_IndexedMapOfShape mf;
            TopExp::MapShapes(shp, TopAbs_FACE, mf);
            Handle(Transfer_FinderProcess) fp = w.WS()->TransferWriter()->FinderProcess();
            js << (ri > 1 ? ",\n" : "\n") << "  {\"index\": " << ri << ", \"step\": " << pmyerel::jsStr(file) << ", \"signs\": " << pmyerel::jsArr(sg.begin(), sg.end())
               << ", \"n_solids\": " << solids.size() << ", \"volume\": " << pmyerel::jsNum(vol) << ", \"faces\": [";
            for (int i = 1; i <= mf.Extent(); ++i)
            {
                const int gi = rf.FindIndex(mf(i));
                const int og = gi ? origin[std::size_t(gi)] : 0, pk = gi ? plane[std::size_t(gi)] : -1;
                std::string nm;
                if (og)
                {
                    auto it = names.find(og);
                    if (it != names.end()) nm = it->second;
                }
                else nm = "arayuz_" + std::to_string(pk + 1);
                if (!nm.empty())
                {
                    Handle(StepRepr_RepresentationItem) item = STEPConstruct::FindEntity(fp, mf(i));
                    if (!item.IsNull()) item->SetName(new TCollection_HAsciiString(nm.c_str()));
                }
                const FInfo q = finfo(mf(i));
                js << (i > 1 ? ",\n" : "\n") << "    {\"origin\": " << og << ", \"plane\": " << (og ? -1 : pk) << ", \"name\": " << pmyerel::jsStr(nm)
                   << ", \"area\": " << pmyerel::jsNum(q.area) << ", \"centre\": " << pmyerel::jsArr(q.c, q.c + 3) << ", \"bbox\": " << pmyerel::jsArr(q.b, q.b + 6) << "}";
            }
            js << "\n   ]}";
            if (w.Write(file.c_str()) != IFSelect_RetDone) { err = "STEP yazilamadi: " + file; return 1; }
        }
        js << "\n ]\n}\n";
        std::ofstream f(prefix + ".json", std::ios::binary);
        f << js.str();
        f.flush();
        if (!f) { err = "yazilamadi: " + prefix + ".json"; return 1; }
        return 0;
    }
    catch (const Standard_Failure& e)
    {
        err = std::string("OCCT: ") + e.GetMessageString();
        return 1;
    }
    catch (const std::exception& e)
    {
        err = e.what();
        return 1;
    }
}

}} // namespace pm::mimesh
