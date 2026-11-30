// PersistCAD model — ImportStep ("STEP İçe Aktar"): XCAF reading with names / colours, read cache, named-selection
// synchronisation. See pc/ImportStep.h; the regeneration itself is doImportStep() in Regen.cpp.
#include "pc/ImportStep.h"
#include "pc/ImportFile.h"
#include "pc/NamedSelections.h"
#include "pc/ViewColors.h"

#include <IFSelect_ReturnStatus.hxx>
#include <Interface_Static.hxx>
#include <Message.hxx>
#include <Message_Messenger.hxx>
#include <Message_Printer.hxx>
#include <Quantity_Color.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <STEPControl_Reader.hxx>
#include <Standard_Failure.hxx>
#include <Standard_Version.hxx>
#include <TColStd_SequenceOfAsciiString.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TDF_LabelSequence.hxx>
#include <TDataStd_Name.hxx>
#include <TDocStd_Document.hxx>
#include <Interface_InterfaceModel.hxx>
#include <StepRepr_RepresentationItem.hxx>
#include <StepShape_Face.hxx>
#include <TCollection_HAsciiString.hxx>
#include <TopExp.hxx>
#include <TransferBRep.hxx>
#include <Transfer_TransientProcess.hxx>
#include <XSControl_TransferReader.hxx>
#include <XSControl_WorkSession.hxx>
#include <TopTools_IndexedMapOfShape.hxx>
#include <TopoDS.hxx>
#include <XCAFApp_Application.hxx>
#include <XCAFDoc_ColorTool.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <functional>
#include <mutex>
#include <set>
#include <sstream>
#include <stdexcept>

namespace fs = std::filesystem;

