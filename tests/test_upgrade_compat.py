"""Every released version's state, read by the code that is here now.

The founder runs this plugin on real projects and updates it whenever a defect is fixed —
seven times in two days at one point. So "an upgrade does not break your repository" has to
be a fact this suite establishes, not a property nobody checks.

Reading the current code and reasoning about compatibility is exactly the method that has
failed every time in this project. So this does the other thing: it checks out each released
tag, runs THAT version's hooks against a real repository to produce state in that version's
own format, then points the CURRENT hooks at the result and requires them to work.

Nothing here is a fixture written by hand. A fixture is my belief about what v1.0.2 wrote;
v1.0.2 is what v1.0.2 wrote.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from helpers import REPO_ROOT

from vibecode_bestway import formerly
from vibecode_bestway.store import TIER_B_DIRNAME as TIER_B


def git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=120,
    )


# Set by the release workflow's serial job (decision 0157): every tag is walked there, once per
# release. The everyday suite walks a sample, since the walk is one subprocess chain per tag and
# at 160 tags it alone held the sharded run at 140 s.
EVERY_TAG_ENV = "VIBECODE_BESTWAY_EVERY_TAG"


def released_tags() -> list[str]:
    """Every release tag, oldest first: `v1.*` and `v2.*` alike.

    Only `v1.*` were taken until v2.28: the forty-nine v2 releases were never walked, and the
    check that HEAD has not moved past its own release tag never found the tag it looked for.
    """
    out = git(["tag", "--list", "v*", "--sort=version:refname"], REPO_ROOT).stdout.split()
    return [t for t in out if t[1:2].isdigit()]


def sampled(tags: list[str]) -> list[str]:
    """The tags the everyday suite walks: the first and last of v1, and the three newest of v2.

    The first v1 wrote the oldest state anything still reads; the last v1 is the format the v2
    line was cut over from; the newest v2 tags are what a founder updating today is on. And the
    newest v3: the state under the names before 4.0 (card 0319).
    """
    v1 = [t for t in tags if t.startswith("v1.")]
    v2 = [t for t in tags if t.startswith("v2.")]
    v3 = [t for t in tags if t.startswith("v3.")]
    picked = v1[:1] + v1[-1:] + v2[-3:] + v3[-1:]
    return [t for t in tags if t in picked]


def named_by(tag: str) -> str:
    """The folder release `tag` kept its state in, Tier A under `.claude/` and Tier B in the git dir."""
    return formerly.STATE_DIRNAME if int(tag[1:].split(".", 1)[0]) < 4 else TIER_B


def walked(tags: list[str], environ: dict) -> list[str]:
    """Every tag where `EVERY_TAG_ENV` is set to anything but empty, else the sample."""
    return list(tags) if environ.get(EVERY_TAG_ENV) else sampled(tags)


class TestTheEverydayWalkIsASample(unittest.TestCase):
    """Which release tags the handover test walks, and where every one of them is walked."""

    TAGS = ["v1.0.0", "v1.0.1", "v1.9.0", "v1.73.0", "v2.0.0", "v2.1.0", "v2.2.0", "v2.3.0"]

    def test_the_sample_is_each_lines_oldest_or_newest(self):
        self.assertEqual(["v1.0.0", "v1.73.0", "v2.1.0", "v2.2.0", "v2.3.0"], sampled(self.TAGS))

    def test_a_line_with_fewer_tags_than_the_sample_takes_what_there_is(self):
        self.assertEqual(["v1.0.0", "v2.0.0"], sampled(["v1.0.0", "v2.0.0"]))
        self.assertEqual([], sampled([]))

    def test_every_tag_is_walked_where_the_variable_is_set(self):
        self.assertEqual(self.TAGS, walked(self.TAGS, {EVERY_TAG_ENV: "1"}))
        self.assertEqual(sampled(self.TAGS), walked(self.TAGS, {EVERY_TAG_ENV: ""}))
        self.assertEqual(sampled(self.TAGS), walked(self.TAGS, {}))

    def test_the_second_line_is_among_the_released_tags(self):
        tags = released_tags()
        if not tags:
            self.skipTest("no release tags fetched in this clone")
        self.assertTrue(any(t.startswith("v2.") for t in tags), tags[-5:])

    def test_the_release_serial_job_walks_every_tag(self):
        """Decision 0157's serial job: the one place the whole walk runs, once per release."""
        import re

        text = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        serial = re.search(r"^  serial:\n(.*?)(?=^  \S|\Z)", text, re.M | re.S)
        self.assertIsNotNone(serial, "release.yml has no serial job")
        step = re.search(r"- name: The whole suite in one process\n(.*?)(?=^      - |\Z)",
                         serial.group(1), re.M | re.S)
        self.assertIsNotNone(step, "the serial job has no whole-suite step")
        self.assertRegex(step.group(1), rf'{EVERY_TAG_ENV}: "?1"?')
        self.assertRegex(step.group(1), re.compile(r"^\s*run: make test-serial\s*$", re.M))


