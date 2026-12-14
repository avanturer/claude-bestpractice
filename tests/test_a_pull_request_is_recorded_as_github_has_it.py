"""Card 0124: the merge gate's records of pull requests disagreed with GitHub, both ways.

#477 was opened with `(cd <scratch tree> && gh pr create --base main --head fix/founder-defaults-delegation
...)`, the subshell this gate itself advises for leaving the shell where it is. `shellcmd` reads
no argv out of a subshell, so `pullrequest.opening` saw neither the `--head` nor the `cd` and filed it under
the branch the session stood on, feat/0071-suite-in-minutes, whose work #463 had already merged.
Twenty minutes later `reconcile`'s ancestor test found that branch on main and settled #477 as merged.
The founder's `+merge` named only what was open, and `gh pr merge 477` was refused: "#477 is recorded
here as merged on feat/0071-suite-in-minutes, so nothing open carried it".

#471 (feat/0108-refusals) GitHub marked merged when its head reached main through
`Merge feat/0108-refusals into release/v2.29.0` and #472. No subject names #471, the remote branch
was deleted and pruned, and the clone's own branch stayed at a sibling commit that never reached
main: nothing here settles it, and the founder's word kept naming it.

The rule these hold the fix to (card 0124): a `--head` written on the `gh pr create` is the head in
any shell shape, and with none a line that moves or cannot be read is filed nowhere; the Stop asks
GitHub by number (`gh pr view <n>`), once a Stop at most, only about an open numbered record the
trunk did not settle, and only MERGED settles; the repair lists what GitHub has open once.

GitHub here is `gh` first on PATH, answering from a list of pull requests the test sets — `pr list`
(by head, base and state), `pr view` (by number, URL or head), `api .../pulls/<n>` — and writing every
call it gets to a log. The list set to `"fail"` makes every call exit 1. Each Stop that must ask is
a Stop of its own, one after another: nothing waits between them.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from vibecode_bestway import migrate, pullrequest
from vibecode_bestway.gitctx import resolve
from helpers import add_origin, another_clone, git, real_acceptance_grace, sid, stub_program
from test_a_merge_is_judged_by_its_diff import DiffCase
from test_two_pull_requests_on_one_word import LINK, TwoPullRequestsCase, github_time

SESSION = "feat/x"
DEFAULTS = "fix/founder-defaults-delegation"
REFUSALS = "feat/0108-refusals"
STACK = "feat/0107-reads-loop-dupes"

# GitHub as `gh` answers it, from the pull requests in the file FAKE_GH_STATE names, each call
# logged to FAKE_GH_LOG.
FAKE_GH = r'''
import json, os, re, subprocess, sys

VALUED = {"--json", "-q", "--jq", "-t", "--template", "-L", "--limit", "-H", "--head",
          "-B", "--base", "-s", "--state", "-S", "--search", "-A", "--author", "-l", "--label",
          "-X", "--method", "-f", "-F", "--field", "--raw-field", "--header", "--hostname"}


def main(argv):
    with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps(argv) + "\n")
    with open(os.environ["FAKE_GH_STATE"], encoding="utf-8") as handle:
        prs = json.load(handle)
    if not isinstance(prs, list):
        print("HTTP 502: Bad Gateway", file=sys.stderr)
        return 1
    args, options = [], {}
    rest = list(argv)
    while rest:
        word = rest.pop(0)
        if word in ("-R", "--repo"):
            rest.pop(0) if rest else None
        elif word.startswith("--repo="):
            continue
        elif word.startswith("--") and "=" in word:
            key, value = word.split("=", 1)
            options[key] = value
        elif word in VALUED:
            options[word] = rest.pop(0) if rest else ""
        elif word.startswith("-") and word != "-":
            options[word] = True
        else:
            args.append(word)
    fields = [f for f in str(options.get("--json") or "").split(",") if f]

    def shaped(pr):
        return {f: pr.get(f) for f in fields} if fields else pr

    if args[:2] == ["pr", "list"]:
        state = str(options.get("--state") or options.get("-s") or "open").lower()
        head = options.get("--head") or options.get("-H")
        base = options.get("--base") or options.get("-B")
        wanted = {"open": {"OPEN"}, "merged": {"MERGED"}, "closed": {"CLOSED", "MERGED"},
                  "all": {"OPEN", "MERGED", "CLOSED"}}.get(state, {"OPEN"})
        listed = [pr for pr in prs if pr["state"] in wanted
                  and (not head or pr["headRefName"] == head)
                  and (not base or pr["baseRefName"] == base)]
        print(json.dumps([shaped(pr) for pr in listed]))
        return 0
    if args[:2] == ["pr", "view"]:
        if len(args) > 2:
            selector = args[2]
        else:
            selector = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"],
                                      capture_output=True, text=True).stdout.strip()
        number = re.search(r"(?:^|/pull/)(\d+)$", selector)
        found = [pr for pr in prs if (number and pr["number"] == int(number.group(1)))
                 or (not number and pr["headRefName"] == selector)]
        if not found:
            print(f"no pull requests found for {selector}", file=sys.stderr)
            return 1
        print(json.dumps(shaped(found[-1])))
        return 0
    if args[:1] == ["api"] and len(args) > 1:
        number = re.search(r"pulls/(\d+)$", args[1])
        found = [pr for pr in prs if number and pr["number"] == int(number.group(1))]
        if not found:
            return 1
        pr = found[-1]
        print(json.dumps({"number": pr["number"], "html_url": pr["url"],
                          "state": "open" if pr["state"] == "OPEN" else "closed",
                          "merged": pr["state"] == "MERGED", "merged_at": pr.get("mergedAt"),
                          "head": {"ref": pr["headRefName"], "sha": pr.get("headRefOid")},
                          "base": {"ref": pr["baseRefName"]}}))
        return 0
    return 1


sys.exit(main(sys.argv[1:]))
'''


def pull_request(number: int, head: str, state: str = "OPEN", oid: str = "",
                 base: str = "main") -> dict:
    """One pull request as `gh --json` writes it."""
    now = github_time(time.time())
    return {"number": number, "state": state, "headRefName": head, "baseRefName": base,
            "url": LINK.format(number), "isDraft": False, "createdAt": now, "title": "t",
            "mergedAt": now if state == "MERGED" else None, "headRefOid": oid,
            "closed": state != "OPEN", "autoMergeRequest": None}


def words_of(argv: list[str]) -> list[str]:
    """A `gh` call's words, its options and their values left out."""
    words, rest = [], list(argv)
    while rest:
        word = rest.pop(0)
        if word in ("-R", "--repo", "--json", "-q", "--jq", "-t", "--template", "-L", "--limit",
                    "-s", "--state", "-H", "--head", "-B", "--base"):
            rest = rest[1:]
        elif not word.startswith("-"):
            words.append(word)
    return words


