// pm_tanihost.hpp - glue of pm_tani.hpp: fills its input from the final PolyMesh and writes the diagnosis files in
// WRITE (after the mesh files; the mesh itself is only read).  Included by polyMesher.cpp after the types it uses
// (PolyMesh, Config, Quality, checkQuality, faceGeom, cellFacesAscending).  Notes: docs/tani_ciktilari.md.
#pragma once
#include "pm_tani.hpp"

// Layer number / column id per cell in the numbering of the written mesh.  layer0 / column0 are BlJoin::cellLayer /
// cellColumn (numbering before the final renumbering), newIdx the permutation of renumberCells (empty: none).
// false (and both outputs empty) when the arrays do not describe this mesh (sizes, or not the cells of cellIsBl).
static bool taniLayersFinal(const std::vector<int>& layer0, const std::vector<int>& column0, const std::vector<int>& newIdx,
                            const std::vector<char>& cellIsBl, int nCells, std::vector<int>& layer, std::vector<int>& column)
{
    layer.clear(), column.clear();
    if (int(layer0.size()) != nCells || int(column0.size()) != nCells || int(cellIsBl.size()) != nCells) return false;
    if (!newIdx.empty() && int(newIdx.size()) != nCells) return false;
    layer.assign(size_t(nCells), 0), column.assign(size_t(nCells), -1);
    for (int c = 0; c < nCells; ++c)
    {
        const int d = newIdx.empty() ? c : newIdx[size_t(c)];
        if (d < 0 || d >= nCells || (layer0[size_t(c)] > 0) != (cellIsBl[size_t(d)] != 0))
        {
            layer.clear(), column.clear();
            return false;
        }
        layer[size_t(d)] = layer0[size_t(c)], column[size_t(d)] = layer0[size_t(c)] > 0 ? column0[size_t(c)] : -1;
    }
    return true;
}

