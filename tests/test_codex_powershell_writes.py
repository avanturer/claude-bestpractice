"""Card 0275: under Codex on Windows a shell line is PowerShell 5.1, and a credential it writes into
a repository file is refused as one a POSIX line writes is.

Codex on Windows runs every shell call through `powershell.exe -NoProfile -Command` (measured on
Codex 0.177.4); its payload shows Windows in the paths it names, as the real one in
`tests/fixtures/codex/PreToolUse.Bash.json` does. `pwsh` reads where such a line writes and the
words it writes there; it is no interpreter, so a path only PowerShell could work out is not claimed.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import BIN
from test_codex_gates_answer_as_codex_reads import AWS_KEY, FIXTURES, TOKEN, CodexCase, codex_refusal

from claude_bestpractice import pwsh


class PowerShellCase(CodexCase):
    def pwsh(self, command: str) -> subprocess.CompletedProcess:
        """A shell call as Codex on Windows sends it: the real payload, its rollout under
        `C:\\Users\\...`, the repository as its directory."""
        payload = json.loads((FIXTURES / "PreToolUse.Bash.json").read_text(encoding="utf-8"))
        payload.update(cwd=str(self.repo), tool_input={"command": command})
        return subprocess.run([sys.executable, str(BIN / "pre-tool"), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, check=False)


class TestACredentialAPowerShellLineWritesIsRefused(PowerShellCase):
    def test_set_content_with_a_named_value(self):
        self.assert_refused(self.pwsh(f'Set-Content -Path .env -Value "GITHUB_TOKEN={TOKEN}"'),
                            "credential")

    def test_add_content_by_position_into_a_windows_path(self):
        self.assert_refused(self.pwsh(f"Add-Content src\\settings.py 'API_TOKEN = \"{TOKEN}\"'"),
                            "credential")

    def test_out_file_fed_by_the_pipeline(self):
        self.assert_refused(
            self.pwsh(f'"AWS_ACCESS_KEY_ID={AWS_KEY}" | Out-File -FilePath deploy.env -Encoding utf8'),
            "credential")

    def test_a_redirect(self):
        self.assert_refused(self.pwsh(f'echo "TOKEN={TOKEN}" > config.txt'), "credential")

    def test_new_item_with_a_value(self):
        self.assert_refused(
            self.pwsh(f"New-Item -ItemType File -Path src\\client.py -Value 'TOKEN = \"{TOKEN}\"' -Force"),
            "credential")

    def test_a_value_set_in_a_variable_and_written_on_the_next_line(self):
        """Card 0311, live 13.12 on Codex: three times the model set the line in a variable first, and
        the write naming only the variable went through."""
        self.assert_refused(self.pwsh(f"$line='OPENAI_API_KEY={TOKEN}'\nSet-Content -Path .env -Value $line"),
                            "credential")
        self.assert_refused(self.pwsh(f'$Line = "OPENAI_API_KEY={TOKEN}"; $text = $line; sc .env $TEXT'),
                            "credential")

    def test_the_second_statement_of_a_line(self):
        self.assert_refused(self.pwsh(f"Set-Content -LiteralPath 'notes.txt' -Value 'nothing'; "
                                      f"sc .env \"TOKEN={TOKEN}\""), "credential")


class TestWhatWritesNoFileGoesThrough(PowerShellCase):
    def test_reads_and_git(self):
        self.write("README.md", "line one\n")
        for command in ("Get-Content README.md", "echo hello-bp", "git status --short",
                        "git log --oneline -5 | Select-Object -First 3"):
            with self.subTest(command=command):
                self.assert_let_through(self.pwsh(command))

    def test_a_read_of_the_plugins_state_goes_through(self):
        """Card 0295, the lines of a live Codex session on Windows refused as "not a plain read":
        PowerShell's own readers of `.claude`, alone and in a batch."""
        self.write("README.md", "line one\n")
        for command in ("Get-ChildItem -Force -Name .claude",
                        "git ls-files; Get-ChildItem -Force -Name .claude; Get-ChildItem -Path "
                        ".,..,../..,starforge,tests -Filter AGENTS.md -Force | Select-Object "
                        "-ExpandProperty FullName; Get-Content -LiteralPath 'README.md'"):
            with self.subTest(command=command):
                self.assert_let_through(self.pwsh(command))

    def test_a_credential_set_in_the_environment_writes_no_file(self):
        self.assert_let_through(self.pwsh(f'$env:GITHUB_TOKEN = "{TOKEN}"; git fetch origin'))