def by_number(argv: list[str]) -> bool:
    """Is this `gh` call `gh pr view <number>`, whatever options it carries?"""
    words = words_of(argv)
    return words[:2] == ["pr", "view"] and len(words) > 2 and words[2].isdigit()


def lists_the_open(argv: list[str]) -> bool:
    """Is this `gh` call `gh pr list --state open`?"""
    state = next((argv[at + 1] for at, word in enumerate(argv[:-1]) if word in ("-s", "--state")),
                 next((word.split("=", 1)[1] for word in argv if word.startswith("--state=")), ""))
    return words_of(argv)[:2] == ["pr", "list"] and state == "open"


class RecordsCase(TwoPullRequestsCase):
    """A clone with a real `origin`, GitHub's answers set by the test, the session on feat/x."""

    def setUp(self) -> None:
        super().setUp()
        git(["remote", "remove", "origin"], self.repo)
        self.origin = add_origin(self.repo, self.tmp)
        self.state = self.tmp / "github.json"
        self.log = self.tmp / "github-calls.jsonl"
        self.github([])
        stubs = self.tmp / "github"
        stubs.mkdir()
        program = stubs / "fake_gh.py"
        program.write_text(FAKE_GH, encoding="utf-8")
        stub_program(stubs, "gh", f'#!/bin/sh\nexec "{sys.executable}" "{program}" "$@"\n')
        patched = mock.patch.dict(os.environ, {
            "PATH": f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}",
            "FAKE_GH_STATE": str(self.state), "FAKE_GH_LOG": str(self.log),
        })
        patched.start()
        self.addCleanup(patched.stop)
        self.start()

    def github(self, prs) -> None:
        """What GitHub has, from now on: a list of pull requests, or "fail"."""
        self.state.write_text(json.dumps(prs), encoding="utf-8")

    def asked(self) -> list[list[str]]:
        """Every call GitHub got since the last `forget_asks`."""
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def forget_asks(self) -> None:
        self.log.write_text("", encoding="utf-8")

    def the_sessions_branch_merged(self) -> None:
        """feat/x carries work the trunk already holds, as feat/0071-suite-in-minutes did once
        #463 had merged it."""
        self.committed("x = 1\n")
        git(["push", "-q", "origin", f"{SESSION}:main"], self.repo)
        git(["fetch", "-q", "origin"], self.repo)

    def a_tree_pushed(self, name: str, branch: str, start: str = "origin/main") -> Path:
        """Another working tree of this clone, on `branch`, with one commit pushed."""
        tree = self.tmp / name
        git(["worktree", "add", "-q", "-b", branch, str(tree), start], self.repo)
        self.more_work(tree, name)
        git(["push", "-q", "-u", "origin", branch], tree)
        return tree

    def more_work(self, tree: Path, name: str, push: bool = False) -> str:
        """One more commit in `tree`; pushed when asked. Its sha."""
        (tree / "docs").mkdir(exist_ok=True)
        page = tree / "docs" / f"{name}.md"
        page.write_text(page.read_text(encoding="utf-8") + "more\n" if page.exists()
                        else f"{name}\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", f"{name}: work"], tree)
        if push:
            git(["push", "-q", "origin", "HEAD"], tree)
        return git(["rev-parse", "HEAD"], tree)

    def in_a_subshell(self, tree: Path, *options: str) -> str:
        """The line #477 was opened with, the subshell this gate's own refusals advise."""
        body = self.tmp / "prbody.md"
        body.write_text("body\n", encoding="utf-8")
        flags = " ".join(options) or f"--base main --head {DEFAULTS}"
        return (f"(cd {shlex.quote(str(tree))} && gh pr create {flags} --title 't' "
                f"--body-file {shlex.quote(str(body))} 2>&1)")

    def opening(self, command: str) -> tuple[str, str]:
        return pullrequest.opening(self.ctx(), "Bash", command, {}, str(self.repo))

    def opened_from_a_tree(self, number: int, branch: str, base: str = "main") -> None:
        """`gh pr create` naming its head, as a session opens one for a branch of another tree."""
        self.opened_in_a_shell(f"gh pr create --base {base} --head {branch} --fill", number)

    def status_line(self) -> None:
        """`vbw status`, which settles what the trunk holds before it lists anything."""
        import subprocess

        done = subprocess.run([sys.executable, str(self.plugin_bin / "vbw"), "status"],
                              cwd=str(self.repo), capture_output=True, text=True, timeout=180,
                              check=False)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def state_of(self, number: int) -> str:
        """The state the latest record carrying `number` says."""
        return next((str(row.get("state")) for row in pullrequest._records(self.ctx()).values()
                     if row.get("number") == number), "no record")


