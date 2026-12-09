// mimesh/mm_dualgeom.hpp - 'mesher mimesh' icin pm::kern::Geom: sorgular OCCT'de (mm_geom.hpp), Gmsh modeli es tutulur
// (MiMesh Faz 2c; yalniz PM_OCCT ile derlenir)
//
// Ag deposu ve tet hala Gmsh'te oldugu icin CAD her iki cekirdege de aktarilir: Gmsh kendi modeline (depo, 3B, gorunurluk),
// OCCT MiMesh'in modeline. Varlik numaralari ayni kuralla verilir (Faz 1: 21 / 21 modelde Gmsh ile ayni); her
// synchronize'dan sonra iki modelin varlik listeleri ve sinir kutulari karsilastirilir. Esitlik bozulursa (fragment,
// addPoint gibi OCCT tarafinda henuz olmayan islemler ya da beklenmeyen fark) o modelin sorgulari Gmsh'e doner ve bir kez
// '[MIMESH] geometri: ...' satiri yazilir. Gorunurluk yalniz Gmsh'i ilgilendirir.
// Modeller polyMesher'in Gmsh modellerini izler (HybridSession: addModel / removeModel / clearAll / merge yeniden adlandirma).
#pragma once
#include "mm_geom.hpp"
#include "mm_hybrid.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <map>
#include <memory>
#include <string>

namespace pm { namespace mimesh {

class DualGeom final : public kern::Geom, public ModelListener, public ParallelGeomSource
{
  public:
    // the OCCT model when the queries go there (its queries are thread-safe: per-thread projection caches)
    kern::Geom* parallelGeom() override
    {
        Model* m = find();
        if (!m || !m->ok) return nullptr;
        if (!m->verified) verify(*m);
        return m->ok ? m->occ.get() : nullptr;
    }
    DualGeom(kern::Session& s, kern::Geom& gmsh) : s_(s), gm_(gmsh) {}

    // ---- model life cycle (HybridSession)
    void modelAdded(const std::string& name) override { models_.erase(name); }
    void modelRemoved() override { models_.erase(current()); }
    void allCleared() override { models_.clear(); }
    void modelRenamed(const std::string& from, const std::string& to) override
    {
        if (from == to) return;
        auto it = models_.find(from);
        if (it == models_.end()) return;
        models_.erase(to);
        auto node = models_.extract(it);
        node.key() = to;
        models_.insert(std::move(node));
    }

    // true when the queries of the current model go to OCCT
    bool occActive()
    {
        auto it = models_.find(current());
        return it != models_.end() && it->second.ok;
    }

