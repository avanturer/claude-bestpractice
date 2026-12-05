"""Card 0162: `claude-bp-ci run` leaves no check running when a signal lands as it starts.

`ci._in_its_own_group` installs its SIGTERM/SIGINT/SIGHUP handlers before `subprocess.Popen` returns
and before it holds the child. A signal in that window raised SystemExit with no child to stop,
and the check, already started in a session of its own, ran on holding the machine's heavy-run
lock. A signal that comes while the check starts is held until the run holds the check, then
stops it as any other stop does.
"""

from __future__ import annotations

import os
import signal
import subprocess
import unittest
from unittest import mock

from helpers import RepoCase, process_gone

from claude_bestpractice import ci


@unittest.skipIf(os.name == "nt", "no process groups or SIGHUP there")
class TestASignalAsTheCheckStartsStopsIt(RepoCase):
    def test_sigterm_as_it_starts_stops_the_check(self):
        self.stopped_as_it_starts(signal.SIGTERM)

    def test_sigint_as_it_starts_stops_the_check(self):
        self.stopped_as_it_starts(signal.SIGINT)

    def test_sighup_as_it_starts_stops_the_check(self):
        self.stopped_as_it_starts(signal.SIGHUP)

    def stopped_as_it_starts(self, sig: int) -> None:
        kept = signal.getsignal(sig)
        self.addCleanup(signal.signal, sig, kept)
        started: list[int] = []
        popen = subprocess.Popen

        def starting(*args, **kwargs):
            proc = popen(*args, **kwargs)
            started.append(proc.pid)
            self.addCleanup(lambda: subprocess.run(["kill", "-9", str(proc.pid)], check=False,
                                                   capture_output=True))
            os.kill(os.getpid(), sig)  # the session's call timing out, as the check came up
            return proc

        with mock.patch.object(ci.subprocess, "Popen", starting), \
                self.assertRaises(SystemExit) as stopped:
            ci._in_its_own_group(["sleep", "60"], self.tmp)
        self.assertEqual(1, len(started), "precondition: the check was started")
        self.assertEqual(128 + sig, stopped.exception.code, "it did not exit as the hook's trap does")
        self.assertTrue(process_gone(started[0]), "the check outlived the run that started it")
        self.assertEqual(kept, signal.getsignal(sig), "the handler was not put back")

    def test_a_check_that_cannot_start_after_a_signal_still_exits_as_stopped(self):
        def failing(*_args, **_kwargs):
            os.kill(os.getpid(), signal.SIGTERM)
            raise OSError("no such program")

        kept = signal.getsignal(signal.SIGTERM)
        with mock.patch.object(ci.subprocess, "Popen", failing), \
                self.assertRaises(SystemExit) as stopped:
            ci._in_its_own_group(["sleep", "60"], self.tmp)
        self.assertEqual(128 + signal.SIGTERM, stopped.exception.code)
        self.assertEqual(kept, signal.getsignal(signal.SIGTERM), "the handler was not put back")


if __name__ == "__main__":
    unittest.main()