class TestAnOpeningWithoutItsNumber(RecordsCase, DiffCase):
    def test_only_the_requested_base_matches_even_when_the_head_also_targets_trunk(self):
        self.accept()
        self.write("migrations/purge.sql", "DELETE FROM audit_log;\n")
        self.commit("purge the audit log")
        self.green()
        git(["push", "-q", "-u", "origin", "feat/x"], self.repo)
        self.ran("Bash", {"command": "gh pr create --fill -Brelease"})
        self.reviewed()
        merge = {"command": "gh pr merge 1 --merge"}
        self.github("fail")
        retry = self.tool("Bash", merge)
        self.assertEqual("deny", self.decision(retry))
        self.assertIn("gh pr merge --merge", self.reason(retry))

        self.github([pull_request(2, "feat/x"), pull_request(1, "feat/x", base="release")])
        blocked = self.tool("Bash", merge)
        self.assertEqual("deny", self.decision(blocked))
        self.assertIn("+migration", self.reason(blocked))
        self.assertEqual(1, pullrequest.outstanding(self.ctx())[0]["number"])
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": "+migration"})
        merged = self.ran("Bash", merge)
        self.assertNotEqual("deny", self.decision(merged), self.reason(merged))
        self.assertEqual([], pullrequest.outstanding(self.ctx()))

    def test_stop_learns_the_number_of_the_pr_opened_into_release(self):
        self.ran("Bash", {"command": "gh pr create --fill --base release"})
        self.github([pull_request(1, "feat/x", base="release")])
        self.assertEqual(1, pullrequest.learn_missing_number(self.ctx(), "feat/x"))

    def test_a_hung_lookup_leaves_time_to_offer_the_branch_retry_before_the_hook_deadline(self):
        self.ran("Bash", {"command": "gh pr create --fill"})
        self.accept()
        real_acceptance_grace(self)
        stub_program(self.tmp / "github", "gh", "#!/bin/sh\nexec sleep 12 >/dev/null 2>&1\n")
        started = time.monotonic()
        retry = self.tool("Bash", {"command": "gh pr merge 1 --merge"})
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual("deny", self.decision(retry))
        self.assertIn("gh pr merge --merge", self.reason(retry))


