import json
import tempfile
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication,QLabel
from PySide6.QtGui import QFontDatabase
from generator_gui import GeneratorWindow


class AtelierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        for name in ('segoeui.ttf','segoeuib.ttf','seguisb.ttf'):
            path=Path('C:/Windows/Fonts')/name
            if path.exists():QFontDatabase.addApplicationFont(str(path))

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output')
        self.root=Path(self.tmp.name);self.w=GeneratorWindow(self.root/'data')
        self.w.create_project_at('Atelier test',self.root);self.w.show();self.app.processEvents()

    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.tmp.cleanup()

    def test_controls_and_project_roundtrip(self):
        w=self.w;a=w.atelier;c=w.fgm_model.form.controls
        w.steps.setCurrentRow(3);a.laminar.setCurrentIndex(1);self.app.processEvents()
        self.assertFalse(c['flame_timeout'].isVisible())
        self.assertFalse(any('zaman sınırı' in x.text().lower() for x in w.findChildren(QLabel) if x.isVisible()))
        self.assertFalse(c['counterflow_k'].isEnabled());self.assertEqual(float(c['counterflow_k'].text()),500)
        self.assertTrue(a.k_panel.isVisible())
        a.edit_k.setChecked(True);self.assertTrue(c['counterflow_k'].isEnabled());c['counterflow_k'].setText('750')
        w.save_project();data=json.loads(w.project_path.read_text(encoding='utf-8'))
        self.assertEqual(data['flame']['counterflow_k'],750);self.assertTrue(data['ui']['counterflow_override'])
        a.edit_k.setChecked(False);self.assertEqual(float(c['counterflow_k'].text()),500)
        w.load_project_from(w.project_path);self.assertEqual(float(c['counterflow_k'].text()),750);self.assertTrue(a.edit_k.isChecked())
        c['flame_type'].setCurrentText('free');self.assertFalse(a.k_panel.isVisible())
        a.edit_k.setChecked(False);w.save_project();self.assertEqual(w.flame_form.values()['counterflow_k'],500)
        w.create_project_at('New defaults',self.root);self.assertFalse(a.edit_k.isChecked());self.assertEqual(float(c['counterflow_k'].text()),500)

    def test_all_routes_clean_manifold_and_log(self):
        w=self.w;a=w.atelier;dest=Path('output/atelier-preview');dest.mkdir(exist_ok=True)
        w.mechanism_page.accept_path('gri30.yaml')
        for index,name in enumerate(['project','mechanism','streams','manifold','pdf','openfoam','plots']):
            w.steps.setCurrentRow(index);self.app.processEvents()
            self.assertEqual(w.tabs.currentIndex(),index)
            w.grab().save(str(dest/(name+'.png')))
        w.steps.setCurrentRow(3);a.laminar.setCurrentIndex(1);self.app.processEvents()
        w.grab().save(str(dest/'numerical-controls.png'))
        self.assertFalse(hasattr(a,'summary'))
        a.laminar.setCurrentIndex(0);self.app.processEvents()
        self.assertEqual([a.laminar.tabText(i) for i in range(a.laminar.count())],['Alev modeli','Sayısal kontroller'])
        for key in ('z_count','c_count','defect_number','temperature_rise','minimum_temperature'):
            self.assertTrue(w.fgm_model.form.controls[key].isVisible())
        self.assertTrue(w.fgm_model.manual_min.isVisible())
        texts=[x.text() for x in w.findChildren(QLabel) if x.isVisible()]
        for removed in ('Sınır koşulları','Termodinamik model','Üretim özeti'):
            self.assertFalse(any(removed in text for text in texts))
        a.log_toggle.setChecked(False);self.assertFalse(w.log.isVisible())
        a.job_changed(True);self.assertFalse(a.log_toggle.isChecked());self.assertTrue(a.cancel.isEnabled())
        a.job_changed(False);self.assertFalse(a.cancel.isEnabled())

    def test_progress_chunks_completion_failure_and_cancel(self):
        a=self.w.atelier
        a.start_progress('Laminar manifold');a.job_changed(True)
        self.assertTrue(a.progress_panel.isVisible());self.assertFalse(self.w.log.isVisible())
        self.assertTrue(a.cancel.isVisible());self.assertEqual(a.progress.maximum(),0)
        a.update_progress('Finished att');a.update_progress('empt 2/10: Z=0.2\n')
        self.assertEqual(a.progress.maximum(),10);self.assertEqual(a.progress.value(),2)
        a.update_progress('Finished attempt 10/10: Z=1\nRetry Z=0.4\n')
        self.assertEqual(a.progress.maximum(),0)
        a.finish_progress(True);self.assertEqual(a.progress.value(),100)
        a.start_progress('Laminar manifold');a.finish_progress(False)
        self.assertEqual(a.progress.value(),0);self.assertEqual(a.progress.format(),'Tamamlanamadı')
        self.w.queue.cancelled=True;a.finish_progress(False)
        self.assertEqual(a.progress.format(),'İptal edildi');self.assertFalse(a.cancel.isEnabled())

    def test_arrow_clicks_and_dialog_typography(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QStyle,QStyleOptionSpinBox,QStyleOptionComboBox
        from PySide6.QtTest import QTest
        from PySide6.QtSvg import QSvgRenderer
        from generator_typography import ASSETS
        from project_yaml import NewProjectDialog
        w=self.w;w.steps.setCurrentRow(3);self.app.processEvents()
        box=w.fgm_model.form.controls['z_count'];value=box.value()
        option=QStyleOptionSpinBox();box.initStyleOption(option)
        for part,expected in [(QStyle.SC_SpinBoxUp,value+box.singleStep()),(QStyle.SC_SpinBoxDown,value)]:
            rect=box.style().subControlRect(QStyle.CC_SpinBox,option,part,box)
            self.assertGreaterEqual(rect.width(),30)
            QTest.mouseClick(box,Qt.LeftButton,pos=rect.center());self.assertEqual(box.value(),expected)
        box.setEnabled(False);QTest.mouseClick(box,Qt.LeftButton,pos=rect.center());self.assertEqual(box.value(),value)
        box.setEnabled(True)
        combo=w.fgm_model.form.controls['flame_type'];opt=QStyleOptionComboBox();combo.initStyleOption(opt)
        arrow=combo.style().subControlRect(QStyle.CC_ComboBox,opt,QStyle.SC_ComboBoxArrow,combo)
        QTest.mouseClick(combo,Qt.LeftButton,pos=arrow.center());self.app.processEvents()
        self.assertTrue(combo.view().isVisible());combo.hidePopup()
        for svg in ASSETS.glob('chevron-*.svg'):self.assertTrue(QSvgRenderer(str(svg)).isValid())
        self.assertEqual(box.font().pixelSize(),15);self.assertGreaterEqual(box.font().weight(),600)
        dialog=NewProjectDialog(w,self.root);dialog.show();self.app.processEvents()
        try:
            self.assertEqual(dialog.name.font().pixelSize(),15)
            self.assertGreaterEqual(dialog.name.font().weight(),600)
        finally:dialog.close()


if __name__=='__main__':unittest.main()
