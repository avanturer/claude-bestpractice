"""Card 0218 (#533): the plugin's own live probes leave no chat behind.

Live 06.12: 114 headless transcripts in 30 days on the founder's machine, 112 of them from this
repository's own probes and checks (`make checkup`, decision 0130, the payload capture), each a chat
in the VS Code extension's Sessions list that never went away. Every place here that starts a real
`claude` session either passes `--no-session-persistence` or, where it must resume or read the
transcript, chooses the id with `--session-id` and removes the transcript after, as
`rulescope._probe_one` does (card 0180). No gate is added (decision 0145).

`claude` is stubbed where each tool calls it: no real session starts.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from helpers import REPO_ROOT

from claude_bestpractice import hostos


def _tool(name: str):
    """A tool's module, loaded once per process: its dataclasses look their module up by name."""
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "tools" / f"{name}.py")
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return sys.modules[name]


checkup = _tool("checkup")
capture = _tool("capture_payloads")

# A chat the founder had open in the same project folder: never the probe's to take.
NEIGHBOUR = "a1b2c3d4-0000-4000-8000-0000000000ff"


class ConfigCase(unittest.TestCase):
    """A config dir of its own, with a neighbour's chat in it, as a probe's sessions would land."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bp-0218-"))
        self.addCleanup(hostos.remove_tree, self.tmp)
        self.config = self.tmp / "config"
        patched = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)})
        patched.start()
        self.addCleanup(patched.stop)
        self.neighbour = self.persist(NEIGHBOUR)

    def persist(self, session: str, folder: str = "-tmp-probe-repo") -> Path:
        """What Claude Code writes for a session: `<id>.jsonl` and the `<id>/` folder beside it."""
        path = self.config / "projects" / folder / f"{session}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"type": "user", "sessionId": session}) + "\n", encoding="utf-8")
        (path.parent / session / "subagents").mkdir(parents=True, exist_ok=True)
        (path.parent / session / "subagents" / "agent-1.jsonl").write_text("{}\n", encoding="utf-8")
        return path

    def left(self) -> list[str]:
        """Every session still persisted, the neighbour's aside."""
        projects = self.config / "projects"
        return sorted(str(p.relative_to(projects)) for p in projects.glob("*/*")
                      if p.stem != NEIGHBOUR and p.name != NEIGHBOUR)

    def assertOnlyTheNeighbourStays(self) -> None:
        self.assertEqual([], self.left())
        self.assertTrue(self.neighbour.exists())
        self.assertTrue((self.neighbour.parent / NEIGHBOUR).is_dir())


def _after(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1] if flag in argv else ""


def _a_uuid(text: str) -> bool:
    try:
        return str(uuid.UUID(text)) == text
    except ValueError:
        return False


class TestTheCheckupNamesItsSessions(unittest.TestCase):
    def test_the_first_step_chooses_its_id_and_a_follow_up_resumes_it(self):
        first = checkup.command("do it", "", 30, session="sid-1")
        self.assertEqual("sid-1", _after(first, "--session-id"))
        self.assertNotIn("--resume", first)
        then = checkup.command("+merge", "sid-1", 30)
        self.assertEqual("sid-1", _after(then, "--resume"))
        self.assertNotIn("--session-id", then)
        for argv in (first, then):
            self.assertEqual(["--allowedTools", "Bash"], argv[-2:])

    def test_a_first_step_given_no_id_still_chooses_one(self):
        self.assertTrue(_a_uuid(_after(checkup.command("do it", "", 30), "--session-id")))


