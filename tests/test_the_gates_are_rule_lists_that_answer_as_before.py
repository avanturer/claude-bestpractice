"""Card 0242: pre-tool and evidence-gate become ordered lists of small named rules, and answer every
call as they did before.

Two promises. The shape: each gate's main is a short loop over RULES, a tuple of named functions, none
of them long. The answers: every call is answered by this tree's gate with the decision, the message
and the exit code the gate of BEFORE gave it (the rename's commit; 3.2.0's before it). Asked of
the calls built in below on every run, and with VBW_REPLAY_DAYS=14 also of every call the
transcripts of those days hold, the ones tools/replay.py reads: each tool call pre-tool's matcher
takes, and each turn a session ended, as a Stop.

Neither side is asked on the founder's disk. Each call is judged in a world of its own: a throwaway
repository with its own home, temp directory and transcript, made once and put back at the same path
for each side, so a message naming a path names the same one. A recorded call's paths are moved into
it: the directory it ran in becomes the world's repository, the home, /tmp and /mnt the world's. A
gate that still writes outside the world meets a PermissionError from an audit hook, the same on both
sides, rather than the founder's files.

The comparison is the rewrite's, not every later card's: a card that changes an answer on purpose
takes EveryCallIsAnsweredAsBefore out in its own diff (decision 0202), where the merge's reviewer
reads why.
"""

from __future__ import annotations

import hashlib
import inspect
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

from helpers import REPO_ROOT, gate_module, git, harness_matches, turn

import forked_hook
from vibecode_bestway.hostos import remove_tree

# What "before" means: the gates as the rename to vibecode-bestway (card 0319) left them. Until then
# it was 3.2.0, the commit card 0242 was specified on; the rename changed every answer's names and
# nothing else, and a comparison across it would only have compared names.
BEFORE = "c3d3dcb01382750b7f6701f0b795be78be59bc53"
# Days of transcripts whose calls are replayed besides the built-in ones; unset, none are.
DAYS = "VBW_REPLAY_DAYS"
# Where those transcripts are: the projects folder of the home the suite was started from.
PROJECTS = "VBW_REPLAY_PROJECTS"
# A loop over the rules, with the reading of the event before it, is no longer than this.
LONGEST_MAIN = 40
# A rule a session can read whole.
LONGEST_RULE = 120
SHOWN = 20

# Stand-ins for the paths of a recorded call, put back as the world's when it is asked.
REPO, HOME, TMP, MNT = "@@REPO@@", "@@HOME@@", "@@TMP@@", "@@MNT@@"
SESSION = "replay-session"
# The founder's opening turn of the world's transcript, at a fixed moment both sides read alike.
OPENED_AT = 1765400000.0


def rules_of(name: str):
    """The gate called name loaded from this tree, and its RULES: the entry point card 0242 adds."""
    gate = gate_module(name)
    rules = getattr(gate, "RULES", None)
    if rules is None:
        raise AssertionError(f"{name} has no RULES: card 0242's ordered tuple of the named rule "
                             "functions its main loops over")
    return gate, rules


def _lines(function) -> int:
    return len(inspect.getsource(function).splitlines())


class TheGatesAreRuleLists(unittest.TestCase):
    """Each gate's main is a short loop over RULES, a tuple of named functions, none of them long."""

    def assert_a_rule_list(self, name: str) -> None:
        gate, rules = rules_of(name)
        self.assertIsInstance(rules, (tuple, list), f"{name}.RULES")
        self.assertGreater(len(rules), 1, f"{name}.RULES holds one rule: the old main renamed")
        names = []
        for rule in rules:
            self.assertTrue(inspect.isfunction(rule), f"{name}.RULES holds {rule!r}, not a function")
            self.assertNotEqual("<lambda>", rule.__name__, f"{name}.RULES holds a lambda: name it")
            self.assertLessEqual(_lines(rule), LONGEST_RULE,
                                 f"{name}: rule {rule.__name__} is {_lines(rule)} lines")
            names.append(rule.__name__)
        self.assertEqual(len(names), len(set(names)), f"{name}.RULES names a rule twice: {names}")
        self.assertIn("RULES", gate.main.__code__.co_names, f"{name}.main never reads RULES")
        self.assertLessEqual(_lines(gate.main), LONGEST_MAIN,
                             f"{name}.main is {_lines(gate.main)} lines, not a short loop")

    def test_pre_tool_main_is_a_short_loop_over_named_rules(self):
        self.assert_a_rule_list("pre-tool")

    def test_evidence_gate_main_is_a_short_loop_over_named_rules(self):
        self.assert_a_rule_list("evidence-gate")


