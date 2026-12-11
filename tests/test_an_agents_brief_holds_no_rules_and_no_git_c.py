"""Card 0223: no agent's brief carries the project-rules block or tells it to run `git -C`, under
either profile; under lite, the built-in Explore and Plan are not given the founder's messages.

The rules block (`knowledge.subagent_brief`: the product's non-goals and the domain's entities).
Every agent but the built-in Explore and Plan inherits the project's rules from Claude Code, and the
session that starts an Explore or a Plan has them. The founder, 06.12.2026: «остальные эти правила
и так видят сами ты уверен?», then «в) Оставить как есть: Explore и Plan правил не получают. ведь
кто их запускает и так видит эти правила».

`git -C`: since v2.30.4 (05.12.2026) every brief has said "`git …` in your tree or `git -C <path> …`".
Claude Code refuses a worktree-isolated agent's `git -C` aimed at the shared checkout ("this
command redirects git to the shared checkout via -C. Refusing to run it"): 164 refusals in 9 chats
on this machine, 07.11-06.12.2026.

The founder-message block for Explore and Plan under lite: «3: yes» to "no founder-quote block for
Explore/Plan in lite". Over 1024 agent starts in ten days that block was 2.14M of the briefs' 4.30M
characters. Explore is not given it under full either, as today; Plan still is under full.

Everything else stays: the delegation line, the plain-git line, the card the
session holds, and under lite every agent but Explore and Plan gets the brief full gives.

The profile is set as card 0220 keeps it: one file of the clone's Tier B, `PROFILE_FILE`, holding
`{"profile": "lite"}`. No file is full. Every fixture is synthetic: a temporary repository and the
suite's sandbox HOME (`helpers`).
"""

from __future__ import annotations

import json
import os

from helpers import REPO_ROOT, RepoCase, gate_module, sid

from claude_bestpractice import knowledge, plan, store

# Where card 0220 keeps the clone's profile, in Tier B. The one line that follows 0220's choice.
PROFILE_FILE = "profile.json"

PRODUCT = """# Product

## What this is
A shop for spare parts.

## Non-goals
- **Not a marketplace.** NONGOAL-MARK one seller only.
- Not for teams.
"""

ENTITIES = """Part:
  what: a spare part on sale ENTITY-MARK
  code: Part @ src/app.py
  invariants: its price is above zero
  depends_on: none
  breaks_if_wrong: a part is sold for nothing
"""

ASK = "Сделай экран входа по коду из письма, без пароля, код живёт десять минут FOUNDER-MARK"

# Every kind of agent a session starts: the built-ins, this plugin's own, a fork.
KINDS = ("Explore", "Plan", "general-purpose", "claude-code-guide", "fork",
         "bestpractice:implementer", "bestpractice:planner", "bestpractice:independent-reviewer",
         "bestpractice:web-researcher")
# The kinds lite briefs exactly as full does: all but Explore and Plan.
AS_UNDER_FULL = tuple(kind for kind in KINDS if kind not in ("Explore", "Plan"))
# The kinds given the founder's messages today, under full; lite keeps them.
HEAR_THE_FOUNDER = ("general-purpose", "bestpractice:implementer", "bestpractice:planner",
                    "bestpractice:independent-reviewer")
# What marks the rules block: the product's non-goals and the domain's entities.
RULES_MARKS = ("NONGOAL-MARK", "# Non-goals", "ENTITY-MARK", "## Entities")
# What marks the founder-message block.
FOUNDER_MARKS = ("FOUNDER-MARK", "The founder's messages")
# What marks the card section: the held card's title and where its spec is.
CARD_MARKS = ("HELD-MARK", "claude-bp-plan show")


class BriefCase(RepoCase):
    """A repository with product non-goals and an entity, and chat S in it: the founder asked S for
    something, and S holds one card. What SubagentStart hands each kind of agent S starts."""

    # A session start and a prompt: built once a class and put back for each test (card 0071).
    tree_kept = True

    def setUp(self) -> None:
        super().setUp()
        if self.restored("briefed"):
            return
        self.write(".claude/rules/product.md", PRODUCT)
        self.write(".claude/domain/entities.yaml", ENTITIES)
        self.write("src/app.py", "class Part:\n    pass\n")
        self.commit("the shop, its product rules and its entities")
        for gate, event in (("session-start", {"hook_event_name": "SessionStart", "source": "startup"}),
                            ("prompt-capture", {"hook_event_name": "UserPromptSubmit", "prompt": ASK})):
            proc = self.hook(gate, **event)
            self.assertEqual(0, proc.returncode, proc.stderr)
        ctx = self.ctx()
        card = plan.add(ctx, "Login by a code HELD-MARK", paths=["src/app.py"],
                        done_when="a code from the letter logs the customer in")
        plan.claim(ctx, card.id, sid(self.repo, "S"), ctx.branch)
        self.keep("briefed")

    def hook(self, gate: str, **event):
        # The plugin's own agent definitions are found as an installed copy finds them.
        return self.run_hook(gate, {"session_id": "S", **event},
                             env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(REPO_ROOT / "plugin")})

    def profile(self, name: str | None) -> None:
        """The clone's profile as card 0220 keeps it; None is a clone that never switched: full."""
        path = store.tier_b(self.ctx(), PROFILE_FILE)
        if name is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"profile": name}), encoding="utf-8")

    def brief(self, kind: str, profile: str | None = None, agent: str = "a1") -> str:
        """What SubagentStart hands an agent of `kind` S starts, under `profile`."""
        self.profile(profile)
        proc = self.hook("subagent-brief", hook_event_name="SubagentStart", agent_id=agent,
                         agent_type=kind)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def assert_no_rules(self, said: str) -> None:
        self.assertEqual([], rules_in(said), said[:1200])

    def assert_no_kind_is_handed_rules(self, profile: str | None) -> None:
        """Every kind's brief at once: which kinds were handed which marks of the rules block."""
        handed = {kind: rules_in(said) for kind in KINDS
                  if rules_in(said := self.brief(kind, profile))}
        self.assertEqual({}, handed)


