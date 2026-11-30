// ImportStep ("STEP İçe Aktar") — GUI harness on the REAL MainWindow.
//   Dosya > İçe aktar > STEP… (Ctrl+I) action, the import dialog (OK = ONE undo step: feature + named selections from the
//   STEP face names), feature tree label / "Düzenle" (same dialog, scale edited), "STEP'i yeniden yükle", undo / redo,
//   save (relative path) / reopen, a STEP file changed on disk is picked up by the 2 s poll.
//   pc_gui_harness_import_step          Exit code = number of failed checks.
#include "MainWindow.h"
#include "harness_robust.h"
#include "pc/ImportStep.h"
#include "pc/Model.h"
#include "pc/NamedSelections.h"

#include <BRepAdaptor_Surface.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <Interface_Static.hxx>
#include <STEPCAFControl_Writer.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TDataStd_Name.hxx>
#include <TDocStd_Document.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <XCAFApp_Application.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <gp_Pln.hxx>

#include <QApplication>
#include <QDialog>
#include <QDialogButtonBox>
#include <QFile>
#include <QFileInfo>
#include <QLabel>
#include <QLineEdit>
#include <QMenu>
#include <QPushButton>
#include <QSurfaceFormat>
#include <QTemporaryDir>
#include <QTest>
#include <QTreeWidget>
#include <QUndoStack>
#include <cstdio>
#include <filesystem>
#include <functional>
#include <thread>