class TestStateFromEveryReleaseStillLoads(unittest.TestCase):
    """State lives in the founder's repository and outlives every plugin version.

    Tier A is committed and travels with the branch; Tier B sits in the git common
    directory. Neither is ever migrated by an install, so the code that reads them has to
    keep reading whatever an older version left behind — a session record without a field
    added later, a worktree record from before it carried a session id, a config with keys
    that did not exist yet.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.tags = released_tags()
        if not cls.tags:
            raise unittest.SkipTest("no release tags fetched in this clone")

    def _plugin_at(self, tag: str, into: Path) -> Path:
        """That release's `plugin/` directory, extracted from the tag itself."""
        archive = into / f"{tag}.tar"
        with archive.open("wb") as handle:
            proc = subprocess.run(
                ["git", "archive", "--format=tar", tag, "plugin"],
                cwd=str(REPO_ROOT), stdout=handle, stderr=subprocess.PIPE, timeout=120,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr[:300])
        # 3.14 filters what it extracts by default and 3.12 warns on every archive until
        # then. This is git's own archive of a release tag, so take that filter now
        # wherever it exists; a 3.9 without the backport extracts as it always did.
        safe = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        shutil.unpack_archive(str(archive), str(into), format="tar", **safe)
        return into / "plugin"

    def _seed_repo(self, root: Path, tag: str) -> Path:
        repo = root / "proj"
        repo.mkdir()
        git(["init", "-q"], repo)
        git(["config", "user.email", "t@t"], repo)
        git(["config", "user.name", "t"], repo)
        git(["config", "commit.gpgsign", "false"], repo)
        (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
        # The gates under test are not the point here; leaving them on would mean every
        # older version refused the writes and produced no state to carry forward.
        cfg = repo / ".claude" / named_by(tag) / "config.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps({"require_worktree": False, "protect_trunk": False}), encoding="utf-8")
        git(["add", "-A"], repo)
        git(["commit", "-qm", "seed"], repo)
        return repo

    def _run(self, plugin: Path, hook: str, event: dict, repo: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(plugin / "bin" / hook)],
            input=json.dumps(event), capture_output=True, text=True,
            cwd=str(repo), timeout=180,
        )

    def _last_ran_when_released(self, tag: str, repo: Path) -> bool:
        """Date the repairs that release recorded to its own release, and answer whether the
        current one resets on them. A release before the ledger recorded none: no reset."""
        from vibecode_bestway import migrate

        ledger = repo / ".git" / named_by(tag) / migrate.LEDGER
        if not ledger.is_file():
            return False
        stamp = git(["log", "-1", "--format=%cI", tag], REPO_ROOT).stdout.strip()
        when = datetime.fromisoformat(stamp).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        record = json.loads(ledger.read_text(encoding="utf-8"))
        for entry in record.values():
            if isinstance(entry, dict):
                entry["at"] = when
        ledger.write_text(json.dumps(record), encoding="utf-8")
        return any(isinstance(entry, dict) for entry in record.values()) and when < migrate.RESET_BEFORE

    def test_every_release_hands_over_to_the_current_one(self):
        for tag in walked(self.tags, os.environ):
            with self.subTest(tag=tag), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                old = self._plugin_at(tag, root)
                repo = self._seed_repo(root, tag)

                # Produce state the way that release produced it.
                for hook, event in (
                    ("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"}),
                    ("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                        "prompt": "add csv export to a.py"}),
                ):
                    event["cwd"] = str(repo)
                    proc = self._run(old, hook, event, repo)
                    self.assertEqual(proc.returncode, 0, f"{tag} {hook}: {proc.stderr[:300]}")

                # As if that release last ran then, not today: a clone whose last repair ran
                # before the oldest Tier B repair kept has its Tier B reset (decision 0168).
                reset = self._last_ran_when_released(tag, repo)
                written = repo / ".git" / named_by(tag)
                (written / "compaction-notes-demanded.json").write_text("{}", encoding="utf-8")  # a gone repair's
                held = sorted(os.listdir(written / "sessions")) if (written / "sessions").is_dir() else []

                # Now the version that is here, on top of it.
                current = REPO_ROOT / "plugin"
                started = self._run(
                    current, "session-start",
                    {"session_id": "s1", "hook_event_name": "SessionStart", "cwd": str(repo)},
                    repo,
                )
                self.assertEqual(started.returncode, 0, f"{tag} -> current: {started.stderr[:400]}")
                body = json.loads(started.stdout)["hookSpecificOutput"]["additionalContext"]
                self.assertIn("health:", body, f"{tag} -> current: board did not render")
                # Moved under the name the state has now, whole (card 0319).
                tier_b = repo / ".git" / TIER_B
                self.assertFalse(written != tier_b and written.exists(), f"{tag}: {written.name} left behind")
                probe = tier_b / "compaction-notes-demanded.json"
                self.assertEqual(not reset, probe.exists(), f"{tag} -> current: reset is {reset}")
                for name in held:
                    self.assertTrue((tier_b / "sessions" / name).exists(), f"{tag}: {name} taken")

                # And a gate, because rendering a board is a lower bar than enforcing.
                denied = self._run(
                    current, "pre-tool",
                    {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                     "tool_input": {"file_path": str(repo / ".claude/vibecode-bestway/config.json"),
                                    "content": "{}"},
                     "cwd": str(repo)},
                    repo,
                )
                verdict = json.loads(denied.stdout or "{}").get("hookSpecificOutput", {})
                self.assertEqual(
                    verdict.get("permissionDecision"), "deny",
                    f"{tag} -> current: the protected-state gate stopped firing",
                )

    def test_changes_are_not_shipped_over_a_released_version(self):
        """Released-and-at-rest is not the same state as shipping over a release.

        The first version of this asked only whether `v{__version__}` was among the tags,
        which it must be, by definition, on every release commit — so `make check` was red
        on exactly the tree a user clones and installs, and the pre-push hook refused to
        push out of a fresh release. Reported as issue #34.

        The condition the docstring always meant is: the tag exists AND the shipped tree has
        moved past it. `plugin/` alone, as `tools/check_shipped.py` reads it: a commit to the
        tests or the docs after a release reaches nobody through the marketplace and needs no
        bump. Asked of HEAD as a whole, this went red on the default branch the first time it
        was asked of a v2 tag, the moment a test-only change landed after a release.
        """
        from vibecode_bestway import __version__

        self.assertTrue(self.tags, "no tags to compare against")
        tag = f"v{__version__}"
        if tag not in self.tags:
            return

        moved = git(["diff", "--name-only", f"{tag}^{{commit}}", "HEAD", "--", "plugin/"], REPO_ROOT)
        self.assertEqual(0, moved.returncode, moved.stderr[:300])
        self.assertEqual(
            "", moved.stdout.strip(),
            f"{tag} is released and plugin/ has moved past it; bump before shipping more changes",
        )


if __name__ == "__main__":
    unittest.main()
