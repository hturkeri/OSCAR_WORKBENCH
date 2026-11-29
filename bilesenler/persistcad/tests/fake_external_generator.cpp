// Fake External generator for tests/test_external.cpp (stands in for `python -m designloop cad-build`).
//   fake_external_generator --src <ready.step> --count <counter.txt> [--mode ok|fail|nojson|sleep]
//                           [--sleep S] [--labels a,b,...] --in <in.json> --out <out.step>
// Copies <ready.step> to <out>, writes "<out stem>.json" ({"ok", "errors", "warnings", "faces"}) and appends one
// line to <counter.txt> (the test counts generator calls). --labels: face labels in TopExp_Explorer order.
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <thread>

namespace fs = std::filesystem;

int main(int argc, char** argv) {
  std::string src, count, mode = "ok", in, out, labels;
  double sleepS = 0;
  for (int i = 1; i + 1 < argc; ++i) {
    const std::string a = argv[i];
    if (a == "--src") src = argv[++i];
    else if (a == "--count") count = argv[++i];
    else if (a == "--mode") mode = argv[++i];
    else if (a == "--sleep") sleepS = std::atof(argv[++i]);
    else if (a == "--labels") labels = argv[++i];
    else if (a == "--in") in = argv[++i];
    else if (a == "--out") out = argv[++i];
  }
  std::cout << "fake generator: mode=" << mode << " in=" << in << " out=" << out << std::endl;
  if (!count.empty()) {
    std::ofstream c(fs::u8path(count), std::ios::app);
    c << in << "\n";
  }
  if (in.empty() || out.empty()) {
    std::cerr << "--in/--out missing\n";
    return 2;
  }
  {
    std::ifstream i(fs::u8path(in));
    std::stringstream ss;
    ss << i.rdbuf();
    if (ss.str().find("\"values\"") == std::string::npos) {
      std::cerr << "input has no values\n";
      return 2;
    }
  }
  if (mode == "sleep") std::this_thread::sleep_for(std::chrono::milliseconds(int(sleepS * 1000)));
  if (mode == "nojson") {
    std::cerr << "simulated crash\n";
    return 3;
  }
  std::error_code ec;
  fs::copy_file(fs::u8path(src), fs::u8path(out), fs::copy_options::overwrite_existing, ec);
  if (ec) {
    std::cerr << "copy failed: " << ec.message() << "\n";
    return 4;
  }
  fs::path side = fs::u8path(out);
  side.replace_extension(".json");
  std::ofstream j(side);
  const bool ok = mode != "fail";
  j << "{\"ok\": " << (ok ? "true" : "false") << ", \"errors\": [";
  if (!ok) j << "\"CAD denetimi: test hatası\"";
  j << "], \"warnings\": [], \"faces\": [";
  std::stringstream ls(labels);
  std::string t;
  bool first = true;
  while (std::getline(ls, t, ',')) {
    j << (first ? "" : ", ") << "\"" << t << "\"";
    first = false;
  }
  j << "]}\n";
  return 0;
}
