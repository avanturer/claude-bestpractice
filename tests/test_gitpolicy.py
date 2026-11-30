"""Worktrees are mandatory and the trunk is not edited — enforced, not requested.

The failure this prevents has no git-level symptom. Two sessions editing one working
tree do not produce a merge conflict; they produce one edit silently replacing another,
with neither session told. So the rule is checked before the write, not after.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import BIN, RepoCase, add_origin, git, make_repo, sid

from claude_bestpractice.gitctx import worktree_paths


def _verdict(proc) -> tuple[str, str]:
    """(decision, reason) out of a pre-tool response, defaulting to allow."""
    try:
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        return out.get("permissionDecision", "allow"), out.get("permissionDecisionReason", "")
    except (json.JSONDecodeError, KeyError, TypeError):
        return "allow", ""


def write_targets(command: str, cwd: Path) -> list[str]:
    """What `pre-tool` thinks a shell command writes, as absolute strings.

    The executable is not importable by name, and three test classes were each loading it
    by hand — which the slop gate counted as duplication, correctly: the loading is not
    what any of them is about.
    """
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader("pt", str(BIN / "pre-tool"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("pt", loader))
    loader.exec_module(module)
    return [str(path) for path in module.bash_write_targets(command, cwd)]


class PolicyCase(RepoCase):
    relax_git_policy = False

    def ctx(self, root=None):
        from claude_bestpractice.gitctx import resolve

        return resolve(root or self.repo)

    def decision(self, root=None) -> tuple[str, str]:
        target = root or self.repo
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {"file_path": str(target / "a.py"), "content": "y = 1\n"},
                "cwd": str(target),
            },
            cwd=target,
        )
        return _verdict(proc)

    def provisioned(self):
        """The tree the gate made for us, looked for where entering it needs no approval.

        Under `.claude/worktrees/`, and nowhere else: any other location is one the CLI
        prompts about unconditionally, which is #111. The name still carries a session
        suffix, because two sessions sharing one tree is the failure this all prevents.
        """
        home = self.repo / ".claude" / "worktrees"
        found = [p for p in home.iterdir() if p.is_dir()] if home.is_dir() else []
        return found[0] if len(found) == 1 else None

    def worktree(self, branch: str, occupant: str = "other-session"):
        """A sibling worktree, with a live session standing in it by default.

        The occupant is not decoration. What the guard defends is another session losing
        work, and until #67 it was asked as "is this tree mine", which is a different
        question — a tree nobody is in was refused just as hard, so a hand-made worktree
        was a permanent stranger and the deadlock in that issue had no exit. These tests
        all said "another session's tree" and none of them had a session in it, so they
        passed while asserting something they did not set up. Pass `occupant=""` for the
        empty tree, which is now a case in its own right.
        """
        target = self.repo.parent / f"wt-{branch.replace('/', '-')}"
        subprocess.run(
            ["git", "worktree", "add", "-q", "-b", branch, str(target)],
            cwd=str(self.repo), capture_output=True, timeout=120, check=True,
        )
        if occupant:
            from claude_bestpractice import sessions

            from helpers import session_record_for

            sessions.register(self.ctx(), session_record_for(self.ctx(target), occupant))
        return target


class TestWorktreeIsMandatory(PolicyCase):
    def test_the_main_checkout_is_refused(self):
        decision, reason = self.decision()
        self.assertEqual(decision, "deny")
        self.assertIn("main checkout", reason)

    def test_the_refusal_hands_over_a_worktree_that_already_exists(self):
        """It used to hand over a command, and a command the agent runs is a question.

        Reported from a real session: a chip in the chat asking the founder whether to use
        a worktree. Either the agent stopped to ask, or `git worktree add` needed a
        permission prompt — both are the founder being asked about the plugin's own rule.
        Creating a worktree is not money, legal exposure or product direction, which is the
        list this plugin's own autonomy line says to interrupt them for.
        """
        decision, reason = self.decision()
        self.assertEqual(decision, "deny")

        made = self.provisioned()
        self.assertIsNotNone(made, "the refusal did not create the worktree it names")
        self.assertIn(str(made), reason)
        self.assertIn(f"cd {made}", reason)

    def test_it_says_not_to_ask_the_founder(self):
        """The measured failure was the agent being polite, not the agent being unable."""
        _, reason = self.decision()
        self.assertIn("not a question for the founder", reason)

    def test_a_second_refusal_reuses_the_same_tree(self):
        """Otherwise a session refused twice accumulates worktrees it never asked for."""
        self.decision()
        _, reason = self.decision()
        made = self.provisioned()
        self.assertIn(str(made), reason)
        trees = list((self.repo / ".claude" / "worktrees").iterdir())
        self.assertEqual(len(trees), 1, trees)

    def test_the_created_worktree_is_where_entering_it_needs_no_approval(self):
        """`EnterWorktree` prompts unconditionally outside `.claude/worktrees/`, before
        permissions are consulted at all — so the gate ordered a move the founder was then
        asked to authorise, every time (#111).

        These were siblings of the repository, and the reason was that a tree inside the
        working tree shows up in every status, glob and scan. That reason is paid rather
        than dropped: the second assertion is the whole of it.
        """
        self.decision()
        made = self.provisioned()
        self.assertTrue(str(made).startswith(str(self.repo / ".claude" / "worktrees") + "/"), made)
        self.assertEqual(git(["status", "--porcelain"], self.repo).strip(), "")

    def test_the_created_worktree_stays_invisible_to_a_status_run_anywhere(self):
        """The exclude is written to the clone, so every worktree of it agrees."""
        self.decision()
        made = self.provisioned()
        self.assertEqual(git(["status", "--porcelain"], self.repo).strip(), "")
        self.assertEqual(git(["status", "--porcelain"], made).strip(), "")
        self.assertIn(str(made), git(["worktree", "list"], self.repo))

    def test_a_worktree_is_allowed(self):
        target = self.worktree("feat/x")
        self.assertEqual(self.decision(target)[0], "allow")

    def test_it_can_be_switched_off_for_a_single_session_repo(self):
        self.configure(require_worktree=False, protect_trunk=False)
        self.assertEqual(self.decision()[0], "allow")


class TestTheRuleIsAboutTheTargetNotTheSession(PolicyCase):
    """The rule held in exactly one direction, and the wrong one was the unsafe one.

    Reported from a real machine with the table filled in. `violations()` asks where the
    SESSION sits — `ctx.is_worktree` — so a session in the main checkout was refused
    correctly, while a session in a worktree could write into the main checkout, or into a
    sibling session's tree, and nothing said a word. That is verbatim the failure the
    refusal text warns about: "one session's edit vanishing under another's, with neither
    told", printed by the gate that was permitting it.

    Leases cover part of the same ground, but only for a file another session is holding
    at that moment. An unheld file went straight through.
    """

    def write_from(self, session_root, target_file) -> tuple[str, str]:
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {"file_path": str(target_file), "content": "y = 1\n"},
                "cwd": str(session_root),
            },
            cwd=session_root,
        )
        return _verdict(proc)

    def test_a_worktree_may_not_write_into_the_main_checkout(self):
        mine = self.worktree("feat/mine")
        decision, reason = self.write_from(mine, self.repo / "a.py")
        self.assertEqual(decision, "deny", reason)
        self.assertIn("main checkout", reason)

    def test_a_worktree_may_not_write_into_a_sibling_worktree(self):
        mine = self.worktree("feat/mine")
        theirs = self.worktree("feat/theirs")
        decision, reason = self.write_from(mine, theirs / "a.py")
        self.assertEqual(decision, "deny", reason)
        self.assertIn("worktree", reason)

    def test_a_shell_redirect_into_another_tree_is_refused_too(self):
        """`touched` holds only paths inside OUR tree, so writing elsewhere emptied it and
        the check was skipped entirely — the one case that most needed to reach it."""
        mine = self.worktree("feat/mine")
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": f"printf x > {self.repo / 'a.py'}"},
                "cwd": str(mine),
            },
            cwd=mine,
        )
        self.assertEqual(_verdict(proc)[0], "deny")

    def test_a_worktree_writes_to_its_own_tree_freely(self):
        mine = self.worktree("feat/mine")
        self.assertEqual(self.write_from(mine, mine / "a.py")[0], "allow")

    def test_outside_every_working_tree_there_is_no_rule_to_apply(self):
        """A scratch file in /tmp is not somebody else's work.

        This fired from the main checkout on any Write at all, including into the
        plugin's own scratch directory — so checking the plugin was blocked by the
        plugin. Refusing things that do not matter is how a gate teaches an agent to
        route around it.
        """
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "scratch.txt"
            self.assertEqual(self.write_from(self.repo, outside)[0], "allow")
            mine = self.worktree("feat/mine")
            self.assertEqual(self.write_from(mine, outside)[0], "allow")

    def test_a_home_relative_path_is_not_inside_the_repository(self):
        """`base / "~/x"` is `<base>/~/x`, and `.expanduser()` only expands a path that
        STARTS with `~` — so a home-relative path was rewritten into one inside the repo
        and refused by the main-checkout rule, for a file the command never went near.

        Reported as issue #37: deleting stray files under `~/.claude/projects/` came back
        as "this is the main checkout, not a worktree". A recurrence of the v1.0.3 fix in
        a shape that fix did not cover.
        """
        for tool, tool_input in (
            ("Bash", {"command": "rm -f ~/.claude/projects/probe/x.jsonl"}),
            ("Write", {"file_path": "~/.claude/projects/probe/y.txt", "content": "x"}),
        ):
            proc = self.run_hook(
                "pre-tool",
                {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool,
                 "tool_input": tool_input, "cwd": str(self.repo)},
                cwd=self.repo,
            )
            self.assertEqual(_verdict(proc)[0], "allow", f"{tool} {tool_input}")

    def test_a_session_can_remove_the_worktree_its_own_hook_made(self):
        """The refusal that hands over a worktree also made it un-removable: the main
        checkout was told it belonged to another session, and a worktree cannot remove
        itself from the inside. Every false-positive refusal left permanent litter.

        What #218 asked for is the TREE BEING GONE, and that is what is asserted. Since
        #224 the removal is performed by the gate from the main checkout and the call is
        denied as already done — because running it in the shell deletes the directory that
        shell is standing in, and the session can then run no git at all."""
        from claude_bestpractice import worktree

        made = worktree.provision(self.ctx(), "abandoned", sid(self.repo, "s1"))
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
             "tool_input": {"command": f"git worktree remove {made}"}, "cwd": str(self.repo)},
            cwd=self.repo,
        )
        self.assertFalse(made.is_dir(), "the tree this session made is still there")
        self.assertIn("is removed", _verdict(proc)[1])

    def test_but_not_a_tree_somebody_else_is_in(self):
        """Narrow on purpose — ours, for this session, and nothing else."""
        theirs = self.worktree("feat/theirs")
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
             "tool_input": {"command": f"git worktree remove {theirs}"}, "cwd": str(self.repo)},
            cwd=self.repo,
        )
        self.assertEqual(_verdict(proc)[0], "deny")

    def test_a_read_source_in_another_tree_is_not_a_write(self):
        """`cp <main>/.env .env` from a worktree was refused for touching the main
        checkout — where the bytes came FROM, with the destination inside our own tree.
        Reading a sibling checkout is routine: an `.env`, a shared key, a diff. Reported
        as issue #42, alongside an `ssh -i <main>/key` identity file."""
        mine = self.worktree("feat/mine")
        for command in (
            f"cp {self.repo / '.env'} .env",
            f"ssh -i {self.repo / '.secrets' / 'key'} root@host 'uptime'",
        ):
            proc = self.run_hook(
                "pre-tool",
                {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                 "tool_input": {"command": command}, "cwd": str(mine)},
                cwd=mine,
            )
            self.assertEqual(_verdict(proc)[0], "allow", command)

    def test_a_copy_into_another_tree_is_still_a_write(self):
        """Destination-only must not become nobody-at-all."""
        mine = self.worktree("feat/mine")
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
             "tool_input": {"command": f"cp .env {self.repo / '.env'}"}, "cwd": str(mine)},
            cwd=mine,
        )
        self.assertEqual(_verdict(proc)[0], "deny")

    def test_a_copy_reads_its_sources_whichever_way_its_destination_is_named(self):
        """Off the text with quoted spans blanked, `cp <state> "$W/copy/"` lost its
        destination and was refused as a write to the state it only copies, and so was
        `cp -t /tmp/x <state>`: a founder's audit copying the plugin's logs out to read them."""
        mine = self.worktree("feat/mine")
        state = self.repo / ".git" / "claude-bestpractice"
        for command in (f'W=$(mktemp -d); cp -a {state}/a.jsonl {state}/green "$W/copy/"',
                        f"cp -a -t /tmp/copy {state}/a.jsonl {state}/green",
                        f"cp --target-directory=/tmp/copy {state}/a.jsonl"):
            self.assertNotEqual(self.shell_in(mine, command), "deny", command)

    def test_where_t_points_is_written_and_a_move_takes_its_sources(self):
        mine = self.worktree("feat/mine")
        for command in (f"cp -t {self.repo} .env", f"cp -at {self.repo} .env",
                        f'cp "{self.repo / ".env"}.new" "{self.repo / ".env"}"',
                        f"mv {self.repo / '.env'} /tmp/env-copy",
                        f"mv -t /tmp/elsewhere {self.repo / '.env'}"):
            self.assertEqual(self.shell_in(mine, command), "deny", command)

    def shell_in(self, tree, command: str):
        """What pre-tool decides about a shell line run in `tree`."""
        return _verdict(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(tree)}, cwd=tree))[0]

    def test_a_heredoc_body_is_data_not_shell(self):
        """`where n_live_tup > 0` inside a heredoc looked like a redirect to a file named
        `0`, and the guard refused a write to `<cwd>/0` — a path that does not exist and
        was never named, so the message gave no way to find the real problem."""
        command = (
            "cat > /tmp/scratch/t.sql <<'SQL'\n"
            "select relname from pg_class where n_live_tup > 0 order by 1;\n"
            "SQL\n"
            "ssh root@H 'psql' < /tmp/scratch/t.sql 2>&1 | tail -28"
        )
        self.assertEqual(["/tmp/scratch/t.sql"], write_targets(command, self.repo))

    def test_a_relative_redirect_is_resolved_where_the_shell_would(self):
        """`cd /tmp/x && printf > a.py` writes /tmp/x/a.py, not <repo>/a.py.

        It was resolved against the repository root regardless, so the command was
        refused as a write to a file it never touched.
        """
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            proc = self.run_hook(
                "pre-tool",
                {
                    "session_id": "s1",
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Bash",
                    "tool_input": {"command": f"cd {tmp} && printf x > a.py"},
                    "cwd": str(self.repo),
                },
                cwd=self.repo,
            )
            self.assertEqual(_verdict(proc)[0], "allow")


