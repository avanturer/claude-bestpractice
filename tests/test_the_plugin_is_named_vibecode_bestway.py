"""Card 0319: the plugin, its marketplace and its repository are called vibecode-bestway, everywhere.

The founder asked for one name with nothing broken (decision 0209). The old names stay only where
something still has to read them: `formerly.py` (every old spelling the code reads), the `claude-bp*`
aliases, history (CHANGELOG, decisions up to 0209 but their `paths:` lines, the index lines of those),
the README's upgrade sections, and the acceptance tests of this card, which build 3.x state.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, REPO_ROOT

OLD = re.compile(r"bestpractice|claude[-_]bp", re.I)
NEW = "vibecode-bestway"
REPOSITORY = "https://github.com/avanturer/vibecode-bestway"
# Every command 3.8.5 shipped, which committed docs and running sessions still type.
OLD_COMMANDS = ("claude-bp", "claude-bp-attempt", "claude-bp-ci", "claude-bp-doctor", "claude-bp-ingest",
                "claude-bp-knowledge", "claude-bp-mod", "claude-bp-options", "claude-bp-plan",
                "claude-bp-reindex", "claude-bp-report", "claude-bp-ship", "claude-bp-statusline")
THIS_CARDS_TESTS = {f"tests/{name}" for name in (
    "test_the_plugin_is_named_vibecode_bestway.py", "test_a_clone_moves_to_vibecode_bestway.py",
    "test_codex_moves_to_vibecode_bestway.py", "test_this_machine_moves_to_the_vibecode_bestway_marketplace.py",
    "test_the_installer_moves_an_install_to_vibecode_bestway.py")}
_DECISION = re.compile(r"^\.claude/decisions/(\d{4})-")
_HISTORY_INDEX_LINE = re.compile(r"^- \[(\d{4})\]")
_UPGRADE_HEADING = re.compile(r"^#{2,4} From \d+\.x to \d+\.0")


def tracked() -> list[str]:
    """Every file of the tree as git would commit it, new ones included."""
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         cwd=str(REPO_ROOT), capture_output=True, check=True, timeout=60).stdout
    return sorted({name for name in out.decode("utf-8").split("\0") if name})


def kept_whole(rel: str) -> bool:
    """A file whose every line may name what the plugin was called."""
    return (rel == "CHANGELOG.md" or rel in THIS_CARDS_TESTS
            or rel == "plugin/lib/vibecode_bestway/formerly.py"
            or (rel.startswith("plugin/bin/claude-bp") and "/" not in rel[len("plugin/bin/"):]))


def history_line(rel: str, line: str) -> bool:
    """A line of a decision up to 0209 but its `paths:`, or the index's line of one: history, kept as written."""
    decision = _DECISION.match(rel)
    if decision:
        return int(decision[1]) <= 209 and not line.startswith("paths:")
    index = _HISTORY_INDEX_LINE.match(line) if rel == ".claude/rules/decisions-index.md" else None
    return bool(index) and int(index[1]) <= 209


def stray_lines(rel: str, text: str) -> list[str]:
    """The lines of `rel` that name what the plugin was called where no such name may stand."""
    if rel == ".claude-plugin/marketplace.json":
        text = json.dumps({k: v for k, v in json.loads(text).items() if k != "renames"}, indent=1)
    found, in_upgrade = [], False
    for number, line in enumerate(text.splitlines(), 1):
        if rel == "README.md" and line.startswith("#"):
            in_upgrade = bool(_UPGRADE_HEADING.match(line))
        if OLD.search(line) and not in_upgrade and not history_line(rel, line):
            found.append(f"{rel}:{number}: {line.strip()[:120]}")
    return found


class TestNoOldNameIsLeft(unittest.TestCase):
    def test_no_file_names_the_old_names_outside_what_is_kept_on_purpose(self):
        found: list[str] = []
        for rel in tracked():
            path = REPO_ROOT / rel
            if kept_whole(rel) or not path.is_file():
                continue
            found += stray_lines(rel, path.read_bytes().decode("utf-8", "replace"))
        self.assertEqual([], found[:40], f"{len(found)} line(s) still name the old names")

    def test_no_path_carries_an_old_name_outside_the_aliases(self):
        named = [rel for rel in tracked() if OLD.search(rel) and not kept_whole(rel)
                 and (REPO_ROOT / rel).exists()]
        self.assertEqual([], named)


