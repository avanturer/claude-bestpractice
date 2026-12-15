"""Card 0270: under Codex a gate judges what it judges under Claude Code, and answers in the shape
Codex 0.177.4 acts on.

A gate learns its host from `--host=codex`, which every command of `plugin/hooks/codex.json` passes;
without it every gate answers Claude Code as it always has (the rest of the suite holds that).

Codex refuses a PreToolUse answer that says `suppressOutput`, `continue: false`, `stopReason`,
`permissionDecision: ask`, or `allow` without `updatedInput`: the hook counts as failed, and
`pre-tool` runs there with `onFailure: block`, so any of them refuses the call it meant to let
through. A Stop gate answers in JSON on exit 0, `{"decision": "block", "reason": ...}`: the turn
goes on and the model is handed `reason`. Both from `codex-rs/hooks/src/engine/output_parser.rs` and
`codex-rs/hooks/src/schema.rs`, rust-v0.177.4, and measured on Codex 0.177.4.

`apply_patch` is ONE call per patch, the whole patch in `tool_input.command`: every file it adds or
updates is a write the credential scan reads by the lines the patch adds to it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from unittest import mock

from helpers import BIN, REPO_ROOT, make_repo
from test_gates import GateCase

from vibecode_bestway import config, store

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "codex"
# A token GitHub's scanners know the shape of, put together here so this file carries none.
TOKEN = "ghp_" + "Zx8Lq2Wv9Rt4Yp1NZx8Lq2Wv9Rt4Yp1NAbCd"
AWS_KEY = "AKIA" + "Q2W3E4R5T6Y7U2I3"

UNIVERSAL = {"continue", "stopReason", "suppressOutput", "systemMessage"}
PRE_TOOL_SPECIFIC = {"hookEventName", "permissionDecision", "permissionDecisionReason",
                     "updatedInput", "additionalContext"}


def codex_refusal(event: str, proc: subprocess.CompletedProcess) -> str:
    """Why Codex 0.177.4 would count this gate's answer as a failed hook, or "" when it acts on it.

    Exit 2 is acted on when stderr says why; any other exit but 0 fails. On exit 0 an empty stdout
    is "no opinion", and anything else must be one JSON object of the keys Codex parses for the
    event, none of the ones it refuses there.
    """
    if proc.returncode == 2:
        return "" if proc.stderr.strip() else "exit 2 with nothing on stderr"
    if proc.returncode != 0:
        return f"exit {proc.returncode}"
    if not proc.stdout.strip():
        return ""
    try:
        said = json.loads(proc.stdout)
    except ValueError:
        return "stdout is not JSON"
    if not isinstance(said, dict):
        return "stdout is not a JSON object"
    if event == "Stop":
        return _stop_refusal(said)
    return _pre_tool_refusal(said)


def _stop_refusal(said: dict) -> str:
    unknown = set(said) - UNIVERSAL - {"decision", "reason"}
    if unknown:
        return f"keys Codex does not parse for Stop: {sorted(unknown)}"
    if "decision" in said and (said["decision"] != "block" or not str(said.get("reason", "")).strip()):
        return "a Stop decision other than block with a reason"
    return ""


def _pre_tool_refusal(said: dict) -> str:
    unknown = set(said) - UNIVERSAL - {"decision", "reason", "hookSpecificOutput"}
    if unknown:
        return f"keys Codex does not parse for PreToolUse: {sorted(unknown)}"
    return (_universal_refusal(said) or _legacy_refusal(said)
            or _specific_refusal(said.get("hookSpecificOutput") or {}))


def _universal_refusal(said: dict) -> str:
    if said.get("continue") is False or "stopReason" in said or said.get("suppressOutput"):
        return "continue:false, stopReason or suppressOutput, which PreToolUse refuses"
    return ""


def _legacy_refusal(said: dict) -> str:
    if said.get("decision") == "approve" or ("reason" in said and "decision" not in said):
        return "a legacy decision Codex refuses"
    return ""


def _specific_refusal(specific: dict) -> str:
    unknown = set(specific) - PRE_TOOL_SPECIFIC
    if unknown:
        return f"hookSpecificOutput keys Codex does not parse: {sorted(unknown)}"
    if specific and specific.get("hookEventName") != "PreToolUse":
        return "hookSpecificOutput for another event"
    decision = specific.get("permissionDecision")
    if decision == "ask":
        return "permissionDecision ask"
    if (decision == "allow") != ("updatedInput" in specific):
        return "allow without updatedInput, or updatedInput without allow"
    if decision == "deny" and not str(specific.get("permissionDecisionReason", "")).strip():
        return "deny without a reason"
    return ""


class CodexCase(GateCase):
    """Gates run as Codex runs them on a POSIX host: `"<bin>/<gate>" --host=codex`, a real
    Codex payload on stdin with this repository as its directory."""

    def codex(self, gate: str, fixture: str, **changed) -> subprocess.CompletedProcess:
        payload = json.loads((FIXTURES / fixture).read_text(encoding="utf-8"))
        payload.update(cwd=str(self.repo), transcript_path=str(self.tmp / "rollout.jsonl"))
        payload.update(changed)
        return subprocess.run([sys.executable, str(BIN / gate), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, check=False)

    def patch(self, *body: str) -> subprocess.CompletedProcess:
        text = "\n".join(("*** Begin Patch", *body, "*** End Patch"))
        return self.codex("pre-tool", "PreToolUse.apply_patch.json",
                          tool_input={"command": text})

    def assert_refused(self, proc: subprocess.CompletedProcess, why: str) -> None:
        self.assertEqual("", codex_refusal("PreToolUse", proc), proc.stdout + proc.stderr)
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
        self.assertIn(why, self.hook_reason(proc))

    def assert_let_through(self, proc: subprocess.CompletedProcess) -> None:
        self.assertEqual("", codex_refusal("PreToolUse", proc), proc.stdout + proc.stderr)
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)


class TestScopedRulesOnCodex(CodexCase):
    def test_windows_patch_names_both_ends_of_a_move_and_a_deletion(self) -> None:
        self.write("old/a.py", "a = 1\n")
        self.write("drop/b.py", "b = 2\n")
        for directory in ("old", "new", "drop"):
            self.write(f".claude/rules/{directory}.md", f'---\npaths: ["{directory}/**"]\n---\n')
        text = ("*** Begin Patch\n*** Update File: old/a.py\n*** Move to: new/a.py\n@@\n"
                "-a = 1\n+a = 2\n*** Delete File: drop/b.py\n*** End Patch")
        proc = self.codex("pre-tool", "PreToolUse.apply_patch.json", tool_input={"command": text},
                          transcript_path=r"C:\Users\Test\.codex\rollout.jsonl")
        self.assert_let_through(proc)
        for directory in ("old", "new", "drop"):
            self.assertEqual(1, proc.stdout.count(directory + ".md"), proc.stdout)

    def test_windows_patch_deleting_from_outside_git_finds_the_project(self) -> None:
        page = self.write("drop/b.py", "b = 2\n")
        self.write(".claude/rules/drop.md", '---\npaths: ["drop/**"]\n---\n')
        text = f"*** Begin Patch\n*** Delete File: {page}\n*** End Patch"
        with mock.patch.object(self, "repo", self.tmp), mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
            proc = self.codex("pre-tool", "PreToolUse.apply_patch.json", tool_input={"command": text},
                              transcript_path=r"C:\Users\Test\.codex\rollout.jsonl")
        self.assert_let_through(proc)
        self.assertIn("drop.md", proc.stdout)

    def test_a_departing_link_is_scoped_by_its_name(self) -> None:
        target = self.write("old/a.py", "a = 1\n")
        (self.repo / "linked").mkdir()
        (self.repo / "linked/gone.py").symlink_to(target)
        self.write(".claude/rules/link.md", '---\npaths: ["linked/**"]\n---\n')
        self.write(".claude/rules/old.md", '---\npaths: ["old/**"]\n---\n')
        proc = self.patch("*** Delete File: linked/gone.py")
        self.assert_let_through(proc)
        self.assertIn("link.md", proc.stdout)
        self.assertNotIn("old.md", proc.stdout)

    def test_from_outside_git_a_departing_link_uses_its_own_projects_opt_in(self) -> None:
        enabled = self.repo
        disabled = make_repo(self.tmp, "other", relax_git_policy=True)
        (disabled / ".claude/vibecode-bestway/config.json").write_text('{"enabled": false}')
        for owner, target, rule in ((enabled, disabled, "link.md"), (disabled, enabled, "private.md")):
            (target / "old.py").write_text("a = 1\n")
            (owner / "linked").mkdir()
            link = owner / "linked/gone.py"
            link.symlink_to(target / "old.py")
            (owner / ".claude/rules").mkdir()
            (owner / ".claude/rules" / rule).write_text('---\npaths: ["linked/**", "old.py"]\n---\n')
        with mock.patch.object(self, "repo", self.tmp), mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
            for owner in (enabled, disabled):
                with self.subTest(owner=owner):
                    proc = self.patch(f"*** Delete File: {owner / 'linked/gone.py'}")
                    self.assert_let_through(proc)
                    self.assertEqual(int(owner == enabled), proc.stdout.count("link.md"), proc.stdout)
                    self.assertNotIn("private.md", proc.stdout)

    def test_an_opted_out_project_neither_contributes_nor_hides_a_rule(self) -> None:
        self.write(".claude/rules/design.md", '---\npaths: ["app/**"]\n---\n')
        other = make_repo(self.tmp, "other", relax_git_policy=True)
        (other / ".claude/rules").mkdir()
        (other / ".claude/rules/private.md").write_text('---\npaths: ["app/**"]\n---\n')
        (other / ".claude/vibecode-bestway/config.json").write_text('{"enabled": false}')
        active = (f"*** Add File: {self.repo / 'app/a.py'}", "+a = 1")
        disabled = (f"*** Add File: {other / 'app/b.py'}", "+b = 2")
        for cwd in (self.repo, self.tmp):
            with mock.patch.object(self, "repo", cwd), mock.patch.dict(os.environ):
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
                for first, last in ((active, disabled), (disabled, active)):
                    with self.subTest(cwd=cwd, last=last[0]):
                        proc = self.patch(*first, *last)
                        self.assert_let_through(proc)
                        self.assertIsNone(self.hook_decision(proc))
                        self.assertEqual(1, proc.stdout.count("design.md"))
                        self.assertNotIn("private.md", proc.stdout)

    def test_scratch_file_before_or_after_a_project_edit_keeps_its_rule(self) -> None:
        page = self.write("app/home.tsx", "export {}\n")
        self.write(".claude/rules/design.md", '---\npaths: ["app/**"]\n---\n')
        update = (f"*** Update File: {page}", "@@", " export {}", "+// header")
        scratch = (f"*** Add File: {self.tmp / 'notes.txt'}", "+ok")
        for profile in (config.FULL, config.LITE):
            store.write_json(store.tier_b(self.ctx(), config.PROFILE_FILE), {"profile": profile})
            # Run the hook from outside Git, with no project or transcript fallback.
            with mock.patch.object(self, "repo", self.tmp), mock.patch.dict(os.environ):
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
                for first, last in ((update, scratch), (scratch, update)):
                    with self.subTest(profile=profile, last=last[0]):
                        proc = self.patch(*first, *last)
                        self.assert_let_through(proc)
                        self.assertIsNone(self.hook_decision(proc))
                        self.assertEqual(1, proc.stdout.count("design.md"))

    def test_each_edit_uses_its_own_tree_even_when_the_shell_is_in_another(self) -> None:
        self.write(".claude/rules/docs.md", '---\npaths: ["docs/**"]\n---\n')
        self.write(".claude/rules/local.md", '---\npaths: ["app/**"]\n---\n')
        other = make_repo(self.tmp, "other")
        rules = other / ".claude/rules"
        rules.mkdir(parents=True)
        (rules / "design.md").write_text('---\npaths: ["app/**"]\n---\n')
        private = self.tmp / "private.md"
        private.write_text('---\npaths: ["app/**"]\n---\n')
        (rules / "linked.md").symlink_to(private)
        page = other / "app/home.tsx"
        page.parent.mkdir()
        page.write_text("export {}\n")
        proc = self.patch(
            "*** Add File: docs/page.md", "+ok", f"*** Update File: {page}", "@@", " export {}", "+// header"
        )
        self.assert_let_through(proc)
        self.assertIsNone(self.hook_decision(proc))
        self.assertIn("docs.md", proc.stdout)
        self.assertIn("design.md", proc.stdout)
        self.assertNotIn("linked.md", proc.stdout)
        self.assertNotIn("local.md", proc.stdout)

    def test_an_unmatched_patch_stays_silent_even_with_a_bad_glob(self) -> None:
        self.write(".claude/rules/bad.md", '---\npaths: ["[z-a]"]\n---\n')
        self.write(".claude/rules/ops.md", '---\npaths: ["ops/**"]\n---\n')
        proc = self.patch("*** Add File: notes.txt", "+ok")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assert_let_through(proc)
        self.assertNotIn("ops.md", proc.stdout)
        self.assertNotIn("bad.md", proc.stdout)

    def test_existing_and_new_files_name_only_their_project_rules_once_per_patch(self) -> None:
        self.write("app/home.tsx", "export {}\n")
        design = self.write(".claude/rules/ui/design.md", '---\npaths: ["app/**"]\n---\nPRIVATE BODY\n')
        style = self.write(".claude/rules/style.md", '---\npaths: ["app/*.css"]\n---\n')
        self.write(".claude/rules/ops.md", '---\npaths: ["ops/**"]\n---\n')
        self.write(".claude/rules/all.md", "# Everywhere\n")
        home = self.tmp / "claude"
        (home / "rules").mkdir(parents=True)
        (home / "rules/personal.md").write_text('---\npaths: ["app/**"]\n---\n')
        for profile in (config.FULL, config.LITE):
            with self.subTest(profile=profile), mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(home)}):
                store.write_json(store.tier_b(self.ctx(), config.PROFILE_FILE), {"profile": profile})
                update = (f"*** Update File: {self.repo / 'app/home.tsx'}", "@@", " export {}", "+// header")
                existing = self.patch(*update)
                self.assert_let_through(existing)
                self.assertIsNone(self.hook_decision(existing))
                self.assertIn(
                    str(design.resolve()),
                    json.loads(existing.stdout)["hookSpecificOutput"]["additionalContext"],
                )
                self.assertNotIn("style.md", existing.stdout)
                patch = self.patch(
                    *update,
                    "*** Add File: app/home.css",
                    "+body {}",
                    "*** Add File: app/new.css",
                    "+p {}",
                    "*** Add File: notes.txt",
                    "+ok",
                )
                self.assert_let_through(patch)
                self.assertIsNone(self.hook_decision(patch))
                context = json.loads(patch.stdout)["hookSpecificOutput"]["additionalContext"]
                self.assertEqual(1, context.count(str(design.resolve())))
                self.assertEqual(1, context.count(str(style.resolve())))
                for excluded in ("ops.md", "all.md", "personal.md", "PRIVATE BODY"):
                    self.assertNotIn(excluded, context)


class TestAPatchIsJudgedAsTheWritesItMakes(CodexCase):
    def test_a_secret_in_a_file_the_patch_adds_is_refused(self):
        proc = self.patch("*** Add File: src/settings.py", f'+API_TOKEN = "{TOKEN}"')
        self.assert_refused(proc, "credential")

    def test_a_secret_added_to_a_file_the_patch_updates_is_refused(self):
        self.write("deploy.env", "REGION=eu\n")
        self.commit("the deploy settings")
        proc = self.patch("*** Update File: deploy.env", "@@", " REGION=eu", f"+AWS_ACCESS_KEY_ID={AWS_KEY}")
        self.assert_refused(proc, "credential")

    def test_the_second_file_of_a_patch_is_judged_as_much_as_the_first(self):
        proc = self.patch("*** Add File: notes.txt", "+nothing secret here",
                          "*** Add File: src/client.py", f'+TOKEN = "{TOKEN}"')
        self.assert_refused(proc, "credential")

    def test_a_patch_that_takes_a_secret_out_is_let_through(self):
        """Only what a patch adds reaches the file: the line it removes is the fix."""
        self.write("src/client.py", f'TOKEN = "{TOKEN}"\n')
        proc = self.patch("*** Update File: src/client.py", "@@",
                          f'-TOKEN = "{TOKEN}"', '+TOKEN = os.environ["TOKEN"]')
        self.assert_let_through(proc)

    def test_the_patch_codex_sent_goes_through_on_an_answer_codex_takes(self):
        self.write("README.md", "line one\n")
        proc = self.codex("pre-tool", "PreToolUse.apply_patch.json")
        self.assert_let_through(proc)

    def test_a_write_outside_every_repository_hides_no_later_secret(self):
        """Card 0290: a patch run from outside every repository, writing a scratch file there and a
        secret into the repository, is refused whichever of the two it writes first."""
        outside = self.tmp / "outside"
        outside.mkdir()
        scratch = f"*** Add File: {outside / 'notes.txt'}", "+hello"
        secret = f"*** Add File: {self.repo / 'config.py'}", f'+TOKEN = "{TOKEN}"'
        payload = json.loads((FIXTURES / "PreToolUse.apply_patch.json").read_text(encoding="utf-8"))
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        for first, second in ((secret, scratch), (scratch, secret)):
            text = "\n".join(("*** Begin Patch", *first, *second, "*** End Patch"))
            payload.update(cwd=str(outside), transcript_path=str(self.tmp / "rollout.jsonl"),
                           tool_input={"command": text})
            proc = subprocess.run([sys.executable, str(BIN / "pre-tool"), "--host=codex"],
                                  input=json.dumps(payload), capture_output=True, text=True,
                                  cwd=str(outside), env=env, timeout=180, check=False)
            self.assert_refused(proc, "credential")


class TestOneRuleForBothHosts(CodexCase):
    def test_both_hosts_refuse_the_same_secret_for_the_same_reason(self):
        content = f'API_TOKEN = "{TOKEN}"\n'
        claude = self.gate("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "src" / "settings.py"), "content": content}})
        codex = self.patch("*** Add File: src/settings.py", "+" + content.rstrip("\n"))
        self.assertEqual("deny", self.hook_decision(claude), claude.stdout)
        self.assert_refused(codex, "credential")
        self.assertEqual(self.hook_reason(claude).splitlines()[0], self.hook_reason(codex).splitlines()[0])


class TestAnOrdinaryCodexCall(CodexCase):
    def test_a_shell_call_goes_through_on_an_answer_codex_takes(self):
        self.assert_let_through(self.codex("pre-tool", "PreToolUse.Bash.json"))

    def test_a_call_the_gate_vouches_for_is_not_turned_into_a_refusal(self):
        """Claude Code is told `allow` for a read like this one. Codex takes `allow` only with
        `updatedInput`, and counts it a failed hook without: under `onFailure: block` that
        refuses the very call the gate vouched for."""
        proc = self.codex("pre-tool", "PreToolUse.Bash.json",
                          tool_input={"command": "git log --oneline -5"})
        self.assert_let_through(proc)


class TestTheTurnEndsAsCodexReadsIt(CodexCase):
    def test_a_red_suite_holds_the_turn_with_a_block_codex_acts_on(self):
        self.a_red_suite()
        self.codex("session-start", "SessionStart.json")
        self.write("feature.py", "x = 1\n")
        proc = self.codex("evidence-gate", "Stop.json")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertEqual("", codex_refusal("Stop", proc), proc.stdout + proc.stderr)
        said = json.loads(proc.stdout)
        self.assertEqual("block", said.get("decision"), proc.stdout)
        self.assertIn("not done yet", said["reason"])


if __name__ == "__main__":
    import unittest

    unittest.main()