class TestAPackageNameIsNotAPath(PolicyCase):
    """`install` is a subcommand of nearly every package manager there is.

    The write scanner matched the verb anywhere in a line, so `pip install pdfminer.six`
    was read as `install` writing `pdfminer.six`, resolved against the working directory,
    and refused by the main-checkout rule as a write INTO the repository — for a package
    name that names no file at all. Every `pip`, `npm`, `cargo`, `go`, `apt` and `brew`
    install run from the main checkout was blocked that way, and `docker rm <container>`
    with it.

    Reported as #203 by a session that could not stand up a local PDF extractor and read
    seventy-two pages into the model context instead. The gate had been judging the target
    rather than the cwd since #37 — correctly — and was inventing the target.
    """

    def test_an_installer_writes_nothing_this_gate_can_name(self):
        for command in (
            "pip install pdfminer.six",
            "uv pip install requests",
            "npm install react",
            "cargo install ripgrep",
            "go install ./cmd/thing",
            "sudo apt-get install -y poppler-utils",
            "docker rm mycontainer",
            "npm rm left-pad",
        ):
            self.assertEqual([], write_targets(command, self.repo), command)

    def test_the_verb_still_counts_when_it_is_the_command(self):
        """The whole point of scanning these verbs is that `rm` is how a record disappears
        without a redirect. Dropping the false positives must not drop them."""
        for command, expected in (
            ("rm -rf build", "build"),
            ("sudo rm -rf /etc/thing", "/etc/thing"),
            ("cat list | xargs -0 rm -f junk", "junk"),
            ("make && rm -rf dist", "dist"),
            # A tab, not a space. An agent writing a multi-line command indents the
            # continuation, and `[ ]*` where the separator is followed by whitespace
            # silently dropped every tab-indented line.
            ("make\n\trm -rf dist", "dist"),
            ("FOO=1 rm doomed", "doomed"),
            ("cp src.txt dst.txt", "dst.txt"),
            ("install -m 755 tool /usr/local/bin/tool", "/usr/local/bin/tool"),
            ("truncate -s 0 log.txt", "log.txt"),
            # git is a wrapper, not a stranger: these name files in the working tree, and
            # the protected-state refusal reads exactly this list.
            ("git rm secrets.env", "secrets.env"),
            ("git mv a.py b.py", "b.py"),
        ):
            want = expected if expected.startswith("/") else str(self.repo / expected)
            self.assertIn(want, write_targets(command, self.repo), command)

    def test_an_operator_is_not_a_redirect(self):
        """Issue #205. `data @> '{}'` sent to psql was read as a redirect, and the board
        gate refused the call for "working on @" — a path nobody named, in a command that
        writes no file. Every language here has one of these."""
        for command in (
            "psql $DB -c 'select 1 from t where data @> b'",
            "psql -c 'select 1 from t where b <@ data'",
            "grep -o 'node->next' src/list.c",
            "node -e 'const f = (x) => x'",
            "psql -c 'select 1 where a <> b'",
        ):
            self.assertEqual([], write_targets(command, self.repo), command)

    def test_a_quote_escaped_inside_a_quoted_command_keeps_it_quoted(self):
        """A query sent to production through `ssh` quotes it twice, the inner quotes escaped:
        the span ended at the first `\"`, and `x > now()` was read as a write to `now`, so a
        session reading fuddy's database was asked for a card (reported on 1.73.0, live in
        2.11). A backslash outside quotes escapes too, as bash reads it."""
        for command in (
            "ssh host \"docker exec db psql -c \\\"SELECT 1 WHERE x > now() - interval '40 minutes'\\\"\"",
            'echo "a \\" > b"',
            "echo a \\> b",
        ):
            self.assertEqual([], write_targets(command, self.repo), command)
        for command, expected in (('echo \\"a > b', "b"), ("echo 'it'\\''s' > out.txt", "out.txt")):
            self.assertIn(str(self.repo / expected), write_targets(command, self.repo), command)

    def test_a_real_redirect_beside_an_operator_still_counts(self):
        """The fix must not cost the write. A query CAN be redirected into a file, and
        that file is exactly what the leases and the credential scan are about."""
        self.assertIn(
            str(self.repo / "rows.txt"),
            write_targets("psql -c \"select a->>'k' from t where b @> c\" > rows.txt", self.repo),
        )
        for command, expected in (
            ("cmd &> combined.log", "combined.log"),
            ("make 2> errors.txt", "errors.txt"),
        ):
            self.assertIn(str(self.repo / expected), write_targets(command, self.repo), command)

    def test_a_target_with_no_name_in_it_is_not_a_file(self):
        """`@` alone is what is left of an operator some scan read through, and the
        refusal that named it as the file this session was working on came from here."""
        self.assertEqual([], write_targets("rm -rf @", self.repo))

    def test_a_venv_in_the_scratchpad_is_not_the_repository(self):
        """End to end, from the main checkout, which is where the report came from."""
        with tempfile.TemporaryDirectory() as tmp:
            for command in (
                f"python3 -m venv {tmp}/pdfenv",
                f"{tmp}/pdfenv/bin/pip install pdfminer.six",
                f"python3 -m venv {tmp}/env && {tmp}/env/bin/pip install pdfminer.six",
            ):
                proc = self.run_hook(
                    "pre-tool",
                    {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                     "tool_input": {"command": command}, "cwd": str(self.repo)},
                    cwd=self.repo,
                )
                self.assertEqual(_verdict(proc)[0], "allow", f"{command} -> {_verdict(proc)[1]}")


class TestAnInPlaceEditIsReadFromSedsOwnArguments(PolicyCase):
    """`" -i" in segment` fired on any `-i` in a pipeline that ran sed anywhere, so
    `sed -n '1,20p' f | grep -in split` — a read — was refused in the main checkout, where
    it provisioned a worktree for every session that ran it."""

    def test_a_flag_of_the_next_program_is_not_seds(self):
        command = "sed -n '1,20p' README.md | grep -in seed"
        self.assertEqual([], write_targets(command, self.repo))
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.repo),
        })
        self.assertNotEqual("deny", _verdict(proc)[0], _verdict(proc)[1])
        self.assertFalse((self.repo / ".claude" / "worktrees").exists(), "a read provisioned a tree")

    def test_every_spelling_of_in_place_still_writes(self):
        for command, written in (
            ("sed -i 's/a/b/' notes.txt", ["notes.txt"]),
            ("sed -i '' 's/a/b/' notes.txt", ["notes.txt"]),
            ("sed -i.bak -e 's/a/b/' -e 's/c/d/' a.txt b.txt", ["a.txt", "b.txt"]),
            ("sed -ni 's/x/y/p' f.txt", ["f.txt"]),
            ("sed --in-place=.orig --expression='s/a/b/' g.txt", ["g.txt"]),
            ("sudo sed -i 's/a/b/' h.txt", ["h.txt"]),
        ):
            self.assertEqual([str(self.repo / name) for name in written],
                             write_targets(command, self.repo), command)


class TestAnInterpreterWritesOnlyWhereItRuns(PolicyCase):
    """`open('x', 'w')` anywhere in a command was a write, whatever program ran — so a
    search for it, a pull request body describing it, and a heredoc writing a script to
    /tmp each provisioned a worktree from the main checkout. #76, one rule over."""

    def test_text_about_an_open_is_not_one(self):
        for command in (
            "grep -rn \"open('config.json', 'w')\" src/",
            "gh pr create --title \"Atomic config writes\" "
            "--body \"Replaces open('config.json', 'w') with an atomic rename.\"",
            "git commit -m \"Replace open('config.json', 'w') with an atomic write\"",
            "cat > /tmp/gen.py <<'EOF'\nwith open('report.json', 'w') as f:\n    f.write('{}')\nEOF",
            "python3 tools/gen.py \"open('no.txt', 'w')\"",
        ):
            inside = [t for t in write_targets(command, self.repo) if t.startswith(str(self.repo))]
            self.assertEqual([], inside, command)
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "grep -rn \"open('config.json', 'w')\" ."},
            "cwd": str(self.repo),
        })
        self.assertNotEqual("deny", _verdict(proc)[0], _verdict(proc)[1])
        self.assertFalse((self.repo / ".claude" / "worktrees").exists(), "a search provisioned a tree")

    def test_code_an_interpreter_runs_still_writes(self):
        for command, written in (
            ("python3 -c \"open('out.txt','w').write('x')\"", "out.txt"),
            ("python3 - <<'EOF'\nopen('out2.txt', 'w').write('x')\nEOF", "out2.txt"),
            ("node -e \"require('fs').writeFileSync('out3.txt', 'x')\"", "out3.txt"),
            ("uv run python -c \"open('uv.txt','w')\"", "uv.txt"),
            ("echo \"open('piped.txt','w')\" | python3", "piped.txt"),
        ):
            self.assertIn(str(self.repo / written), write_targets(command, self.repo), command)


class TestTheScannerFollowsTheShellIntoEverySegment(PolicyCase):
    """A relative path means whatever the last `cd` says it means, everywhere.

    Two halves of `bash_write_targets` were not reading the `cd` the third half tracks. The
    interpreter scan ran against the whole line and the session's own directory, so
    `cd /tmp/scratch && python3 -c "open('out.txt','w')…"` was refused as a write to
    `<repo>/out.txt`. And `_CD` did not recognise a `cd` inside a subshell — which is the
    form this gate RECOMMENDS, in `strands_the_shell`: take the advice, and the relative
    paths inside the subshell were resolved against the repository root and refused. Both
    reported as #203.
    """

    def test_an_interpreter_writes_where_the_shell_is_standing(self):
        self.assertEqual(
            ["/tmp/scratch/out.txt"],
            write_targets(
                "cd /tmp/scratch && python3 -c \"open('out.txt','w').write('x')\"",
                self.repo,
            ),
        )

    def test_a_subshell_moves_the_commands_inside_it(self):
        for command, expected in (
            ("(cd /tmp/scratch && rm -rf work)", "/tmp/scratch/work"),
            ("( cd /tmp/scratch && cp a.txt b.txt )", "/tmp/scratch/b.txt"),
            ("(cd /tmp/scratch && python3 -c \"open('o.txt','w')\")", "/tmp/scratch/o.txt"),
        ):
            self.assertIn(expected, write_targets(command, self.repo), command)

    def test_a_home_relative_cd_is_expanded_rather_than_appended(self):
        """`here / "~/x"` is `<here>/~/x` and `.expanduser()` does not touch it, so the
        #37 rewrite of a home path into a repository one was still live in this half of
        the file long after the other half was fixed."""
        home = Path.home()
        self.assertEqual(
            [str(home / "scratch" / "junk")],
            write_targets("cd ~/scratch && rm -rf junk", self.repo),
        )

    def test_a_quoted_directory_is_still_a_directory(self):
        """`_CD` read the copy with quoted spans blanked, where `cd "/tmp/dir with space"`
        has no directory left — so the `cd` went unread and the write after it was judged
        in the checkout the command had just left. From the main checkout that refused a
        write into /tmp; from a worktree it let a write into the main checkout through."""
        with tempfile.TemporaryDirectory() as tmp:
            spaced = Path(tmp).resolve() / "dir with space"
            self.assertEqual(
                [str(spaced / "out.txt")],
                write_targets(f'cd "{spaced}" && echo hi > out.txt', self.repo),
            )
            proc = self.run_hook("pre-tool", {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": f'cd "{spaced}" && echo hi > out.txt'},
                "cwd": str(self.repo),
            }, cwd=self.repo)
            self.assertEqual("allow", _verdict(proc)[0], _verdict(proc)[1])

        mine = self.worktree("feat/mine")
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"(cd '{self.repo}' && echo hi > out.txt)"},
            "cwd": str(mine),
        }, cwd=mine)
        decision, reason = _verdict(proc)
        self.assertEqual("deny", decision, reason)
        self.assertIn("main checkout", reason)

    def test_an_absolute_write_is_still_read_where_it_points(self):
        """The `cd` tracking must not swallow the case it was added for."""
        self.assertIn(
            str(self.repo / ".claude" / "claude-bestpractice" / "config.json"),
            write_targets(
                "cd /tmp && python3 -c \"open('"
                + str(self.repo / '.claude' / 'claude-bestpractice' / 'config.json')
                + "','w')\"",
                self.repo,
            ),
        )


class TestAPathAVariableHoldsIsWhereItPoints(PolicyCase):
    """Issue #244. `SP=/tmp/…/scratchpad; …; sed -i … $SP/shot_tiles.py`, run from `backend/`,
    was refused by the board gate as a write to `backend/$SP/shot_tiles.py`: the variable was
    joined to the working directory unexpanded, and a scratch file in /tmp became a file of
    the repository that nobody had named."""

    SCRATCH = "/tmp/scratchpad"

    def test_a_variable_the_line_set_is_expanded(self):
        for command, written in (
            (f"SP={self.SCRATCH}; sed -i 's/a/b/' $SP/shot_tiles.py", "shot_tiles.py"),
            (f"export SP={self.SCRATCH} && sed -i 's/a/b/' ${{SP}}/x.py", "x.py"),
            (f"SP={self.SCRATCH}\nsed -i 's/a/b/' \"$SP/x.py\"", "x.py"),
            (f"SP={self.SCRATCH}; cp src/app.py $SP/copy.py", "copy.py"),
            (f"SP={self.SCRATCH}; echo x > $SP/out.log", "out.log"),
            (f"SP={self.SCRATCH}; cd $SP && sed -i 's/a/b/' x.py", "x.py"),
            (f"SP={self.SCRATCH}; python3 -c \"open('$SP/o.txt','w')\"", "o.txt"),
        ):
            with self.subTest(command=command):
                self.assertEqual([f"{self.SCRATCH}/{written}"],
                                 write_targets(command, self.repo / "backend"))

    def test_one_it_did_not_set_is_no_path_of_this_repository(self):
        """Its value is whatever the shell has, and joining it to the working directory is
        the one reading that is certainly wrong."""
        for command in (
            "sed -i 's/a/b/' $UNSET/x.py",
            # Set in front of the command, it is that command's environment: the shell
            # expands `$SP` on this line before the assignment takes effect.
            f"SP={self.SCRATCH} sed -i 's/a/b/' $SP/x.py",
            "SP=$(mktemp -d); sed -i 's/a/b/' $SP/x.py",
            f"SP={self.SCRATCH}; SP=`mktemp -d`; sed -i 's/a/b/' $SP/x.py",
            "sed -i 's/a/b/' ${SP:-/tmp}/x.py",
            "rm -rf $UNSET/build",
        ):
            with self.subTest(command=command):
                self.assertEqual([], write_targets(command, self.repo / "backend"))

    def test_a_variable_that_points_into_the_repository_still_does(self):
        for command in ("D=src; sed -i 's/a/b/' $D/app.py", "sed -i 's/a/b/' $PWD/src/app.py",
                        "D=src; cp /tmp/app.py $D/app.py"):
            with self.subTest(command=command):
                self.assertEqual([str(self.repo / "src" / "app.py")],
                                 write_targets(command, self.repo))

    def test_the_source_of_a_copy_is_not_its_destination(self):
        """`cp a $SP/b` stopped reading at `$`, and the source was taken for the target."""
        self.assertEqual([], write_targets("cp src/app.py $UNSET/b.py", self.repo))