// Writes the sets, polymesher_tani.json and (sw.fields) the 0/ fields of the final mesh; removes the files an
// earlier run left here that this run does not write (only files carrying pmtani::kMarker).  qLog / oqBelowLog: the
// counts printed by CHECK; oqCell: orthogonal quality per cell of the final mesh (may be empty); layer / column:
// taniLayersFinal (may be null).  Returns the JSON path when it was written, "" otherwise.
static std::string taniWrite(const PolyMesh& mesh, const Config& cfg, const pmtani::Switch& sw, const Quality& qLog, long oqBelowLog,
                             const std::vector<double>& oqCell, const std::vector<char>& cellIsBl, const std::vector<int>* layer,
                             const std::vector<int>* column, const char* program)
{
    namespace fs = std::filesystem;
    if (sw.mode == pmtani::Off || cfg.foamCase.empty()) return "";
    ScopedTimer timer_("WRITE: tani (sets, fields, json)");
    const fs::path caseDir(cfg.foamCase), setsDir = caseDir / "constant" / "polyMesh" / "sets", zeroDir = caseDir / "0";
    const fs::path jsonFile = caseDir / "polymesher_tani.json";
    const bool write = pmtani::wanted(sw, qLog.nBadCells, qLog.nNonOrtho, qLog.nSkew, oqBelowLog);
    const char* const fieldNames[3] = {"katmanNo", "sutunNo", "taniKodu"};
    const bool haveLayers = layer && column && int(layer->size()) == mesh.nCells && int(column->size()) == mesh.nCells;
    std::error_code ec;
    if (!write && !sw.fields)
    {
        // nothing to write: no file of an earlier run may describe this mesh
        for (int s = 0; s < pmtani::nCellSets; ++s) pmtani::removeStale(setsDir / pmtani::cellSetName(s));
        for (int s = 0; s < pmtani::nFaceSets; ++s) pmtani::removeStale(setsDir / pmtani::faceSetName(s));
        for (const char* n : fieldNames) pmtani::removeStale(zeroDir / n);
        pmtani::removeStale(jsonFile);
        fs::remove(setsDir, ec), fs::remove(zeroDir, ec); // only when empty
        return "";
    }
    const int nC = mesh.nCells, nF = int(mesh.faces.size()), nI = mesh.nInternal();
    std::vector<double> ang, skew;
    const Quality q = checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness, &ang, &skew);
    pmtani::Input in;
    in.nCells = nC, in.nFaces = nF, in.nInternal = nI, in.owner = mesh.owner.data(), in.neigh = mesh.neigh.data();
    in.faceAng = ang.data(), in.faceSkew = skew.data(), in.badFace = q.badFace.data(), in.cellBad = q.bad.data();
    in.cellOq = int(oqCell.size()) == nC ? oqCell.data() : nullptr;
    in.cellLayer = haveLayers ? layer->data() : nullptr, in.cellColumn = haveLayers ? column->data() : nullptr;
    in.cellIsBl = int(cellIsBl.size()) == nC ? cellIsBl.data() : nullptr;
    in.maxNonOrtho = cfg.maxNonOrtho, in.maxSkew = cfg.maxSkewness, in.oqLimit = 0.1;
    const pmtani::Result r = pmtani::classify(in);
    const pmtani::LayerStats ls = pmtani::layerStats(in.cellLayer, in.cellColumn, nC);

    pmtani::JsonInfo info;
    info.program = program, info.mode = pmtani::modeName(sw.mode), info.scale = cfg.scale;
    info.logBadCells = qLog.nBadCells, info.logNonOrtho = qLog.nNonOrtho, info.logSkew = qLog.nSkew, info.logOqBelow = oqBelowLog;
    if (long(r.cells[pmtani::KotuHucreler].size()) != qLog.nBadCells || long(r.faces[pmtani::NonOrthoYuzler].size()) != qLog.nNonOrtho ||
        long(r.faces[pmtani::CarpikYuzler].size()) != qLog.nSkew)
    {
        info.notes.push_back("kume sayilari gunlukteki CHECK sayilarindan farkli (sinira cok yakin deger; kumeler yazilan agin yeniden olcumudur)");
        std::printf("[TANI] note: the sets were measured on the written mesh and differ from the CHECK counts (cells %zu / %d, faces above the "
                    "angle %zu / %d, above the skewness %zu / %d)\n", r.cells[pmtani::KotuHucreler].size(), qLog.nBadCells,
                    r.faces[pmtani::NonOrthoYuzler].size(), qLog.nNonOrtho, r.faces[pmtani::CarpikYuzler].size(), qLog.nSkew);
    }
    if (!in.cellOq) info.notes.push_back("ortogonal kalite dizisi yok: dusukOQHucreler yazilmadi");
    if (layer && !haveLayers) info.notes.push_back("katman / sutun dizileri yazilan agla eslesmedi: katmanNo / sutunNo yazilmadi");

    if (write)
    {
        fs::create_directories(setsDir);
        for (int s = 0; s < pmtani::nCellSets; ++s)
        {
            const fs::path p = setsDir / pmtani::cellSetName(s);
            if (r.cells[s].empty()) pmtani::removeStale(p);
            else pmtani::writeFile(p, pmtani::setText("cellSet", pmtani::cellSetName(s), r.cells[s]));
        }
        for (int s = 0; s < pmtani::nFaceSets; ++s)
        {
            const fs::path p = setsDir / pmtani::faceSetName(s);
            if (r.faces[s].empty()) pmtani::removeStale(p);
            else pmtani::writeFile(p, pmtani::setText("faceSet", pmtani::faceSetName(s), r.faces[s]));
        }
        fs::remove(setsDir, ec); // only when every set is empty
    }
    else
    {
        for (int s = 0; s < pmtani::nCellSets; ++s) pmtani::removeStale(setsDir / pmtani::cellSetName(s));
        for (int s = 0; s < pmtani::nFaceSets; ++s) pmtani::removeStale(setsDir / pmtani::faceSetName(s));
        pmtani::removeStale(jsonFile);
        fs::remove(setsDir, ec);
    }
    if (sw.fields)
    {
        fs::create_directories(zeroDir);
        std::vector<pmtani::PatchInfo> patches;
        for (const Patch& p : mesh.patches)
            patches.push_back({p.name, p.type == "inlet" || p.type == "outlet" ? "patch" : p.type, p.start, p.size});
        if (haveLayers)
        {
            pmtani::writeFile(zeroDir / "katmanNo", pmtani::fieldText("katmanNo", nC, in.owner, patches, [&](int c) { return long((*layer)[size_t(c)]); }));
            pmtani::writeFile(zeroDir / "sutunNo", pmtani::fieldText("sutunNo", nC, in.owner, patches, [&](int c) { return long((*column)[size_t(c)]); }));
            info.fields.push_back("0/katmanNo"), info.fields.push_back("0/sutunNo");
        }
        else pmtani::removeStale(zeroDir / "katmanNo"), pmtani::removeStale(zeroDir / "sutunNo");
        pmtani::writeFile(zeroDir / "taniKodu", pmtani::fieldText("taniKodu", nC, in.owner, patches, [&](int c) { return long(r.code[size_t(c)]); }));
        info.fields.push_back("0/taniKodu");
        std::printf("[TANI] alanlar %s/0:%s taniKodu (volScalarField; katman_hucre=%ld sutun=%ld en_buyuk_katman=%d tutarli=%s)\n", cfg.foamCase.c_str(),
                    haveLayers ? " katmanNo sutunNo" : "", ls.layerCells, ls.columns, ls.maxLayer, !ls.have ? "-" : ls.consistent ? "evet" : "hayir");
    }
    else
    {
        for (const char* n : fieldNames) pmtani::removeStale(zeroDir / n);
        fs::remove(zeroDir, ec);
    }
    if (!write) return "";

    // centre / bounding box of the listed cells and faces, in the units of the points file
    std::vector<int> cfS, cfL;
    cellFacesAscending(mesh, cfS, cfL);
    const double sc = cfg.scale;
    auto addPts = [&](int f, pmtani::Box& b, bool& any) {
        for (int v : mesh.faces[f])
        {
            const double x[3] = {sc * mesh.pts[v].x, sc * mesh.pts[v].y, sc * mesh.pts[v].z};
            for (int k = 0; k < 3; ++k) b.lo[k] = any ? std::min(b.lo[k], x[k]) : x[k], b.hi[k] = any ? std::max(b.hi[k], x[k]) : x[k];
            any = true;
        }
    };
    const pmtani::GeomFn faceBox = [&](int f) {
        pmtani::Box b;
        Vec3 C, S;
        faceGeom(mesh.pts, mesh.faces[f], C, S);
        b.c[0] = sc * C.x, b.c[1] = sc * C.y, b.c[2] = sc * C.z;
        bool any = false;
        addPts(f, b, any);
        return b;
    };
    const pmtani::GeomFn cellBox = [&](int c) {
        pmtani::Box b;
        const int b0 = cfS[size_t(c)], e0 = cfS[size_t(c) + 1];
        const int* row = cfL.data() + b0;
        std::vector<Vec3> fC(size_t(e0 - b0)), fS(size_t(e0 - b0));
        Vec3 est;
        bool any = false;
        for (int k = 0; k < e0 - b0; ++k) faceGeom(mesh.pts, mesh.faces[row[k]], fC[size_t(k)], fS[size_t(k)]), est = est + fC[size_t(k)], addPts(row[k], b, any);
        est = (1.0 / std::max(1, e0 - b0)) * est;
        // centroid from the face pyramids about the estimate (the form of checkQuality); the estimate when V <= 0
        double vol = 0;
        Vec3 cc;
        for (int k = 0; k < e0 - b0; ++k)
        {
            const double pv = cellFaceSign(mesh, row, k, c) * dot(fS[size_t(k)], fC[size_t(k)] - est) / 3.0;
            vol += pv, cc = cc + pv * (0.75 * fC[size_t(k)] + 0.25 * est);
        }
        const Vec3 cen = vol > 0 ? (1.0 / vol) * cc : est;
        b.c[0] = sc * cen.x, b.c[1] = sc * cen.y, b.c[2] = sc * cen.z;
        return b;
    };
    pmtani::writeFile(jsonFile, pmtani::jsonText(in, r, ls, info, cellBox, faceBox));
    std::string line;
    int nSets = 0;
    for (int s = 0; s < pmtani::nCellSets; ++s)
        if (!r.cells[s].empty()) line += std::string(" ") + pmtani::cellSetName(s) + "=" + std::to_string(r.cells[s].size()), nSets++;
    for (int s = 0; s < pmtani::nFaceSets; ++s)
        if (!r.faces[s].empty()) line += std::string(" ") + pmtani::faceSetName(s) + "=" + std::to_string(r.faces[s].size()), nSets++;
    std::printf("[TANI] kume=%d%s (constant/polyMesh/sets); kotuHucreler: katman %ld, gecis %ld, cekirdek %ld; ozet %s\n", nSets, line.c_str(),
                r.kindCount[pmtani::KotuHucreler][pmtani::Katman], r.kindCount[pmtani::KotuHucreler][pmtani::Gecis],
                r.kindCount[pmtani::KotuHucreler][pmtani::Cekirdek], jsonFile.string().c_str());
    return jsonFile.string();
}
