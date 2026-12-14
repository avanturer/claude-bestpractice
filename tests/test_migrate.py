"""Parking a task for another session, and taking over the workaround that preceded it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import contextlib
import time
import unittest

from helpers import BIN, RepoCase, a_session_created, git, gone_as_it_is_walked

from vibecode_bestway import formerly, migrate, plan, store

# When the pull requests these tests file were opened: within the thirty days an obligation
# lasts, or the log keeps none of them.
OPENED = time.time() - 3600


class TestAHandoffIsRefusedUntilItIsOne(RepoCase):
    """A parked task is read by a session that was not in the room.

    It has the title and nothing else — not the reasoning, not the files, not what was
    already ruled out — so a thin one costs its reader the whole rediscovery the parking
    session was trying to save. Refusing is the same trade the evidence gate makes: a
    moment now against an hour later.
    """

    def test_no_files_is_not_a_handoff(self):
        self.assertIn("no files named", " ".join(plan.handoff_problems([], "x" * 200)))

    def test_a_thin_note_is_not_a_handoff(self):
        problems = " ".join(plan.handoff_problems(["a.py"], "потом доделать"))
        self.assertIn("under", problems)

    def test_files_plus_substance_is(self):
        self.assertEqual([], plan.handoff_problems(["a.py"], "x" * 120))

    def test_the_cli_refuses_and_says_how(self):
        proc = self.plan("park", "Пересобрать словарь", "--note", "потом")
        self.assertEqual(1, proc.returncode)
        self.assertIn("no files named", proc.stderr)
        self.assertIn("--paths", proc.stderr)

    def plan(self, *args) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "vbw-plan"), *args],
            capture_output=True, text=True, cwd=str(self.repo), timeout=60,
        )


class TestAParkedTaskCarriesItsContext(RepoCase):
    def park(self):
        self.write("src/dictionary.py", "x = 1\n")
        self.write("docs/algorithm.md", "how\n")
        return plan.park(
            self.ctx(),
            "Пересобрать словарь под новый скоринг",
            body="Собран под старую формулу. Пересчёт весов на лету уже пробовали.",
            paths=["src/dictionary.py", "docs/algorithm.md"],
        )

    def test_the_files_survive_a_round_trip(self):
        parked = self.park()
        reloaded = plan.find(self.ctx(), parked.id)
        self.assertEqual(["src/dictionary.py", "docs/algorithm.md"], reloaded.paths)

    def test_the_next_session_gets_everything_in_one_read(self):
        rendered = plan.show(plan.find(self.ctx(), self.park().id))
        self.assertIn("src/dictionary.py", rendered)
        self.assertIn("docs/algorithm.md", rendered)
        self.assertIn("уже пробовали", rendered)

    def test_the_handoff_is_not_on_the_board(self):
        """The board is injected into every session; a full handoff is wanted by one.

        Putting it in front of the other seven is how a context budget dies.
        """
        self.park()
        board = plan.render_for_board(self.ctx())
        self.assertIn("Пересобрать словарь", board)
        self.assertNotIn("уже пробовали", board)
        self.assertNotIn("src/dictionary.py", board)

    def test_a_task_written_before_this_field_still_loads(self):
        """Absent must read as "none named", never as a load failure."""
        old = plan.add(self.ctx(), "older task", body="from a previous version")
        text = old.path.read_text(encoding="utf-8").replace("paths: \n", "")
        old.path.write_text(text, encoding="utf-8")
        reloaded = plan.find(self.ctx(), old.id)
        self.assertIsNotNone(reloaded)
        self.assertEqual([], reloaded.paths)


class TestTheWorkaroundIsTakenOver(RepoCase):
    """Once the ledger can park a task, a hand-written TODO is a second task system.

    Two systems is worse than either, because neither is trusted and both are half-read.
    """

    NOTE = (
        "# Пересобрать словарь под новый скоринг\n\n"
        "Словарь в src/dictionary.py собран под старую формулу.\n"
        "Уточнения в docs/algorithm.md.\n"
    )

    def seed(self, relpath: str = "docs/scoring/TODO-dictionary-realign.md"):
        self.write("src/dictionary.py", "x = 1\n")
        self.write("docs/algorithm.md", "how\n")
        note = self.write(relpath, self.NOTE)
        a_session_created(self.repo, note)
        return note

    def test_a_hand_written_todo_is_found(self):
        self.seed()
        found = migrate.parked_by_hand(self.ctx())
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].name.startswith("TODO-"))

    def test_a_curated_todo_is_left_alone(self):
        """A bare `TODO.md` is a document a project maintains on purpose. Adopting it
        would be taking over something that was never a workaround."""
        self.write("TODO.md", "- ship the thing\n")
        self.assertEqual([], migrate.parked_by_hand(self.ctx()))

    def test_the_hyphen_is_the_convention_and_the_underscore_is_not(self):
        """`TODO_LIST.md` is somebody's list; the comment above the pattern always said so."""
        self.write("docs/TODO_LIST.md", "# a list\n\nnot a stand-in\n")
        self.assertEqual([], migrate.parked_by_hand(self.ctx()))

    def test_another_repositorys_files_are_not_this_ones(self):
        """A submodule, a nested repository and ignored vendored code all matched the name,
        and the upgrade rewrote them: ` m vendor/upstream` in the founder's status, and a
        card on the board for somebody else's plan."""
        from helpers import make_repo

        upstream = make_repo(self.tmp, "upstream")
        (upstream / "TODO-v2.md").write_text("# upstream's own plan\n\ntheirs\n", encoding="utf-8")
        git(["add", "-A"], upstream)
        git(["commit", "-qm", "their plan"], upstream)
        git(["-c", "protocol.file.allow=always", "submodule", "add", "-q", str(upstream),
             "vendor/upstream"], self.repo)
        self.write(".gitignore", "scratch/\n")
        self.write("scratch/TODO-generated.md", "# generated\n\nignored\n")
        self.commit("vendor it, and ignore the scratch area")
        nested = self.repo / "third_party" / "libfoo"
        nested.mkdir(parents=True)
        git(["init", "-q"], nested)
        (nested / "TODO-list.md").write_text("# libfoo's own\n\ntheirs\n", encoding="utf-8")

        self.assertEqual([], migrate.parked_by_hand(self.ctx()))
        migrate.repair(self.ctx())
        self.assertEqual("", git(["status", "--porcelain", "--", "vendor"], self.repo))
        self.assertEqual("# libfoo's own\n\ntheirs\n",
                         (nested / "TODO-list.md").read_text(encoding="utf-8"))
        self.assertEqual([], plan.load_all(self.ctx()))

    def test_adoption_carries_the_files_the_note_mentions(self):
        self.seed()
        task_id = migrate.adopt(self.ctx(), migrate.parked_by_hand(self.ctx())[0])
        task = plan.find(self.ctx(), task_id)
        self.assertIn("src/dictionary.py", task.paths)
        self.assertIn("docs/algorithm.md", task.paths)

    def test_a_file_the_note_invents_is_not_carried(self):
        """A hand-written TODO is prose, and prose is full of things that look like
        filenames. Keeping the ones that resolve is what makes it a file list."""
        self.seed()
        path = self.repo / "docs/scoring/TODO-dictionary-realign.md"
        path.write_text(self.NOTE + "\nAlso see nowhere/ghost.py.\n", encoding="utf-8")
        task_id = migrate.adopt(self.ctx(), path)
        self.assertNotIn("nowhere/ghost.py", plan.find(self.ctx(), task_id).paths)

    def test_the_original_becomes_a_pointer_rather_than_a_hole(self):
        """Deleting it would break every link to it. Git keeps the text either way."""
        original = self.seed()
        task_id = migrate.adopt(self.ctx(), original)
        left = original.read_text(encoding="utf-8")
        self.assertTrue(original.exists())
        self.assertIn(migrate.POINTER, left)
        self.assertIn(task_id, left)

    def test_a_note_git_never_held_is_kept_whole(self):
        """A card's body is cut at two thousand characters, and the pointer said the rest
        was "in git history" for a file git had never seen: an untracked note came out of a
        first session start as a pointer, its end nowhere on disk."""
        whole = "# Ideas\n\n" + "\n".join(f"- idea {n}, written by hand" for n in range(400)) \
            + "\nTHE LAST LINE\n"
        original = self.write("notes/TODO-ideas.md", whole)

        task_id = migrate.adopt(self.ctx(), original)

        kept = self.repo / ".claude/vibecode-bestway" / migrate.ADOPTED / f"{task_id}-TODO-ideas.md"
        self.assertEqual(whole, kept.read_text(encoding="utf-8"))
        pointer = original.read_text(encoding="utf-8")
        self.assertIn(f"{migrate.ADOPTED}/{task_id}-TODO-ideas.md", pointer)
        self.assertNotIn("git history", pointer)

    def test_a_note_edited_since_its_commit_is_kept_whole_too(self):
        original = self.seed()
        self.commit("park it")
        original.write_text(self.NOTE + "\nAdded after the commit.\n", encoding="utf-8")

        task_id = migrate.adopt(self.ctx(), original)

        kept = self.repo / ".claude/vibecode-bestway" / migrate.ADOPTED / f"{task_id}-{original.name}"
        self.assertIn("Added after the commit.", kept.read_text(encoding="utf-8"))

    def test_a_committed_note_is_left_to_git(self):
        original = self.seed()
        self.commit("park it")

        migrate.adopt(self.ctx(), original)

        self.assertFalse((self.repo / ".claude/vibecode-bestway" / migrate.ADOPTED).exists())
        self.assertIn("git history", original.read_text(encoding="utf-8"))

    def test_a_lowercase_name_is_an_ordinary_document(self):
        """`docs/todo-app-architecture.md` describes a to-do application. Read in any case,
        it was a parked task, and installing the plugin rewrote it to a pointer."""
        self.write("docs/todo-app-architecture.md", "# Todo app architecture\n\nprose\n")
        self.write("examples/todo-list.md", "# A list\n\nprose\n")
        self.commit("ordinary documents")

        self.assertEqual([], migrate.parked_by_hand(self.ctx()))
        migrate.repair(self.ctx())
        self.assertEqual("", git(["status", "--porcelain"], self.repo))

    def test_adopting_twice_does_not_file_it_twice(self):
        """Without recognising its own pointer, a second run adopts that, and a third
        adopts the pointer it left — one task per invocation, forever."""
        self.seed()
        migrate.adopt(self.ctx(), migrate.parked_by_hand(self.ctx())[0])
        self.assertEqual([], migrate.parked_by_hand(self.ctx()))
        self.assertEqual(1, len(plan.load_all(self.ctx(), plan.NEXT)))

    def test_the_founder_is_told_it_is_there(self):
        self.assertEqual("", migrate.line(self.ctx()))
        self.seed()
        self.assertIn("outside the work ledger", migrate.line(self.ctx()))

    def test_a_document_the_founder_curates_is_still_never_touched(self):
        """The half of the old rule that stands: judgement a regex does not have."""
        self.write("docs/pre-release-audit.md", "- [ ] one\n- [ ] two\n")
        migrate.repair(self.ctx())
        self.assertEqual("- [ ] one\n- [ ] two\n",
                         (self.repo / "docs/pre-release-audit.md").read_text())


