"""A report published to GitHub carries no path of the founder's, on any system (#440), says
in its words what the session wrote (#436), and leaves the machine only from a copy whose version
names its code (#437).

#440: the scrub knew POSIX paths only. A Windows drive path, the doubled backslashes `str()` of an
OSError writes, a UNC share and a folder with a space went out whole, in the body and the title.
#436: sessions were taught `claude-bp-report defect "…"`, and inside double quotes bash runs
backticks and `$(…)`: the report lost exactly the code it quoted. #437: a gate run from a git
checkout of the plugin filed a public issue under a version that did not name the code it ran.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import textwrap
import unittest
import uuid
from pathlib import Path, PureWindowsPath
from unittest import mock

from helpers import BIN, REPO_ROOT, RepoCase

from claude_bestpractice import __version__, defects

# The founder's own names, which no report may carry.
PRIVATE = ("alice", "алиса", "acme", "clients", "billing", "fileserver", "Проекты", "My Project")


def _os_error(cls, number: int, words: str, *paths: str) -> str:
    """`str()` of a real OSError, as Windows writes it: `repr` of each path, doubled backslashes."""
    return f"{cls.__name__}: {cls(number, words, *paths[:1], None, *paths[1:])}"


WINDOWS = str(PureWindowsPath(r"C:\Users\alice\clients\acme\billing.py"))
SPACED = str(PureWindowsPath(r"C:\Users\alice\My Project\.git\claude-bestpractice\sessions\s.json"))
INSTALLED = r"C:\Users\alice\.claude\plugins\cache\claude-bestpractice\bestpractice\2.25.0"

LEAKS = (
    f"FileNotFoundError: {WINDOWS}",
    _os_error(FileNotFoundError, 2, "No such file or directory", WINDOWS),
    _os_error(PermissionError, 13, "Access is denied", SPACED, SPACED + ".tmp"),
    r"OSError: \\fileserver\share\acme\billing.py is offline",
    r"OSError: '\\\\fileserver\\share\\acme\\billing.py'",
    "ValueError: C:/Users/alice/clients/acme/billing.py",
    r"ValueError: C:\Users\alice/clients\acme/billing.py mixed",
    "FileNotFoundError: /home/alice/My Project/acme/billing.py",
    "FileNotFoundError: '/home/alice/My Project/acme/billing.py'",
    "FileNotFoundError: /home/алиса/проекты/acme/billing.py",
    r"FileNotFoundError: D:\Проекты\acme\billing.py",
    r"NotADirectoryError: ~\clients\acme",
)


class TestAWindowsPathIsNeverPublished(unittest.TestCase):
    def setUp(self) -> None:
        patched = mock.patch.dict(os.environ, {"USERNAME": "alice", "USER": "alice", "LOGNAME": "alice"})
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_windows_path_is_never_published(self):
        for text in LEAKS:
            with self.subTest(text=text):
                clean = defects.sanitize(text)
                for private in PRIVATE:
                    self.assertNotIn(private, clean)
                self.assertNotIn(":\\", clean)
                self.assertNotRegex(clean, r"[A-Za-z]:<")
                report = {"kind": defects.CRASH, "gate": "pre-tool", "error": text}
                for published in (defects.title(report), defects.body(report)):
                    for private in PRIVATE:
                        self.assertNotIn(private, published)
                    self.assertNotIn(":\\", published)

    def test_the_home_and_login_go_in_every_form(self):
        home = r"C:\Users\alice"
        with mock.patch.dict(os.environ, {"HOME": home, "USERPROFILE": home}):
            for text in (f"cannot read {home}\\notes", "cannot read " + home.replace("\\", "\\\\"),
                         "cannot read " + home.replace("\\", "/"), "alice's sandbox is full"):
                with self.subTest(text=text):
                    self.assertNotIn("alice", defects.sanitize(text))

    def test_the_plugins_own_frame_is_kept(self):
        for path in (INSTALLED + r"\lib\claude_bestpractice\store.py",
                     INSTALLED.replace("\\", "\\\\") + r"\\lib\\claude_bestpractice\\store.py",
                     INSTALLED.replace("\\", "/") + "/lib/claude_bestpractice/store.py"):
            with self.subTest(path=path):
                clean = defects.sanitize(f"KeyError at {path} line 306")
                self.assertIn("claude_bestpractice/store.py line 306", clean)
                self.assertNotIn("alice", clean)
        clean = defects.sanitize(f"crashed in {INSTALLED}\\bin\\pre-tool")
        self.assertIn("pre-tool", clean)
        self.assertNotIn("alice", clean)

    def test_a_session_id_is_not_published(self):
        sid = str(uuid.uuid4())
        self.assertNotIn(sid, defects.sanitize(f"no record for {sid}"))

    def test_ordinary_words_and_links_are_kept(self):
        for text in ("KeyError: 'artifact_globs'", "the gate refused claude_bestpractice/store.py",
                     "see https://github.com/avanturer/claude-bestpractice/issues/440 for more",
                     "ratio 3/4 of runs, a/b test"):
            with self.subTest(text=text):
                self.assertEqual(text, defects.sanitize(text))


class TestEveryFieldPublishedIsScrubbed(unittest.TestCase):
    """`title` and `body` put `report["gate"]`, free text from `claude-bp-report defect --gate`,
    into a public issue unscrubbed, beside the fields that were scrubbed. Every field a report
    holds is scrubbed on the way out, through one view, and the two read the report only
    through it."""

    LEAK = r"C:\Users\alice\clients\acme\billing.py and /home/alice/clients/acme/billing.py"
    STRINGS = ("signature", "gate", "error", "where", "refused", "version", "python", "platform",
               "url", "_kept_in")

    def setUp(self) -> None:
        patched = mock.patch.dict(os.environ, {"USERNAME": "alice", "USER": "alice", "LOGNAME": "alice"})
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_path_in_any_field_is_not_published(self):
        for kind, refused in ((defects.CRASH, True), (defects.OBSERVED, True),
                              (defects.OBSERVED, False)):
            report = {name: f"{name}: {self.LEAK}" for name in self.STRINGS}
            report.update(kind=kind, seen=3)
            if not refused:
                del report["refused"]
            for published in (defects.title(report), defects.body(report)):
                with self.subTest(kind=kind, refused=refused, published=published[:40]):
                    for private in PRIVATE:
                        self.assertNotIn(private, published)
                    self.assertNotIn(":\\", published)
                    self.assertNotIn("/home/", published)

    def test_title_and_body_read_the_report_only_through_the_scrubbed_view(self):
        import ast
        import inspect

        for function in (defects.title, defects.body):
            tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
            through = {id(call.args[0]) for call in ast.walk(tree)
                       if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_published"
                       and call.args}
            raw = [node.lineno for node in ast.walk(tree)
                   if isinstance(node, ast.Name) and node.id == "report" and id(node) not in through]
            self.assertEqual([], raw, f"{function.__name__} reads `report` unscrubbed")


class TestACrashNamesTheFrameAFixTouches(unittest.TestCase):
    def test_a_recursion_names_the_frame_that_repeats(self):
        """A RecursionError's deepest frame is wherever the limit happened to land; the frame
        that repeats is the loop."""
        tmp = Path(__import__("tempfile").mkdtemp(prefix="claude-bestpractice-origin-"))
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        module = tmp / "claude_bestpractice" / "loop.py"
        module.parent.mkdir()
        module.write_text(textwrap.dedent("""\
            def leaf(n):
                return str(n)


            def walk(n):
                leaf(n)
                return walk(n + 1)
            """), encoding="utf-8")
        scope: dict = {}
        exec(compile(module.read_text(encoding="utf-8"), str(module), "exec"), scope)
        try:
            scope["walk"](0)
        except RecursionError as exc:
            self.assertEqual("claude_bestpractice/loop.py:7", defects._origin(exc))
        else:
            self.fail("no RecursionError")

    def test_another_crash_names_the_deepest_frame_of_ours(self):
        try:
            defects._shorten(None)  # type: ignore[arg-type]
        except (AttributeError, TypeError) as exc:
            self.assertTrue(defects._origin(exc).startswith("claude_bestpractice/defects.py:"),
                            defects._origin(exc))


REPORT = BIN / "claude-bp-report"
SPANS = ("Tokens: `.claude/worktrees/<name>` is the linked tree's path, read by "
         "`worktree_path` after `Path.resolve()`, and `hookio.judged_at` names it; $(id) stays text")


class TestAReportsWordsArriveAsWritten(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.configure(report_defects="local")

    def report(self, *args: str, given: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(REPORT), "defect", *args], input=given,
                              capture_output=True, text=True, cwd=str(self.repo), timeout=60)

    def test_words_on_stdin_keep_their_code_spans(self):
        for args in ((), ("-",)):
            with self.subTest(args=args):
                proc = self.report(*args, given=SPANS + "\n")
                self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
                self.assertIn(SPANS, [r["error"] for r in defects.load(self.ctx())])

    @unittest.skipUnless(shutil.which("bash"), "the instruction is a bash heredoc")
    def test_the_heredoc_sessions_are_taught_runs_as_written(self):
        """The instruction itself, through bash: nothing in the words is expanded or run."""
        script = defects.HOW_TO_REPORT.replace(defects.REPORT_PLACEHOLDER, SPANS)
        proc = subprocess.run(["bash", "-c", script.replace("claude-bp-report", f"'{sys.executable}' '{REPORT}'", 1)],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=60)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn(SPANS, [r["error"] for r in defects.load(self.ctx())])

    def test_the_argument_still_works(self):
        proc = self.report("the gate refused a write the card covers by its directory")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)

    def test_no_words_at_all_is_refused_with_the_form(self):
        proc = self.report(given="")
        self.assertNotEqual(0, proc.returncode)


class TestOneInstructionTeachesTheReport(unittest.TestCase):
    def test_no_refusal_teaches_a_double_quoted_report(self):
        found = []
        for path in sorted((REPO_ROOT / "plugin").rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                try:
                    text = path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                if 'claude-bp-report defect "' in text:
                    found.append(str(path.relative_to(REPO_ROOT)))
        self.assertEqual([], found)

    def test_every_place_a_session_is_told_quotes_the_one_instruction(self):
        skill = (REPO_ROOT / "plugin" / "skills" / "founder-defaults" / "SKILL.md").read_text(encoding="utf-8")
        flat = "\n".join(line.strip() for line in skill.splitlines())
        self.assertTrue(defects.HOW_TO_REPORT in flat, "founder-defaults teaches another form")
        self.assertIn(defects.REPORT_COMMAND, REPORT.read_text(encoding="utf-8"))
        from helpers import gate_module

        refusal = gate_module("pre-tool").REFUSAL_IS_YOURS
        self.assertIn(defects.HOW_TO_REPORT, "\n".join(line.strip() for line in refusal.splitlines()))


class TestACheckoutSendsNothingOnItsOwn(RepoCase):
    """#437: a dev tree's gate auto-filed under a version number that named no code."""

    def setUp(self) -> None:
        super().setUp()
        gh = self.tmp / "gh"
        gh.mkdir()
        owner = defects.REPORT_REPO.split("/", 1)[0]
        (gh / "hosts.yml").write_text(f"github.com:\n    user: {owner}\n", encoding="utf-8")
        patched = mock.patch.dict(os.environ, {"GH_CONFIG_DIR": str(gh)})
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_report_from_a_git_checkout_copy_is_not_sent(self):
        self.assertFalse(defects.from_a_release(), "the suite runs the checkout")
        self.assertEqual(defects.LOCAL, defects.mode(self.ctx()))
        self.configure(report_defects="auto")
        self.assertEqual(defects.LOCAL, defects.mode(self.ctx()))
        proc = subprocess.run([sys.executable, str(REPORT), "defect",
                               "the gate refused a write the card covers by its directory"],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=60)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertNotIn("being filed", proc.stdout)

    def test_what_a_checkout_recorded_is_not_sent_by_a_release_of_its_number(self):
        recorded, said = defects.observed(self.ctx(), "the gate refused a write the card covers")
        self.assertTrue(recorded, said)
        self.assertEqual(f"{__version__}{defects.CHECKOUT}", defects.load(self.ctx())[0]["version"])
        with mock.patch.object(defects, "from_a_release", return_value=True):
            self.assertEqual([], defects.unsent(self.ctx()))
            self.assertEqual(1, len(defects.held_back(self.ctx())))


if __name__ == "__main__":
    unittest.main()