class TestALineThatOpensOneElsewhereIsReadWhole(RecordsCase):
    """Criteria 1 and 2: where a line opens a pull request is read from the line, whatever shell
    shape holds it, and never guessed as the branch the session stands on."""

    def test_attached_head_and_base_reach_both_halves_of_the_opening(self):
        cases = [("fix/a", "-Hfix/a -Brelease"), ("fix/b", "-H=fix/b -B=release"),
                 ("fix/c", "--head=fix/c --base=release")]
        for number, (head, flags) in enumerate(cases, start=1):
            with self.subTest(flags=flags):
                self.opened_in_a_shell(f"gh pr create --fill {flags}", number)
                record = pullrequest.named_by(self.ctx(), number)
                self.assertIsNotNone(record)
                self.assertEqual((head, "release"), (record["branch"], record["into"]))

    def test_a_head_named_inside_a_subshell_is_the_head(self):
        tree = self.a_tree_pushed("founder-defaults", DEFAULTS)
        self.assertEqual((DEFAULTS, ""), self.opening(self.in_a_subshell(tree)))

    def test_a_head_is_read_in_every_shape_and_spelling(self):
        tree = shlex.quote(str(self.a_tree_pushed("founder-defaults", DEFAULTS)))
        create = f"gh pr create --base main --head {DEFAULTS} --fill"
        lines = [f"(cd {tree} && {create})",
                 f"{{ cd {tree} && {create}; }}",
                 f"if true; then cd {tree} && {create}; fi",
                 f"for t in {tree}; do cd \"$t\" && {create}; done",
                 f"case a in a) cd {tree} && {create};; esac",
                 *(f"(cd {tree} && gh pr create {spelling} --fill)"
                   for spelling in (f"-H {DEFAULTS}", f"--head={DEFAULTS}",
                                    f"--head avanturer:{DEFAULTS}"))]
        self.assertEqual({line: (DEFAULTS, "") for line in lines},
                         {line: self.opening(line) for line in lines})

    def test_a_base_named_inside_a_subshell_is_the_base(self):
        """What the founder's word follows once GitHub closes a stack's pull request (#293)."""
        tree = self.a_tree_pushed("founder-defaults", DEFAULTS)
        line = self.in_a_subshell(tree, f"--base {STACK} --head {DEFAULTS}")
        self.assertEqual(STACK, pullrequest.base_of("Bash", line, {}))

    def test_a_line_that_moves_elsewhere_never_opens_it_on_the_sessions_branch(self):
        """With no `--head`: filed nowhere, or under the branch of the tree it moved to."""
        tree = shlex.quote(str(self.a_tree_pushed("founder-defaults", DEFAULTS)))
        filed = {}
        for line in (f"(cd {tree} && gh pr create --fill)",
                     f"{{ cd {tree} && gh pr create --fill; }}",
                     f"if true; then cd {tree} && gh pr create --fill; fi",
                     f"for t in {tree}; do cd \"$t\" && gh pr create --fill; done",
                     f"case a in a) cd {tree} && gh pr create --fill;; esac",
                     f"f() {{ gh pr create --fill; }}; cd {tree} && f"):
            head = self.opening(line)[0]
            if head not in ("", DEFAULTS):
                filed[line] = head
        self.assertEqual({}, filed, "filed under the branch the session stands on")

    def test_a_subshell_that_opens_one_elsewhere_notes_no_opening_in_the_sessions_tree(self):
        """Noted in the session's own tree, a pull request GitHub then lists for that tree's branch
        is credited to this chat, which never opened it (`_opened_by_the_chat`, #295)."""
        tree = self.a_tree_pushed("founder-defaults", DEFAULTS)
        pullrequest.note_opening(self.ctx(), "s1", f"(cd {shlex.quote(str(tree))} && gh pr create --fill)",
                                 str(self.repo))
        openings = pullrequest._chat(self.ctx(), "s1").get("openings") or {}
        self.assertNotIn(str(self.ctx().worktree_root), openings)


