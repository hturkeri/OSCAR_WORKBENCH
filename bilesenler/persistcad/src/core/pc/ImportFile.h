#pragma once
// PersistCAD core — file references of ImportStep features ("STEP İçe Aktar", pc/Feature.h): path resolution
// (relative to the document folder / absolute / last known absolute path / embedded copy), rebasing relative paths
// when a document is saved to another folder, and embedding the referenced files into app packages.
// Pure C++17 + std::filesystem (no OCCT, no Qt). Paths are UTF-8.
#include "pc/Document.h"
#include <string>
#include <vector>

namespace pc::importfile {

// The file an ImportStep feature reads, in this order:
//   1. `embedded` (base64 content, app packages) -> materialised once into a temp cache file (by content hash)
//   2. `path` absolute and existing
//   3. `path` relative: <baseDir>/<path> (baseDir = Document::baseDir)
//   4. `absPath` (last known absolute path)
//   5. `path` relative to the current working directory
// Returns "" when no candidate exists; `tried` (optional) receives the candidates in order.
std::string resolve(const Feature& f, const std::string& baseDir, std::vector<std::string>* tried = nullptr);

// Best absolute path of the reference (existing candidate, else <baseDir>/<path>, else absPath, else path).
std::string absoluteOf(const Feature& f, const std::string& baseDir);

// `path` as it should be stored for a document in `docDir`: relative (generic '/' separators) when
// relative=1 (default) and a relative path exists (same drive), absolute otherwise.
std::string storedPath(const std::string& absPath, const std::string& docDir, bool relative);

// Rewrites `path` / `absPath` of every ImportStep feature for a document that is saved into `newDir`
// (relative=1 -> relative to newDir). Embedded copies are dropped only by unembed(). Returns true if `d` changed.
bool rebase(Document& d, const std::string& newDir);

// Embeds the content of every referenced file (props `embedded` = base64, `embeddedName` = file name).
// Features whose file cannot be read keep their path and are listed in *missing (not an error).
// Returns the number of embedded files.
int embed(Document& d, std::vector<std::string>* missing = nullptr);

// Removes embedded copies (props `embedded`, `embeddedName`). Returns true if `d` changed.
bool unembed(Document& d);

// Writes the embedded copy of `f` to <temp>/persistcad_import/<hash>/<embeddedName> (once) and returns its path;
// "" (+ *err) on failure or when `f` has no embedded copy.
std::string materialize(const Feature& f, std::string* err = nullptr);

std::string base64Encode(const std::string& bytes);
bool base64Decode(const std::string& text, std::string& out);   // ignores white space; false on invalid input
// FNV-1a 64 of the file content as 16 hex digits ("" if unreadable) — change detection ("sha" in the UI).
std::string fileHash(const std::string& path);
std::string bytesHash(const std::string& bytes);

} // namespace pc::importfile
