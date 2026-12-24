// mimesh/mm_occ.cpp - OCCT geometri cekirdegi derleme birimi (PM_OCCT); bkz. mm_occ.hpp, mm_dualgeom.hpp
#if defined(_WIN32) && !defined(NOMINMAX)
#define NOMINMAX // OCCT may pull in <windows.h>: no min / max macros over std::min / std::max
#endif
#include "mm_dualgeom.hpp"
#include "mm_occ.hpp"
#include "mm_pure.hpp"
#include <Interface_InterfaceModel.hxx>
#include <StepShape_ManifoldSolidBrep.hxx>
#include <TopLoc_Location.hxx>
#include <TransferBRep.hxx>
#include <XSControl_TransferReader.hxx>
#include <XSControl_WorkSession.hxx>

namespace pm { namespace mimesh {
OccGeomHandle makeOccGeom(kern::Session& session, kern::Geom& gmshGeom)
{
    static DualGeom g(session, gmshGeom);
    return {&g, &g};
}
const char* pureKernelMarker() { return "PM_MIMESH_GMSHSIZ_1"; }
PureKernelHandle makePureKernel()
{
    static PureKernel k;
    return {&k.session, &k.geom, &k.store, &k.mesher};
}

namespace {
std::string occLabelName(const TDF_Label& l)
{
    Handle(TDataStd_Name) n;
    if (!l.FindAttribute(TDataStd_Name::GetID(), n)) return std::string();
    return TCollection_AsciiString(n->Get()).ToCString();
}
using ItemNames = std::vector<std::pair<TopoDS_Shape, std::string>>; // solid item (part coordinates) -> its STEP name

// label: assembly, component (reference) or part; loc: the accumulated placement of the label in the model
void collectSolids(const TDF_Label& label, const TopLoc_Location& loc, const std::string& outer, const ItemNames& items,
                   std::vector<StepSolid>& out, int depth)
{
    if (depth > 64) return; // cyclic references: never in a valid file
    const std::string own = occLabelName(label);
    if (XCAFDoc_ShapeTool::IsReference(label))
    {
        TDF_Label ref;
        if (!XCAFDoc_ShapeTool::GetReferredShape(label, ref)) return;
        return collectSolids(ref, loc * XCAFDoc_ShapeTool::GetLocation(label), own.empty() ? outer : own, items, out, depth + 1);
    }
    if (XCAFDoc_ShapeTool::IsAssembly(label))
    {
        TDF_LabelSequence comps;
        XCAFDoc_ShapeTool::GetComponents(label, comps);
        for (int k = 1; k <= comps.Length(); ++k) collectSolids(comps.Value(k), loc, own.empty() ? outer : own, items, out, depth + 1);
        return;
    }
    const std::string part = own.empty() ? outer : own;
    TopoDS_Shape shape = XCAFDoc_ShapeTool::GetShape(label);
    if (shape.IsNull()) return;
    for (TopExp_Explorer x(shape, TopAbs_SOLID); x.More(); x.Next())
    {
        StepSolid r;
        r.name = part; // no name on the solid item: the part (product) name
        for (auto& [s, n] : items)
            if (s.IsPartner(x.Current())) { r.name = n; break; }
        GProp_GProps g;
        BRepGProp::VolumeProperties(x.Current().Moved(loc), g);
        const gp_Pnt c = g.CentreOfMass();
        r.volume = g.Mass(), r.cx = c.X(), r.cy = c.Y(), r.cz = c.Z();
        out.push_back(r);
    }
}
} // namespace

std::vector<StepSolid> stepSolids(const std::string& file)
{
    std::vector<StepSolid> out;
    try
    {
        Handle(XCAFApp_Application) app = XCAFApp_Application::GetApplication();
        Handle(TDocStd_Document) doc;
        app->NewDocument("MDTV-XCAF", doc);
        STEPCAFControl_Reader r;
        r.SetNameMode(true);
        if (r.ReadFile(file.c_str()) == IFSelect_RetDone && r.Transfer(doc))
        {
            // names of the solid items (MANIFOLD_SOLID_BREP, BREP_WITH_VOIDS) from the transfer of this read
            ItemNames items;
            const Handle(XSControl_WorkSession)& ws = r.ChangeReader().WS();
            const Handle(XSControl_TransferReader)& tr = ws->TransferReader();
            const Handle(Interface_InterfaceModel) model = ws->Model();
            if (!tr.IsNull() && !model.IsNull())
                for (int i = 1; i <= model->NbEntities(); ++i)
                {
                    Handle(StepShape_ManifoldSolidBrep) b = Handle(StepShape_ManifoldSolidBrep)::DownCast(model->Value(i));
                    if (b.IsNull() || b->Name().IsNull() || b->Name()->Length() == 0) continue;
                    TopoDS_Shape sh = TransferBRep::ShapeResult(tr->TransientProcess(), b);
                    if (sh.IsNull()) continue;
                    for (TopExp_Explorer x(sh, TopAbs_SOLID); x.More(); x.Next()) items.push_back({x.Current(), b->Name()->ToCString()});
                }
            Handle(XCAFDoc_ShapeTool) st = XCAFDoc_DocumentTool::ShapeTool(doc->Main());
            TDF_LabelSequence free;
            st->GetFreeShapes(free);
            for (int i = 1; i <= free.Length(); ++i) collectSolids(free.Value(i), TopLoc_Location(), "", items, out, 0);
        }
        app->Close(doc);
    }
    catch (...)
    {
        out.clear();
    }
    return out;
}
}} // namespace pm::mimesh

// (yerel yeniden ag) --split / yuz adlari: OCCT ile STEP bolme ve yazma
#include "mm_yerel.hpp"
// cok bolgeli (CHT) ag: bolge CAD'leri ve alt surec (en sonda: Windows'ta <windows.h> ekler)
#include "mm_cht.hpp"
