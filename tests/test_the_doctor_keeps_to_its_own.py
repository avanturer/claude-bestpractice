"""Card 0113, after its review: two things the doctor and its repair must keep that
`test_the_doctor_leaves_windows_as_it_was.py` does not hold them to.

- The repair takes a Start-menu folder whole only when, its doctor shortcuts gone, nothing in it
  starts a program: a folder that also holds the founder's own shortcut to a program stays, and
  that shortcut with it.
- Where the fixture's own Python has no pytest (python.org's Windows Python has none), the
  fabricated-evidence check still starts no `python3` from PATH: from `pytest.ini` alone the
  Stop gate's command is `python3 -m pytest -q`, and on Windows that `python3` is the Python
  install manager's alias, which installs a runtime and registers it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from helpers import stub_program

from claude_bestpractice import hostos
from test_the_doctor_leaves_windows_as_it_was import (
    DOCTOR, DOCTORS, ONEDRIVE, TempDirCase, doctor_driver, fake_winreg, force_remove, repair_step,
    shortcut)

FOUNDERS_TOOL = r"C:\Users\founder\AppData\Local\Programs\Tool\tool.exe"


class TestAFolderWithTheFoundersProgramStays(TempDirCase):

    def setUp(self) -> None:
        super().setUp()
        appdata = self.tmp / "appdata"
        self.python = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Python"
        for patch in (mock.patch.dict(sys.modules, {"winreg": fake_winreg()}),
                      mock.patch.dict(os.environ, {"APPDATA": str(appdata)}),
                      mock.patch.object(hostos, "windows", return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_doctors_shortcut_goes_and_the_founders_stays(self):
        folder = self.python / "Python 3.15"
        folder.mkdir(parents=True)
        (folder / "Python 3.15.lnk").write_bytes(shortcut(DOCTORS + r"\python.exe", ONEDRIVE))
        (folder / "My tool.lnk").write_bytes(shortcut(FOUNDERS_TOOL, ONEDRIVE))
        (folder / "pymanager.ini").write_text("Python 3.15.lnk\n", encoding="utf-8")
        _, step = repair_step()

        said = step(self.ctx())

        self.assertFalse(os.path.lexists(folder / "Python 3.15.lnk"), "the doctor's shortcut stayed")
        self.assertTrue(folder.is_dir(), "a folder holding the founder's own program was taken")
        self.assertEqual(["My tool.lnk", "pymanager.ini"], sorted(p.name for p in folder.iterdir()))
        self.assertNotEqual("", said)


class TestAFixtureWhosePythonHasNoPytest(unittest.TestCase):
    """The doctor's own `main`, every check but the fabricated-evidence one stubbed, each fixture
    given a `.venv` that sees no site-packages but its own: a Python without pytest."""

    BODY = ("import os, venv\n"
            "RAN = sys.argv[2]\n"
            "def bare(repo):\n"
            "    venv.create(repo / '.venv', with_pip=False, symlinks=os.name != 'nt')\n"
            "    with open(repo / '.git' / 'info' / 'exclude', 'a') as out:\n"
            "        out.write('/.venv/\\n')\n"
            "doctor.give_it_the_doctors_python = bare\n"
            "REAL = 'check_fabricated_evidence_is_refused'\n"
            "def unrun(name):\n"
            "    return lambda *args: doctor.Result(name, True, 'not run here')\n"
            "def real(check):\n"
            "    def run(*args):\n"
            "        result = check(*args)\n"
            "        with open(RAN, 'w') as out:\n"
            "            json.dump([bool(result.ok), result.detail], out)\n"
            "        return result\n"
            "    return run\n"
            "for name in [n for n in vars(doctor) if n.startswith('check_')]:\n"
            "    setattr(doctor, name, real(getattr(doctor, name)) if name == REAL else unrun(name))\n")

    def setUp(self) -> None:
        import tempfile
        from pathlib import Path

        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-test-"))
        self.addCleanup(force_remove, self.tmp)

    def test_the_fabricated_evidence_check_starts_no_python_from_the_path(self):
        said, result, proc = _the_doctor_beside_stub_pythons(self.tmp, self.BODY)

        self.assertEqual("", said, "the doctor started a Python found on PATH")
        self.assertEqual(True, result and result[0], f"{result} {proc.stdout[-1500:]}{proc.stderr[-1500:]}")
        self.assertEqual(0, proc.returncode, proc.stdout[-1500:] + proc.stderr[-1500:])


def _the_doctor_beside_stub_pythons(tmp, body: str):
    """The doctor driven by `body`, with `python3`, `python` and `py` first on PATH as stubs
    that log their start: what they logged, what the real check wrote, the process."""
    log, stubs, temp, written = (tmp / name for name in ("started.log", "stubs", "temp", "ran.json"))
    for directory in (stubs, temp):
        directory.mkdir()
    for program in ("python3", "python", "py"):
        stub_program(stubs, program, f'#!/bin/sh\necho "{program} $*" >> "{log.as_posix()}"\nexit 1\n')
    env = dict(os.environ, PATH=os.pathsep.join([str(stubs), os.environ.get("PATH", "")]),
               TMPDIR=str(temp), TEMP=str(temp), TMP=str(temp))
    proc = subprocess.run([sys.executable, "-c", doctor_driver(body), str(DOCTOR), str(written)],
                          capture_output=True, text=True, timeout=600, env=env)
    said = log.read_text(encoding="utf-8") if log.exists() else ""
    return said, json.loads(written.read_text(encoding="utf-8")) if written.exists() else None, proc


if __name__ == "__main__":
    unittest.main()
