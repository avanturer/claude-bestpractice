"""Card 0113: a doctor run on Windows left its temp directory and a Python the launcher still names.

Found 02.12 on the founder's Windows machine. `py --version` failed with "Unable to create process
using '...\\Temp\\vbw-doctor-42cmxgar\\vibecode-bestway-case-3mgh91o6\\repo\\Python\\
pythoncore-3.15-64\\python.exe --version'", and 19 `vbw-doctor-*` directories of 28-30.11 were
in %TEMP%, each holding nothing but git's loose objects. Two causes, both measured there:

- git writes a loose object read-only, Windows refuses to delete a read-only file, and the doctor's
  `shutil.rmtree(tmp, ignore_errors=True)` swallowed the refusal: every run left its directory.
- four checks make a gate drive pytest with the `python3` found on PATH. There the only one is the
  Python install manager's alias (python.org's 3.12 ships no python3.exe), which, having no runtime
  of its own, installed the newest CPython and registered it in the founder's own HKCU and Start
  menu, which no environment sandbox redirects. Before v2.26.0 the gates ran without LOCALAPPDATA,
  so its `%LocalAppData%\\Python` came out relative, inside the fixture repository; the doctor then
  deleted the files and left the registrations.

All of it runs on Linux. A directory without write permission stands in for a read-only file
(neither can be removed as it stands), stub programs on PATH for the install manager's alias, and a
stand-in `winreg` module, the standard library's, for the registry.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, REPO_ROOT, RepoCase, make_repo, stub_program
from test_hostos import _python_sources

from vibecode_bestway import formerly, hostos, migrate

DOCTOR = BIN / "vbw-doctor"
# The repair this card adds, by the end of its name: its number is the next free one when it merges.
REPAIR_SLUG = "-take-out-what-the-doctor-left"
DAY = 24 * 3600

# The four checks that drove pytest with the `python3` on PATH, measured on 2.29.4: each started
# `python3 -c "import pytest"` twice and `python3 -m pytest -q ...` once, through `witness.python_for`.
SUITE_CHECKS = ("check_evidence_gate_blocks", "check_evidence_gate_accepts",
                "check_fabricated_evidence_is_refused", "check_every_refusal_leaves_a_command")

AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
ROOT_REMOVES_ANYTHING = "root removes what permissions protect, so nothing here is protected"

# Made inside a driver too, so written once as source: a loose object as git leaves one on Windows,
# read-only, in a directory without write permission, which is how POSIX refuses its removal.
PROTECT = '''
import os, stat
def protect(repo):
    objects = os.path.join(str(repo), ".git", "objects", "ab")
    os.makedirs(objects, exist_ok=True)
    loose = os.path.join(objects, "cdef0123456789abcdef0123456789abcdef01")
    with open(loose, "wb") as out:
        out.write(b"x\\x01blob")
    os.chmod(loose, stat.S_IREAD)
    os.chmod(objects, stat.S_IREAD | stat.S_IEXEC)
    return loose
'''
_made: dict = {}
exec(PROTECT, _made)
protect = _made["protect"]


def force_remove(path: Path) -> None:
    """This test's own cleanup, whatever the code under test left: write permission back, then out."""
    if not os.path.lexists(path):
        return
    os.chmod(path, stat.S_IRWXU)
    for root, dirs, files in os.walk(path):
        for name in dirs + files:
            os.chmod(os.path.join(root, name), stat.S_IRWXU)
    shutil.rmtree(path)


def aged(path: Path, seconds: float) -> Path:
    """Every entry under `path`, and `path`, last changed `seconds` ago."""
    when = time.time() - seconds
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files + dirs:
            os.utime(os.path.join(root, name), (when, when))
    os.utime(path, (when, when))
    return path


def doctor_driver(body: str) -> str:
    """The doctor loaded as a module, its checks rearranged by `body`, then its own `main`."""
    return ("import importlib.machinery, importlib.util, json, sys\n"
            "loader = importlib.machinery.SourceFileLoader('doctor', sys.argv[1])\n"
            "doctor = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))\n"
            "sys.modules[loader.name] = doctor\n"
            "loader.exec_module(doctor)\n"
            + PROTECT + body +
            "sys.argv = ['vbw-doctor']\n"
            "code = doctor.main()\n"
            "sys.exit(code)\n")


