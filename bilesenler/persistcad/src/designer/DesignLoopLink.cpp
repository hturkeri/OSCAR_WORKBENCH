// MainWindow: designLoop link (OSCARCAD). designLoop contract: docs/OSCARCAD_SOZLESME.md (§2 .pcad, §3 External,
// §4 "designLoop için kaydet").
//  * "designLoop için kaydet" (only while DESIGNLOOP_SAVE_TO is set): saves the .pcad, then writes every parameter
//    with its evaluated value to $DESIGNLOOP_SAVE_TO atomically (QSaveFile = temporary file + rename).
//  * External ("Bağlı gövde") feature dialog, "Yeniden üret (önbelleği yok say)", busy cursor + status bar message
//    while the generator runs (pc::model::external progress callback).
//  * Parameter table: group filter + search, rows ordered by group, description as tooltip.
#include "Icons.h"
#include "MainWindow.h"
#include "Ribbon.h"
#include "pc/Expression.h"
#include "pc/External.h"

#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QDateTime>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDir>
#include <QFileInfo>
#include <QFormLayout>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QMessageBox>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QRegularExpression>
#include <QSaveFile>
#include <QSignalBlocker>
#include <QStatusBar>
#include <QThread>
#include <QTimer>
#include <QToolBar>
#include <QToolButton>
#include <QVBoxLayout>

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <cstdio>

using namespace pc;

