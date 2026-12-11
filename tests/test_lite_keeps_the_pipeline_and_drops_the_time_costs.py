"""Card 0221: lite keeps the orchestration of full and takes away only what costs time.

The founder, 06.12.2026: «главное правило в лайт режиме просто повысить QoL и качество в целом с
помощью аркестрации и самыз базовых идей который в плагине, нагараживать туда все не нужно»; «реши
без опыта блен просто должна быть такая же оркестрация как в full без траты времени на лишнее, ведь в
фул как то все само вызывается и главная сессия сама оркестрирует». Lite keeps no cards (card 0236:
none is made, and those left from full are not on its board or in its restore), the planner, the implementer, the subagent brief (card 0223 holds what changes in it) and the planner-first line on a risky path, and every
agent tree as full furnishes it. It takes away the Stop gate's judging (no run of the checks, nothing
demanded), the merge gate and `protect_trunk`, the main session's own worktree and the held-file
wording (its leases are card 0222's), conflict markers, what was tried, the safety net, the pre-push
hook, the auto-mode facts, the approvals the gate gives, the digest and the `claude-bp init` request.

A profile is Tier B `profile.json` holding `{"profile": "lite"}` (card 0220); no file is full.
Full is today's, and the rest of the suite holds it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from helpers import BIN, REPO_ROOT, git, session_record_for, sid
from test_gates import GateCase

from claude_bestpractice import attempts, ci, plan, policy, safetynet, sessions, store

PROFILE = "profile.json"
CONFIG = ".claude/claude-bestpractice/config.json"
PRODUCT = """# Product

## What this is
A shop for spare parts.