class TestATreeIsRemovedWithWhatItProtects(unittest.TestCase):
    """`hostos.remove_tree(path)`: the one removal of a directory tree, read-only entries included."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vibecode-bestway-test-"))
        self.addCleanup(force_remove, self.tmp)

    @unittest.skipIf(AS_ROOT, ROOT_REMOVES_ANYTHING)
    def test_an_entry_that_cannot_be_removed_as_it_stands_goes_with_its_tree(self):
        standard = self.tmp / "standard"
        protect(standard / "repo")
        shutil.rmtree(standard, ignore_errors=True)
        self.assertTrue(standard.is_dir(), "the stand-in is one the doctor's removal leaves behind")

        tree = self.tmp / "tree"
        protect(tree / "vibecode-bestway-case-3mgh91o6" / "repo")
        hostos.remove_tree(tree)
        self.assertFalse(os.path.lexists(tree), "a protected entry kept its tree")

    def test_a_repository_git_made_is_removed_whole(self):
        """On Windows, git's own read-only objects: the founder's case, as the Windows job runs it."""
        made = self.tmp / "made"
        repo = make_repo(made)
        (repo / "a.py").write_text("x = 1\n")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "a"], cwd=repo, check=True, capture_output=True)
        hostos.remove_tree(made)
        self.assertFalse(os.path.lexists(made))

    def test_a_path_that_is_not_there_is_no_error(self):
        hostos.remove_tree(self.tmp / "never-made")
        self.assertTrue(self.tmp.is_dir())


class TestEveryTreeIsRemovedThroughHostos(unittest.TestCase):
    """The recurrence guard, as `test_hostos` keeps for every other platform call: a
    `shutil.rmtree` anywhere under plugin/ but `hostos` leaves a tree behind on Windows."""

    def test_no_rmtree_outside_hostos(self):
        found = [f"{path.relative_to(REPO_ROOT)}:{line}" for path in _python_sources()
                 if path.name != "hostos.py"
                 for line in _rmtree_lines(ast.parse(path.read_text(encoding="utf-8"), str(path)))]
        self.assertEqual([], found, "remove a tree with vibecode_bestway.hostos.remove_tree")


def _rmtree_lines(tree: ast.AST) -> list[int]:
    """Where `tree` names `shutil.rmtree`: called through the module, or imported by name."""
    return [node.lineno for node in ast.walk(tree) if _through_shutil(node) or _imported(node)]


def _through_shutil(node: ast.AST) -> bool:
    return (isinstance(node, ast.Attribute) and node.attr == "rmtree"
            and isinstance(node.value, ast.Name) and node.value.id == "shutil")


def _imported(node: ast.AST) -> bool:
    return isinstance(node, ast.ImportFrom) and node.module == "shutil" and any(
        alias.name == "rmtree" for alias in node.names)


class TestTheDoctorLeavesNothingInTheTempDirectory(unittest.TestCase):
    """The doctor's own `main`, its temp directory and a fixture repository for every check, each
    check replaced by one that leaves an entry in its repository that cannot be removed as it stands."""

    BODY = ("def stand_in(name):\n"
            "    def check(*args):\n"
            "        if args:\n"
            "            protect(args[0])\n"
            "            return doctor.Result(name, True, 'left a protected entry')\n"
            "        return doctor.Result(name, True, 'not run here')\n"
            "    return check\n"
            "for name in [n for n in vars(doctor) if n.startswith('check_')]:\n"
            "    setattr(doctor, name, stand_in(name))\n")

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vibecode-bestway-test-"))
        self.addCleanup(force_remove, self.tmp)

    @unittest.skipIf(AS_ROOT, ROOT_REMOVES_ANYTHING)
    def test_a_run_leaves_no_directory_behind(self):
        scratch = self.tmp / "scratch"
        scratch.mkdir()
        proc = subprocess.run(
            [sys.executable, "-c", doctor_driver(self.BODY), str(DOCTOR)],
            capture_output=True, text=True, timeout=600,
            env={**os.environ, "TMPDIR": str(scratch), "TEMP": str(scratch), "TMP": str(scratch)},
        )
        self.assertEqual(0, proc.returncode, proc.stdout[-1500:] + proc.stderr[-1500:])
        self.assertIn("left a protected entry", proc.stdout, "no check made its protected entry")
        self.assertEqual([], sorted(p.name for p in scratch.iterdir()),
                         "the doctor left its temporary directory behind")


class TestTheDoctorStartsNoPythonFromThePath(unittest.TestCase):
    """On Windows `python3`, `python` and `py` on PATH are the Python install manager's, and
    started with no runtime of its own it installs one and registers it with Windows. The doctor's
    run starts none of them: the four checks that did run for real, beside stubs that record a start."""

    BODY = ("ran = {}\n"
            "RAN, REAL = sys.argv[2], set(json.loads(sys.argv[3]))\n"
            "def unrun(name):\n"
            "    return lambda *args: doctor.Result(name, True, 'not run here')\n"
            "def real(name, check):\n"
            "    def run(*args):\n"
            "        result = check(*args)\n"
            "        ran[name] = [bool(result.ok), result.detail]\n"
            "        with open(RAN, 'w') as out:\n"
            "            json.dump(ran, out)\n"
            "        return result\n"
            "    return run\n"
            "for name in [n for n in vars(doctor) if n.startswith('check_')]:\n"
            "    setattr(doctor, name, real(name, getattr(doctor, name)) if name in REAL else unrun(name))\n")

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vibecode-bestway-test-"))
        self.addCleanup(force_remove, self.tmp)

    def test_no_python_on_the_path_is_started(self):
        started = self.tmp / "started.log"
        pythons = self.tmp / "founders-pythons"
        pythons.mkdir()
        for name in ("python3", "python", "py"):
            stub_program(pythons, name, f'#!/bin/sh\necho "{name} $*" >> "{started.as_posix()}"\nexit 1\n')
        scratch = self.tmp / "scratch"
        scratch.mkdir()
        ran = self.tmp / "ran.json"

        proc = subprocess.run(
            [sys.executable, "-c", doctor_driver(self.BODY), str(DOCTOR), str(ran),
             json.dumps(SUITE_CHECKS)],
            capture_output=True, text=True, timeout=600,
            env={**os.environ, "PATH": str(pythons) + os.pathsep + os.environ.get("PATH", ""),
                 "TMPDIR": str(scratch), "TEMP": str(scratch), "TMP": str(scratch)},
        )
        said = started.read_text(encoding="utf-8") if started.exists() else ""
        self.assertEqual("", said, "the doctor started a Python found on PATH")
        results = json.loads(ran.read_text(encoding="utf-8")) if ran.exists() else {}
        self.assertEqual(sorted(SUITE_CHECKS), sorted(results), proc.stdout[-1500:] + proc.stderr[-1500:])
        self.assertEqual({name: True for name in SUITE_CHECKS},
                         {name: ok for name, (ok, _) in results.items()}, results)
        self.assertEqual(0, proc.returncode, proc.stdout[-1500:] + proc.stderr[-1500:])


def repair_step():
    names = [name for name in migrate._REPAIRS if name.endswith(REPAIR_SLUG)]
    if len(names) != 1:
        raise AssertionError(f"one repair named *{REPAIR_SLUG} in migrate._REPAIRS, found {names}")
    return names[0], migrate._REPAIRS[names[0]][1]


class TempDirCase(RepoCase):
    """A repository, and a temp directory of this test's own for the repair to find leftovers in."""

    def setUp(self) -> None:
        super().setUp()
        self.temp = self.tmp / "temp"
        self.temp.mkdir()
        self.addCleanup(force_remove, self.temp)
        for patch in (mock.patch.object(tempfile, "tempdir", str(self.temp)),
                      mock.patch.dict(os.environ, {"TMPDIR": str(self.temp), "TEMP": str(self.temp),
                                                   "TMP": str(self.temp)})):
            patch.start()
            self.addCleanup(patch.stop)

    def leftover(self, name: str, age: float) -> Path:
        """A directory as an earlier doctor run left it on Windows: a case whose repository holds only
        a protected loose object, last changed `age` seconds ago."""
        left = self.temp / name
        repo = left / "vibecode-bestway-case-3mgh91o6" / "repo"
        repo.mkdir(parents=True)
        protect(repo)
        return aged(left, age)