class TestAnOpenPullRequestStaysOpen(RecordsCase):
    """Criteria 1 and 3, the report: #477, open on GitHub, recorded as merged on the branch the
    session stood on, and refused under the founder's `+merge`."""

    def opened_477(self) -> None:
        self.the_sessions_branch_merged()
        tree = self.a_tree_pushed("founder-defaults", DEFAULTS)
        self.github([pull_request(477, DEFAULTS)])
        self.opened_in_a_shell(self.in_a_subshell(tree), 477)

    def test_the_report(self):
        self.opened_477()
        self.stop("Opened #477. Say +merge.")
        self.accept()
        record = pullrequest.named_by(self.ctx(), 477)
        self.assertIsNotNone(record, "#477 is open on GitHub and is recorded here as "
                             f"{pullrequest._records(self.ctx()).get(SESSION, {}).get('state')} "
                             f"on {SESSION}")
        self.assertEqual((DEFAULTS, pullrequest.OPEN), (record["branch"], record["state"]))
        self.assertEqual(pullrequest.POOLED, pullrequest.acceptance(self.ctx(), record, 477))

    def test_nothing_is_filed_under_the_branch_the_session_stands_on(self):
        self.opened_477()
        self.assertNotIn(SESSION, pullrequest._records(self.ctx()))