class TestGitItselfReachesIntoOtherTrees(PolicyCase):
    """`reset --hard` names no file, so every rule keyed on paths saw nothing at all.

    Reported as the incident that made worktree-first a rule in the first place:
    `git -C <other> reset --hard` discards a sibling session's uncommitted work,
    `clean -fd` deletes it outright, and `checkout`/`switch` move a HEAD that session is
    standing on. Nothing appears in a diff, and no lease covers it — a lease is about a
    file somebody is holding, and none of these are about a file.

    Three ways to point git at a tree, all of them explicit, which is the only reason this
    is worth doing statically: `-C <path>`, `--work-tree <path>`, and the directory the
    command runs in, which the `cd` tracking already resolves.
    """

    def bash(self, cwd, command) -> tuple[str, str]:
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": command},
                "cwd": str(cwd),
            },
            cwd=cwd,
        )
        return _verdict(proc)

    def test_every_way_of_naming_another_tree_is_refused(self):
        mine = self.worktree("feat/mine")
        theirs = self.worktree("feat/theirs")
        for command in (
            f"git -C {self.repo} reset --hard HEAD~1",
            f"git -C {self.repo} checkout -b feat/x",
            f"git -C {self.repo} stash",
            f"git -C {self.repo} clean -fd",
            f"cd {self.repo} && git reset --hard",
            f"git --work-tree={self.repo} checkout .",
            f"git -C {theirs} switch main",
            f"git worktree remove {theirs}",
        ):
            decision, reason = self.bash(mine, command)
            self.assertEqual(decision, "deny", f"{command} -> {reason}")

    def provisioned_for_another(self) -> Path:
        """A tree this plugin provisioned for a live sibling: inside the main checkout, under
        `.claude/worktrees/`, which `.git/info/exclude` hides there."""
        from claude_bestpractice import sessions, worktree

        from helpers import session_record_for

        worktree.hide(self.ctx())
        tree = self.repo / ".claude" / "worktrees" / "work-theirs"
        git(["worktree", "add", "-q", "-b", "feat/theirs", str(tree)], self.repo)
        sessions.register(self.ctx(), session_record_for(self.ctx(tree), "other-session"))
        return tree

    def test_a_siblings_provisioned_tree_is_theirs_too(self):
        """Walked from the main checkout first, every path in a tree this plugin provisions is
        an ignored file of the main checkout, so the guard stood down for exactly the trees it
        makes: a reset, a clean, a write and a forced removal of a live sibling's tree all went
        through. Measured against 2.3.0."""
        mine = self.worktree("feat/mine", occupant="")
        theirs = self.provisioned_for_another()
        for command in (f"git -C {theirs} reset --hard HEAD", f"git -C {theirs} clean -fdx",
                        f"git -C {self.repo} worktree remove --force {theirs}"):
            decision, reason = self.bash(mine, command)
            self.assertEqual("deny", decision, f"{command} -> {reason}")
            self.assertIn("another session", reason, command)
        decision, reason = _verdict(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(theirs / "a.py"), "content": "x = 1\n"},
            "cwd": str(mine),
        }, cwd=mine))
        self.assertEqual("deny", decision, reason)

    def test_asking_where_the_other_sessions_are_is_not_reaching_into_them(self):
        """`git worktree list` is `git status` for worktrees: it reads and returns.

        `worktree` went into the verb set whole, for `remove`, so the cheapest way to find
        out what else is running came back refused as a command that discards uncommitted
        work — citing reset, clean and stash, none of which it was. In the product whose
        premise is that several sessions ARE running, that was the one question you could
        not ask from anywhere but the tree you were standing in.
        """
        mine = self.worktree("feat/mine")
        for command in (
            f"git -C {self.repo} worktree list --porcelain",
            # A subshell reads there and leaves this shell where it is, which is the form
            # the stranding refusal names — so the question stays askable from anywhere.
            f"(cd {self.repo} && git worktree list)",
        ):
            decision, reason = self.bash(mine, command)
            self.assertEqual(decision, "allow", f"{command} -> {reason}")

    def test_the_main_checkout_can_be_brought_up_to_the_trunk(self):
        """Nobody stands in the main checkout, so nothing else will ever update it, and one
        left behind the trunk turned suites red on code nobody present wrote (decision
        0018). A fast-forward makes no commit, and git refuses it rather than overwrite
        anything uncommitted. The subshell is the form the stranding refusal recommends,
        and was refused by this rule as soon as it was taken (decision 0017)."""
        add_origin(self.repo, self.tmp)  # `origin/main` is the trunk only where there is one
        mine = self.worktree("feat/mine")
        for command in (
            f"git -C {self.repo} pull --ff-only",
            f"git -C {self.repo} merge --ff-only origin/main",
            f"(cd {self.repo} && git pull --ff-only)",
        ):
            decision, reason = self.bash(mine, command)
            self.assertEqual("allow", decision, f"{command} -> {reason}")

    def test_but_nothing_that_can_merge_and_no_siblings_tree(self):
        mine = self.worktree("feat/mine")
        theirs = self.worktree("feat/theirs")
        for command in (
            f"git -C {self.repo} pull",
            f"(cd {self.repo} && git pull)",
            f"git -C {self.repo} pull --ff-only --rebase",
            f"git -C {theirs} pull --ff-only",
        ):
            decision, reason = self.bash(mine, command)
            self.assertEqual("deny", decision, f"{command} -> {reason}")

    def test_a_tree_verb_spelled_to_read_is_a_read(self):
        """`git -C <main> stash list` came back as a command that discards uncommitted
        work, and so did every other way to look without changing anything."""
        mine = self.worktree("feat/mine")
        for command in (
            f"git -C {self.repo} stash list",
            f"git -C {self.repo} stash show -p",
            f"git -C {self.repo} clean -nd",
            f"git -C {self.repo} apply --check fix.patch",
        ):
            decision, reason = self.bash(mine, command)
            self.assertEqual("allow", decision, f"{command} -> {reason}")

    def test_a_refusal_never_recommends_what_the_next_rule_refuses(self):
        """`cd <main> && git checkout …` was told to run it as `(cd <main> && ...)`, which
        this rule refused the moment it was taken. The rule that refuses the subshell now
        speaks first, and for the main checkout it names the update that is allowed."""
        mine = self.worktree("feat/mine")
        decision, reason = self.bash(mine, f"cd {self.repo} && git checkout -b feat/x")
        self.assertEqual("deny", decision, reason)
        self.assertNotIn("(cd", reason)
        self.assertIn(f"git -C {self.repo} pull --ff-only", reason)

    def test_a_quoted_tree_is_still_the_tree(self):
        """Read off the text with quoted spans blanked, `-C "<a path with a space>"` came
        back as the word after it, and the command was judged in the session's own tree."""
        spaced = make_repo(self.tmp / "dir with space", "app")
        mine = self.tmp / "mine-of-spaced"
        git(["worktree", "add", "-q", "-b", "feat/mine", str(mine)], spaced)
        decision, reason = self.bash(mine, f'git -C "{spaced}" reset --hard')
        self.assertEqual("deny", decision, reason)
        self.assertIn("main checkout", reason)

    def test_a_cd_into_the_shared_checkout_is_refused_before_the_shell_is_stuck(self):
        """The step the founder took, and the one that cannot be taken back."""
        mine = self.worktree("feat/mine")
        decision, reason = self.bash(mine, f"cd {self.repo}")
        self.assertEqual(decision, "deny", reason)
        self.assertIn(str(self.repo), reason)

    def test_a_tree_nested_in_the_checkout_is_not_the_checkout(self):
        """Claude Code makes its worktrees in `.claude/worktrees/<name>`, inside the main
        checkout's directory. The step into a sibling one was refused as the shared checkout,
        and the harness runs the shell there (2.1.302); a directory of the checkout's own is
        still the checkout."""
        nested = self.repo / ".claude" / "worktrees"
        nested.mkdir(parents=True, exist_ok=True)
        mine, sibling = nested / "mine", nested / "sibling"
        for tree, branch in ((mine, "feat/mine"), (sibling, "feat/sibling")):
            git(["worktree", "add", "-q", "-b", branch, str(tree)], self.repo)
        (self.repo / "src").mkdir(exist_ok=True)
        for command, expected in ((f"cd {sibling}", "allow"), (f"cd {sibling}/src", "allow"),
                                  (f"cd {self.repo}", "deny"), (f"cd {self.repo}/src", "deny")):
            with self.subTest(command=command):
                decision, reason = self.bash(mine, command)
                self.assertEqual(expected, decision, reason)

    def test_a_cd_that_comes_back_is_not_stranding(self):
        """What is judged is where the shell ENDS UP, not that a `cd` appeared."""
        mine = self.worktree("feat/mine")
        decision, reason = self.bash(mine, f"cd {self.repo} && cd {mine} && git status")
        self.assertEqual(decision, "allow", reason)

    def test_leaving_the_repository_altogether_is_not_this_gate_s_business(self):
        """Claude Code's guard fires on the protected CHECKOUT, not on everywhere else —
        read out of the binary: a directory inside no protected root is not escaped. A
        refusal here would be this plugin inventing a rule the harness does not have."""
        mine = self.worktree("feat/mine")
        decision, reason = self.bash(mine, "cd /tmp && ls")
        self.assertEqual(decision, "allow", reason)

    def test_a_cd_with_nowhere_named_is_not_a_move_this_gate_can_judge(self):
        """`cd` on its own goes to $HOME and `cd -` to wherever the shell was last. Both
        arrive here as a `cd` with no target, and this gate runs inside a fail-closed
        hook — so the answer has to be "nothing learned", not an index error that refuses
        every command in the session."""
        mine = self.worktree("feat/mine")
        for command in ("cd && ls", "cd - && ls"):
            proc = self.run_hook("pre-tool", {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": command}, "cwd": str(mine),
            }, cwd=mine)
            # The return code, not only the verdict: `_verdict` reads a crash as "allow",
            # so a test that asked only for the decision could not tell this gate working
            # from this gate raising inside a fail-closed hook.
            self.assertEqual(0, proc.returncode, proc.stderr)
            self.assertEqual("allow", _verdict(proc)[0], command)

    def test_a_read_that_would_strand_the_shell_is_refused_and_says_how(self):
        """`cd {main} && git worktree list` reads nothing it should not — and leaves the
        shell in the shared checkout, where Claude Code refuses every later Bash call
        including the `cd` back (#174). The read is not the problem; the step is."""
        mine = self.worktree("feat/mine")
        decision, reason = self.bash(mine, f"cd {self.repo} && git worktree list")
        self.assertEqual(decision, "deny", reason)
        self.assertIn("(cd", reason, "the refusal did not name a form that works")

    def test_a_read_in_front_of_a_write_does_not_carry_it(self):
        """The exemption is for the segment it matched, never for the line."""
        mine = self.worktree("feat/mine")
        decision, _ = self.bash(
            mine, f"cd {self.repo} && git worktree list && git reset --hard HEAD~1")
        self.assertEqual(decision, "deny")

    def test_the_same_commands_are_free_in_our_own_tree(self):
        """A rule that fires on the founder's own work is one they switch off."""
        mine = self.worktree("feat/mine")
        for command in (
            "git reset --hard HEAD~1",
            "git clean -fd",
            f"git -C {mine} stash",
            "git status",
            "git log --oneline -5",
            "git fetch origin",
        ):
            self.assertEqual(self.bash(mine, command)[0], "allow", command)

    def test_it_does_not_block_the_command_that_fixes_a_violation(self):
        """`git switch -c` resolves the trunk rule and `git worktree add` resolves the
        worktree rule. A gate that refuses the fix for its own complaint is a trap, so
        these targets are kept out of the path rules entirely rather than exempted."""
        self.assertEqual(self.bash(self.repo, "git switch -c feat/new")[0], "allow")
        target = self.repo.parent / "wt-brand-new"
        self.assertEqual(
            self.bash(self.repo, f"git worktree add -b feat/brand-new {target}")[0], "allow"
        )

    def test_a_git_command_outside_every_working_tree_is_not_ours_to_judge(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            mine = self.worktree("feat/mine")
            self.assertEqual(
                self.bash(mine, f"cd {tmp} && git init -q r && cd r && git reset --hard")[0],
                "allow",
            )

    def test_an_interpreter_writing_a_literal_path_is_caught(self):
        """Not a general defence and not claimed as one: an interpreter is not statically
        analysable, and anything computed still gets through. This matches the literal
        one-liner form, which is the shape that actually reaches around a path rule."""
        mine = self.worktree("feat/mine")
        target = self.repo / "a.py"
        for command in (
            f"""node -e "require('fs').writeFileSync('{target}','x')" """,
            f"""python3 -c "open('{target}','w').write('x')" """,
        ):
            self.assertEqual(self.bash(mine, command)[0], "deny", command)

    def test_and_the_same_interpreter_write_outside_is_allowed(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            mine = self.worktree("feat/mine")
            command = f"""python3 -c "open('{Path(tmp) / 'x.txt'}','w').write('x')" """
            self.assertEqual(self.bash(mine, command)[0], "allow")


class TestTreesTheSweepCannotClearAreNamed(PolicyCase):
    """The sweep is built out of commands that refuse: `git worktree remove` without
    `--force` will not touch a tree with modifications. That is correct, and it is also how
    eight trees accumulate — the plugin will not delete the work and nothing named it
    either (#123)."""

    def provisioned(self, session: str, task: str):
        from claude_bestpractice import hookio, worktree

        return worktree.provision(self.ctx(), task, hookio.compose_session_id(session, str(self.repo)))

    def test_a_tree_holding_uncommitted_work_is_named(self):
        from claude_bestpractice import worktree

        tree = self.provisioned("dead", "a task nobody finished")
        (tree / "wip.py").write_text("x = 1\n", encoding="utf-8")
        self.assertEqual([str(tree)], worktree.stranded(self.ctx()))

    def test_a_clean_tree_is_not_named_because_the_sweep_takes_it(self):
        from claude_bestpractice import worktree

        self.provisioned("dead", "a task where nothing happened")
        self.assertEqual([], worktree.stranded(self.ctx()))

    def test_a_tree_somebody_is_standing_in_is_not_named(self):
        from claude_bestpractice import hookio, sessions, worktree

        tree = self.provisioned("alive", "a task in progress")
        (tree / "wip.py").write_text("x = 1\n", encoding="utf-8")
        sessions.register(self.ctx(), self.session_record(
            hookio.compose_session_id("alive", str(self.repo))))
        self.assertEqual([], worktree.stranded(self.ctx()))

    def test_the_board_says_it_and_never_discards_anything(self):
        tree = self.provisioned("dead", "a task nobody finished")
        (tree / "wip.py").write_text("x = 1\n", encoding="utf-8")
        proc = self.run_hook("session-start", {"session_id": "fresh", "hook_event_name": "SessionStart"})
        context = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("ABANDONED WORKTREES", context)
        self.assertIn("Ask the founder before discarding", context)
        self.assertTrue((tree / "wip.py").exists(), "the report must never delete the work")


class TestWorktreeNamesAndCleanup(PolicyCase):
    """Three findings from a real run, all of them about what provisioning leaves behind."""

    def test_a_slug_is_always_ascii(self):
        """`str.isalnum()` is true for Cyrillic, so a Russian prompt produced a Cyrillic
        directory AND a Cyrillic branch. Git takes both, and then the branch reaches the
        remote on the first push, `git worktree list` prints it octal-escaped, and macOS
        normalises the directory name differently from Linux."""
        from claude_bestpractice import worktree

        for text in ("почини парсер штрихкодов", "🚀🎉", "日本語のみ", "ok fine"):
            self.assertTrue(worktree.slugify(text).isascii(), text)

    def test_cyrillic_is_transliterated_rather_than_dropped(self):
        """A branch called `work` says nothing, and this founder writes Russian prompts."""
        from claude_bestpractice import worktree

        self.assertEqual(
            worktree.slugify("почини парсер штрихкодов"), "pochini-parser-shtrikhkodov"
        )

    def test_a_script_with_no_transliteration_falls_back(self):
        from claude_bestpractice import worktree

        self.assertEqual(worktree.slugify("日本語のみ"), "work")
        self.assertEqual(worktree.slugify(""), "work")

    def test_hostile_input_cannot_escape_the_name(self):
        from claude_bestpractice import worktree

        self.assertEqual(worktree.slugify("../../../../tmp/pwned"), "tmp-pwned")
        self.assertEqual(worktree.slugify(".git/config"), "git-config")
        self.assertEqual(worktree.slugify("--force"), "force")

    def test_the_branch_type_follows_the_instruction(self):
        """Every branch was `feat/` whatever the session was asked to do — a convention
        this plugin imposed rather than followed. Russian included, because that is what
        this founder types, and understanding only English would label all of it `feat`."""
        from claude_bestpractice import worktree

        for task, expected in (
            ("почини парсер штрихкодов", "fix"),
            ("fix the barcode parser", "fix"),
            ("добавь csv экспорт", "feat"),
            ("add csv export", "feat"),
            ("отрефактори модуль оплаты", "refactor"),
            ("обнови readme", "docs"),
            ("напиши тесты", "test"),
            ("ускорь запрос", "perf"),
            ("", "feat"),
        ):
            self.assertEqual(worktree.branch_type(task), expected, task)

    def test_both_languages_agree_on_the_type(self):
        """Every type held in both languages except `docs`, which fired only in Russian.

        `документ` is a prefix and catches документацию/задокументируй; the English side
        wanted `doc ` with a trailing space, which cannot match `document`,
        `documentation` or `documented` — the actual words an English prompt uses, so an
        English documentation task landed on `feat/`. Reported as issue #35 with these
        pairs measured.
        """
        from claude_bestpractice import worktree

        for russian, english in (
            ("напиши документацию к API", "document the public API"),
            ("задокументируй модуль", "write documentation for the module"),
            ("обнови README", "update the README"),
            ("почини падающий тест", "fix the failing test"),
            ("добавь тесты на парсер", "add tests for the parser"),
            ("обнови зависимости", "bump the dependencies"),
            ("ускорь запрос к базе", "speed up the database query"),
            ("удали мёртвый код", "remove the dead code"),
        ):
            self.assertEqual(
                worktree.branch_type(russian), worktree.branch_type(english),
                f"{russian!r} and {english!r} disagree",
            )

    def test_the_provisioned_branch_carries_that_type(self):
        from claude_bestpractice import worktree

        worktree.provision(self.ctx(), "почини парсер", "s1")
        branches = git(["branch", "--format=%(refname:short)"], self.repo)
        self.assertIn("fix/pochini-parser-", branches)

    def test_two_sessions_never_share_a_tree(self):
        """The last remaining path to the failure this whole subsystem exists to prevent.

        Two sessions with no recorded prompt both slugged to `work`, and two given the same
        instruction both slugged the same — and `provision` returns an existing directory,
        so the second would have been sent into the first one's tree BY THE GATE. Reported
        as a naming nit; it is the silent overwrite, arrived at from the other side.
        """
        from claude_bestpractice import worktree

        self.assertNotEqual(worktree.session_slug("", "A"), worktree.session_slug("", "B"))
        self.assertNotEqual(
            worktree.session_slug("add csv export", "A"),
            worktree.session_slug("add csv export", "B"),
        )

    def test_the_same_session_keeps_its_tree(self):
        from claude_bestpractice import worktree

        self.assertEqual(worktree.session_slug("add csv", "A"), worktree.session_slug("add csv", "A"))

    def test_an_abandoned_empty_tree_is_reaped(self):
        """One per task phrasing, left behind even when the refusal was the only thing that
        ever happened — nine on one repository in a single run. The plugin made them
        unasked, so removing them is the plugin's job too."""
        from claude_bestpractice import worktree

        ctx = self.ctx()
        made = worktree.provision(ctx, "abandoned work", "dead-session")
        self.assertTrue(made.is_dir())

        removed = worktree.reap_unused(ctx, live=set())
        self.assertEqual(removed, [str(made)])
        self.assertFalse(made.is_dir())
        self.assertNotIn("feat/abandoned-work", git(["branch", "--format=%(refname:short)"], self.repo))

    def test_a_tree_holding_work_is_never_reaped(self):
        """Built out of commands that refuse — `git worktree remove` without `--force` and
        `git branch -d` — so the safety is git's, not a condition of ours."""
        from claude_bestpractice import worktree

        ctx = self.ctx()
        made = worktree.provision(ctx, "real work", "dead-session")
        (made / "newfile.py").write_text("y = 2\n", encoding="utf-8")

        self.assertEqual(worktree.reap_unused(ctx, live=set()), [])
        self.assertTrue(made.is_dir())

    def test_a_tree_over_commits_on_no_branch_is_never_reaped(self):
        """`git worktree remove` refuses a modified or untracked file and says nothing about a
        detached HEAD: its commits are on no branch, so the clean tree over them went, and
        they with it, under a line saying nothing committed was gone."""
        from claude_bestpractice import worktree

        ctx = self.ctx()
        made = worktree.provision(ctx, "detached work", "dead-session")
        git(["checkout", "-q", "--detach"], made)
        (made / "kept.py").write_text("y = 2\n", encoding="utf-8")
        git(["add", "-A"], made)
        git(["commit", "-qm", "work on no branch"], made)
        commit = git(["rev-parse", "HEAD"], made).strip()

        self.assertEqual(worktree.reap_unused(ctx, live=set()), [])
        self.assertTrue(made.is_dir())
        self.assertEqual(commit, git(["rev-parse", "HEAD"], made).strip())

    def test_a_detached_tree_standing_on_the_trunk_is_reaped_as_before(self):
        from claude_bestpractice import worktree

        ctx = self.ctx()
        made = worktree.provision(ctx, "detached nothing", "dead-session")
        git(["checkout", "-q", "--detach"], made)

        self.assertEqual(worktree.reap_unused(ctx, live=set()), [str(made)])

    def test_a_live_session_keeps_its_tree(self):
        from claude_bestpractice import worktree

        ctx = self.ctx()
        made = worktree.provision(ctx, "in progress", "alive")
        self.assertEqual(worktree.reap_unused(ctx, live={"alive"}), [])
        self.assertTrue(made.is_dir())

    def test_the_sweep_is_announced_on_the_board(self):
        """Deleting directories is the only destructive thing this plugin does on its own
        initiative, and it was the only one it did not report — while it announces every
        worktree it creates. Reported from a real run: six trees became five, silently.

        To someone returning to a tree they had committed in, a directory that is simply
        gone reads as lost work.
        """
        from claude_bestpractice import worktree

        worktree.provision(self.ctx(), "abandoned", "dead-session")
        proc = self.run_hook(
            "session-start",
            {"session_id": "fresh", "hook_event_name": "SessionStart", "cwd": str(self.repo)},
            cwd=self.repo,
        )
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("removed 1 unused worktree", body)
        self.assertIn("nothing committed is gone", body)
        # Said as it is true: the branch of this very tree was merged and went with it.
        self.assertNotIn("branches are kept", body)
        self.assertIn("only where its work is already in the trunk", body)

    def test_it_says_nothing_when_it_swept_nothing(self):
        """Which is nearly every session, and the context budget is 400 tokens."""
        proc = self.run_hook(
            "session-start",
            {"session_id": "fresh", "hook_event_name": "SessionStart", "cwd": str(self.repo)},
            cwd=self.repo,
        )
        self.assertNotIn(
            "unused worktree", json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        )

    def test_it_never_touches_a_tree_it_did_not_make(self):
        """A worktree the founder created by hand is not this plugin's to remove."""
        from claude_bestpractice import worktree

        theirs = self.worktree("feat/by-hand")
        self.assertEqual(worktree.reap_unused(self.ctx(), live=set()), [])
        self.assertTrue(theirs.is_dir())


class TestTheTrunkIsProtected(PolicyCase):
    def test_the_trunk_is_refused_even_inside_a_worktree(self):
        """The worktree rule and the trunk rule are independent failures."""
        self.configure(require_worktree=False)
        decision, reason = self.decision()
        self.assertEqual(decision, "deny")
        self.assertIn("trunk", reason)
        self.assertIn("git switch -c", reason)

    def test_a_feature_branch_is_allowed(self):
        self.configure(require_worktree=False)
        git(["switch", "-qc", "feat/inline"], self.repo)
        self.assertEqual(self.decision()[0], "allow")

    def test_it_can_be_switched_off(self):
        self.configure(require_worktree=False, protect_trunk=False)
        self.assertEqual(self.decision()[0], "allow")


class TestTheCommandARefusalNamesRunsAsWritten(PolicyCase):
    """Decision 0020: a refusal's way out has to run on this machine. Paths went into those
    commands unquoted, so a repository under `…/final space ü/app` was told
    `cd …/final space ü/app/.claude/worktrees/…` — and bash answered "too many arguments"."""

    def named(self, reason: str, pattern: str) -> list[str]:
        """The words of the command the refusal names, split the way a shell splits them."""
        found = re.search(pattern, reason)
        self.assertIsNotNone(found, reason)
        return shlex.split(found.group(1))

    def say(self, prompt: str, where) -> None:
        self.run_hook("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": prompt,
            "cwd": str(where),
        }, cwd=where)

    def test_the_worktree_it_hands_over_can_be_entered(self):
        spaced = make_repo(self.tmp / "final space ü", "app")
        decision, reason = self.decision(spaced)
        self.assertEqual("deny", decision, reason)
        command = re.search(r"`(cd [^`]+)`", reason).group(1)
        proc = subprocess.run(["bash", "-c", command], cwd=str(spaced),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(0, proc.returncode, proc.stderr)

    def test_the_subshell_it_recommends_can_be_run(self):
        spaced = make_repo(self.tmp / "final space ü", "app")
        mine = self.tmp / "mine"
        git(["worktree", "add", "-q", "-b", "feat/mine", str(mine)], spaced)
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"cd '{spaced}'"}, "cwd": str(mine),
        }, cwd=mine)
        words = self.named(_verdict(proc)[1], r"`\((cd .+?) && \.\.\.\)`")
        self.assertEqual(["cd", str(spaced)], words)

    def test_the_branch_it_names_is_one_argument(self):
        self.configure(require_worktree=False)
        self.say("Fix the user's login redirect", self.repo)
        decision, reason = self.decision()
        self.assertEqual("deny", decision, reason)
        words = self.named(reason, r"(git switch -c [^\n]+)")
        self.assertEqual(["git", "switch", "-c", "feat/fix-the-user's-login"], words)

    def test_the_card_it_asks_for_names_the_file(self):
        mine = self.worktree("feat/mine", occupant="")
        self.say("Write up the parser notes", mine)
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(mine / "parser notes.md"), "content": "x\n"},
            "cwd": str(mine),
        }, cwd=mine)
        words = self.named(_verdict(proc)[1], r"(claude-bp-plan (?:add|update) [^\n]+)")
        self.assertEqual("parser notes.md", words[words.index("--paths") + 1])

    def test_the_paths_it_says_to_stage_are_the_paths(self):
        from claude_bestpractice import sessions

        from helpers import session_record_for

        self.write("src/my module.py", "x = 1\n")
        self.write("src/theirs.py", "y = 1\n")
        self.commit("both files exist")
        theirs = sid(self.repo, "theirs")
        sessions.register(self.ctx(), session_record_for(self.ctx(), theirs, pid=1))
        sessions.acquire_lease(self.ctx(), theirs, "src/theirs.py")
        self.write("src/my module.py", "x = 2\n")
        self.write("src/theirs.py", "y = 2\n")
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "git add -A"}, "cwd": str(self.repo),
        })
        words = self.named(_verdict(proc)[1], r"(git add -- [^\n]+)")
        self.assertEqual(["git", "add", "--", "src/my module.py"], words)

    def test_the_commands_around_removing_its_own_tree_run(self):
        from claude_bestpractice import worktree
        from claude_bestpractice.gitctx import resolve

        spaced = make_repo(self.tmp / "final space ü", "app")

        def remove(tree, where=spaced):
            return _verdict(self.run_hook("pre-tool", {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": f"git worktree remove '{tree}'"}, "cwd": str(where),
            }, cwd=where))[1]

        tree = worktree.provision(resolve(spaced), "tidy up", sid(spaced, "s1"))
        (tree / "untracked.txt").write_text("x\n", encoding="utf-8")
        words = self.named(remove(tree), r"\n  (git -C [^\n]+)")
        self.assertEqual(["git", "-C", str(tree)], words[:3])
        (tree / "untracked.txt").unlink()
        # From inside the tree, where the shell is left with the way out to take (#271).
        self.assertEqual(["cd", str(spaced)], self.named(remove(tree, tree), r"`(cd [^`]+)`"))