@unittest.skipIf(AS_ROOT, ROOT_REMOVES_ANYTHING)
class TestTheRepairTakesOutTheDirectoriesEarlierRunsLeft(TempDirCase):

    def test_the_upgrade_takes_them_out_and_nothing_else(self):
        left = [self.leftover("vbw-doctor-42cmxgar", 2 * DAY),
                self.leftover("vbw-doctor-j0c1vk3h", 4 * DAY),
                # The runs that left them were 3.x's, and named them as 3.x did (card 0319).
                self.leftover(f"{formerly.TEMP_PREFIXES[1]}doctor-0f1e2d3c", 2 * DAY)]
        running = self.temp / "vbw-doctor-l4mz20nz"
        (running / "vibecode-bestway-case-ay6cnuhg" / "repo").mkdir(parents=True)
        theirs = self.leftover("someone-elses-0008gxmg", 2 * DAY)
        name, _ = repair_step()

        said = migrate.repair(self.ctx())

        self.assertEqual([], [p.name for p in left if os.path.lexists(p)], "a leftover was kept")
        self.assertTrue(running.is_dir(), "a doctor running now lost its directory")
        self.assertTrue(theirs.is_dir(), "a directory nothing in this repository makes was taken")
        self.assertTrue([line for line in said if line.startswith(f"{name}: ")],
                        f"the upgrade did not say what it removed: {said}")

    def test_run_again_it_finds_nothing(self):
        self.leftover("vbw-doctor-42cmxgar", 2 * DAY)
        _, step = repair_step()
        self.assertNotEqual("", step(self.ctx()))
        self.assertEqual("", step(self.ctx()))


