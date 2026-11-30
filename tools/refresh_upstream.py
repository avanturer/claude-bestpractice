#!/usr/bin/env python3
"""Rebuild each pack skill whose upstream moved, for the one pull request a session reviews.

    python3 tools/refresh_upstream.py --clones DIR --body FILE --left FILE

`.github/workflows/upstream.yml` runs this weekly once `check_upstream.py` has found a moved
copy (#449: four at once took a session to clone, vendor and bump by hand). Each moved pack
skill is rebuilt by `vendor_skill.vendor` from its entry in `tools/vendored.json`, on a clone
of its upstream made into DIR once per repository, and its pack's patch version is raised in
its `plugin.json` and its marketplace entry, once per pack.

--body gets the pull request's text: each copy, the upstream's commits to its folder since the
pinned one (indented, so the upstream's words stay quoted and never become markup or a
mention), the compare link, and a changed licence called out. --left gets what was not taken
in, each line with why, for the issue: a copy the vendor tool refused (a patch that no longer
fits, a licence, a link out of the clone) is left exactly as shipped, and a copy that is no pack
skill (gitleaks' formats, `vendor_gitleaks.py`) is named with the command that rebuilds it.

Nothing here commits, pushes or merges. The workflow commits the tree to one branch and opens or
updates one pull request; a session reads the diff before merging, because a skill's text is
instructions to every session that loads it (decision 0100).

Exit 0: nothing left for a hand. 1 (`LEFT`): something is, written to --left, and the copies
that were rebuilt are fit to push. 2 (`BROKEN`, argparse's own too): the run itself failed, and
`upstream.yml` stops before it commits or pushes anything.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_upstream  # noqa: E402
import vendor_skill  # noqa: E402

Clone = Callable[[str], Path]
LEFT = 1
BROKEN = 2
BODY_HEAD = (
    "Each copy below was rebuilt from its upstream by `tools/vendor_skill.py`, from its entry "
    "in `tools/vendored.json`, and its pack's version raised. Nothing merges on its own "
    "(decision 0100): the diff is instructions every session that loads the skill will follow. "
    "Do not merge an instruction to send data out, to run code fetched at run time without the "
    "user's say, to skip a confirmation or to weaken a guard, nor a licence that does not allow "
    "a changed copy. A fix goes in the copy's entry (`guard`, `patch`), so the next refresh "
    "keeps it.")


def clone_into(folder: Path) -> Clone:
    """A clone of `owner/repo` from github.com made under `folder`. Blobless: the history of
    trees is what `git log -- <folder>` reads, and the checkout fetches the rest."""
    def clone(slug: str) -> Path:
        target = folder / slug.replace("/", "-")
        subprocess.run(["git", "clone", "--quiet", "--filter=blob:none",
                        f"https://github.com/{slug}", str(target)],
                       check=True, capture_output=True, text=True, timeout=600)
        return target
    return clone


def bump(pack: str) -> str:
    """`pack`'s patch version raised in its `plugin.json` and its marketplace entry, the two
    `make shipped` holds to agree; the new version. Edited as text, so each file keeps its
    layout."""
    root = vendor_skill.ROOT
    manifest = root / "packs" / pack / ".claude-plugin" / "plugin.json"
    old = json.loads(manifest.read_text(encoding="utf-8"))["version"]
    major, minor, patch = old.split(".")
    new = f"{major}.{minor}.{int(patch) + 1}"
    entry = re.compile(r'("name":\s*"%s",[^{}]*?"version":\s*")%s"'
                       % (re.escape(pack), re.escape(old)))
    written = {}
    for path in (manifest, root / ".claude-plugin" / "marketplace.json"):
        text, count = entry.subn(lambda found: f'{found.group(1)}{new}"',
                                 path.read_text(encoding="utf-8"))
        if count != 1:
            raise ValueError(f"{path.name}: {count} entries of {pack} at {old}; bump it by hand")
        written[path] = text
    # Both checked before either is written: one raised version would fail `make shipped`.
    for path, text in written.items():
        path.write_text(text, encoding="utf-8")
    return new


def _git(checkout: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(checkout), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def summary(copy: check_upstream.Moved, checkout: Path, rel: Path, relicensed: bool) -> str:
    """The pull request's part on one refreshed copy."""
    head = _git(checkout, "rev-parse", "HEAD")
    slug = f"{copy.owner}/{copy.repo}"
    try:
        commits = _git(checkout, "log", "--max-count=30", "--format=%h %s",
                       f"{copy.commit}..HEAD", "--", copy.folder).splitlines()
    except subprocess.CalledProcessError:
        commits = [f"(the pinned {copy.commit[:12]} is gone from the upstream's history)"]
    lines = [f"### `{rel.parent}`", "",
             f"{slug} `{copy.folder}`, {copy.commit[:12]} to {head[:12]}: "
             f"https://github.com/{slug}/compare/{copy.commit}...{head}", ""]
    if relicensed:
        lines += ["**LICENCE CHANGED upstream.** Read `LICENSE` in the diff before anything "
                  "else; one outside `skills.REDISTRIBUTABLE` is not ours to ship.", ""]
    lines += ["The upstream's commits to it, newest first:", ""]
    lines += [f"    {line}" for line in commits or ["(none on its own: merged in)"]]
    return "\n".join(lines)