class TestAdoptability(PolicyCase):
    """A rule that makes the plugin impossible to adopt is a rule nobody adopts."""

    def test_a_repository_with_no_commits_is_left_alone(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / "fresh"
            fresh.mkdir()
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=str(fresh), check=True)
            proc = self.run_hook(
                "pre-tool",
                {
                    "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                    "tool_input": {"file_path": str(fresh / "a.py"), "content": "x = 1\n"},
                    "cwd": str(fresh),
                },
                cwd=fresh,
            )
            self.assertEqual(proc.returncode, 0)
            self.assertNotIn("deny", proc.stdout)

    def test_reads_are_never_blocked(self):
        """Blocking reads would stop the agent learning why it was blocked."""
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Read",
                "tool_input": {"file_path": str(self.repo / "a.py")},
            },
        )
        self.assertNotIn("deny", proc.stdout)

    def test_creating_the_worktree_is_not_itself_blocked(self):
        """The command that satisfies the rule must not be caught by the rule."""
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": "git worktree add -b feat/x ../wt-x"},
            },
        )
        self.assertNotIn("deny", proc.stdout)


class TestTrunkDetection(PolicyCase):
    def test_it_asks_the_repository_rather_than_guessing(self):
        """A default branch not called `main` is ordinary; guessing refuses real work."""
        from claude_bestpractice import gitctx

        git(["switch", "-qc", "delivery"], self.repo)
        git(["branch", "-M", "main", "old-main"], self.repo)
        self.assertNotEqual(gitctx.trunk(self.ctx()).name, "delivery")

    def test_an_unborn_branch_reports_no_history(self):
        """ctx.head used to echo the literal 'HEAD', so every history test read true."""
        import tempfile
        from pathlib import Path

        from claude_bestpractice import gitpolicy
        from claude_bestpractice.gitctx import resolve

        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / "fresh"
            fresh.mkdir()
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=str(fresh), check=True)
            ctx = resolve(fresh)
            self.assertEqual(ctx.head, "")
            self.assertFalse(gitpolicy.has_history(ctx))