    // ---- import / changes: both kernels
    void importShapes(const std::string& fileName, kern::vectorpair& outDimTags, const bool highestDimOnly = true, const std::string& format = "") override
    {
        gm_.importShapes(fileName, outDimTags, highestDimOnly, format);
        Model& m = model();
        if (!m.ok && m.occ) return; // already given up for this model
        if (!m.occ) m.occ = std::make_unique<OccGeom>(), m.ok = true;
        try
        {
            kern::vectorpair o;
            m.occ->importShapes(fileName, o, highestDimOnly, format);
            if (o != outDimTags) disable(m, "ice aktarilan varliklar farkli");
        }
        catch (const std::exception& e)
        {
            disable(m, std::string("ice aktarma: ") + e.what());
        }
        m.verified = false;
    }
    void synchronize() override
    {
        gm_.synchronize();
        Model* m = find();
        if (m && m->ok && !m->verified) verify(*m);
    }
    void removeShapes(const kern::vectorpair& dimTags, const bool recursive = false) override
    {
        gm_.removeShapes(dimTags, recursive);
        mirror([&](OccGeom& o) { o.removeShapes(dimTags, recursive); }, "removeShapes");
    }
    void removeEntities(const kern::vectorpair& dimTags, const bool recursive = false) override
    {
        gm_.removeEntities(dimTags, recursive);
        // entities that only the back end has (discrete ones polyMesher adds for the mesh, e.g. the embedded cap
        // seed curves of CAPTRANS that a seed rollback removes) are not in the OCCT model: skipped there
        mirror([&](OccGeom& o) {
            kern::vectorpair have, mine;
            o.getEntities(have, -1);
            for (auto& dt : dimTags)
                if (std::find(have.begin(), have.end(), std::make_pair(dt.first, std::abs(dt.second))) != have.end()) mine.push_back(dt);
            if (!mine.empty()) o.removeEntities(mine, recursive);
        }, "removeEntities");
        if (Model* m = find(); m && m->ok) verify(*m); // takes effect at once (no synchronize)
    }
    int addPoint(const double x, const double y, const double z, const double meshSize = 0., const int tag = -1) override
    {
        if (Model* m = find(); m && m->ok) disable(*m, "addPoint (OCCT tarafinda henuz yok)");
        return gm_.addPoint(x, y, z, meshSize, tag);
    }
    void fragment(const kern::vectorpair& objectDimTags, const kern::vectorpair& toolDimTags, kern::vectorpair& outDimTags, std::vector<kern::vectorpair>& outDimTagsMap,
                  const int tag = -1, const bool removeObject = true, const bool removeTool = true) override
    {
        if (Model* m = find(); m && m->ok) disable(*m, "fragment (OCCT tarafinda henuz yok)");
        gm_.fragment(objectDimTags, toolDimTags, outDimTags, outDimTagsMap, tag, removeObject, removeTool);
    }
    void setVisibility(const kern::vectorpair& dimTags, const int value, const bool recursive = false) override { gm_.setVisibility(dimTags, value, recursive); }

    // ---- queries: OCCT when the model is in step, else Gmsh
    void getMass(const int dim, const int tag, double& mass) override { q().getMass(dim, tag, mass); }
    void getCenterOfMass(const int dim, const int tag, double& x, double& y, double& z) override { q().getCenterOfMass(dim, tag, x, y, z); }
    void getEntities(kern::vectorpair& dimTags, const int dim = -1) override { q().getEntities(dimTags, dim); }
    void getBoundary(const kern::vectorpair& dimTags, kern::vectorpair& outDimTags, const bool combined = true, const bool oriented = false, const bool recursive = false) override
    {
        q().getBoundary(dimTags, outDimTags, combined, oriented, recursive);
    }
    void getAdjacencies(const int dim, const int tag, std::vector<int>& upward, std::vector<int>& downward) override { q().getAdjacencies(dim, tag, upward, downward); }
    void getBoundingBox(const int dim, const int tag, double& xmin, double& ymin, double& zmin, double& xmax, double& ymax, double& zmax) override
    {
        q().getBoundingBox(dim, tag, xmin, ymin, zmin, xmax, ymax, zmax);
    }
    void getType(const int dim, const int tag, std::string& entityType) override { q().getType(dim, tag, entityType); }
    void getEntityName(const int dim, const int tag, std::string& name) override { q().getEntityName(dim, tag, name); }
    void getClosestPoint(const int dim, const int tag, const std::vector<double>& coord, std::vector<double>& closestCoord, std::vector<double>& parametricCoord) override
    {
        q().getClosestPoint(dim, tag, coord, closestCoord, parametricCoord);
    }
    void getParametrization(const int dim, const int tag, const std::vector<double>& coord, std::vector<double>& parametricCoord) override
    {
        q().getParametrization(dim, tag, coord, parametricCoord);
    }
    void getParametrizationBounds(const int dim, const int tag, std::vector<double>& min, std::vector<double>& max) override { q().getParametrizationBounds(dim, tag, min, max); }
    void getValue(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& coord) override { q().getValue(dim, tag, parametricCoord, coord); }
    void getCurvature(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& curvatures) override
    {
        q().getCurvature(dim, tag, parametricCoord, curvatures);
    }
    void getPrincipalCurvatures(const int tag, const std::vector<double>& parametricCoord, std::vector<double>& curvatureMax, std::vector<double>& curvatureMin,
                                std::vector<double>& directionMax, std::vector<double>& directionMin) override
    {
        q().getPrincipalCurvatures(tag, parametricCoord, curvatureMax, curvatureMin, directionMax, directionMin);
    }
    void getDerivative(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& derivatives) override
    {
        q().getDerivative(dim, tag, parametricCoord, derivatives);
    }
    void getNormal(const int tag, const std::vector<double>& parametricCoord, std::vector<double>& normals) override { q().getNormal(tag, parametricCoord, normals); }
    void reparametrizeOnSurface(const int dim, const int tag, const std::vector<double>& parametricCoord, const int surfaceTag, std::vector<double>& surfaceParametricCoord,
                                const int which = 0) override
    {
        q().reparametrizeOnSurface(dim, tag, parametricCoord, surfaceTag, surfaceParametricCoord, which);
    }