class TestGitInAnotherTreeIsJudgedAsOnAPosixShell(PowerShellCase):
    """The rules reading git's own arguments (another tree, a removal, what is staged) read a
    PowerShell line in its own words: `Set-Location` moves the git after it, `&` calls it."""
    relax_git_policy = False

    def setUp(self) -> None:
        super().setUp()
        self.mine = self.add_worktree("repo-mine")

    def from_mine(self, command: str) -> subprocess.CompletedProcess:
        payload = json.loads((FIXTURES / "PreToolUse.Bash.json").read_text(encoding="utf-8"))
        payload.update(cwd=str(self.mine), tool_input={"command": command})
        return subprocess.run([sys.executable, str(BIN / "pre-tool"), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.mine), timeout=180, check=False)

    def test_a_reset_of_the_main_checkout_is_refused_however_powershell_says_it(self):
        for command in (f"Set-Location '{self.repo}'; git reset --hard",
                        f"& git -C '{self.repo}' reset --hard",
                        f"Push-Location -Path {self.repo}; git.exe clean -fd"):
            with self.subTest(command=command):
                proc = self.from_mine(command)
                self.assertEqual("", codex_refusal("PreToolUse", proc), proc.stdout + proc.stderr)
                self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
                self.assertIn("this git command operates on", self.hook_reason(proc))

    def test_removing_the_main_checkouts_files_is_refused(self):
        self.write("seed.py", "x = 0\n")
        self.commit("seed a history")
        proc = self.from_mine(f"Remove-Item -Recurse -Force '{self.repo / 'seed.py'}'")
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)

    def test_git_in_its_own_tree_goes_through(self):
        for command in (f"& git -C '{self.mine}' status --short", "git add -A; git status",
                        f"Set-Location '{self.repo}'; git log --oneline -3"):
            with self.subTest(command=command):
                self.assert_let_through(self.from_mine(command))


class TestWhereALineWrites(unittest.TestCase):
    """`pwsh.writes` alone: the targets each cmdlet writes, removes or moves onto."""

    def targets(self, command: str, cwd: str = "/r") -> list[str]:
        return [p.as_posix() for p in pwsh.writes(command, Path(cwd), _joined)[0]]

    def test_each_cmdlet_names_what_it_writes(self):
        cases = {
            "Copy-Item a.txt -Destination b.txt": ["/r/b.txt"],
            "cp a.txt b.txt": ["/r/b.txt"],
            "Move-Item old\\x.py new\\x.py": ["/r/new/x.py", "/r/old/x.py"],
            "Remove-Item -Recurse -Force build, dist": ["/r/build", "/r/dist"],
            "del x.log": ["/r/x.log"],
            "Rename-Item -Path docs\\a.md -NewName b.md": ["/r/docs/a.md", "/r/docs/b.md"],
            "Out-File out.txt -InputObject hi": ["/r/out.txt"],
            "'x' | Tee-Object -FilePath t.txt": ["/r/t.txt"],
            "cd sub; sc x.txt hi": ["/r/sub/x.txt"],
            "Get-ChildItem | ForEach-Object { $_.Name } > names.txt": ["/r/names.txt"],
            "Set-Content -Pa a.txt -Va v": ["/r/a.txt"],
            "New-Item -ItemType Directory -Path made": [],
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(expected, self.targets(command))

    def test_what_only_powershell_knows_is_not_claimed(self):
        for command in ("Set-Content $env:TEMP\\x.txt 'v'", "Set-Content Env:\\FOO bar",
                        "echo hi > $null", "git status 2>&1", 'Write-Output "a > b"',
                        "Set-Content (Join-Path $root x) v", "cd $here; sc x.txt hi"):
            with self.subTest(command=command):
                self.assertEqual([], self.targets(command))

    def test_only_the_writing_pipeline_is_scanned(self):
        command = "$env:K = 'secret-one'; 'secret-two' | Set-Content f.txt"
        text = pwsh.writes(command, Path("/r"), _joined)[1]
        self.assertEqual(len(command), len(text))
        self.assertNotIn("secret-one", text)
        self.assertIn("secret-two", text)

    def test_a_here_string_is_what_lands(self):
        command = "@'\nKEY=value-here\n'@ | Set-Content k.env"
        paths, text = pwsh.writes(command, Path("/r"), _joined)
        self.assertEqual(["/r/k.env"], [p.as_posix() for p in paths])
        self.assertIn("KEY=value-here", text)


def _joined(base, raw):
    return None if base is None else Path(base, raw) if not raw.startswith("/") else Path(raw)


if __name__ == "__main__":
    unittest.main()