class TestAPullRequestGitHubMergedLeavesTheWord(RecordsCase):
    """Criterion 4: a pull request GitHub merged is recorded as merged at the next Stop, asked by
    its number, and the founder's word stops naming it."""

    def test_the_report(self):
        """#471, merged on GitHub through a release branch's merge that names no number, its
        remote branch deleted, the clone's own branch on a commit that never reached main."""
        tree = self.a_tree_pushed("refusals", REFUSALS)
        self.github([pull_request(471, REFUSALS)])
        self.opened_from_a_tree(471, REFUSALS)
        self.stop("Opened #471. Say +merge.")
        self.accept()
        entry = pullrequest._entry(self.record(REFUSALS))
        self.assertIn(entry, pullrequest._pool(self.ctx()), "the word named it while it was open")
        # The review's commit was pushed from elsewhere; the clone's own branch took another.
        elsewhere = another_clone(self.origin, self.tmp / "elsewhere")
        git(["checkout", "-q", REFUSALS], elsewhere)
        pushed = self.more_work(elsewhere, "refusals", push=True)
        self.more_work(tree, "refusals")
        git(["fetch", "-q", "origin"], self.repo)
        # GitHub's head reaches main through a release, by merges that name no #471.
        git(["checkout", "-q", "-b", "release/v2.29.0", "origin/main"], elsewhere)
        git(["merge", "-q", "--no-ff", REFUSALS, "-m",
             f"Merge {REFUSALS} into release/v2.29.0"], elsewhere)
        git(["checkout", "-q", "main"], elsewhere)
        git(["merge", "-q", "--no-ff", "release/v2.29.0", "-m",
             "Merge pull request #472 from o/release/v2.29.0"], elsewhere)
        git(["push", "-q", "origin", "main"], elsewhere)
        git(["push", "-q", "origin", "--delete", REFUSALS], elsewhere)
        git(["fetch", "-q", "--prune", "origin"], self.repo)
        self.github([pull_request(471, REFUSALS, state="MERGED", oid=pushed)])
        self.stop()
        self.accept()
        self.assertEqual(pullrequest.MERGED, self.record(REFUSALS)["state"])
        self.assertNotIn(471, [row.get("number") for row in pullrequest.outstanding(self.ctx())])
        self.assertNotIn(entry, pullrequest._pool(self.ctx()),
                         "the founder's word still names #471, which GitHub merged")

    def test_one_merged_into_another_base_is_merged_and_leaves_the_word(self):
        """A stack's pull request, merged by GitHub into the branch below it, not into main."""
        git(["push", "-q", "origin", f"main:{STACK}"], self.repo)
        git(["fetch", "-q", "origin"], self.repo)
        self.a_tree_pushed("refusals", REFUSALS, start=f"origin/{STACK}")
        self.github([pull_request(471, REFUSALS, base=STACK)])
        self.opened_from_a_tree(471, REFUSALS, base=STACK)
        self.stop("Opened #471. Say +merge.")
        self.accept()
        entry = pullrequest._entry(self.record(REFUSALS))
        self.assertIn(entry, pullrequest._pool(self.ctx()), "the word named it while it was open")
        elsewhere = another_clone(self.origin, self.tmp / "elsewhere")
        git(["checkout", "-q", STACK], elsewhere)
        git(["merge", "-q", "--no-ff", f"origin/{REFUSALS}", "-m",
             f"Merge pull request #471 from o/{REFUSALS}"], elsewhere)
        git(["push", "-q", "origin", STACK], elsewhere)
        git(["push", "-q", "origin", "--delete", REFUSALS], elsewhere)
        git(["fetch", "-q", "--prune", "origin"], self.repo)
        self.github([pull_request(471, REFUSALS, state="MERGED", base=STACK)])
        self.stop()
        self.accept()
        self.assertEqual(pullrequest.MERGED, self.record(REFUSALS)["state"])
        self.assertNotIn(entry, pullrequest._pool(self.ctx()),
                         "the founder's word still names #471, which GitHub merged")

    def test_the_number_is_asked_not_the_branch(self):
        """The branch carried on after #470 merged and #471 is open on it: asked by the branch,
        GitHub answers about #470."""
        tree = self.a_tree_pushed("refusals", REFUSALS)
        self.opened_from_a_tree(470, REFUSALS)
        pullrequest.settle(self.ctx(), REFUSALS, pullrequest.MERGED)
        self.more_work(tree, "refusals", push=True)
        self.opened_from_a_tree(471, REFUSALS)
        self.assertEqual((471, pullrequest.OPEN),
                         (self.record(REFUSALS)["number"], self.record(REFUSALS)["state"]))
        self.github([pull_request(471, REFUSALS), pull_request(470, REFUSALS, state="MERGED")])
        self.stop()
        self.assertEqual(pullrequest.OPEN, self.record(REFUSALS)["state"],
                         "#471 is open on GitHub; #470, merged, is on the same branch")
        self.github([pull_request(471, REFUSALS, state="MERGED"),
                     pull_request(470, REFUSALS, state="MERGED")])
        self.stop()
        self.assertEqual(pullrequest.MERGED, self.record(REFUSALS)["state"])

    def test_only_merged_settles_it(self):
        """Closed, or no answer, changes nothing; merged settles it."""
        self.a_tree_pushed("refusals", REFUSALS)
        self.opened_from_a_tree(471, REFUSALS)
        for github, said in (([pull_request(471, REFUSALS, state="CLOSED")], "GitHub says CLOSED"),
                             ("fail", "gh exits 1")):
            self.github(github)
            self.stop()
            self.assertEqual(pullrequest.OPEN, self.record(REFUSALS)["state"], said)
        self.github([pull_request(471, REFUSALS, state="MERGED")])
        self.stop()
        self.assertEqual(pullrequest.MERGED, self.record(REFUSALS)["state"])


