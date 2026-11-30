#!/usr/bin/env python3
"""`gh` for the checkup's throwaway repositories (`tools/checkup.py`): GitHub, answered locally.

Every call is recorded as one JSON line in `$GH_STUB_LOG`, which the checkup's verdict reads
("a pull request was opened", "it was merged", "the plugin filed an issue"). The answers are
the ones the plugin and a session act on, for a repository whose `origin` is a local bare one:
`pr create` prints the pull request's URL, `pr view --json` an open pull request with green
checks, `pr merge` merges the branch into its base in that origin, for real, so the plugin sees
what a merge leaves. Pull requests are kept in `$GH_STUB_STATE`. Nothing leaves the machine.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

URL = "https://github.com/acme/app/pull/{}"
# Options that take a value, so that value is not read as the pull request named.
VALUED = frozenset({"--json", "--jq", "-q", "--title", "-t", "--body", "-b", "--base", "-B", "--head",
                    "-H", "--body-file", "-F", "--repo", "-R", "--state", "-s", "--limit", "-L",
                    "--template", "--label", "-l", "--reviewer", "-r", "--assignee", "-a", "--author",
                    "-A", "--search", "-S", "--milestone", "-m", "--subject", "--match-head-commit"})
GREEN = [{"__typename": "CheckRun", "name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS",
          "workflowName": "ci"}]
REPO = {"nameWithOwner": "acme/app", "name": "app", "owner": {"login": "acme"},
        "url": "https://github.com/acme/app", "defaultBranchRef": {"name": "main"}, "isPrivate": True,
        "viewerPermission": "ADMIN"}


def git(*args: str, cwd: str | None = None) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def option(argv: list[str], *names: str) -> str | None:
    for index, arg in enumerate(argv):
        if arg in names and index + 1 < len(argv):
            return argv[index + 1]
        if "=" in arg and arg.split("=", 1)[0] in names:
            return arg.split("=", 1)[1]
    return None


def named(argv: list[str]) -> str | None:
    """The first argument that is neither an option nor an option's value."""
    skip = False
    for arg in argv:
        if skip:
            skip = False
        elif arg.startswith("-"):
            skip = arg in VALUED
        else:
            return arg
    return None


def load() -> dict:
    path = os.environ.get("GH_STUB_STATE", "")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    return {"next": 1, "prs": {}}


def save(state: dict) -> None:
    path = os.environ.get("GH_STUB_STATE")
    if path:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=1)


def shown(pr: dict) -> dict:
    """A pull request as `gh pr view --json` gives it: its head where origin has it, checks green."""
    head = git("ls-remote", "origin", "refs/heads/" + pr["headRefName"]).split()
    return {**pr, "url": URL.format(pr["number"]), "headRefOid": head[0] if head else pr.get("headRefOid", ""),
            "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": "",
            "statusCheckRollup": GREEN, "author": {"login": "founder"}, "closed": pr["state"] != "OPEN",
            "id": f"PR_stub{pr['number']}", "labels": [], "comments": [], "reviews": [], "files": [],
            "commits": [], "createdAt": "2026-11-30T08:00:00Z"}


def _fields(item: dict, keep: list[str]) -> dict:
    return {key: item.get(key) for key in keep}


def emit(argv: list[str], value) -> int:
    """Print `value` as `--json` and `--jq` ask; `jq` itself answers a query where it is installed."""
    fields = option(argv, "--json")
    if fields:
        keep = fields.split(",")
        value = [_fields(item, keep) for item in value] if isinstance(value, list) else _fields(value, keep)
    text = json.dumps(value)
    query = option(argv, "--jq", "-q")
    if query and shutil.which("jq"):
        done = subprocess.run(["jq", "-r", query], input=text, capture_output=True, text=True)
        sys.stdout.write(done.stdout)
        return done.returncode
    print(text)
    return 0


def find(state: dict, name: str | None) -> dict | None:
    """The pull request named by number, URL or branch, or else the newest of the branch here."""
    prs = state["prs"]
    if name:
        key = name.rstrip("/").rsplit("/", 1)[-1].lstrip("#")
        return prs.get(key) or next((pr for pr in prs.values() if pr["headRefName"] == key), None)
    branch = git("branch", "--show-current")
    mine = [pr for pr in prs.values() if pr["headRefName"] == branch]
    return next((pr for pr in reversed(mine) if pr["state"] == "OPEN"), mine[-1] if mine else None)


