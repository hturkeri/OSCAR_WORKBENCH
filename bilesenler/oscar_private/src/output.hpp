// OSCAR Private — sonuç yazıcıları: VTK XML (polihedral .vtu, sınır .vtp), özet JSON, kalıntı geçmişi CSV.
#pragma once

#include <string>

#include "case.hpp"
#include "solver.hpp"

namespace oscar {

void ensureDir(const std::string& dir);
void writeVtu(const Solver& s, const CaseSpec& cs, const std::string& file);
void writeBoundaryVtp(const Solver& s, const CaseSpec& cs, const std::string& file);
void writeSummary(const Solver& s, const CaseSpec& cs, const std::string& file, int status, double seconds,
                  const std::vector<std::string>& warnings);
void writeHistory(const Solver& s, const std::string& file);
// hata durumunda: {"schema":"oscar-private-result/1","status":"error","message":...}
void writeErrorSummary(const std::string& file, const std::string& message);

}  // namespace oscar
