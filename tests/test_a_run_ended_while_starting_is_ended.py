"""A run ended while it was being started is ended with its suite (#468 release, a flaky test).

`claude-bp verify` turns SIGTERM into an interrupt that unwinds through the run, which kills the
suite's group on the way out. A SIGTERM that arrived inside `subprocess.Popen`, once the suite was
started and before the run held it, unwound past that: the command ended and the suite went on,
seen under load as "the suite outlived the command". A signal is held while the run starts.
"""

from __future__ import annotations

import os
import signal
import subprocess
import unittest
from unittest import mock

from helpers import RepoCase, process_gone

from claude_bestpractice import witness


class TestASignalWhileStartingEndsTheSuite(RepoCase):
    def test_the_suite_does_not_outlive_a_signal_that_came_as_it_started(self):
        def interrupted(_signum, _frame):
            raise KeyboardInterrupt

        before = signal.signal(signal.SIGTERM, interrupted)
        self.addCleanup(signal.signal, signal.SIGTERM, before)
        started: list[int] = []
        popen = subprocess.Popen

        def starting(*args, **kwargs):
            proc = popen(*args, **kwargs)
            started.append(proc.pid)
            os.kill(os.getpid(), signal.SIGTERM)  # the founder's, as the suite came up
            return proc

        with mock.patch.object(witness.subprocess, "Popen", starting), \
                self.assertRaises(KeyboardInterrupt):
            witness.run_bounded(["sleep", "60"], self.tmp, dict(os.environ), 120)
        self.assertEqual(1, len(started), "precondition: the suite was started")
        self.addCleanup(lambda: subprocess.run(["kill", "-9", str(started[0])], check=False,
                                               capture_output=True))
        self.assertTrue(process_gone(started[0]), "the suite outlived the run")
        self.assertIs(interrupted, signal.getsignal(signal.SIGTERM), "the handler was put back")


if __name__ == "__main__":
    unittest.main()