if __name__ == "__main__":
    unittest.main()


class TestCommitMessages(PolicyCase):
    """The reader is not a reviewer. It is the next session running `git log`."""

    relax_git_policy = True

    def commit(self, command: str) -> tuple[str, str]:
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": command},
            },
        )
        return _verdict(proc)

    def test_a_message_describing_the_act_of_committing_is_refused(self):
        for message in ("wip", "fix", "update", "stuff", "cleanup"):
            with self.subTest(message=message):
                decision, reason = self.commit(f'git commit -m "{message}"')
                self.assertEqual(decision, "deny")
                self.assertIn("describes committing", reason)

    def test_a_message_that_says_almost_nothing_is_refused_too(self):
        """`.` and `x` are not in the junk list and must not slip through on that."""
        for message in (".", "x", "ok"):
            with self.subTest(message=message):
                self.assertEqual(self.commit(f'git commit -m "{message}"')[0], "deny")

    def test_combined_short_flags_are_parsed(self):
        """`-qm` is ordinary, and a naive `-m` pattern misses exactly the hurried commits."""
        self.assertEqual(self.commit('git commit -qm "wip"')[0], "deny")

    def test_a_conventional_message_is_allowed(self):
        decision, _ = self.commit(
            'git commit -m "feat(billing): charge in minor units to avoid float cents"'
        )
        self.assertEqual(decision, "allow")

    def a_conventional_history(self) -> None:
        """Make this repository one that plainly uses the convention."""
        for subject in ("feat(api): add the parser", "fix(api): reject an empty body",
                        "docs: say what the parser accepts"):
            self.write("noted.txt", subject)
            git(["add", "-A"], self.repo)
            git(["commit", "-qm", subject], self.repo)

    def test_a_prose_message_is_pointed_at_the_convention(self):
        """In a repository whose own log uses it. That is where the convention exists."""
        self.a_conventional_history()
        decision, reason = self.commit('git commit -m "made some changes to the thing"')
        self.assertEqual(decision, "deny")
        self.assertIn("conventional commit", reason)

    def test_the_subject_git_writes_for_a_merge_or_a_revert_is_its_own_convention(self):
        """Measured live: a session that took the trunk in, as this plugin orders, resolved
        the conflict and committed git's own `Merge origin/main into feat/…` — and was refused
        for it, then rewrote a merge commit as `chore(pricing): merge main …`. These subjects
        are the ones git and GitHub write; commitlint leaves them alone for the same reason,
        and `conventional()` already reads the log with `--no-merges`."""
        self.a_conventional_history()
        for subject in ("Merge origin/main into feat/apply-discount",
                        "Merge branch 'main' into feat/apply-discount",
                        "Merge remote-tracking branch 'origin/main' into feat/x",
                        "Merge pull request #12 from founder/feat-x",
                        'Revert "feat(api): add the parser"'):
            with self.subTest(subject=subject):
                self.assertEqual(self.commit(f"git commit -m {shlex.quote(subject)}")[0], "allow")
        self.assertEqual(self.commit('git commit -m "Merge some stuff together"')[0], "deny",
                         "only git's own shape, not any subject that starts with Merge")

    def test_a_repository_with_no_convention_is_not_given_one(self):
        """#215. A scratch repository with one prose commit was refused `git commit -m "add
        the parser"` over a convention nobody in it had ever used and nobody had asked for.

        A convention is a fact about a project, and the project writes it down in its own
        log. Everything else this gate asks — not empty, not "wip", long enough to say
        something — is about the message being readable at all, and still holds here.
        """
        decision, _ = self.commit('git commit -m "add the parser for the config file"')
        self.assertEqual(decision, "allow")
        self.assertEqual(self.commit('git commit -m "wip"')[0], "deny")

    def test_it_can_be_switched_off(self):
        self.configure(commit_conventions=False)
        self.assertEqual(self.commit('git commit -m "wip"')[0], "allow")

    def test_a_commit_without_m_is_not_second_guessed(self):
        """`git commit` opening an editor carries no message to judge."""
        self.assertEqual(self.commit("git commit")[0], "allow")

    def test_a_heredoc_message_is_judged_by_its_body(self):
        """How Claude Code writes every multi-line commit. The opener is not the subject.

        Found by running a real session under the plugin: `"$(cat <<'EOF'" is 13
        characters` refused the commit, and the `git add` chained before it went with it.
        """
        body = ("git add a.py && git commit -m \"$(cat <<'EOF'\n"
                "Add the \"multiply\" helper next to add_one\n\nCo-Authored-By: A <a@b.c>\nEOF\n)\"")
        self.assertEqual(self.commit(body)[0], "allow")
        self.assertEqual(self.commit("git commit -m \"$(cat <<'EOF'\nwip\nEOF\n)\"")[0], "deny")

    def test_the_message_is_read_the_way_the_shell_reads_it(self):
        """A pattern over the text stopped at the first quote: `Handle \\"quoted\\" …` was
        judged as `Handle \\` and `'Don'\\''t …'` as `Don` — refusals no rewording could
        satisfy — and a commit inside a heredoc being written to a script as a commit."""
        for command in (
            'git commit -m "Handle \\"quoted\\" fields in the CSV parser so exports round-trip"',
            "git commit -m 'Don'\\''t crash on empty input to the parser'",
            "cat > scripts/release.sh <<'EOF'\ngit commit -am \"Release\"\nEOF",
            'git commit --message "Explain the retry budget in the client"',
        ):
            with self.subTest(command=command):
                self.assertEqual(self.commit(command)[0], "allow")
        self.assertEqual(self.commit("git commit --message=wip")[0], "deny")

    def test_a_commit_in_a_script_being_written_is_not_being_run(self):
        """The heredoc body was still tokenised with the line, so an `&&` inside a script
        being written split out a `git commit -m "Release"` that nothing was running."""
        command = ("cat > scripts/release.sh <<'EOF'\n#!/bin/sh\nset -e\n"
                   "git add -A && git commit -m \"Release\"\nEOF")
        self.assertEqual("allow", self.commit(command)[0])

    def test_a_commit_on_a_line_of_its_own_is_still_judged(self):
        """Newlines are whitespace to the tokeniser, so a commit on the second line read as
        more arguments to the first command and its message was never judged."""
        self.assertEqual("deny", self.commit("git status\ngit commit -m wip")[0])
        self.assertEqual("deny", self.commit("git add -A\ngit commit -m wip")[0])

    def test_git_options_before_the_subcommand_do_not_hide_the_message(self):
        """`git -C <tree> commit -m …` is how a session commits in its tree from anywhere.
        Only the word straight after `git` was compared, so every such message went unread."""
        for command in (
            'git -C . commit -m "wip"',
            'git -c commit.gpgsign=false commit -qm "wip"',
            "git -C . commit -m \"$(cat <<'EOF'\nwip\nEOF\n)\"",
        ):
            with self.subTest(command=command):
                decision, reason = self.commit(command)
                self.assertEqual(decision, "deny")
                self.assertIn("describes committing", reason)
        self.assertEqual(
            self.commit('git -C . commit -m "Explain the retry budget in the client"')[0], "allow"
        )

    def test_a_message_the_shell_writes_is_not_judged_as_typed(self):
        """`"$MSG"` is a variable name; the message git receives is not on the line."""
        for command in ('git commit -m "$MSG"', 'git commit -m "`cat msg.txt`"'):
            with self.subTest(command=command):
                self.assertEqual(self.commit(command)[0], "allow")


class TestConflictMarkers(PolicyCase):
    relax_git_policy = True

    def test_writing_unresolved_markers_is_refused(self):
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {
                    "file_path": str(self.repo / "m.py"),
                    "content": "a\n<<<<<<< HEAD\nx\n=======\ny\n>>>>>>> other\n",
                },
            },
        )
        self.assertIn("conflict marker", proc.stdout)

    def test_ordinary_content_with_equals_signs_is_fine(self):
        from claude_bestpractice import gitpolicy

        self.assertEqual(gitpolicy.conflict_complaint("x = 1\nsep = '=' * 40\n"), "")


class TestTheGateDoesNotRefuseTheTreeItHandedOver(PolicyCase):
    """The gate refused the main checkout, provisioned a worktree, then refused that too.

    A closed loop with nowhere left to write. The second refusal even called it "another
    session's worktree" — a tree this plugin had created for this very session seconds
    earlier, so the block was both wrong and wrongly explained.

    `provisioned_for` already guarded the git verbs against exactly this (issue #37). The
    write path, which is what a founder actually hits, never got the same exemption.
    """

    def write_into(self, tree, name="pay.py"):
        """A write landing in `tree`, from a session still sitting in the main checkout."""
        return _verdict(self.run_hook(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {"file_path": str(tree / name), "content": "x = 1\n"},
                "cwd": str(self.repo),
            },
            cwd=self.repo,
        ))

    def test_writing_into_the_provisioned_worktree_is_allowed(self):
        self.assertEqual("deny", self.decision()[0], "the fixture proves nothing")
        handed = self.provisioned()
        self.assertIsNotNone(handed, "the refusal did not hand a worktree over")

        decision, reason = self.write_into(handed)
        self.assertNotEqual("deny", decision, reason)

    def test_a_sibling_session_tree_is_still_refused(self):
        """The exemption is for OUR tree, not for any worktree at all."""
        self.decision()
        theirs = self.worktree("feat/somebody-else")
        decision, reason = self.write_into(theirs)
        self.assertEqual("deny", decision)
        self.assertIn("another session", reason)

    def test_a_write_into_it_from_the_main_checkout_still_needs_a_card(self):
        """Relative to the main checkout, the handed tree lives under `.claude/`, which
        exempts the gate's own bookkeeping — so from there no write into it ever needed a
        card, while the same write with the hook in the tree was refused for want of one."""
        self.decision()
        handed = self.provisioned()
        self.run_hook("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit",
            "prompt": "Add the payment module and cover it with tests",
        })
        decision, reason = self.write_into(handed)
        self.assertEqual("deny", decision, reason)
        self.assertIn("working on pay.py", reason)
        self.assertNotEqual("deny", self.write_into(handed, ".claude/notes.md")[0],
                            "the tree's own bookkeeping lost its exemption")
        self.claim_a_task("s1", "pay.py")
        self.assertNotEqual("deny", self.write_into(handed)[0])


class TestEnteringAWorktreeIsNeverAQuestion(PolicyCase):
    """The founder was shown a permission prompt for the move this gate had just ordered.

    Refuse a write for not being in a worktree, then ask the human to authorise entering
    one. That is the plugin interrupting the founder with its own instruction, which is
    the thing the whole design exists to remove. A plugin manifest cannot ship permission
    rules, so the only way to pre-approve anything is a PreToolUse hook answering `allow`.
    """

    def raw_decision(self, tool_input: dict) -> str | None:
        """The decision as the harness sees it — None when the gate said nothing.

        `_verdict` cannot answer this: it reports silence AS "allow", which is right for
        the question it was written for ("was this refused?") and wrong for this one.
        Silence leaves the founder's normal permission flow in charge; an explicit allow
        ends it. The whole point of this rule is the difference between them.
        """
        proc = self.enter(tool_input)
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return None

    def enter(self, tool_input: dict):
        return (self.run_hook(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "EnterWorktree",
                "tool_input": tool_input,
                "cwd": str(self.repo),
            },
            cwd=self.repo,
        ))

    def test_entering_without_naming_a_path_is_approved(self):
        self.assertEqual("allow", self.raw_decision({}))

    def test_entering_the_tree_the_gate_handed_over_is_approved(self):
        self.decision()
        handed = self.provisioned()
        self.assertIsNotNone(handed)
        self.assertEqual("allow", self.raw_decision({"path": str(handed)}))

    def test_a_directory_outside_this_repository_is_left_to_the_founder(self):
        """Silence, not approval. Vouching for a directory this gate knows nothing about
        is not its to do, and the normal permission flow is the right owner of that call."""
        outside = self.tmp / "unrelated"
        outside.mkdir()
        self.assertIsNone(self.raw_decision({"path": str(outside)}))

    def test_the_hook_is_wired_to_see_the_call_at_all(self):
        """The rule above is dead code without this: the matcher decides what reaches us,
        and `EnterWorktree` was not in it, so the gate never had an opinion to give."""
        import json as _json
        import re as _re

        raw = (BIN.parent / "hooks" / "hooks.json").read_text(encoding="utf-8")
        stripped = _re.sub(r'"\$comment[^"]*"\s*:\s*(\[[^\]]*\]|"[^"]*"),?', "", raw, flags=_re.S)
        matchers = [
            m.get("matcher", "")
            for m in _json.loads(stripped)["hooks"]["PreToolUse"]
        ]
        self.assertTrue(any("EnterWorktree" in m for m in matchers), matchers)