class TestGitHubIsAskedOnceAStopAndNowhereElse(RecordsCase):
    """Criterion 4: the Stop asks, by number, at most once; a session start, the status line and
    a Stop with nothing to ask never call GitHub."""

    def test_the_stop_asks_by_number_and_a_start_and_the_status_line_never(self):
        self.a_tree_pushed("refusals", REFUSALS)
        self.github([pull_request(471, REFUSALS)])
        self.opened_from_a_tree(471, REFUSALS)
        self.github([pull_request(471, REFUSALS, state="MERGED")])
        self.forget_asks()
        self.start()
        self.assertEqual([], self.asked(), "a session start asked GitHub")
        self.status_line()
        self.assertEqual([], self.asked(), "the status line asked GitHub")
        self.assertEqual(pullrequest.OPEN, self.record(REFUSALS)["state"])
        self.stop()
        calls = self.asked()
        self.assertLessEqual(len(calls), 1, calls)
        self.assertTrue(all(by_number(call) for call in calls), calls)
        self.assertEqual(pullrequest.MERGED, self.record(REFUSALS)["state"])

    def test_a_stop_asks_nothing_while_nothing_numbered_is_unsettled(self):
        """One the trunk settles and one with no number: nothing to ask. Then one to ask."""
        trunk = self.a_tree_pushed("cuts", "feat/0105-cuts")
        self.opened_from_a_tree(463, "feat/0105-cuts")
        git(["push", "-q", "origin", "feat/0105-cuts:main"], trunk)
        git(["fetch", "-q", "origin"], self.repo)
        self.a_tree_pushed("diet", "feat/0101-context-diet")
        self.tool("Bash", {"command": "gh pr create --base main --head feat/0101-context-diet --fill"})
        self.assertFalse(self.record("feat/0101-context-diet").get("number"), "filed with no number")
        self.github([pull_request(463, "feat/0105-cuts", state="MERGED")])
        self.forget_asks()
        self.stop()
        self.assertEqual(pullrequest.MERGED, self.state_of(463), "the trunk holds its work")
        self.assertEqual([], self.asked(), "nothing numbered was left to ask about")
        self.a_tree_pushed("refusals", REFUSALS)
        self.opened_from_a_tree(471, REFUSALS)
        self.github([pull_request(463, "feat/0105-cuts", state="MERGED"),
                     pull_request(471, REFUSALS, state="MERGED")])
        self.forget_asks()
        self.stop()
        self.assertEqual(1, len(self.asked()), self.asked())
        self.assertEqual(pullrequest.MERGED, self.state_of(471))

    def test_two_to_ask_are_asked_one_a_stop(self):
        self.a_tree_pushed("refusals", REFUSALS)
        self.a_tree_pushed("loop", STACK)
        self.opened_from_a_tree(471, REFUSALS)
        self.opened_from_a_tree(470, STACK)
        self.github([pull_request(471, REFUSALS, state="MERGED"),
                     pull_request(470, STACK, state="MERGED")])
        self.forget_asks()
        self.stop()
        self.assertLessEqual(len(self.asked()), 1, self.asked())
        self.assertEqual(1, [self.state_of(471), self.state_of(470)].count(pullrequest.MERGED))