class TestRepairsRunThemselvesAndRunOnce(RepoCase):
    def test_a_repair_is_recorded_and_not_repeated(self):
        first = migrate.repair(self.ctx())
        self.assertEqual([], migrate.pending(self.ctx()), first)
        self.assertEqual([], migrate.repair(self.ctx()))

    def test_the_founders_config_is_never_set_aside(self):
        """It is theirs and committed, a file they edit by hand: moving it aside to fix a
        parse error left `git status` showing their config deleted, and every gate on the
        defaults in silence."""
        config = store.tier_a(self.ctx(), "config.json")
        config.write_text('{"enabled": false,}', encoding="utf-8")
        self.commit("the founder's config")

        migrate.repair(self.ctx())
        self.assertTrue(config.is_file())
        self.assertFalse(config.with_suffix(".json.broken").exists())

    def test_a_config_an_earlier_upgrade_set_aside_is_put_back(self):
        config = store.tier_a(self.ctx(), "config.json")
        config.replace(config.with_suffix(".json.broken"))

        changed = migrate.repair(self.ctx())
        self.assertEqual({"require_worktree": False, "protect_trunk": False},
                         json.loads(config.read_text(encoding="utf-8")))
        self.assertFalse(config.with_suffix(".json.broken").exists())
        self.assertTrue([line for line in changed if "config.json" in line], changed)

    def test_it_is_put_back_in_whichever_tree_it_was_set_aside_in(self):
        """The quarantine ran in the tree that happened to start first; this runs once per
        clone, so it cannot wait for that tree to start again."""
        tree = self.add_worktree("elsewhere")
        config = tree / store.TIER_A_DIRNAME / "config.json"
        config.replace(config.with_suffix(".json.broken"))

        migrate.repair(self.ctx())
        self.assertTrue(config.is_file())
        self.assertEqual("", git(["status", "--porcelain"], tree))

    def test_one_the_founder_has_written_since_is_left_alone(self):
        config = store.tier_a(self.ctx(), "config.json")
        broken = config.with_suffix(".json.broken")
        broken.write_text('{"old": true,}', encoding="utf-8")

        migrate.repair(self.ctx())
        self.assertEqual({"require_worktree": False, "protect_trunk": False},
                         json.loads(config.read_text(encoding="utf-8")))
        self.assertTrue(broken.exists())

    def test_readable_state_is_untouched(self):
        good = store.tier_a(self.ctx(), "fine.json")
        good.parent.mkdir(parents=True, exist_ok=True)
        good.write_text(json.dumps({"ok": True}), encoding="utf-8")

        migrate.repair(self.ctx())
        self.assertTrue(good.exists())

    def test_a_failing_repair_does_not_brick_the_session(self):
        """An upgrade that dies halfway leaves the repository worse than the defect."""
        with only_repair("9999-explodes", 1, lambda ctx: 1 / 0):
            migrate.repair(self.ctx())

    def test_sessions_that_start_together_run_each_repair_once(self):
        """Restarting sessions after an upgrade starts them together, and each ran every
        pending repair: in five trials out of five one scratch TODO became two to four cards
        on the one board. Four processes, each with one repair that is not idempotent."""
        runs = self.tmp / "runs.txt"
        script = (
            "import sys\n"
            f"sys.path.insert(0, {str(BIN.parent / 'lib')!r})\n"
            "from vibecode_bestway import migrate\n"
            "from vibecode_bestway.gitctx import resolve\n"
            f"def step(ctx):\n    open({str(runs)!r}, 'a').write('ran\\n')\n    return ''\n"
            "migrate._REPAIRS = {'9999-counted': (1, step)}\n"
            f"migrate.repair(resolve({str(self.repo)!r}))\n")
        starts = [subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL) for _ in range(4)]
        for proc in starts:
            proc.wait(timeout=180)

        self.assertEqual("ran\n", runs.read_text(encoding="utf-8"))

    def test_a_session_that_cannot_have_the_lock_starts_without_them(self):
        """Its sibling is running them. Waiting its whole start out, or running them beside
        the sibling, is what the lock is for."""
        from unittest import mock

        ctx = self.ctx()
        with mock.patch.object(migrate, "_LOCK_TIMEOUT", 0.1):
            with store.file_lock(store.tier_b(ctx, migrate.REPAIR_LOCK)):
                self.assertEqual([], migrate.repair(ctx))
        self.assertEqual(len(migrate._REPAIRS), len(migrate.pending(ctx)))

    def board(self) -> str:
        proc = self.run_hook("session-start", {
            "session_id": "s1", "hook_event_name": "SessionStart", "source": "startup",
        })
        payload = json.loads(proc.stdout or "{}")
        return payload.get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_a_revision_that_is_not_a_number_does_not_take_the_board_with_it(self):
        """`repair` promises never to raise, and `_ran_at` sat outside its guard: one
        revision that was not a number raised, and the session started with no board."""
        store.write_json(store.tier_b(self.ctx(), migrate.LEDGER),
                         {next(iter(migrate._REPAIRS)): {"revision": "one"}})
        self.assertIn("OTHER LIVE SESSIONS", self.board())
        self.assertEqual([], migrate.pending(self.ctx()),
                         "a garbled record is run again and written properly")

    def test_bookkeeping_that_cannot_be_written_stops_no_repair(self):
        """An unrecorded step costs a re-run that finds nothing to do. A raising `_mark`
        cost every repair after the first, on every start, for as long as it lasted."""
        store.tier_b(self.ctx(), migrate.LEDGER).mkdir(parents=True)
        config = store.tier_a(self.ctx(), "config.json")
        config.replace(config.with_suffix(".json.broken"))

        self.assertIn("OTHER LIVE SESSIONS", self.board())
        self.assertTrue(config.is_file(), "the repairs after the first never ran")