namespace pcd {

namespace {
const char* kNoGroup = "\x01(grupsuz)";

const char* kindName(ParamKind k) {
  switch (k) {
    case ParamKind::Length: return "length";
    case ParamKind::Angle: return "angle";
    case ParamKind::Count: return "count";
    default: return "scalar";
  }
}

bool kindFromName(const QString& t0, ParamKind* out) {
  const QString t = t0.trimmed().toLower();
  if (t.isEmpty() || t == "length" || t == "mm") *out = ParamKind::Length;
  else if (t == "angle" || t == "°" || t == "deg") *out = ParamKind::Angle;
  else if (t == "count" || t == "adet" || t == "int") *out = ParamKind::Count;
  else if (t == "scalar" || t == "-") *out = ParamKind::Scalar;
  else return false;
  return true;
}

nlohmann::json numOrNull(double v) { return std::isfinite(v) ? nlohmann::json(v) : nlohmann::json(nullptr); }
} // namespace

// ------------------------------------------------------------------------------------------------ actions
QString MainWindow::designLoopSaveTo() { return qEnvironmentVariable("DESIGNLOOP_SAVE_TO").trimmed(); }

void MainWindow::createDesignLoopActions() {
  // busy cursor + status bar while an External generator runs (cache hits report nothing). repaint() instead of
  // processEvents(): no re-entrant regeneration from queued timers while the model is being built.
  model::external::setProgressCallback([this](const model::external::Progress& p) {
    if (QThread::currentThread() != thread()) return;
    const QString fid = QString::fromStdString(p.featureId);
    if (p.started) {
      ++externalBusy_;
      QApplication::setOverrideCursor(Qt::WaitCursor);
      statusBar()->showMessage(QString("%1 üretiliyor…").arg(fid));
      statusBar()->repaint();
    } else {
      if (externalBusy_ > 0) {
        --externalBusy_;
        QApplication::restoreOverrideCursor();
      }
      statusBar()->showMessage(p.ok ? QString("%1 üretildi (%2 s)").arg(fid).arg(p.seconds, 0, 'f', 1)
                                    : QString("%1 üretimi başarısız (%2 s)").arg(fid).arg(p.seconds, 0, 'f', 1),
                               6000);
    }
  });
  if (designLoopSaveTo().isEmpty()) return;
  actDesignLoopSave_ = new QAction(makeIcon("save", 32), "designLoop için kaydet", this);
  actDesignLoopSave_->setObjectName("actDesignLoopSave");
  actDesignLoopSave_->setIconText("designLoop\niçin kaydet");
  actDesignLoopSave_->setToolTip(QString("designLoop için kaydet: belgeyi kaydeder ve tüm parametreleri değerlendirilmiş "
                                         "değerleriyle designLoop'a gönderir\n(%1)")
                                     .arg(QDir::toNativeSeparators(designLoopSaveTo())));
  connect(actDesignLoopSave_, &QAction::triggered, this, [this] { saveForDesignLoop(); });
}

void MainWindow::addDesignLoopRibbonGroup() {
  if (!actDesignLoopSave_ || !ribbon_) return;
  RibbonGroup* g = ribbon_->addGroup("design", "designLoop", "designLoop");
  g->setCollapsePriority(-1);
  if (QToolButton* b = g->addLarge(actDesignLoopSave_)) {
    b->setObjectName("designLoopSaveButton");
    b->setStyleSheet("QToolButton { background:#1f7a3a; color:white; font-weight:bold; border:1px solid #145226;"
                     " border-radius:3px; padding:2px; } QToolButton:hover { background:#23903f; }");
  }
  ribbon_->quickAccessBar()->addAction(actDesignLoopSave_);
}

// ------------------------------------------------------------------------------------------------ save (§4)
bool MainWindow::saveForDesignLoop(QString* errOut) {
  auto fail = [&](const QString& m) {
    if (errOut) *errOut = m;
    if (autoYes_) std::fprintf(stderr, "designLoop için kaydet: %s\n", qPrintable(m));
    else QMessageBox::warning(this, "designLoop için kaydet", m);
    statusBar()->showMessage("designLoop'a kaydedilmedi: " + m.section('\n', 0, 0), 8000);
    return false;
  };
  const QString target = designLoopSaveTo();
  if (target.isEmpty()) return fail("DESIGNLOOP_SAVE_TO ortam değişkeni tanımlı değil.");
  if (sketching_ && !resolveOpenSketch(false)) return fail("Açık sketch kaydedilemedi.");
  // 1. parameters must evaluate (nothing is written otherwise)
  std::vector<ParamError> errs;
  const auto vals = doc_.params.evaluate(&errs);
  if (!vals) {
    QStringList l;
    for (const auto& e : errs) l << QString::fromStdString((e.param.empty() ? std::string() : e.param + ": ") + e.message);
    return fail("Parametreler değerlendirilemedi, designLoop'a kaydedilmedi:\n" + l.join('\n'));
  }
  // 1b. range / integer check (ParamTable::checkRanges: min, max, 'count' must be integral) — nothing is written otherwise.
  // (Applying an out-of-range change in the pipeline stays as it was; only the designLoop hand-off is refused.)
  {
    const auto rerrs = doc_.params.checkRanges(*vals);
    if (!rerrs.empty()) {
      QStringList l;
      for (const auto& e : rerrs) l << QString::fromStdString(e.message);
      return fail(QString("Parametre aralığı / tamsayı denetimi başarısız (%1 ihlal), designLoop'a kaydedilmedi:\n").arg(rerrs.size()) + l.join('\n'));
    }
  }
  // 2. the document itself (its own path, e.g. swirler.pcad)
  if (path_.isEmpty()) {
    if (autoYes_) return fail("Belgenin dosya yolu yok (önce Farklı Kaydet).");
    if (!fileSaveAs()) return fail("Belge kaydedilmedi.");
  } else if (!fileSave()) {
    return fail("Belge kaydedilemedi: " + path_);
  }
  // 3. parameter file, atomic
  nlohmann::json j;
  j["schema"] = "designloop-oscarcad/1";
  j["saved_at"] = QDateTime::currentDateTime().toString(Qt::ISODateWithMs).toStdString();
  j["pcad"] = QDir::toNativeSeparators(QFileInfo(path_).absoluteFilePath()).toStdString();
  j["parameters"] = nlohmann::json::array();
  for (const auto& p : doc_.params.all()) {
    auto it = vals->find(p.name);
    j["parameters"].push_back({{"name", p.name},
                               {"expr", p.expression},
                               {"value", it != vals->end() ? nlohmann::json(it->second) : nlohmann::json(nullptr)},
                               {"kind", kindName(p.kind)},
                               {"min", numOrNull(p.minValue)},
                               {"max", numOrNull(p.maxValue)},
                               {"description", p.description},
                               {"label", p.label},
                               {"group", p.group},
                               {"step", p.step},
                               {"exposed", p.exposed}});
  }
  const QFileInfo ti(target);
  QDir().mkpath(ti.absolutePath());
  QSaveFile f(ti.absoluteFilePath());   // writes a temporary file in the same folder, commit() renames it
  if (!f.open(QIODevice::WriteOnly)) return fail("Dosya açılamadı: " + target + " (" + f.errorString() + ")");
  const QByteArray bytes = QByteArray::fromStdString(j.dump(1) + "\n");
  if (f.write(bytes) != bytes.size()) {
    f.cancelWriting();
    return fail("Dosya yazılamadı: " + target);
  }
  if (!f.commit()) return fail("Dosya yazılamadı: " + target + " (" + f.errorString() + ")");
  if (errOut) errOut->clear();
  statusBar()->showMessage(QString("designLoop'a kaydedildi: %1 parametre → %2").arg(doc_.params.all().size()).arg(ti.fileName()), 6000);
  return true;
}

bool MainWindow::addParameterFromCli(const QString& name, const QString& expr, const QString& kind, QString* err) {
  auto fail = [&](const QString& m) { if (err) *err = m; return false; };
  ParamKind k;
  if (!kindFromName(kind, &k)) return fail("bilinmeyen tür '" + kind + "' (length|angle|count|scalar)");
  if (!ParamTable::isValidName(name.toStdString())) return fail("geçersiz parametre adı '" + name + "'");
  if (doc_.params.find(name.toStdString())) return fail("parametre zaten var: " + name);
  Document cand = doc_;
  Parameter p;
  p.name = name.toStdString();
  p.expression = expr.toStdString();
  p.kind = k;
  cand.params.add(p);
  if (!tryCommit(cand, "Parametre ekle: " + name)) return fail("değişiklik reddedildi: " + property("sc23.commitError").toString());
  std::vector<ParamError> errs;
  if (!doc_.params.evaluate(&errs)) return fail("parametreler değerlendirilemedi: " + QString::fromStdString(errs.empty() ? "" : errs[0].message));
  return true;
}

void MainWindow::setParameterGroupFilter(const QString& group) {
  if (!paramGroupFilter_) return;
  const int i = paramGroupFilter_->findData(group);
  paramGroupFilter_->setCurrentIndex(i >= 0 ? i : 0);
  applyParamFilter();
}

// ------------------------------------------------------------------------------------------------ parameter table
void MainWindow::buildParamFilterRow(QBoxLayout* into) {
  auto* row = new QHBoxLayout;
  row->setSpacing(4);
  auto* lbl = new QLabel("Grup:");
  paramGroupFilter_ = new QComboBox;
  paramGroupFilter_->setObjectName("paramGroupFilter");
  paramGroupFilter_->setToolTip("Parametreleri gruba göre süz (designLoop swirler parametreleri: Primer swirler, Sekonder swirler, Venturi, …)");
  paramGroupFilter_->setSizeAdjustPolicy(QComboBox::AdjustToContents);
  paramGroupFilter_->addItem("Tüm gruplar", QString());
  paramSearch_ = new QLineEdit;
  paramSearch_->setObjectName("paramSearch");
  paramSearch_->setPlaceholderText("Ara (ad, etiket, açıklama)…");
  paramSearch_->setClearButtonEnabled(true);
  row->addWidget(lbl);
  row->addWidget(paramGroupFilter_, 1);
  row->addWidget(paramSearch_, 1);
  into->addLayout(row);
  connect(paramGroupFilter_, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [this] { applyParamFilter(); });
  connect(paramSearch_, &QLineEdit::textChanged, this, [this] { applyParamFilter(); });
}

void MainWindow::refreshParamGroupFilter() {
  if (!paramModel_) return;
  // description as tooltip (name, expression, label, description cells); the value cell keeps its error text
  bool anyGroup = false, anyUngrouped = false;
  QStringList groups;
  for (int r = 0; r < paramModel_->rowCount(); ++r) {
    QStandardItem* it0 = paramModel_->item(r, 0);
    if (!it0) continue;
    const Parameter* p = doc_.params.find(it0->data(Qt::UserRole).toString().toStdString());
    if (!p) continue;
    if (p->group.empty()) anyUngrouped = true;
    else {
      anyGroup = true;
      const QString g = QString::fromStdString(p->group);
      if (!groups.contains(g)) groups << g;
    }
    QString tip = QString::fromStdString(p->label.empty() ? p->name : p->label + " (" + p->name + ")");
    if (!p->description.empty()) tip += "\n" + QString::fromStdString(p->description);
    if (!p->group.empty()) tip += "\nGrup: " + QString::fromStdString(p->group);
    for (int c : {0, 1, 7, 8, 9})
      if (QStandardItem* it = paramModel_->item(r, c)) it->setToolTip(tip);
    if (QStandardItem* v = paramModel_->item(r, 2); v && v->toolTip().isEmpty()) v->setToolTip(tip);
  }
  if (paramGroupFilter_) {
    const QString cur = paramGroupFilter_->currentData().toString();
    QSignalBlocker b(paramGroupFilter_);
    paramGroupFilter_->clear();
    paramGroupFilter_->addItem("Tüm gruplar", QString());
    for (const QString& g : groups) paramGroupFilter_->addItem(g, g);
    if (anyGroup && anyUngrouped) paramGroupFilter_->addItem("(grupsuz)", QString::fromLatin1(kNoGroup));
    const int i = paramGroupFilter_->findData(cur);
    paramGroupFilter_->setCurrentIndex(i >= 0 ? i : 0);
    paramGroupFilter_->setEnabled(anyGroup);
  }
  applyParamFilter();
}

void MainWindow::applyParamFilter() {
  if (!paramModel_ || !paramView_) return;
  const QString g = paramGroupFilter_ ? paramGroupFilter_->currentData().toString() : QString();
  const QString q = paramSearch_ ? paramSearch_->text().trimmed() : QString();
  int shown = 0;
  for (int r = 0; r < paramModel_->rowCount(); ++r) {
    QStandardItem* it0 = paramModel_->item(r, 0);
    const Parameter* p = it0 ? doc_.params.find(it0->data(Qt::UserRole).toString().toStdString()) : nullptr;
    bool vis = true;
    if (p && !g.isEmpty()) vis = g == QString::fromLatin1(kNoGroup) ? p->group.empty() : QString::fromStdString(p->group) == g;
    if (p && vis && !q.isEmpty())
      vis = QString::fromStdString(p->name).contains(q, Qt::CaseInsensitive) ||
            QString::fromStdString(p->label).contains(q, Qt::CaseInsensitive) ||
            QString::fromStdString(p->description).contains(q, Qt::CaseInsensitive);
    paramView_->setRowHidden(r, !vis);
    if (vis) ++shown;
  }
  if (paramSearch_)
    paramSearch_->setToolTip(QString("%1 / %2 parametre gösteriliyor").arg(shown).arg(paramModel_->rowCount()));
}

// ------------------------------------------------------------------------------------------------ External
bool MainWindow::regenerateExternal(const std::string& id, QString* errOut) {
  const Feature* f = doc_.feature(id);
  auto fail = [&](const QString& m) {
    if (errOut) *errOut = m;
    statusBar()->showMessage(m, 8000);
    return false;
  };
  if (!f || f->type != FeatureType::External) return fail("Bağlı gövde özelliği bulunamadı: " + QString::fromStdString(id));
  try {
    const ParamValues vals = doc_.evaluateParams();
    model::external::invalidate(*f, vals);
  } catch (const std::exception& e) {
    return fail(QString("Yeniden üretilemedi: %1").arg(e.what()));
  }
  regenerateModel();
  refreshAll(true);
  runCheck();
  for (const auto& st : model_.status)
    if (st.featureId == id && !st.ok) return fail(QString::fromStdString(st.message));
  statusBar()->showMessage(QString("%1 yeniden üretildi (%2 ms)").arg(QString::fromStdString(id)).arg(regenMs_, 0, 'f', 0), 6000);
  return true;
}

void MainWindow::openExternalDialog(const std::string& id) {
  const Feature* f = doc_.feature(id);
  if (f && f->type == FeatureType::External) openExternalFeatureDialog(*f, false);
}

void MainWindow::openExternalFeatureDialog(const Feature& f0, bool isNew) {
  auto* dlg = new QDialog(this);
  dlg->setObjectName("externalDialog");
  dlg->setAttribute(Qt::WA_DeleteOnClose);
  dlg->setWindowTitle(QString("Bağlı gövde — %1").arg(QString::fromStdString(f0.id)));
  dlg->resize(640, 0);
  auto* v = new QVBoxLayout(dlg);
  auto* intro = new QLabel("Geometri dış bir üretici (ör. designLoop <code>cad-build</code>) tarafından STEP olarak üretilir; "
                           "aşağıdaki parametrelerin değerleri değişince yeniden üretilir (aynı değerler önbellekten okunur).");
  intro->setWordWrap(true);
  v->addWidget(intro);
  auto* form = new QFormLayout;
  auto* eGen = new QLineEdit(QString::fromStdString(f0.prop("generator")));
  eGen->setObjectName("extGenerator");
  eGen->setToolTip("JSON dizi metni (argv), ör. [\"python\", \"-m\", \"designloop\", \"cad-build\"]; "
                   "sonuna --in <girdi.json> --out <çıktı.step> eklenir");
  auto* eCwd = new QLineEdit(QString::fromStdString(f0.prop("cwd")));
  eCwd->setObjectName("extCwd");
  auto* eParams = new QPlainTextEdit(QString::fromStdString(f0.prop("params")));
  eParams->setObjectName("extParams");
  eParams->setToolTip("Üreticiye gönderilen parametre adları (virgülle)");
  eParams->setFixedHeight(90);
  auto* eBody = new QLineEdit(QString::fromStdString(f0.prop("bodyName", f0.id)));
  eBody->setObjectName("extBodyName");
  auto* eCache = new QLineEdit(QString::fromStdString(f0.prop("cacheDir")));
  eCache->setObjectName("extCacheDir");
  eCache->setToolTip("Sonuçların saklandığı klasör (göreli ise çalışma klasörüne göre). Boş: geçici klasör.");
  auto* eTimeout = new QLineEdit(QString::fromStdString(f0.prop("timeout", "180")));
  eTimeout->setObjectName("extTimeout");
  auto* cMfg = new QCheckBox("İmalat denetimine dahil et");
  cMfg->setChecked(f0.prop("mfg", "0") == "1");
  cMfg->setToolTip("Kapalıyken (varsayılan) bağlı gövde referans geometridir: imalat denetimleri onu atlar");
  form->addRow("Üretici komutu:", eGen);
  form->addRow("Çalışma klasörü:", eCwd);
  form->addRow("Parametreler:", eParams);
  form->addRow("Gövde adı:", eBody);
  form->addRow("Önbellek klasörü:", eCache);
  form->addRow("Zaman aşımı (s):", eTimeout);
  form->addRow("", cMfg);
  v->addLayout(form);
  // current state of the feature in the model
  QString info;
  if (!isNew) {
    for (const auto& st : model_.status)
      if (st.featureId == f0.id)
        info = st.ok ? (st.message.empty() ? QString("Durum: tamam") : "Durum: tamam — " + QString::fromStdString(st.message))
                     : "<span style='color:#b00020'>HATA: " + QString::fromStdString(st.message).toHtmlEscaped() + "</span>";
    for (const auto& fi : model_.info)
      if (fi.featureId == f0.id) {
        auto val = [&](const char* k) { auto it = fi.values.find(k); return it == fi.values.end() ? 0.0 : it->second; };
        info += QString("<br>%1 yüz, %2 katı; %3")
                    .arg(int(val("faces")))
                    .arg(int(val("solids")))
                    .arg(val("cacheHit") != 0 ? QString("önbellekten okundu")
                                              : QString("üretici %1 s çalıştı").arg(val("generatorSeconds"), 0, 'f', 1));
      }
    try {
      const ParamValues vals = doc_.evaluateParams();
      const auto spec = model::external::parseSpec(f0, vals);
      const auto key = model::external::cacheKey(model::external::inputValues(spec, vals));
      info += "<br>Önbellek: " + QDir::toNativeSeparators(QString::fromStdString(spec.cacheDir) + "/" + QString::fromStdString(key)).toHtmlEscaped() + ".step";
    } catch (...) {
    }
  }
  auto* lInfo = new QLabel(info);
  lInfo->setObjectName("extInfo");
  lInfo->setWordWrap(true);
  lInfo->setTextInteractionFlags(Qt::TextSelectableByMouse);
  v->addWidget(lInfo);
  auto* bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
  if (!isNew) {
    QPushButton* rg = bb->addButton("Yeniden üret (önbelleği yok say)", QDialogButtonBox::ActionRole);
    rg->setObjectName("extRegenerate");
    const std::string id = f0.id;
    connect(rg, &QPushButton::clicked, dlg, [this, dlg, id] {
      dlg->close();
      regenerateExternal(id);
    });
  }
  v->addWidget(bb);
  connect(bb, &QDialogButtonBox::rejected, dlg, &QDialog::reject);
  connect(bb, &QDialogButtonBox::accepted, dlg, [=] {
    try {
      const auto j = nlohmann::json::parse(eGen->text().toStdString());
      if (!j.is_array() || j.empty()) throw std::runtime_error("dizi değil");
    } catch (...) {
      QMessageBox::warning(dlg, "Bağlı gövde", "Üretici komutu bir JSON dizi metni olmalı, ör.\n[\"python\", \"-m\", \"designloop\", \"cad-build\"]");
      return;
    }
    Feature nf = f0;
    auto put = [&](const char* k, const QString& t) {
      if (t.trimmed().isEmpty()) nf.props.erase(k);
      else nf.props[k] = t.trimmed().toStdString();
    };
    put("generator", eGen->text());
    put("cwd", eCwd->text());
    QStringList names;
    for (const QString& n : eParams->toPlainText().split(QRegularExpression("[,\\s]+"), Qt::SkipEmptyParts)) names << n;
    put("params", names.join(','));
    put("bodyName", eBody->text());
    put("cacheDir", eCache->text());
    put("timeout", eTimeout->text());
    if (cMfg->isChecked()) nf.props["mfg"] = "1";
    else nf.props.erase("mfg");
    Document cand = doc_;
    const int savedRollback = rollback_;
    if (isNew) {
      nf.id = cand.uniqueFeatureId(FeatureType::External);
      const int idx = rollback_ >= 0 ? rollback_ + 1 : int(cand.features.size());
      cand.features.insert(cand.features.begin() + std::min<int>(idx, int(cand.features.size())), nf);
      if (rollback_ >= 0) rollback_ = idx;
    } else {
      Feature* f = cand.feature(nf.id);
      if (!f) { dlg->reject(); return; }
      *f = nf;
    }
    dlg->hide();
    if (tryCommit(cand, QString("%1 %2").arg(isNew ? "Ekle:" : "Düzenle:", QString::fromStdString(nf.id)))) {
      dlg->accept();
    } else {
      rollback_ = savedRollback;
      dlg->show();   // keep the user's input
    }
  });
  dlg->show();
}

} // namespace pcd