class TestATreeNobodyIsInIsNotSomebodyElses(PolicyCase):
    """Issue #67. The guard asked "is this tree mine", and refused every answer but yes.

    A worktree made by hand — which is what this project's own convention tells people to
    do — is never in the provisioned registry, so it was a stranger forever. The session
    that owned the branch could not run a git command in the branch's tree, ran the suite
    in a throwaway clone instead, and was then refused the merge for having no observed
    run: each gate's exit blocked by the other, with no legitimate move left.
    """

    def bash(self, from_tree, command: str) -> tuple[str, str]:
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
             "tool_input": {"command": command}, "cwd": str(from_tree)},
            cwd=from_tree,
        )
        return _verdict(proc)

    def test_a_git_command_in_an_empty_worktree_is_allowed(self):
        add_origin(self.repo, self.tmp)  # `origin/main` is the trunk only where there is one
        empty = self.worktree("feat/nobody-home", occupant="")
        decision, reason = self.bash(self.repo, f"git -C {empty} merge origin/main")
        self.assertEqual("allow", decision, reason)

    def test_the_same_tree_is_refused_once_a_session_stands_in_it(self):
        """The exemption is occupancy, not tree identity — so it has to reverse."""
        theirs = self.worktree("feat/somebody-home")
        decision, reason = self.bash(self.repo, f"git -C {theirs} merge origin/main")
        self.assertEqual("deny", decision, reason)

    def test_the_main_checkout_stays_guarded_with_nobody_in_it(self):
        """Under this gate nobody is supposed to be in it, so occupancy would exempt it
        permanently — and its tracked files belong to every branch, not to an occupant."""
        mine = self.worktree("feat/mine")
        decision, reason = self.bash(mine, f"git -C {self.repo} reset --hard")
        self.assertEqual("deny", decision, reason)


class TestAPathGitCannotCarryHasNoOtherTree(PolicyCase):
    """Issue #68. "Make the change in your own tree and merge it" is not a remedy for a
    file git ignores: it does not exist in the other tree and no commit will carry it.

    Both exits led back to each other — the worktree refused the write, the main checkout
    refused the session — and a rotated production SSH key stayed on disk because of it.
    """

    def write_from(self, session_root, target_file) -> tuple[str, str]:
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
             "tool_input": {"command": f"rm -f {target_file}"}, "cwd": str(session_root)},
            cwd=session_root,
        )
        return _verdict(proc)

    def test_an_ignored_file_in_the_main_checkout_can_be_removed(self):
        (self.repo / ".gitignore").write_text(".secrets/\n", encoding="utf-8")
        secrets = self.repo / ".secrets"
        secrets.mkdir()
        key = secrets / "prod_key"
        key.write_text("retired\n", encoding="utf-8")

        mine = self.worktree("feat/rotate-key")
        decision, reason = self.write_from(mine, key)
        self.assertEqual("allow", decision, reason)

    def test_a_tracked_file_in_the_main_checkout_is_still_refused(self):
        """The distinction is IGNORED, not merely untracked — getting it wrong in the
        loose direction would have opened every write into another tree."""
        mine = self.worktree("feat/mine")
        decision, reason = self.write_from(mine, self.repo / "README.md")
        self.assertEqual("deny", decision, reason)

    def test_a_new_file_is_not_uncarryable_merely_by_being_absent(self):
        """A file git would happily track is carryable the ordinary way: write it in your
        own tree, commit, merge. Only a path git is told to ignore has no other tree."""
        mine = self.worktree("feat/mine")
        decision, reason = self.write_from(mine, self.repo / "brand-new.py")
        self.assertEqual("deny", decision, reason)


class TestAnIgnoredPathHasNowhereElseToGo(PolicyCase):
    """Issue #68, reopened. The first fix reached only the cross-tree rule, so a session
    standing IN the main checkout met the require_worktree rule instead and hit the same
    dead end — with the same remedy it could not follow.

    Both rules end in "make the change somewhere else and merge it". For a file no commit
    will ever carry there is nowhere else and no merge. The retired production key the
    session was trying to delete was still on disk when the founder gave up on it.
    """

    def rm(self, target) -> tuple[str, str]:
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
             "tool_input": {"command": f"rm -f {target}"}, "cwd": str(self.repo)},
            cwd=self.repo,
        )
        return _verdict(proc)

    def secret(self):
        (self.repo / ".gitignore").write_text(".secrets/\n", encoding="utf-8")
        git(["add", ".gitignore"], self.repo)
        git(["commit", "-qm", "ignore secrets"], self.repo)
        (self.repo / ".secrets").mkdir(exist_ok=True)
        key = self.repo / ".secrets" / "prod_key"
        key.write_text("retired\n", encoding="utf-8")
        return key

    def test_the_main_checkout_may_delete_its_own_ignored_file(self):
        decision, reason = self.rm(self.secret())
        self.assertEqual("allow", decision, reason)

    def test_the_refusal_does_not_provision_a_worktree_nobody_can_use(self):
        """Three accumulated over one task and were removed by hand."""
        self.secret()
        before = {p.name for p in self.repo.parent.iterdir()}
        self.rm(self.repo / ".secrets" / "prod_key")
        self.assertEqual(before, {p.name for p in self.repo.parent.iterdir()})

    def test_a_tracked_file_in_the_main_checkout_is_still_refused(self):
        decision, reason = self.rm(self.repo / "README.md")
        self.assertEqual("deny", decision, reason)
        self.assertIn("main checkout", reason)

    def test_an_ignored_directory_that_is_not_there_yet_is_ignored_too(self):
        """A `build/` rule matches only what git can see is a directory, and an absent one
        is not — so `rm -rf build` was refused, with a worktree provisioned for nothing."""
        (self.repo / ".gitignore").write_text("build/\n", encoding="utf-8")
        git(["add", ".gitignore"], self.repo)
        git(["commit", "-qm", "ignore builds"], self.repo)
        decision, reason = self.rm(self.repo / "build")
        self.assertEqual("allow", decision, reason)
        self.assertFalse((self.repo / ".claude" / "worktrees").exists(), "provisioned for nothing")


class TestTheRuleArrivesBeforeTheRefusal(PolicyCase):
    """Issue #81. `EnterWorktree` refuses to act on its own judgement — its description
    says to use it ONLY when instructed by the user or by project instructions, and never
    when "worktree" is absent from them. The plugin's requirement lived only in the
    pre-tool refusal, which arrives after a write is blocked and does not persist. So the
    agent asked the founder, or edited the main checkout and was refused again: forty-two
    refusals across four transcripts of one day.
    """

    def board(self) -> str:
        proc = self.run_hook(
            "session-start", {"session_id": "s1", "hook_event_name": "SessionStart"},
        )
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_the_main_checkout_is_told_the_rule_at_the_start(self):
        body = self.board()
        self.assertIn("EnterWorktree", body, "the tool's own gate needs it named")
        self.assertIn("do not ask the founder", body)

    def test_a_session_already_in_a_worktree_is_told_nothing(self):
        """Empty in the steady state, or it is a permanent tax on the context budget."""
        tree = self.worktree("feat/mine", occupant="")
        proc = self.run_hook(
            "session-start", {"session_id": "s1", "hook_event_name": "SessionStart"},
            cwd=tree,
        )
        self.assertNotIn("EnterWorktree", json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])

    def test_one_session_gets_one_tree_however_the_task_changes(self):
        """The name is derived from the task statement, and that is re-captured on every
        substantive message — so each new instruction bought another tree and branch."""
        from claude_bestpractice import worktree

        ctx = self.ctx()
        first = worktree.provision(ctx, "fix the importer", "s1")
        second = worktree.provision(ctx, "now write the release notes instead", "s1")
        self.assertEqual(first, second)

    def test_two_sessions_still_get_two_trees(self):
        """Sharing one is the failure the whole rule exists to prevent."""
        from claude_bestpractice import worktree

        ctx = self.ctx()
        self.assertNotEqual(
            worktree.provision(ctx, "same instruction", "s1"),
            worktree.provision(ctx, "same instruction", "s2"),
        )


class TestASessionDoesNotBlockItself(PolicyCase):
    """Issue #89. Session identity is (harness id, worktree) on purpose — four concurrent
    `claude -p` children were found sharing one `CLAUDE_CODE_SESSION_ID` and collapsing
    into a single incoherent record.

    The consequence nobody had followed through: one chat that works in two trees leaves
    TWO live records, because the tree is part of the identity. Every rule asking "is
    somebody standing in that tree" then answered yes about the session doing the asking,
    and the refusal told it to go ask the owner, who was itself.

    So the identity that unites them cannot be the id — it has to be the process.
    """

    def bash(self, command: str) -> tuple[str, str]:
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "one-chat", "hook_event_name": "PreToolUse", "tool_name": "Bash",
             "tool_input": {"command": command}, "cwd": str(self.repo)},
            cwd=self.repo,
        )
        return _verdict(proc)

    def standing(self, tree, raw_id: str, pid: int) -> None:
        """One record, as `session-start` writes it: this harness id, in this tree."""
        from claude_bestpractice import sessions

        from helpers import session_record_for

        record = session_record_for(self.ctx(tree), sid(tree, raw_id), pid)
        record.pid_trust = sessions.PID_TRUST_OWNER
        sessions.register(self.ctx(), record)

    def test_its_own_former_worktree_is_not_another_sessions(self):
        """One chat, one process, two trees — so two records, both live."""
        import os

        add_origin(self.repo, self.tmp)  # `origin/main` is the trunk only where there is one
        tree = self.worktree("feat/where-it-was-before", occupant="")
        self.standing(tree, "one-chat", os.getpid())
        self.standing(self.repo, "one-chat", os.getpid())

        decision, reason = self.bash(f"git -C {tree} merge origin/main")
        self.assertEqual("allow", decision, reason)

    def test_a_genuine_sibling_is_still_refused(self):
        """A real sibling is a different PROCESS, and uniting on anything looser would
        hide it — which is the failure the per-tree identity was introduced to prevent."""
        import os

        tree = self.worktree("feat/somebody-else", occupant="")
        self.standing(tree, "a-different-chat", 1)  # init: alive, and not this process
        self.standing(self.repo, "one-chat", os.getpid())

        decision, reason = self.bash(f"git -C {tree} merge origin/main")
        self.assertEqual("deny", decision, reason)


class TestAnUnreadableRegistryIsSomebody(PolicyCase):
    """The occupancy check fails CLOSED: a registry it cannot read is no permission to write
    into another tree, and none to remove it either."""

    def test_the_tree_is_still_somebody_elses(self):
        from unittest import mock

        from claude_bestpractice import gitpolicy, sessions

        tree = self.worktree("feat/nobody-known", occupant="").resolve()
        with mock.patch.object(sessions, "live_sessions", side_effect=OSError("unreadable")):
            self.assertEqual(tree, gitpolicy.foreign_tree(self.ctx(), tree / "a.py"))


class TestTheStandingInstructionNamesTheTree(RepoCase):
    """The line said "use `EnterWorktree` with the path" and named no path.

    A session restarted outside its tree had to invent the argument, and one that had
    already moved invented its own working directory — which `EnterWorktree` refuses as
    "is the current working directory". A wasted call, and for a tree beside the
    repository rather than under `.claude/worktrees/` it also spends a permission prompt
    the founder has to answer by hand.
    """

    def setUp(self) -> None:
        # Off by default in a prototype, and this is a rule about the rule being ON.
        # Without it every assertion here passes on an empty string.
        super().setUp()
        self.configure(require_worktree=True)

    def context(self, session: str = "s1") -> str:
        proc = self.run_hook("session-start", {"session_id": session, "hook_event_name": "SessionStart"})
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("never in this main checkout", body,
                      "precondition: the standing line has to be armed at all")
        return body

    def test_the_line_carries_the_tree_this_session_already_has(self):
        from claude_bestpractice import hookio, worktree

        made = worktree.provision(self.ctx(), "work", hookio.compose_session_id("s1", str(self.repo)))
        self.assertIsNotNone(made, "nothing to name if provisioning failed")
        self.assertIn(str(made), self.context())

    def test_a_session_with_no_tree_yet_is_still_told_to_move(self):
        """Naming the path must not become a condition for the instruction existing."""
        self.context()

    def test_a_session_already_in_a_worktree_is_told_nothing(self):
        """It is standing where the instruction would send it; repeating it is the
        wasted call this fix is about.

        Differential on purpose. The armed config is committed first so the new checkout
        carries it, and the main checkout is asserted to BE told in the same repository —
        otherwise the absence proves only that the rule was off over there.
        """
        self.commit()
        # Under `.claude/worktrees/`, where provisioned trees actually live. A tree beside
        # the repository is one the migration now MOVES on session start (#151 follow-up),
        # so putting it there would be testing the migration, not this rule — and the
        # first version of this test failed for exactly that reason, with the hook's cwd
        # deleted out from under it.
        from claude_bestpractice import worktree as wt

        home = wt.home_of(self.ctx())
        home.mkdir(parents=True, exist_ok=True)
        tree = home / "already-there"
        git(["worktree", "add", "-q", "-b", "already-there", str(tree)], self.repo)
        self.context()
        proc = self.run_hook(
            "session-start",
            {"session_id": "s2", "hook_event_name": "SessionStart"},
            cwd=tree,
        )
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("never in this main checkout", body)


class TestTheGateFurnishesItsTreeLikeTheHook(PolicyCase):
    """The tree a session refused in the main checkout is sent to got no `.env` and no
    database of its own, while the record beside it named one — so the session ran with no
    config, copied the main checkout's `.env` by hand and shared its database, which is
    #164 and #182 arriving through the gate's door instead of the hook's."""

    def the_gate_makes_one(self) -> Path:
        self.decision()
        tree = self.provisioned()
        self.assertIsNotNone(tree, "precondition: the refusal provisioned a tree")
        return tree

    def a_setup_that_leaves_a_mark(self, wait: float = 0.0) -> None:
        """A `worktree_setup` that is not about a database at all, as `npm ci` is not."""
        code = f"import time; time.sleep({wait}); open('set-up.txt', 'w').write('done')"
        self.configure(worktree_setup=[sys.executable, "-c", code])

    def test_it_gets_the_main_checkout_s_env_on_a_database_of_its_own(self):
        from claude_bestpractice import worktree

        self.write(".env", "DATABASE_URL=postgres://u:p@localhost:5432/shop_dev\nSTRIPE_KEY=sk_1\n")

        tree = self.the_gate_makes_one()

        self.assertIn("STRIPE_KEY=sk_1", (tree / ".env").read_text(encoding="utf-8"))
        _record, body = worktree.record_for(self.ctx(), tree)
        self.assertEqual(f"postgres://u:p@localhost:5432/{body['database']}",
                         worktree.database_of(tree))

    def test_its_setup_runs_where_there_is_no_database(self):
        import time

        self.a_setup_that_leaves_a_mark()

        mark = self.the_gate_makes_one() / "set-up.txt"

        deadline = time.time() + 30
        while not mark.exists() and time.time() < deadline:
            time.sleep(0.1)
        self.assertTrue(mark.exists(), "worktree_setup never ran in the gate's tree")

    def test_the_hook_s_tree_runs_it_too(self):
        self.a_setup_that_leaves_a_mark()

        made = self.run_hook("worktree-create", {"session_id": "s1",
                                                 "hook_event_name": "WorktreeCreate"})

        self.assertTrue((Path(made.stdout.strip()) / "set-up.txt").exists(), made.stderr)

    def test_a_slow_setup_does_not_hold_the_gate_past_its_timeout(self):
        """A PreToolUse hook that runs out of time lets the call through, and the call here
        is the write into the main checkout that the gate exists to refuse."""
        import time

        self.a_setup_that_leaves_a_mark(wait=20)

        started = time.time()
        verdict, _reason = self.decision()

        self.assertEqual("deny", verdict)
        self.assertLess(time.time() - started, 10, "the gate waited for the project's setup")