@contextlib.contextmanager
def only_repair(name: str, revision: int, step):
    """Replace the repair table for the duration of a test, and put it back."""
    original = dict(migrate._REPAIRS)
    migrate._REPAIRS.clear()
    migrate._REPAIRS[name] = (revision, step)
    try:
        yield
    finally:
        migrate._REPAIRS.clear()
        migrate._REPAIRS.update(original)


class TestOldTreesMoveWhereEnteringNeverAsks(RepoCase):
    """`EnterWorktree` prompts on any path outside `.claude/worktrees/`, unconditionally,
    before permissions are consulted. v1.14.0 changed where NEW trees are made and left the
    existing ones exactly where they were, so every entry into them still asked (#111)."""

    def legacy(self, name: str = "legacy"):
        from vibecode_bestway import worktree

        sibling = self.repo.parent / f"{self.repo.name}-{name}"
        git(["worktree", "add", "-q", str(sibling), "-b", f"feat/{name}"], self.repo)
        worktree.record(self.ctx(), name, str(sibling), f"feat/{name}", True, "old-session")
        return sibling

    def home(self):
        return self.repo / ".claude" / "worktrees"

    def test_a_sibling_tree_is_moved_into_the_no_prompt_zone(self):
        sibling = self.legacy()
        migrate.repair(self.ctx())
        self.assertFalse(sibling.exists())
        self.assertTrue((self.home() / sibling.name).is_dir())

    def test_uncommitted_work_travels_with_it(self):
        """`git worktree move`, not delete-and-recreate. Verified against a dirty tree."""
        sibling = self.legacy()
        (sibling / "wip.py").write_text("unfinished = True\n", encoding="utf-8")
        migrate.repair(self.ctx())
        moved = self.home() / sibling.name
        self.assertEqual("unfinished = True\n", (moved / "wip.py").read_text(encoding="utf-8"))

    def test_the_branch_survives(self):
        sibling = self.legacy()
        migrate.repair(self.ctx())
        branches = git(["branch", "--format=%(refname:short)"], self.repo).split()
        self.assertIn("feat/legacy", branches)

    def test_the_registry_points_at_the_new_place(self):
        """Or the next refusal sends the session back to a path that no longer exists."""
        from vibecode_bestway import worktree

        self.legacy()
        migrate.repair(self.ctx())
        found = worktree.mine(self.ctx(), "old-session")
        self.assertIsNotNone(found)
        self.assertTrue(str(found).startswith(str(self.home())), found)

    def test_a_tree_already_in_the_right_place_is_not_reported_as_moved(self):
        """Asserting only that it survives proves nothing — moving it onto itself would
        pass that too. What must be true is that the repair had nothing to say."""
        from vibecode_bestway import hookio, worktree

        made = worktree.provision(self.ctx(), "a current task",
                                  hookio.compose_session_id("s1", str(self.repo)))
        changed = migrate.repair(self.ctx())
        self.assertTrue(made.is_dir())
        self.assertEqual([], [line for line in changed if "no-prompt-zone" in line])

    def unrecorded(self, name: str = "by-hand"):
        """A worktree git knows about and this plugin does not — made by hand, or by the
        CLI's own `--worktree` flag."""
        sibling = self.repo.parent / f"{self.repo.name}-{name}"
        git(["worktree", "add", "-q", str(sibling), "-b", f"feat/{name}"], self.repo)
        return sibling

    def test_a_tree_the_plugin_never_recorded_is_not_moved(self):
        """Seeing it is not licence to move it. An editor or a shell may be sitting in a
        tree this plugin did not make, and `git worktree move` under a running process
        breaks it. Our own trees are different: the registry says who is in them."""
        sibling = self.unrecorded()
        (sibling / "wip.py").write_text("unfinished = True\n", encoding="utf-8")
        migrate.repair(self.ctx())
        self.assertTrue(sibling.is_dir(), "moved a tree that was not ours to move")
        self.assertEqual("unfinished = True\n", (sibling / "wip.py").read_text(encoding="utf-8"))

    def test_our_own_trees_are_still_moved_rather_than_named(self):
        """The narrowing must not turn the repair into a report."""
        sibling = self.legacy()
        said = " ".join(migrate.repair(self.ctx()))
        self.assertFalse(sibling.exists())
        self.assertIn("moved under .claude/worktrees/", said)

    def test_when_the_live_sessions_cannot_be_read_nothing_moves(self):
        """Unknown is not "none are live", and collapsing the two moves a directory out
        from under a session that is working in it. A repair that does that is worse than
        the prompt it came to remove."""
        from unittest import mock

        from vibecode_bestway import sessions

        sibling = self.legacy()
        with mock.patch.object(sessions, "live_sessions", side_effect=OSError("unreadable")):
            migrate.repair(self.ctx())
        self.assertTrue(sibling.is_dir(), "moved trees while blind to who was using them")

    def test_a_tree_a_live_session_is_working_in_is_left_alone(self):
        """Moving a directory out from under a running session breaks it. Our own trees
        were only ever moved when nobody was in them; the same has to hold for theirs."""
        from vibecode_bestway import sessions

        sibling = self.legacy()
        record = self.session_record("live-one")
        record.worktree = str(sibling)
        sessions.register(self.ctx(), record)

        migrate.repair(self.ctx())
        self.assertTrue(sibling.is_dir(), "a tree someone is standing in was moved")


