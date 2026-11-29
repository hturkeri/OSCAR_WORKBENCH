// Tests for the External feature ("Bağlı gövde", designLoop link; src/model/External.cpp, pc/External.h).
// A fake generator (tests/fake_external_generator.cpp) copies a ready STEP and writes the side JSON; the test
// counts its calls through a counter file.
#include "pc/Document.h"
#include "pc/External.h"
#include "pc/MfgChecks.h"
#include "pc/Model.h"

#include <BRepPrimAPI_MakeBox.hxx>
#include <BRep_Builder.hxx>
#include <TopoDS_Compound.hxx>
#include <gp_Pnt.hxx>
#include <gtest/gtest.h>
#include <nlohmann/json.hpp>

#include <chrono>
#include <filesystem>
#include <fstream>
#include <string>

#ifndef PC_FAKE_GENERATOR
#error "PC_FAKE_GENERATOR (path of fake_external_generator) must be defined by tests/CMakeLists.txt"
#endif

using namespace pc;
using namespace pc::model;
namespace fs = std::filesystem;

namespace {

std::string statusDump(const ModelResult& r) {
  std::string s;
  for (auto& st : r.status) s += st.featureId + (st.ok ? " ok " : " FAIL ") + st.message + "\n";
  for (auto& b : r.bodies) {
    s += "  body " + b.name + ":";
    for (auto& f : b.faces) s += " " + f;
    s += "\n";
  }
  return s;
}

const FeatureStatus* statusOf(const ModelResult& r, const std::string& id) {
  for (auto& s : r.status)
    if (s.featureId == id) return &s;
  return nullptr;
}

double infoValue(const ModelResult& r, const std::string& id, const std::string& key) {
  for (auto& i : r.info)
    if (i.featureId == id) {
      auto it = i.values.find(key);
      return it == i.values.end() ? -1 : it->second;
    }
  return -1;
}

class ExternalTest : public ::testing::Test {
protected:
  fs::path dir;
  std::string boxStep, twoBoxStep;

