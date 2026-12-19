"""A new external job has no phase until its first watch record."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from foamstudio.core import detjob


class InitialWatchTests(TestCase):
    def test_first_empty_record_is_silent_then_changes_are_emitted_once(self):
        follower = detjob.JobFollower(".")
        info = SimpleNamespace(step=0, watch={}, state="running")
        with patch.object(follower, "_load_steps", return_value=[{}]), \
                patch.object(follower, "_open"), patch.object(detjob, "get", return_value=info):
            follower._idx = 0
            def watches():
                return [event[1] for event in follower.poll() if event[0] == "watch"]
            self.assertEqual(watches(), [])
            info.watch = {"phase": "prepare"}
            self.assertEqual(watches(), [info.watch])
            self.assertEqual(watches(), [])
            info.watch = {}
            self.assertEqual(watches(), [{}])