class TestAnUpgradeReconcilesRatherThanTicksOff(RepoCase):
    """The founder upgrades on top of what was working, several versions at a time. A
    repair recorded as done under code that has since changed is exactly the case a
    name-keyed ledger never revisits — and those are the repositories that need it."""

    def instead(self, name: str, revision: int, step):
        return only_repair(name, revision, step)

    def counter(self):
        runs = []

        def step(ctx):
            runs.append(ctx.worktree_root)
            return f"run {len(runs)}"

        return runs, step

    def test_the_same_revision_runs_once(self):
        runs, step = self.counter()
        with self.instead("0001-thing", 1, step):
            migrate.repair(self.ctx())
            migrate.repair(self.ctx())
        self.assertEqual(1, len(runs))

    def test_a_repair_that_got_better_runs_again(self):
        runs, step = self.counter()
        with self.instead("0001-thing", 1, step):
            migrate.repair(self.ctx())
        with self.instead("0001-thing", 2, step):
            self.assertEqual(["0001-thing"], migrate.pending(self.ctx()))
            migrate.repair(self.ctx())
        self.assertEqual(2, len(runs))

    def test_a_record_from_before_revisions_existed_is_reconciled(self):
        """Every repository installed before this reads as revision 0, so every repair at
        revision 1 or above runs again there. That is the upgrade the founder asked for,
        not an accident of the format."""
        runs, step = self.counter()
        store.write_json(
            store.tier_b(self.ctx(), migrate.LEDGER),
            {"0001-thing": {"at": "2026-01-01T00:00:00Z", "detail": "done"}},
        )
        with self.instead("0001-thing", 1, step):
            self.assertEqual(["0001-thing"], migrate.pending(self.ctx()))
            migrate.repair(self.ctx())
        self.assertEqual(1, len(runs))

    def test_unreadable_bookkeeping_is_not_permission_to_skip_the_repairs(self):
        path = store.tier_b(self.ctx(), migrate.LEDGER)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ this is not json", encoding="utf-8")
        runs, step = self.counter()
        with self.instead("0001-thing", 1, step):
            migrate.repair(self.ctx())
        self.assertEqual(1, len(runs))

    def test_what_it_repaired_is_said_once_and_only_when_it_did_something(self):
        self.assertEqual("", migrate.repaired_line([]))
        self.assertIn("0001-thing: run 1", migrate.repaired_line(["0001-thing: run 1"]))


