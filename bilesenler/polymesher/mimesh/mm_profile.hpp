// mimesh/mm_profile.hpp - pm::kern arayuzleri icin profil katmani (env MIMESH_PROFIL=<dosya>)
// mimesh/tools/profil_uret.py ile pm_kernel.hpp'den uretildi; elle degistirmeyin.
#pragma once
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <mutex>
#include "../pm_kernel.hpp"

namespace pm { namespace mimesh {
using kern::vectorpair;

struct ProfEntry { std::atomic<unsigned long long> calls{0}, ns{0}, items{0}; };
struct ProfTable
{
    std::map<std::string, ProfEntry> e;
    std::mutex mu;
    ProfEntry& at(const char* k) { std::lock_guard<std::mutex> l(mu); return e[k]; }
    void dump(const char* kernel, const char* file)
    {
        FILE* f = std::fopen(file, "w");
        if (!f) return;
        std::fprintf(f, "# cekirdek %s\n# islem cagri toplam_s oge\n", kernel);
        for (auto& [k, v] : e) if (v.calls) std::fprintf(f, "%s %llu %.6f %llu\n", k.c_str(), v.calls.load(), double(v.ns.load()) * 1e-9, v.items.load());
        std::fclose(f);
    }
};
inline ProfTable& profTable() { static ProfTable t; return t; }
struct ProfScope
{
    ProfEntry& e;
    std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now();
    unsigned long long items = 0;
    explicit ProfScope(ProfEntry& x) : e(x) {}
    ~ProfScope() { e.calls++; e.items += items; e.ns += (unsigned long long)std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - t0).count(); }
};

struct ProfSession : kern::Session
{
    kern::Session& in;
    explicit ProfSession(kern::Session& x) : in(x) {}
    void initialize(int argc, char ** argv, const bool readConfigFiles, const bool run) override
    {
        ProfScope s(profTable().at("Session.initialize"));
        in.initialize(argc, argv, readConfigFiles, run);
    }
    void finalize() override
    {
        ProfScope s(profTable().at("Session.finalize"));
        in.finalize();
    }
    void clearAll() override
    {
        ProfScope s(profTable().at("Session.clearAll"));
        in.clearAll();
    }
    void merge(const std::string & fileName) override
    {
        ProfScope s(profTable().at("Session.merge"));
        in.merge(fileName);
    }
    void write(const std::string & fileName) override
    {
        ProfScope s(profTable().at("Session.write"));
        in.write(fileName);
    }
    void logStart() override
    {
        ProfScope s(profTable().at("Session.logStart"));
        in.logStart();
    }
    void logStop() override
    {
        ProfScope s(profTable().at("Session.logStop"));
        in.logStop();
    }
    void logGet(std::vector<std::string> & log) override
    {
        ProfScope s(profTable().at("Session.logGet"));
        in.logGet(log);
    }
    void setOptionNumber(const std::string & name, const double value) override
    {
        ProfScope s(profTable().at("Session.setOptionNumber"));
        in.setOptionNumber(name, value);
    }
    void getOptionNumber(const std::string & name, double & value) override
    {
        ProfScope s(profTable().at("Session.getOptionNumber"));
        in.getOptionNumber(name, value);
    }
    void getOptionString(const std::string & name, std::string & value) override
    {
        ProfScope s(profTable().at("Session.getOptionString"));
        in.getOptionString(name, value);
    }
    void addModel(const std::string & name) override
    {
        ProfScope s(profTable().at("Session.addModel"));
        in.addModel(name);
    }
    void removeModel() override
    {
        ProfScope s(profTable().at("Session.removeModel"));
        in.removeModel();
    }
    void setCurrentModel(const std::string & name) override
    {
        ProfScope s(profTable().at("Session.setCurrentModel"));
        in.setCurrentModel(name);
    }
    void getCurrentModel(std::string & name) override
    {
        ProfScope s(profTable().at("Session.getCurrentModel"));
        in.getCurrentModel(name);
    }
};

struct ProfGeom : kern::Geom
{
    kern::Geom& in;
    explicit ProfGeom(kern::Geom& x) : in(x) {}
    void importShapes(const std::string & fileName, vectorpair & outDimTags, const bool highestDimOnly, const std::string & format) override
    {
        ProfScope s(profTable().at("Geom.importShapes"));
        in.importShapes(fileName, outDimTags, highestDimOnly, format);
        s.items = outDimTags.size();
    }
    void synchronize() override
    {
        ProfScope s(profTable().at("Geom.synchronize"));
        in.synchronize();
    }
    void getMass(const int dim, const int tag, double & mass) override
    {
        ProfScope s(profTable().at((std::string("Geom.getMass") + "@" + std::to_string(dim)).c_str()));
        in.getMass(dim, tag, mass);
    }
    void getCenterOfMass(const int dim, const int tag, double & x, double & y, double & z) override
    {
        ProfScope s(profTable().at("Geom.getCenterOfMass"));
        in.getCenterOfMass(dim, tag, x, y, z);
    }
    int addPoint(const double x, const double y, const double z, const double meshSize, const int tag) override
    {
        ProfScope s(profTable().at("Geom.addPoint"));
        auto r = in.addPoint(x, y, z, meshSize, tag);
        return r;
    }
    void fragment(const vectorpair & objectDimTags, const vectorpair & toolDimTags, vectorpair & outDimTags, std::vector<vectorpair> & outDimTagsMap, const int tag, const bool removeObject, const bool removeTool) override
    {
        ProfScope s(profTable().at("Geom.fragment"));
        in.fragment(objectDimTags, toolDimTags, outDimTags, outDimTagsMap, tag, removeObject, removeTool);
        s.items = outDimTags.size();
    }
    void removeShapes(const vectorpair & dimTags, const bool recursive) override
    {
        ProfScope s(profTable().at("Geom.removeShapes"));
        in.removeShapes(dimTags, recursive);
        s.items = dimTags.size();
    }
    void getEntities(vectorpair & dimTags, const int dim) override
    {
        ProfScope s(profTable().at("Geom.getEntities"));
        in.getEntities(dimTags, dim);
        s.items = dimTags.size();
    }
    void getBoundary(const vectorpair & dimTags, vectorpair & outDimTags, const bool combined, const bool oriented, const bool recursive) override
    {
        ProfScope s(profTable().at("Geom.getBoundary"));
        in.getBoundary(dimTags, outDimTags, combined, oriented, recursive);
        s.items = outDimTags.size();
    }
    void getAdjacencies(const int dim, const int tag, std::vector<int> & upward, std::vector<int> & downward) override
    {
        ProfScope s(profTable().at("Geom.getAdjacencies"));
        in.getAdjacencies(dim, tag, upward, downward);
    }
    void getBoundingBox(const int dim, const int tag, double & xmin, double & ymin, double & zmin, double & xmax, double & ymax, double & zmax) override
    {
        ProfScope s(profTable().at((std::string("Geom.getBoundingBox") + "@" + std::to_string(dim)).c_str()));
        in.getBoundingBox(dim, tag, xmin, ymin, zmin, xmax, ymax, zmax);
    }
    void getType(const int dim, const int tag, std::string & entityType) override
    {
        ProfScope s(profTable().at((std::string("Geom.getType") + "@" + std::to_string(dim)).c_str()));
        in.getType(dim, tag, entityType);
    }
    void getEntityName(const int dim, const int tag, std::string & name) override
    {
        ProfScope s(profTable().at("Geom.getEntityName"));
        in.getEntityName(dim, tag, name);
    }
    void getClosestPoint(const int dim, const int tag, const std::vector<double> & coord, std::vector<double> & closestCoord, std::vector<double> & parametricCoord) override
    {
        ProfScope s(profTable().at((std::string("Geom.getClosestPoint") + "@" + std::to_string(dim)).c_str()));
        in.getClosestPoint(dim, tag, coord, closestCoord, parametricCoord);
        s.items = closestCoord.size();
    }
    void getParametrization(const int dim, const int tag, const std::vector<double> & coord, std::vector<double> & parametricCoord) override
    {
        ProfScope s(profTable().at((std::string("Geom.getParametrization") + "@" + std::to_string(dim)).c_str()));
        in.getParametrization(dim, tag, coord, parametricCoord);
        s.items = coord.size();
    }
    void getParametrizationBounds(const int dim, const int tag, std::vector<double> & min, std::vector<double> & max) override
    {
        ProfScope s(profTable().at("Geom.getParametrizationBounds"));
        in.getParametrizationBounds(dim, tag, min, max);
    }
    void getValue(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & coord) override
    {
        ProfScope s(profTable().at((std::string("Geom.getValue") + "@" + std::to_string(dim)).c_str()));
        in.getValue(dim, tag, parametricCoord, coord);
        s.items = coord.size();
    }
    void getCurvature(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & curvatures) override
    {
        ProfScope s(profTable().at((std::string("Geom.getCurvature") + "@" + std::to_string(dim)).c_str()));
        in.getCurvature(dim, tag, parametricCoord, curvatures);
        s.items = parametricCoord.size();
    }
    void getPrincipalCurvatures(const int tag, const std::vector<double> & parametricCoord, std::vector<double> & curvatureMax, std::vector<double> & curvatureMin, std::vector<double> & directionMax, std::vector<double> & directionMin) override
    {
        ProfScope s(profTable().at("Geom.getPrincipalCurvatures"));
        in.getPrincipalCurvatures(tag, parametricCoord, curvatureMax, curvatureMin, directionMax, directionMin);
        s.items = parametricCoord.size();
    }
    void getDerivative(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & derivatives) override
    {
        ProfScope s(profTable().at((std::string("Geom.getDerivative") + "@" + std::to_string(dim)).c_str()));
        in.getDerivative(dim, tag, parametricCoord, derivatives);
        s.items = parametricCoord.size();
    }
    void getNormal(const int tag, const std::vector<double> & parametricCoord, std::vector<double> & normals) override
    {
        ProfScope s(profTable().at("Geom.getNormal"));
        in.getNormal(tag, parametricCoord, normals);
        s.items = parametricCoord.size();
    }
    void reparametrizeOnSurface(const int dim, const int tag, const std::vector<double> & parametricCoord, const int surfaceTag, std::vector<double> & surfaceParametricCoord, const int which) override
    {
        ProfScope s(profTable().at((std::string("Geom.reparametrizeOnSurface") + "@" + std::to_string(dim)).c_str()));
        in.reparametrizeOnSurface(dim, tag, parametricCoord, surfaceTag, surfaceParametricCoord, which);
        s.items = parametricCoord.size();
    }
    void removeEntities(const vectorpair & dimTags, const bool recursive) override
    {
        ProfScope s(profTable().at("Geom.removeEntities"));
        in.removeEntities(dimTags, recursive);
        s.items = dimTags.size();
    }
    void setVisibility(const vectorpair & dimTags, const int value, const bool recursive) override
    {
        ProfScope s(profTable().at("Geom.setVisibility"));
        in.setVisibility(dimTags, value, recursive);
        s.items = dimTags.size();
    }
};

struct ProfMeshStore : kern::MeshStore
{
    kern::MeshStore& in;
    explicit ProfMeshStore(kern::MeshStore& x) : in(x) {}
    int addDiscreteEntity(const int dim, const int tag, const std::vector<int> & boundary) override
    {
        ProfScope s(profTable().at("MeshStore.addDiscreteEntity"));
        auto r = in.addDiscreteEntity(dim, tag, boundary);
        return r;
    }
    void addNodes(const int dim, const int tag, const std::vector<std::size_t> & nodeTags, const std::vector<double> & coord, const std::vector<double> & parametricCoord) override
    {
        ProfScope s(profTable().at("MeshStore.addNodes"));
        in.addNodes(dim, tag, nodeTags, coord, parametricCoord);
        s.items = coord.size();
    }
    void addElementsByType(const int tag, const int elementType, const std::vector<std::size_t> & elementTags, const std::vector<std::size_t> & nodeTags) override
    {
        ProfScope s(profTable().at("MeshStore.addElementsByType"));
        in.addElementsByType(tag, elementType, elementTags, nodeTags);
        s.items = nodeTags.size();
    }
    void preallocateElementsByType(const int elementType, const bool elementTag, const bool nodeTag, std::vector<std::size_t> & elementTags, std::vector<std::size_t> & nodeTags, const int tag) override
    {
        ProfScope s(profTable().at("MeshStore.preallocateElementsByType"));
        in.preallocateElementsByType(elementType, elementTag, nodeTag, elementTags, nodeTags, tag);
        s.items = nodeTags.size();
    }
    void getNodes(std::vector<std::size_t> & nodeTags, std::vector<double> & coord, std::vector<double> & parametricCoord, const int dim, const int tag, const bool includeBoundary, const bool returnParametricCoord) override
    {
        ProfScope s(profTable().at("MeshStore.getNodes"));
        in.getNodes(nodeTags, coord, parametricCoord, dim, tag, includeBoundary, returnParametricCoord);
        s.items = coord.size();
    }
    void getElements(std::vector<int> & elementTypes, std::vector<std::vector<std::size_t> > & elementTags, std::vector<std::vector<std::size_t> > & nodeTags, const int dim, const int tag) override
    {
        ProfScope s(profTable().at("MeshStore.getElements"));
        in.getElements(elementTypes, elementTags, nodeTags, dim, tag);
        s.items = nodeTags.size();
    }
    void getElementsByType(const int elementType, std::vector<std::size_t> & elementTags, std::vector<std::size_t> & nodeTags, const int tag, const std::size_t task, const std::size_t numTasks) override
    {
        ProfScope s(profTable().at("MeshStore.getElementsByType"));
        in.getElementsByType(elementType, elementTags, nodeTags, tag, task, numTasks);
        s.items = nodeTags.size();
    }
    void getMaxNodeTag(std::size_t & maxTag) override
    {
        ProfScope s(profTable().at("MeshStore.getMaxNodeTag"));
        in.getMaxNodeTag(maxTag);
    }
    void getMaxElementTag(std::size_t & maxTag) override
    {
        ProfScope s(profTable().at("MeshStore.getMaxElementTag"));
        in.getMaxElementTag(maxTag);
    }
    void setNode(const std::size_t nodeTag, const std::vector<double> & coord, const std::vector<double> & parametricCoord) override
    {
        ProfScope s(profTable().at("MeshStore.setNode"));
        in.setNode(nodeTag, coord, parametricCoord);
        s.items = coord.size();
    }
    void rebuildNodeCache(const bool onlyIfNecessary) override
    {
        ProfScope s(profTable().at("MeshStore.rebuildNodeCache"));
        in.rebuildNodeCache(onlyIfNecessary);
    }
    void rebuildElementCache(const bool onlyIfNecessary) override
    {
        ProfScope s(profTable().at("MeshStore.rebuildElementCache"));
        in.rebuildElementCache(onlyIfNecessary);
    }
    void clearMesh(const vectorpair & dimTags) override
    {
        ProfScope s(profTable().at("MeshStore.clearMesh"));
        in.clearMesh(dimTags);
        s.items = dimTags.size();
    }
    void getPeriodic(const int dim, const std::vector<int> & tags, std::vector<int> & tagMaster) override
    {
        ProfScope s(profTable().at("MeshStore.getPeriodic"));
        in.getPeriodic(dim, tags, tagMaster);
    }
    void getPeriodicNodes(const int dim, const int tag, int & tagMaster, std::vector<std::size_t> & nodeTags, std::vector<std::size_t> & nodeTagsMaster, std::vector<double> & affineTransform, const bool includeHighOrderNodes) override
    {
        ProfScope s(profTable().at("MeshStore.getPeriodicNodes"));
        in.getPeriodicNodes(dim, tag, tagMaster, nodeTags, nodeTagsMaster, affineTransform, includeHighOrderNodes);
        s.items = nodeTags.size();
    }
};

struct ProfMesher : kern::Mesher
{
    kern::Mesher& in;
    explicit ProfMesher(kern::Mesher& x) : in(x) {}
    void generate(const int dim) override
    {
        ProfScope s(profTable().at((std::string("Mesher.generate") + std::to_string(dim)).c_str()));
        in.generate(dim);
    }
    void setSizeCallback(std::function<double(int, int, double, double, double, double)> callback) override
    {
        ProfScope s(profTable().at("Mesher.setSizeCallback"));
        in.setSizeCallback(callback);
    }
    void removeSizeCallback() override
    {
        ProfScope s(profTable().at("Mesher.removeSizeCallback"));
        in.removeSizeCallback();
    }
    void embed(const int dim, const std::vector<int> & tags, const int inDim, const int inTag) override
    {
        ProfScope s(profTable().at("Mesher.embed"));
        in.embed(dim, tags, inDim, inTag);
    }
    void removeEmbedded(const vectorpair & dimTags, const int dim) override
    {
        ProfScope s(profTable().at("Mesher.removeEmbedded"));
        in.removeEmbedded(dimTags, dim);
        s.items = dimTags.size();
    }
    void setPeriodic(const int dim, const std::vector<int> & tags, const std::vector<int> & tagsMaster, const std::vector<double> & affineTransform) override
    {
        ProfScope s(profTable().at("Mesher.setPeriodic"));
        in.setPeriodic(dim, tags, tagsMaster, affineTransform);
    }
    int fieldAdd(const std::string & fieldType, const int tag) override
    {
        ProfScope s(profTable().at("Mesher.fieldAdd"));
        auto r = in.fieldAdd(fieldType, tag);
        return r;
    }
    void fieldSetNumber(const int tag, const std::string & option, const double value) override
    {
        ProfScope s(profTable().at("Mesher.fieldSetNumber"));
        in.fieldSetNumber(tag, option, value);
    }
    void fieldSetNumbers(const int tag, const std::string & option, const std::vector<double> & values) override
    {
        ProfScope s(profTable().at("Mesher.fieldSetNumbers"));
        in.fieldSetNumbers(tag, option, values);
    }
    void fieldSetAsBackgroundMesh(const int tag) override
    {
        ProfScope s(profTable().at("Mesher.fieldSetAsBackgroundMesh"));
        in.fieldSetAsBackgroundMesh(tag);
    }
};

inline const char* profileRequested() { return std::getenv("MIMESH_PROFIL"); }

}} // namespace pm::mimesh