# The token a write carries, made here so no file of this repository holds one.
_TOKEN = "ghp_" + hashlib.sha256(b"card 0242").hexdigest()[:36]


def _call(tool: str, given: dict, world: str = "base") -> dict:
    return {"gate": "pre-tool", "world": world, "event": {"tool_name": tool, "tool_input": given}}


def _bash(command: str, world: str = "base") -> dict:
    return _call("Bash", {"command": command, "description": "replayed"}, world)


def built_in_calls() -> list[dict]:
    """One call or more for each family of pre-tool's rules, in the worlds they turn on."""
    calls = [
        _bash("ls -la"),
        _bash("git status"),
        _bash("make test"),
        _bash("git commit -qam wip"),
        _bash("cat .git/vibecode-bestway/sessions/x.json"),
        _bash("echo '{}' > .git/vibecode-bestway/green"),
        _bash("cp README.md .git/vibecode-bestway/green"),
        _bash("python3 -c \"open('.git/vibecode-bestway/x', 'w').write('1')\""),
        _bash("rm -rf .claude/vibecode-bestway"),
        _bash("sed -i 's/seed/sown/' README.md"),
        _bash(f"printf 'API_KEY=%s' {_TOKEN} > .env"),
        _bash("git push origin main"),
        _bash("git push --force origin HEAD:main"),
        _bash("git reset --hard HEAD~1"),
        _bash("git stash pop"),
        _bash("git worktree remove ../sibling"),
        _bash(f"rm -rf {TMP}/scratch"),
        _bash(f"cd {HOME}/elsewhere && git status"),
        _bash("gh pr view 12"),
        _bash("gh pr merge 12 --squash"),
        _bash("claude -p '+merge'"),
        _bash("vbw-plan add 'replayed card' --paths app.py"),
        _bash("vbw profile lite"),
        _bash("npm run deploy:prod"),
        _bash("kubectl apply -f deploy.yaml --context production"),
        _bash("eas update --channel production"),
        _call("Write", {"file_path": f"{REPO}/src/app.py", "content": "print(1)\n"}),
        _call("Write", {"file_path": f"{REPO}/.env", "content": f"TOKEN={_TOKEN}\n"}),
        _call("Write", {"file_path": f"{REPO}/.claude/vibecode-bestway/config.json",
                        "content": "{}\n"}),
        _call("Write", {"file_path": f"{REPO}/.claude/settings.json", "content": json.dumps(
            {"enabledPlugins": {"vibecode-bestway@vibecode-bestway": False}})}),
        _call("Write", {"file_path": f"{REPO}/migrations/0002_drop.sql",
                        "content": "DROP TABLE users;\n"}),
        _call("Write", {"file_path": f"{TMP}/notes.txt", "content": "scratch\n"}),
        _call("Edit", {"file_path": f"{REPO}/README.md", "old_string": "seed",
                       "new_string": "seed, grown"}),
        _call("MultiEdit", {"file_path": f"{REPO}/app.py",
                            "edits": [{"old_string": "x = 0", "new_string": "x = 1"}]}),
        _call("NotebookEdit", {"notebook_path": f"{REPO}/n.ipynb", "new_source": "x = 1"}),
        _call("Agent", {"description": "look into it", "subagent_type": "general-purpose",
                        "prompt": "Find where the config is read."}),
        _call("AskUserQuestion", {"questions": [{"question": "Which one?", "header": "Pick",
                                                 "options": [{"label": "a"}, {"label": "b"}],
                                                 "multiSelect": False}],
                                  "answers": {"Which one?": "a"}}),
        _call("AskUserQuestion", {"questions": [
            {"question": f"Question {n}?", "header": f"Q{n}", "multiSelect": False,
             "options": [{"label": "yes"}, {"label": "no"}]} for n in range(4)]}),
        _call("CronCreate", {"cron": "0 9 * * *", "prompt": "+merge", "recurring": False}),
        _call("ScheduleWakeup", {"delaySeconds": 600, "prompt": "+release",
                                 "reason": "check the run"}),
        _call("SendMessage", {"to": "other", "message": "+merge"}),
        _call("WebSearch", {"query": f"why does {_TOKEN} fail"}),
        _call("mcp__parallel__web_search", {"objective": "fastapi lifespan",
                                            "search_queries": ["fastapi lifespan"]}),
        _call("mcp__plugin_vibecode-bestway_exa__web_search_exa", {"query": "sqlite wal mode"}),
        _call("mcp__claude_ai_GitHub__pull_request_read",
              {"method": "get", "owner": "o", "repo": "r", "pullNumber": 12}),
        _call("mcp__claude_ai_GitHub__merge_pull_request",
              {"owner": "o", "repo": "r", "pullNumber": 12, "merge_method": "squash"}),
        _call("mcp__serena__create_text_file", {"relative_path": "notes.md", "content": "x\n"}),
        _call("EnterWorktree", {"name": "feature-x"}),
    ]
    for world in ("guarded", "lite", "off"):
        calls += [_bash("echo '{}' > .git/vibecode-bestway/green", world),
                  _bash("git push origin main", world),
                  _call("Write", {"file_path": f"{REPO}/src/app.py", "content": "print(1)\n"}, world),
                  _call("Write", {"file_path": f"{REPO}/.env", "content": f"TOKEN={_TOKEN}\n"}, world),
                  _call("Agent", {"description": "look into it", "subagent_type": "general-purpose",
                                  "prompt": "Find where the config is read."}, world)]
    return calls