  void SetUp() override {
    const auto* ti = ::testing::UnitTest::GetInstance()->current_test_info();
    dir = fs::temp_directory_path() / ("pc_external_" + std::string(ti->name()) + "_" +
                                       std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    fs::remove_all(dir);
    fs::create_directories(dir);
    boxStep = (dir / "box.step").u8string();
    twoBoxStep = (dir / "two_boxes.step").u8string();
    ASSERT_TRUE(exportSTEP(BRepPrimAPI_MakeBox(10, 20, 30).Shape(), boxStep));
    BRep_Builder bb;
    TopoDS_Compound c;
    bb.MakeCompound(c);
    bb.Add(c, BRepPrimAPI_MakeBox(10, 10, 10).Shape());
    bb.Add(c, BRepPrimAPI_MakeBox(gp_Pnt(50, 0, 0), 10, 10, 10).Shape());
    ASSERT_TRUE(exportSTEP(c, twoBoxStep));
  }
  void TearDown() override {
    std::error_code ec;
    if (!HasFailure()) fs::remove_all(dir, ec);
  }

  int calls() const {
    std::ifstream in(dir / "count.txt");
    int n = 0;
    std::string l;
    while (std::getline(in, l)) ++n;
    return n;
  }

  Document makeDoc(const std::string& step, const std::string& mode = "ok",
                   const std::string& labels = "inlet,wall,wall,wall,wall,outlet", const std::string& timeout = "30") {
    Document d;
    d.name = "ExtTest";
    Parameter a;
    a.name = "a";
    a.expression = "10";
    d.params.add(a);
    Parameter b;
    b.name = "b";
    b.expression = "2*a";
    d.params.add(b);
    Feature f;
    f.id = "Swirler";
    f.type = FeatureType::External;
    nlohmann::json argv = {PC_FAKE_GENERATOR, "--src", step, "--count", (dir / "count.txt").u8string(), "--mode", mode,
                           "--sleep", "5", "--labels", labels};
    f.props["generator"] = argv.dump();
    f.props["cwd"] = dir.u8string();
    f.props["params"] = "a, b";
    f.props["bodyName"] = "Swirler";
    f.props["cacheDir"] = "cache";   // relative: resolved against cwd
    f.props["timeout"] = timeout;
    d.features.push_back(f);
    d.mfg.am.enabled = false;
    d.mfg.conv.enabled = false;
    return d;
  }
};

TEST_F(ExternalTest, TypeRoundTripsThroughJson) {
  Document d = makeDoc(boxStep);
  Document e = documentFromJson(toJson(d));
  ASSERT_EQ(e.features.size(), 1u);
  EXPECT_EQ(e.features[0].type, FeatureType::External);
  EXPECT_STREQ(toString(FeatureType::External), "External");
  EXPECT_EQ(e.features[0].prop("params"), "a, b");
}

TEST_F(ExternalTest, CreatesBodyWithPersistentFaceNames) {
  Document d = makeDoc(boxStep);
  ModelResult r = regenerate(d);
  ASSERT_TRUE(r.ok) << statusDump(r);
  ASSERT_EQ(r.bodies.size(), 1u) << statusDump(r);
  EXPECT_EQ(r.bodies[0].name, "Swirler");
  EXPECT_EQ(r.bodies[0].createdBy, "Swirler");
  EXPECT_EQ(r.bodies[0].faces.size(), 6u);
  EXPECT_TRUE(r.faces.count("Swirler.inlet.0")) << statusDump(r);
  EXPECT_TRUE(r.faces.count("Swirler.wall.0"));
  EXPECT_TRUE(r.faces.count("Swirler.wall.3"));
  EXPECT_TRUE(r.faces.count("Swirler.outlet.0"));
  EXPECT_NEAR(massProperties(r.shape).volume, 6000.0, 1e-6);
  EXPECT_EQ(calls(), 1);
  EXPECT_EQ(infoValue(r, "Swirler", "cacheHit"), 0.0);
  // input file holds the evaluated values (b = 2*a)
  const auto spec = external::parseSpec(d.features[0], d.evaluateParams());
  const std::string key = external::cacheKey({{"a", 10.0}, {"b", 20.0}});
  std::ifstream in(fs::u8path(spec.cacheDir) / (key + ".in.json"));
  ASSERT_TRUE(in.good()) << spec.cacheDir << " " << key;
  nlohmann::json j;
  in >> j;
  EXPECT_DOUBLE_EQ(j["values"]["b"].get<double>(), 20.0);
  EXPECT_TRUE(fs::exists(fs::u8path(spec.cacheDir) / (key + ".step")));
}

TEST_F(ExternalTest, CacheSkipsGeneratorForSameValues) {
  Document d = makeDoc(boxStep);
  ModelResult r1 = regenerate(d);
  ASSERT_TRUE(r1.ok) << statusDump(r1);
  ModelResult r2 = regenerate(d);   // e.g. preview + commit of the change pipeline
  ASSERT_TRUE(r2.ok) << statusDump(r2);
  EXPECT_EQ(calls(), 1);
  EXPECT_EQ(infoValue(r2, "Swirler", "cacheHit"), 1.0);
  EXPECT_EQ(r1.bodies[0].faces, r2.bodies[0].faces);
  // a changed value calls the generator again; going back hits the cache
  d.params.setExpression("a", "12");
  ASSERT_TRUE(regenerate(d).ok);
  EXPECT_EQ(calls(), 2);
  d.params.setExpression("a", "10");
  ASSERT_TRUE(regenerate(d).ok);
  EXPECT_EQ(calls(), 2);
  // a parameter NOT sent to the generator does not invalidate the cache
  Parameter c;
  c.name = "c";
  c.expression = "99";
  d.params.add(c);
  ASSERT_TRUE(regenerate(d).ok);
  EXPECT_EQ(calls(), 2);
  // "Yeniden üret (önbelleği yok say)"
  EXPECT_TRUE(external::invalidate(d.features[0], d.evaluateParams()));
  ModelResult r3 = regenerate(d);
  ASSERT_TRUE(r3.ok) << statusDump(r3);
  EXPECT_EQ(calls(), 3);
  EXPECT_EQ(infoValue(r3, "Swirler", "cacheHit"), 0.0);
}

TEST_F(ExternalTest, CacheKeyIsStable) {
  EXPECT_EQ(external::cacheKey({{"a", 10.0}, {"b", 20.0}}), external::cacheKey({{"b", 20.0}, {"a", 10.0}}));
  EXPECT_EQ(external::cacheKey({{"a", 0.1 + 0.2}}), external::cacheKey({{"a", 0.3}}));   // 12 significant digits
  EXPECT_NE(external::cacheKey({{"a", 10.0}}), external::cacheKey({{"a", 10.5}}));
  EXPECT_EQ(external::cacheKey({{"a", 1.0}}).size(), 16u);
}

TEST_F(ExternalTest, OkFalseIsAFeatureError) {
  Document d = makeDoc(boxStep, "fail");
  ModelResult r = regenerate(d);
  EXPECT_FALSE(r.ok);
  const FeatureStatus* st = statusOf(r, "Swirler");
  ASSERT_NE(st, nullptr);
  EXPECT_FALSE(st->ok);
  EXPECT_NE(st->message.find("test hatası"), std::string::npos) << st->message;
  EXPECT_TRUE(r.bodies.empty());
  EXPECT_EQ(calls(), 1);
  // the change pipeline sees a failed feature (MODEL.FEATURE_FAILED) and never crashes
  auto vr = mfg::validateChange(d, {}, d.mfg);
  bool featFailed = false;
  for (auto& is : vr.report.issues)
    if (is.ruleId == "MODEL.FEATURE_FAILED" && is.featureId == "Swirler") featFailed = true;
  EXPECT_TRUE(featFailed);
}

TEST_F(ExternalTest, MissingSideFileAndBadGenerator) {
  Document d = makeDoc(boxStep, "nojson");
  ModelResult r = regenerate(d);
  ASSERT_FALSE(r.ok);
  EXPECT_NE(statusOf(r, "Swirler")->message.find("yan dosya"), std::string::npos) << statusOf(r, "Swirler")->message;
  // not cached: the next regeneration calls the generator again
  regenerate(d);
  EXPECT_EQ(calls(), 2);

  Document e = makeDoc(boxStep);
  e.features[0].props["generator"] = "[\"/nonexistent/generator_xyz\"]";
  ModelResult r2 = regenerate(e);
  ASSERT_FALSE(r2.ok);
  EXPECT_NE(statusOf(r2, "Swirler")->message.find("başlatılamadı"), std::string::npos) << statusOf(r2, "Swirler")->message;

  Document g = makeDoc(boxStep);
  g.features[0].props["generator"] = "python -m designloop";
  ModelResult r3 = regenerate(g);
  ASSERT_FALSE(r3.ok);
  EXPECT_NE(statusOf(r3, "Swirler")->message.find("JSON"), std::string::npos);

  Document h = makeDoc(boxStep);
  h.features[0].props["params"] = "a,nope";
  ModelResult r4 = regenerate(h);
  ASSERT_FALSE(r4.ok);
  EXPECT_NE(statusOf(r4, "Swirler")->message.find("nope"), std::string::npos);
}

TEST_F(ExternalTest, TimeoutKillsGenerator) {
  Document d = makeDoc(boxStep, "sleep", "", "1");
  const auto t0 = std::chrono::steady_clock::now();
  ModelResult r = regenerate(d);
  const double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
  ASSERT_FALSE(r.ok);
  EXPECT_NE(statusOf(r, "Swirler")->message.find("zaman aşımı"), std::string::npos) << statusOf(r, "Swirler")->message;
  EXPECT_LT(s, 4.0);
}

TEST_F(ExternalTest, SeveralSolidsFollowSplitBodyRule) {
  Document d = makeDoc(twoBoxStep, "ok", "");
  ModelResult r = regenerate(d);
  ASSERT_TRUE(r.ok) << statusDump(r);
  ASSERT_EQ(r.bodies.size(), 2u) << statusDump(r);
  EXPECT_EQ(r.bodies[0].name, "Swirler:1");
  EXPECT_EQ(r.bodies[1].name, "Swirler:2");
  EXPECT_EQ(r.faces.size(), 12u);
  EXPECT_TRUE(r.faces.count("Swirler.f0"));   // no labels -> "<fid>.f<i>"
  EXPECT_TRUE(r.faces.count("Swirler.f11"));
}

TEST_F(ExternalTest, LocalFeatureOnTopAndMfgEnabled) {
  Document d = makeDoc(boxStep);
  Feature t;
  t.id = "Transform1";
  t.type = FeatureType::Transform;
  t.props["bodies"] = "Swirler";
  t.props["tx"] = "b";
  d.features.push_back(t);
  ModelResult r = regenerate(d);
  ASSERT_TRUE(r.ok) << statusDump(r);
  ASSERT_EQ(r.bodies.size(), 1u);
  EXPECT_TRUE(r.faces.count("Swirler.inlet.0"));   // names survive a later feature
  const auto mp = massProperties(r.shape);
  EXPECT_NEAR(mp.xmin, 20.0, 1e-6);
  // manufacturing checks switched on: the External body is reference geometry by default (mfg=0) -> no crash
  d.mfg.am.enabled = true;
  d.mfg.conv.enabled = true;
  mfg::ValidationResult vr;
  ASSERT_NO_THROW(vr = mfg::validateChange(d, {}, d.mfg));
  EXPECT_TRUE(vr.regenerated);
  for (auto& is : vr.report.issues) EXPECT_NE(is.ruleId.rfind("MODEL.", 0), 0u) << is.ruleId << " " << is.message;
  // mfg=1: the body is checked like any other (must not throw either)
  d.features[0].props["mfg"] = "1";
  ASSERT_NO_THROW(vr = mfg::validateChange(d, {}, d.mfg));
  // body name collision
  Document e = makeDoc(boxStep);
  e.features.push_back(e.features[0]);
  e.features[1].id = "Swirler2";
  ModelResult r2 = regenerate(e);
  EXPECT_FALSE(statusOf(r2, "Swirler2")->ok);
}

TEST_F(ExternalTest, ProgressCallbackOnlyForRealRuns) {
  int started = 0, finished = 0;
  external::setProgressCallback([&](const external::Progress& p) { (p.started ? started : finished)++; });
  Document d = makeDoc(boxStep);
  regenerate(d);
  regenerate(d);
  external::setProgressCallback(nullptr);
  EXPECT_EQ(started, 1);
  EXPECT_EQ(finished, 1);
}

} // namespace
