import json,tempfile,unittest
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QPushButton
from generator_gui import GeneratorWindow
from openfoam_case import SOLVERS
from test_openfoam_case import fixture
from equilibrium_report import compare_temperatures


class NavigationTests(unittest.TestCase):
    def test_workspace_card_states(self):
        from generator_navigation import STATE_ROLE
        w=self.w
        states=lambda:[w.workspace_nav.item(i).data(STATE_ROLE) for i in range(3)]
        self.assertEqual(states(),['completed','in_progress','not_started'])
        w.workflow_done.update({2,5,6})
        for directory,name in ((w.fgm_model.manifold.text(),'manifold.npz'),(w.fgm_model.pdf_inputs['output'].text(),'table.npz')):
            p=Path(directory);p.mkdir(parents=True,exist_ok=True);(p/name).touch()
        w.refresh_steps();self.assertEqual(states(),['completed','completed','completed'])
        w.queue.current={'title':'Favre PDF tablosu','state':'Çalışıyor'}
        w.refresh_steps();self.assertEqual(states()[1],'in_progress')
        w.queue.current=None
        w.create_project_at('Fresh card states',self.root)
        self.assertEqual(states(),['completed','in_progress','not_started'])

    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output');self.root=Path(self.tmp.name)
        self.w=GeneratorWindow(self.root/'ui');self.w.show();self.app.processEvents()
        self.w.create_project_at('Navigation',self.root);self.w.mechanism_page.accept_path('gri30.yaml')
    def tearDown(self):self.w.close();self.app.processEvents();self.tmp.cleanup()
    def test_export_solver_transitions_and_shared_values(self):
        w=self.w
        self.assertEqual(w.export_subtabs.count(),6)
        self.assertEqual(w.export_subtabs.tabText(5),'Mesh ve sınır şartları')
        self.assertEqual(set(w.export_field_rows),set(w.case_form.controls)-{'backup','overwrite'})
        for solver in SOLVERS:
            w.case_form.controls['solver'].setCurrentText(solver)
            self.assertEqual(w.export_subtabs.isTabEnabled(3),'Spray' in solver or solver=='sprayFGMFoam')
            self.assertEqual(w.export_subtabs.isTabEnabled(4),solver.startswith('cht'))
        w.case_form.set_values({'solver':'chtMultiRegionSimpleSprayFGMFoam','pressure':202650,'sct':0.8,'liquid_temperature':345})
        for i in range(5):w.export_subtabs.setCurrentIndex(i);self.app.processEvents()
        self.assertEqual(w.case_form.values()['pressure'],202650)
        self.assertEqual(w.case_form.values()['liquid_temperature'],345)
        w.keep_solids.setChecked(True);self.assertFalse(w.solids.isEnabled())
        w.case_form.controls['solver'].setCurrentText('reactingFGMFoam')
        self.assertEqual(w.export_subtabs.currentIndex(),0)
        self.assertFalse(w.case_form.controls['radiation'].isEnabled())

    def test_project_gate_and_completion_marks(self):
        fresh=GeneratorWindow(self.root/'fresh');fresh.show();self.app.processEvents()
        try:
            for index in range(1,7):
                fresh.steps.setCurrentRow(index)
                self.assertEqual(fresh.tabs.currentIndex(),0)
            self.assertFalse(fresh.mechanism_page.choice.isVisible())
            self.assertTrue(fresh.project_actions[0].isVisible())
            fresh.create_project_at('Required project',self.root);self.app.processEvents()
            self.assertTrue(fresh.mechanism_page.choice.isVisible())
            self.assertFalse(fresh.project_actions[0].isVisible())
            self.assertIn('✓',(fresh.steps.item(0).data(Qt.UserRole) or ''))
            self.assertNotIn('✓',(fresh.steps.item(1).data(Qt.UserRole) or ''))
            fresh.mechanism_page.accept_path('gri30.yaml')
            self.assertIn('✓',(fresh.steps.item(1).data(Qt.UserRole) or ''))
            fresh.steps.setCurrentRow(2);fresh.steps.setCurrentRow(3)
            self.assertIn('✓',(fresh.steps.item(2).data(Qt.UserRole) or ''))
            self.assertNotIn('✓',(fresh.steps.item(3).data(Qt.UserRole) or ''))
            fresh.queue.current={'title':'Laminar manifold','state':'Çalışıyor'};fresh.refresh_steps()
            self.assertIn('▶',(fresh.steps.item(3).data(Qt.UserRole) or ''))
            fresh.queue.current=None
            fresh.save_project();fresh.load_project_from(fresh.project_path)
            self.assertIn('✓',(fresh.steps.item(2).data(Qt.UserRole) or ''))
        finally:fresh.queue.current=None;fresh.close()

    def test_three_workspaces_and_horizontal_fgm_routes(self):
        from generator_navigation import FGM_PAGES,FGM_TITLES,navigate_relative
        w=self.w
        self.assertFalse(w.steps.isVisible())
        self.assertEqual([w.workspace_nav.item(i).text() for i in range(w.workspace_nav.count())],['Start','FGM','OpenFOAM'])
        w.workspace_nav.setCurrentRow(1)
        for i,page in enumerate(FGM_PAGES):
            w.fgm_tabs.setCurrentIndex(i);self.app.processEvents()
            self.assertEqual(w.tabs.currentIndex(),page)
            self.assertEqual(w.fgm_tabs.tabText(i),FGM_TITLES[i])
            self.assertEqual(w.title.text(),FGM_TITLES[i]+'.')
        w.workspace_nav.setCurrentRow(2);self.assertEqual(w.tabs.currentIndex(),5);self.assertFalse(w.fgm_tabs.isVisible())
        w.workspace_nav.setCurrentRow(1);self.assertEqual(w.tabs.currentIndex(),6)
        w.fgm_tabs.setCurrentIndex(3);navigate_relative(w,1);self.assertEqual(w.tabs.currentIndex(),6)
        navigate_relative(w,1);self.assertEqual(w.tabs.currentIndex(),5)
        navigate_relative(w,-1);self.assertEqual(w.tabs.currentIndex(),6)
        w.workspace_nav.setCurrentRow(0);self.assertFalse(w.fgm_tabs.isVisible());self.assertTrue(w.project_actions[0].isVisible())

    def test_large_project_buttons_create_open_cancel_and_error(self):
        from unittest.mock import patch,MagicMock
        from PySide6.QtTest import QTest
        w=self.w;w.workspace_nav.setCurrentRow(0);self.app.processEvents()
        self.assertFalse(w.title.isVisible());self.assertFalse(w.project_actions[2].isVisible())
        for b in w.project_actions[:2]:
            self.assertTrue(w.project_home.isAncestorOf(b));self.assertGreaterEqual(b.height(),110)
        saved=w.project_path
        dialog=MagicMock();dialog.exec.return_value=0
        with patch('generator_gui.NewProjectDialog',return_value=dialog):QTest.mouseClick(w.project_actions[0],Qt.LeftButton)
        self.assertEqual(w.project_path,saved)
        dialog.exec.return_value=1;dialog.name.text.return_value='Button project';dialog.folder.text.return_value=str(self.root)
        with patch('generator_gui.NewProjectDialog',return_value=dialog):QTest.mouseClick(w.project_actions[0],Qt.LeftButton)
        self.assertEqual(w.project_name,'Button project');self.assertTrue(w.project_path.is_file());self.assertEqual(w.tabs.currentIndex(),1)
        w.workspace_nav.setCurrentRow(0)
        with patch('generator_gui.QFileDialog.getOpenFileName',return_value=('', '')):QTest.mouseClick(w.project_actions[1],Qt.LeftButton)
        self.assertEqual(w.project_name,'Button project')
        with patch('generator_gui.QFileDialog.getOpenFileName',return_value=(str(saved), '')):QTest.mouseClick(w.project_actions[1],Qt.LeftButton)
        self.assertEqual(w.project_path,saved);self.assertIsNotNone(w.fgm_model.gas)
        w.workspace_nav.setCurrentRow(0)
        with patch('generator_gui.QFileDialog.getOpenFileName',return_value=(str(self.root/'missing.fgmproj'), '')):QTest.mouseClick(w.project_actions[1],Qt.LeftButton)
        self.assertTrue(w.notice.isVisible());self.assertIn('tamamlanamadı',w.notice.text())

    def test_cold_start_shows_centered_project_buttons(self):
        fresh=GeneratorWindow(self.root/'cold-start');fresh.show();self.app.processEvents()
        try:
            self.assertEqual(fresh.steps.currentRow(),0)
            self.assertIs(fresh.tabs.currentWidget(),fresh.project_home)
            self.assertTrue(fresh.project_home.isVisible());self.assertFalse(fresh.mechanism_page.isVisible())
            buttons=fresh.project_actions[:2]
            for b in buttons:
                self.assertTrue(b.isVisible());self.assertEqual((b.width(),b.height()),(340,116))
            points=[b.mapTo(fresh.project_home,b.rect().topLeft()) for b in buttons]
            self.assertEqual(points[0].y(),points[1].y())
            self.assertEqual(points[1].x()-points[0].x()-340,24)
            self.assertLessEqual(abs((points[0].x()+points[1].x()+340)/2-fresh.project_home.width()/2),2)
            self.assertFalse(fresh.project_actions[2].isVisible());self.assertFalse(fresh.back_button.isVisible())
        finally:fresh.close()

    def test_project_info_card_current_data_open_folder_and_escape(self):
        from unittest.mock import patch
        from PySide6.QtTest import QTest
        w=self.w;w.steps.setCurrentRow(3);self.app.processEvents()
        self.assertFalse(w.project_label.isVisible());self.assertFalse(w.atelier.rail_project.isVisible())
        self.assertFalse(w.atelier.crumb.isVisible());self.assertEqual(w.atelier.crumb.text(),'')
        QTest.mouseClick(w.project_info_button,Qt.LeftButton);self.app.processEvents()
        card=w.project_info;self.assertTrue(card.isVisible())
        self.assertEqual(card.path.text(),str(w.project_path.parent));self.assertIn('53 tür',card.mechanism.text())
        with patch('generator_project_info.QDesktopServices.openUrl',return_value=True) as opened:
            QTest.mouseClick(card.open_button,Qt.LeftButton)
            self.assertEqual(Path(opened.call_args.args[0].toLocalFile()),w.project_path.parent.resolve())
        self.assertFalse(card.isVisible())
        w.create_project_at('Second info project',self.root)
        QTest.mouseClick(w.project_info_button,Qt.LeftButton);self.app.processEvents()
        self.assertEqual(card.name.text(),'Second info project');self.assertIn('henüz',card.mechanism.text())
        with patch('generator_project_info.QDesktopServices.openUrl',return_value=False):QTest.mouseClick(card.open_button,Qt.LeftButton)
        self.assertTrue(card.message.isVisible());self.assertTrue(card.isVisible())
        QTest.keyClick(card,Qt.Key_Escape);self.assertFalse(card.isVisible())

    def test_variance_count_grid_save_reload_and_worker_arguments(self):
        from unittest.mock import patch
        from generator_variance import variance_points
        w=self.w;m=w.fgm_model;w.steps.setCurrentRow(4)
        self.assertTrue(m.variance_count.isVisible());self.assertFalse(m.pdf_inputs['segs'].isVisible())
        self.assertEqual(variance_points(5),[0,.0625,.25,.5625,1])
        for n in (2,8,1000):
            points=variance_points(n);self.assertEqual(len(points),n)
            self.assertEqual((points[0],points[-1]),(0,1));self.assertTrue(all(a<b for a,b in zip(points,points[1:])))
        with self.assertRaises(ValueError):variance_points(1)
        m.variance_count.setValue(5);w.save_project();w.load_project_from(w.project_path)
        self.assertEqual(m.variance_count.value(),5)
        self.assertEqual([float(x) for x in w.segs.text().split(',')],variance_points(5))
        with patch.object(w,'submit') as submit:
            m.calculate_pdf();args=submit.call_args.args[2]
            self.assertEqual([float(x) for x in args[args.index('--segregations')+1].split(',')],variance_points(5))
        # Legacy explicit nodes migrate to the same count using the automatic grid.
        m.pdf_inputs['segs'].setText('0,0.1,0.5,1')
        self.assertEqual(m.variance_count.value(),4)
        self.assertEqual([float(x) for x in w.segs.text().split(',')],variance_points(4))
    def test_production_pages_have_no_view_or_apply_actions(self):
        w=self.w
        self.assertFalse(hasattr(w,'apply_button'))
        for index in (3,4):
            w.steps.setCurrentRow(index);self.app.processEvents()
            for b in w.tabs.widget(index).findChildren(QPushButton):
                if b.isVisible():
                    self.assertNotIn('göster',b.text().lower())
                    self.assertNotIn('görüntüle',b.text().lower())
                    self.assertNotIn('denge',b.text().lower())
        w.steps.setCurrentRow(6);self.assertIs(w.tabs.currentWidget(),w.graphics_page)
    def test_graph_sources_missing_invalid_and_hp_independence(self):
        w=self.w;g=w.graphics_page
        pdf=self.root/'pdf';fixture(pdf)
        manifold=self.root/'manifold';manifold.mkdir()
        import numpy as np
        with np.load(pdf/'table.npz') as data:
            np.savez(manifold/'manifold.npz',Z=data['Zmean'],c=data['c'],eta=data['eta'],columns=data['columns'],values=data['values'][:,0])
        report={'schema':'fgm-manifold-3','flames':[dict(Z=z,**compare_temperatures(2000,1998,2000)) for z in (.1,.2)]}
        (manifold/'metadata.json').write_text(json.dumps(report))
        w.fgm_model.manifold.setText(str(manifold));w.fgm_model.pdf_inputs['output'].setText(str(pdf))
        w.steps.setCurrentRow(6);g.refresh_source()
        self.assertEqual(w.table_plot.path,manifold/'manifold.npz')
        g.source.setCurrentIndex(1);self.assertEqual(w.table_plot.path,pdf/'table.npz')
        g.tabs.setCurrentIndex(1);self.assertEqual(len(g.figure.axes),2)
        self.assertIn(str(manifold),g.report_path.text())
        g.show_hp(pdf/'metadata.json');self.assertEqual(len(g.figure.axes),0)
        g.tabs.setCurrentIndex(0);w.fgm_model.pdf_inputs['output'].setText(str(self.root/'missing'));g.refresh_source()
        self.assertIsNone(w.table_plot.path);self.assertFalse(w.table_plot.fig.axes)
        bad=self.root/'bad.npz';bad.write_text('invalid');g.show_table(bad)
        self.assertIsNone(w.table_plot.path);self.assertIn('açılamadı',g.status.text())

if __name__=='__main__':unittest.main()
