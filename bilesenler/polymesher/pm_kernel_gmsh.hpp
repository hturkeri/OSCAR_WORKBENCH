// pm_kernel_gmsh.hpp - pm_kernel.hpp arayuzlerinin Gmsh uygulamasi: her yontem ayni adli Gmsh islevine birebir iletir.
// Bu dosya tools/kernel_uret.py ile uretildi (python3 tools/kernel_uret.py <gmsh.h> .); elle degistirmeyin.
#pragma once
#include <gmsh.h>
#include "pm_kernel.hpp"

namespace pm { namespace kern {

struct GmshSession final : Session
{
    void initialize(int argc, char ** argv, const bool readConfigFiles, const bool run) override { gmsh::initialize(argc, argv, readConfigFiles, run); }
    void finalize() override { gmsh::finalize(); }
    void clearAll() override { gmsh::clear(); }
    void merge(const std::string & fileName) override { gmsh::merge(fileName); }
    void write(const std::string & fileName) override { gmsh::write(fileName); }
    void logStart() override { gmsh::logger::start(); }
    void logStop() override { gmsh::logger::stop(); }
    void logGet(std::vector<std::string> & log) override { gmsh::logger::get(log); }
    void setOptionNumber(const std::string & name, const double value) override { gmsh::option::setNumber(name, value); }
    void getOptionNumber(const std::string & name, double & value) override { gmsh::option::getNumber(name, value); }
    void getOptionString(const std::string & name, std::string & value) override { gmsh::option::getString(name, value); }
    void addModel(const std::string & name) override { gmsh::model::add(name); }
    void removeModel() override { gmsh::model::remove(); }
    void setCurrentModel(const std::string & name) override { gmsh::model::setCurrent(name); }
    void getCurrentModel(std::string & name) override { gmsh::model::getCurrent(name); }
};

struct GmshGeom final : Geom
{
    void importShapes(const std::string & fileName, vectorpair & outDimTags, const bool highestDimOnly, const std::string & format) override { gmsh::model::occ::importShapes(fileName, outDimTags, highestDimOnly, format); }
    void synchronize() override { gmsh::model::occ::synchronize(); }
    void getMass(const int dim, const int tag, double & mass) override { gmsh::model::occ::getMass(dim, tag, mass); }
    void getCenterOfMass(const int dim, const int tag, double & x, double & y, double & z) override { gmsh::model::occ::getCenterOfMass(dim, tag, x, y, z); }
    int addPoint(const double x, const double y, const double z, const double meshSize, const int tag) override { return gmsh::model::occ::addPoint(x, y, z, meshSize, tag); }
    void fragment(const vectorpair & objectDimTags, const vectorpair & toolDimTags, vectorpair & outDimTags, std::vector<vectorpair> & outDimTagsMap, const int tag, const bool removeObject, const bool removeTool) override { gmsh::model::occ::fragment(objectDimTags, toolDimTags, outDimTags, outDimTagsMap, tag, removeObject, removeTool); }
    void removeShapes(const vectorpair & dimTags, const bool recursive) override { gmsh::model::occ::remove(dimTags, recursive); }
    void getEntities(vectorpair & dimTags, const int dim) override { gmsh::model::getEntities(dimTags, dim); }
    void getBoundary(const vectorpair & dimTags, vectorpair & outDimTags, const bool combined, const bool oriented, const bool recursive) override { gmsh::model::getBoundary(dimTags, outDimTags, combined, oriented, recursive); }
    void getAdjacencies(const int dim, const int tag, std::vector<int> & upward, std::vector<int> & downward) override { gmsh::model::getAdjacencies(dim, tag, upward, downward); }
    void getBoundingBox(const int dim, const int tag, double & xmin, double & ymin, double & zmin, double & xmax, double & ymax, double & zmax) override { gmsh::model::getBoundingBox(dim, tag, xmin, ymin, zmin, xmax, ymax, zmax); }
    void getType(const int dim, const int tag, std::string & entityType) override { gmsh::model::getType(dim, tag, entityType); }
    void getEntityName(const int dim, const int tag, std::string & name) override { gmsh::model::getEntityName(dim, tag, name); }
    void getClosestPoint(const int dim, const int tag, const std::vector<double> & coord, std::vector<double> & closestCoord, std::vector<double> & parametricCoord) override { gmsh::model::getClosestPoint(dim, tag, coord, closestCoord, parametricCoord); }
    void getParametrization(const int dim, const int tag, const std::vector<double> & coord, std::vector<double> & parametricCoord) override { gmsh::model::getParametrization(dim, tag, coord, parametricCoord); }
    void getParametrizationBounds(const int dim, const int tag, std::vector<double> & min, std::vector<double> & max) override { gmsh::model::getParametrizationBounds(dim, tag, min, max); }
    void getValue(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & coord) override { gmsh::model::getValue(dim, tag, parametricCoord, coord); }
    void getCurvature(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & curvatures) override { gmsh::model::getCurvature(dim, tag, parametricCoord, curvatures); }
    void getPrincipalCurvatures(const int tag, const std::vector<double> & parametricCoord, std::vector<double> & curvatureMax, std::vector<double> & curvatureMin, std::vector<double> & directionMax, std::vector<double> & directionMin) override { gmsh::model::getPrincipalCurvatures(tag, parametricCoord, curvatureMax, curvatureMin, directionMax, directionMin); }
    void getDerivative(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & derivatives) override { gmsh::model::getDerivative(dim, tag, parametricCoord, derivatives); }
    void getNormal(const int tag, const std::vector<double> & parametricCoord, std::vector<double> & normals) override { gmsh::model::getNormal(tag, parametricCoord, normals); }
    void reparametrizeOnSurface(const int dim, const int tag, const std::vector<double> & parametricCoord, const int surfaceTag, std::vector<double> & surfaceParametricCoord, const int which) override { gmsh::model::reparametrizeOnSurface(dim, tag, parametricCoord, surfaceTag, surfaceParametricCoord, which); }
    void removeEntities(const vectorpair & dimTags, const bool recursive) override { gmsh::model::removeEntities(dimTags, recursive); }
    void setVisibility(const vectorpair & dimTags, const int value, const bool recursive) override { gmsh::model::setVisibility(dimTags, value, recursive); }
};

struct GmshMeshStore final : MeshStore
{
    int addDiscreteEntity(const int dim, const int tag, const std::vector<int> & boundary) override { return gmsh::model::addDiscreteEntity(dim, tag, boundary); }
    void addNodes(const int dim, const int tag, const std::vector<std::size_t> & nodeTags, const std::vector<double> & coord, const std::vector<double> & parametricCoord) override { gmsh::model::mesh::addNodes(dim, tag, nodeTags, coord, parametricCoord); }
    void addElementsByType(const int tag, const int elementType, const std::vector<std::size_t> & elementTags, const std::vector<std::size_t> & nodeTags) override { gmsh::model::mesh::addElementsByType(tag, elementType, elementTags, nodeTags); }
    void preallocateElementsByType(const int elementType, const bool elementTag, const bool nodeTag, std::vector<std::size_t> & elementTags, std::vector<std::size_t> & nodeTags, const int tag) override { gmsh::model::mesh::preallocateElementsByType(elementType, elementTag, nodeTag, elementTags, nodeTags, tag); }
    void getNodes(std::vector<std::size_t> & nodeTags, std::vector<double> & coord, std::vector<double> & parametricCoord, const int dim, const int tag, const bool includeBoundary, const bool returnParametricCoord) override { gmsh::model::mesh::getNodes(nodeTags, coord, parametricCoord, dim, tag, includeBoundary, returnParametricCoord); }
    void getElements(std::vector<int> & elementTypes, std::vector<std::vector<std::size_t> > & elementTags, std::vector<std::vector<std::size_t> > & nodeTags, const int dim, const int tag) override { gmsh::model::mesh::getElements(elementTypes, elementTags, nodeTags, dim, tag); }
    void getElementsByType(const int elementType, std::vector<std::size_t> & elementTags, std::vector<std::size_t> & nodeTags, const int tag, const std::size_t task, const std::size_t numTasks) override { gmsh::model::mesh::getElementsByType(elementType, elementTags, nodeTags, tag, task, numTasks); }
    void getMaxNodeTag(std::size_t & maxTag) override { gmsh::model::mesh::getMaxNodeTag(maxTag); }
    void getMaxElementTag(std::size_t & maxTag) override { gmsh::model::mesh::getMaxElementTag(maxTag); }
    void setNode(const std::size_t nodeTag, const std::vector<double> & coord, const std::vector<double> & parametricCoord) override { gmsh::model::mesh::setNode(nodeTag, coord, parametricCoord); }
    void rebuildNodeCache(const bool onlyIfNecessary) override { gmsh::model::mesh::rebuildNodeCache(onlyIfNecessary); }
    void rebuildElementCache(const bool onlyIfNecessary) override { gmsh::model::mesh::rebuildElementCache(onlyIfNecessary); }
    void clearMesh(const vectorpair & dimTags) override { gmsh::model::mesh::clear(dimTags); }
    void getPeriodic(const int dim, const std::vector<int> & tags, std::vector<int> & tagMaster) override { gmsh::model::mesh::getPeriodic(dim, tags, tagMaster); }
    void getPeriodicNodes(const int dim, const int tag, int & tagMaster, std::vector<std::size_t> & nodeTags, std::vector<std::size_t> & nodeTagsMaster, std::vector<double> & affineTransform, const bool includeHighOrderNodes) override { gmsh::model::mesh::getPeriodicNodes(dim, tag, tagMaster, nodeTags, nodeTagsMaster, affineTransform, includeHighOrderNodes); }
};

struct GmshMesher final : Mesher
{
    void generate(const int dim) override { gmsh::model::mesh::generate(dim); }
    void setSizeCallback(std::function<double(int, int, double, double, double, double)> callback) override { gmsh::model::mesh::setSizeCallback(callback); }
    void removeSizeCallback() override { gmsh::model::mesh::removeSizeCallback(); }
    void embed(const int dim, const std::vector<int> & tags, const int inDim, const int inTag) override { gmsh::model::mesh::embed(dim, tags, inDim, inTag); }
    void removeEmbedded(const vectorpair & dimTags, const int dim) override { gmsh::model::mesh::removeEmbedded(dimTags, dim); }
    void setPeriodic(const int dim, const std::vector<int> & tags, const std::vector<int> & tagsMaster, const std::vector<double> & affineTransform) override { gmsh::model::mesh::setPeriodic(dim, tags, tagsMaster, affineTransform); }
    int fieldAdd(const std::string & fieldType, const int tag) override { return gmsh::model::mesh::field::add(fieldType, tag); }
    void fieldSetNumber(const int tag, const std::string & option, const double value) override { gmsh::model::mesh::field::setNumber(tag, option, value); }
    void fieldSetNumbers(const int tag, const std::string & option, const std::vector<double> & values) override { gmsh::model::mesh::field::setNumbers(tag, option, values); }
    void fieldSetAsBackgroundMesh(const int tag) override { gmsh::model::mesh::field::setAsBackgroundMesh(tag); }
};

struct GmshKernel
{
    GmshSession s; GmshGeom g; GmshMeshStore m; GmshMesher h;
};

inline GmshKernel& gmshKernel() { static GmshKernel k; return k; }

}} // namespace pm::kern
