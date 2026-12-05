import struct
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from foamstudio.core.live_snapshot import decode_records
from foamstudio.ui.mainwindow import MainWindow


class LiveSnapshotTests(unittest.TestCase):
    def test_binary_record_keeps_particle_coordinates_and_diameter(self):
        vtk = (b'# vtk DataFile Version 3.0\nLive test\nBINARY\nDATASET POLYDATA\nPOINTS 1 double\n'
               + struct.pack('>ddd', 1., 2., 3.)
               + b'\nVERTICES 1 2\n' + struct.pack('>ii', 1, 0)
               + b'\nPOINT_DATA 1\nFIELD FieldData 1\nd 1 1 double\n'
               + struct.pack('>d', 5e-5) + b'\n')
        name=b'cloud/sprayCloud'
        record=struct.pack('<QQ',len(name),len(vtk))+name+vtk
        payload=struct.pack('<QII',16+len(record),0,1234)+record
        [(name, data)] = list(decode_records(payload))
        self.assertEqual(name,'cloud/sprayCloud')
        self.assertEqual(data.points.tolist(),[[1.,2.,3.]])
        self.assertEqual(data.point_data['d'][0],5e-5)

    def test_truncated_snapshot_is_rejected(self):
        with self.assertRaises(ValueError):
            list(decode_records(struct.pack('<QII',100,0,1)))

    def test_resume_only_sends_memory_command(self):
        window=SimpleNamespace(_pause_state='paused', _memory_pause=True,
                               _pause_file=SimpleNamespace(name='unique-test-token'),
                               _busy_changed=Mock(), console=Mock())
        # No case reader, writer, runner, or unlink operation is available here.
        with patch('foamstudio.core.live_snapshot.send_command') as send:
            MainWindow.calculate(window)
        send.assert_called_once_with('unique-test-token',1)
        self.assertEqual(window._pause_state,'resuming')

    def test_resume_failure_keeps_paused_state(self):
        window=SimpleNamespace(_pause_state='paused', _memory_pause=True,
                               _pause_file=SimpleNamespace(name='unique-test-token'),
                               _busy_changed=Mock(), console=Mock())
        with patch('foamstudio.core.live_snapshot.send_command',side_effect=OSError('unavailable')):
            MainWindow.calculate(window)
        self.assertEqual(window._pause_state,'paused')
        window._busy_changed.assert_not_called()
        window.console.error.assert_called_once()