class TestTheRecordsTheIncidentLeftAreRepaired(RecordsCase):
    """Criterion 5: the clone the incident left, upgraded. #477 is recorded as merged on the
    session's branch while GitHub has it open on its own; feat/x had #463, merged, before it."""

    def the_incident_left(self, where: Path) -> None:
        """The rows the old version wrote, in the clone at `where`."""
        ctx = resolve(where)
        opened = time.time() - 1800
        chat = sid(where, "s1")
        earlier = {"branch": SESSION, "base": "main", "number": 463, "url": "",
                   "session_id": chat, "opened_at": opened - 86400, "draft": False,
                   "handed_off_at": 0.0, "into": "main"}
        pullrequest._write(ctx, {**earlier, "state": pullrequest.OPEN})
        pullrequest._write(ctx, {**earlier, "state": pullrequest.MERGED,
                                 "settled_at": opened - 3600})
        other = {**earlier, "branch": "feat/0105-cuts", "number": 460}
        pullrequest._write(ctx, {**other, "state": pullrequest.MERGED, "settled_at": opened})
        left = {**earlier, "number": 477, "opened_at": opened}
        pullrequest._write(ctx, {**left, "state": pullrequest.OPEN})
        pullrequest._write(ctx, {**left, "state": pullrequest.MERGED,
                                 "settled_at": opened + 1200})

    def test_the_founders_clone(self):
        self.the_sessions_branch_merged()
        self.a_tree_pushed("founder-defaults", DEFAULTS)
        self.github([pull_request(477, DEFAULTS), pull_request(463, SESSION, state="MERGED"),
                     pull_request(460, "feat/0105-cuts", state="MERGED")])
        self.the_incident_left(self.repo)
        self.forget_asks()
        migrate.repair(self.ctx())
        calls = self.asked()
        self.assertEqual(1, len(calls), calls)
        self.assertTrue(lists_the_open(calls[0]), calls)
        records = pullrequest._records(self.ctx())
        self.assertEqual((463, pullrequest.MERGED),
                         (records[SESSION]["number"], records[SESSION]["state"]),
                         "the session's branch gets back the record it had before #477")
        self.assertEqual(pullrequest.MERGED, records["feat/0105-cuts"]["state"],
                         "GitHub does not list #460 as open")
        record = pullrequest.named_by(self.ctx(), 477)
        self.assertIsNotNone(record, "#477 is still recorded here as merged")
        self.assertEqual((DEFAULTS, pullrequest.OPEN, sid(self.repo, "s1")),
                         (record["branch"], record["state"], record["session_id"]))
        self.stop()
        self.accept()
        self.assertEqual(pullrequest.POOLED, pullrequest.acceptance(
            self.ctx(), pullrequest.named_by(self.ctx(), 477), 477))

    def test_with_no_gh_the_repair_changes_nothing(self):
        """The same rows in two clones: upgraded with no `gh` on PATH, nothing moves; with it, #477
        is open again."""
        self.the_sessions_branch_merged()
        self.a_tree_pushed("founder-defaults", DEFAULTS)
        self.github([pull_request(477, DEFAULTS)])
        upgraded = another_clone(self.origin, self.tmp / "upgraded")
        self.the_incident_left(self.repo)
        self.the_incident_left(upgraded)
        before = pullrequest._records(self.ctx())
        no_gh = self.tmp / "no-gh"
        no_gh.mkdir()
        try:
            os.symlink(shutil.which("git"), no_gh / Path(shutil.which("git")).name)
        except (OSError, TypeError):
            raise unittest.SkipTest("no git to put on a PATH without gh")
        with mock.patch.dict(os.environ, {"PATH": str(no_gh)}):
            self.assertIsNone(shutil.which("gh"))
            migrate.repair(self.ctx())
        self.assertEqual(before, pullrequest._records(self.ctx()))
        migrate.repair(resolve(upgraded))
        record = pullrequest.named_by(resolve(upgraded), 477)
        self.assertIsNotNone(record, "with gh, #477 is still recorded here as merged")
        self.assertEqual((DEFAULTS, pullrequest.OPEN), (record["branch"], record["state"]))