class TestACheckupLeavesNoChat(ConfigCase):
    """`_steps` with the session stubbed: each step persists as Claude Code would, under the id
    it was given, or a new one where a resume forks."""

    def setUp(self) -> None:
        super().setUp()
        self.run_ = checkup.Run(logs=self.tmp, work=self.tmp, env={}, slots=None,
                                args=SimpleNamespace(memory_mb=64, timeout=5, model="", keep=False))
        self.place = SimpleNamespace(repo=self.tmp, gh_log=self.tmp / "gh.log",
                                     gh_state=self.tmp / "gh.json")
        self.argvs: list[list[str]] = []

    def step(self, prints_id: bool = True, forks: bool = False, code=0):
        def fake(run, _place, cmd, log):
            self.argvs.append(cmd)
            session = _after(cmd, "--session-id") or _after(cmd, "--resume")
            if forks and "--resume" in cmd:
                session = str(uuid.uuid4())
            self.persist(session)
            lines = [{"type": "system", "subtype": "init", "session_id": session},
                     {"type": "result", "subtype": "success", "session_id": session}] if prints_id else []
            (run.logs / f"{log}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in lines))
            (run.logs / f"{log}.err").write_text("")
            return code
        return fake

    def steps(self, fake, count: int = 2):
        with mock.patch.object(checkup, "_session", side_effect=fake):
            return checkup._steps(self.run_, self.place, [{"prompt": f"p{n}"} for n in range(count)], "s.0")

    def test_every_step_of_a_session_goes_once_its_steps_are_done(self):
        streams = self.steps(self.step())
        self.assertEqual(2, len(streams))
        self.assertTrue(_a_uuid(_after(self.argvs[0], "--session-id")))
        self.assertEqual(_after(self.argvs[0], "--session-id"), _after(self.argvs[1], "--resume"))
        self.assertOnlyTheNeighbourStays()

    def test_a_resume_that_took_a_new_id_goes_too(self):
        self.steps(self.step(forks=True), count=3)
        self.assertEqual(3, len(self.argvs))
        self.assertOnlyTheNeighbourStays()

    def test_a_step_stopped_before_it_printed_its_id_goes_too(self):
        streams = self.steps(self.step(prints_id=False, code=None))
        self.assertEqual(1, len(streams))
        self.assertOnlyTheNeighbourStays()

    def test_a_checkup_stopping_between_steps_still_removes_what_ran(self):
        first = self.step()

        def fake(*step):
            if self.argvs:
                raise checkup.Stopped()
            return first(*step)

        with self.assertRaises(checkup.Stopped):
            self.steps(fake)
        self.assertOnlyTheNeighbourStays()


class TestThePayloadCaptureLeavesNoChat(ConfigCase):
    def fake_run(self, argvs: list, forks: bool = True):
        def run(argv, **_):
            argvs.append(argv)
            session = _after(argv, "--session-id") or _after(argv, "--resume")
            if forks and "--resume" in argv:
                session = str(uuid.uuid4())
            self.persist(session)
            return SimpleNamespace(returncode=0, stdout=json.dumps({"session_id": session}), stderr="")
        return run

    def test_the_headless_session_and_its_compact_go_once_captured(self):
        argvs: list = []
        log = self.tmp / "payloads.jsonl"
        with mock.patch.object(capture.subprocess, "run", side_effect=self.fake_run(argvs)):
            capture._capture(self.tmp, self.tmp / "probe", log)
        self.assertEqual(2, len(argvs))
        chosen = _after(argvs[0], "--session-id")
        self.assertTrue(_a_uuid(chosen))
        self.assertEqual(chosen, _after(argvs[1], "--resume"))
        self.assertOnlyTheNeighbourStays()

    def test_a_session_that_printed_nothing_goes_too(self):
        def run(argv, **_):
            self.persist(_after(argv, "--session-id"))
            return SimpleNamespace(returncode=1, stdout="", stderr="boom")

        with mock.patch.object(capture.subprocess, "run", side_effect=run), \
                self.assertRaises(SystemExit):
            capture._capture(self.tmp, self.tmp / "probe", self.tmp / "payloads.jsonl")
        self.assertOnlyTheNeighbourStays()

    def test_the_code_mode_session_names_its_id_before_the_flag_that_takes_every_word(self):
        command = capture.code_mode_command(Path("/probe"), "sid-2")
        self.assertEqual("sid-2", _after(command, "--session-id"))
        self.assertLess(command.index("--session-id"), command.index("--allowedTools"))
        self.assertEqual(capture.CODE_MODE_PROMPT, command[1])

    def test_the_code_mode_session_goes_once_it_ended(self):
        argvs: list = []
        out = io.StringIO()
        with mock.patch.object(capture, "_version", return_value="2.1.330"), \
                mock.patch.object(capture.subprocess, "run", side_effect=self.fake_run(argvs)), \
                mock.patch.object(capture, "CODE_MODE_FIXTURE", self.tmp / "fixture.json"), \
                mock.patch.object(capture, "ROOT", self.tmp), contextlib.redirect_stdout(out):
            capture._code_mode(self.tmp, self.tmp)
        self.assertEqual(1, len(argvs))
        self.assertTrue(_a_uuid(_after(argvs[0], "--session-id")))
        self.assertOnlyTheNeighbourStays()


# What a `claude` call that starts no session begins with: a subcommand or a flag that answers and exits.
NO_SESSION = {"--version", "agents", "plugin", "rm", "update", "mcp", "doctor"}
# A call whose subcommand is not written where it is made: why it starts no session, held by a test below.
NOT_WRITTEN_THERE = {("plugin/lib/claude_bestpractice/selfupdate.py", "_call"):
                     "selfupdate.plan hands it `plugin ...` calls only"}
KEPT_FROM = ("--no-session-persistence", "--session-id")


def _python_sources() -> list[Path]:
    found = [*sorted((REPO_ROOT / "tools").glob("*.py")),
             *sorted((REPO_ROOT / "plugin" / "lib").rglob("*.py")), REPO_ROOT / "tests" / "helpers.py"]
    for path in sorted((REPO_ROOT / "plugin" / "bin").iterdir()):
        if path.is_file() and path.read_text(encoding="utf-8", errors="replace").startswith("#!") \
                and "python" in path.read_text(encoding="utf-8", errors="replace").splitlines()[0]:
            found.append(path)
    return found


def _a_claude_argv(node: ast.AST) -> bool:
    """A list literal that begins with `claude`, by name or by the variable holding its path."""
    if not isinstance(node, ast.List) or len(node.elts) < 2:
        return False
    head = node.elts[0]
    return (isinstance(head, ast.Constant) and head.value == "claude") or \
        (isinstance(head, ast.Name) and head.id in ("claude", "cli"))


def _claude_calls(path: Path):
    """Each list in `path` that begins with `claude`, the function it is in, and what follows it."""
    source = path.read_text(encoding="utf-8")
    functions = [node for node in ast.walk(ast.parse(source))
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for function in functions:
        for node in filter(_a_claude_argv, ast.walk(function)):
            yield function, node.elts[1], ast.get_source_segment(source, function) or ""


class TestEverySpawnSiteKeepsNoChat(unittest.TestCase):
    """The inventory: a `claude` call added anywhere the card names that starts a session and keeps
    it fails here, by file and function."""

    def test_every_python_call_that_starts_a_session_keeps_none(self):
        seen, wrong = set(), []
        for path in _python_sources():
            rel = path.relative_to(REPO_ROOT).as_posix()
            for function, second, body in _claude_calls(path):
                seen.add((rel, function.name))
                if isinstance(second, ast.Constant) and second.value in NO_SESSION:
                    continue
                if (rel, function.name) in NOT_WRITTEN_THERE:
                    continue
                if not any(flag in body for flag in KEPT_FROM):
                    wrong.append(f"{rel}:{function.name}")
        self.assertEqual([], wrong)
        # The inventory reads what it should: the four sites that start one are among those seen.
        for site in (("tools/checkup.py", "command"), ("tools/capture_payloads.py", "_session"),
                     ("tools/capture_payloads.py", "code_mode_command"),
                     ("plugin/lib/claude_bestpractice/rulescope.py", "_probe_one")):
            self.assertIn(site, seen)

    def test_the_self_update_runs_plugin_calls_only(self):
        from claude_bestpractice import selfupdate

        with mock.patch.object(selfupdate, "installed", return_value={
                "a": [{"scope": "user"}], selfupdate.CURATED: [{"scope": "user"}]}):
            calls = selfupdate.plan([], {"curated_installed_at": 1.0})
        self.assertTrue(calls)
        self.assertEqual({"plugin"}, {argv[0] for argv, _ in calls})

    def test_no_shell_line_in_the_makefile_or_the_release_steps_keeps_a_chat(self):
        headless = re.compile(r"^\s*(?:@)?claude\s+(?:.*\s)?(?:-p|--print)\b")
        for name in ("Makefile", "RELEASING.md"):
            for number, line in enumerate((REPO_ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
                if headless.search(line):
                    with self.subTest(file=name, line=number):
                        self.assertTrue(any(flag in line for flag in KEPT_FROM), line)

    def test_the_release_steps_end_a_background_live_check_with_claude_rm(self):
        text = (REPO_ROOT / "RELEASING.md").read_text(encoding="utf-8")
        step = text[text.index("4. **`make checkup`"):text.index("\n5. ")]
        self.assertIn("claude --bg", step)
        self.assertIn("claude rm", step)
        self.assertIn("--no-session-persistence", step)


if __name__ == "__main__":
    unittest.main()