# --------------------------------------------------------------------------- Windows' registry

# The founder's state, measured 03.12 with `reg query` and in the Start menu, their name replaced.
TEMP = r"C:\Users\founder\AppData\Local\Temp"
DOCTORS = TEMP + r"\vbw-doctor-42cmxgar\vibecode-bestway-case-3mgh91o6\repo\Python\pythoncore-3.15-64"
REAL_314 = r"C:\Users\founder\AppData\Local\Python\pythoncore-3.14-64"
REAL_312 = r"C:\Users\founder\AppData\Local\Programs\Python\Python312"
ONEDRIVE = r"C:\Users\founder\OneDrive" + "\\"
PEP514 = r"Software\Python\PythonCore"
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


class _Key:
    def __init__(self, name: str) -> None:
        self.name = name
        self.values: dict = {}
        self.children: dict = {}


class _Handle:
    def __init__(self, node: _Key) -> None:
        self.node = node
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        self.Close()
        return False

    def Close(self) -> None:
        self.closed = True

    def Detach(self) -> int:
        self.closed = True
        return 0

    def __int__(self) -> int:
        return id(self)

    def __bool__(self) -> bool:
        return not self.closed


class _Registry:
    """The registry in memory behind `fake_winreg`, with Windows' rules: names in any case,
    `DeleteKey` refusing a key that has subkeys, an error past the last subkey or value,
    `FileNotFoundError` for a key or value that is not there. Each method takes what
    `winreg`'s function of that name takes; what only Windows reads (reserved, access) it accepts
    and drops."""

    def __init__(self, roots: dict) -> None:
        self.roots = roots

    def node_of(self, key) -> _Key:
        if isinstance(key, _Handle):
            return key.node
        return self.roots[int(key)]

    def walk(self, key, sub_key, create=False) -> _Key:
        node = self.node_of(key)
        for part in [p for p in (sub_key or "").split("\\") if p]:
            child = node.children.get(part.lower())
            if child is None:
                if not create:
                    raise FileNotFoundError(2, "The system cannot find the file specified", sub_key)
                child = node.children[part.lower()] = _Key(part)
            node = child
        return node

    def open_key(self, key, sub_key, *_, **__):
        return _Handle(self.walk(key, sub_key))

    def create_key(self, key, sub_key, *_, **__):
        return _Handle(self.walk(key, sub_key, create=True))

    def connect(self, _computer, key):
        return _Handle(self.node_of(key))

    def enum_key(self, key, index):
        names = [child.name for child in self.node_of(key).children.values()]
        if index >= len(names):
            raise OSError(259, "No more data is available")
        return names[index]

    def enum_value(self, key, index):
        values = list(self.node_of(key).values.values())
        if index >= len(values):
            raise OSError(259, "No more data is available")
        return values[index]

    def query_value_ex(self, key, name):
        found = self.node_of(key).values.get((name or "").lower())
        if found is None:
            raise FileNotFoundError(2, "The system cannot find the file specified", name)
        return found[1], found[2]

    def query_value(self, key, sub_key):
        found = self.walk(key, sub_key).values.get("")
        return found[1] if found else ""

    def query_info_key(self, key):
        node = self.node_of(key)
        return len(node.children), len(node.values), 0

    def set_value_ex(self, key, name, _reserved, kind, value):
        self.node_of(key).values[(name or "").lower()] = (name or "", value, kind)

    def set_value(self, key, sub_key, kind, value):
        self.walk(key, sub_key, create=True).values[""] = ("", value, kind)

    def delete_key(self, key, sub_key, *_, **__):
        parts = [p for p in (sub_key or "").split("\\") if p]
        if not parts:
            raise PermissionError(13, "Access is denied", sub_key)
        parent = self.walk(key, "\\".join(parts[:-1]))
        child = parent.children.get(parts[-1].lower())
        if child is None:
            raise FileNotFoundError(2, "The system cannot find the file specified", sub_key)
        if child.children:
            raise PermissionError(13, "Access is denied", sub_key)
        del parent.children[parts[-1].lower()]

    def delete_value(self, key, name):
        if self.node_of(key).values.pop((name or "").lower(), None) is None:
            raise FileNotFoundError(2, "The system cannot find the file specified", name)