class TestARegistryIsFoundByWhatIsInIt(RepoCase):
    """Filename patterns missed an entire real setup, so the plugin stopped guessing.

    Measured on a live repository: `docs/TODO.md`, `docs/pre-release-todo.md` and
    `.claude/commands/todo.md` — three documents tracking real work, none matching the
    `TODO-<name>.md` shape the plugin was quietly expecting. Nobody had agreed to that
    convention. What a registry looks like INSIDE is not a convention; it is markdown.
    """

    REGISTRY = (
        "# Registry\n\n"
        "- [ ] перемерить лимит MegaMarket\n"
        "- [x] уже сделано\n"
        "- [ ] переписать скоринг словаря\n"
    )

    def test_a_document_the_old_pattern_missed_is_found(self):
        self.write("docs/TODO.md", self.REGISTRY)
        found = [p.name for p in migrate.registries(self.ctx())]
        self.assertEqual(["TODO.md"], found)

    def test_every_checkbox_style_counts(self):
        text = "- [ ] dash\n* [ ] star\n+ [ ] plus\n1. [ ] numbered\n2) [ ] paren\n"
        self.assertEqual(5, len(migrate.open_items(text)))

    def test_finished_items_are_not_outstanding(self):
        self.assertEqual(["left"], migrate.open_items("- [x] done\n- [ ] left\n"))

    def test_prose_with_one_stray_checkbox_is_not_a_registry(self):
        self.write("docs/design.md", "Some prose.\n\n- [ ] maybe one day\n")
        self.assertEqual([], migrate.registries(self.ctx()))

    def test_a_github_template_is_a_form_not_a_backlog(self):
        """Its checkboxes are ticked in the pull request body, never in the file.

        So `.github/pull_request_template.md` sat at "3 open item(s)" permanently and
        surfaced on every run, with no migration able to change the count — issue #63.
        Unlike the two conventions this feature invented and retracted, these paths are
        GitHub's own and documented.
        """
        form = "- [ ] `pytest` passes\n- [ ] smoke test\n- [ ] types clean\n"
        for template in (
            ".github/pull_request_template.md",
            ".github/PULL_REQUEST_TEMPLATE.md",
            ".github/PULL_REQUEST_TEMPLATE/feature.md",
            ".github/ISSUE_TEMPLATE/bug.md",
            ".github/issue_template.md",
            "docs/pull_request_template.md",
            "PULL_REQUEST_TEMPLATE.md",
        ):
            with self.subTest(template=template):
                self.write(template, form)
                found = [p.relative_to(self.repo).as_posix()
                         for p in migrate.registries(self.ctx())]
                self.assertNotIn(template, found)

    def test_an_ordinary_github_document_is_still_in_scope(self):
        """Only templates are skipped, not everything under `.github/`."""
        self.write(".github/release-checklist.md", "- [ ] tag it\n- [ ] announce it\n")
        found = [p.name for p in migrate.registries(self.ctx())]
        self.assertEqual(["release-checklist.md"], found)

    def test_the_plugins_own_directory_is_not_searched(self):
        """A slash-command describing a TODO workflow is not a backlog."""
        self.write(".claude/commands/todo.md", self.REGISTRY)
        self.assertEqual([], migrate.registries(self.ctx()))

    def test_only_a_markdown_document_is_read(self):
        """The walk now hands over every file (#340); a log or a fixture is no backlog."""
        self.write("docs/TODO.md", self.REGISTRY)
        self.write("logs/run.txt", self.REGISTRY)
        self.assertEqual(["TODO.md"], [p.name for p in migrate.registries(self.ctx())])

    def test_a_directory_gone_mid_walk_ends_nothing(self):
        """Three session starts on the founder's machine on 2.7.1 ended in FileNotFoundError
        here: a sibling removed a tree, or a reinstall a directory, while the walk was in it."""
        self.write("docs/TODO.md", self.REGISTRY)
        self.write("scratch/gone/notes.md", self.REGISTRY)
        with gone_as_it_is_walked():
            found = [p.name for p in migrate.registries(self.ctx())]
        self.assertEqual(["TODO.md"], found)

    def test_the_walk_never_enters_what_it_skips(self):
        """Every `node_modules` and every tree under `.claude/worktrees` was walked through at
        each session start before the skip list was asked."""
        import os
        from unittest import mock

        self.write("docs/TODO.md", self.REGISTRY)
        self.write("mobile/node_modules/pkg/README.md", self.REGISTRY)
        self.write(".claude/worktrees/feat/docs/TODO.md", self.REGISTRY)
        entered: list[str] = []
        real = os.scandir

        def scandir(path="."):
            entered.append(str(path))
            return real(path)

        with mock.patch("os.scandir", scandir):
            found = [p.relative_to(self.repo).as_posix() for p in migrate.registries(self.ctx())]
        self.assertEqual(["docs/TODO.md"], found)
        self.assertFalse([path for path in entered if "node_modules" in path or ".claude" in path],
                         entered)


