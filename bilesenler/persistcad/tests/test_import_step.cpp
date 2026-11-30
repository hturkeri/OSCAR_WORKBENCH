// ImportStep ("STEP İçe Aktar") — reading with XCAF names / colours, persistent face names, named selections from
// STEP face names, later features (sketch on an imported face + Extrude cut), units / scale / placement, relative
// paths, file changes, missing files, sewing of loose faces, multi-body, app packages and the runner round trip.
#include "pc/AppPackage.h"
#include "pc/Document.h"
#include "pc/Expression.h"
#include "pc/ImportFile.h"
#include "pc/ImportStep.h"
#include "pc/Model.h"
#include "pc/NamedSelections.h"
#include "pc/ViewColors.h"

#include <BRepBndLib.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <Bnd_Box.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <Interface_Static.hxx>
#include <Quantity_Color.hxx>
#include <STEPCAFControl_Writer.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TDataStd_Name.hxx>
#include <TDocStd_Document.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <XCAFApp_Application.hxx>
#include <XCAFDoc_ColorTool.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <gp_Pln.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <gtest/gtest.h>
#include <nlohmann/json.hpp>

#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>

using namespace pc;
using namespace pc::model;
namespace fs = std::filesystem;

namespace {

std::string statusDump(const ModelResult& r) {
  std::string s;
  for (auto& st : r.status) s += st.featureId + (st.ok ? " ok " : " FAIL ") + st.message + "\n";
  return s;
}

fs::path tmpDir(const std::string& name) {
  fs::path d = fs::temp_directory_path() / ("pc_import_step_" + name);
  fs::remove_all(d);
  fs::create_directories(d);
  return d;
}

struct BoxSpec {
  std::string product;
  double x0 = 0, y0 = 0, z0 = 0, dx = 100, dy = 60, dz = 40;
  bool names = true;
};

// STEP with one product per box; faces named inlet (z = z0), outlet (top), wall (4 sides); inlet red.
void writeBoxes(const fs::path& path, const std::vector<BoxSpec>& boxes, const char* unit = "MM") {
  Handle(TDocStd_Document) xd;
  XCAFApp_Application::GetApplication()->NewDocument("MDTV-XCAF", xd);
  Handle(XCAFDoc_ShapeTool) st = XCAFDoc_DocumentTool::ShapeTool(xd->Main());
  Handle(XCAFDoc_ColorTool) ct = XCAFDoc_DocumentTool::ColorTool(xd->Main());
  for (const auto& b : boxes) {
    TopoDS_Shape box = BRepPrimAPI_MakeBox(gp_Pnt(b.x0, b.y0, b.z0), b.dx, b.dy, b.dz).Shape();
    TDF_Label L = st->AddShape(box, Standard_False);
    TDataStd_Name::Set(L, TCollection_ExtendedString(b.product.c_str(), Standard_True));
    if (!b.names) continue;
    for (TopExp_Explorer ex(box, TopAbs_FACE); ex.More(); ex.Next()) {
      const TopoDS_Face F = TopoDS::Face(ex.Current());
      BRepAdaptor_Surface s(F);
      gp_Pln pl = s.Plane();
      std::string n = "wall";
      if (std::abs(pl.Axis().Direction().Z()) > 0.9) n = std::abs(pl.Location().Z() - b.z0) < 1e-6 ? "inlet" : "outlet";
      TDF_Label SL = st->AddSubShape(L, F);
      ASSERT_FALSE(SL.IsNull());
      TDataStd_Name::Set(SL, TCollection_ExtendedString(n.c_str(), Standard_True));
      if (n == "inlet") ct->SetColor(SL, Quantity_Color(1, 0, 0, Quantity_TOC_sRGB), XCAFDoc_ColorSurf);
    }
  }
  STEPCAFControl_Writer w;
  Interface_Static::SetCVal("write.step.unit", unit);
  Interface_Static::SetIVal("write.stepcaf.subshapes.name", 1);
  w.SetNameMode(Standard_True);
  w.SetColorMode(Standard_True);
  ASSERT_TRUE(w.Transfer(xd, STEPControl_AsIs));
  ASSERT_EQ(w.Write(path.string().c_str()), IFSelect_RetDone);
  Interface_Static::SetCVal("write.step.unit", "MM");
  XCAFApp_Application::GetApplication()->Close(xd);
}

void writeBox(const fs::path& path, double dx = 100, double dy = 60, double dz = 40, const char* unit = "MM") {
  BoxSpec b;
  b.product = "Kutu";
  b.dx = dx;
  b.dy = dy;
  b.dz = dz;
  writeBoxes(path, {b}, unit);
}

// A cylinder (R, L) written as three separate named FACES (no shell / solid): inlet, wall_chamber, outlet.
void writeLooseCylinder(const fs::path& path, double R, double L) {
  Handle(TDocStd_Document) xd;
  XCAFApp_Application::GetApplication()->NewDocument("MDTV-XCAF", xd);
  Handle(XCAFDoc_ShapeTool) st = XCAFDoc_DocumentTool::ShapeTool(xd->Main());
  TopoDS_Shape cyl = BRepPrimAPI_MakeCylinder(R, L).Shape();
  for (TopExp_Explorer ex(cyl, TopAbs_FACE); ex.More(); ex.Next()) {
    BRepAdaptor_Surface s(TopoDS::Face(ex.Current()));
    std::string n = "wall_chamber";
    if (s.GetType() == GeomAbs_Plane) n = s.Plane().Location().Z() < L / 2 ? "inlet" : "outlet";
    TDF_Label lab = st->AddShape(ex.Current(), Standard_False);
    TDataStd_Name::Set(lab, TCollection_ExtendedString(n.c_str(), Standard_True));
  }
  STEPCAFControl_Writer w;
  Interface_Static::SetCVal("write.step.unit", "MM");
  w.SetNameMode(Standard_True);
  ASSERT_TRUE(w.Transfer(xd, STEPControl_AsIs));
  ASSERT_EQ(w.Write(path.string().c_str()), IFSelect_RetDone);
  XCAFApp_Application::GetApplication()->Close(xd);
}

// The Workbench's fake swirler STEP (workbench/engines/fake.py): three loose ADVANCED_FACEs, no shell / solid.
std::string looseCylinderStep(double R, double L) {
  auto num = [](double v) { return formatNumber(v) + (formatNumber(v).find('.') == std::string::npos ? "." : ""); };
  return "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('sahte swirler CFD alani'),'2;1');\n"
         "FILE_NAME('swirler_cfd.step','',('MTAGWB'),(''),'','fake','');\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\nDATA;\n"
         "#1 = CARTESIAN_POINT('',(0.,0.,0.));\n#2 = DIRECTION('',(0.,0.,1.));\n#3 = DIRECTION('',(1.,0.,0.));\n"
         "#4 = AXIS2_PLACEMENT_3D('',#1,#2,#3);\n#5 = PLANE('',#4);\n#6 = CARTESIAN_POINT('',(" + num(R) + ",0.,0.));\n"
         "#7 = VERTEX_POINT('',#6);\n#8 = CIRCLE('',#4," + num(R) + ");\n#9 = EDGE_CURVE('',#7,#7,#8,.T.);\n"
         "#10 = ORIENTED_EDGE('',*,*,#9,.T.);\n#11 = EDGE_LOOP('',(#10));\n#12 = FACE_BOUND('',#11,.T.);\n"
         "#13 = ADVANCED_FACE('inlet',(#12),#5,.F.);\n#14 = CYLINDRICAL_SURFACE('',#4," + num(R) + ");\n"
         "#15 = CARTESIAN_POINT('',(" + num(R) + ",0.," + num(L) + "));\n#16 = VERTEX_POINT('',#15);\n"
         "#17 = CARTESIAN_POINT('',(0.,0.," + num(L) + "));\n#18 = AXIS2_PLACEMENT_3D('',#17,#2,#3);\n"
         "#19 = CIRCLE('',#18," + num(R) + ");\n#20 = EDGE_CURVE('',#16,#16,#19,.T.);\n#21 = ORIENTED_EDGE('',*,*,#20,.T.);\n"
         "#22 = EDGE_LOOP('',(#10,#21));\n#23 = FACE_BOUND('',#22,.T.);\n#24 = ADVANCED_FACE('wall_chamber',(#23),#14,.T.);\n"
         "#25 = PLANE('',#18);\n#26 = EDGE_LOOP('',(#21));\n#27 = FACE_BOUND('',#26,.T.);\n"
         "#28 = ADVANCED_FACE('outlet',(#27),#25,.T.);\nENDSEC;\nEND-ISO-10303-21;\n";
}

Feature importFeature(const std::string& path, std::map<std::string, std::string> extra = {}) {
  Feature f;
  f.id = "ImportStep1";
  f.type = FeatureType::ImportStep;
  f.props["path"] = path;
  for (auto& [k, v] : extra) f.props[k] = v;
  return f;
}

Bnd_Box bbox(const TopoDS_Shape& s) {
  Bnd_Box b;
  BRepBndLib::Add(s, b);
  return b;
}

std::map<std::string, NsResolution> resolveByName(const Document& d, const ModelResult& r) {
  std::map<std::string, NsResolution> out;
  for (auto& x : resolveAll(d, r)) out[x.name] = x;
  return out;
}

std::multiset<std::string> stepFaceNames(const fs::path& p) {
  StepNames sn;
  std::string err;
  EXPECT_TRUE(readSTEPNames(p.string(), sn, &err)) << err;
  std::multiset<std::string> out;
  for (auto& f : sn.faces) out.insert(f.name);
  return out;
}

Feature onFaceCircle(const std::string& id, const std::string& face, double r) {
  Feature f;
  f.id = id;
  f.type = FeatureType::Sketch;
  Sketch s = Sketch::create();
  s.plane.kind = SketchPlaneKind::OnFace;
  s.plane.faceRef = face;
  int c = s.addPoint(50, 30);
  s.addConstraint(SkConstraintType::DistanceX, {0, c}, "50");
  s.addConstraint(SkConstraintType::DistanceY, {0, c}, "30");
  s.addCircle(c, r);
  f.sketch = s;
  return f;
}

} // namespace