namespace pc::model::importstep {

namespace {

std::mutex gMutex;
struct CacheEntry {
  unsigned long long size = 0;
  long long mtime = 0;
  std::shared_ptr<const Data> data;
};
std::map<std::string, CacheEntry> gCache;

std::string upper(std::string s) {
  for (auto& ch : s) ch = (char)std::toupper((unsigned char)ch);
  return s;
}

std::string trim(const std::string& s) {
  size_t a = s.find_first_not_of(" \t\r\n");
  if (a == std::string::npos) return {};
  size_t b = s.find_last_not_of(" \t\r\n");
  return s.substr(a, b - a + 1);
}

std::string utf8(const TCollection_ExtendedString& e) {
  std::string s(e.LengthOfCString() + 1, '\0');
  Standard_PCharacter p = s.data();
  int n = e.ToUTF8CString(p);
  s.resize(n);
  return s;
}

std::string labelName(const TDF_Label& L) {
  Handle(TDataStd_Name) n;
  if (L.IsNull() || !L.FindAttribute(TDataStd_Name::GetID(), n)) return {};
  std::string s = trim(utf8(n->Get()));
  // OCCT names unnamed products "Open CASCADE STEP translator <ver> <k>": not a user name
  if (s.rfind("Open CASCADE STEP translator", 0) == 0 || s.rfind("Open CASCADE", 0) == 0 && s.find("translator") != std::string::npos)
    return {};
  return s;
}

std::string hexOf(const Quantity_Color& c) {
  Standard_Real r, g, b;
  c.Values(r, g, b, Quantity_TOC_sRGB);
  auto cl = [](double v) { return std::max(0, std::min(255, (int)std::lround(v * 255.0))); };
  char buf[8];
  std::snprintf(buf, sizeof(buf), "#%02x%02x%02x", cl(r), cl(g), cl(b));
  return buf;
}

std::string colorOf(const Handle(XCAFDoc_ColorTool)& ct, const TDF_Label& L) {
  Quantity_Color q;
  if (ct.IsNull() || L.IsNull()) return {};
  if (ct->GetColor(L, XCAFDoc_ColorSurf, q) || ct->GetColor(L, XCAFDoc_ColorGen, q)) return hexOf(q);
  return {};
}

// Silences OCCT's transfer statistics on stdout (the runner prints JSON there) for the scope.
struct QuietOcct {
  std::vector<std::pair<Handle(Message_Printer), Message_Gravity>> saved;
  QuietOcct() {
    const Message_SequenceOfPrinters& ps = Message::DefaultMessenger()->Printers();
    for (int i = 1; i <= ps.Length(); ++i) {
      saved.emplace_back(ps(i), ps(i)->GetTraceLevel());
      ps(i)->SetTraceLevel(Message_Fail);
    }
  }
  ~QuietOcct() {
    for (auto& [p, g] : saved) p->SetTraceLevel(g);
  }
};

long long mtimeOf(const fs::path& p) {
  std::error_code ec;
  auto t = fs::last_write_time(p, ec);
  return ec ? 0 : (long long)t.time_since_epoch().count();
}

std::vector<std::string> splitLines(const std::string& s) {
  std::vector<std::string> out;
  std::istringstream is(s);
  std::string l;
  while (std::getline(is, l))
    if (!trim(l).empty()) out.push_back(trim(l));
  return out;
}

void finishNames(Data& d);

void readUnits(STEPControl_Reader& r, Data& d) {
  try {
    TColStd_SequenceOfAsciiString len, ang, sol;
    r.FileUnits(len, ang, sol);
    if (len.Length() > 0) {
      d.fileUnit = len.Value(1).ToCString();
      const double mm = unitToMm(d.fileUnit);
      if (mm > 0) d.fileUnitMm = mm;
    }
  } catch (...) {
  }
}

// No XDE structure (e.g. loose ADVANCED_FACE roots without product / shape representation): plain transfer; face
// names straight from the named representation items (ADVANCED_FACE('inlet', …)).
void readPlain(const std::string& path, Data& d) {
  STEPControl_Reader r;
  if (r.ReadFile(path.c_str()) != IFSelect_RetDone) throw std::runtime_error("STEP dosyası okunamadı (geçerli bir STEP değil?): " + path);
  readUnits(r, d);
  if (r.TransferRoots() <= 0) {
    // no recognised root (no shape representation): transfer the faces themselves
    Handle(Interface_InterfaceModel) model = r.Model();
    for (int i = 1; !model.IsNull() && i <= model->NbEntities(); ++i)
      if (model->Value(i)->IsKind(STANDARD_TYPE(StepShape_Face))) r.TransferEntity(model->Value(i));
    if (r.NbShapes() <= 0) throw std::runtime_error("STEP dosyasında aktarılabilir şekil yok: " + path);
  }
  TopoDS_Shape s = r.OneShape();
  if (s.IsNull()) throw std::runtime_error("STEP dosyası boş şekil verdi: " + path);
  d.parts.push_back({"", s});
  try {
    Handle(XSControl_TransferReader) trd = r.WS()->TransferReader();
    Handle(Transfer_TransientProcess) tp = trd.IsNull() ? Handle(Transfer_TransientProcess)() : trd->TransientProcess();
    Handle(Interface_InterfaceModel) model = r.Model();
    if (tp.IsNull() || model.IsNull()) return;
    for (int i = 1; i <= model->NbEntities(); ++i) {
      Handle(StepRepr_RepresentationItem) ri = Handle(StepRepr_RepresentationItem)::DownCast(model->Value(i));
      if (ri.IsNull() || ri->Name().IsNull() || ri->Name()->Length() == 0) continue;
      TopoDS_Shape sh = TransferBRep::ShapeResult(tp, ri);
      if (sh.IsNull() || sh.ShapeType() != TopAbs_FACE) continue;
      d.faces[sh.TShape().get()].name = trim(ri->Name()->ToCString());
    }
  } catch (...) {
  }
}

std::shared_ptr<Data> readUncached(const std::string& path) {
  auto d = std::make_shared<Data>();
  d->path = path;
  Handle(TDocStd_Document) xd;
  XCAFApp_Application::GetApplication()->NewDocument("MDTV-XCAF", xd);
  struct Closer {
    Handle(TDocStd_Document)& d;
    ~Closer() {
      try { XCAFApp_Application::GetApplication()->Close(d); } catch (...) {}
    }
  } closer{xd};
  // the document works in mm whatever the file declares (OCCT >= 7.6; 7.8+ readers convert to the document unit)
  XCAFDoc_DocumentTool::SetLengthUnit(xd, 0.001);
  QuietOcct quiet;
  STEPCAFControl_Reader rd;   // constructing the reader registers the XDE static parameters set below
  Interface_Static::SetIVal("read.stepcaf.subshapes.name", 1);
  rd.SetNameMode(Standard_True);
  rd.SetColorMode(Standard_True);
  rd.SetLayerMode(Standard_False);
  rd.SetPropsMode(Standard_False);
  if (rd.ReadFile(path.c_str()) != IFSelect_RetDone) throw std::runtime_error("STEP dosyası okunamadı (geçerli bir STEP değil?): " + path);
  readUnits(rd.ChangeReader(), *d);
  if (!rd.Transfer(xd)) {   // no XDE structure: plain reader
    d->faces.clear();
    d->fileUnit.clear();
    d->fileUnitMm = 1.0;
    readPlain(path, *d);
    finishNames(*d);
    return d;
  }
  Handle(XCAFDoc_ShapeTool) st = XCAFDoc_DocumentTool::ShapeTool(xd->Main());
  Handle(XCAFDoc_ColorTool) ct = XCAFDoc_DocumentTool::ColorTool(xd->Main());
  TDF_LabelSequence fr;
  st->GetFreeShapes(fr);
  std::function<void(const TDF_Label&, const TopLoc_Location&, const std::string&, int)> walk =
      [&](const TDF_Label& L, const TopLoc_Location& loc, const std::string& inst, int depth) {
        if (depth > 64) return;
        if (XCAFDoc_ShapeTool::IsAssembly(L)) {
          TDF_LabelSequence comps;
          XCAFDoc_ShapeTool::GetComponents(L, comps);
          for (int i = 1; i <= comps.Length(); ++i) {
            TDF_Label ref;
            if (!XCAFDoc_ShapeTool::GetReferredShape(comps(i), ref)) continue;
            const std::string n = !labelName(ref).empty() ? labelName(ref) : labelName(comps(i));
            walk(ref, loc * XCAFDoc_ShapeTool::GetLocation(comps(i)), n, depth + 1);
          }
          return;
        }
        TDF_Label ref;
        if (XCAFDoc_ShapeTool::IsReference(L) && XCAFDoc_ShapeTool::GetReferredShape(L, ref)) {
          walk(ref, loc * XCAFDoc_ShapeTool::GetLocation(L), inst, depth + 1);
          return;
        }
        TopoDS_Shape s = XCAFDoc_ShapeTool::GetShape(L);
        if (s.IsNull()) return;
        Part p;
        p.name = !labelName(L).empty() ? labelName(L) : inst;
        p.shape = loc.IsIdentity() ? s : s.Moved(loc);
        // a part that is a single face (loose faces written one per product / shape): the face takes its name
        {
          TopTools_IndexedMapOfShape one;
          TopExp::MapShapes(s, TopAbs_FACE, one);
          if (one.Extent() == 1 && !p.name.empty()) {
            FaceAttr& a = d->faces[one(1).TShape().get()];
            if (a.name.empty()) a.name = p.name;
          }
        }
        TDF_LabelSequence subs;
        st->GetSubShapes(L, subs);
        for (int i = 1; i <= subs.Length(); ++i) {
          TopoDS_Shape ss = XCAFDoc_ShapeTool::GetShape(subs(i));
          if (ss.IsNull()) continue;
          const std::string n = labelName(subs(i));
          if (ss.ShapeType() == TopAbs_FACE) {
            FaceAttr& a = d->faces[ss.TShape().get()];
            if (!n.empty()) a.name = n;
            const std::string c = colorOf(ct, subs(i));
            if (!c.empty()) a.color = c;
          } else if (ss.ShapeType() == TopAbs_SOLID && !n.empty()) {
            d->solids[ss.TShape().get()] = n;
          }
        }
        // whole-part colour applies to its faces without an own colour
        const std::string pc = colorOf(ct, L);
        if (!pc.empty()) {
          TopTools_IndexedMapOfShape fm;
          TopExp::MapShapes(s, TopAbs_FACE, fm);
          for (int i = 1; i <= fm.Extent(); ++i) {
            FaceAttr& a = d->faces[fm(i).TShape().get()];
            if (a.color.empty()) a.color = pc;
          }
        }
        d->parts.push_back(std::move(p));
      };
  for (int i = 1; i <= fr.Length(); ++i) walk(fr(i), TopLoc_Location(), labelName(fr(i)), 0);
  if (d->parts.empty()) {   // no XDE structure: plain transfer
    d->faces.clear();
    d->fileUnit.clear();
    d->fileUnitMm = 1.0;
    readPlain(path, *d);
  }
  finishNames(*d);
  return d;
}

// canonical face order (parts in order, TopExp::MapShapes per part) -> STEP names, unique labels
void finishNames(Data& dd) {
  Data* d = &dd;
  std::set<std::string> usedLabels;
  for (const auto& p : d->parts) {
    TopTools_IndexedMapOfShape fm;
    TopExp::MapShapes(p.shape, TopAbs_FACE, fm);
    for (int i = 1; i <= fm.Extent(); ++i) {
      ++d->faceCount;
      auto it = d->faces.find(fm(i).TShape().get());
      if (it == d->faces.end() || it->second.name.empty()) continue;
      ++d->namedFaceCount;
      const std::string& n = it->second.name;
      if (d->labels.count(n)) continue;
      std::string lab = labelOf(n), cand = lab;
      for (int k = 2; usedLabels.count(cand); ++k) cand = lab + "_" + std::to_string(k);
      usedLabels.insert(cand);
      d->labels[n] = cand;
      d->names.push_back(n);
    }
  }
}

} // namespace

double unitToMm(const std::string& unit0) {
  const std::string u = upper(trim(unit0));
  if (u.empty()) return 0;
  if (u == "MM" || u == "MILLIMETRE" || u == "MILLIMETER" || u == "MILLIMETRES") return 1;
  if (u == "CM" || u == "CENTIMETRE" || u == "CENTIMETER") return 10;
  if (u == "M" || u == "METRE" || u == "METER" || u == "METRES") return 1000;
  if (u == "IN" || u == "INCH" || u == "INCHES" || u == "\"") return 25.4;
  if (u == "FT" || u == "FOOT" || u == "FEET") return 304.8;
  if (u == "UM" || u == "MICROMETRE" || u == "MICROMETER" || u == "MICRON") return 0.001;
  if (u == "KM" || u == "KILOMETRE" || u == "KILOMETER") return 1e6;
  if (u.find("MILLI") != std::string::npos) return 1;
  if (u.find("CENTI") != std::string::npos) return 10;
  if (u.find("MICRO") != std::string::npos) return 0.001;
  if (u.find("KILO") != std::string::npos) return 1e6;
  if (u.find("INCH") != std::string::npos) return 25.4;
  if (u.find("FOOT") != std::string::npos || u.find("FEET") != std::string::npos) return 304.8;
  if (u.find("METRE") != std::string::npos || u.find("METER") != std::string::npos) return 1000;
  return 0;
}

std::string labelOf(const std::string& s) {
  std::string o;
  for (char ch : s) {
    const unsigned char u = (unsigned char)ch;
    o += (u < 0x80 && (std::isalnum(u) || ch == '_' || ch == '-')) ? ch : '_';
  }
  return o.empty() ? std::string("face") : o;
}

std::shared_ptr<const Data> read(const std::string& path) {
  const fs::path p = fs::u8path(path);
  std::error_code ec;
  const auto size = fs::file_size(p, ec);
  if (ec) throw std::runtime_error("STEP dosyası bulunamadı: " + path);
  const long long mt = mtimeOf(p);
  {
    std::lock_guard<std::mutex> lk(gMutex);
    auto it = gCache.find(path);
    if (it != gCache.end() && it->second.size == size && it->second.mtime == mt) return it->second.data;
  }
  std::shared_ptr<Data> d;
  try {
    d = readUncached(path);
  } catch (const Standard_Failure& e) {
    throw std::runtime_error("STEP okuma hatası (" + path + "): " + (e.GetMessageString() ? e.GetMessageString() : "OCCT"));
  }
  d->size = size;
  d->mtime = mt;
  d->hash = importfile::fileHash(path);
  std::lock_guard<std::mutex> lk(gMutex);
  if (gCache.size() >= 8) gCache.clear();
  gCache[path] = CacheEntry{size, mt, d};
  return d;
}

void clearCache() {
  std::lock_guard<std::mutex> lk(gMutex);
  gCache.clear();
}

std::string resolvePath(const Feature& f, const std::string& baseDir) {
  if (trim(f.prop("path")).empty() && trim(f.prop("embedded")).empty())
    throw std::runtime_error("STEP dosyası seçilmemiş ('path' boş)");
  std::vector<std::string> tried;
  const std::string p = importfile::resolve(f, baseDir, &tried);
  if (!p.empty()) return p;
  std::string m = "STEP dosyası bulunamadı: " + f.prop("path");
  if (!tried.empty()) {
    m += " (aranan:";
    for (size_t i = 0; i < tried.size(); ++i) m += (i ? ", " : " ") + tried[i];
    m += ")";
  }
  if (!trim(f.prop("embedded")).empty()) {
    std::string err;
    importfile::materialize(f, &err);
    if (!err.empty()) m += "; gömülü kopya: " + err;
  }
  throw std::runtime_error(m);
}

// ------------------------------------------------------------------------------------------------ selections
bool syncSelections(Document& doc, std::vector<std::string>* log) {
  auto say = [&](const std::string& s) {
    if (log) log->push_back(s);
  };
  bool changed = false;
  ParamValues vals;
  try {
    vals = doc.evaluateParams();
  } catch (const std::exception& e) {
    say(std::string("STEP adları: parametreler değerlendirilemedi: ") + e.what());
    return false;
  }
  for (size_t i = 0; i < doc.features.size(); ++i) {
    const Feature f = doc.features[i];   // copy: doc changes below
    if (f.type != FeatureType::ImportStep || f.suppressed) continue;
    const bool wantNs = f.prop("namedSelections", "1") != "0";
    std::shared_ptr<const Data> d;
    try {
      d = read(resolvePath(f, doc.baseDir));
    } catch (const std::exception& e) {
      say(f.id + ": " + e.what());
      continue;
    }
    const std::string marker = "STEP: " + f.id;
    auto marked = [&](const std::string& stepNm) -> NamedSelection* {
      for (auto& s : doc.namedSelections)
        if (s.description == marker && (sameSelectionName(s.name, stepNm) || sameSelectionName(s.name, stepName(stepNm))))
          return &s;
      return nullptr;
    };
    std::vector<std::string> done = splitLines(f.prop("nsDone"));
    std::set<std::string> doneSet(done.begin(), done.end());
    // faces per STEP name / any colour?
    std::map<std::string, int> count;
    bool anyColor = false;
    for (const auto& p : d->parts) {
      TopTools_IndexedMapOfShape fm;
      TopExp::MapShapes(p.shape, TopAbs_FACE, fm);
      for (int k = 1; k <= fm.Extent(); ++k) {
        auto it = d->faces.find(fm(k).TShape().get());
        if (it == d->faces.end()) continue;
        if (!it->second.name.empty()) count[it->second.name]++;
        if (!it->second.color.empty()) anyColor = true;
      }
    }
    bool need = false;
    if (wantNs)
      for (const auto& n : d->names) {
        const NamedSelection* s = marked(n);
        if (!doneSet.count(n) || (s && (int)s->members.size() < count[n])) need = true;
      }
    const bool needColors = anyColor && f.prop("colorsHash") != d->hash;
    if (!need && !needColors) continue;
    ModelResult r = regenerate(doc, vals, (int)i);
    bool ok = false;
    for (const auto& stt : r.status)
      if (stt.featureId == f.id) ok = stt.ok;
    if (!ok) {
      say(f.id + ": içe aktarma üretilemedi; STEP adları seçimlere aktarılmadı");
      continue;
    }
    // current persistent names created by the feature, by label
    const std::string pre = f.id + ".";
    auto facesOfLabel = [&](const std::string& label) {
      std::vector<std::string> out;
      const std::string lp = pre + label + ".";
      for (const auto& [n, face] : r.faces) {
        if (n.compare(0, lp.size(), lp) != 0) continue;
        size_t j = lp.size();
        size_t k = j;
        while (k < n.size() && std::isdigit((unsigned char)n[k])) ++k;
        if (k == j || (k < n.size() && n[k] != ':')) continue;   // "<label>.<n>" or a split piece "<label>.<n>:m"
        out.push_back(n);
      }
      return out;
    };
    std::map<std::string, std::string> firstColor;
    for (const auto& p : d->parts) {
      TopTools_IndexedMapOfShape fm;
      TopExp::MapShapes(p.shape, TopAbs_FACE, fm);
      for (int k = 1; k <= fm.Extent(); ++k) {
        auto it = d->faces.find(fm(k).TShape().get());
        if (it != d->faces.end() && !it->second.name.empty() && !it->second.color.empty())
          firstColor.emplace(it->second.name, it->second.color);
      }
    }
    if (wantNs) {
      for (const auto& n : d->names) {
        const auto lab = d->labels.find(n);
        if (lab == d->labels.end()) continue;
        const auto faces = facesOfLabel(lab->second);
        if (faces.empty()) continue;
        std::vector<ns::Ref> refs;
        for (const auto& fn : faces) refs.push_back(ns::face(fn));
        std::string err;
        if (NamedSelection* s = marked(n)) {
          const size_t before = s->members.size();
          const std::string sname = s->name;
          if (ns::addMembers(doc, sname, refs, r, (int)i, &err)) {
            const NamedSelection* s2 = doc.namedSelection(sname);
            if (s2 && s2->members.size() != before) {
              changed = true;
              say(f.id + ": '" + sname + "' seçimine " + std::to_string(s2->members.size() - before) + " yüz eklendi");
            }
          } else {
            say(f.id + ": '" + sname + "': " + err);
          }
          if (!doneSet.count(n)) {
            doneSet.insert(n);
            done.push_back(n);
            changed = true;
          }
          continue;
        }
        if (doneSet.count(n)) continue;   // converted before, deleted by the user
        std::string nm = n;
        if (!isValidSelectionName(nm)) nm = stepName(n);
        if (doc.namedSelection(nm)) {     // a user selection has this name: keep it, use another
          const std::string b = nm;
          for (int k = 2; doc.namedSelection(nm); ++k) nm = b + "_" + std::to_string(k);
        }
        auto fc = firstColor.find(n);
        std::string color = fc == firstColor.end() ? std::string() : fc->second;
        if (ns::create(doc, nm, refs, r, (int)i, &err, nullptr, color, marker)) {
          changed = true;
          say(f.id + ": STEP yüz adı '" + n + "' -> adlandırılmış seçim '" + nm + "' (" + std::to_string(refs.size()) +
              " yüz)");
        } else {
          say(f.id + ": '" + n + "' seçime dönüştürülemedi: " + err);
          continue;
        }
        doneSet.insert(n);
        done.push_back(n);
      }
      std::string joined;
      for (const auto& n : done) joined += (joined.empty() ? "" : "\n") + n;
      if (Feature* ff = doc.feature(f.id)) {
        if (joined.empty()) ff->props.erase("nsDone");
        else ff->props["nsDone"] = joined;
      }
    }
    if (needColors) {   // STEP face colours -> view colours (face members), once per file content
      std::map<std::string, std::vector<std::string>> byColor;   // "#rrggbb" -> face names
      std::map<std::string, int> occ;
      int idx = 0;
      for (const auto& p : d->parts) {
        TopTools_IndexedMapOfShape fm;
        TopExp::MapShapes(p.shape, TopAbs_FACE, fm);
        for (int k = 1; k <= fm.Extent(); ++k, ++idx) {
          auto it = d->faces.find(fm(k).TShape().get());
          std::string nm;
          if (it != d->faces.end() && !it->second.name.empty()) {
            const std::string& lab = d->labels.at(it->second.name);
            nm = pre + lab + "." + std::to_string(occ[lab]++);
          } else {
            nm = pre + "f" + std::to_string(idx);
          }
          if (it == d->faces.end() || it->second.color.empty()) continue;
          // the face may have been split (sewing / healing): every piece
          for (const auto& [cur, face] : r.faces)
            if (cur == nm || cur.rfind(nm + ":", 0) == 0) byColor[normalizeColor(it->second.color)].push_back(cur);
        }
      }
      int added = 0;
      for (auto& [hex, names] : byColor) {
        if (hex.empty()) continue;
        NamedSelection* grp = nullptr;
        for (auto& g : doc.view.colors)
          if (g.color == hex) grp = &g;
        if (!grp) {
          NamedSelection g;
          g.name = "Renk " + hex;
          g.id = "view.color." + hex;
          g.color = hex;
          doc.view.colors.push_back(std::move(g));
          grp = &doc.view.colors.back();
        }
        for (const auto& fn : names) {
          bool dup = false;
          for (const auto& m : grp->members) dup |= m.kind == NsMemberKind::Face && m.ref == fn;
          if (dup) continue;
          NamedSelectionMember m;
          if (!captureMember(r, NsMemberKind::Face, fn, m)) continue;
          grp->members.push_back(std::move(m));
          ++added;
        }
      }
      doc.view.colors.erase(std::remove_if(doc.view.colors.begin(), doc.view.colors.end(),
                                           [](const NamedSelection& g) { return g.members.empty(); }),
                            doc.view.colors.end());
      if (Feature* ff = doc.feature(f.id)) ff->props["colorsHash"] = d->hash;
      changed = true;
      if (added) say(f.id + ": " + std::to_string(added) + " yüzün STEP rengi görünüm rengine aktarıldı");
    }
  }
  return changed;
}

} // namespace pc::model::importstep
