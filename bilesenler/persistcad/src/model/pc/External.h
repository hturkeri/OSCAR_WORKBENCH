#pragma once
// PersistCAD model — External feature ("Bağlı gövde", docs/OSCARCAD_SOZLESME.md §3 of designLoop).
//
// The geometry of an External feature is produced by an OUTSIDE program (e.g. designLoop's `cad-build`):
//   props: generator = JSON array text (argv), cwd, params = comma separated parameter names, bodyName,
//          cacheDir, timeout (seconds, expression), mfg (0|1, default 0 = reference body for pc_mfg).
//   1. values of `params` -> {"values": {...}} written to cacheDir/<key>.in.json
//      key = 16 hex FNV-1a 64 of the sorted "name=%.12g\n" text of the values.
//   2. cacheDir/<key>.step + <key>.json exist -> generator is NOT called (cache hit).
//   3. otherwise argv + ["--in", <in.json>, "--out", <key>.step] runs in `cwd` with a timeout, no window
//      (Windows: CreateProcessW + CREATE_NO_WINDOW; POSIX: fork/exec). stdout/stderr -> cacheDir/<key>.log.
//   4. side file <key>.json: {"ok": bool, "errors": [], "warnings": [], "faces": ["wall", ...]}.
//   5. the STEP becomes body `bodyName` (several solids: "<bodyName>:k", the split-body rule). Face names:
//      "<fid>.<faces[i]>.<n>" (n = 0-based occurrence of that label, i = TopExp_Explorer(FACE) order of the
//      STEP shape) or "<fid>.f<i>" without labels.
// This header is the model module's own (not a frozen contract). No Qt.
#include "pc/Feature.h"
#include "pc/Parameter.h"
#include <TopoDS_Shape.hxx>
#include <functional>
#include <map>
#include <string>
#include <vector>

namespace pc::model::external {

struct Spec {
  std::vector<std::string> argv;       // generator
  std::string cwd;
  std::vector<std::string> params;
  std::string bodyName;
  std::string cacheDir;                // absolute (relative props are resolved against cwd)
  double timeout = 180;                // seconds
};

// Parse / validate the props of an External feature. Throws std::runtime_error (Turkish message).
Spec parseSpec(const Feature& f, const ParamValues& values);

// Values sent to the generator (only `spec.params`); throws if a name has no value.
std::map<std::string, double> inputValues(const Spec& s, const ParamValues& values);
std::string cacheKey(const std::map<std::string, double>& values);

struct Generated {
  std::string key, inPath, stepPath, jsonPath, logPath;
  bool cached = false;                 // generator not called
  double seconds = 0;                  // generator wall time (0 on a cache hit)
  bool ok = false;
  std::vector<std::string> errors, warnings, faces;
};

// Steps 1-4. force = ignore (and overwrite) the cache. Throws std::runtime_error when the generator cannot be
// run, times out, or leaves no readable side file. ok=false is NOT thrown (the caller decides).
Generated generate(const std::string& featureId, const Spec& s, const ParamValues& values, bool force = false);

// Read a STEP file (memory cache keyed by path + size + mtime). Throws std::runtime_error.
TopoDS_Shape readStep(const std::string& path);

// "Yeniden üret (önbelleği yok say)": delete the cached files of the feature's CURRENT values (and the memory
// cache) so that the next regeneration calls the generator. Returns true if something was removed.
bool invalidate(const Feature& f, const ParamValues& values);

// Progress of a generator run (not reported for cache hits). Called on the regenerating thread.
struct Progress {
  std::string featureId;
  bool started = false;                // true: about to run; false: finished
  bool ok = false;                     // finished: process exited normally
  double seconds = 0;
};
void setProgressCallback(std::function<void(const Progress&)> cb);

// Number of generator processes started by this process (tests / diagnostics).
int generatorRuns();

// Low level: run argv in cwd, stdout+stderr appended to logPath (may be empty), wait at most timeoutSec.
struct ProcessResult {
  bool started = false;
  bool timedOut = false;
  int exitCode = -1;
  std::string error;
};
ProcessResult runProcess(const std::vector<std::string>& argv, const std::string& cwd, double timeoutSec,
                         const std::string& logPath);

} // namespace pc::model::external