def _why(exc: BaseException) -> str:
    """What stopped one copy's rebuild, for its line in --left."""
    if isinstance(exc, SystemExit):
        return str(exc.code)
    return f"{type(exc).__name__}: {exc}"


def _bytes(path: Path) -> bytes:
    return path.read_bytes() if path.is_file() else b""


def refresh(moved: list[check_upstream.Moved], clone: Clone) -> tuple[list[str], list[str]]:
    """Each moved pack skill rebuilt and its pack bumped: the pull request's parts, and a line
    for each copy left for a hand."""
    root = vendor_skill.ROOT
    body: list[str] = []
    left: list[str] = []
    clones: dict[str, Path] = {}
    bumped: set[str] = set()
    for copy in moved:
        rel = copy.path.relative_to(root)
        if rel.parts[0] != "packs" or len(rel.parts) != 5 or rel.name != "SKILL.md":
            left.append(f"- {rel}: {copy.said}. Refresh by hand: `{copy.refresh}`")
            continue
        slug = f"{copy.owner}/{copy.repo}"
        try:
            if slug not in clones:
                clones[slug] = clone(slug)
        except (OSError, subprocess.SubprocessError) as exc:
            left.append(f"- {rel}: {slug} could not be cloned ({exc}). "
                        f"Refresh: `{copy.refresh}`")
            continue
        target = copy.path.parent
        with tempfile.TemporaryDirectory() as kept:
            shipped = Path(kept) / "copy"
            shutil.copytree(target, shipped, symlinks=True)
            try:
                vendor_skill.vendor(target.name, clones[slug])
                relicensed = _bytes(shipped / "LICENSE") != _bytes(target / "LICENSE")
                part = summary(copy, clones[slug], rel, relicensed)
                pack = rel.parts[1]
                if pack not in bumped:
                    bump(pack)
                    bumped.add(pack)
            # Any failure, not only the vendor tool's refusals: `vendor` deletes the copy and
            # copies the upstream's folder before it rewrites it, so a UnicodeDecodeError or a
            # FileNotFoundError halfway left a raw copy, with no commit, guard or patch, for the
            # workflow to push, and nothing named it.
            except (SystemExit, Exception) as exc:  # noqa: BLE001 - see above
                shutil.rmtree(target, ignore_errors=True)
                shutil.copytree(shipped, target, symlinks=True)
                why = " ".join(_why(exc).split())
                left.append(f"- {rel}: not refreshed, {why}. Refresh by hand: `{copy.refresh}`")
                continue
        body.append(part)
    return body, left


def main(argv: list[str] | None = None, get: check_upstream.Fetch = check_upstream.fetch) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--clones", type=Path, required=True,
                        help="an empty folder for the upstreams' clones")
    parser.add_argument("--body", type=Path, required=True, help="the pull request's text")
    parser.add_argument("--left", type=Path, required=True, help="what was not taken in")
    args = parser.parse_args(argv)
    try:
        args.clones.mkdir(parents=True, exist_ok=True)
        moved, failed, _ = check_upstream.drift(get)
        body, left = refresh(moved, clone_into(args.clones))
        left += failed
        text = "\n\n".join([BODY_HEAD, *body]) if body else ""
        if body and left:
            text += "\n\n### Not refreshed here\n\n" + "\n".join(left)
        args.body.write_text(text + "\n" if text else "", encoding="utf-8")
        args.left.write_text("\n".join(left) + "\n" if left else "", encoding="utf-8")
    except Exception:  # noqa: BLE001 - the workflow must not push what a broken run wrote
        traceback.print_exc()
        print("refresh: failed; nothing it wrote is to be pushed", file=sys.stderr)
        return BROKEN
    print(f"refresh: {len(body)} cop(ies) rebuilt, {len(left)} left for a hand")
    for line in left:
        print(line)
    return LEFT if left else 0

if __name__ == "__main__":
    raise SystemExit(main())