class TestWhatWorktreeincludeNamesReachesTheTree(RepoCase):
    """Claude Code copies the gitignored files `.worktreeinclude` names into every tree it
    makes — and processes none of it once a `WorktreeCreate` hook is installed: "copy the
    files inside the hook script". So with this plugin a project's `.worktreeinclude` did
    nothing at all, in any tree."""

    def setUp(self) -> None:
        super().setUp()
        self.write(".gitignore", ".env.local\nconfig/\nnode_modules/\n")
        self.write(".worktreeinclude", "# what a fresh checkout lacks\n.env.local\nconfig/secrets.json\n")
        self.commit("ignore what is local")
        self.write(".env.local", "LOCAL_TOKEN=1\n")
        self.write("config/secrets.json", '{"key": "local"}\n')
        self.write("config/unasked.json", "{}\n")
        self.write("node_modules/pkg/.env.local", "NOT_THIS=1\n")

    def assert_carried(self, tree: Path) -> None:
        self.assertEqual("LOCAL_TOKEN=1\n", (tree / ".env.local").read_text(encoding="utf-8"))
        self.assertTrue((tree / "config" / "secrets.json").is_file())
        self.assertFalse((tree / "config" / "unasked.json").exists(), "copied what was not named")
        self.assertFalse((tree / "node_modules").exists(), "walked a directory nothing reaches")

    def test_the_hook_s_tree_gets_what_it_names(self):
        made = self.run_hook("worktree-create", {"session_id": "s1",
                                                 "hook_event_name": "WorktreeCreate"})

        self.assert_carried(Path(made.stdout.strip()))

    def test_the_gate_s_tree_gets_it_too(self):
        import time

        from claude_bestpractice import worktree

        tree = worktree.provision(self.ctx(), "the next thing", "s1")

        deadline = time.time() + 30
        while not (tree / "config" / "secrets.json").exists() and time.time() < deadline:
            time.sleep(0.1)
        self.assert_carried(tree)

    def test_a_file_the_tree_already_has_is_left_as_it_is(self):
        from claude_bestpractice import worktree

        tree = self.add_worktree("feat/own-config")
        (tree / ".env.local").write_text("MINE=1\n", encoding="utf-8")

        worktree.copy_included(self.ctx(), tree)

        self.assertEqual("MINE=1\n", (tree / ".env.local").read_text(encoding="utf-8"))
        self.assertTrue((tree / "config" / "secrets.json").is_file())


class TestABareCloneKeepsItsTreesBesideIt(RepoCase):
    """`main_checkout` answers with the first tree git lists, and in a clone made as a bare
    repository with working trees beside it, that is the git directory itself: every tree
    this plugin made went inside `proj.git/`, among its objects and refs."""

    def setUp(self) -> None:
        super().setUp()
        self.bare = self.tmp / "proj.git"
        git(["clone", "-q", "--bare", str(self.repo), str(self.bare)], self.tmp)
        self.main = self.tmp / "main"
        git(["worktree", "add", "-q", str(self.main), "main"], self.bare)
        self.home = (self.tmp / ".claude" / "worktrees").resolve()

    def test_a_new_tree_is_made_beside_the_repository(self):
        from claude_bestpractice import worktree
        from claude_bestpractice.gitctx import resolve

        made = worktree.provision(resolve(self.main), "the work", "s1")

        self.assertEqual(self.home, made.resolve().parent)
        self.assertNotIn(self.bare.resolve(), made.resolve().parents)

    def test_one_made_inside_it_before_is_moved_out_on_upgrade(self):
        """Every change ships its repair: the move-to-the-home step runs again, once, in a
        clone that ran its earlier revision."""
        from claude_bestpractice import migrate, store
        from claude_bestpractice.gitctx import resolve

        ctx = resolve(self.main)
        inside = self.bare / ".claude" / "worktrees" / "old-work"
        git(["worktree", "add", "-q", "-b", "feat/old-work", str(inside), "main"], self.bare)
        store.write_json(store.tier_b(ctx, "worktrees", "old-work.json"), {
            "path": str(inside), "branch": "feat/old-work", "session_id": "gone",
            "provisioned_by_plugin": True})
        migrate._mark(ctx, "0005-trees-into-the-no-prompt-zone", 2, "")

        migrate.repair(ctx)

        self.assertFalse(inside.is_dir(), "the tree is still inside the git directory")
        self.assertTrue((self.home / "old-work").is_dir())


class TestANewTreeStartsFromTheTrunk(RepoCase):
    """A `WorktreeCreate` hook replaces Claude Code's own creation, and with it the documented
    default `worktree.baseRef: "fresh"` — branch from the remote's default branch. Every tree
    here started from the checkout's local HEAD instead, which lags `origin/main` until
    somebody pulls, so a session sent into a new tree worked without a merged fix."""

    def setUp(self) -> None:
        super().setUp()
        origin = add_origin(self.repo, self.tmp)
        elsewhere = self.tmp / "elsewhere"
        git(["clone", "-q", str(origin), str(elsewhere)], self.tmp)
        for key, value in (("user.email", "o@example.com"), ("user.name", "o"),
                           ("commit.gpgsign", "false")):
            git(["config", key, value], elsewhere)
        (elsewhere / "fix.py").write_text("fixed = True\n", encoding="utf-8")
        git(["add", "-A"], elsewhere)
        git(["commit", "-qm", "fix the crash (#41)"], elsewhere)
        git(["push", "-q", "origin", "main"], elsewhere)
        git(["fetch", "-q", "origin"], self.repo)

    def test_the_gate_s_tree_has_what_the_trunk_has(self):
        from claude_bestpractice import worktree

        tree = worktree.provision(self.ctx(), "the next thing", "s1")

        self.assertTrue((tree / "fix.py").is_file(), "cut from a main that had not pulled")
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], tree)
        self.assertEqual("", git(["for-each-ref", "--format=%(upstream)", f"refs/heads/{branch}"],
                                 tree), "the new branch was set to push to the trunk")

    def test_the_hook_s_tree_has_it_too(self):
        made = self.run_hook("worktree-create", {"session_id": "s1", "hook_event_name":
                                                 "WorktreeCreate", "name": "feature-auth"})

        self.assertTrue((Path(made.stdout.strip()) / "fix.py").is_file(), made.stderr)

    def test_head_is_kept_where_the_founder_chose_it(self):
        from claude_bestpractice import worktree

        self.write(".claude/settings.local.json", json.dumps({"worktree": {"baseRef": "head"}}))

        tree = worktree.provision(self.ctx(), "the next thing", "s1")

        self.assertFalse((tree / "fix.py").exists())

    def test_work_the_trunk_does_not_have_is_not_cut_away(self):
        """What `"fresh"` costs, and not paid here: a HEAD carrying commits the trunk lacks."""
        from claude_bestpractice import worktree

        self.write("unpushed.py", "mine = True\n")
        self.commit("not pushed yet")

        tree = worktree.provision(self.ctx(), "the next thing", "s1")

        self.assertTrue((tree / "unpushed.py").is_file())


class TestWorktreeCreateMakesTheTreeItNames(RepoCase):
    """The hook echoed a path it had never created — only the path's PARENT was made — so
    the harness refused every isolated agent with *"the hook must create the directory
    before echoing its path"*, and `isolation: "worktree"` could not start at all.

    And the name was the literal `work`: `or "work"` sat where a unique slug belongs, so
    two agents launched in one message asked for the same directory. That is the failure
    `session_slug` was written to fix, arriving through the other door (#148).
    """

    def create(self, session: str = "a1", branch: str = "") -> str:
        event = {"session_id": session, "hook_event_name": "WorktreeCreate", "cwd": str(self.repo)}
        if branch:
            event["branch"] = branch
        return self.run_hook("worktree-create", event).stdout.strip()

    def test_the_path_it_prints_is_a_directory(self):
        """The harness's own precondition, and the whole of the bug."""
        said = self.create()
        self.assertTrue(said, "the hook printed no path at all")
        self.assertTrue(Path(said).is_dir(), f"echoed a path it never created: {said}")

    def test_the_directory_is_a_real_worktree(self):
        """A plain mkdir would satisfy the harness and give the agent no isolation."""
        said = self.create()
        registered = [str(p) for p in worktree_paths(self.ctx())]
        self.assertIn(str(Path(said).resolve()), registered)

    def test_two_agents_with_no_branch_do_not_collide(self):
        """Both used to be `.claude/worktrees/work`, which is one tree for two agents —
        the silent overwrite this plugin exists to prevent, committed by it."""
        first = self.create("a1")
        second = self.create("a2")
        self.assertNotEqual(first, second)
        self.assertNotIn("/worktrees/work", first)

    def test_a_named_branch_is_still_honoured(self):
        """The unique slug must not replace a name the caller gave."""
        self.assertIn("doctor-feature", self.create(branch="doctor-feature"))

    def test_the_name_the_harness_sends_is_the_tree_it_gets(self):
        """`name` is the field this event documents: `claude --worktree feature-auth`, or
        one the harness generated. It was never read, so every tree was `agent-work-…`,
        and the subagents of one session — which share its session id — all got ONE."""
        def named(name: str) -> str:
            return self.run_hook("worktree-create", {
                "session_id": "a1", "hook_event_name": "WorktreeCreate",
                "cwd": str(self.repo), "name": name,
            }).stdout.strip()

        first, second = named("feature-auth"), named("bold-oak-a3f2")
        self.assertTrue(first.endswith("/.claude/worktrees/feature-auth"), first)
        self.assertTrue(second.endswith("/.claude/worktrees/bold-oak-a3f2"), second)
        self.assertEqual("worktree-feature-auth", git(["-C", first, "branch", "--show-current"], self.repo))


