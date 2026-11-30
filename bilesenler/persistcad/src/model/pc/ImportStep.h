#pragma once
// PersistCAD model — ImportStep feature ("STEP İçe Aktar"; property schema in pc/Feature.h).
//
// The STEP file is read with STEPCAFControl_Reader (XDE): product / solid names, face names (XCAF sub-shape
// names = ADVANCED_FACE('inlet', …) written by persistCAD, the Workbench swirler bridge, SpaceClaim, …) and face
// colours are kept. Reading is cached per process by path + size + mtime (a changed file is read again at the next
// regeneration). Regeneration (Regen.cpp doImportStep) names faces "<fid>.<label>.<n>" / "<fid>.f<i>";
// syncSelections() turns named STEP faces into named selections (kind face) whose members are those persistent
// references, so they follow the face through later features (split, trimmed, moved …) like any named selection.
// This header is the model module's own (not a frozen contract). No Qt.
#include "pc/Document.h"
#include "pc/Model.h"

#include <TopoDS_Shape.hxx>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace pc::model::importstep {

struct FaceAttr {
  std::string name;                    // STEP name (UTF-8, as in the file), "" if unnamed
  std::string color;                   // "#rrggbb" (surface colour), "" if none
};

struct Part {                          // one leaf shape of the XCAF tree (assembly locations applied)
  std::string name;                    // product / instance name ("" if none)
  TopoDS_Shape shape;
};

struct Data {
  std::string path;                    // file read (UTF-8)
  std::string hash;                    // pc::importfile::fileHash (16 hex)
  long long mtime = 0;
  unsigned long long size = 0;
  std::string fileUnit;                // length unit declared in the file ("MILLIMETRE", "METRE", "INCH", …; "" unknown)
  double fileUnitMm = 1.0;             // 1 file unit in mm (OCCT already converted the geometry to mm)
  std::vector<Part> parts;
  std::map<const void*, FaceAttr> faces;      // face TShape -> name / colour
  std::map<const void*, std::string> solids;  // solid TShape -> name (XCAF sub-shape names of solids)
  std::map<std::string, std::string> labels;  // STEP face name -> unique persistent-name label (labelMap)
  std::vector<std::string> names;              // STEP face names, first-appearance order (file face order)
  int faceCount = 0;
  int namedFaceCount = 0;
};

// Reads (or returns the cached) content of a STEP file. Throws std::runtime_error (Turkish message).
std::shared_ptr<const Data> read(const std::string& path);

// The file of feature `f` (pc::importfile::resolve). Throws std::runtime_error with a clear message
// ("STEP dosyası bulunamadı: …") when it does not exist.
std::string resolvePath(const Feature& f, const std::string& baseDir);

// "mm" "cm" "m" "in" "ft" (and the STEP names MILLIMETRE, METRE, INCH, FOOT, CENTIMETRE) -> mm per unit; 0 if unknown.
double unitToMm(const std::string& unit);

// Persistent-name label of a STEP face name: characters outside [A-Za-z0-9_-] (and non-ASCII) -> '_'.
std::string labelOf(const std::string& stepName);

// Drop the read cache (tests; "STEP'i yeniden yükle").
void clearCache();

// Named STEP faces -> named selections (kind face) for every active ImportStep feature with namedSelections != 0.
//   * a STEP name not yet converted (not in the feature's `nsDone`) creates the selection <name> (name made valid /
//     unique if needed), colour = STEP face colour, description "STEP: <fid>"; the name is added to `nsDone`;
//   * an existing selection created this way gets the faces of that name that it does not reference yet (the file
//     changed);
//   * a selection the user deleted is not created again (its name stays in `nsDone`).
// Faces are captured on a regeneration that stops after the ImportStep feature, so the references are the original
// "<fid>.<label>.<n>" names even when later features split or cut those faces. Never throws.
// Returns true if `doc` changed; *log receives one Turkish line per action / problem.
bool syncSelections(Document& doc, std::vector<std::string>* log = nullptr);

} // namespace pc::model::importstep
