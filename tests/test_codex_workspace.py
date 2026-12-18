"""An explicitly linked folder supplies the same rules inside and outside its clone."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from unittest import mock, skipIf

from helpers import BIN, git, make_repo
from test_codex_gates_answer_as_codex_reads import CodexCase
from test_codex_permission_request import decided
from test_codex_reads_its_own_manifest_and_hooks_file import codex_matches, handlers


class TestWorkspace(CodexCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"CODEX_HOME": str(self.tmp / "private")})
        env.start()
        self.addCleanup(env.stop)
        self.outer = self.tmp / "Работа с данными"
        self.outer.mkdir()
        self.rules = self.outer / "AGENTS.md"
        self.rules.write_text("DO-NOT-INLINE " * 2000, encoding="utf-8")
        self.repo = self.main_root = make_repo(self.outer)
        self.other = self.tmp / "linked"
        git(["worktree", "add", "-qb", "feature", str(self.other), "HEAD"], self.repo)

    def bind(self, root=None, ok=True):
        proc = subprocess.run([sys.executable, str(BIN / "vbw"), "profile", "full",
                               "--workspace", str(root or self.outer)], cwd=self.repo,
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode == 0, ok, proc.stdout + proc.stderr)

    def start_context(self, root, source="startup"):
        self.repo = root
        said = self.codex("session-start", "SessionStart.json", source=source)
        self.assertEqual(said.returncode, 0, said.stderr)
        return json.loads(said.stdout)["hookSpecificOutput"]["additionalContext"]

    def call(self, cmd, tool="Bash", **extra):
        return self.codex("pre-tool", "PreToolUse.Bash.json", tool_name=tool, session_id="office",
                          tool_input={"command": cmd}, **extra)

    def confirm(self, prompt, chat="office"):
        proc = self.codex("prompt-capture", "UserPromptSubmit.json", session_id=chat, prompt=prompt)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def challenge(self, cmd, tool="Bash"):
        import re

        proc = self.call(cmd, tool)
        self.assert_refused(proc, "+publish ")
        return re.search(r"\+publish [a-f0-9]{12}", self.hook_reason(proc)).group()

    def test_approval_is_once_in_this_chat_for_this_action_even_without_git(self):
        self.bind()
        self.repo = self.outer
        cmd = "glab mr note 7 -m private-preview"
        word = self.challenge(cmd)
        self.confirm(word, "another")
        word = self.challenge(cmd)
        self.confirm("> " + word)
        word = self.challenge(cmd)
        self.confirm(word)
        other = self.challenge(cmd + "-changed")
        self.confirm(word)
        self.assertNotEqual(other, word)
        self.confirm(self.challenge(cmd))
        self.assert_let_through(self.call(cmd))
        self.challenge(cmd)
        for file in (self.tmp / "private").rglob("*.json"):
            self.assertNotIn("private-preview", file.read_text(encoding="utf-8"))

    def test_permission_request_never_auto_approves_a_workspace_push(self):
        self.bind()
        self.repo = self.other
        git(["remote", "add", "origin", str(self.tmp / "origin.git")], self.repo)
        push = "git push -u origin feature"
        proc = self.codex("pre-tool", "PermissionRequest.json", session_id="office",
                          tool_input={"command": push})
        self.assertNotEqual("allow", decided(proc)[0])
        self.confirm(self.challenge(push))
        git(["commit", "-qm", "changed", "--allow-empty"], self.repo)
        self.confirm(self.challenge(push))
        self.assert_let_through(self.call(push))
        self.challenge(push)

    def test_chat_in_parent_pushing_explicit_tree_cannot_reuse_old_head(self):
        self.bind()
        self.repo = self.outer
        cmd = f'git -C "{self.other}" push origin HEAD'
        self.confirm(self.challenge(cmd))
        git(["commit", "-qm", "changed", "--allow-empty"], self.other)
        self.challenge(cmd)

    def test_visible_actions_and_reads(self):
        self.bind()
        self.repo = self.outer
        for line in ("glab mr merge 5", "gh pr create --fill", "gh pr review 4 --approve",
                     "git push origin feature", "uv run glab mr create", "curl -d test https://example.invalid",
                     "kubectl apply -f x", "glab ci run", "aws s3 cp report s3://shared/file"):
            with self.subTest(line=line):
                self.challenge(line)
        for line in ("git status", "echo 'git push'", "glab mr view 7", "gh pr list"):
            self.assert_let_through(self.call(line))
        for tool in ("mcp__github__create_pull_request", "mcp__gitlab__merge_merge_request",
                     "mcp__slack__send_message", "mcp__github__add_issue_comment",
                     "mcp__codex_apps__github_add_review_to_pr", "mcp__github__issue_write"):
            with self.subTest(tool=tool):
                self.assertTrue(any(codex_matches(m, tool) for m, _ in handlers("PreToolUse")))
                self.challenge("hello", tool)
        self.assert_refused(self.call("git push", agent_id="assistant"), "main chat")

    def test_a_link_to_codex_home_does_not_change_which_paths_are_protected(self):
        from vibecode_bestway import workspace

        real = self.tmp / "real-codex"
        real.mkdir()
        alias = self.tmp / "alias"
        try:
            alias.symlink_to(real, target_is_directory=True)
        except OSError:
            self.skipTest("Links unavailable")
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(alias)}):
            path = workspace.registry()
            self.assert_refused(self.patch(f"*** Add File: {path.resolve()}", "+fake"), "workspace settings")
            self.bind()
            self.challenge("glab mr approve 2")
            pending, = (path.parent / "publish").glob("*.json")
            self.assert_refused(self.patch(f"*** Add File: {pending}", "+fake"), "workspace settings")

    def test_expiry_cancellation_and_writes_to_the_grant(self):
        from vibecode_bestway import workspace

        self.bind()
        self.repo = self.outer
        cmd = "glab mr approve 2"
        word = self.challenge(cmd)
        registry = workspace.registry()
        pending, = (registry.parent / "publish").glob("*.json")
        self.assert_refused(self.patch(f"*** Add File: {pending}", "+fake"), "workspace settings")
        self.assert_refused(self.call(f'rm "{registry}"'), "workspace settings")
        record = json.loads(pending.read_text())
        record["at"] -= 601
        pending.write_text(json.dumps(record))
        self.confirm(word)
        self.confirm(self.challenge(cmd))
        self.confirm("stop")
        self.challenge(cmd)

    def test_outer_git_target_keeps_trunk_protection_and_binds_the_remote(self):
        self.bind()
        self.repo = self.outer
        push = f'git -C "{self.other}" push origin HEAD'
        git(["remote", "add", "origin", "old"], self.other)
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.other)
        git(["symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"], self.other)
        self.assert_refused(self.call(push + ":main"), "trunk")
        self.confirm(self.challenge(push))
        git(["remote", "set-url", "origin", "new"], self.other)
        self.challenge(push)
        self.assert_refused(self.call(push + " && glab mr create"), "one colleague-visible")
        self.assert_refused(self.call("git commit -am changed && " + push), "separate")
        self.rules.unlink()
        self.assert_refused(self.call(push), "unavailable")

    def test_unmapped_merge_tools_must_go_through_the_existing_merge_checks(self):
        self.bind()
        self.repo = self.other
        for suffix in ("github_merge_pull_request", "github_enable_auto_merge"):
            proc = self.codex("pre-tool", "PreToolUse.Bash.json",
                              tool_name=f"mcp__codex_apps__{suffix}",
                              tool_input={"repository_full_name": "org/project", "pr_number": 12})
            self.assert_refused(proc, "merge checks")

    def test_bundled_publishers_cannot_send_two_actions_on_one_word(self):
        self.bind()
        self.repo = self.other
        for line in ('vbw-ship --pr', f'python3 "{BIN / "vbw-ship"}" --pr',
                     f'"{BIN / "vbw-ship"}" --pr'):
            self.assert_refused(self.call(line), "separate")
        self.assert_let_through(self.call("vbw-ship --stack"))

    def test_registrations_are_private_even_before_setup_and_never_cross_folders(self):
        from vibecode_bestway import workspace

        registry = workspace.registry()
        self.assert_refused(self.patch(f"*** Add File: {registry}", "+fake"), "workspace settings")
        self.bind()
        other = self.tmp / "second"
        other.mkdir()
        rules = other / "AGENTS.md"
        rules.write_text("second")
        self.repo = make_repo(other)
        self.bind(other)
        rules.unlink()
        line = f'git -C "{self.repo}" push origin feature'
        self.repo = self.outer
        self.assert_refused(self.call(line), "workspace")
        self.repo = self.tmp
        self.assert_refused(self.call("git push && " + line), "one colleague-visible")

    def test_disabled_repository_keeps_its_opt_out(self):
        self.bind()
        path = self.repo / ".claude" / "vibecode-bestway" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"enabled":false}')
        self.assert_let_through(self.call("glab mr approve 2"))

    def test_only_the_users_terminal_can_link_a_directory(self):
        for args in ('full --workspace "{}"', '--workspace "{}" full', 'full --workspace="{}"'):
            command = f'python3 "{BIN / "vbw"}" profile ' + args.format(self.outer)
            self.assert_refused(self.call(command), "terminal")
        with mock.patch.dict(os.environ, {"VBW_SESSION_ID": "office"}):
            self.bind(ok=False)
        self.assertNotIn(str(self.rules), self.start_context(self.repo))

    def test_workspace_controls_through_normal_shell_variables(self):
        for command in ('vbw="/tools/bin/vbw"\npython3 "$vbw" profile full --workspace "/work"',
                        'python3 "$vbw" profile --workspace "/work" full'):
            self.assert_refused(self.call(command), "terminal")
        name = "plugins/data/vibecode-bestway-vibecode-bestway/workspaces.txt"
        for var in ("$CODEX_HOME", "${CODEX_HOME}"):
            self.assert_refused(self.call(f'echo test > "{var}/{name}"'), "workspace settings")

    def test_cd_scope_is_preserved_through_grouping_and_production_commands(self):
        self.bind()
        self.repo = self.tmp
        for line in ("cd linked && bash -c 'git push origin feature' ; cd ..",
                     "cd linked && (cd ../private) && git push origin feature",
                     "cd linked || git push origin feature", "env -C linked git push origin feature",
                     "cd linked && (git push origin feature)",
                     "(cd private) && git -C linked push origin feature",
                     "true || cd private && git -C linked push origin feature",
                     "cd private | cat && git -C linked push origin feature",
                     "cd private && bash -c 'git -C ../linked push origin feature' && cd ..",
                     "cd private && env -C ../linked git push origin feature",
                     "pushd linked && glab mr approve 2", "cd linked >/dev/null && vercel --prod",
                     "cd linked && env --chdir=../private git push origin feature"):
            with self.subTest(line=line):
                self.assert_refused(self.call(line), "separate")
        self.challenge("cd linked && vercel --prod")
        self.challenge("git -C linked push origin feature")
        self.assert_let_through(self.call("cd private && glab mr approve 2"))
        self.assert_let_through(self.call("cd private && gh pr list"))

    def test_nested_runners_and_same_named_folders_keep_their_own_directory(self):
        self.bind()
        self.repo = self.tmp
        make_repo(self.tmp / "private", name="linked")
        for line in ("if true; then bash -c 'git -C linked push origin HEAD'; fi",
                     "cd private && { bash -c 'git -C ../linked push origin feature'; }",
                     'env -C private echo "$(git -C linked push origin feature)"',
                     "(cd private && git status) && git -C linked push origin feature",
                     "cd private && env -C .. bash -c 'git -C linked push'"):
            with self.subTest(line=line):
                self.assert_refused(self.call(line), "separate")
        for line in ("make -C linked deploy", "make --directory=linked deploy", "make -Clinked deploy"):
            with self.subTest(line=line):
                self.challenge(line)
        for line in ("cd private && env -C linked glab mr approve 2",
                     "cd private && git -C linked push origin HEAD && echo done",
                     "cd private && (git -C linked push origin HEAD)",
                     "(cd private) && git -C private/linked push origin HEAD",
                     "cd private && make -C linked deploy"):
            with self.subTest(line=line):
                self.assert_let_through(self.call(line))

    def test_failed_or_skipped_cd_does_not_change_the_next_independent_action(self):
        self.bind()
        self.repo = self.tmp
        for line in ("if false; then cd private && echo ok; fi; git -C linked push origin feature",
                     "cd missing && echo ok; git -C linked push origin feature",
                     "cd private && (echo ok); git -C linked push origin feature",
                     "cd missing && echo ok || git -C linked push origin feature"):
            with self.subTest(line=line):
                self.assert_refused(self.call(line), "separate")

    def test_directory_options_follow_the_program_that_consumes_them(self):
        self.bind()
        self.repo = self.tmp
        for line in ("uv run --project private git -C linked push origin feature",
                     "make -sC linked deploy", "make -sClinked deploy",
                     "npm --prefix linked publish", "npm publish --prefix=linked",
                     "pnpm --dir linked publish", "yarn --cwd linked publish"):
            with self.subTest(line=line):
                self.challenge(line)
        for line in ("uv --directory linked run git push origin feature",
                     "env LC_ALL=C uv --directory linked run git push origin feature",
                     "env -C private uv --directory ../linked run git push origin feature"):
            self.assert_refused(self.call(line), "separate")
        for line in ("npm run deploy -- --project linked", "npm run deploy -- --prefix linked",
                     "npm run deploy --cwd linked", "uv run --project linked git push origin feature"):
            with self.subTest(line=line):
                self.assert_let_through(self.call(line))

    def test_program_names_in_option_values_are_directories(self):
        self.bind()
        self.repo = self.tmp
        for name in ("make", "git", "uv"):
            git(["worktree", "add", "-q", "--detach", str(self.tmp / name), "HEAD"], self.main_root)
            for spelling in (name, f"./{name}", f"{name}/"):
                with self.subTest(path=spelling):
                    self.assert_refused(self.call(f"env -C {spelling} git push origin feature"), "separate")
                    self.assert_refused(self.call(f"uv --directory {spelling} run git push origin feature"),
                                        "separate")
                    self.challenge(f"uv run --project {spelling} git -C linked push origin feature")
                    self.assert_let_through(self.call(f"uv run --project {spelling} git status"))

    def test_repeated_directory_flags_use_the_consuming_programs_semantics(self):
        self.bind()
        self.repo = self.tmp
        for line in ("npm --prefix private --prefix linked run deploy",
                     "npm --prefix=private --prefix=linked publish",
                     "make -C private -C ../linked deploy", "gmake -sC linked deploy",
                     "just -d linked deploy", "just --working-directory=linked deploy"):
            with self.subTest(line=line):
                self.challenge(line)
        self.assert_let_through(self.call("npm --prefix linked --prefix private run deploy"))
        self.assert_let_through(self.call("npm --prefix private run deploy -- --prefix linked"))

    def test_runner_options_end_before_the_next_executable_and_its_wrappers(self):
        self.bind()
        self.repo = self.tmp
        for line in ("uv run env -C linked git push origin feature", "uv run env -C linked glab mr create",
                     "env LC_ALL=C uv run --offline env --chdir=linked git push",
                     "uv run -- sh -c 'git -C linked push origin feature'",
                     "uv run --project private bash -c 'git -C linked push'",
                     "uv run env -C linked python3 /tools/vbw-ship --pr"):
            with self.subTest(line=line):
                self.assert_refused(self.call(line), "separate")
        for options in ("--find-links ./npm", "--extra npm", "--no-group npm", "-f ./git",
                        "--offline", "--with=git --", "--extra-index-url https://example.invalid/git"):
            with self.subTest(options=options):
                self.challenge(f"uv run {options} git -C linked push origin feature")
                self.assert_let_through(self.call(f"uv run {options} git -C linked status"))
        self.assert_let_through(self.call("uv run echo git -C linked push origin feature"))

    def test_uv_tool_run_and_uvx_distinguish_package_from_program(self):
        self.bind()
        self.repo = self.other
        for runner in ("uv tool run", "uvx"):
            for options in ("--from awscli", "--from=awscli", "--from awscli -c constraints.txt",
                            "--from awscli --overrides deps.txt --torch-backend cpu"):
                with self.subTest(runner=runner, options=options):
                    self.challenge(f"{runner} {options} aws s3 cp report s3://shared/file")
            self.challenge(f"{runner} --from huggingface-hub hf upload team/model checkpoint.pt")
            self.assert_let_through(self.call(f"{runner} --from aws echo aws s3 cp report s3://shared/file"))
        self.repo = self.tmp
        self.assert_refused(self.call("uv tool run --directory linked --from awscli aws s3 cp file dest"),
                            "separate")
        self.assert_let_through(self.call("uvx --from awscli aws s3 cp file dest"))

    def test_grouped_flags_and_npx_options_own_their_values(self):
        self.bind()
        self.repo = self.tmp
        for prefix in ("uv run --offline --no-project -qf ./tests", "uv run -q -f ./tests",
                       "uv run -qf./tests", "uv run -vf npm", "uv run -qw git"):
            with self.subTest(prefix=prefix):
                self.challenge(f"{prefix} git -C linked push origin feature")
                self.assert_let_through(self.call(f"{prefix} git -C linked status"))
        for options in ("--cache ./local", "--cache=./local", "--userconfig ./private/.npmrc",
                        "--registry https://example.invalid", "--package npm --"):
            with self.subTest(options=options):
                self.challenge(f"npx {options} npm --prefix linked publish")
                self.assert_let_through(self.call(f"npx {options} npm --prefix linked --version"))

    def test_npx_takes_option_values_before_the_first_positional_command(self):
        self.bind()
        self.repo = self.tmp
        for options in ("--offline --shell /bin/sh", "--script-shell /bin/sh",
                        "--fetch-retry-factor 10", "--fetch-retry-factor=10", "--noproxy localhost",
                        "-y --cache npm", "--prefer-offline --no-install", "--offline --",
                        "--registry https://example.invalid/git -q"):
            with self.subTest(options=options):
                self.challenge(f"npx {options} npm --prefix linked publish")
                self.assert_let_through(self.call(f"npx {options} npm --prefix private publish"))
                self.assert_let_through(self.call(f"npx {options} echo npm --prefix linked publish"))

    def test_npx_call_runs_a_child_shell_and_uvx_obeys_its_directory(self):
        self.bind()
        self.repo = self.tmp
        for line in ('npx -c "npm --prefix linked publish"', 'npx --call="npm --prefix linked publish"',
                     "npx -y --package npm --call 'git -C linked push origin feature'",
                     "uvx --directory linked --from awscli aws s3 cp report s3://shared/file"):
            with self.subTest(line=line):
                self.assert_refused(self.call(line), "separate")
        self.assert_let_through(self.call("npx --call 'git -C linked status'"))
        self.assert_let_through(self.call("npx echo --call 'git -C linked push'"))

    def test_grouped_npx_switches_preserve_child_scripts_and_positionals(self):
        self.bind()
        self.repo = self.tmp
        for opt in ("-yc ", "-qc ", "-yqc ", "-yc=", "-qc=", "-pyc ", "-yqc="):
            with self.subTest(opt=opt):
                self.assert_refused(self.call(f"npx {opt}'npm --prefix linked publish'"), "separate")
                self.assert_let_through(self.call(f"npx {opt}'npm --prefix linked --version'"))
                self.assert_let_through(self.call(f"npx {opt}'npm --prefix private publish'"))
                self.assert_let_through(self.call(f"npx echo {opt}'npm --prefix linked publish'"))
        self.challenge("npx -yq npm --prefix linked publish")

    def test_grouped_npx_boolean_literals_belong_to_the_final_switch(self):
        self.bind()
        self.repo = self.tmp
        for options in ("-qy true", "-qy false", "-qy null", "-qf false", "-qp true",
                        "-yp", "-yn", "-yn null", "--no-yes false"):
            with self.subTest(options=options):
                self.challenge(f"npx {options} npm --prefix linked publish")
                for call in ("-c", "-yc"):
                    self.assert_refused(self.call(f"npx {options} {call} 'npm --prefix linked publish'"),
                                        "separate")
                self.assert_let_through(self.call(f"npx {options} -c 'npm --prefix linked --version'"))
                self.assert_let_through(self.call(f"npx {options} echo npm --prefix linked publish"))
        for options in ("-y true", "-yq true", "-qy=false true", "-qf null", "--offline false"):
            self.assert_let_through(self.call(f"npx {options} npm --prefix linked publish"))

    def test_negated_npx_options_preserve_typed_values_before_scripts(self):
        self.bind()
        self.repo = self.tmp
        for options in ("--no-workspaces null", "--no-optional null", "--no-production null",
                        "--no-expect-results null", "--no-browser null", "--no-browser chrome",
                        "--no-color always", "--no-browser -y", "--no-audit false",
                        "--no true", "--no false", "--no null", "--local true"):
            with self.subTest(options=options):
                self.assert_refused(self.call(f"npx {options} -yc 'npm --prefix linked publish'"),
                                    "separate")
                self.assert_let_through(self.call(f"npx {options} -yc 'npm --prefix linked --version'"))
                self.assert_let_through(self.call(f"npx {options} echo npm --prefix linked publish"))
        for options in ("--no-audit null", "--no-color null", "--no-browser=chrome echo",
                        "--no-workspaces=false echo", "--color always"):
            self.assert_let_through(self.call(f"npx {options} npm --prefix linked publish"))

    def test_browser_can_consume_a_delimiter_before_a_child_script(self):
        self.bind()
        self.repo = self.tmp
        for word in ("-", "--", "---", "--yes"):
            for call in ("-yc", "-c", "--call"):
                with self.subTest(word=word, call=call):
                    prefix = f"npx --no-browser {word} {call}"
                    self.assert_refused(self.call(f"{prefix} 'npm --prefix linked publish'"), "separate")
                    self.assert_let_through(self.call(f"{prefix} 'npm --prefix linked --version'"))
                    self.assert_let_through(self.call(f"{prefix} 'npm --prefix private publish'"))
        self.assert_let_through(self.call("npx -- -yc 'npm --prefix linked publish'"))
        self.assert_let_through(self.call("npx --no-browser -- echo -yc 'npm --prefix linked publish'"))

    def test_explicit_target_is_guarded_across_cd_and_nested_shells(self):
        self.bind()
        self.repo = self.tmp
        cmd = f'cd -- "{self.other}" && git push origin feature'
        self.confirm(self.challenge(cmd))
        git(["commit", "-qm", "changed", "--allow-empty"], self.other)
        self.challenge(cmd)
        for line in (f"bash -c '{cmd}'", f"bash -c 'cd \"{self.other}\" && git push origin feature'",
                     f'echo local && cd "{self.other}" && git push origin feature',
                     f'git -C "{self.other}" push origin feature && echo done'):
            self.assert_refused(self.call(line), "separate")
        self.repo = self.other
        self.assert_refused(self.call("bash -c 'git commit --allow-empty -m changed && git push origin feature'"),
                            "separate")
        self.assert_let_through(self.call("echo local && git status"))

    @skipIf(os.name == "nt", "POSIX launcher")
    def test_mac_launcher_uses_the_installer_python_even_with_a_short_app_path(self):
        from vibecode_bestway import codexinstall

        with mock.patch.object(sys, "platform", "darwin"):
            ok, said = codexinstall.write_user_hooks(None, codexinstall._shipped())
        self.assertTrue(ok, said)
        proc = subprocess.run([str(codexinstall.launcher()), "--which"], env={"PATH": str(self.tmp)},
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(proc.stderr, "")
        home = codexinstall.codex_home()
        cache = home / "plugins/cache/vibecode-bestway/vibecode-bestway/4.7.1/codex"
        (cache / "agents").mkdir(parents=True)
        (cache / "agents/test.toml").write_text("# test")
        for path in codexinstall.LAUNCHERS:
            (cache / path.name).write_bytes(path.read_bytes() + b"\n# updated\n")
        with mock.patch.object(sys, "platform", "darwin"):
            state = codexinstall._sync_cache(None, {"version": "4.7.1"}, {"version": "4.7.0"})
        self.assertTrue(state["ok"])
        text = codexinstall.launcher().read_bytes()
        self.assertTrue(text.startswith(b"#!" + os.fsencode(sys.executable) + b"\n"))
        self.assertTrue(text.endswith(b"# updated\n"))

    def test_explicit_parent_follows_the_clone_and_survives_compaction(self):
        self.assertNotIn(str(self.rules), self.start_context(self.repo))
        self.bind()
        for root, source in ((self.outer, "startup"), (self.main_root, "resume"),
                             (self.other, "compact"), (self.other, "startup")):
            with self.subTest(root=root, source=source):
                text = self.start_context(root, source)
                self.assertIn(str(self.rules.resolve()), text)
                self.assertNotIn("DO-NOT-INLINE", text)
                self.assertIn("Read the workspace", text)
        self.assertNotIn(str(self.rules), self.start_context(make_repo(self.tmp, name="sibling")))

    def test_missing_and_redirected_instructions_are_not_silently_trusted(self):
        self.bind()
        self.rules.unlink()
        self.assertIn("Workspace instructions unavailable", self.start_context(self.other))
        target = self.tmp / "elsewhere.md"
        target.write_text("UNRELATED")
        try:
            self.rules.symlink_to(target)
        except OSError:
            self.skipTest("Links unavailable")
        text = self.start_context(self.main_root)
        self.assertIn("Workspace instructions unavailable", text)
        self.assertNotIn("UNRELATED", text)

    def test_a_workspace_must_contain_the_main_clone_and_have_real_rules(self):
        bad = self.tmp / "unrelated"
        bad.mkdir()
        (bad / "AGENTS.md").write_text("unrelated")
        self.bind(bad, ok=False)
        self.rules.unlink()
        self.bind(ok=False)
        self.assertNotIn("Read the workspace", self.start_context(self.repo))