  private:
    struct Model
    {
        std::unique_ptr<OccGeom> occ;
        bool ok = false, verified = false, announced = false;
    };
    kern::Session& s_;
    kern::Geom& gm_;
    std::map<std::string, Model> models_;

    std::string current()
    {
        std::string n;
        s_.getCurrentModel(n);
        return n;
    }
    Model& model() { return models_[current()]; }
    Model* find()
    {
        auto it = models_.find(current());
        return it == models_.end() ? nullptr : &it->second;
    }
    kern::Geom& q()
    {
        Model* m = find();
        return m && m->ok ? static_cast<kern::Geom&>(*m->occ) : gm_;
    }
    void disable(Model& m, const std::string& why)
    {
        if (m.ok || !m.occ) std::printf("[MIMESH] geometri: OCCT modeli Gmsh ile es degil (%s); sorgular Gmsh'te\n", why.c_str());
        m.ok = false;
        if (!m.occ) m.occ = std::make_unique<OccGeom>();
    }
    template <class F> void mirror(F f, const char* what)
    {
        Model* m = find();
        if (!m || !m->ok) return;
        try
        {
            f(*m->occ);
            m->verified = false;
        }
        catch (const std::exception& e)
        {
            disable(*m, std::string(what) + ": " + e.what());
        }
    }
    // same entities (tags, per dimension) and the same bounding boxes in both kernels
    void verify(Model& m)
    {
        m.verified = true;
        try
        {
            double x0, y0, z0, x1, y1, z1;
            gm_.getBoundingBox(-1, -1, x0, y0, z0, x1, y1, z1);
            const double tol = 1e-6 * std::sqrt((x1 - x0) * (x1 - x0) + (y1 - y0) * (y1 - y0) + (z1 - z0) * (z1 - z0)) + 1e-12;
            for (int d = 0; d <= 3; ++d)
            {
                kern::vectorpair a, b;
                gm_.getEntities(a, d), m.occ->getEntities(b, d);
                if (a != b) return disable(m, "boyut " + std::to_string(d) + " varliklari farkli");
                for (auto& [dd, t] : a)
                {
                    double g[6], o[6];
                    gm_.getBoundingBox(dd, t, g[0], g[1], g[2], g[3], g[4], g[5]);
                    m.occ->getBoundingBox(dd, t, o[0], o[1], o[2], o[3], o[4], o[5]);
                    for (int k = 0; k < 6; ++k)
                        if (std::abs(g[k] - o[k]) > tol) return disable(m, "varlik (" + std::to_string(dd) + ", " + std::to_string(t) + ") sinir kutusu farkli");
                }
            }
            if (!m.announced)
            {
                kern::vectorpair f;
                m.occ->getEntities(f, 2);
                std::printf("[MIMESH] geometri: OCCT (%zu yuz; Gmsh modeli depo ve tet icin es tutuluyor)\n", f.size());
                m.announced = true;
            }
        }
        catch (const std::exception& e)
        {
            disable(m, std::string("denetim: ") + e.what());
        }
    }
};

}} // namespace pm::mimesh