class TestMigrationIsDelegatedAndThenCounted(RepoCase):
    """The plugin cannot read prose, and a model can. So it hands the job over — and
    keeps the verification, which is what makes this delegation rather than persuasion.
    """

    def seed(self) -> None:
        self.write("backend/scoring/dictionary.py", "x = 1\n")
        self.write("docs/TODO.md", TestARegistryIsFoundByWhatIsInIt.REGISTRY)

    def test_the_brief_names_the_items_and_the_check_that_closes_it(self):
        self.seed()
        brief = migrate.brief(self.ctx(), self.repo / "docs/TODO.md")
        self.assertIn("перемерить лимит MegaMarket", brief)
        self.assertNotIn("уже сделано", brief, "a finished item is not work to migrate")
        self.assertIn("vbw-plan park", brief)
        self.assertIn("adopt --check", brief)
        self.assertIn("--ignore", brief)

    def test_coverage_counts_what_landed_rather_than_trusting_it(self):
        self.seed()
        target = self.repo / "docs/TODO.md"
        self.assertEqual((2, 0), migrate.coverage(self.ctx(), target))

        plan.park(
            self.ctx(), "перемерить лимит MegaMarket",
            body="Лимит зашит константой из старого прайса. На проде ловили обрезание.",
            paths=["backend/scoring/dictionary.py"], source="docs/TODO.md",
        )
        self.assertEqual((2, 1), migrate.coverage(self.ctx(), target))

    def test_a_task_parked_from_elsewhere_does_not_count(self):
        """Otherwise any unrelated work would silently close out a registry."""
        self.seed()
        plan.park(self.ctx(), "unrelated", body="x" * 120, paths=["backend/scoring/dictionary.py"])
        self.assertEqual((2, 0), migrate.coverage(self.ctx(), self.repo / "docs/TODO.md"))

    def test_several_registries_are_declared_curated_in_one_command(self):
        """A repository that kept its registries by hand has more than one, and five
        invocations to say one thing is a tax on the decision rather than a record."""
        self.write("docs/a.md", "- [ ] one\n- [ ] two\n")
        self.write("docs/b.md", "- [ ] three\n- [ ] four\n")
        self.assertEqual(2, len(migrate.registries(self.ctx())))

        proc = subprocess.run(
            [sys.executable, str(BIN / "vbw-plan"), "adopt", "--ignore",
             "docs/a.md,docs/b.md"],
            capture_output=True, text=True, cwd=str(self.repo), timeout=60,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([], migrate.registries(self.ctx()))

    def test_a_curated_registry_can_be_left_alone_for_good(self):
        """A warning nothing can clear is one the founder learns to scroll past, which
        costs the warnings that matter."""
        self.seed()
        self.assertTrue(migrate.registries(self.ctx()))

        migrate.ignore(self.ctx(), "docs/TODO.md")
        self.assertEqual([], migrate.registries(self.ctx()))

    def adopt(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, str(BIN / "vbw-plan"), "adopt", *args],
            capture_output=True, text=True, cwd=str(cwd or self.repo), timeout=60,
        )

    def test_the_check_honours_the_decision_the_ignore_recorded(self):
        """Two commands, one repository, opposite answers a minute apart.

        `--ignore` said it would not be raised again and `--check` raised it in the next
        breath, with a non-zero exit a script could act on. Read as "the flag persists
        nothing" (#98), which was the reasonable conclusion: the only way to tell that
        the record HAD been written was to go and read the file yourself.
        """
        self.seed()
        self.assertEqual(1, self.adopt("--check", "docs/TODO.md").returncode)

        self.assertEqual(0, self.adopt("--ignore", "docs/TODO.md").returncode)
        after = self.adopt("--check", "docs/TODO.md")
        self.assertEqual(0, after.returncode, after.stdout + after.stderr)
        self.assertIn("curated by hand", after.stdout)

    def test_a_sibling_worktree_honours_a_decision_it_never_merged(self):
        """The decision was made in one checkout, so only that checkout stopped nagging.

        Tier A lives in the working tree. Three documents were declared curated and every
        session since went on opening with "24 open item(s) in 3 checkbox document(s)" —
        in a product whose stated scene is three to eight worktrees of one repository, the
        founder could not make the message go away from any tree but the one they were
        standing in.
        """
        self.seed()
        # Committed, so the sibling carries the DOCUMENT — otherwise it counts nothing
        # there for a reason that has nothing to do with the decision, and the test holds
        # whether or not the fix is present.
        self.commit("registry")
        sibling = self.add_worktree("side")   # cut BEFORE the decision exists
        migrate.ignore(self.ctx(), "docs/TODO.md")
        record = sibling / store.TIER_A_DIRNAME / migrate.IGNORED
        self.assertFalse(record.exists(), "the fixture proves nothing: the sibling has it too")

        from vibecode_bestway.gitctx import resolve

        self.assertEqual([], migrate.registries(resolve(sibling)))

    def test_the_check_names_the_checkout_that_actually_holds_the_decision(self):
        """"Delete that entry" is not followable from a tree that has no such file."""
        self.seed()
        self.commit("registry")
        sibling = self.add_worktree("other")
        migrate.ignore(self.ctx(), "docs/TODO.md")

        proc = self.adopt("--check", "docs/TODO.md", cwd=sibling)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn(str(self.repo / store.TIER_A_DIRNAME / migrate.IGNORED), proc.stdout)

    def test_a_document_that_is_not_there_is_recorded_and_said_so(self):
        """Refusing an absent path deadlocked the one flow that needs this most.

        The write gate refuses to CREATE a registry beside the ledger and names this
        command as the way to say "this one is mine" — and the file does not exist yet
        precisely because the gate just refused it (#103). So the decision is recorded and
        the absence is announced, which is how `park` settled the same question: a typo
        must not read as done, and that is what the note is for.
        """
        self.seed()
        proc = self.adopt("--ignore", "docs/not-yet.md")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("not in the tree yet", proc.stdout)
        self.assertTrue(migrate.is_ignored(self.ctx(), "docs/not-yet.md"))


class TestASecondLedgerIsRefusedWhileItIsStillOneFile(RepoCase):
    """The registry check ran at SessionStart and nowhere else, so it could only report
    documents that already existed. A session that CREATED one was told nothing: the
    duplicate was written, wired into three entry points and committed across two commits
    before a merge conflict with another session's migration made it visible (#103).
    """

    def ledger(self) -> None:
        plan.add(self.ctx(), "a task the ledger already holds")

    def refusal(self, relpath: str, text: str) -> str:
        return migrate.second_ledger(self.ctx(), self.repo / relpath, text)

    REGISTRY = "# TODO\n\n- [ ] recheck the limit\n- [ ] backfill the skus\n"

    def test_a_registry_created_beside_a_populated_ledger_is_refused(self):
        self.ledger()
        refusal = self.refusal("docs/TODO.md", self.REGISTRY)
        self.assertIn("second place to track work", refusal)
        self.assertIn("vbw-plan add", refusal, "a refusal must name the way through")
        self.assertIn("adopt --ignore", refusal, "and the way out")

    def test_an_empty_ledger_means_this_may_be_how_the_repo_starts(self):
        """SessionStart already reports registries; refusing the first one is a trap."""
        self.assertEqual("", self.refusal("docs/TODO.md", self.REGISTRY))

    def test_a_registry_that_already_exists_is_never_refused(self):
        """Otherwise migrating one — editing it to add the POINTER — is impossible."""
        self.ledger()
        self.write("docs/TODO.md", self.REGISTRY)
        self.assertEqual("", self.refusal("docs/TODO.md", self.REGISTRY + "- [ ] third\n"))

    def test_prose_with_one_stray_checkbox_is_not_a_registry(self):
        self.ledger()
        self.assertEqual("", self.refusal("docs/notes.md", "# Notes\n\nprose\n\n- [ ] one\n"))

    def test_the_ledgers_own_task_documents_are_not_a_second_ledger(self):
        """Task files are full of checkboxes; refusing them would refuse the ledger."""
        self.ledger()
        self.assertEqual("", self.refusal(
            f"{store.TIER_A_DIRNAME}/plan/next/0009-x.md", "- [ ] step one\n- [ ] step two\n"))

    def test_a_pull_request_template_is_a_form_not_a_backlog(self):
        self.ledger()
        self.assertEqual("", self.refusal(
            ".github/pull_request_template.md", "- [ ] tests\n- [ ] docs\n"))

    def test_a_document_declared_curated_is_the_standing_answer(self):
        """The escape the refusal names has to work for a file that does not exist yet."""
        self.ledger()
        migrate.ignore(self.ctx(), "docs/TODO.md")
        self.assertEqual("", self.refusal("docs/TODO.md", self.REGISTRY))