// ------------------------------------------------------------------------------------------------ reading / naming
TEST(ImportStep, NamedFacesBecomePersistentNamesAndSelections) {
  const fs::path dir = tmpDir("names");
  writeBox(dir / "kutu.step");
  importstep::clearCache();
  auto d = importstep::read((dir / "kutu.step").string());
  EXPECT_EQ(d->faceCount, 6);
  EXPECT_EQ(d->namedFaceCount, 6);
  EXPECT_EQ(std::set<std::string>(d->names.begin(), d->names.end()), (std::set<std::string>{"inlet", "outlet", "wall"}));
  EXPECT_NEAR(d->fileUnitMm, 1.0, 1e-12);

  Document doc;
  doc.features.push_back(importFeature((dir / "kutu.step").string()));
  ModelResult r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  ASSERT_EQ(r.bodies.size(), 1u);
  EXPECT_EQ(r.bodies[0].name, "Kutu");   // single product: its name
  EXPECT_TRUE(r.faces.count("ImportStep1.inlet.0"));
  EXPECT_TRUE(r.faces.count("ImportStep1.outlet.0"));
  for (int i = 0; i < 4; ++i) EXPECT_TRUE(r.faces.count("ImportStep1.wall." + std::to_string(i))) << i;
  EXPECT_NEAR(massProperties(r.shape).volume, 100 * 60 * 40, 1e-3);

  std::vector<std::string> log;
  ASSERT_TRUE(importstep::syncSelections(doc, &log));
  ASSERT_EQ(doc.namedSelections.size(), 3u);
  auto byName = resolveByName(doc, r);
  ASSERT_TRUE(byName.count("inlet") && byName.count("outlet") && byName.count("wall"));
  EXPECT_EQ(byName["inlet"].status, NsStatus::Ok);
  EXPECT_EQ(byName["inlet"].faces, (std::vector<std::string>{"ImportStep1.inlet.0"}));
  EXPECT_EQ(byName["wall"].faces.size(), 4u);
  EXPECT_EQ(doc.namedSelection("inlet")->color, "#ff0000");   // STEP face colour
  EXPECT_EQ(doc.namedSelection("inlet")->members[0].ref, "ImportStep1.inlet.0");
  // idempotent; a deleted selection is not created again
  EXPECT_FALSE(importstep::syncSelections(doc));
  ASSERT_TRUE(ns::remove(doc, "outlet"));
  EXPECT_FALSE(importstep::syncSelections(doc));
  EXPECT_EQ(doc.namedSelection("outlet"), nullptr);
  // STEP colours -> view colours
  auto vc = resolveViewColors(doc, r);
  EXPECT_EQ(vc.face["ImportStep1.inlet.0"], "#ff0000");
  // JSON round trip of the feature type
  Document back = documentFromJson(toJson(doc));
  ASSERT_EQ(back.features.size(), 1u);
  EXPECT_EQ(back.features[0].type, FeatureType::ImportStep);
}

