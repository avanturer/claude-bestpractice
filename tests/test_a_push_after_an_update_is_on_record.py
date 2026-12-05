"""Card 0181: a push a chat makes after the plugin updated puts its pass on record for the merge.

Issue #506. In dovodchik on 05.12 a chat started on 2.29.9 ran `git push` at 11:26 мск. Its
pre-push hook was 2.29.9's, which ran `make check` in its own shell and then reported the pass
through `claude-bp-ci record-green`. 2.30.0 landed at 11:41, while that check ran, and since
card 0166 (decision 0184) `record-green` records nothing: 1948 tests passed, the push went
through, nothing went on record, and `gh pr merge 77` was refused at 12:07 with "the suite has
not passed on 419aeceb". Only a session start, or the older hook's own push, replaced that hook, so
every chat open across an update made its next push through the older body and its pass counted
for nothing.

So a hook of ours that another version stamped is replaced before the session's push runs, in the
repository the push acts in, and the push runs the current body: `claude-bp-ci run --push` runs
the check and records what it watched. A push already running when the update lands is decision
0184's accepted cost and is not held here: its pass was reported by a second process.

Each test checks what stays first and what the card adds last, so every test fails before the
change on the card's own assertion.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase, git, make_repo

CLI = BIN / "claude-bp-ci"
BRANCH = "feat"
# The version that wrote the hook in the live repository.
OLDER = "2.29.9"


def a_hook_from_before_card_0166(version: str = OLDER) -> str:
    """The hook 2.29.9 wrote, cut to the tier that ran in dovodchik: it asks whether the tree is
    covered, runs `make check` in its own shell, then reports the outcome through
    `record-green` or `record-run` with their status swallowed. The program it names is this
    checkout's, as an old copy's hands over to the newest installed one (decision 0102)."""
    from claude_bestpractice import ci

    run = f"{shlex.quote(sys.executable)} {shlex.quote(str(CLI))}"
    return (
        "#!/bin/sh\n"
        f"{ci.MARKER}\n"
        f"{ci.STAMP} {version}\n"
        "set -e\n"
        f"unset {' '.join(ci.GIT_RETARGETING)}\n"
        f"if {run} green-covers-tree >/dev/null 2>&1; then\n"
        "    exit 0\n"
        "fi\n"
        "_status=0\n"
        "make check || _status=$?\n"
        'if [ "$_status" -eq 0 ]; then\n'
        f'    {run} record-green "make check" >/dev/null 2>&1 || true\n'
        "    exit 0\n"
        "fi\n"
        f'{run} record-run "make check" >/dev/null 2>&1 || true\n'
        'exit "$_status"\n'
    )


class AChatOpenAcrossAnUpdate(RepoCase):
    """A repository on a branch of its own with a bare remote, whose push's check is a
    `make check` that counts its runs outside the tree."""

    def setUp(self) -> None:
        super().setUp()
        bare = self.tmp / "bare.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, timeout=60)
        git(["remote", "add", "origin", str(bare)], self.repo)
        git(["checkout", "-q", "-b", BRANCH], self.repo)
        self.count = self.tmp / "runs.txt"
        self.write("Makefile", f"check:\n\t@echo check >> {shlex.quote(str(self.count))}\n"
                               "\t@echo green-check\n")
        self.commit("the push's check")

    def hook(self, repo: Path | None = None) -> Path:
        from claude_bestpractice import ci
        from claude_bestpractice.gitctx import resolve

        return ci.hook_path(resolve(repo or self.repo))

    def install_current(self, repo: Path | None = None) -> None:
        """The hook as `claude-bp-ci local` installs it, a founder's hook moved aside and chained."""
        installed = subprocess.run([sys.executable, str(CLI), "local"], capture_output=True,
                                   text=True, cwd=str(repo or self.repo), timeout=180)
        self.assertEqual(0, installed.returncode, installed.stdout + installed.stderr)

    def install_older(self, repo: Path | None = None) -> None:
        """The hook a session start of 2.29.9 left in place of ours."""
        from claude_bestpractice import ci
        from claude_bestpractice.gitctx import resolve

        self.install_current(repo)
        self.hook(repo).write_text(a_hook_from_before_card_0166(), encoding="utf-8")
        self.assertEqual(OLDER, ci.stamped_version(resolve(repo or self.repo)), "precondition")

    def before_the_push(self, line: str, cwd: Path) -> None:
        """The `pre-tool` call Claude Code makes before the session's Bash call runs `line`,
        from `cwd`; it lets the push through."""
        judged = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse",
            "tool_name": "Bash", "tool_input": {"command": line},
        }, cwd=cwd)
        self.assertNotEqual("deny", self.hook_decision(judged), self.hook_reason(judged))

    def counted(self) -> list[str]:
        return self.count.read_text().split() if self.count.exists() else []

    def assert_current(self, repo: Path | None = None) -> None:
        from claude_bestpractice import __version__, ci
        from claude_bestpractice.gitctx import resolve

        ctx = resolve(repo or self.repo)
        self.assertEqual(__version__, ci.stamped_version(ctx),
                         "the hook an older version wrote was still in place when the push ran")
        self.assertEqual(ci.hook_body(ctx), self.hook(repo).read_text(encoding="utf-8"),
                         "the hook in place is not the one this version writes")


