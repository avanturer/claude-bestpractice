"""The main session keeps its work for agents (card 0214, decision 0189).

Two refusals in `pre-tool`, both for the main session alone (no `agent_id`, no `agent_type`),
both counted from the founder's last message, which `prompt-capture` opens a window at:

- an image budget: the 5th image the main session reads is refused, and every one after it;
- a refuse-once at the 10th distinct code file it writes itself: refused once, the same call
  sent again goes through, and so do the next nine.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time

from helpers import BIN, REPO_ROOT, harness_matches

from claude_bestpractice import ownwork, store

from test_gates import GateCase

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class _Main(GateCase):
    def setUp(self) -> None:
        super().setUp()
        self.start()

    def decision(self, proc) -> str:
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return ""

    def call(self, tool: str, tool_input: dict, **extra):
        return self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": tool, "tool_input": tool_input, **extra})

    def founder_says(self, prompt: str) -> None:
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": prompt})


class TestTheImageBudget(_Main):
    def setUp(self) -> None:
        super().setUp()
        self.shots = []
        for n in range(8):
            path = self.tmp / f"shot-{n}.png"
            path.write_bytes(PNG)
            self.shots.append(path)

    def read(self, path, **extra):
        return self.call("Read", {"file_path": str(path)}, **extra)

    def test_the_fifth_image_is_refused_and_every_one_after_it(self):
        self.founder_says("сделай лендинг и проверь скриншотами")
        for path in self.shots[:4]:
            proc = self.read(path)
            self.assertNotEqual("deny", self.decision(proc), proc.stdout + proc.stderr)
        for path in self.shots[4:6]:
            proc = self.read(path)
            self.assertEqual("deny", self.decision(proc), proc.stdout + proc.stderr)
            reason = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
            self.assertIn("the main session has viewed 4 images since the founder's last "
                          "message; this one stays out of your context", reason)
            self.assertIn("the budget resets at the founder's next message", reason)

    def test_a_subagent_reads_every_image_it_wants(self):
        for extra in ({"agent_id": "a1", "agent_type": "general-purpose"},
                      {"agent_type": "bestpractice:implementer"}):
            with self.subTest(extra=extra):
                for path in self.shots:
                    proc = self.read(path, **extra)
                    self.assertNotEqual("deny", self.decision(proc), proc.stdout + proc.stderr)
        # And none of them is the main session's: its four are all still there.
        for path in self.shots[:4]:
            self.assertNotEqual("deny", self.decision(self.read(path)))

    def test_a_read_that_is_no_image_is_never_refused(self):
        for path in self.shots[:4]:
            self.read(path)
        self.assertEqual("deny", self.decision(self.read(self.shots[4])))
        notes = self.write("notes.md", "plain text\n")
        for path in (notes, self.repo / "README.md", self.tmp / "missing.txt", self.tmp):
            with self.subTest(path=path):
                proc = self.read(path)
                self.assertEqual(0, proc.returncode, proc.stderr)
                self.assertNotEqual("deny", self.decision(proc), proc.stdout + proc.stderr)
                self.assertEqual({"continue": True, "suppressOutput": True}, json.loads(proc.stdout))

    def test_an_image_is_known_by_its_bytes_and_its_suffix_in_any_case(self):
        renamed = self.tmp / "frame.dat"
        renamed.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 16)
        webp = self.tmp / "frame.bin"
        webp.write_bytes(b"RIFF\x00\x00\x00\x00WEBPVP8 ")
        upper = self.tmp / "FRAME.PNG"
        upper.write_bytes(b"not really a png")
        for path in (renamed, webp, upper, self.shots[0]):
            self.assertNotEqual("deny", self.decision(self.read(path)))
        self.assertEqual("deny", self.decision(self.read(self.shots[1])))

    def test_the_founders_next_message_resets_it(self):
        for path in self.shots[:4]:
            self.read(path)
        self.assertEqual("deny", self.decision(self.read(self.shots[4])))
        self.founder_says("поправь отступы в hero")
        for path in self.shots[4:8]:
            self.assertNotEqual("deny", self.decision(self.read(path)))
        self.assertEqual("deny", self.decision(self.read(self.shots[0])))

    def test_a_message_the_harness_delivers_does_not_reset_it(self):
        for path in self.shots[:4]:
            self.read(path)
        self.founder_says("<task-notification>\n<task-id>a1</task-id>\n<status>completed"
                          "</status>\n</task-notification>")
        self.assertEqual("deny", self.decision(self.read(self.shots[4])))

    def test_the_founder_switches_it_off_with_zero(self):
        self.configure(look_budget=0)
        for path in self.shots:
            self.assertNotEqual("deny", self.decision(self.read(path)))

    def test_a_state_it_cannot_read_lets_the_image_through(self):
        state = store.tier_b(self.ctx(), ownwork.FILE)
        state.parent.mkdir(parents=True, exist_ok=True)
        state.mkdir()
        for path in self.shots:
            proc = self.read(path)
            self.assertEqual(0, proc.returncode, proc.stderr)
            self.assertNotEqual("deny", self.decision(proc), proc.stdout + proc.stderr)

    def test_a_read_that_is_no_image_is_answered_before_the_library_loads(self):
        """The fast path: a plain Read costs the handover and a parse, not the gate's 0.1 s.
        Proven by a copy whose gate library cannot be imported: the answer comes all the same."""
        copy = self.tmp / "copy"
        shutil.copytree(BIN.parent / "lib", copy / "lib", ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "lib" / "claude_bestpractice" / "hookio.py").write_text("raise ImportError('gone')\n")
        broken = copy / "bin"
        broken.mkdir()
        (broken / "pre-tool").write_text((BIN / "pre-tool").read_text(encoding="utf-8"),
                                         encoding="utf-8")
        payload = {"session_id": "s1", "hook_event_name": "PreToolUse", "cwd": str(self.repo),
                   "tool_name": "Read", "tool_input": {"file_path": str(self.repo / "README.md")}}
        proc = subprocess.run([sys.executable, str(broken / "pre-tool")], input=json.dumps(payload),
                              capture_output=True, text=True, cwd=str(self.repo), timeout=60)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual({"continue": True, "suppressOutput": True}, json.loads(proc.stdout))
        # While a write through the same copy needs the library, and fails closed without it.
        payload.update(tool_name="Write", tool_input={"file_path": str(self.repo / "a.py"),
                                                      "content": "x = 1\n"})
        proc = subprocess.run([sys.executable, str(broken / "pre-tool")], input=json.dumps(payload),
                              capture_output=True, text=True, cwd=str(self.repo), timeout=60)
        self.assertNotEqual(0, proc.returncode)


class TestTheTenthCodeFile(_Main):
    def write_code(self, name: str, **extra):
        return self.call("Write", {"file_path": str(self.repo / name), "content": "x = 1\n"},
                         **extra)

    def written(self, names, **extra) -> list[str]:
        """The decision for each write, in order."""
        return [self.decision(self.write_code(name, **extra)) for name in names]

    def code(self, start: int, stop: int) -> list[str]:
        return [f"src/m{n}.py" for n in range(start, stop)]

    def test_the_tenth_is_refused_once_then_it_and_the_next_nine_pass(self):
        self.founder_says("сделай библиотеку в src/")
        self.assertNotIn("deny", self.written(self.code(1, 10)))
        proc = self.write_code("src/m10.py")
        self.assertEqual("deny", self.decision(proc), proc.stdout + proc.stderr)
        reason = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("10th code file this session wrote itself since the founder's last "
                      "message", reason)
        self.assertIn("bestpractice:implementer", reason)
        self.assertIn("sent again, this write goes through, and so do the next nine", reason)
        self.assertNotEqual("deny", self.decision(self.write_code("src/m10.py")))
        self.assertNotIn("deny", self.written(self.code(11, 20)))
        self.assertEqual("deny", self.decision(self.write_code("src/m20.py")))
        self.assertNotEqual("deny", self.decision(self.write_code("src/m20.py")))

    def test_one_file_written_again_and_again_counts_once(self):
        self.assertNotIn("deny", self.written(self.code(1, 9) + ["src/m1.py"] * 6))
        # Nine written: one of them written again is not a tenth.
        self.assertNotIn("deny", self.written(["src/m9.py", "src/m1.py", "src/m9.py"]))
        self.assertEqual("deny", self.decision(self.write_code("src/m10.py")))

    def test_an_edit_and_a_shell_write_count_too(self):
        self.written(self.code(1, 9))
        self.assertNotEqual("deny", self.decision(self.call(
            "Edit", {"file_path": str(self.repo / "src/m9.py"), "old_string": "x", "new_string": "y"})))
        proc = self.call("Bash", {"command": "cat > src/m10.py <<'EOF'\nx = 1\nEOF"})
        self.assertEqual("deny", self.decision(proc), proc.stdout + proc.stderr)

    def test_what_is_no_code_of_the_repository_is_not_counted(self):
        (self.repo / ".gitignore").write_text("build/\n")
        outside = self.tmp / "scratch"
        names = ["CHANGELOG.md", "README.md", "package.json", "notes.txt", ".claude/tool.py",
                 "docs/conf.py", "build/out.js", "CHANGELOG.py"] + [f"docs/page{n}.html" for n in range(4)]
        self.assertNotIn("deny", self.written(names))
        for n in range(4):
            proc = self.call("Write", {"file_path": str(outside / f"probe{n}.py"), "content": "x\n"})
            self.assertNotEqual("deny", self.decision(proc), proc.stdout + proc.stderr)
        self.assertNotIn("deny", self.written(self.code(1, 10)))
        self.assertEqual("deny", self.decision(self.write_code("src/m10.py")))

    def test_a_subagents_writes_are_never_counted(self):
        for extra in ({"agent_id": "a1", "agent_type": "bestpractice:implementer"},
                      {"agent_type": "bestpractice:implementer"}):
            with self.subTest(extra=extra):
                self.assertNotIn("deny", self.written(self.code(1, 25), **extra))
        self.assertNotIn("deny", self.written(self.code(100, 109)))

    def test_the_founders_next_message_resets_the_count(self):
        self.written(self.code(1, 10))
        self.founder_says("теперь поправь src/m1.py")
        self.assertNotIn("deny", self.written(self.code(10, 19)))
        self.assertEqual("deny", self.decision(self.write_code("src/m19.py")))

    def test_the_founder_saying_sam_or_without_agents_exempts_the_message(self):
        for words in ("сделай сам, без субагентов", "Делай без агентов всё"):
            with self.subTest(words=words):
                self.founder_says(words)
                self.assertNotIn("deny", self.written(self.code(1, 25)))
        self.founder_says("дальше как обычно")
        self.assertNotIn("deny", self.written(self.code(1, 10)))
        self.assertEqual("deny", self.decision(self.write_code("src/m10.py")))

    def test_a_word_that_only_contains_sam_exempts_nothing(self):
        self.founder_says("самый быстрый вариант, сама структура не важна")
        self.written(self.code(1, 10))
        self.assertEqual("deny", self.decision(self.write_code("src/m10.py")))

    def test_a_tree_in_the_middle_of_a_merge_is_integration(self):
        for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
            with self.subTest(marker=marker):
                path = self.repo / ".git" / marker
                if marker.startswith("rebase"):
                    path.mkdir()
                else:
                    path.write_text("0" * 40 + "\n")
                try:
                    self.assertNotIn("deny", self.written(self.code(1, 25)))
                finally:
                    if path.is_dir():
                        path.rmdir()
                    else:
                        path.unlink()
        self.assertNotIn("deny", self.written(self.code(100, 109)))
        self.assertEqual("deny", self.decision(self.write_code("src/m109.py")))

    def test_a_file_holding_conflict_markers_is_a_resolution(self):
        for n in range(1, 25):
            self.write(f"src/c{n}.py", "<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> other\n")
        self.assertNotIn("deny", self.written([f"src/c{n}.py" for n in range(1, 25)]))
        self.assertNotIn("deny", self.written(self.code(1, 10)))
        self.assertEqual("deny", self.decision(self.write_code("src/m10.py")))

    def test_the_founder_switches_it_off_with_zero(self):
        self.configure(own_code_files=0)
        self.assertNotIn("deny", self.written(self.code(1, 25)))

    def test_a_failure_inside_it_lets_the_write_through(self):
        state = store.tier_b(self.ctx(), ownwork.FILE)
        state.parent.mkdir(parents=True, exist_ok=True)
        state.mkdir()
        decisions = [self.write_code(name) for name in self.code(1, 12)]
        for proc in decisions:
            self.assertEqual(0, proc.returncode, proc.stderr)
            self.assertNotEqual("deny", self.decision(proc), proc.stdout + proc.stderr)


class TestTheHookHearsRead(_Main):
    def test_the_pre_tool_entry_matches_read(self):
        hooks = json.loads((REPO_ROOT / "plugin" / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        matcher = hooks["hooks"]["PreToolUse"][0]["matcher"]
        self.assertTrue(harness_matches(matcher, "Read"))
        self.assertFalse(harness_matches(matcher, "ReadMcpResourceTool"))


class TestTheWindow(_Main):
    def test_a_window_older_than_a_week_is_dropped(self):
        ctx = self.ctx()
        with ownwork.window(ctx, "old") as kept:
            kept["since"] = time.time() - 8 * 86400
        with ownwork.window(ctx, "new"):
            pass
        held = store.read_json(store.tier_b(ctx, ownwork.FILE), {})
        self.assertEqual({"new"}, set(held))

    def test_sam_is_read_as_a_word(self):
        for text, solo in (("сам", True), ("Сделай САМ.", True), ("без  агентов", True),
                           ("самый", False), ("сама", False), ("агентов без", False)):
            with self.subTest(text=text):
                self.assertEqual(solo, ownwork.solo(text))
