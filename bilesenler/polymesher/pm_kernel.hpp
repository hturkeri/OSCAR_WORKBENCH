// pm_kernel.hpp - polyMesher ag cekirdegi arayuzleri (MiMesh Faz 0)
// polyMesher'in Gmsh'e yaptigi her cagri bu dort arayuzden gecer. Iki uygulama vardir: GmshKernel (pm_kernel_gmsh.hpp,
// Gmsh 4.15'e birebir iletir, bugunku davranis bayt bayt ayni) ve MiMesh (ozgun cekirdek, fazlar halinde gelir).
// Secim cfg'deki 'mesher gmsh|mimesh' anahtariyla yapilir (varsayilan gmsh). Bu dosya Gmsh basligini icermez.
// Imzalar gmsh.h 4.15.2'deki karsiliklariyla ayni (varsayilan degerler dahil), boylece cagri yerleri yalniz on ek degistirir.
// Bu dosya tools/kernel_uret.py ile uretildi (python3 tools/kernel_uret.py <gmsh.h> .); elle degistirmeyin.
#pragma once
#include <cstddef>
#include <functional>
#include <string>
#include <utility>
#include <vector>

namespace pm { namespace kern {

using vectorpair = std::vector<std::pair<int, int> >;

// Session: oturum, secenekler, gunluk, model yonetimi
struct Session
{
    virtual ~Session() = default;
    virtual void initialize(int argc = 0, char ** argv = 0, const bool readConfigFiles = true, const bool run = false) = 0; // gmsh::initialize
    virtual void finalize() = 0; // gmsh::finalize
    virtual void clearAll() = 0; // gmsh::clear
    virtual void merge(const std::string & fileName) = 0; // gmsh::merge
    virtual void write(const std::string & fileName) = 0; // gmsh::write
    virtual void logStart() = 0; // gmsh::logger::start
    virtual void logStop() = 0; // gmsh::logger::stop
    virtual void logGet(std::vector<std::string> & log) = 0; // gmsh::logger::get
    virtual void setOptionNumber(const std::string & name, const double value) = 0; // gmsh::option::setNumber
    virtual void getOptionNumber(const std::string & name, double & value) = 0; // gmsh::option::getNumber
    virtual void getOptionString(const std::string & name, std::string & value) = 0; // gmsh::option::getString
    virtual void addModel(const std::string & name) = 0; // gmsh::model::add
    virtual void removeModel() = 0; // gmsh::model::remove
    virtual void setCurrentModel(const std::string & name) = 0; // gmsh::model::setCurrent
    virtual void getCurrentModel(std::string & name) = 0; // gmsh::model::getCurrent
};

// Geom: CAD ice aktarma, topoloji ve geometri sorgulari
struct Geom
{
    virtual ~Geom() = default;
    virtual void importShapes(const std::string & fileName, vectorpair & outDimTags, const bool highestDimOnly = true, const std::string & format = "") = 0; // gmsh::model::occ::importShapes
    virtual void synchronize() = 0; // gmsh::model::occ::synchronize
    virtual void getMass(const int dim, const int tag, double & mass) = 0; // gmsh::model::occ::getMass
    virtual void getCenterOfMass(const int dim, const int tag, double & x, double & y, double & z) = 0; // gmsh::model::occ::getCenterOfMass
    virtual int addPoint(const double x, const double y, const double z, const double meshSize = 0., const int tag = -1) = 0; // gmsh::model::occ::addPoint
    virtual void fragment(const vectorpair & objectDimTags, const vectorpair & toolDimTags, vectorpair & outDimTags, std::vector<vectorpair> & outDimTagsMap, const int tag = -1, const bool removeObject = true, const bool removeTool = true) = 0; // gmsh::model::occ::fragment
    virtual void removeShapes(const vectorpair & dimTags, const bool recursive = false) = 0; // gmsh::model::occ::remove
    virtual void getEntities(vectorpair & dimTags, const int dim = -1) = 0; // gmsh::model::getEntities
    virtual void getBoundary(const vectorpair & dimTags, vectorpair & outDimTags, const bool combined = true, const bool oriented = false, const bool recursive = false) = 0; // gmsh::model::getBoundary
    virtual void getAdjacencies(const int dim, const int tag, std::vector<int> & upward, std::vector<int> & downward) = 0; // gmsh::model::getAdjacencies
    virtual void getBoundingBox(const int dim, const int tag, double & xmin, double & ymin, double & zmin, double & xmax, double & ymax, double & zmax) = 0; // gmsh::model::getBoundingBox
    virtual void getType(const int dim, const int tag, std::string & entityType) = 0; // gmsh::model::getType
    virtual void getEntityName(const int dim, const int tag, std::string & name) = 0; // gmsh::model::getEntityName
    virtual void getClosestPoint(const int dim, const int tag, const std::vector<double> & coord, std::vector<double> & closestCoord, std::vector<double> & parametricCoord) = 0; // gmsh::model::getClosestPoint
    virtual void getParametrization(const int dim, const int tag, const std::vector<double> & coord, std::vector<double> & parametricCoord) = 0; // gmsh::model::getParametrization
    virtual void getParametrizationBounds(const int dim, const int tag, std::vector<double> & min, std::vector<double> & max) = 0; // gmsh::model::getParametrizationBounds
    virtual void getValue(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & coord) = 0; // gmsh::model::getValue
    virtual void getCurvature(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & curvatures) = 0; // gmsh::model::getCurvature
    virtual void getPrincipalCurvatures(const int tag, const std::vector<double> & parametricCoord, std::vector<double> & curvatureMax, std::vector<double> & curvatureMin, std::vector<double> & directionMax, std::vector<double> & directionMin) = 0; // gmsh::model::getPrincipalCurvatures
    virtual void getDerivative(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & derivatives) = 0; // gmsh::model::getDerivative
    virtual void getNormal(const int tag, const std::vector<double> & parametricCoord, std::vector<double> & normals) = 0; // gmsh::model::getNormal
    virtual void reparametrizeOnSurface(const int dim, const int tag, const std::vector<double> & parametricCoord, const int surfaceTag, std::vector<double> & surfaceParametricCoord, const int which = 0) = 0; // gmsh::model::reparametrizeOnSurface
    virtual void removeEntities(const vectorpair & dimTags, const bool recursive = false) = 0; // gmsh::model::removeEntities
    virtual void setVisibility(const vectorpair & dimTags, const int value, const bool recursive = false) = 0; // gmsh::model::setVisibility
};

// MeshStore: dugum / eleman deposu (asamalar arasi veri)
struct MeshStore
{
    virtual ~MeshStore() = default;
    virtual int addDiscreteEntity(const int dim, const int tag = -1, const std::vector<int> & boundary = std::vector<int>()) = 0; // gmsh::model::addDiscreteEntity
    virtual void addNodes(const int dim, const int tag, const std::vector<std::size_t> & nodeTags, const std::vector<double> & coord, const std::vector<double> & parametricCoord = std::vector<double>()) = 0; // gmsh::model::mesh::addNodes
    virtual void addElementsByType(const int tag, const int elementType, const std::vector<std::size_t> & elementTags, const std::vector<std::size_t> & nodeTags) = 0; // gmsh::model::mesh::addElementsByType
    virtual void preallocateElementsByType(const int elementType, const bool elementTag, const bool nodeTag, std::vector<std::size_t> & elementTags, std::vector<std::size_t> & nodeTags, const int tag = -1) = 0; // gmsh::model::mesh::preallocateElementsByType
    virtual void getNodes(std::vector<std::size_t> & nodeTags, std::vector<double> & coord, std::vector<double> & parametricCoord, const int dim = -1, const int tag = -1, const bool includeBoundary = false, const bool returnParametricCoord = true) = 0; // gmsh::model::mesh::getNodes
    virtual void getElements(std::vector<int> & elementTypes, std::vector<std::vector<std::size_t> > & elementTags, std::vector<std::vector<std::size_t> > & nodeTags, const int dim = -1, const int tag = -1) = 0; // gmsh::model::mesh::getElements
    virtual void getElementsByType(const int elementType, std::vector<std::size_t> & elementTags, std::vector<std::size_t> & nodeTags, const int tag = -1, const std::size_t task = 0, const std::size_t numTasks = 1) = 0; // gmsh::model::mesh::getElementsByType
    virtual void getMaxNodeTag(std::size_t & maxTag) = 0; // gmsh::model::mesh::getMaxNodeTag
    virtual void getMaxElementTag(std::size_t & maxTag) = 0; // gmsh::model::mesh::getMaxElementTag
    virtual void setNode(const std::size_t nodeTag, const std::vector<double> & coord, const std::vector<double> & parametricCoord) = 0; // gmsh::model::mesh::setNode
    virtual void rebuildNodeCache(const bool onlyIfNecessary = true) = 0; // gmsh::model::mesh::rebuildNodeCache
    virtual void rebuildElementCache(const bool onlyIfNecessary = true) = 0; // gmsh::model::mesh::rebuildElementCache
    virtual void clearMesh(const vectorpair & dimTags = vectorpair()) = 0; // gmsh::model::mesh::clear
    virtual void getPeriodic(const int dim, const std::vector<int> & tags, std::vector<int> & tagMaster) = 0; // gmsh::model::mesh::getPeriodic
    virtual void getPeriodicNodes(const int dim, const int tag, int & tagMaster, std::vector<std::size_t> & nodeTags, std::vector<std::size_t> & nodeTagsMaster, std::vector<double> & affineTransform, const bool includeHighOrderNodes = false) = 0; // gmsh::model::mesh::getPeriodicNodes
};

// Mesher: boyut alani, kisitlar ve ag uretimi (1B/2B yuzey, 3B tet)
struct Mesher
{
    virtual ~Mesher() = default;
    virtual void generate(const int dim = 3) = 0; // gmsh::model::mesh::generate
    virtual void setSizeCallback(std::function<double(int, int, double, double, double, double)> callback) = 0; // gmsh::model::mesh::setSizeCallback
    virtual void removeSizeCallback() = 0; // gmsh::model::mesh::removeSizeCallback
    virtual void embed(const int dim, const std::vector<int> & tags, const int inDim, const int inTag) = 0; // gmsh::model::mesh::embed
    virtual void removeEmbedded(const vectorpair & dimTags, const int dim = -1) = 0; // gmsh::model::mesh::removeEmbedded
    virtual void setPeriodic(const int dim, const std::vector<int> & tags, const std::vector<int> & tagsMaster, const std::vector<double> & affineTransform) = 0; // gmsh::model::mesh::setPeriodic
    virtual int fieldAdd(const std::string & fieldType, const int tag = -1) = 0; // gmsh::model::mesh::field::add
    virtual void fieldSetNumber(const int tag, const std::string & option, const double value) = 0; // gmsh::model::mesh::field::setNumber
    virtual void fieldSetNumbers(const int tag, const std::string & option, const std::vector<double> & values) = 0; // gmsh::model::mesh::field::setNumbers
    virtual void fieldSetAsBackgroundMesh(const int tag) = 0; // gmsh::model::mesh::field::setAsBackgroundMesh
};

// Etkin cekirdek. Cagri yerleri: pm::kern::geom().importShapes(...) gibi.
Session& session();
Geom& geom();
MeshStore& store();
Mesher& mesher();

// Etkin cekirdegin adi ("gmsh" | "mimesh") ve secimi. select() bilinmeyen ad icin false dondurur, secimi degistirmez.
const std::string& name();
// why: secim yapilamadiginda nedeni (kullaniciya gosterilir).
bool select(const std::string& kernelName, std::string& why);

}} // namespace pm::kern