class TestItNeverClaimsToHaveLookedEverywhere(RepoCase):
    """Twice a shape was invented and quietly expected: a filename, then a checkbox.

    Both were the same mistake — a convention nobody agreed to, presented as detection.
    A registry keyed by id and status matches neither, and is exactly what this feature
    exists for. So detection is best-effort and says so, because the failure that matters
    is not missing a document; it is announcing that nothing was missed.
    """

    REGISTRY = (
        "# Registry\n\n"
        "| ID | Status | Title |\n"
        "|----|--------|-------|\n"
        "| T-001 | planned | перемерить лимит MegaMarket |\n"
        "| T-002 | planned | переписать скоринг словаря |\n"
    )

    def plan(self, *args) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "vbw-plan"), *args],
            capture_output=True, text=True, cwd=str(self.repo), timeout=60,
        )

    def test_a_registry_without_checkboxes_is_unenumerable(self):
        self.assertTrue(migrate.unenumerable(self.REGISTRY))
        self.assertFalse(migrate.unenumerable("- [ ] one\n- [ ] two\n"))
        self.assertFalse(migrate.unenumerable("- [x] all done\n"), "finished is still countable")

    def test_the_all_clear_names_what_was_looked_for(self):
        """"nothing tracked outside the ledger" is a claim about the repository, and it
        was false in a repository whose primary registry had two planned items."""
        self.write("docs/TODO.md", self.REGISTRY)
        out = self.plan("adopt").stdout
        self.assertNotIn("nothing tracked outside", out)
        # Against the constant, not a phrase: a test pinned to wording breaks on every
        # edit and teaches nothing when it does.
        self.assertIn(migrate.INCOMPLETE, out)

    def test_the_brief_does_not_instruct_over_an_empty_list(self):
        """It printed "tracks 0 open item(s)", no items, then "for each item…"."""
        self.write("docs/TODO.md", self.REGISTRY)
        out = self.plan("adopt", "--brief", "docs/TODO.md").stdout
        self.assertIn("not in a shape this can enumerate", out)
        self.assertNotIn("0 open item(s)", out)
        self.assertIn("Read it yourself", out)

    def test_the_check_refuses_to_report_a_count_it_cannot_know(self):
        """"0 left" on an unreadable format is a green light nobody earned."""
        self.write("docs/TODO.md", self.REGISTRY)
        proc = self.plan("adopt", "--check", "docs/TODO.md")
        self.assertNotIn("left", proc.stdout)
        self.assertIn("unknown", proc.stdout)

    def test_the_caveat_is_on_the_path_where_it_is_believed(self):
        """v1.3.1 printed it only when nothing was found, which is backwards.

        A repository with no checkbox document is one where nobody is mid-task and the
        message is unlikely to be acted on. The MIXED repository is where it is believed,
        because a one-item list reads as a result rather than as an absence — and that
        reading is what produced the field report this feature had to correct.
        """
        self.write("docs/TODO.md", self.REGISTRY)
        self.write("docs/pre-release-todo.md", "- [ ] one\n- [ ] two\n")
        out = self.plan("adopt").stdout
        self.assertIn("docs/pre-release-todo.md", out, "the fixture proves nothing")
        self.assertIn("invisible here", out)

    def test_the_caveat_is_worded_once_so_the_two_paths_cannot_drift(self):
        self.write("docs/TODO.md", self.REGISTRY)
        empty = self.plan("adopt").stdout
        self.write("docs/pre-release-todo.md", "- [ ] one\n- [ ] two\n")
        mixed = self.plan("adopt").stdout
        self.assertIn(migrate.INCOMPLETE, empty)
        self.assertIn(migrate.INCOMPLETE, mixed)

    def test_the_board_counts_no_checkbox_documents(self):
        """Counted at every start, they were reference checklists and curated lists, and no
        session acted on the count (decision 0143): `adopt` lists them when asked."""
        self.write("docs/pre-release-todo.md", "- [ ] one\n- [ ] two\n")
        self.assertEqual("", migrate.line(self.ctx()))

    def test_a_countable_document_still_gets_its_arithmetic(self):
        self.write("docs/pre-release-todo.md", "- [ ] one\n- [ ] two\n")
        proc = self.plan("adopt", "--check", "docs/pre-release-todo.md")
        self.assertIn("2 open item(s), 0 in the ledger, 2 left", proc.stdout)
        self.assertEqual(1, proc.returncode)


if __name__ == "__main__":
    unittest.main()


class TestRenamesGitWasNeverToldAbout(RepoCase):
    """Fifty unstaged deletions, one per task a pre-1.61.1 transition moved (#208).

    The fix only helps transitions that have not happened yet, and the founder upgrades on
    top of what was already running — so the upgrade owes the checkout it lands in the
    same repair.
    """

    def stranded(self):
        """A committed task file moved the way transitions used to move: on disk only."""
        task = plan.add(self.ctx(), "Do a thing", done_when="stated", paths=["src/app.py"])
        self.commit("ledger")
        target = task.path.parent.parent / plan.PAUSED / task.path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(task.path.read_text(encoding="utf-8"), encoding="utf-8")
        task.path.unlink()
        return task, target

    def test_the_bare_deletion_becomes_a_staged_one_and_nothing_is_added(self):
        """This repair on its own. It restaged these as renames until the ledger left git
        (#219); a rename is the card going back in with the next commit, so the deletion is
        staged instead — but a repair is worth testing for what IT does, or a later change
        to a neighbour silently retires it."""
        task, target = self.stranded()
        migrate._restage_ledger_moves(self.ctx())

        staged = git(["diff", "--cached", "--name-status"], self.repo).splitlines()
        self.assertEqual([f"D\t{task.path.relative_to(self.repo).as_posix()}"], staged)
        self.assertTrue(target.is_file(), "the moved card left the disk")

    def test_run_from_a_worktree_it_leaves_the_main_checkout_index_alone(self):
        """That index is the main checkout's sessions' to write, and they take every card
        out of it at start anyway (#254)."""
        from vibecode_bestway.gitctx import resolve

        self.stranded()
        tree = self.add_worktree("worker")
        self.assertEqual(0, migrate._restage_ledger_moves(resolve(tree)))
        self.assertEqual("", git(["diff", "--cached", "--name-only"], self.repo))

    def test_a_deletion_with_no_counterpart_is_left_alone(self):
        """It may be one somebody meant; a repair that guesses is worse than the defect."""
        task = plan.add(self.ctx(), "Do a thing", done_when="stated", paths=["src/app.py"])
        self.commit("ledger")
        task.path.unlink()

        migrate._restage_ledger_moves(self.ctx())
        self.assertEqual("", git(["diff", "--cached", "--name-only"], self.repo))

    def test_the_whole_chain_takes_the_ledger_out_of_git(self):
        """#219, end to end: whatever shape the index was in, the upgrade leaves the cards
        on disk and out of git — one staged deletion for the founder to commit, and nothing
        of the ledger tracked anywhere."""
        _task, target = self.stranded()
        migrate.repair(self.ctx())

        self.assertTrue(target.is_file(), "the card left the disk")
        self.assertEqual("", git(["ls-files", store.TIER_A_DIRNAME + "/plan"], self.repo))
        self.assertIn("D", git(["diff", "--cached", "--name-status"], self.repo))