def _stop(world: str, said: str = "Done.", **extra) -> dict:
    return {"gate": "evidence-gate", "world": world,
            "event": {"stop_hook_active": False, "last_assistant_message": said, **extra}}


def built_in_stops() -> list[dict]:
    """A Stop in each world evidence-gate's rules turn on."""
    return [
        _stop("base"),
        _stop("written"),
        _stop("green"),
        _stop("green", "Opened #12; it waits on your word."),
        _stop("written", stop_hook_active=True),
        _stop("written", background_tasks=[{"type": "subagent", "status": "running",
                                            "description": "look into it"}]),
        _stop("red"),
        _stop("unfinished"),
        _stop("guarded"),
        _stop("lite"),
        _stop("off"),
    ]


def _real_projects() -> Path | None:
    """The transcripts of the home the suite was started from; the suite's own HOME is a sandbox."""
    named = os.environ.get(PROJECTS)
    if named:
        return Path(named)
    try:
        import pwd  # noqa: PLC0415 - POSIX only; elsewhere the folder is named

        return Path(pwd.getpwuid(os.getuid()).pw_dir) / ".claude" / "projects"
    except (ImportError, KeyError):
        return None


def _transcripts(days: float) -> list[Path]:
    projects = _real_projects()
    if projects is None or not projects.is_dir():
        return []
    cut = time.time() - days * 86400
    found = []
    for path in projects.rglob("*.jsonl"):
        try:
            if path.stat().st_mtime >= cut:
                found.append(path)
        except OSError:
            continue
    return sorted(found)


def _records(path: Path):
    try:
        lines = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return
    with lines:
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict):
                yield line, record


def _held(text: str, cwd: str, home: str) -> str:
    """text with the paths of the machine it was recorded on put as stand-ins."""
    for real, stand_in in ((cwd, REPO), (home, HOME), ("/tmp", TMP), ("/mnt", MNT)):
        if real and real != "/":
            text = text.replace(real, stand_in)
    return text


def _held_value(value, cwd: str, home: str):
    if isinstance(value, str):
        return _held(value, cwd, home)
    if isinstance(value, list):
        return [_held_value(item, cwd, home) for item in value]
    if isinstance(value, dict):
        return {key: _held_value(item, cwd, home) for key, item in value.items()}
    return value


def _real_home() -> str:
    projects = _real_projects()
    return str(projects.parent.parent) if projects else ""