class TestAPushAfterAnUpdateCountsForTheMerge(AChatOpenAcrossAnUpdate):
    """Criterion 1, through the outer boundary: the gate's call before the session's Bash call,
    then the push itself through git and its hook, then the merge's question."""

    def test_a_chat_outside_the_repository_pushes_after_an_update_and_the_merge_finds_the_pass(self):
        from claude_bestpractice import mergecheck

        self.install_older()
        # The live chat stood in a folder no repository holds and pushed with `cd <tree> &&`.
        line = f"cd {shlex.quote(str(self.repo))} && git push origin {BRANCH}"
        self.before_the_push(line, cwd=self.tmp)
        pushed = subprocess.run(["bash", "-c", line], capture_output=True, text=True,
                                cwd=str(self.tmp), timeout=180)
        out = pushed.stdout + pushed.stderr
        self.assertEqual(0, pushed.returncode, out)
        self.assertEqual(["check"], self.counted(), f"the push ran its check other than once\n{out}")
        head = git(["rev-parse", "HEAD"], self.repo)
        self.assertEqual("", mergecheck.not_green_at(self.ctx(), BRANCH, head),
                         f"the merge of the pushed commit is refused for want of a pass\n{out}")


class TestTheGateReplacesAnOlderHookBeforeThePush(AChatOpenAcrossAnUpdate):
    """Criteria 2 and 3: before the session's push, at the cheapest level, the gate's call alone."""

    def test_a_current_hook_is_left_alone_and_an_older_ones_is_replaced(self):
        self.install_current()
        hook = self.hook()
        before = (hook.stat().st_ino, hook.stat().st_mtime_ns, hook.read_bytes())
        self.before_the_push(f"git push origin {BRANCH}", cwd=self.repo)
        self.assertEqual(before, (hook.stat().st_ino, hook.stat().st_mtime_ns, hook.read_bytes()),
                         "a push rewrote a hook this version wrote")
        self.install_older()
        self.before_the_push(f"git push origin {BRANCH}", cwd=self.repo)
        self.assert_current()

    def test_a_push_named_into_another_repository_replaces_that_repositorys_hook(self):
        """The session stands in one repository and pushes another with `git -C`: the hook
        replaced is the one the push runs, not the one where the shell stands."""
        elsewhere = make_repo(self.tmp, "elsewhere")
        self.install_current(elsewhere)
        theirs_before = self.hook(elsewhere).read_bytes()
        self.install_older()
        self.before_the_push(f"git -C {shlex.quote(str(self.repo))} push origin {BRANCH}",
                             cwd=elsewhere)
        self.assertEqual(theirs_before, self.hook(elsewhere).read_bytes(),
                         "the hook of the repository the shell stands in was rewritten")
        self.assert_current()


class TestOnlyAHookOfOursIsReplaced(AChatOpenAcrossAnUpdate):
    """Criterion 4: the founder's own hook is never touched, and a push installs no hook of ours."""

    def test_the_founders_own_hook_is_left_as_it_was_and_ours_in_front_of_it_is_replaced(self):
        from claude_bestpractice import ci

        hook = self.hook()
        hook.parent.mkdir(parents=True, exist_ok=True)
        theirs = "#!/bin/sh\necho FOUNDERS-OWN-HOOK\n"
        hook.write_text(theirs, encoding="utf-8")
        hook.chmod(0o755)
        self.before_the_push(f"git push origin {BRANCH}", cwd=self.repo)
        self.assertEqual(theirs, hook.read_text(encoding="utf-8"),
                         "a push rewrote the founder's own hook")
        self.assertFalse(ci.installed(self.ctx()), "a push installed a hook of ours")
        self.install_older()
        chained = hook.parent / ci.DISPLACED_NAME
        self.assertEqual(theirs, chained.read_text(encoding="utf-8"),
                         "precondition: installing chained the founder's hook")
        self.before_the_push(f"git push origin {BRANCH}", cwd=self.repo)
        self.assertEqual(theirs, chained.read_text(encoding="utf-8"),
                         "a push rewrote the founder's hook chained behind ours")
        self.assertTrue(os.access(chained, os.X_OK), "the founder's chained hook stopped running")
        self.assert_current()


class TestNothingIsWrittenWhereEveryRepositoryReadsHooks(AChatOpenAcrossAnUpdate):
    """Criterion 5: a global core.hooksPath is every repository's, and this repository's body
    never goes there, as a session start never puts it there (`ci.ensure`, `ci.shared_hooks`)."""

    def test_an_older_hook_of_ours_in_a_shared_directory_is_left_and_this_repositorys_is_replaced(self):
        home = self.tmp / "home"
        shared = home / ".githooks"
        shared.mkdir(parents=True)
        gitconfig = home / ".gitconfig"
        gitconfig.write_text(f"[core]\n\thooksPath = {shared}\n", encoding="utf-8")
        there = shared / "pre-push"
        there.write_text(a_hook_from_before_card_0166(), encoding="utf-8")
        there.chmod(0o755)
        before = there.read_bytes()
        # The git config every repository of this HOME reads, for the gate's call alone.
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            self.before_the_push(f"git push origin {BRANCH}", cwd=self.repo)
            self.assertEqual(before, there.read_bytes(),
                             "a push wrote this repository's hook where every repository reads hooks")
            self.assertEqual(["pre-push"], sorted(p.name for p in shared.iterdir()))
            gitconfig.write_text("", encoding="utf-8")
            self.install_older()
            self.before_the_push(f"git push origin {BRANCH}", cwd=self.repo)
            self.assert_current()

if __name__ == "__main__":
    unittest.main()
