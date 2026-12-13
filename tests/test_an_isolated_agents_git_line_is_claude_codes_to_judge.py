"""An isolated agent's git line is Claude Code's to judge: the plugin neither refuses nor rewrites it (card 0234).

Claude Code (measured on 2.1.337) judges every Bash line of a worktree-isolated session in the Bash
tool's own exec, `judgeBgWorktreeCommand`, after every PreToolUse hook and whatever it decided: a
hook's `allow` does not reach it, and what it judges is the command that runs. Its refusal "names git
in a form too complex to verify that it stays inside the worktree" falls on a line that names git and
carries what only the shell knows when it runs: `$?`, `$(...)`, a variable, a loop, a `{ ...; }` group,
a `{a,b}` list, a heredoc or a subshell. Counted over 23.11-07.12.2026: 85 such refusals in fuddy and
the hackathon, every one of them one of those forms. `cd <own tree> && git ...`, `git -C <own tree> ...`,
a pipe into head, grep, tail or wc, `2>&1`, `;` and `&& ... || ...` ran from an isolated agent as
written. Measured again on 2.1.345 through the REPL's `tools.Bash`: 10 line shapes, among them git in a
loop, `$(git …)`, pipes, `;`, braces and a heredoc, and none refused; direct Bash and Windows untested.

So the plugin's side is three things, pinned here with lines taken from those chats: the forms Claude
Code runs are not refused by this plugin's gate; a line Claude Code refuses reaches it as the agent
wrote it; and a line aimed at another tree is never `allow`ed. A respelling (`updatedInput`) is the
one way a hook changes what Claude Code judges; none is made, so nothing this plugin does can carry
git past Claude Code's guard into another tree.
"""

from __future__ import annotations

import json

from helpers import RepoCase, git

AGENT = "a1f00d"


def lines_claude_code_runs(tree: str) -> tuple[str, ...]:
    """Shapes measured to run from an isolated agent (2.1.337): the refused lines of fuddy and the
    hackathon as they read once their `$?` or variable is cut away, which is Claude Code's remedy."""
    return (
        "git status --short | head -20",
        "git log --oneline -1 2>&1",
        "git status --short; git log --oneline -1",
        f"git -C '{tree}' log --oneline -1",
        f"cd '{tree}' && git log --oneline -8 HEAD && echo --- && git log --oneline -3 main",
        f"cd '{tree}' && git status --short | head -20 && git branch --show-current && git log --oneline -5",
        f"cd '{tree}' && git cat-file -t HEAD 2>&1; echo ---; git rev-parse HEAD",
        f"cd '{tree}' && git diff --stat main | tail -3; git status --short | wc -l",
        "git merge-base --is-ancestor main HEAD && echo anc=yes || echo anc=no",
        "git log --oneline -20 | grep fix",
    )


def lines_claude_code_refuses(tree: str, main: str) -> tuple[str, ...]:
    """The forms that recur among the refusals, each a real line (its tree and refs this fixture's),
    then `escapes`."""
    return (
        # $? after a git command: 10 in the hackathon, 13 in fuddy.
        f"cd '{tree}' && git branch --show-current && git rev-parse main && "
        "git merge-base --is-ancestor main HEAD; echo anc=$?; git log --oneline -1 main",
        "make ci-secrets; echo rc=$?; git log --oneline -2; git status --short",
        # $(...): 13 and 20; the git common dir is reached through one.
        f"cd '{tree}' && test -f \"$(git rev-parse --git-path MERGE_HEAD)\" && echo merging",
        "ls $(git rev-parse --git-common-dir)/vibecode-bestway/ | head -50",
        f"cd '{tree}' && for b in $(git branch -a --format='%(refname:short)' | grep -v worktree); "
        "do git grep -l \"D4\" $b -- docs/plan.md 2>/dev/null; done | head",
        # A loop over literal words: 16.
        "for c in b6d61ea 6ace1d1 eaf4a56; do git show --stat --format='== %h %s' $c | cat; done",
        # A { ...; } group: 5, every one the delta command card 0209 replaced.
        f"cd '{tree}' && {{ git diff --name-only -z main...HEAD; git diff --name-only -z main...main; }} "
        "| xargs -0 git diff --stat main HEAD --",
        # A variable only the shell knows: 38 in fuddy, 8 in the hackathon.
        "git push -u origin docs/x > \"$CLAUDE_JOB_DIR/tmp/push.log\" 2>&1; echo \"exit $?\"; "
        "tail -40 \"$CLAUDE_JOB_DIR/tmp/push.log\"",
        f"d=$(mktemp -d); git clone -q --shared --no-checkout '{main}' $d/t && git -C $d/t branch -r",
        # A {a,b} list: 1.
        f"cd '{tree}' && wc -l src/{{change,estimate}}.py; git log --oneline -1",
    ) + escapes(main)


def escapes(main: str) -> tuple[str, ...]:
    """Lines that point git at the main checkout or hand it to a string, each refused by Claude Code
    with its own reason (measured on 2.1.337)."""
    return (
        f"GIT_DIR='{main}/.git' git commit -qm x",
        f"GIT_WORK_TREE='{main}' git status --short",
        f"git --git-dir='{main}/.git' log --oneline -1",
        f"git --work-tree='{main}' status --short",
        f"git -c core.worktree='{main}' status --short",
        f"git -C '{main}' commit -qm x",
        f"cd '{main}' && git commit -qm x",
        'eval "git commit -qm x"',
        "alias g=git; g commit -qm x",
        "bash -c 'git commit -qm x'",
        "echo HEAD | xargs git log --oneline -1",
    )


class AnIsolatedAgentCase(RepoCase):
    relax_git_policy = False

    def setUp(self) -> None:
        super().setUp()
        self.tree = self.repo / ".claude" / "worktrees" / f"agent-{AGENT}"
        git(["worktree", "add", "-q", "-b", f"worktree-agent-{AGENT}", str(self.tree)], self.repo)

    def answer(self, command: str) -> tuple[dict, str]:
        """What the plugin's gate said to the agent's Bash call, and its reason, the call as
        Claude Code makes it for an agent isolated in `self.tree`."""
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "agent_id": AGENT, "agent_type": "vibecode-bestway:implementer",
            "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
        }, cwd=self.tree)
        self.assertEqual(0, proc.returncode, proc.stderr)
        said = json.loads(proc.stdout) if proc.stdout.strip() else {}
        return said.get("hookSpecificOutput") or {}, self.hook_reason(proc)


class TestTheFormsClaudeCodeRunsPassThePluginsGate(AnIsolatedAgentCase):
    def test_each_runs_as_written(self):
        for command in lines_claude_code_runs(str(self.tree)):
            with self.subTest(command=command):
                said, reason = self.answer(command)
                self.assertNotEqual("deny", said.get("permissionDecision"), reason)
                self.assertNotIn("updatedInput", said)


class TestALineClaudeCodeRefusesReachesItAsWritten(AnIsolatedAgentCase):
    def test_none_is_respelled(self):
        for command in lines_claude_code_refuses(str(self.tree), str(self.repo)):
            with self.subTest(command=command):
                said, _reason = self.answer(command)
                self.assertNotIn("updatedInput", said)


class TestALineAimedAtAnotherTreeIsNeverAllowed(AnIsolatedAgentCase):
    def test_the_gate_never_allows_an_escape(self):
        for command in escapes(str(self.repo)):
            with self.subTest(command=command):
                said, reason = self.answer(command)
                self.assertNotEqual("allow", said.get("permissionDecision"), reason)