TEST(ImportStep, NamesSurviveSketchOnFaceAndExtrudeCut) {
  const fs::path dir = tmpDir("cut");
  writeBox(dir / "kutu.step");
  Document doc;
  doc.params.add({"R", "8"});
  doc.features.push_back(importFeature((dir / "kutu.step").string()));
  ASSERT_TRUE(importstep::syncSelections(doc));
  // sketch on the imported top face, through-all cut: outlet and inlet get a hole, walls untouched
  doc.features.push_back(onFaceCircle("Sketch1", "ImportStep1.outlet.0", 8));
  doc.features.back().sketch->addConstraint(SkConstraintType::Radius, {doc.features.back().sketch->entities.back().id}, "R");
  Feature cut;
  cut.id = "Extrude1";
  cut.type = FeatureType::Extrude;
  cut.props = {{"sketch", "Sketch1"}, {"op", "cut"}, {"through", "1"}, {"distance", "10"}, {"direction", "reverse"}};
  doc.features.push_back(cut);
  ModelResult r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  const double v = massProperties(r.shape).volume;
  EXPECT_LT(v, 100 * 60 * 40 - 1.0);
  auto byName = resolveByName(doc, r);
  for (const char* n : {"inlet", "outlet", "wall"}) {
    ASSERT_TRUE(byName.count(n)) << n;
    EXPECT_TRUE(isResolved(byName[n].status)) << n << " " << toString(byName[n].status) << " " << byName[n].diagnostic;
  }
  EXPECT_EQ(byName["wall"].faces.size(), 4u);
  // a cut that splits a wall face in two: the selection covers both pieces
  Document d2 = doc;
  Feature sk;
  sk.id = "Sketch2";
  sk.type = FeatureType::Sketch;
  Sketch s = Sketch::create();
  s.plane.kind = SketchPlaneKind::XY;
  s.plane.offsetExpr = "15";
  s.addRectangle(-10, -10, 110, 10);   // slot across the whole part in x: splits the y=0 wall
  sk.sketch = s;
  d2.features.push_back(sk);
  Feature c2;
  c2.id = "Extrude2";
  c2.type = FeatureType::Extrude;
  c2.props = {{"sketch", "Sketch2"}, {"op", "cut"}, {"distance", "10"}};
  d2.features.push_back(c2);
  ModelResult r2 = regenerate(d2);
  ASSERT_TRUE(r2.ok) << statusDump(r2);
  auto b2 = resolveByName(d2, r2);
  EXPECT_TRUE(isResolved(b2["wall"].status)) << b2["wall"].diagnostic;
  EXPECT_GT(b2["wall"].faces.size(), 4u);   // split pieces
  // STEP export writes the imported names back
  const fs::path out = dir / "out.step";
  std::string err;
  ASSERT_TRUE(exportSTEPNamed(d2, r2, out.string(), {}, &err)) << err;
  auto names = stepFaceNames(out);
  EXPECT_EQ(names.count("inlet"), 1u);
  EXPECT_EQ(names.count("outlet"), 1u);
  EXPECT_EQ(names.count("wall"), b2["wall"].faces.size());
}