class TestOneDatabasePerSession(RepoCase):
    """Worktrees isolate files and nothing else. Every tree points at the same daemon, so
    one session's `idle in transaction` blocks every sibling's tests on its locks —
    seventy seconds became twenty minutes on a real repository, and the transaction
    holding it had been open for nearly a day.

    The plugin derived a database name per tree since v1.14.0 and NOTHING read it: a
    promise `worktree-create` made in its own docstring and the code never kept (#164).
    """

    def env(self, tree: Path, url: str) -> None:
        (tree / ".env").write_text(f"DATABASE_URL={url}\n", encoding="utf-8")

    def write_in(self, tree: Path, session: str):
        return self.run_hook("pre-tool", {
            "session_id": session, "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(tree / "app.py"), "content": "x = 1\n"},
        }, cwd=tree)

    def decision(self, proc):
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return None

    def live_sibling(self, tree: Path, session: str) -> None:
        from claude_bestpractice import sessions

        record = self.session_record(session)
        record.worktree = str(tree)
        sessions.register(self.ctx(), record)

    def test_a_second_session_on_the_same_database_is_refused(self):
        other = self.add_worktree("sibling")
        self.env(self.repo, "postgres://localhost/shared")
        self.env(other, "postgres://localhost/shared")
        self.live_sibling(self.repo, "them")

        proc = self.write_in(other, "me")
        self.assertEqual("deny", self.decision(proc))
        self.assertIn("shared", json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"])

    def test_the_main_checkout_is_never_the_tree_told_to_move(self):
        """The refusal says "give this tree its own database", and the main checkout is
        the one tree that cannot: it holds the project's database, and it is the file
        every worktree is seeded from.

        Refused there it was a deadlock, not a rule. No session could write in the main
        checkout at all — `git pull` and `rm` included — so it sat 52 commits behind,
        `make test` failed there for everyone who entered it, and the gate demanding a
        passing suite kept re-running it in exactly that tree (#181).
        """
        other = self.add_worktree("sibling")
        self.env(self.repo, "postgres://localhost/shared")
        self.env(other, "postgres://localhost/shared")
        self.live_sibling(other, "them")

        self.assertNotEqual("deny", self.decision(self.write_in(self.repo, "me")))

    def test_two_sessions_in_one_tree_are_not_asked_to_split_one_env(self):
        """They read one `.env`, so they collide every time, and the only advice a
        same-tree collision can be given changes the file for both of them."""
        other = self.add_worktree("sibling")
        self.env(self.repo, "postgres://localhost/mine")
        self.env(other, "postgres://localhost/shared")
        self.live_sibling(other, "them")

        self.assertNotEqual("deny", self.decision(self.write_in(other, "me")))

    def test_its_own_database_is_allowed(self):
        other = self.add_worktree("sibling")
        self.env(self.repo, "postgres://localhost/mine")
        self.env(other, "postgres://localhost/theirs")
        self.live_sibling(self.repo, "them")

        self.assertNotEqual("deny", self.decision(self.write_in(other, "me")))

    def test_a_repository_with_no_database_is_never_asked_about_one(self):
        """A gate that fires where there is nothing to collide over is a gate the founder
        switches off for every project."""
        other = self.add_worktree("sibling")
        self.live_sibling(self.repo, "them")
        self.assertNotEqual("deny", self.decision(self.write_in(other, "me")))

    def test_a_worktree_on_the_shared_database_is_told_so_on_its_board(self):
        """The tree that produced #182: made with plain `git worktree add`, so it never
        reached the hook that derives a name and was born reading the main checkout's
        `.env`. Nothing failed loudly — the suite there failed for the neighbours."""
        from claude_bestpractice import board, worktree
        from claude_bestpractice.gitctx import resolve

        other = self.add_worktree("sibling")
        self.env(self.repo, "postgres://localhost/fuddy")
        self.env(other, "postgres://localhost/fuddy")

        said = worktree.unisolated_database_line(resolve(other))
        self.assertIn("fuddy", said)
        self.assertIn("claude-bp database", said)
        self.assertIn(said, board._alerts(resolve(other)),
                      "the line exists and no board carries it")
        self.assertEqual("", worktree.unisolated_database_line(self.ctx()),
                         "the main checkout was told to move off its own database")

    def test_a_tree_whose_database_is_its_own_says_nothing(self):
        other = self.add_worktree("sibling")
        self.env(self.repo, "postgres://localhost/fuddy")
        self.env(other, "postgres://localhost/fuddy_sibling")

        from claude_bestpractice import worktree
        from claude_bestpractice.gitctx import resolve

        self.assertEqual("", worktree.unisolated_database_line(resolve(other)))

    def test_a_worktree_is_born_with_its_own_database(self):
        """The derived name reaches the tree. Computed isolation is not isolation."""
        from claude_bestpractice import worktree

        self.env(self.repo, "postgres://user:pw@localhost:5432/fuddy")
        made = self.run_hook("worktree-create", {
            "session_id": "a1", "hook_event_name": "WorktreeCreate",
            "cwd": str(self.repo), "branch": "feat/scoring",
        }).stdout.strip()

        theirs = worktree.database_of(Path(made))
        self.assertTrue(theirs, "the new tree was born with no DATABASE_URL")
        self.assertNotEqual(worktree.database_of(self.repo), theirs)
        self.assertIn("user:pw@localhost:5432", theirs, "credentials were invented rather than kept")

    def test_two_sessions_given_one_instruction_get_two_databases(self):
        """Cut at the length Postgres keeps, a long repository name took the per-session
        hash with it, and two trees derived one database between them."""
        from claude_bestpractice import worktree
        from claude_bestpractice.gitctx import resolve

        from helpers import make_repo

        ctx = resolve(make_repo(self.tmp, "acme-commerce-platform-backend-services",
                                relax_git_policy=True))
        task = "implement the new checkout flow with apple pay"
        names = {worktree.record_for(ctx, worktree.provision(ctx, task, who))[1]["database"]
                 for who in ("session-one", "session-two")}

        self.assertEqual(2, len(names), names)
        self.assertTrue(all(len(name) <= worktree.DB_NAME_MAX for name in names), names)

    def test_a_project_with_no_database_gets_no_invented_one(self):
        """Every tree of every project used to be born with an untracked `.env` naming
        `postgresql://localhost:5432/<tree>` — found in a real session on a library with no
        database, where it stood in `git status` and in the paths the Stop gate asked the
        session to claim."""
        made = Path(self.run_hook("worktree-create", {
            "session_id": "a1", "hook_event_name": "WorktreeCreate", "cwd": str(self.repo),
        }).stdout.strip())
        self.assertTrue(made.is_dir())
        self.assertFalse((made / ".env").exists(), (made / ".env").read_text() if (made / ".env").exists() else "")
        self.assertEqual("", git(["status", "--porcelain"], made))

    def test_an_env_without_a_database_is_carried_as_it_is(self):
        (self.repo / ".env").write_text("API_KEY=abc\n", encoding="utf-8")
        made = Path(self.run_hook("worktree-create", {
            "session_id": "a1", "hook_event_name": "WorktreeCreate", "cwd": str(self.repo),
        }).stdout.strip())
        self.assertEqual("API_KEY=abc\n", (made / ".env").read_text(encoding="utf-8"))

    def test_a_query_that_carries_a_path_keeps_it(self):
        """`?sslrootcert=/etc/ssl/ca.pem` is how managed Postgres is reached; splitting on
        the URL's last slash renamed the certificate instead of the database."""
        from claude_bestpractice import worktree

        url = "postgres://u:p@db.example.com:5432/shop?sslmode=verify-full&sslrootcert=/etc/ssl/ca.pem"
        self.assertEqual(
            ("postgres://u:p@db.example.com:5432", "shop",
             "?sslmode=verify-full&sslrootcert=/etc/ssl/ca.pem"),
            worktree.split_dsn(url))

    def psql_that_answers(self, answer: str = "", code: int = 0) -> Path:
        """A `psql` on PATH that records what it was asked and says what the test says.

        A stub rather than a server, and the stub records the SQL: what has to be right
        here is the question this plugin asks and the URL it asks it at. A live Postgres
        proves the same statements once, by hand, and cannot run on a machine that has
        none — which is most of the machines this suite runs on.
        """
        import os

        home = Path(tempfile.mkdtemp(prefix="claude-bestpractice-psql-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        log = home / "asked.txt"
        script = home / "psql"
        script.write_text(
            "#!/bin/sh\n"
            f'for a in "$@"; do printf "%s\\n" "$a" >> {log}; done\n'
            # A database it has been told to create is one it then has: the plugin asks
            # again after creating, and a stub that answered "still missing" would be
            # testing a server that had refused rather than the path being exercised.
            f'if grep -qi "create database" {log}; then printf "1"; exit 0; fi\n'
            f'printf "%s" "{answer}"\n'
            f"exit {code}\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
        was = os.environ["PATH"]
        os.environ["PATH"] = f"{home}{os.pathsep}{was}"
        self.addCleanup(os.environ.__setitem__, "PATH", was)
        return log

    def test_the_server_is_asked_about_the_database_not_the_database_itself(self):
        """Connecting to a database that is not there fails — and so does a server that is
        down, an address that is wrong and a password that has changed. `pg_database`
        answers the question that was actually asked."""
        from claude_bestpractice import worktree

        log = self.psql_that_answers("1")
        self.assertIs(True, worktree.database_present(
            "postgres://localhost:5432/fuddy_scoring?sslmode=require"))

        asked = log.read_text(encoding="utf-8")
        self.assertIn("postgres://localhost:5432/postgres?sslmode=require", asked,
                      "asked at the tree's own database, or dropped the query string")
        self.assertIn("pg_database", asked)
        self.assertIn("'fuddy_scoring'", asked)

    def test_a_server_that_cannot_be_reached_is_not_a_missing_database(self):
        """None is not a synonym for False: no `psql`, a scheme we do not know, a server
        asleep — every one means nothing was learned, and calling it "missing" would put a
        false alarm on the board of every repository that does not use Postgres."""
        from claude_bestpractice import worktree

        self.psql_that_answers("", 1)
        self.assertIsNone(worktree.database_present("postgres://localhost:5432/fuddy"))
        self.assertIsNone(worktree.database_present("mysql://localhost:3306/fuddy"))

    def test_a_tree_born_without_its_database_says_so_on_its_first_board(self):
        """Otherwise every command in it fails with `database "..." does not exist`, which
        reads as a broken project rather than a setup step nobody ran (#167)."""
        from claude_bestpractice import board, worktree

        self.env(self.repo, "postgres://localhost:5432/fuddy")
        self.psql_that_answers("")
        made = Path(self.run_hook("worktree-create", {
            "session_id": "a1", "hook_event_name": "WorktreeCreate",
            "cwd": str(self.repo), "branch": "feat/scoring",
        }).stdout.strip())

        from claude_bestpractice.gitctx import resolve

        line = worktree.missing_database_line(resolve(made))
        self.assertIn("claude-bp database", line)
        self.assertEqual("", worktree.missing_database_line(self.ctx()),
                         "the main checkout was told about a tree's database")
        self.assertIn(line, board._alerts(resolve(made)))

    def test_a_tree_whose_database_is_there_says_nothing(self):
        from claude_bestpractice import worktree
        from claude_bestpractice.gitctx import resolve

        self.env(self.repo, "postgres://localhost:5432/fuddy")
        self.psql_that_answers("1")
        made = Path(self.run_hook("worktree-create", {
            "session_id": "a1", "hook_event_name": "WorktreeCreate",
            "cwd": str(self.repo), "branch": "feat/scoring",
        }).stdout.strip())

        self.assertEqual("", worktree.missing_database_line(resolve(made)))

    def test_the_command_creates_it_and_the_board_goes_quiet(self):
        """The one place this plugin issues DDL, and it happens because the founder ran
        it or put it in `worktree_setup` — never because a hook inferred that it should."""
        from claude_bestpractice import worktree
        from claude_bestpractice.gitctx import resolve

        self.env(self.repo, "postgres://localhost:5432/fuddy")
        log = self.psql_that_answers("")
        made = Path(self.run_hook("worktree-create", {
            "session_id": "a1", "hook_event_name": "WorktreeCreate",
            "cwd": str(self.repo), "branch": "feat/scoring",
        }).stdout.strip())
        self.assertNotEqual("", worktree.missing_database_line(resolve(made)))

        done = subprocess.run([sys.executable, str(BIN / "claude-bp"), "database"],
                              capture_output=True, text=True, cwd=str(made), timeout=300)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("create database", log.read_text(encoding="utf-8").lower())
        self.assertEqual("", worktree.missing_database_line(resolve(made)),
                         "the alert outlived the thing it was about")

    def test_a_machine_with_no_client_is_told_that_and_both_ways_out(self):
        """A developer machine talking to Postgres through `psycopg` from a virtualenv has
        no command-line client and never needed one. Telling it "could not reach the
        server that holds X" is wrong — the server was fine — and it is a dead end (#175).
        """
        import os

        from claude_bestpractice import worktree

        empty = Path(tempfile.mkdtemp(prefix="claude-bestpractice-nopsql-"))
        self.addCleanup(shutil.rmtree, empty, ignore_errors=True)
        was = os.environ["PATH"]
        os.environ["PATH"] = str(empty)
        self.addCleanup(os.environ.__setitem__, "PATH", was)

        done, said = worktree.create_database("postgres://localhost:5432/fuddy")
        self.assertFalse(done)
        self.assertIn("no `psql`", said)
        self.assertIn("postgresql-client", said)
        self.assertIn("worktree_setup", said, "the route that already works was not named")
        self.assertNotIn("could not reach", said, "the server was blamed for a missing client")

    def test_nothing_is_created_for_a_scheme_this_plugin_does_not_know(self):
        """Deferring to `worktree_setup` on an unrecognised scheme is the whole reason it
        exists. Acting on `postgresql://` is not a hardcode; guessing at the rest is."""
        from claude_bestpractice import worktree

        done, said = worktree.create_database("mysql://localhost:3306/fuddy")
        self.assertFalse(done)
        self.assertIn("worktree_setup", said)

    def test_the_founders_other_keys_survive(self):
        """The file is theirs: it carries hosts and secrets a worktree needs as much as
        the main checkout does."""
        from claude_bestpractice import worktree

        (self.repo / ".env").write_text(
            "STRIPE_KEY=sk_test_abc\nDATABASE_URL=postgres://localhost/fuddy\nSENTRY=on\n",
            encoding="utf-8")
        made = self.run_hook("worktree-create", {
            "session_id": "a1", "hook_event_name": "WorktreeCreate",
            "cwd": str(self.repo), "branch": "feat/scoring",
        }).stdout.strip()

        body = (Path(made) / ".env").read_text(encoding="utf-8")
        self.assertIn("STRIPE_KEY=sk_test_abc", body)
        self.assertIn("SENTRY=on", body)
        self.assertEqual(1, body.count("DATABASE_URL="))


class TestWorkDoneThroughGitAlone(PolicyCase):
    """Every rule asking "is this session doing something the board should say" reads the
    paths a call WRITES, and `git merge`, `git rebase`, `git cherry-pick`, `git revert`
    and `git am` name none — so a session could take another branch in, revert a release
    or replay a patch series with the board saying it was doing nothing at all.
    """

    def test_the_verbs_that_rewrite_the_tree_or_the_history(self):
        from claude_bestpractice import gitpolicy

        for command, verb in (
            ("git merge feat/theirs", "merge"),
            ("git rebase -i HEAD~3", "rebase"),
            ("git cherry-pick 9fceb02", "cherry-pick"),
            ("git revert HEAD", "revert"),
            ("git am /tmp/series.mbox", "am"),
            ("git apply /tmp/fix.patch", "apply"),
        ):
            self.assertEqual(verb, gitpolicy.changes_the_repository(self.ctx(), command), command)

    def test_reconnaissance_is_not_work(self):
        from claude_bestpractice import gitpolicy

        for command in ("git status", "git log --merges", "git diff main",
                        "git show HEAD", "git commit -m 'x'", "git apply --check p.patch"):
            self.assertEqual("", gitpolicy.changes_the_repository(self.ctx(), command), command)

    def test_reading_about_a_merge_is_not_merging(self):
        """#76, one gate over: `echo` of the invocation and a grep for it in documentation
        were both refused as the thing they name."""
        from claude_bestpractice import gitpolicy

        for command in ('echo "git merge main"', "grep -rn 'git rebase' docs/",
                        "cat notes/git-revert.md"):
            self.assertEqual("", gitpolicy.changes_the_repository(self.ctx(), command), command)

    def test_finishing_one_already_in_flight_is_not_starting_work(self):
        """Refusing these would strand a session in a conflicted tree it is then not
        allowed to leave, which is the wedge every rule in this file is written against."""
        from claude_bestpractice import gitpolicy

        for command in ("git merge --abort", "git rebase --continue", "git am --skip",
                        "git cherry-pick --quit"):
            self.assertEqual("", gitpolicy.changes_the_repository(self.ctx(), command), command)

    def test_a_global_option_does_not_hide_the_subcommand(self):
        """`shellcmd.runs` compares the words straight after the program, so
        `git -C ../other merge main` read as a call to a subcommand named `-C`."""
        from claude_bestpractice import gitpolicy

        for command, verb in (("git -C ../other merge feat/theirs", "merge"),
                              ("git -c user.name=x revert HEAD", "revert"),
                              ("git --no-pager merge feat/theirs", "merge")):
            self.assertEqual(verb, gitpolicy.changes_the_repository(self.ctx(), command), command)

    def test_it_is_found_after_another_command_on_the_same_line(self):
        from claude_bestpractice import gitpolicy

        self.assertEqual("merge", gitpolicy.changes_the_repository(
            self.ctx(), "git fetch && git merge feat/theirs"))

    def test_taking_the_base_branch_in_is_maintenance_rather_than_work(self):
        """The step this plugin's own pull-request flow ORDERS. A gate that refuses the
        command satisfying it is the trap every rule in this file is written against."""
        from claude_bestpractice import gitpolicy

        add_origin(self.repo, self.tmp)
        git(["switch", "-qc", "feat/x"], self.repo)
        for command in ("git merge origin/main", "git merge main", "git rebase main",
                        "git rebase origin/HEAD", "git merge --no-ff origin"):
            self.assertEqual("", gitpolicy.changes_the_repository(self.ctx(), command), command)

    def test_somebody_elses_branch_arriving_is_still_work(self):
        from claude_bestpractice import gitpolicy

        self.assertEqual("merge", gitpolicy.changes_the_repository(
            self.ctx(), "git merge --no-ff feat/x"))