## Non-goals
- **Not a marketplace.** NONGOAL-MARK one seller only.
"""
ASK = "Сделай экран входа по коду из письма FOUNDER-MARK"
WORKTREE_LINE = "worktree: work happens in your own worktree"
HELD_FILES = ("a file one holds", "refused")
# A token GitHub's scanners know the shape of, put together here so this file carries none.
TOKEN = "ghp_" + "Zx8Lq2Wv9Rt4Yp1NZx8Lq2Wv9Rt4Yp1NAbCd"
CONFLICTED = "<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> feat\n"


def context_of(proc: subprocess.CompletedProcess) -> str:
    """What a hook handed the model, whichever event it answered."""
    try:
        said = json.loads(proc.stdout or "{}")
    except ValueError:
        return ""
    return str((said.get("hookSpecificOutput") or {}).get("additionalContext") or "")


class LiteCase(GateCase):

    def lite(self) -> None:
        store.write_json(store.tier_b(self.ctx(), PROFILE), {"profile": "lite"})

    def full(self) -> None:
        store.tier_b(self.ctx(), PROFILE).unlink(missing_ok=True)

    def started(self, session: str = "S", env: dict | None = None) -> str:
        proc = self.run_hook("session-start", {"session_id": session, "hook_event_name": "SessionStart",
                                               "source": "startup"}, env=env)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return context_of(proc)

    def asked(self, line: str, session: str = "S") -> None:
        proc = self.gate("prompt-capture", {"session_id": session, "hook_event_name": "UserPromptSubmit",
                                            "prompt": line})
        self.assertEqual(0, proc.returncode, proc.stderr)

    def call(self, tool: str, tool_input: dict, session: str = "S") -> subprocess.CompletedProcess:
        return self.gate("pre-tool", {"session_id": session, "hook_event_name": "PreToolUse",
                                      "tool_name": tool, "tool_input": tool_input})

    def an_agents_tree(self, name: str, chat: str = "S") -> Path:
        """What Claude Code asks of the hook when it spawns an implementer in a tree of its own."""
        made = self.gate("worktree-create", {"session_id": chat, "hook_event_name": "WorktreeCreate",
                                             "name": name})
        tree = Path(made.stdout.strip())
        self.assertTrue(tree.is_dir(), made.stdout + made.stderr)
        return tree


def normal(text: str) -> str:
    """`text` with what the clock and the disk decide put as a placeholder."""
    text = re.sub(r"\b\d+[smhd] ago", "<age> ago", text)
    return re.sub(r"state \d+KB", "state <n>KB", text)


class AStartWithCards(LiteCase):
    """Session S holds a card, two are queued and one paused; sessions O and P are live with a
    file each; a dead end is on record; the founder asked for something."""

    def setUp(self) -> None:
        super().setUp()
        self.write(".claude/rules/product.md", PRODUCT)
        self.write("src/app.py", "x = 1\n")
        self.commit("the app and its product rules")
        self.started()
        ctx = self.ctx()
        me = sid(self.repo, "S")
        held = plan.add(ctx, "Held card HELD-MARK", paths=["src/app.py"], done_when="DONEWHEN-MARK")
        plan.claim(ctx, held.id, me, ctx.branch)
        plan.add(ctx, "Next card NEXT-MARK")
        paused = plan.add(ctx, "Paused card PAUSED-MARK")
        plan.pause(ctx, paused.id, "waiting on WAIT-MARK")
        for name, touched in (("O", "src/other.py"), ("P", "src/third.py")):
            other = session_record_for(ctx, sid(self.repo, name))
            other.task_statement = f"the ask of {name}"
            other.last_touched = [touched]
            other.heartbeat_at = time.time() - (20 if name == "O" else 10)
            sessions.register(ctx, other)
        attempts.record(ctx, "TRIED-MARK caching the rates", "it served yesterday's prices", ["src/app.py"])
        self.asked(ASK)


class TestTheStartUnderLite(AStartWithCards):

    def test_it_keeps_the_sessions_and_drops_the_cards_what_was_tried_and_the_held_files(self):
        whole = normal(self.started())
        self.lite()
        said = normal(self.started())

        full_header = next(line for line in whole.splitlines() if line.startswith("OTHER LIVE SESSIONS (2)"))
        self.assertIn("a file one holds is refused", full_header, "precondition: full says it")
        header = next((line for line in said.splitlines() if line.startswith("OTHER LIVE SESSIONS (2)")), "")
        self.assertTrue(header, said)
        self.assertEqual([], [words for words in HELD_FILES if words in header], header)
        for kept in ("the ask of O", "the ask of P"):
            self.assertIn(kept, said)
        # Lite keeps no cards (card 0236), and the ones left from full are not said (decision 0197).
        for card in ("this session holds 0001 Held card HELD-MARK", "IN FLIGHT:", "PAUSED:", "NEXT:"):
            self.assertIn(card, whole, "precondition: full says it")
            self.assertNotIn(card, said)
        self.assertNotIn("ALREADY TRIED", said)
        self.assertNotIn("TRIED-MARK", said)
        self.assertEqual([], [line for line in said.splitlines()
                              if line not in whole.splitlines() and line != header],
                         "lite said a line full does not")


class TestTheMainSessionUnderLite(LiteCase):
    """Today's defaults, the worktree rule and `protect_trunk` on: under full a write in the main
    checkout is refused and a tree made for the session."""

    relax_git_policy = False

    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.commit("the app")

    def made_for_sessions(self) -> list[str]:
        home = self.repo / ".claude" / "worktrees"
        return sorted(path.name for path in home.iterdir()) if home.is_dir() else []

    def test_a_running_session_follows_the_switch_at_its_next_call(self):
        self.lite()
        under_lite = self.before_it_writes("src/app.py", "S")
        self.assertNotEqual("deny", self.hook_decision(under_lite), under_lite.stdout)

        self.full()
        under_full = self.before_it_writes("src/app.py", "S")
        self.assertEqual("deny", self.hook_decision(under_full), under_full.stdout)

    def test_it_writes_in_the_main_checkout_on_no_card_and_hears_of_the_planner_on_a_risky_path(self):
        self.lite()
        said = self.started()
        self.asked("Add a login screen")

        proc = self.before_it_writes("src/auth/login.py", "S")

        self.assertNotIn(WORKTREE_LINE, said)
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        told = context_of(proc)
        # The founder, 07.12: «Зачем карточки вообще в lite? Почини» — a write claims no card (card 0230).
        self.assertNotIn("is on card", told, "the write was put on a card")
        self.assertEqual([], plan.load_all(self.ctx()), "a card was made for the write")
        self.assertIn("bestpractice:planner", told, "the planner-first line was not said")
        self.assertEqual([], self.made_for_sessions())

    def test_a_push_to_the_trunk_and_a_merge_are_not_judged(self):
        push, merge = {"command": "git push origin HEAD:main"}, {"command": "gh pr merge 7 --squash"}
        for shell in (push, merge):
            proc = self.call("Bash", shell)
            self.assertEqual("deny", self.hook_decision(proc), f"precondition, under full: {shell}")
        self.lite()

        for shell in (push, merge):
            proc = self.call("Bash", shell)
            self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)

    def test_a_config_that_pins_fulls_keys_does_not_hold_lite_back(self):
        """fuddy's config.json, as an older `claude-bp set` wrote it, pins every default: the
        worktree rule, `protect_trunk`, leases and the unfinished-work refusal among them."""
        self.configure(require_worktree=True, protect_trunk=True, leases_enabled=True, block_unfinished_work=True)
        self.commit("every default pinned")
        self.lite()

        write = self.before_it_writes("src/app.py", "S")
        push = self.call("Bash", {"command": "git push origin HEAD:main"})

        self.assertNotEqual("deny", self.hook_decision(write), write.stdout)
        self.assertNotEqual("deny", self.hook_decision(push), push.stdout)

    def test_an_implementers_tree_is_furnished_as_under_full(self):
        self.write(".gitignore", ".env\n")
        self.commit("the env stays out of git")
        self.write(".env", "API_KEY=abc\n")
        under_full = self.an_agents_tree("agent-full") / ".env"
        self.assertTrue(under_full.is_file(), "precondition: full seeds the agent's .env")
        self.lite()

        write = self.before_it_writes("src/app.py", "S")
        under_lite = self.an_agents_tree("agent-lite") / ".env"

        self.assertNotEqual("deny", self.hook_decision(write), write.stdout)
        self.assertTrue(under_lite.is_file(), "under lite the agent's tree has no .env")
        self.assertEqual(under_full.read_text(encoding="utf-8"), under_lite.read_text(encoding="utf-8"))


class TestTheStopUnderLite(LiteCase):

    def test_the_turn_ends_with_no_run_and_no_demand_and_the_agents_tree_goes(self):
        self.write("src/app.py", "x = 1\n")
        self.a_red_suite()
        self.commit("the app and its failing checks")
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)
        self.lite()
        self.started()
        tree = self.an_agents_tree("agent-a1b2")
        self.asked("Change x")
        self.before_it_writes("src/app.py", "S")
        self.write("src/app.py", "x = 2  # TODO: the rest\n")

        proc = self.stop("S")

        self.assertEqual(0, self.ran(), "the checks ran")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertNotIn('"block"', proc.stdout)
        self.assertFalse(tree.exists(), "the agent's tree stayed after the turn")


class TestACallUnderLite(LiteCase):

    def test_conflict_markers_go_and_a_credential_and_the_plugins_state_are_still_refused(self):
        self.lite()
        target = str(self.repo / "src" / "app.py")

        marked = self.call("Write", {"file_path": target, "content": CONFLICTED})
        secret = self.call("Write", {"file_path": target, "content": f'TOKEN = "{TOKEN}"\n'})
        state = self.call("Write", {"file_path": str(self.repo / CONFIG), "content": "{}\n"})

        self.assertNotEqual("deny", self.hook_decision(marked), marked.stdout)
        self.assertEqual("deny", self.hook_decision(secret), secret.stdout)
        self.assertIn("credential", self.hook_reason(secret))
        self.assertEqual("deny", self.hook_decision(state), state.stdout)

    def test_the_projects_checks_are_left_to_the_founders_own_permissions(self):
        self.configure(test_command=["make", "test"])
        self.commit("the checks")
        under_full = self.call("Bash", {"command": "make test"})
        self.assertEqual("allow", self.hook_decision(under_full), "precondition: full approves them")
        self.lite()

        under_lite = self.call("Bash", {"command": "make test"})

        self.assertIsNone(self.hook_decision(under_lite), under_lite.stdout)


VERBOSE_RUN = "".join(f"tests/test_{n}.py::test_case PASSED\n" for n in range(4000)) + "4000 passed in 9.1s\n"


class TestTheHooksModuleUnderLite(LiteCase):

    def door(self, asked: str, **request) -> dict:
        """What `claude-bp-mod` answers the hooks module, read as the module reads it."""
        answered = subprocess.run([sys.executable, str(BIN / "claude-bp-mod"), asked], capture_output=True,
                                  text=True, input=json.dumps(dict(request, cwd=str(self.repo))), timeout=60,
                                  cwd=str(self.repo))
        self.assertEqual(0, answered.returncode, answered.stderr)
        return json.loads(answered.stdout or "{}")

    def test_no_digest_and_a_general_purpose_agent_runs_on_sonnet_as_under_full(self):
        full = self.door("settings")
        self.assertEqual(["Explore", "general-purpose"], full.get("on_sonnet"))
        self.lite()

        said = self.door("settings")

        self.assertFalse(said["compress_output"])
        # The founder, 12.12.2026: general-purpose runs on Sonnet in both profiles; model choice is cost.
        self.assertEqual(full.get("on_sonnet"), said.get("on_sonnet"))
        self.assertEqual(full["subagent_min_model"], said["subagent_min_model"])
        self.assertEqual({}, self.door("digest", command="pytest -v", stdout=VERBOSE_RUN, session="s1"))

    def test_the_module_takes_the_sonnet_list_from_the_library(self):
        module = (REPO_ROOT / "plugin" / "hooks" / "bestpractice.ts").read_text(encoding="utf-8")
        self.assertTrue("on_sonnet" in module, "the hooks module still keeps its own list")


FASTAPI = '[project]\nname = "api"\ndependencies = ["fastapi>=0.110", "uvicorn"]\n'


class TestTheStartSetsUpLessUnderLite(LiteCase):

    def test_no_pre_push_hook_is_set_up_and_full_still_sets_one(self):
        self.configure(test_command=["make", "test"])
        self.commit("the checks")
        self.lite()
        self.started()
        setup = self.gate("setup", {"session_id": "S", "hook_event_name": "Setup"})
        self.assertEqual(0, setup.returncode, setup.stderr)
        self.assertFalse(ci.installed(self.ctx()), "a pre-push hook was set up under lite")

        self.full()
        self.started("T")
        self.assertTrue(ci.installed(self.ctx()), "precondition: a full start sets one up")

    def test_no_safety_net_card_is_filed(self):
        self.write("pyproject.toml", FASTAPI)
        self.write("Makefile", "ci:\n\tpytest\n")
        self.commit("an api with a bare ci")
        ctx = self.ctx()
        self.assertTrue([row for row in safetynet.survey(ctx) if row.applies and not row.present],
                        "precondition: the net has pieces to file here")
        env = dict(os.environ)
        env.pop(safetynet.OFF_ENV, None)
        self.lite()

        self.started(env=env)

        self.assertEqual([], [task.title for task in plan.load_all(ctx) if task.source == safetynet.SOURCE])

    def test_the_auto_mode_facts_go_at_a_lite_start_and_come_back_at_a_full_one(self):
        mark = policy.marker(self.ctx())
        elsewhere = self.tmp / "another-repo"
        elsewhere.mkdir()
        theirs = f"[claude-bestpractice {elsewhere.as_posix()}] another repository's fact"
        own = "The founder's own line about this machine."
        # A home of this test's own: the settings file is per user, and a parallel run's other tests
        # write their repositories' facts into a shared one.
        home = self.tmp / "home"
        home.mkdir()
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))

        def written() -> list[str]:
            settings = json.loads(policy.settings_path(home).read_text(encoding="utf-8"))
            return settings.get("autoMode", {}).get("environment", [])

        self.started(env=env)
        self.assertEqual(4, len([entry for entry in written() if entry.startswith(mark)]),
                         "precondition: a full start writes them")
        settings = json.loads(policy.settings_path(home).read_text(encoding="utf-8"))
        settings["autoMode"]["environment"] += [theirs, own]
        policy.settings_path(home).write_text(json.dumps(settings), encoding="utf-8")
        self.lite()

        self.started("T", env=env)

        self.assertEqual([theirs, own], [entry for entry in written() if not entry.startswith(mark)])
        self.assertEqual([], [entry for entry in written() if entry.startswith(mark)])
        self.full()
        self.started("U", env=env)
        self.assertEqual(4, len([entry for entry in written() if entry.startswith(mark)]))

    def test_no_claude_bp_init_is_asked_for_and_what_git_cannot_see_still_is(self):
        exclude = self.ctx().common_dir / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write(".claude/claude-bestpractice/*\n")
        self.lite()

        said = self.started()

        self.assertNotIn("claude-bp init", said)
        self.assertIn("GIT CANNOT SEE", said)
        self.full()
        self.assertIn("run `claude-bp init`, then ASK THE FOUNDER", self.started("T"),
                      "the request lite left unsaid is not said once full is back")