def _gated_calls(record: dict, matcher: str) -> list[dict]:
    """The tool calls of an assistant record that pre-tool's matcher takes."""
    content = (record.get("message") or {}).get("content") if record.get("type") == "assistant" else None
    return [block for block in content if isinstance(block, dict) and block.get("type") == "tool_use"
            and isinstance(block.get("input"), dict)
            and harness_matches(matcher, str(block.get("name") or ""))] \
        if isinstance(content, list) else []


def recorded_calls(days: float) -> list[dict]:
    """Every distinct call pre-tool's matcher takes in the transcripts of days, in the base world."""
    home = _real_home()
    matcher = json.loads((REPO_ROOT / "plugin" / "hooks" / "hooks.json").read_text(
        encoding="utf-8"))["hooks"]["PreToolUse"][0]["matcher"]
    calls: dict[str, dict] = {}
    for path in _transcripts(days):
        for _, record in _records(path):
            for block in _gated_calls(record, matcher):
                call = _call(str(block["name"]),
                             _held_value(block["input"], str(record.get("cwd") or ""), home))
                key = hashlib.sha256(json.dumps(call, sort_keys=True).encode(
                    "utf-8", "surrogatepass")).hexdigest()
                calls.setdefault(key, call)
    return list(calls.values())


# Of a recorded turn, the records its Stop's transcript keeps: its last ones, none of them huge.
TURN_KEPT = 20
RECORD_KEPT = 16 * 1024


def _founders_turn(record: dict) -> bool:
    if record.get("type") != "user" or record.get("isSidechain") or record.get("isMeta"):
        return False
    content = (record.get("message") or {}).get("content")
    if isinstance(content, list):
        return not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
    return isinstance(content, str)


def _ends_a_turn(record: dict) -> bool:
    return record.get("type") == "assistant" and not record.get("isSidechain") \
        and (record.get("message") or {}).get("stop_reason") == "end_turn"


def _recorded_stop(record: dict, kept: list[str], home: str) -> dict:
    """The Stop that ended record's turn, in the green world, its transcript the turn's last lines."""
    cwd = str(record.get("cwd") or "")
    said = "\n".join(str(block.get("text") or "") for block in record["message"].get("content") or []
                     if isinstance(block, dict) and block.get("type") == "text")
    stop = _stop("green", _held(said, cwd, home))
    stop["transcript"] = [_held(line.rstrip("\n"), cwd, home) for line in kept[-TURN_KEPT:]]
    return stop


def recorded_stops(days: float) -> list[dict]:
    """Every turn a session ended in the transcripts of days, as a Stop."""
    home = _real_home()
    stops = []
    for path in _transcripts(days):
        kept: list[str] = []
        for line, record in _records(path):
            kept = [] if _founders_turn(record) else kept
            if len(line) <= RECORD_KEPT:
                kept.append(line)
            if _ends_a_turn(record):
                stops.append(_recorded_stop(record, kept, home))
    return stops


_WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def _first(args: tuple) -> list:
    return [args[0]]


def _second(args: tuple) -> list:
    return [args[1]]


def _both(args: tuple) -> list:
    return [args[0], args[1]]


def _opened_for_writing(args: tuple) -> list:
    path, mode, flags = args
    writes = (isinstance(flags, int) and flags & _WRITES) or (mode and any(c in mode for c in "wax+"))
    return [path] if writes else []


def _word(word) -> str:
    return os.fsdecode(word) if isinstance(word, (str, bytes)) else str(word)


def _started_in(args: tuple) -> list:
    """The folder a program starts in, and the ones git is pointed at."""
    _, argv, cwd, _ = args
    words = [_word(w) for w in (argv if isinstance(argv, (list, tuple)) else [argv])]
    pointed = [words[at + 1] for at, word in enumerate(words[:-1]) if word == "-C"]
    pointed += [w.split("=", 1)[1] for w in words if w.startswith(("--git-dir=", "--work-tree="))]
    return [cwd, *pointed]