def rules_in(said: str) -> list[str]:
    """The marks of the rules block a brief carries."""
    return [mark for mark in RULES_MARKS if mark in said]


class TestNoAgentIsHandedTheProjectRules(BriefCase):
    def test_the_fixture_has_rules_to_hand(self):
        """The rules block is still what the knowledge layer says: `claude-bp-knowledge brief`."""
        held = knowledge.subagent_brief(self.ctx())
        self.assertIn("NONGOAL-MARK", held)
        self.assertIn("ENTITY-MARK", held)
        self.assert_no_rules(self.brief("bestpractice:implementer"))

    def test_no_kind_is_handed_them_under_full(self):
        self.assert_no_kind_is_handed_rules(None)

    def test_no_kind_is_handed_them_under_lite(self):
        self.assert_no_kind_is_handed_rules("lite")


class TestNoAgentIsToldToRunGitC(BriefCase):
    def test_no_kind_is_told_it_under_either_profile(self):
        told = [(profile, kind) for profile in (None, "lite") for kind in KINDS
                if "git -C" in self.brief(kind, profile)]
        self.assertEqual([], told)

    def test_the_delegation_and_plain_git_lines_still_open_every_brief(self):
        module = gate_module("subagent-brief")
        opening = module.DELEGATION + "\n" + module.GIT_PLAIN
        self.assertNotIn("git -C", opening)
        opened = [(profile, kind) for profile in (None, "lite") for kind in KINDS
                  if not self.brief(kind, profile).startswith(opening)]
        self.assertEqual([], opened)

    def test_the_git_line_still_names_what_claude_code_refuses(self):
        line = gate_module("subagent-brief").GIT_PLAIN
        self.assertNotIn("git -C", line)
        for words in ("one plain command", "cd", "$(", "pipe", "loop"):
            self.assertIn(words, line)
        self.assertNotIn("\n", line)


class TestUnderLiteExploreAndPlanAreNotGivenTheFoundersMessages(BriefCase):
    def test_plan_is_given_them_under_full_and_not_under_lite(self):
        full = self.brief("Plan")
        for mark in FOUNDER_MARKS:
            self.assertIn(mark, full)
        lite = self.brief("Plan", "lite")
        for mark in FOUNDER_MARKS:
            self.assertNotIn(mark, lite)

    def test_the_rest_of_plans_brief_stays_under_lite(self):
        module = gate_module("subagent-brief")
        lite = self.brief("Plan", "lite")
        self.assertNotIn("FOUNDER-MARK", lite)
        for kept in (module.DELEGATION, module.GIT_PLAIN, *CARD_MARKS):
            self.assertIn(kept, lite)

    def test_explore_and_plan_are_not_given_them_under_lite(self):
        given = {kind: marks for kind in ("Plan", "Explore")
                 if (marks := [mark for mark in FOUNDER_MARKS if mark in self.brief(kind, "lite")])}
        self.assertEqual({}, given)


class TestUnderLiteEveryOtherAgentIsBriefedAsUnderFull(BriefCase):
    def test_each_kind_but_explore_and_plan_gets_the_brief_full_gives(self):
        for kind in AS_UNDER_FULL:
            full, lite = self.brief(kind, None, "a1"), self.brief(kind, "lite", "a2")
            self.assert_no_rules(lite)
            if kind == "bestpractice:implementer":  # lite's one line on tests (decision 0202)
                lite = "\n\n".join(p for p in lite.split("\n\n") if not p.startswith("Lite: "))
            self.assertEqual(full, lite, kind)

    def test_the_makers_and_judges_keep_the_founders_messages_and_the_card(self):
        for kind in HEAR_THE_FOUNDER:
            said = self.brief(kind, "lite")
            self.assert_no_rules(said)
            missing = [mark for mark in (*FOUNDER_MARKS, *CARD_MARKS) if mark not in said]
            self.assertEqual([], missing, kind)
