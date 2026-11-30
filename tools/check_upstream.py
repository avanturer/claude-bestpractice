#!/usr/bin/env python3
"""Name each copy of another repository's files whose upstream has changed since: a pack's
skills, and the credential formats vendored from gitleaks (`secretformats`, decision 0142).

A pack ships copies, never links: a copy is reviewed, held to this repository's checks and
trimmed to its budget, and a link would load whatever the upstream pushed last, with the
agent's permissions (decision 0101). The cost of a copy is that it ages. Each one says where
it came from and at which commit (`metadata.upstream`, `metadata.commit`), and this asks
GitHub whether the upstream's folder has moved past that commit.

Run weekly by `.github/workflows/upstream.yml`: what moved is rebuilt by
`tools/refresh_upstream.py` (`drift` here is what it reads) into one pull request, and what it
could not rebuild goes in one issue, each line with the command that rebuilds the copy from its
entry in `tools/vendored.json`. Either way the change is read before it is merged, because a
skill's text is instructions to an agent.

Exit 0: nothing moved. 1: something moved, listed. 2: GitHub could not be asked.
"""

from __future__ import annotations

import ast
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin" / "lib"))

from claude_bestpractice import skills  # noqa: E402

API = "https://api.github.com"

Fetch = Callable[[str], object]


class Moved(NamedTuple):
    """A copy whose upstream folder changed after the commit it was taken at."""

    path: Path      # the copy: a pack skill's SKILL.md, or `secretformats.py`
    owner: str
    repo: str
    folder: str     # the copied folder or file in the upstream
    commit: str     # the commit the copy was taken at
    refresh: str    # the command that rebuilds the copy by hand
    said: str       # how it moved, with the compare link


def fetch(url: str) -> object:
    """One GET of GitHub's REST API, with the workflow's token where there is one."""
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "claude-bestpractice-upstream-check",
    })
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def moved(owner: str, repo: str, folder: str, commit: str, get: Fetch = fetch) -> str:
    """How the upstream's `folder` moved past `commit` on its default branch: "" when it has
    not, else a line saying how and where to read the change."""
    base = f"{API}/repos/{owner}/{repo}"
    default = _field(get(base), "default_branch")
    query = urllib.parse.urlencode({"path": folder, "sha": default, "per_page": 1})
    latest = get(f"{base}/commits?{query}")
    if not isinstance(latest, list) or not latest:
        return f"`{folder}` is gone from {owner}/{repo}@{default}"
    last = _field(latest[0], "sha")
    if last == commit:
        return ""
    status = _field(get(f"{base}/compare/{commit}...{last}"), "status")
    if status in ("behind", "identical"):
        return ""
    return (f"`{folder}` changed after {commit[:12]} ({status}): "
            f"https://github.com/{owner}/{repo}/compare/{commit}...{last}")


def _field(answer: object, key: str) -> str:
    if not isinstance(answer, dict) or not isinstance(answer.get(key), str):
        raise ValueError(f"GitHub's answer has no `{key}`")
    return answer[key]


def copies() -> list[tuple[Path, tuple[str, str, str, str], str]]:
    """Each copy of another repository's files with (owner, repo, path, commit) it was taken
    from and the command that rebuilds it: a pack's skills, and gitleaks' credential formats."""
    found = [(path, source, f"python3 tools/vendor_skill.py {path.parent.name} --checkout "
                            f"<a clone of {source[0]}/{source[1]}>")
             for path in sorted(ROOT.glob("packs/*/skills/*/SKILL.md"))
             if (source := skills.upstream(path)) is not None]
    formats = ROOT / "plugin" / "lib" / "claude_bestpractice" / "secretformats.py"
    if formats.is_file():
        upstream = _assigned(formats, "UPSTREAM")
        owner, repo = upstream["repo"].split("/", 1)
        found.append((formats, (owner, repo, upstream["path"], upstream["commit"]),
                      "python3 tools/vendor_gitleaks.py <its config and LICENSE at the new commit> "
                      "--commit <the new commit>"))
    return found


def _assigned(path: Path, name: str) -> dict:
    """The literal `name` is assigned in the module at `path`, read without importing it."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(target, "id", "") == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError(f"{path.name} assigns no {name}")


def drift(get: Fetch = fetch) -> tuple[list[Moved], list[str], int]:
    """The copies whose upstream moved, a line for each upstream that could not be asked, and
    how many copies there are. `tools/refresh_upstream.py` rebuilds what this finds."""
    found = copies()
    changed, failed = [], []
    for path, (owner, repo, folder, commit), refresh in found:
        try:
            said = moved(owner, repo, folder, commit, get)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            failed.append(f"- {path.relative_to(ROOT)}: {owner}/{repo} could not be asked ({exc})")
            continue
        if said:
            changed.append(Moved(path, owner, repo, folder, commit, refresh, said))
    return changed, failed, len(found)


def main(get: Fetch = fetch) -> int:
    changed, failed, count = drift(get)
    if not count:
        print("upstream: no pack skill is a copy of another repository's")
        return 0
    for copy in changed:
        print(f"- {copy.path.relative_to(ROOT)}: {copy.said}. Refresh: `{copy.refresh}`")
    for line in failed:
        print(line)
    print(f"upstream: {count} cop(ies), {len(changed)} changed upstream, "
          f"{len(failed)} not asked")
    return 1 if changed else 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