def fake_winreg() -> types.ModuleType:
    """The part of `winreg` a reader and remover of keys uses, over a `_Registry` in memory."""
    reg = types.ModuleType("winreg")
    reg.HKEY_CLASSES_ROOT, reg.HKEY_CURRENT_USER, reg.HKEY_LOCAL_MACHINE, reg.HKEY_USERS = (
        0x80000000, 0x80000001, 0x80000002, 0x80000003)
    reg.KEY_QUERY_VALUE, reg.KEY_SET_VALUE, reg.KEY_CREATE_SUB_KEY = 0x1, 0x2, 0x4
    reg.KEY_ENUMERATE_SUB_KEYS, reg.KEY_READ, reg.KEY_WRITE = 0x8, 0x20019, 0x20006
    reg.KEY_ALL_ACCESS, reg.KEY_WOW64_64KEY, reg.KEY_WOW64_32KEY = 0xF003F, 0x100, 0x200
    reg.REG_NONE, reg.REG_SZ, reg.REG_EXPAND_SZ, reg.REG_DWORD, reg.REG_MULTI_SZ = 0, 1, 2, 4, 7
    reg.error = OSError
    reg.HKEYType = _Handle
    registry = _Registry({key: _Key(hex(key)) for key in (reg.HKEY_CLASSES_ROOT, reg.HKEY_CURRENT_USER,
                                                         reg.HKEY_LOCAL_MACHINE, reg.HKEY_USERS)})
    reg.OpenKey = reg.OpenKeyEx = registry.open_key
    reg.CreateKey = reg.CreateKeyEx = registry.create_key
    reg.ConnectRegistry = registry.connect
    reg.EnumKey, reg.EnumValue, reg.QueryInfoKey = registry.enum_key, registry.enum_value, registry.query_info_key
    reg.QueryValueEx, reg.QueryValue = registry.query_value_ex, registry.query_value
    reg.SetValueEx, reg.SetValue = registry.set_value_ex, registry.set_value
    reg.DeleteKey = reg.DeleteKeyEx = registry.delete_key
    reg.DeleteValue = registry.delete_value
    reg.CloseKey = _Handle.Close
    reg.FlushKey = lambda handle: None
    return reg