TEST(ImportStep, FilletOnImportedEdgesKeepsSelections) {
  const fs::path dir = tmpDir("fillet");
  writeBox(dir / "kutu.step");
  Document doc;
  doc.features.push_back(importFeature((dir / "kutu.step").string()));
  ASSERT_TRUE(importstep::syncSelections(doc));
  Feature fl;
  fl.id = "Fillet1";
  fl.type = FeatureType::Fillet;
  fl.props["radius"] = "3";
  fl.refs = {"face:ImportStep1.outlet.0"};   // the four top edges of the imported body
  doc.features.push_back(fl);
  ModelResult r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  EXPECT_LT(massProperties(r.shape).volume, 100 * 60 * 40);
  auto byName = resolveByName(doc, r);
  for (const char* n : {"inlet", "outlet", "wall"})
    EXPECT_TRUE(isResolved(byName[n].status)) << n << " " << byName[n].diagnostic;
  EXPECT_EQ(byName["wall"].faces.size(), 4u);
}

// ------------------------------------------------------------------------------------------------ placement / units
TEST(ImportStep, ScaleAndPlacementFollowParameters) {
  const fs::path dir = tmpDir("scale");
  writeBox(dir / "kutu.step");
  Document doc;
  doc.params.add({"S", "2"});
  doc.params.add({"TX", "10"});
  doc.features.push_back(importFeature((dir / "kutu.step").string(), {{"scale", "S"}, {"tx", "TX"}, {"tz", "-5"}}));
  ModelResult r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  double x0, y0, z0, x1, y1, z1;
  bbox(r.shape).Get(x0, y0, z0, x1, y1, z1);
  EXPECT_NEAR(x0, 10, 1e-3);
  EXPECT_NEAR(x1, 210, 1e-3);
  EXPECT_NEAR(z0, -5, 1e-3);
  EXPECT_NEAR(z1, 75, 1e-3);
  ModelResult r2 = regenerate(doc, std::map<std::string, std::string>{{"S", "0.5"}, {"TX", "0"}});
  ASSERT_TRUE(r2.ok) << statusDump(r2);
  EXPECT_NEAR(massProperties(r2.shape).volume, 50 * 30 * 20, 1e-3);
  // rotation 90 deg about Z: x extent becomes y extent
  doc.features[0].props = {{"path", (dir / "kutu.step").string()}, {"rz", "90"}};
  ModelResult r3 = regenerate(doc);
  ASSERT_TRUE(r3.ok) << statusDump(r3);
  bbox(r3.shape).Get(x0, y0, z0, x1, y1, z1);
  EXPECT_NEAR(x1 - x0, 60, 1e-3);
  EXPECT_NEAR(y1 - y0, 100, 1e-3);
  // names are kept through the transform
  EXPECT_TRUE(r3.faces.count("ImportStep1.inlet.0"));
  doc.features[0].props["scale"] = "-1";
  EXPECT_FALSE(regenerate(doc).ok);
}