class TestThePackageAndTheManifests(unittest.TestCase):
    def test_the_package_names_the_plugin_and_the_marketplace_vibecode_bestway(self):
        import vibecode_bestway

        self.assertEqual(NEW, vibecode_bestway.PLUGIN)
        self.assertEqual(NEW, vibecode_bestway.MARKETPLACE)
        self.assertEqual(4, int(vibecode_bestway.__version__.split(".")[0]), vibecode_bestway.__version__)
        self.assertFalse((REPO_ROOT / "plugin" / "lib" / "claude_bestpractice").exists())

    def test_the_marketplace_lists_the_plugin_anew_and_maps_both_old_names_to_it(self):
        from vibecode_bestway import __version__

        market = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(NEW, market["name"])
        plugins = {entry["name"]: entry for entry in market["plugins"]}
        self.assertEqual({NEW, "landing-not-slop"}, set(plugins))
        self.assertEqual(("./plugin", __version__, REPOSITORY),
                         (plugins[NEW]["source"], plugins[NEW]["version"], plugins[NEW]["homepage"]))
        self.assertIn(f"landing-not-slop@{NEW}", plugins["landing-not-slop"]["description"])
        self.assertTrue(plugins["landing-not-slop"]["homepage"].startswith(REPOSITORY + "/"))
        renames = market["renames"]
        for old in ("claude-bestpractice", "bestpractice"):
            name, seen = old, set()
            while name in renames and name not in seen:
                seen.add(name)
                name = renames[name]
            self.assertEqual(NEW, name, f"{old} resolves to {name}")

    def test_every_manifest_names_the_plugin_and_the_repository_anew(self):
        from vibecode_bestway import __version__

        def read(rel: str) -> dict:
            return json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))

        claude = read("plugin/.claude-plugin/plugin.json")
        self.assertEqual((NEW, REPOSITORY, __version__), (claude["name"], claude["repository"], claude["version"]))
        codex = read("plugin/.codex-plugin/plugin.json")
        self.assertEqual((NEW, NEW, __version__),
                         (codex["name"], codex["interface"]["displayName"], codex["version"]))
        agents = read(".agents/plugins/marketplace.json")
        self.assertEqual((NEW, NEW, [NEW]), (agents["name"], agents["interface"]["displayName"],
                                             [entry["name"] for entry in agents["plugins"]]))
        self.assertEqual(REPOSITORY, read("extras/landing-not-slop/.claude-plugin/plugin.json")["repository"])
        modules = read("plugin/hooks/hooks.json")["modules"]
        self.assertEqual(["./vibecode-bestway.ts"], modules)
        self.assertTrue((REPO_ROOT / "plugin" / "hooks" / "vibecode-bestway.ts").is_file())


class TestTheCommands(unittest.TestCase):
    def test_every_command_has_its_vbw_name_and_its_old_name_still_runs(self):
        problems = []
        for old in OLD_COMMANDS:
            new = "vbw" + old[len("claude-bp"):]
            for name in (new, old):
                missing = [f"plugin/bin/{each}" for each in (name, f"{name}.cmd") if not (BIN / each).is_file()]
                if missing:
                    problems += [f"{each} is not there" for each in missing]
                    continue
                ran = subprocess.run([sys.executable, str(BIN / name), "--help"], capture_output=True,
                                     text=True, timeout=60, stdin=subprocess.DEVNULL)
                if ran.returncode != 0:
                    problems.append(f"{name} --help exited {ran.returncode}: {(ran.stdout + ran.stderr)[-200:]}")
        self.assertEqual([], problems)


class TestTheOldNamesAreStillRead(unittest.TestCase):
    def test_a_switch_under_any_key_the_plugin_has_had_still_turns_it_off(self):
        from vibecode_bestway import config

        for key in (f"{NEW}@{NEW}", "bestpractice@claude-bestpractice", f"{NEW}@claude-bestpractice",
                    "claude-bestpractice@claude-bestpractice"):
            self.assertTrue(config.switched_off({key: False}), key)
        self.assertFalse(config.switched_off({f"{NEW}@{NEW}": True}))

    def test_the_founders_environment_switch_is_read_under_both_names(self):
        from vibecode_bestway import selfupdate

        clean = {key: value for key, value in os.environ.items()
                 if key not in selfupdate.CLAUDE_CODE_OFF and not key.endswith("_NO_SELF_UPDATE")}
        with tempfile.TemporaryDirectory() as home:
            with mock.patch.dict(os.environ, clean, clear=True):
                self.assertEqual("", selfupdate.off(Path(home)))
            for name in ("VIBECODE_BESTWAY_NO_SELF_UPDATE", "CLAUDE_BESTPRACTICE_NO_SELF_UPDATE"):
                with mock.patch.dict(os.environ, {**clean, name: "1"}, clear=True):
                    self.assertTrue(selfupdate.off(Path(home)), name)

    def test_the_plugins_own_words_are_known_under_every_name_it_has_spoken(self):
        from vibecode_bestway import inbox, statements

        for text in (f"{NEW}: this is the main checkout, not a worktree.",
                     "claude-bestpractice: this is the main checkout, not a worktree.",
                     "[claude-bp] another session is blocked on yours", "[claude-bestpractice] a note",
                     f"{inbox.MARKERS[0]} a note written now"):
            self.assertTrue(statements.is_harness_block(text), text)


if __name__ == "__main__":
    unittest.main()