def seed(reg, path: str, **values) -> None:
    """Key `path` under HKCU with `values`; `_` is the key's default value."""
    with reg.CreateKey(reg.HKEY_CURRENT_USER, path) as key:
        for name, value in values.items():
            kind = reg.REG_DWORD if isinstance(value, int) else reg.REG_SZ
            reg.SetValueEx(key, "" if name == "_" else name, 0, kind, value)


def has(reg, path: str) -> bool:
    try:
        reg.OpenKey(reg.HKEY_CURRENT_USER, path).Close()
    except FileNotFoundError:
        return False
    return True


def shortcut(target: str, *extra: str) -> bytes:
    """A .lnk as Windows writes one: the target's path once in ANSI and again in UTF-16-LE."""
    head = b"L\x00\x00\x00\x01\x14\x02\x00\x00\x00\x00\x00\xc0\x00\x00\x00\x00\x00\x00F"
    wide = b"".join(s.encode("utf-16-le") + b"\x00\x00" for s in (target, *extra))
    return head + b"\x00" * 56 + target.encode("ascii", "replace") + b"\x00" + wide


def url_shortcut(url: str) -> bytes:
    return shortcut(r"%SystemRoot%\System32\SHELL32.dll", url, ONEDRIVE)


class TestTheRepairTakesOutThePythonTheDoctorInstalled(TempDirCase):
    """What the install manager wrote for the Python it put in a doctor's fixture repository: its
    PEP 514 key, which the `py` launcher picks as the newest and cannot start, its entry in
    Installed apps, and its Start-menu folder. Every other Python, app and shortcut stays."""

    def setUp(self) -> None:
        super().setUp()
        self.reg = fake_winreg()
        self.appdata = self.tmp / "appdata"
        self.programs = self.appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        for patch in (mock.patch.dict(sys.modules, {"winreg": self.reg}),
                      mock.patch.dict(os.environ, {"APPDATA": str(self.appdata)}),
                      mock.patch.object(hostos, "windows", return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.seed_the_founders_machine()

    def seed_the_founders_machine(self) -> None:
        reg = self.reg
        seed(reg, PEP514, DisplayName="Python Software Foundation", SupportUrl="https://www.python.org/")
        seed(reg, PEP514 + r"\3.12", DisplayName="Python 3.12 (64-bit)", Version="3.12.10",
             SysVersion="3.12", SysArchitecture="64bit")
        seed(reg, PEP514 + r"\3.12\InstallPath", _=REAL_312 + "\\",
             ExecutablePath=REAL_312 + r"\python.exe", WindowedExecutablePath=REAL_312 + r"\pythonw.exe")
        seed(reg, PEP514 + r"\3.12\Help\Main Python Documentation", _=REAL_312 + r"\Doc\html\index.html")
        seed(reg, PEP514 + r"\3.14", ManagedByPyManager=1, DisplayName="Python 3.14.2", Version="3.14.2")
        seed(reg, PEP514 + r"\3.14\InstallPath", _=REAL_314, ExecutablePath=REAL_314 + r"\python.exe")
        seed(reg, PEP514 + r"\3.15", ManagedByPyManager=1, DisplayName="Python 3.15.0", Version="3.15.0",
             SysVersion="3.15", SysArchitecture="64bit", SupportUrl="https://www.python.org/")
        seed(reg, PEP514 + r"\3.15\Help\Main Python Documentation", _=DOCTORS + r"\Doc\html\index.html")
        seed(reg, PEP514 + r"\3.15\Help\Online Python Documentation", _="https://docs.python.org/3.15/")
        seed(reg, PEP514 + r"\3.15\InstallPath", _=DOCTORS, ExecutablePath=DOCTORS + r"\python.exe",
             WindowedExecutablePath=DOCTORS + r"\pythonw.exe", IdlePath=DOCTORS + r"\Lib\idlelib\idle.pyw")
        seed(reg, UNINSTALL + r"\pymanager-pythoncore-3.15-64", InstallLocation=DOCTORS,
             DisplayIcon=DOCTORS + r"\python.exe", DisplayName="Python 3.15.0", DisplayVersion="3.15-64",
             UninstallString='"python3.exe" uninstall --yes --by-id "pythoncore-3.15-64"')
        seed(reg, UNINSTALL + r"\pymanager-pythoncore-3.14-64", InstallLocation=REAL_314,
             DisplayName="Python 3.14.2")
        seed(reg, UNINSTALL + r"\Microsoft VS Code", DisplayName="Microsoft Visual Studio Code",
             InstallLocation=r"C:\Users\founder\AppData\Local\Programs\Microsoft VS Code" + "\\")
        seed(reg, UNINSTALL + r"\NoFolder", DisplayName="An app that names no folder")

        python = self.programs / "Python"
        doctors = python / "Python 3.15"
        doctors.mkdir(parents=True)
        for name, target in (("Python 3.15.lnk", r"\python.exe"), ("IDLE (Python 3.15).lnk", r"\pythonw.exe"),
                             ("PyDoc (Python 3.15).lnk", r"\python.exe"),
                             ("Python 3.15 Manuals.lnk", r"\Doc\html\index.html")):
            (doctors / name).write_bytes(shortcut(DOCTORS + target, ONEDRIVE))
        (doctors / "Python 3.15 Online Documentation.lnk").write_bytes(url_shortcut("https://docs.python.org/3.15/"))
        names = ["Python 3.15.lnk", "Python 3.15 Online Documentation.lnk", "IDLE (Python 3.15).lnk",
                 "PyDoc (Python 3.15).lnk", "Python 3.15 Manuals.lnk"]
        (doctors / "pymanager.ini").write_text("\n".join(names * 20) + "\n", encoding="utf-8")

        real = python / "Python 3.14"
        real.mkdir()
        (real / "Python 3.14.lnk").write_bytes(shortcut(REAL_314 + r"\python.exe", ONEDRIVE))
        (real / "Python 3.14 Online Documentation.lnk").write_bytes(url_shortcut("https://docs.python.org/3.14/"))
        (real / "pymanager.ini").write_text("Python 3.14.lnk\nPython 3.14 Online Documentation.lnk\n",
                                            encoding="utf-8")
        installer = self.programs / "Python 3.12"
        installer.mkdir()
        (installer / "Python 3.12 (64-bit).lnk").write_bytes(shortcut(REAL_312 + r"\python.exe"))
        self.kept_files = sorted(str(p.relative_to(self.programs)) for p in self.programs.rglob("*")
                                 if p.is_file() and "3.15" not in str(p))

    def test_the_launcher_names_no_python_in_a_doctors_directory(self):
        _, step = repair_step()
        said = step(self.ctx())
        self.assertFalse(has(self.reg, PEP514 + r"\3.15"), "py still picks the doctor's 3.15")
        for kept in (PEP514, PEP514 + r"\3.12\InstallPath", PEP514 + r"\3.12\Help\Main Python Documentation",
                     PEP514 + r"\3.14\InstallPath"):
            self.assertTrue(has(self.reg, kept), kept)
        with self.reg.OpenKey(self.reg.HKEY_CURRENT_USER, PEP514 + r"\3.12\InstallPath") as key:
            self.assertEqual(REAL_312 + r"\python.exe", self.reg.QueryValueEx(key, "ExecutablePath")[0])
        self.assertNotEqual("", said)

    def test_installed_apps_no_longer_list_it(self):
        _, step = repair_step()
        step(self.ctx())
        self.assertFalse(has(self.reg, UNINSTALL + r"\pymanager-pythoncore-3.15-64"))
        for kept in ("pymanager-pythoncore-3.14-64", "Microsoft VS Code", "NoFolder"):
            self.assertTrue(has(self.reg, UNINSTALL + "\\" + kept), kept)

    def test_the_start_menu_has_no_folder_of_it(self):
        _, step = repair_step()
        step(self.ctx())
        self.assertFalse(os.path.lexists(self.programs / "Python" / "Python 3.15"),
                         "the Start menu still offers the doctor's Python 3.15")
        self.assertEqual(self.kept_files, sorted(str(p.relative_to(self.programs))
                                                 for p in self.programs.rglob("*") if p.is_file()))

    def test_run_again_it_finds_nothing(self):
        _, step = repair_step()
        self.assertNotEqual("", step(self.ctx()))
        self.assertEqual("", step(self.ctx()))


if __name__ == "__main__":
    unittest.main()