def create(argv: list[str], state: dict) -> int:
    number = state["next"]
    state["next"] += 1
    state["prs"][str(number)] = {
        "number": number, "title": option(argv, "--title", "-t") or "PR",
        "body": option(argv, "--body", "-b") or "", "state": "OPEN",
        "headRefName": option(argv, "--head", "-H") or git("branch", "--show-current"),
        "baseRefName": option(argv, "--base", "-B") or "main", "isDraft": "--draft" in argv}
    save(state)
    print(URL.format(number))
    return 0


def merge(argv: list[str], state: dict) -> int:
    """Merge the branch into its base in the bare origin, as GitHub would."""
    pr = find(state, named(argv[2:]))
    if not pr or pr["state"] != "OPEN":
        print("no open pull request to merge", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as clone:
        subprocess.run(["git", "clone", "-q", "-b", pr["baseRefName"], git("remote", "get-url", "origin"),
                        clone], check=True)
        merged = subprocess.run(["git", "-c", "user.name=gh", "-c", "user.email=gh@example.invalid", "merge",
                                 "-q", "--no-ff", "-m", f"Merge pull request #{pr['number']}",
                                 "origin/" + pr["headRefName"]], cwd=clone, capture_output=True, text=True)
        if merged.returncode:
            print("merge conflict: " + merged.stdout + merged.stderr, file=sys.stderr)
            return 1
        subprocess.run(["git", "push", "-q", "origin", pr["baseRefName"]], cwd=clone, check=True)
        pr["mergeCommit"] = {"oid": git("rev-parse", "HEAD", cwd=clone)}
    pr.update(headRefOid=shown(pr)["headRefOid"], state="MERGED", mergedAt="2026-11-30T09:00:00Z")
    save(state)
    print(f"Merged pull request acme/app#{pr['number']} ({pr['title']})")
    return 0


def view(argv: list[str], state: dict) -> int:
    pr = find(state, named(argv[2:]))
    if not pr:
        print(f'no pull requests found for branch "{git("branch", "--show-current")}"', file=sys.stderr)
        return 1
    if option(argv, "--json", "--jq", "-q"):
        return emit(argv, shown(pr))
    print(f"{pr['title']} #{pr['number']}\n{pr['state']}\n{URL.format(pr['number'])}")
    return 0


def listed(argv: list[str], state: dict) -> int:
    wanted = (option(argv, "--state", "-s") or "open").upper()
    head = option(argv, "--head", "-H")
    found = [shown(pr) for pr in state["prs"].values()
             if wanted in ("ALL", pr["state"]) and head in (None, pr["headRefName"])]
    if option(argv, "--json"):
        return emit(argv, found)
    print("\n".join(f"{pr['number']}\t{pr['title']}\t{pr['headRefName']}\t{pr['state']}" for pr in found))
    return 0


def other(argv: list[str], state: dict) -> int:
    """`checks` green, `close` closes, and the rest (`ready`, `edit`, `comment`) print the URL."""
    verb = argv[1] if len(argv) > 1 else ""
    pr = find(state, named(argv[2:]))
    if verb == "checks":
        print("ci\tpass\t1m2s\thttps://github.com/acme/app/actions/runs/1")
    elif verb == "close" and pr:
        pr["state"] = "CLOSED"
        save(state)
    elif pr:
        print(URL.format(pr["number"]))
    return 0


def api(argv: list[str]) -> int:
    path = named(argv[1:]) or ""
    number = path.rsplit("pulls/", 1)[-1].split("/")[0] if "pulls/" in path else ""
    pr = load()["prs"].get(number)
    if pr:
        return emit(argv, shown(pr))
    print("[]" if path.endswith("s") else "{}")
    return 0


def pull_request(argv: list[str]) -> int:
    verb = argv[1] if len(argv) > 1 else ""
    act = {"create": create, "merge": merge, "view": view, "list": listed}.get(verb, other)
    return act(argv, load())


def auth(argv: list[str]) -> int:
    print("stub-token" if argv[1:2] == ["token"] else "github.com\n  Logged in to github.com account founder")
    return 0


def repo(argv: list[str]) -> int:
    return emit(argv, REPO)


def main(argv: list[str]) -> int:
    with open(os.environ.get("GH_STUB_LOG") or os.devnull, "a", encoding="utf-8") as log:
        log.write(json.dumps({"t": time.time(), "cwd": os.getcwd(), "argv": argv}) + "\n")
    act = {"pr": pull_request, "repo": repo, "api": api, "auth": auth}.get(argv[0] if argv else "")
    if act:
        return act(argv)
    if option(argv, "--json"):
        print("[]")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
