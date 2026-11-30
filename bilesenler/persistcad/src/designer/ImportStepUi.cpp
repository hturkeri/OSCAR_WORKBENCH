// MainWindow: ImportStep ("STEP İçe Aktar", pc/Feature.h, src/model/pc/ImportStep.h).
//  * Dosya > İçe aktar > STEP… (Ctrl+I), Klasik ▾ > STEP İçe Aktar…: file dialog -> feature dialog -> ONE undo step
//    (the feature + the named selections made from the STEP face names)
//  * feature tree: Düzenle (same dialog), "STEP'i yeniden yükle"
//  * a changed STEP file (mtime / size, polled every 2 s while the document has ImportStep features) is read again:
//    the model is regenerated and new STEP face names become named selections (one undo step, "STEP güncellendi")
#include "Icons.h"
#include "MainWindow.h"
#include "pc/Expression.h"
#include "pc/ImportFile.h"
#include "pc/ImportStep.h"

#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDir>
#include <QFileDialog>
#include <QFileInfo>
#include <QFormLayout>
#include <QGridLayout>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QMenu>
#include <QMessageBox>
#include <QPushButton>
#include <QStatusBar>
#include <QVBoxLayout>

#include <algorithm>
#include <filesystem>

namespace pcd {

using namespace pc;

namespace {
long long mtimeOf(const std::string& p, long long* size) {
  std::error_code ec;
  const auto fp = std::filesystem::u8path(p);
  auto t = std::filesystem::last_write_time(fp, ec);
  if (ec) return -1;
  *size = (long long)std::filesystem::file_size(fp, ec);
  return (long long)t.time_since_epoch().count();
}
QString q(const std::string& s) { return QString::fromStdString(s); }
} // namespace

bool MainWindow::syncImportSelections(Document& cand, QStringList* log) {
  std::vector<std::string> l;
  bool changed = false;
  try {
    changed = model::importstep::syncSelections(cand, &l);
  } catch (...) {
  }
  if (log)
    for (auto& s : l) *log << q(s);
  return changed;
}

void MainWindow::createImportStepActions() {
  actImportStep_ = new QAction(makeIcon("open", 16), "STEP...", this);
  actImportStep_->setObjectName("actImportStep");
  actImportStep_->setIconText("STEP");
  actImportStep_->setToolTip("STEP İçe Aktar: bir STEP dosyasını gövde(ler) olarak ekler; STEP'teki yüz adları (inlet, outlet, "
                             "wall…) adlandırılmış seçimlere dönüşür. Özellik ağacından yeniden düzenlenebilir.");
  actImportStep_->setShortcut(QKeySequence("Ctrl+I"));
  actImportStep_->setShortcutContext(Qt::WindowShortcut);
  addAction(actImportStep_);
  connect(actImportStep_, &QAction::triggered, this, [this] { importStepFile(); });
  if (menuFile_) {
    QMenu* mi = nullptr;
    for (QMenu* m : menuFile_->findChildren<QMenu*>())
      if (m->objectName() == "menuImport") mi = m;
    if (!mi) {
      mi = new QMenu("İçe aktar", menuFile_);
      mi->setObjectName("menuImport");
      mi->setIcon(makeIcon("open", 16));
      QAction* before = nullptr;
      for (QAction* a : menuFile_->actions())
        if (a->menu() && a->menu()->objectName() == "menuExport") before = a;
      menuFile_->insertMenu(before, mi);
    }
    QAction* first = mi->actions().isEmpty() ? nullptr : mi->actions().first();
    mi->insertAction(first, actImportStep_);
  }
  if (insertMenu_) {   // Klasik ▾: next to "Bağlı gövde"
    QAction* after = nullptr;
    for (QAction* a : insertMenu_->actions())
      if (a->objectName() == "actNewExternal") after = a;
    QAction* a = new QAction(makeIcon("open", 16), "STEP İçe Aktar...", this);
    a->setObjectName("actNewImportStep");
    connect(a, &QAction::triggered, this, [this] { importStepFile(); });
    const auto acts = insertMenu_->actions();
    const int i = after ? int(acts.indexOf(after)) : -1;
    insertMenu_->insertAction(i >= 0 && i + 1 < acts.size() ? acts[i + 1] : nullptr, a);
  }
  importPoll_ = new QTimer(this);
  importPoll_->setObjectName("importStepPoll");
  importPoll_->setInterval(2000);
  connect(importPoll_, &QTimer::timeout, this, [this] { pollImportFiles(); });
  importPoll_->start();
}

void MainWindow::importStepFile(const QString& path0) {
  if (sketching_) return;
  QString path = path0;
  if (path.isEmpty()) {
    const QString dir = doc_.baseDir.empty() ? QString() : q(doc_.baseDir);
    path = QFileDialog::getOpenFileName(this, "STEP İçe Aktar", dir, "STEP (*.step *.stp *.STEP *.STP);;Tüm dosyalar (*)");
    if (path.isEmpty()) return;
  }
  Feature f;
  f.type = FeatureType::ImportStep;
  f.id = doc_.uniqueFeatureId(FeatureType::ImportStep);
  const std::string abs = QFileInfo(path).absoluteFilePath().toStdString();
  f.props["path"] = importfile::storedPath(abs, doc_.baseDir, true);
  f.props["absPath"] = abs;
  openImportStepDialog(f, true);
}

void MainWindow::openImportStepDialog(const Feature& f0, bool isNew) {
  auto* dlg = new QDialog(this);
  dlg->setObjectName("importStepDialog");
  dlg->setAttribute(Qt::WA_DeleteOnClose);
  dlg->setWindowTitle(QString("STEP İçe Aktar — %1").arg(q(f0.id)));
  dlg->resize(620, 0);
  auto* v = new QVBoxLayout(dlg);
  auto* form = new QFormLayout;
  // file
  auto* ePath = new QLineEdit(q(f0.prop("path")));
  ePath->setObjectName("isPath");
  ePath->setToolTip("STEP dosyası: belgenin klasörüne göre göreli ya da mutlak yol");
  auto* bBrowse = new QPushButton("Gözat...");
  bBrowse->setObjectName("isBrowse");
  auto* hp = new QHBoxLayout;
  hp->addWidget(ePath, 1);
  hp->addWidget(bBrowse);
  form->addRow("Dosya:", hp);
  auto* cRel = new QCheckBox("Belgeye göre göreli yol olarak kaydet");
  cRel->setObjectName("isRelative");
  cRel->setChecked(f0.prop("relative", "1") != "0");
  cRel->setToolTip("Açık: .pcad kaydedilirken yol belgenin klasörüne göre yazılır (klasör taşınınca da bulunur). "
                   "Kapalı: mutlak yol. Son bilinen mutlak yol her zaman yedek olarak saklanır.");
  form->addRow("", cRel);
  // units / placement
  auto* cUnit = new QComboBox;
  cUnit->setObjectName("isUnit");
  cUnit->addItem("Dosyadaki birim (otomatik)", "auto");
  cUnit->addItem("mm", "mm");
  cUnit->addItem("cm", "cm");
  cUnit->addItem("m", "m");
  cUnit->addItem("inç", "in");
  cUnit->addItem("ft", "ft");
  cUnit->setToolTip("Otomatik: STEP'te bildirilen uzunluk birimi mm'ye çevrilir. Diğerleri: dosyadaki sayılar bu birimde okunur "
                    "(birimi yanlış yazılmış dosyalar için).");
  {
    const int i = cUnit->findData(q(f0.prop("unit", "auto")));
    cUnit->setCurrentIndex(i < 0 ? 0 : i);
  }
  form->addRow("Birim:", cUnit);
  auto mk = [&](const char* key, const char* def, const char* obj, const QString& tip) {
    auto* e = new QLineEdit(q(f0.prop(key, def)));
    e->setObjectName(obj);
    e->setToolTip(tip);
    return e;
  };
  const QString exprTip = "İfade: sayı ya da parametre (ör. S, 2*L)";
  auto* eScale = mk("scale", "1", "isScale", "Ek ölçek (orijin etrafında, birim dönüşümünden sonra). " + exprTip);
  form->addRow("Ölçek:", eScale);
  auto* g = new QGridLayout;
  QLineEdit* eT[3];
  QLineEdit* eR[3];
  const char* tk[3] = {"tx", "ty", "tz"};
  const char* rk[3] = {"rx", "ry", "rz"};
  const char* ax[3] = {"X", "Y", "Z"};
  for (int i = 0; i < 3; ++i) {
    eT[i] = mk(tk[i], "0", (std::string("is_") + tk[i]).c_str(), QString("Öteleme %1 (mm). ").arg(ax[i]) + exprTip);
    eR[i] = mk(rk[i], "0", (std::string("is_") + rk[i]).c_str(), QString("%1 ekseni etrafında döndürme (°). ").arg(ax[i]) + exprTip);
    g->addWidget(new QLabel(ax[i]), 0, i * 2);
    g->addWidget(eT[i], 0, i * 2 + 1);
    g->addWidget(new QLabel(ax[i]), 1, i * 2);
    g->addWidget(eR[i], 1, i * 2 + 1);
  }
  auto* gw = new QWidget;
  gw->setLayout(g);
  g->setContentsMargins(0, 0, 0, 0);
  form->addRow("Öteleme (mm) /\nDöndürme (°):", gw);
  // bodies / healing
  auto* cMulti = new QComboBox;
  cMulti->setObjectName("isMultiBody");
  cMulti->addItem("Ayrı gövdeler", "separate");
  cMulti->addItem("Tek gövdede birleştir", "merge");
  cMulti->setCurrentIndex(f0.prop("multiBody", "separate") == "merge" ? 1 : 0);
  form->addRow("Çoklu gövde:", cMulti);
  auto* eBody = new QLineEdit(q(f0.prop("bodyName")));
  eBody->setObjectName("isBodyName");
  eBody->setPlaceholderText("boş: STEP ürün adı ya da özellik adı");
  form->addRow("Gövde adı:", eBody);
  auto* cHeal = new QCheckBox("İyileştir (ShapeFix, yalnız geçersiz şekillere)");
  cHeal->setObjectName("isHeal");
  cHeal->setChecked(f0.prop("heal", "1") != "0");
  auto* cSew = new QCheckBox("Açık yüzleri dik (katı yoksa)");
  cSew->setObjectName("isSew");
  cSew->setChecked(f0.prop("sew", "auto") != "0");
  auto* eTol = mk("sewTol", "0.01", "isSewTol", "Dikiş toleransı (mm). " + exprTip);
  auto* hh = new QHBoxLayout;
  hh->addWidget(cHeal);
  hh->addWidget(cSew);
  hh->addWidget(new QLabel("tolerans:"));
  hh->addWidget(eTol);
  form->addRow("İyileştirme:", hh);
  auto* cNs = new QCheckBox("STEP yüz adlarını adlandırılmış seçimlere dönüştür");
  cNs->setObjectName("isNamedSelections");
  cNs->setChecked(f0.prop("namedSelections", "1") != "0");
  auto* cMfg = new QCheckBox("İmalat denetimine dahil et");
  cMfg->setObjectName("isMfg");
  cMfg->setChecked(f0.prop("mfg", "0") == "1");
  cMfg->setToolTip("Kapalıyken (varsayılan) içe aktarılan gövde referans geometridir: imalat denetimleri onu atlar");
  form->addRow("", cNs);
  form->addRow("", cMfg);
  v->addLayout(form);
  auto* lInfo = new QLabel;
  lInfo->setObjectName("isInfo");
  lInfo->setWordWrap(true);
  lInfo->setTextInteractionFlags(Qt::TextSelectableByMouse);
  v->addWidget(lInfo);
  const std::string baseDir = doc_.baseDir;
  auto updateInfo = [=] {
    Feature t = f0;
    t.props["path"] = ePath->text().trimmed().toStdString();
    QString info;
    try {
      const std::string p = model::importstep::resolvePath(t, baseDir);
      auto d = model::importstep::read(p);
      info = QString("Dosya: %1<br>Birim: %2 · %3 parça · %4 yüz (%5 adlı) · sha %6")
                 .arg(QDir::toNativeSeparators(q(p)).toHtmlEscaped(),
                      d->fileUnit.empty() ? QString("bilinmiyor (mm)") : q(d->fileUnit))
                 .arg(d->parts.size())
                 .arg(d->faceCount)
                 .arg(d->namedFaceCount)
                 .arg(q(d->hash));
      if (!d->names.empty()) {
        QStringList ns;
        for (auto& n : d->names) ns << q(n).toHtmlEscaped();
        info += "<br>Yüz adları: " + ns.join(", ");
      }
    } catch (const std::exception& e) {
      info = "<span style='color:#b00020'>" + QString::fromUtf8(e.what()).toHtmlEscaped() + "</span>";
    }
    if (!isNew)
      for (const auto& st : model_.status)
        if (st.featureId == f0.id)
          info += st.ok ? (st.message.empty() ? QString("<br>Durum: tamam") : "<br>Durum: tamam — " + q(st.message).toHtmlEscaped())
                        : "<br><span style='color:#b00020'>HATA: " + q(st.message).toHtmlEscaped() + "</span>";
    lInfo->setText(info);
  };
  updateInfo();
  connect(ePath, &QLineEdit::editingFinished, dlg, updateInfo);
  connect(bBrowse, &QPushButton::clicked, dlg, [=] {
    QString start = ePath->text();
    if (!start.isEmpty() && QFileInfo(start).isRelative() && !baseDir.empty()) start = q(baseDir) + "/" + start;
    const QString p = QFileDialog::getOpenFileName(dlg, "STEP dosyası seç", start, "STEP (*.step *.stp *.STEP *.STP);;Tüm dosyalar (*)");
    if (p.isEmpty()) return;
    ePath->setText(q(importfile::storedPath(QFileInfo(p).absoluteFilePath().toStdString(), baseDir, cRel->isChecked())));
    updateInfo();
  });
  auto* bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
  if (!isNew) {
    QPushButton* rl = bb->addButton("STEP'i yeniden yükle", QDialogButtonBox::ActionRole);
    rl->setObjectName("isReload");
    const std::string id = f0.id;
    connect(rl, &QPushButton::clicked, dlg, [this, dlg, id] {
      dlg->close();
      reloadImportStep(id);
    });
  }
  v->addWidget(bb);
  connect(bb, &QDialogButtonBox::rejected, dlg, &QDialog::reject);
  connect(bb, &QDialogButtonBox::accepted, dlg, [=] {
    // expressions must evaluate with the current parameters
    ParamValues vals;
    try {
      vals = doc_.evaluateParams();
    } catch (...) {
    }
    QStringList bad;
    auto chk = [&](QLineEdit* e, const QString& what) {
      const std::string t = e->text().trimmed().toStdString();
      if (t.empty()) return;
      try {
        evalWith(t, vals);
      } catch (const std::exception& ex) {
        bad << QString("%1: %2").arg(what, QString::fromUtf8(ex.what()));
      }
    };
    chk(eScale, "Ölçek");
    for (int i = 0; i < 3; ++i) {
      chk(eT[i], QString("Öteleme %1").arg(ax[i]));
      chk(eR[i], QString("Döndürme %1").arg(ax[i]));
    }
    chk(eTol, "Dikiş toleransı");
    if (ePath->text().trimmed().isEmpty()) bad << "Dosya seçilmedi";
    if (!bad.isEmpty()) {
      QMessageBox::warning(dlg, "STEP İçe Aktar", bad.join("\n"));
      return;
    }
    Feature nf = f0;
    auto put = [&](const char* k, const QString& t, const char* def) {
      const QString s = t.trimmed();
      if (s.isEmpty() || s == def) nf.props.erase(k);
      else nf.props[k] = s.toStdString();
    };
    const std::string newPath = ePath->text().trimmed().toStdString();
    if (newPath != f0.prop("path")) {   // a new file: remember its absolute path, forget the embedded copy
      Feature t = f0;
      t.props["path"] = newPath;
      t.props.erase("embedded");
      t.props.erase("absPath");
      const std::string abs = importfile::absoluteOf(t, baseDir);
      if (std::filesystem::u8path(abs).is_absolute()) nf.props["absPath"] = abs;
      nf.props.erase("embedded");
      nf.props.erase("embeddedName");
    }
    nf.props["path"] = newPath;
    nf.props["relative"] = cRel->isChecked() ? "1" : "0";
    put("unit", cUnit->currentData().toString(), "auto");
    put("scale", eScale->text(), "1");
    for (int i = 0; i < 3; ++i) {
      put(tk[i], eT[i]->text(), "0");
      put(rk[i], eR[i]->text(), "0");
    }
    put("multiBody", cMulti->currentData().toString(), "separate");
    put("bodyName", eBody->text(), "");
    if (cHeal->isChecked()) nf.props.erase("heal");
    else nf.props["heal"] = "0";
    if (cSew->isChecked()) nf.props.erase("sew");
    else nf.props["sew"] = "0";
    put("sewTol", eTol->text(), "0.01");
    if (cNs->isChecked()) nf.props.erase("namedSelections");
    else nf.props["namedSelections"] = "0";
    if (cMfg->isChecked()) nf.props["mfg"] = "1";
    else nf.props.erase("mfg");
    Document cand = doc_;
    const int savedRollback = rollback_;
    if (isNew) {
      nf.id = cand.uniqueFeatureId(FeatureType::ImportStep);
      const int idx = rollback_ >= 0 ? rollback_ + 1 : int(cand.features.size());
      cand.features.insert(cand.features.begin() + std::min<int>(idx, int(cand.features.size())), nf);
      if (rollback_ >= 0) rollback_ = idx;
    } else {
      Feature* f = cand.feature(nf.id);
      if (!f) {
        dlg->reject();
        return;
      }
      *f = nf;
    }
    QApplication::setOverrideCursor(Qt::WaitCursor);
    QStringList log;
    syncImportSelections(cand, &log);   // named STEP faces -> named selections, same undo step
    QApplication::restoreOverrideCursor();
    dlg->hide();
    if (tryCommit(cand, QString("%1 %2").arg(isNew ? "Ekle:" : "Düzenle:", q(nf.id)))) {
      if (!log.isEmpty()) statusBar()->showMessage(log.join(" · "), 10000);
      dlg->accept();
    } else {
      rollback_ = savedRollback;
      dlg->show();   // keep the user's input
    }
  });
  dlg->show();
}

bool MainWindow::reloadImportStep(const std::string& id, QString* errOut) {
  const Feature* f = doc_.feature(id);
  auto fail = [&](const QString& m) {
    if (errOut) *errOut = m;
    statusBar()->showMessage(m, 8000);
    return false;
  };
  if (!f || f->type != FeatureType::ImportStep) return fail("STEP İçe Aktar özelliği bulunamadı: " + q(id));
  model::importstep::clearCache();
  Document cand = doc_;
  QStringList log;
  if (syncImportSelections(cand, &log)) {
    commitNoValidate(cand, "STEP güncellendi: " + q(id));
  } else {
    regenerateModel();
    refreshAll(true);
    runCheck();
  }
  for (const auto& st : model_.status)
    if (st.featureId == id && !st.ok) return fail(q(st.message));
  statusBar()->showMessage(QString("%1 yeniden yüklendi").arg(q(id)) + (log.isEmpty() ? QString() : " · " + log.join(" · ")), 8000);
  return true;
}

void MainWindow::pollImportFiles() {
  bool any = false;
  for (const auto& f : doc_.features) any |= f.type == FeatureType::ImportStep;
  if (!any) {
    importStamps_.clear();
    return;
  }
  if (sketching_ || QApplication::activeModalWidget() || findChild<QDialog*>("importStepDialog")) return;
  std::map<std::string, std::pair<long long, long long>> now;
  for (const auto& f : doc_.features) {
    if (f.type != FeatureType::ImportStep || f.suppressed || !f.prop("embedded").empty()) continue;
    const std::string p = importfile::resolve(f, doc_.baseDir);
    if (p.empty()) continue;
    long long sz = 0;
    const long long mt = mtimeOf(p, &sz);
    now[p] = {mt, sz};
  }
  bool changed = false;
  for (const auto& [p, st] : now) {
    auto it = importStamps_.find(p);
    if (it != importStamps_.end() && it->second != st) changed = true;
  }
  importStamps_ = now;
  if (!changed) return;
  Document cand = doc_;
  QStringList log;
  if (syncImportSelections(cand, &log)) {
    commitNoValidate(cand, "STEP güncellendi");
  } else {
    regenerateModel();
    refreshAll(true);
    runCheck();
  }
  statusBar()->showMessage("STEP dosyası değişti, model güncellendi" + (log.isEmpty() ? QString() : " · " + log.join(" · ")), 8000);
}

} // namespace pcd
