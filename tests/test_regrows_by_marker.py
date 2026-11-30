"""What a removal may take with a tree is read off the marks the producing tools leave (card 0039).

`lost_with` counted any path with a folder named `target`, `build`, `dist`, `coverage`,
`logs` or `log` at any depth as a cache, so a tree whose only ignored content was
`exports/target/photo1.png` read as losing nothing and the plugin's own removal deleted it: the
class of the 75 product photos (decision 0039). A folder's name is what anybody may call their
data. What regrows is what its producing tool says it made: a `CACHEDIR.TAG` carrying the
signature of the Cache Directory Tagging Specification (Cargo, pytest, ruff, mypy, uv), a
`pyvenv.cfg` at a virtual environment's root (PEP 405), a `node_modules` beside the
`package.json` every package manager installs it from, a `__pycache__` holding only bytecode
(PEP 3147), an `.egg-info` holding setuptools' `PKG-INFO`.

Where the producing program is on this machine it makes the directory itself, and the test
asks what it made.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import unittest

from helpers import RepoCase, git

from claude_bestpractice import worktree

# What Cargo, pytest, ruff and mypy write, byte for byte up to the comment.
TAG = ("Signature: 8a477f597d28d172789f06886806bc55\n"
       "# This file is a cache directory tag created by cargo.\n"
       "# For information about cache directory tags see https://bford.info/cachedir/\n")


class MarkerCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.commit("a history to branch from")
        self.tree = self.add_worktree("feat-x")

    def ignore(self, *patterns: str) -> None:
        exclude = self.repo / ".git" / "info" / "exclude"
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write("".join(f"{pattern}\n" for pattern in patterns))

    def put(self, rel: str, body: bytes | str = b"x\n") -> None:
        path = self.tree / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode() if isinstance(body, str) else body)

    def lost(self) -> list[str] | None:
        return worktree.lost_with(self.ctx(), self.tree)

    def run_in_tree(self, *argv: str) -> None:
        done = subprocess.run(list(argv), cwd=str(self.tree), capture_output=True, text=True,
                              timeout=300)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)


class TestAFolderNameIsNotACache(MarkerCase):
    def test_a_photo_under_a_folder_named_target_is_lost_with_the_tree(self):
        """The audit's input: verified to read [] and to be deleted by the plugin's removal."""
        self.ignore("exports/")
        self.put("exports/target/photo1.png", b"\x89PNG")
        self.assertEqual(["exports/"], self.lost())
        self.assertFalse(worktree._nothing_left_in(self.ctx(), self.tree))

    def test_a_target_with_no_marker_is_kept(self):
        self.ignore("target/")
        self.put("target/release/report.pdf", b"%PDF")
        self.assertEqual(["target/"], self.lost())

    def test_logs_are_data(self):
        self.ignore("logs/", "*.log")
        self.put("logs/run.txt")
        self.put("server.log")
        self.assertEqual(["logs/", "server.log"], sorted(self.lost()))

    def test_build_dist_and_coverage_with_no_marker_are_kept(self):
        self.ignore("build/", "dist/", "coverage/")
        for rel in ("mobile/android/app/build/a.dex", "dist/app.js", "coverage/lcov.info"):
            self.put(rel)
        lost = self.lost()
        for kept in ("coverage/", "dist/", "mobile/android/app/build/"):
            self.assertIn(kept, lost)

    def test_a_tag_without_the_signature_marks_nothing(self):
        self.ignore("target/")
        self.put("target/CACHEDIR.TAG", "this is a cache\n")
        self.put("target/debug/app")
        self.assertEqual(["target/"], self.lost())

    def test_a_pycache_holding_something_else_is_kept(self):
        self.ignore("__pycache__/")
        self.put("src/__pycache__/app.cpython-313.pyc", b"\x00")
        self.put("src/__pycache__/notes.txt")
        self.assertEqual(["src/__pycache__/"], self.lost())

    def test_a_node_modules_no_manifest_installs_is_kept(self):
        self.ignore("node_modules/")
        self.put("vendor/node_modules/pkg/index.js")
        self.assertIn("vendor/node_modules/", self.lost())

    def test_data_beside_a_cache_in_one_ignored_directory_is_kept(self):
        """A directory git reports whole is read down: a marked cache in it is passed over,
        a file beside it is not."""
        self.ignore("backend/")
        self.put("backend/.pytest_cache/CACHEDIR.TAG", TAG)
        self.put("backend/.pytest_cache/v/cache/nodeids", "[]")
        self.assertEqual([], self.lost())
        self.put("backend/exports/listing.jpg", b"\xff\xd8")
        self.assertEqual(["backend/"], self.lost())


class TestWhatItsToolMarkedRegrows(MarkerCase):
    def test_a_cargo_target_tagged_as_cargo_tags_it(self):
        self.ignore("target/")
        self.put("target/CACHEDIR.TAG", TAG)
        self.put("target/debug/app", b"\x7fELF")
        self.put("target/.rustc_info.json", "{}")
        self.assertEqual([], self.lost())

    def test_a_file_git_lists_alone_inside_a_tagged_directory_regrows(self):
        """A tracked file in the directory makes git list the ignored ones one by one."""
        self.put("target/README.md", "kept in git\n")
        git(["add", "target/README.md"], self.tree)
        git(["commit", "-qm", "a tracked file under target"], self.tree)
        self.ignore("target/debug/", "target/CACHEDIR.TAG")
        self.put("target/CACHEDIR.TAG", TAG)
        self.put("target/debug/app", b"\x7fELF")
        self.assertEqual([], self.lost())

    def test_a_node_modules_beside_its_package_json(self):
        self.ignore("node_modules/")
        self.put("web/package.json", '{"name": "web"}')
        git(["add", "web/package.json"], self.tree)
        git(["commit", "-qm", "a package"], self.tree)
        self.put("web/node_modules/left-pad/index.js", "module.exports = 1\n")
        self.put("web/node_modules/.bin/left-pad", "#!/bin/sh\n")
        self.assertEqual([], self.lost())

    def test_an_egg_info_setuptools_wrote(self):
        self.ignore("*.egg-info/")
        self.put("src/app.egg-info/PKG-INFO", "Metadata-Version: 2.1\nName: app\n")
        self.put("src/app.egg-info/SOURCES.txt", "src/app.py\n")
        self.assertEqual([], self.lost())

    def test_bytecode_python_wrote(self):
        self.ignore("__pycache__/")
        self.run_in_tree(sys.executable, "-m", "compileall", "-q", "src")
        self.assertTrue((self.tree / "src" / "__pycache__").is_dir())
        self.assertEqual([], self.lost())

    def test_a_venv_python_made(self):
        self.ignore(".venv/")
        self.run_in_tree(sys.executable, "-m", "venv", "--without-pip", ".venv")
        self.put(".venv/lib/site-packages-extra/thing.py")
        self.assertEqual([], self.lost())

    def test_the_cache_pytest_leaves(self):
        self.put("tests/test_one.py", "def test_one():\n    assert True\n")
        self.ignore("tests/")
        self.run_in_tree(sys.executable, "-m", "pytest", "-q", "-p", "no:randomly",
                         "tests/test_one.py")
        self.assertTrue((self.tree / ".pytest_cache" / "CACHEDIR.TAG").is_file())
        (self.tree / "tests" / "test_one.py").unlink()
        self.assertEqual([], self.lost())

    @unittest.skipUnless(shutil.which("ruff"), "ruff is not on this machine")
    def test_the_cache_ruff_leaves(self):
        self.run_in_tree("ruff", "check", "--no-fix", "src/app.py")
        self.assertTrue((self.tree / ".ruff_cache").is_dir())
        self.assertEqual([], self.lost())

    @unittest.skipUnless(shutil.which("mypy"), "mypy is not on this machine")
    def test_the_cache_mypy_leaves(self):
        self.run_in_tree("mypy", "src/app.py")
        self.assertTrue((self.tree / ".mypy_cache").is_dir())
        self.assertEqual([], self.lost())

    @unittest.skipUnless(shutil.which("uv"), "uv is not on this machine")
    def test_a_venv_uv_made(self):
        self.run_in_tree("uv", "venv", "-q", "--no-config", "--offline", "--python",
                         sys.executable, "env")
        self.assertEqual([], self.lost())


if __name__ == "__main__":
    unittest.main()
