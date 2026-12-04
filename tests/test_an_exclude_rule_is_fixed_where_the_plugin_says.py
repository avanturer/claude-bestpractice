"""Card 0131: the exclude fix the plugin names runs through its own gates, and a clone that keeps
`.claude/` out of git on purpose is not asked to open it.

fuddy, 04.12.2026: the founder's to-do said "Fix the rule in .git/info/exclude" and named no
command. The session wrote its own, `cp .git/info/exclude .git/info/exclude.bak && sed -i … .git/info/exclude`,
and pre-tool refused it from the main checkout ("redo this write there") and from the tree it had
just handed over ("belongs to the main checkout"): the new `.bak` inside the git directory was judged a
file of the main checkout's working tree (`gitpolicy.ignored_by_git` answers False for a path that does
not exist yet), though no tree can ever track it and every tree shares it.

Polyplastic_HR_AI: the same to-do where `/.claude/` is hidden together with `/AGENTS.md` and `/CLAUDE.md`
and origin is somebody else's account. Followed, it puts the founder's Claude Code files and the
plugin's records in front of a shared repository's `git add -A`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from helpers import BIN, RepoCase, git

from claude_bestpractice import board, store, worktree
from claude_bestpractice.gitctx import resolve

# The three lines fuddy's `.git/info/exclude` carried (its exclude.bak, lines 58-60).
FUDDY_RULES = (
    ".claude/claude-bestpractice/*\n"
    "!.claude/claude-bestpractice/plan/\n"
    "!.claude/claude-bestpractice/attempts/\n"
)
# The rule git names for the probe, which is the one line the fix removes.
FUDDY_RULE = ".claude/claude-bestpractice/*"

# Polyplastic_HR_AI's own lines, in its order.
WHOLE_LAYER_RULES = "/AGENTS.md\n/CLAUDE.md\n/.claude/\n/.codex/\n"

# The session's own line, as the founder's report quotes it.
SESSIONS_LINE = (
    r"cp .git/info/exclude .git/info/exclude.bak && sed -i "
    r"-e '/^\.claude\/claude-bestpractice\/\*$/d' "
    r"-e '/^!\.claude\/claude-bestpractice\/\(plan\|attempts\)\/$/d' .git/info/exclude"
)


class ExcludeCase(RepoCase):
    """A main checkout under the worktree rule, with a rule over Tier A in `.git/info/exclude`
    and one record git cannot see."""

    relax_git_policy = False
    rules = FUDDY_RULES

    def setUp(self) -> None:
        super().setUp()
        self.before_the_rules()
        worktree.hide(self.ctx())
        self.exclude = self.ctx().common_dir / "info" / "exclude"
        with self.exclude.open("a", encoding="utf-8") as handle:
            handle.write(self.rules)
        checkpoint = store.checkpoint_dir(self.ctx()) / "20261204-154700-b7fb7c74.md"
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        checkpoint.write_text("what the session was doing\n", encoding="utf-8")

    def before_the_rules(self) -> None:
        """What the repository holds before its rules were written."""

    def pre_tool(self, tool: str, tool_input: dict, cwd=None):
        return self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": tool, "tool_input": tool_input}, cwd=cwd)

    def provisioned_tree(self):
        """The tree pre-tool hands this session when it refuses a write in the main checkout."""
        refused = self.pre_tool("Write", {"file_path": str(self.repo / "README.md"),
                                          "content": "changed\n"})
        self.assertEqual("deny", self.hook_decision(refused), "precondition: main checkout refused")
        home = self.repo / ".claude" / "worktrees"
        made = [path for path in home.iterdir() if path.is_dir()] if home.is_dir() else []
        self.assertEqual(1, len(made), "precondition: the refusal made one tree")
        return made[0]

    def run_line(self, line: str, cwd):
        """Run a named command as a session's shell would, with this plugin's bin on PATH."""
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("no bash to run the named command with")
        env = dict(os.environ, PATH=os.pathsep.join([str(BIN), os.environ.get("PATH", "")]))
        return subprocess.run([bash, "-c", line], cwd=str(cwd), capture_output=True, text=True,
                              timeout=120, env=env)


class TestTheNamedCommandRunsWhereTheSessionIs(ExcludeCase):
    """Criteria 1 and 2: the to-do names the command, and it runs through the gates."""

    def test_the_to_do_names_one_command_that_removes_only_the_rule(self):
        ctx = self.ctx()
        line = board.unhide_command(ctx)
        self.assertTrue(line, "the to-do names no command")
        self.assertIn(line, board.founders_todo(ctx).get("hidden", ""))
        before = self.exclude.read_text(encoding="utf-8").splitlines()
        ran = self.run_line(line, self.repo)
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        after = self.exclude.read_text(encoding="utf-8").splitlines()
        self.assertEqual([kept for kept in before if kept != FUDDY_RULE], after)
        self.assertEqual("", store.hidden_from_git(ctx))
        self.assertNotIn("hidden", board.founders_todo(ctx))

    def test_the_gate_lets_it_through_from_the_main_checkout(self):
        line = board.unhide_command(self.ctx())
        self.assertTrue(line, "the to-do names no command")
        proc = self.pre_tool("Bash", {"command": line})
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))

    def test_from_the_tree_the_gate_handed_over_it_passes_and_works(self):
        tree = self.provisioned_tree()
        line = board.unhide_command(resolve(tree))
        self.assertTrue(line, "the to-do names no command in the tree")
        proc = self.pre_tool("Bash", {"command": line}, cwd=tree)
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        ran = self.run_line(line, tree)
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual("", store.hidden_from_git(self.ctx()))


class TestAFileInTheGitDirectoryIsNoTreesFile(ExcludeCase):
    """Criterion 3: a new file inside the git directory is refused by neither tree rule."""

    def test_the_sessions_own_line_passes_from_the_main_checkout(self):
        proc = self.pre_tool("Bash", {"command": SESSIONS_LINE})
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))

    def test_the_same_line_with_the_whole_path_passes_from_the_tree(self):
        tree = self.provisioned_tree()
        line = SESSIONS_LINE.replace(".git/info/exclude", str(self.exclude))
        proc = self.pre_tool("Bash", {"command": line}, cwd=tree)
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))

    def test_a_new_file_written_there_with_the_write_tool(self):
        backup = str(self.exclude) + ".bak"
        here = self.pre_tool("Write", {"file_path": backup, "content": "kept\n"})
        self.assertNotEqual("deny", self.hook_decision(here), self.hook_reason(here))
        tree = self.provisioned_tree()
        there = self.pre_tool("Write", {"file_path": backup, "content": "kept\n"}, cwd=tree)
        self.assertNotEqual("deny", self.hook_decision(there), self.hook_reason(there))


class TestAClaudeFolderKeptOutOfGitOnPurpose(ExcludeCase):
    """Criterion 4, Polyplastic_HR_AI's shape: `/.claude/` hidden with the instruction layer,
    which was committed before the rule, and an origin that is somebody else's."""

    rules = WHOLE_LAYER_RULES

    def before_the_rules(self) -> None:
        self.write("AGENTS.md", "# agents\n")
        self.write("CLAUDE.md", "@AGENTS.md\n")
        self.commit("the instruction layer")
        git(["remote", "add", "origin", "https://github.com/someone-else/hack.git"], self.repo)

    def test_nobody_is_asked_to_open_it(self):
        ctx = self.ctx()
        self.assertNotIn("hidden", board.founders_todo(ctx),
                         "the founder is asked to open a folder kept out of git on purpose")
        self.assertEqual("", board.unhide_command(ctx))

    def test_a_session_start_says_nothing_of_it_and_leaves_the_rule(self):
        before = self.exclude.read_text(encoding="utf-8")
        proc = self.run_hook("session-start", {"session_id": "b1", "hook_event_name": "SessionStart"})
        self.assertNotIn("GIT CANNOT SEE", proc.stdout)
        self.assertEqual(before, self.exclude.read_text(encoding="utf-8"))

    def test_a_parked_card_is_not_told_to_go_to_the_founder(self):
        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-plan"), "park", "Finish the importer",
             "--paths", "a.py",
             "--note", "The CSV reader lands rows but the date column stays a string; "
                       "tried strptime in the reader and it belongs in the mapper instead."],
            cwd=str(self.repo), capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotIn("git cannot see", proc.stderr.lower())
