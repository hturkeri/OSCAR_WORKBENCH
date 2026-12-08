import sys,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from foamstudio.ui.mainwindow import MainWindow

class CompletionNoticeTests(unittest.TestCase):
    def test_only_successful_uninterrupted_runs_show_completion(self):
        for code,stopped,expected in [(0,False,True),(0,True,False),(1,True,False),(1,False,False)]:
            w=Mock()
            w.parser=None;w._last_fatal=None;w._stop_requested=stopped
            w.pages={'run-calculation':Mock()}
            w.graphics.data=None;w.settings.get.return_value=False
            with patch('foamstudio.ui.mainwindow.QMessageBox') as box:
                MainWindow._solver_done(w,code,'simpleSprayFGMFOAM')
                self.assertEqual(box.called,expected)
                if expected:
                    self.assertEqual(box.call_args.args[2],'Calculation completed.')
                    box.return_value.open.assert_called_once()
                elif code and not stopped:
                    box.critical.assert_called_once()
            self.assertFalse(w._stop_requested)