class TestCredentialsAFailingSuitePrintedAreScrubbed(RepoCase):
    """Until 1.69.0 the end of a failing run's output was kept unscrubbed: in the red-suite
    record, and through an unverified finish's reason in its attempt, the unverified marker
    and the open item. The gate scrubs before it writes now; this is what it wrote before. The
    attempt and the marker are not scrubbed but deleted, with everything card 0104 cut."""

    SAID = "ConnectionError: could not reach postgres://billing:Pr0dS3cretPass99" "@db.prod.acme.io/b"

    def test_every_record_of_it_is_scrubbed_and_nothing_else_moves(self):
        from vibecode_bestway import attempts, board, evidence

        ctx = self.ctx()
        store.write_json(store.tier_a(ctx, evidence.RED_SUITE_FILE),
                         {"command": ["make", "test"], "tail": self.SAID, "executed": 1})
        attempts.record(ctx, title="unverified finish", why=f"Finished without proof. {self.SAID}",
                        paths=["db.py"])
        attempts.record(ctx, title="a session's own note", why="kept as the session wrote it",
                        paths=["db.py"])
        store.append_jsonl(store.tier_b(ctx, "unverified.jsonl"),
                           {"branch": "main", "reason": self.SAID})
        store.append_jsonl(store.tier_b(ctx, board.OPEN_ITEMS_FILE),
                           {"id": "x", "text": f"UNVERIFIED finish on main: {self.SAID}"})

        changed = migrate.repair(ctx)

        written = [store.tier_a(ctx, evidence.RED_SUITE_FILE), store.tier_b(ctx, board.OPEN_ITEMS_FILE),
                   *attempts.attempts_dir(ctx).glob("*.md")]
        self.assertEqual([], [p.name for p in written if "Pr0dS3cretPass99" in p.read_text()])
        self.assertFalse(store.tier_b(ctx, "unverified.jsonl").exists())
        self.assertEqual(["make", "test"], evidence.red(ctx)["command"])
        self.assertIn("kept as the session wrote it",
                      "".join(p.read_text() for p in attempts.attempts_dir(ctx).glob("*.md")))
        self.assertTrue([line for line in changed if "scrubbed" in line])


class TestASecretTheOldRedactionMissedIsTakenOut(RepoCase):
    """A batch of ingested signals kept a production Redis password and an API key, and a
    captured turn could keep a private key's body: the redaction knew none of those shapes.
    The API key here has a known format (decision 0142), the one kind a header's value is taken for.
    The fix changes what is written next; this is what had already been written."""

    def signal_and_checkpoint(self):
        signal = self.write(".claude/signals/redis1.md", (
            "```text\nmessage: Error 111 connecting to "
            "redis://:Prod-R3dis-Passw0rd-2026" "@redis-master:6379/0\n"
            "X-Api-Key: glpat-" "Zr8Kq2Wm5Np7Tx3Lv9Bc\n```\n"))
        checkpoint = store.tier_a(self.ctx(), "checkpoints", "20260901-000000-s1.md")
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        checkpoint.write_text(
            "## Recent turns\n\n- -----BEGIN RSA " "PRIVATE KEY-----\n"
            "MIIEowIBAAKCAQEAu1SU1LfVLPHCozMxH2Mo4lgOEePzNm0tRgeLezV6ffAt0gun\n"
            "-----END RSA PRIVATE KEY-----\n", encoding="utf-8")
        return signal, checkpoint

    def test_the_next_session_start_takes_it_out_and_says_so(self):
        signal, checkpoint = self.signal_and_checkpoint()
        proc = self.run_hook("session-start", {
            "session_id": "s1", "hook_event_name": "SessionStart", "source": "startup"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        for secret in ("Prod-R3dis-Passw0rd-2026", "Zr8Kq2Wm5Np7Tx3Lv9Bc"):
            self.assertNotIn(secret, signal.read_text(encoding="utf-8"))
        self.assertNotIn("MIIEowIBAAKCAQEAu1SU1Lf", checkpoint.read_text(encoding="utf-8"))
        self.assertIn("redis-master", signal.read_text(encoding="utf-8"), "only the secret goes")
        from vibecode_bestway import board

        self.assertIn("signal or checkpoint", " ".join(board.housekeeping(self.ctx())),
                      "a repair that rewrites files says so, in `vbw status`")

    def test_a_clean_file_is_not_touched(self):
        clean = self.write(".claude/signals/clean.md", "```text\nmessage: KeyError 'rate'\n```\n")
        before = clean.stat().st_mtime_ns
        self.assertFalse([line for line in migrate.repair(self.ctx()) if "0018" in line])
        self.assertEqual(before, clean.stat().st_mtime_ns)


class TestWhatA3xChatWritesAfterTheMoveIsKept(RepoCase):
    """A 3.x chat still running after a start moved Tier B writes on under the old folder: the next
    start keeps the words it appended and the record it rewrote last, beside what is already moved."""

    def test_its_words_are_appended_once_and_its_record_is_the_one_it_wrote_last(self):
        ctx = self.ctx()
        moved, left = ctx.common_dir / store.TIER_B_DIRNAME, ctx.common_dir / formerly.STATE_DIRNAME
        words = moved / "verbatim" / "chat.jsonl"
        words.parent.mkdir(parents=True, exist_ok=True)
        words.write_text('{"said": "before the move"}\n', encoding="utf-8")
        record = moved / "sessions" / "chat.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text('{"heartbeat": 1}', encoding="utf-8")
        os.utime(record, (time.time() - 600, time.time() - 600))
        (left / "verbatim").mkdir(parents=True)
        (left / "verbatim" / "chat.jsonl").write_text('{"said": "before the move"}\n{"said": "after it"}\n',
                                                     encoding="utf-8")
        (left / "sessions").mkdir()
        (left / "sessions" / "chat.json").write_text('{"heartbeat": 2}', encoding="utf-8")

        migrate.follow_the_rename(ctx)

        self.assertFalse(left.exists())
        self.assertEqual(['{"said": "before the move"}', '{"said": "after it"}'],
                         words.read_text(encoding="utf-8").splitlines())
        self.assertEqual({"heartbeat": 2}, json.loads(record.read_text(encoding="utf-8")))