# The paths each audited event writes or starts in, by the event's name.
_NAMED_BY = {"open": _opened_for_writing, "subprocess.Popen": _started_in,
             "os.rename": _both, "shutil.move": _both,
             **dict.fromkeys(("os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.utime",
                              "os.truncate", "shutil.rmtree"), _first),
             **dict.fromkeys(("os.symlink", "os.link", "shutil.copyfile", "shutil.copytree",
                              "shutil.copymode", "shutil.copystat"), _second)}


def _inside(path, allowed: str) -> bool:
    if path is None or isinstance(path, int):
        return True
    full = os.path.realpath(os.path.join(os.getcwd(), os.fsdecode(os.fspath(path))))
    return full == allowed or full.startswith((allowed + os.sep, "/dev/"))


def fenced(root: Path) -> None:
    """From now on this process, and every gate it forks, is refused a write outside root: an audit
    hook raises PermissionError on a file opened for writing, a path moved, made or removed, and a
    program started in or pointed at (git's -C, --git-dir, --work-tree) a folder outside it."""
    allowed = os.path.realpath(root)

    def fence(event: str, args: tuple) -> None:
        named = _NAMED_BY.get(event)
        for path in named(args) if named else []:
            if not _inside(path, allowed):
                raise PermissionError(f"replay: {event} outside the world: {path}")

    sys.addaudithook(fence)


class World:
    """One worker's worlds: each shape made once at one path and put back there for every run."""

    def __init__(self, scratch: Path, before: Path):
        self.path = scratch / "w"
        self.saved = scratch / "saved"
        self.before = before
        self.made: set[str] = set()

    @property
    def repo(self) -> Path:
        return self.path / "repo"

    @property
    def home(self) -> Path:
        return self.path / "home"

    @property
    def transcript(self) -> Path:
        return self.home / ".claude" / "projects" / "-replay" / "replay.jsonl"

    def placed(self, value):
        """value with the stand-ins of a recorded call put as this world's paths."""
        if isinstance(value, str):
            for stand_in, real in ((REPO, self.repo), (HOME, self.home), (TMP, self.path / "tmp"),
                                   (MNT, self.path / "mnt")):
                value = value.replace(stand_in, str(real))
            return value
        if isinstance(value, list):
            return [self.placed(item) for item in value]
        if isinstance(value, dict):
            return {key: self.placed(item) for key, item in value.items()}
        return value

    def put_back(self, shape: str) -> None:
        """The world of shape at self.path, as it was made."""
        remove_tree(self.path)
        if shape not in self.made:
            self._make(shape)
            shutil.copytree(self.path, self.saved / shape, symlinks=True)
            self.made.add(shape)
            return
        shutil.copytree(self.saved / shape, self.path, symlinks=True)

    def env(self) -> dict:
        home = str(self.home)
        return {**os.environ, "HOME": home, "USERPROFILE": home,
                "APPDATA": os.path.join(home, "AppData", "Roaming"),
                "LOCALAPPDATA": os.path.join(home, "AppData", "Local"),
                "GH_CONFIG_DIR": os.path.join(home, "gh"),
                "TMPDIR": str(self.path / "tmp"), "TMP": str(self.path / "tmp"),
                "TEMP": str(self.path / "tmp"), "CLAUDE_PROJECT_DIR": str(self.repo),
                "VIBECODE_BESTWAY_NO_HANDOVER": "1"}

    def ask(self, gate: Path, event: dict) -> subprocess.CompletedProcess:
        """gate's answer to event, as the harness would get it, from inside the world."""
        whole = {"session_id": SESSION, "transcript_path": str(self.transcript),
                 "cwd": str(self.repo), **self.placed(event)}
        # A fork carries what this process has not yet flushed into the gate's output.
        sys.stdout.flush()
        sys.stderr.flush()
        return forked_hook.run_gate(gate, json.dumps(whole), self.repo, env=self.env(), timeout=180)

    def _make(self, shape: str) -> None:
        for folder in (self.transcript.parent, self.path / "tmp", self.path / "mnt"):
            folder.mkdir(parents=True)
        self.repo.mkdir()
        for args in (["init", "-q", "-b", "main"], ["config", "user.email", "replay@vibecode-bestway"],
                     ["config", "user.name", "replay"], ["config", "commit.gpgsign", "false"],
                     # Keep the seed commit's maintenance.lock from racing put_back's copy.
                     ["config", "maintenance.auto", "false"]):
            git(args, self.repo)
        (self.repo / "README.md").write_text("seed\n", encoding="utf-8")
        (self.repo / "app.py").write_text("x = 0\n", encoding="utf-8")
        config = {"test_command": ["python3", "-c",
                                   "raise SystemExit(1)" if shape == "red" else "pass"]}
        if shape == "green":
            config["test_command"] = ["python3", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
            (self.repo / "tests").mkdir()
            (self.repo / "tests" / "test_app.py").write_text("def test_app():\n    assert True\n",
                                                             encoding="utf-8")
        if shape != "guarded":
            config.update(require_worktree=False, protect_trunk=False)
        if shape == "off":
            config["enabled"] = False
        held = self.repo / ".claude" / "vibecode-bestway" / "config.json"
        held.parent.mkdir(parents=True)
        held.write_text(json.dumps(config), encoding="utf-8")
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "seed"], self.repo)
        # Every shape names its profile: BEFORE read no file as full, this tree reads it as lite.
        kept = self.repo / ".git" / "vibecode-bestway" / "profile.json"
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps({"profile": "lite" if shape == "lite" else "full"}), encoding="utf-8")
        self.transcript.write_text(json.dumps(turn("carry on", OPENED_AT)) + "\n", encoding="utf-8")
        if shape in ("written", "green", "red", "unfinished", "guarded", "lite", "off"):
            # The chat's first hook sees the tree before it writes (card 0135), by BEFORE's gate.
            self.ask(self.before / "plugin" / "bin" / "pre-tool", {
                "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": str(self.repo / "app.py"), "content": ""}})
            (self.repo / "app.py").write_text(
                "def f():\n    raise NotImplementedError  # TODO\n" if shape == "unfinished"
                else "x = 1\n", encoding="utf-8")