TEST(ImportStep, FileUnitIsReadAndCanBeOverridden) {
  const fs::path dir = tmpDir("unit");
  // a file whose numbers are 100 x 60 x 40 and whose declared length unit is METRE (written as mm, unit swapped:
  // OCCT writers of different versions convert differently, the text edit makes the file identical everywhere)
  writeBox(dir / "kutu_mm.step", 100, 60, 40, "MM");
  {
    std::ifstream in(dir / "kutu_mm.step", std::ios::binary);
    std::string t((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    const std::string from = "SI_UNIT(.MILLI.,.METRE.)";
    const size_t at = t.find(from);
    ASSERT_NE(at, std::string::npos);
    t.replace(at, from.size(), "SI_UNIT($,.METRE.)");
    std::ofstream o(dir / "kutu_m.step", std::ios::binary);
    o << t;
  }
  importstep::clearCache();
  auto d = importstep::read((dir / "kutu_m.step").string());
  EXPECT_NEAR(d->fileUnitMm, 1000.0, 1e-9) << d->fileUnit;
  Document doc;
  doc.features.push_back(importFeature((dir / "kutu_m.step").string()));
  ModelResult r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  double x0, y0, z0, x1, y1, z1;
  bbox(r.shape).Get(x0, y0, z0, x1, y1, z1);
  EXPECT_NEAR(x1 - x0, 100000, 1e-1);   // auto: the declared unit (100 m) converted to mm
  doc.features[0].props["unit"] = "mm"; // numbers read as mm
  r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  bbox(r.shape).Get(x0, y0, z0, x1, y1, z1);
  EXPECT_NEAR(x1 - x0, 100, 1e-4);
  EXPECT_NEAR(massProperties(r.shape).volume, 100 * 60 * 40, 1e-2);
  doc.features[0].props["unit"] = "in";
  r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  bbox(r.shape).Get(x0, y0, z0, x1, y1, z1);
  EXPECT_NEAR(x1 - x0, 2540, 1e-3);
  doc.features[0].props["unit"] = "parsec";
  EXPECT_FALSE(regenerate(doc).ok);
  EXPECT_NEAR(importstep::unitToMm("INCH"), 25.4, 1e-12);
  EXPECT_NEAR(importstep::unitToMm("MILLIMETRE"), 1, 1e-12);
  EXPECT_NEAR(importstep::read((dir / "kutu_mm.step").string())->fileUnitMm, 1.0, 1e-12);
}

// ------------------------------------------------------------------------------------------------ files
TEST(ImportStep, MissingFileGivesClearErrorAndDocumentStillLoads) {
  const fs::path dir = tmpDir("missing");
  Document doc;
  doc.params.add({"A", "1"});
  doc.features.push_back(importFeature("yok/olmayan.step"));
  ASSERT_TRUE(saveDocument(doc, (dir / "parca.pcad").string()));
  Document back;
  std::string err;
  ASSERT_TRUE(loadDocument(back, (dir / "parca.pcad").string(), &err)) << err;
  ModelResult r = regenerate(back);
  EXPECT_FALSE(r.ok);
  ASSERT_FALSE(r.status.empty());
  EXPECT_FALSE(r.status[0].ok);
  EXPECT_NE(r.status[0].message.find("STEP dosyası bulunamadı"), std::string::npos) << r.status[0].message;
  EXPECT_NE(r.status[0].message.find("olmayan.step"), std::string::npos);
  EXPECT_FALSE(importstep::syncSelections(back));   // never throws
  back.features[0].props["path"] = "";
  r = regenerate(back);
  EXPECT_NE(r.status[0].message.find("seçilmemiş"), std::string::npos) << r.status[0].message;
}

TEST(ImportStep, RelativePathFollowsTheDocumentFolder) {
  const fs::path dir = tmpDir("relative");
  fs::create_directories(dir / "a" / "veri");
  writeBox(dir / "a" / "veri" / "kutu.step");
  Document doc;
  doc.features.push_back(importFeature((dir / "a" / "veri" / "kutu.step").string()));   // absolute in memory
  ASSERT_TRUE(saveDocument(doc, (dir / "a" / "parca.pcad").string()));
  {
    std::ifstream in(dir / "a" / "parca.pcad");
    nlohmann::json j = nlohmann::json::parse(in);
    EXPECT_EQ(j["features"][0]["props"]["path"], "veri/kutu.step");
    EXPECT_EQ(j["features"][0]["props"]["absPath"], (dir / "a" / "veri" / "kutu.step").lexically_normal().string());
  }
  // move the whole folder: the relative path still resolves
  fs::rename(dir / "a", dir / "b");
  Document back;
  ASSERT_TRUE(loadDocument(back, (dir / "b" / "parca.pcad").string()));
  EXPECT_EQ(back.baseDir, (dir / "b").lexically_normal().string());
  ModelResult r = regenerate(back);
  ASSERT_TRUE(r.ok) << statusDump(r);
  // save into another folder: the relative path is rebased
  fs::create_directories(dir / "c" / "d");
  ASSERT_TRUE(saveDocument(back, (dir / "c" / "d" / "kopya.pcad").string()));
  Document c2;
  ASSERT_TRUE(loadDocument(c2, (dir / "c" / "d" / "kopya.pcad").string()));
  EXPECT_EQ(c2.features[0].prop("path"), "../../b/veri/kutu.step");
  EXPECT_TRUE(regenerate(c2).ok);
  // relative=0 keeps the absolute path
  back.features[0].props["relative"] = "0";
  ASSERT_TRUE(saveDocument(back, (dir / "b" / "mutlak.pcad").string()));
  Document c3;
  ASSERT_TRUE(loadDocument(c3, (dir / "b" / "mutlak.pcad").string()));
  EXPECT_TRUE(fs::u8path(c3.features[0].prop("path")).is_absolute());
}

TEST(ImportStep, ChangedFileIsReadAgain) {
  const fs::path dir = tmpDir("changed");
  writeBox(dir / "kutu.step", 100, 60, 40);
  Document doc;
  doc.features.push_back(importFeature((dir / "kutu.step").string()));
  ModelResult r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  const std::string h1 = importfile::fileHash((dir / "kutu.step").string());
  EXPECT_NEAR(massProperties(r.shape).volume, 100 * 60 * 40, 1e-3);
  writeBox(dir / "kutu.step", 50, 60, 40);
  fs::last_write_time(dir / "kutu.step", fs::last_write_time(dir / "kutu.step") + std::chrono::seconds(3));
  EXPECT_NE(importfile::fileHash((dir / "kutu.step").string()), h1);
  r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  EXPECT_NEAR(massProperties(r.shape).volume, 50 * 60 * 40, 1e-3);
}

// ------------------------------------------------------------------------------------------------ sewing / bodies
TEST(ImportStep, LooseNamedFacesAreSewnIntoASolid) {
  const fs::path dir = tmpDir("loose");
  writeLooseCylinder(dir / "yuzler.step", 20, 50);
  importstep::clearCache();
  Document doc;
  doc.features.push_back(importFeature((dir / "yuzler.step").string()));
  ModelResult r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  ASSERT_EQ(r.bodies.size(), 1u);
  EXPECT_NEAR(massProperties(r.shape).volume, M_PI * 20 * 20 * 50, 1.0);
  EXPECT_TRUE(r.faces.count("ImportStep1.inlet.0"));
  EXPECT_TRUE(r.faces.count("ImportStep1.wall_chamber.0"));
  EXPECT_TRUE(r.faces.count("ImportStep1.outlet.0"));
  ASSERT_TRUE(importstep::syncSelections(doc));
  auto byName = resolveByName(doc, r);
  EXPECT_EQ(byName.size(), 3u);
  EXPECT_EQ(byName["wall_chamber"].status, NsStatus::Ok);
  // without sewing there is no solid: clear error
  doc.features[0].props["sew"] = "0";
  ModelResult r0 = regenerate(doc);
  EXPECT_FALSE(r0.ok);
  EXPECT_NE(r0.status[0].message.find("katı"), std::string::npos) << r0.status[0].message;
  // the Workbench's fake swirler STEP (loose ADVANCED_FACE roots, no product): names are read, but its cylinder face
  // has no seam (degenerate): no solid, clear error instead of an empty body
  {
    std::ofstream o(dir / "swirler_cfd.step", std::ios::binary);
    o << looseCylinderStep(20, 50);
  }
  auto fake = importstep::read((dir / "swirler_cfd.step").string());
  EXPECT_EQ(std::set<std::string>(fake->names.begin(), fake->names.end()),
            (std::set<std::string>{"inlet", "wall_chamber", "outlet"}));
  doc.features[0].props = {{"path", (dir / "swirler_cfd.step").string()}};
  ModelResult rf = regenerate(doc);
  EXPECT_FALSE(rf.ok);
  EXPECT_NE(rf.status[0].message.find("katı"), std::string::npos) << rf.status[0].message;
}

TEST(ImportStep, MultiBodySeparateOrMerged) {
  const fs::path dir = tmpDir("multi");
  BoxSpec a, b;
  a.product = "Govde A";
  b.product = "Govde B";
  b.x0 = 50;   // overlaps a by 50 mm in x
  writeBoxes(dir / "iki.step", {a, b});
  importstep::clearCache();
  Document doc;
  doc.features.push_back(importFeature((dir / "iki.step").string()));
  ModelResult r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  ASSERT_EQ(r.bodies.size(), 2u);
  EXPECT_EQ(r.bodies[0].name, "Govde A");
  EXPECT_EQ(r.bodies[1].name, "Govde B");
  EXPECT_TRUE(r.faces.count("ImportStep1.inlet.1"));   // second product's inlet
  doc.features[0].props["multiBody"] = "merge";
  doc.features[0].props["bodyName"] = "Birlesik";
  r = regenerate(doc);
  ASSERT_TRUE(r.ok) << statusDump(r);
  ASSERT_EQ(r.bodies.size(), 1u);
  EXPECT_EQ(r.bodies[0].name, "Birlesik");
  EXPECT_NEAR(massProperties(r.shape).volume, 150 * 60 * 40, 1e-2);
  ASSERT_TRUE(importstep::syncSelections(doc));
  auto byName = resolveByName(doc, r);
  EXPECT_TRUE(isResolved(byName["inlet"].status)) << byName["inlet"].diagnostic;
  EXPECT_TRUE(isResolved(byName["wall"].status)) << byName["wall"].diagnostic;
}

// ------------------------------------------------------------------------------------------------ app packages / CLI
TEST(ImportStep, AppPackageEmbedsTheStepFile) {
  const fs::path dir = tmpDir("pkg");
  writeBox(dir / "kutu.step");
  app::AppDefinition a;
  a.document.params.add({"S", "1"});
  a.document.features.push_back(importFeature("kutu.step", {{"scale", "S"}}));
  a.document.baseDir = dir.string();
  ASSERT_TRUE(app::savePackage(a, (dir / "app.pcapp").string()));
  fs::remove(dir / "kutu.step");
  importstep::clearCache();
  std::string err;
  auto back = app::loadPackage((dir / "app.pcapp").string(), &err);
  ASSERT_TRUE(back) << err;
  EXPECT_FALSE(back->document.features[0].prop("embedded").empty());
  ModelResult r = regenerate(back->document, std::map<std::string, std::string>{{"S", "2"}});
  ASSERT_TRUE(r.ok) << statusDump(r);
  EXPECT_NEAR(massProperties(r.shape).volume, 8 * 100 * 60 * 40, 1e-1);
  std::string dec;
  EXPECT_TRUE(importfile::base64Decode(importfile::base64Encode("abcde\x01\xff"), dec));
  EXPECT_EQ(dec, std::string("abcde\x01\xff"));
}

#if defined(PC_RUNNER_EXE) && defined(PC_MKAPP_EXE)
TEST(ImportStep, RunnerExportStepRoundTripKeepsNames) {
  if (!fs::exists(PC_RUNNER_EXE) || !fs::exists(PC_MKAPP_EXE)) GTEST_SKIP() << "runner / pc_mkapp yok";
  const fs::path dir = tmpDir("runner");
  writeBox(dir / "kutu.step");
  Document doc;
  doc.params.add({"S", "1"});
  doc.features.push_back(importFeature((dir / "kutu.step").string(), {{"scale", "S"}}));
  ASSERT_TRUE(saveDocument(doc, (dir / "parca.pcad").string()));   // relative path, no selections yet
  auto run = [&](const std::string& in, const std::string& extra, const fs::path& step, nlohmann::json& rep) {
    const fs::path js = dir / "rapor.json";
    std::string cmd = std::string("\"") + PC_RUNNER_EXE + "\" \"" + in + "\" " + extra + " --named-selections --export-step \"" +
                      step.string() + "\" > \"" + js.string() + "\" 2>\"" + (dir / "err.txt").string() + "\"";
    const int rc = std::system(cmd.c_str());
    std::ifstream f(js);
    rep = nlohmann::json::parse(f, nullptr, false);
    return rc;
  };
  // 1) .pcad directly
  nlohmann::json rep;
  ASSERT_EQ(run((dir / "parca.pcad").string(), "--set S=2", dir / "out1.step", rep), 0);
  std::set<std::string> sels;
  for (auto& s : rep["selections"]) {
    sels.insert(s["name"].get<std::string>());
    EXPECT_EQ(s["status"], "ok") << s.dump();
  }
  EXPECT_EQ(sels, (std::set<std::string>{"inlet", "outlet", "wall"}));
  auto n1 = stepFaceNames(dir / "out1.step");
  EXPECT_EQ(n1.count("inlet"), 1u);
  EXPECT_EQ(n1.count("outlet"), 1u);
  EXPECT_EQ(n1.count("wall"), 4u);
  // 2) Workbench path: pc_mkapp (.pcapp embeds the STEP) -> runner; the source STEP may be gone afterwards
  std::string cmd = std::string("\"") + PC_MKAPP_EXE + "\" \"" + (dir / "parca.pcad").string() + "\" \"" + PC_RUNNER_EXE +
                    "\" \"" + (dir / "app").string() + "\" --no-exe --name geometry 2>/dev/null";
  ASSERT_EQ(std::system(cmd.c_str()), 0);
  fs::rename(dir / "kutu.step", dir / "kutu_tasindi.step");
  ASSERT_EQ(run((dir / "app.pcapp").string(), "", dir / "out2.step", rep), 0);
  EXPECT_EQ(rep["selections"].size(), 3u);
  // 3) the exported STEP imported again: same names (round trip)
  Document d2;
  d2.features.push_back(importFeature((dir / "out2.step").string()));
  ASSERT_TRUE(importstep::syncSelections(d2));
  std::set<std::string> again;
  for (auto& s : d2.namedSelections) again.insert(s.name);
  EXPECT_EQ(again, (std::set<std::string>{"inlet", "outlet", "wall"}));
  EXPECT_EQ(stepFaceNames(dir / "out2.step"), n1);
  // 4) missing file: runner reports the error, exit code != 0
  ASSERT_NE(run((dir / "parca.pcad").string(), "", dir / "out3.step", rep), 0);
}
#endif
