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

GitHub here is `gh` first on PATH, answering from a list of pull requests the test sets: `pr list`
(by head, base and state), `pr view` (by number, URL or head) and `api .../pulls/<n>`.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import time
from pathlib import Path
from unittest import mock

from helpers import add_origin, another_clone, git, sid, stub_program
from test_two_pull_requests_on_one_word import LINK, TwoPullRequestsCase, github_time

from claude_bestpractice import config, migrate, pullrequest

SESSION = "feat/x"
DEFAULTS = "fix/founder-defaults-delegation"
REFUSALS = "feat/0108-refusals"

# GitHub as `gh` answers it, from the pull requests in the file FAKE_GH_STATE names.
FAKE_GH = r'''
import json, os, re, subprocess, sys

VALUED = {"--json", "-q", "--jq", "-t", "--template", "-L", "--limit", "-H", "--head",
          "-B", "--base", "-s", "--state", "-S", "--search", "-A", "--author", "-l", "--label",
          "-X", "--method", "-f", "-F", "--field", "--raw-field", "-H", "--header", "--hostname"}


def main(argv):
    with open(os.environ["FAKE_GH_STATE"], encoding="utf-8") as handle:
        prs = json.load(handle)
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


def pull_request(number: int, head: str, state: str = "OPEN", oid: str = "") -> dict:
    """One pull request as `gh --json` writes it."""
    now = github_time(time.time())
    return {"number": number, "state": state, "headRefName": head, "baseRefName": "main",
            "url": LINK.format(number), "isDraft": False, "createdAt": now, "title": "t",
            "mergedAt": now if state == "MERGED" else None, "headRefOid": oid,
            "closed": state != "OPEN", "autoMergeRequest": None}


class RecordsCase(TwoPullRequestsCase):
    """A clone with a real `origin`, GitHub's answers set by the test, the session on feat/x."""

    def setUp(self) -> None:
        super().setUp()
        git(["remote", "remove", "origin"], self.repo)
        self.origin = add_origin(self.repo, self.tmp)
        self.state = self.tmp / "github.json"
        self.github([])
        stubs = self.tmp / "github"
        stubs.mkdir()
        program = stubs / "fake_gh.py"
        program.write_text(FAKE_GH, encoding="utf-8")
        stub_program(stubs, "gh", f'#!/bin/sh\nexec "{sys.executable}" "{program}" "$@"\n')
        patched = mock.patch.dict(os.environ, {
            "PATH": f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}",
            "FAKE_GH_STATE": str(self.state),
        })
        patched.start()
        self.addCleanup(patched.stop)
        self.start()

    def github(self, prs: list[dict]) -> None:
        """What GitHub has, from now on."""
        self.state.write_text(json.dumps(prs), encoding="utf-8")

    def the_sessions_branch_merged(self) -> None:
        """feat/x carries work the trunk already holds, as feat/0071-suite-in-minutes did once
        #463 had merged it."""
        self.committed("x = 1\n")
        git(["push", "-q", "origin", f"{SESSION}:main"], self.repo)
        git(["fetch", "-q", "origin"], self.repo)

    def a_tree_pushed(self, name: str, branch: str) -> Path:
        """Another working tree of this clone, on `branch`, with one commit pushed."""
        tree = self.tmp / name
        git(["worktree", "add", "-q", "-b", branch, str(tree), "origin/main"], self.repo)
        (tree / "docs").mkdir(exist_ok=True)
        (tree / "docs" / f"{name}.md").write_text(f"{name}\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", f"{branch}: work"], tree)
        git(["push", "-q", "-u", "origin", branch], tree)
        return tree

    def in_a_subshell(self, tree: Path, *options: str) -> str:
        """The line #477 was opened with, the subshell this gate's own refusals advise."""
        body = self.tmp / "prbody.md"
        body.write_text("body\n", encoding="utf-8")
        flags = " ".join(options) or f"--base main --head {DEFAULTS}"
        return (f"(cd {shlex.quote(str(tree))} && gh pr create {flags} --title 't' "
                f"--body-file {shlex.quote(str(body))} 2>&1)")

    def opening(self, command: str) -> tuple[str, str]:
        return pullrequest.opening(self.ctx(), "Bash", command, {}, str(self.repo))


class TestALineThatOpensOneElsewhereIsReadWhole(RecordsCase):
    """Criteria 1 and 2: where a line opens a pull request is read from the line, whatever shell
    shape holds it, and never guessed as the branch the session stands on."""

    def test_a_head_named_inside_a_subshell_is_the_head(self):
        tree = self.a_tree_pushed("founder-defaults", DEFAULTS)
        self.assertEqual((DEFAULTS, ""), self.opening(self.in_a_subshell(tree)))

    def test_a_base_named_inside_a_subshell_is_the_base(self):
        """What the founder's word follows once GitHub closes a stack's pull request (#293)."""
        tree = self.a_tree_pushed("founder-defaults", DEFAULTS)
        line = self.in_a_subshell(tree, f"--base feat/0107-reads-loop-dupes --head {DEFAULTS}")
        self.assertEqual("feat/0107-reads-loop-dupes", pullrequest.base_of("Bash", line, {}))

    def test_a_line_that_moves_elsewhere_never_opens_it_on_the_sessions_branch(self):
        tree = shlex.quote(str(self.a_tree_pushed("founder-defaults", DEFAULTS)))
        for line in (f"(cd {tree} && gh pr create --fill)",
                     f"{{ cd {tree} && gh pr create --fill; }}",
                     f"if true; then cd {tree} && gh pr create --fill; fi",
                     f"for t in {tree}; do cd \"$t\" && gh pr create --fill; done",
                     f"case a in a) cd {tree} && gh pr create --fill;; esac",
                     f"f() {{ gh pr create --fill; }}; cd {tree} && f"):
            with self.subTest(line=line):
                self.assertNotEqual(SESSION, self.opening(line)[0])


class TestAnOpenPullRequestStaysOpen(RecordsCase):
    """Criterion 1 and 3, the report: #477, open on GitHub, recorded as merged on the branch the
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
    """Criterion 4, the report: #471, merged on GitHub through a release branch's merge that names
    no number, its remote branch deleted, the clone's own branch on a commit that never reached
    main. It stayed open here and the founder's word kept naming it."""

    def test_the_report(self):
        tree = self.a_tree_pushed("refusals", REFUSALS)
        self.github([pull_request(471, REFUSALS)])
        self.opened_in_a_shell(f"gh pr create --base main --head {REFUSALS} --fill", 471)
        self.stop("Opened #471. Say +merge.")
        self.accept()
        entry = pullrequest._entry(self.record(REFUSALS))
        self.assertIn(entry, pullrequest._pool(self.ctx()), "the word named it while it was open")
        # The review's commit was pushed from elsewhere; the clone's own branch took another.
        elsewhere = another_clone(self.origin, self.tmp / "elsewhere")
        git(["checkout", "-q", REFUSALS], elsewhere)
        (elsewhere / "docs" / "review.md").write_text("pushed\n", encoding="utf-8")
        git(["add", "-A"], elsewhere)
        git(["commit", "-qm", "#471 review"], elsewhere)
        git(["push", "-q", "origin", REFUSALS], elsewhere)
        pushed = git(["rev-parse", "HEAD"], elsewhere)
        (tree / "docs" / "review.md").write_text("never pushed\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "#471 review 1"], tree)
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


class TestTheRecordsTheIncidentLeftAreRepaired(RecordsCase):
    """Criterion 5: the clone the incident left, upgraded. #477 is recorded as merged on the
    session's branch while GitHub has it open on its own; the founder's next word names it."""

    def test_the_founders_clone(self):
        self.the_sessions_branch_merged()
        self.a_tree_pushed("founder-defaults", DEFAULTS)
        self.github([pull_request(477, DEFAULTS)])
        opened = time.time() - 1800
        left = {"branch": SESSION, "base": "main", "number": 477, "url": "",
                "session_id": sid(self.repo, "s1"), "opened_at": opened, "draft": False,
                "handed_off_at": 0.0, "into": "main"}
        pullrequest._write(self.ctx(), {**left, "state": pullrequest.OPEN})
        pullrequest._write(self.ctx(), {**left, "state": pullrequest.MERGED,
                                        "settled_at": opened + 1200})
        migrate.repair(self.ctx())
        self.stop()
        self.accept()
        record = pullrequest.named_by(self.ctx(), 477)
        self.assertIsNotNone(record, "#477 is still recorded here as merged")
        self.assertEqual((DEFAULTS, pullrequest.OPEN), (record["branch"], record["state"]))
        self.assertEqual(pullrequest.POOLED, pullrequest.acceptance(self.ctx(), record, 477))