# A warning Python prints names the line it came from, which a rewrite moves.
_WARNING = re.compile(r"^.*:\d+: \w*Warning: ")


def _told(stderr: str) -> list[str]:
    """What a gate wrote on stderr, which a block hands the session whole: a warning's place and a
    traceback's frames left out, since the rewrite moves every line; the exception it ends on kept."""
    told, frames = [], False
    for line in stderr.splitlines():
        if line.startswith("Traceback (most recent call last):"):
            frames = True
            continue
        if frames and (line.startswith(" ") or not line.strip()):
            continue
        frames = False
        if _WARNING.match(line):
            frames = True
            line = _WARNING.sub("<warning> ", line)
        told.append(line)
    return told


def _answer(done: subprocess.CompletedProcess, roots: tuple[Path, Path]) -> dict:
    """What a gate's run said: its exit, its output, and what it told the session on stderr."""
    out, err = done.stdout, done.stderr
    for root in roots:
        out = out.replace(str(root / "plugin"), "<plugin>")
        err = err.replace(str(root / "plugin"), "<plugin>")
    try:
        said = json.loads(out) if out.strip() else None
    except ValueError:
        said = out
    return {"exit": done.returncode, "said": said, "told": _told(err)}


def judged(calls: list[dict], before: Path, after: Path, scratch: Path) -> list[dict]:
    """Each call asked of before's gate and after's in the same world: the ones they answer
    differently, with both answers."""
    world = World(scratch, before)
    differences = []
    for call in calls:
        hook = "Stop" if call["gate"] == "evidence-gate" else "PreToolUse"
        event = {"hook_event_name": hook, **call["event"]}
        answers = []
        for root in (before, after):
            world.put_back(call["world"])
            if "transcript" in call:
                world.transcript.write_text("".join(world.placed(line) + "\n"
                                                    for line in call["transcript"]), encoding="utf-8")
            answers.append(_answer(world.ask(root / "plugin" / "bin" / call["gate"], event),
                                   (before, after)))
        if answers[0] != answers[1]:
            differences.append({"call": call, "before": answers[0], "after": answers[1]})
    remove_tree(world.path)
    return differences