namespace {
int g_fail = 0, g_pass = 0;
void check(bool ok, const QString& what) {
  std::printf("[%s] %s\n", ok ? " ok " : "FAIL", qPrintable(what));
  std::fflush(stdout);
  if (ok) ++g_pass;
  else ++g_fail;
  pch::kick();
}
void section(const QString& s) {
  std::printf("\n== %s\n", qPrintable(s));
  std::fflush(stdout);
  pch::kick();
}
bool waitFor(const std::function<bool()>& pred, int timeoutMs) {
  const int limit = timeoutMs * pch::slowFactor();
  for (int t = 0; t < limit; t += 25) {
    if (pred()) return true;
    QTest::qWait(25);
  }
  return pred();
}

// box dx x 60 x 40: inlet (z=0), outlet (top), wall (sides)
bool writeBox(const std::string& path, double dx) {
  Handle(TDocStd_Document) xd;
  XCAFApp_Application::GetApplication()->NewDocument("MDTV-XCAF", xd);
  Handle(XCAFDoc_ShapeTool) st = XCAFDoc_DocumentTool::ShapeTool(xd->Main());
  TopoDS_Shape box = BRepPrimAPI_MakeBox(dx, 60, 40).Shape();
  TDF_Label L = st->AddShape(box, Standard_False);
  TDataStd_Name::Set(L, TCollection_ExtendedString("Kutu", Standard_True));
  for (TopExp_Explorer ex(box, TopAbs_FACE); ex.More(); ex.Next()) {
    gp_Pln pl = BRepAdaptor_Surface(TopoDS::Face(ex.Current())).Plane();
    std::string n = "wall";
    if (std::abs(pl.Axis().Direction().Z()) > 0.9) n = pl.Location().Z() < 1e-6 ? "inlet" : "outlet";
    TDataStd_Name::Set(st->AddSubShape(L, ex.Current()), TCollection_ExtendedString(n.c_str(), Standard_True));
  }
  STEPCAFControl_Writer w;
  Interface_Static::SetCVal("write.step.unit", "MM");
  Interface_Static::SetIVal("write.stepcaf.subshapes.name", 1);
  w.SetNameMode(Standard_True);
  const bool ok = w.Transfer(xd, STEPControl_AsIs) && w.Write(path.c_str()) == IFSelect_RetDone;
  XCAFApp_Application::GetApplication()->Close(xd);
  return ok;
}

QDialog* importDialog(pcd::MainWindow& w) {
  for (QDialog* d : w.findChildren<QDialog*>("importStepDialog"))
    if (d->isVisible()) return d;
  return nullptr;
}
void pressOk(QDialog* d) {
  auto* bb = d->findChild<QDialogButtonBox*>();
  if (bb && bb->button(QDialogButtonBox::Ok)) QTest::mouseClick(bb->button(QDialogButtonBox::Ok), Qt::LeftButton);
}
double volume(const pcd::MainWindow& w) { return pc::model::massProperties(w.modelResult().shape).volume; }
bool hasSel(const pcd::MainWindow& w, const char* n) { return w.document().namedSelection(n) != nullptr; }

void run(pcd::MainWindow& w, const QString& dir) {
  const std::string step = (dir + "/kutu.step").toStdString();
  check(writeBox(step, 100), "STEP (adlı yüzlü kutu) yazıldı");

  section("Dosya > İçe aktar > STEP… (Ctrl+I)");
  QAction* act = w.findChild<QAction*>("actImportStep");
  check(act != nullptr, "actImportStep var");
  if (!act) return;
  check(act->shortcut() == QKeySequence("Ctrl+I"), "kısayol Ctrl+I");
  QMenu* mi = nullptr;
  for (QMenu* m : w.findChildren<QMenu*>("menuImport")) mi = m;
  check(mi && mi->actions().contains(act), "Dosya > İçe aktar menüsünde");
  check(w.findChild<QAction*>("actNewImportStep") != nullptr, "Klasik ▾ > STEP İçe Aktar…");

  w.importStepFile(QString::fromStdString(step));
  check(waitFor([&] { return importDialog(w) != nullptr; }, 3000), "içe aktarma penceresi açıldı");
  QDialog* d = importDialog(w);
  if (!d) return;
  auto* info = d->findChild<QLabel*>("isInfo");
  check(info && info->text().contains("inlet") && info->text().contains("6 yüz"), "bilgi: yüz adları ve sayısı");
  const int undo0 = w.undoStack()->count();
  pressOk(d);
  check(waitFor([&] { return w.document().feature("ImportStep1") != nullptr; }, 10000), "ImportStep1 eklendi");
  check(std::abs(volume(w) - 100 * 60 * 40) < 1e-3, QString("hacim %1").arg(volume(w)));
  check(hasSel(w, "inlet") && hasSel(w, "outlet") && hasSel(w, "wall"), "STEP yüz adları -> adlandırılmış seçimler");
  check(w.undoStack()->count() == undo0 + 1, "tek geri alma adımı");
  check(w.modelResult().faces.count("ImportStep1.inlet.0") == 1, "kalıcı ad ImportStep1.inlet.0");
  {
    bool found = false;
    for (QTreeWidget* tree : w.findChildren<QTreeWidget*>())
      for (QTreeWidgetItem* it : tree->findItems("ImportStep1", Qt::MatchContains | Qt::MatchRecursive, 0))
        found |= it->text(0).contains("STEP: kutu.step");
    check(found, "özellik ağacında 'ImportStep1 (STEP: kutu.step)'");
  }

  section("geri al / yinele");
  w.undoStack()->undo();
  check(waitFor([&] { return w.document().feature("ImportStep1") == nullptr && !hasSel(w, "inlet"); }, 5000),
        "geri al: özellik ve seçimler gitti");
  w.undoStack()->redo();
  check(waitFor([&] { return w.document().feature("ImportStep1") != nullptr && hasSel(w, "inlet"); }, 5000), "yinele");

  section("Düzenle: ölçek 2");
  w.openFeatureEditor("ImportStep1");
  check(waitFor([&] { return importDialog(w) != nullptr; }, 3000), "düzenleme penceresi");
  if ((d = importDialog(w))) {
    auto* sc = d->findChild<QLineEdit*>("isScale");
    check(sc && sc->text() == "1", "ölçek alanı 1");
    if (sc) sc->setText("2");
    check(d->findChild<QPushButton*>("isReload") != nullptr, "'STEP'i yeniden yükle' düğmesi");
    pressOk(d);
    const bool x8 = waitFor([&] { return std::abs(volume(w) - 8 * 100 * 60 * 40) < 1e-2; }, 10000);
    check(x8, QString("hacim x8: %1").arg(volume(w)));
    check(w.document().feature("ImportStep1")->prop("scale") == "2", "scale=2 kaydedildi");
  }

  section("kaydet (göreli yol) / yeniden aç");
  const QString pcad = dir + "/parca.pcad";
  {
    pc::Document doc = w.document();
    std::string err;
    check(pc::saveDocument(doc, pcad.toStdString(), &err), "kaydedildi");
    QFile f(pcad);
    f.open(QIODevice::ReadOnly);
    check(QString::fromUtf8(f.readAll()).contains("\"path\": \"kutu.step\""), ".pcad'de göreli yol");
  }
  check(w.openFile(pcad), "yeniden açıldı");
  check(std::abs(volume(w) - 8 * 100 * 60 * 40) < 1e-2 && hasSel(w, "wall"), "açılan belge: hacim ve seçimler");

  section("diskte değişen STEP (2 s yoklama)");
  QTest::qWait(2500);   // first poll records the stamps
  writeBox(step, 50);
  std::filesystem::last_write_time(std::filesystem::u8path(step),
                                   std::filesystem::last_write_time(std::filesystem::u8path(step)) + std::chrono::seconds(5));
  const bool changedOk = waitFor([&] { return std::abs(volume(w) - 8 * 50 * 60 * 40) < 1e-2; }, 8000);
  check(changedOk, QString("değişen dosya okundu, hacim %1").arg(volume(w)));

  section("STEP'i yeniden yükle / eksik dosya");
  QString err;
  const bool reloaded = w.reloadImportStep("ImportStep1", &err);
  check(reloaded, "yeniden yükle " + err);
  QFile::remove(QString::fromStdString(step));
  pc::model::importstep::clearCache();
  const bool failed = !w.reloadImportStep("ImportStep1", &err);
  check(failed && err.contains("bulunamadı"), "eksik dosya: " + err);
}
} // namespace

int main(int argc, char** argv) {
  QSurfaceFormat fmt;
  fmt.setVersion(3, 3);
  fmt.setProfile(QSurfaceFormat::CoreProfile);
  fmt.setDepthBufferSize(24);
  QSurfaceFormat::setDefaultFormat(fmt);
  QCoreApplication::setAttribute(Qt::AA_DontUseNativeDialogs);
  QApplication app(argc, argv);
  QApplication::setApplicationName("pc_gui_harness_import_step");   // no layout persistence
  pch::checkFn() = [](bool ok, const QString& s) { check(ok, s); };
  pch::startWatchdog([] { return g_fail; });
  QTemporaryDir tmp;
  pcd::MainWindow w;
  w.setAutoYes(true);
  w.resize(1500, 950);
  w.show();
  QTest::qWaitForWindowExposed(&w);
  QTest::qWait(300);
  run(w, tmp.path());
  std::printf("\n%d passed, %d failed\n", g_pass, g_fail);
  std::fflush(stdout);
  return g_fail;
}