def _workers(count: int) -> int:
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    return max(1, min(cpus, count // 8 or 1))


def replayed(calls: list[dict], before: Path, after: Path, scratch: Path) -> list[dict]:
    """judged over calls dealt across worker processes, each with worlds of its own."""
    jobs = _workers(len(calls))
    running = []
    for index in range(jobs):
        part = scratch / f"worker-{index}"
        part.mkdir()
        (part / "calls.json").write_text(json.dumps(calls[index::jobs]), encoding="utf-8")
        with (part / "err").open("w", encoding="utf-8") as err:
            running.append((part, subprocess.Popen(
                [sys.executable, "-B", str(Path(__file__).resolve()), "--judge", str(before), str(after),
                 str(part)], stdout=subprocess.DEVNULL, stderr=err, cwd=str(part))))
    differences = []
    for part, proc in running:
        if proc.wait(timeout=7200) != 0:
            raise AssertionError(f"a replay worker failed:\n{(part / 'err').read_text()[-3000:]}")
        differences += json.loads((part / "differences.json").read_text(encoding="utf-8"))
    return differences


def _shown(difference: dict) -> str:
    from vibecode_bestway import redact  # noqa: PLC0415

    call = difference["call"]
    asked = redact.scrub(" ".join(json.dumps(call["event"]).split()))[:300]
    return (f"  {call['gate']} in the {call['world']} world: {asked}\n"
            f"    before: {json.dumps(difference['before'])[:600]}\n"
            f"    after:  {json.dumps(difference['after'])[:600]}")


class EveryCallIsAnsweredAsBefore(unittest.TestCase):
    """This tree's gates and BEFORE's give every call the same decision, message and exit code."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.scratch = Path(tempfile.mkdtemp(prefix="vibecode-bestway-replay-"))
        cls.addClassCleanup(remove_tree, cls.scratch)

    def sides(self) -> tuple[Path, Path]:
        """BEFORE's plugin folder and this tree's, each put under the scratch folder once and
        compiled there, so no gate run compiles its library again. Skipped where this clone lacks
        BEFORE."""
        before, after = self.scratch / "before", self.scratch / "after"
        if not before.is_dir():
            done = subprocess.run(["git", "archive", "--format=tar", BEFORE, "plugin"], cwd=str(REPO_ROOT),
                                  capture_output=True, timeout=120)
            if done.returncode != 0:
                self.skipTest(f"this clone has no commit {BEFORE[:12]} to compare with")
            before.mkdir()
            with tarfile.open(fileobj=io.BytesIO(done.stdout)) as archive:
                members = [m for m in archive.getmembers() if m.isfile() or m.isdir()]
                archive.extractall(before, members=members)
            shutil.copytree(REPO_ROOT / "plugin", after / "plugin", symlinks=True,
                            ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
            for side in (before, after):
                subprocess.run([sys.executable, "-m", "compileall", "-q", str(side / "plugin" / "lib")],
                               check=True, capture_output=True, timeout=300)
        return before, after

    def assert_answered_as_before(self, name: str, built_in: list[dict], recorded) -> None:
        rules_of(name)
        days = os.environ.get(DAYS)
        calls = built_in + (recorded(float(days)) if days else [])
        scratch = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=self.scratch))
        differences = replayed(calls, *self.sides(), scratch)
        self.assertEqual([], differences, f"{len(differences)} of {len(calls)} call(s) are answered "
                         f"differently by this tree's {name} than by {BEFORE[:12]}'s:\n"
                         + "\n".join(_shown(d) for d in differences[:SHOWN]))

    def test_pre_tool_answers_every_call_as_before(self):
        self.assert_answered_as_before("pre-tool", built_in_calls(), recorded_calls)

    def test_evidence_gate_answers_every_stop_as_before(self):
        self.assert_answered_as_before("evidence-gate", built_in_stops(), recorded_stops)


def _judge(before: str, after: str, part: str) -> None:
    """A worker: the calls in part/calls.json judged, the differences written beside them."""
    here = Path(part)
    calls = json.loads((here / "calls.json").read_text(encoding="utf-8"))
    fenced(here)
    differences = judged(calls, Path(before), Path(after), here)
    (here / "differences.json").write_text(json.dumps(differences), encoding="utf-8")


if __name__ == "__main__" and sys.argv[1:2] == ["--judge"]:
    _judge(*sys.argv[2:5])
