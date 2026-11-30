"""The DECIDED layer: caps, anchor integrity, decision records, the subagent brief."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase

from claude_bestpractice import knowledge

GOOD_PRODUCT = """# Product

## What this is
A ledger for freelancers.

## Who it is for
Solo contractors invoicing under ten clients.

## Non-goals
- Payroll
- Multi-currency
- Anything requiring an accountant to operate

## Current priority
Invoice PDF export.
"""

GOOD_ENTITIES = """Invoice:
  what: a billable document sent to one client
  code: Invoice @ src/models.py
  invariants: total equals the sum of line items
  depends_on: Client
  breaks_if_wrong: clients are billed twice
Client:
  what: the person who receives invoices
  code: Client @ src/models.py
  invariants: email is unique
  depends_on: none
  breaks_if_wrong: invoices go to the wrong inbox
Payment:
  what: money received against an invoice
  code: Payment @ src/models.py
  invariants: never exceeds the invoice total
  depends_on: Invoice
  breaks_if_wrong: revenue is overstated
"""

MODELS = "class Invoice:\n    pass\n\n\nclass Client:\n    pass\n\n\nclass Payment:\n    pass\n"


class KnowledgeCase(RepoCase):
    def seed(self, product: str = GOOD_PRODUCT, entities: str = GOOD_ENTITIES) -> None:
        self.write("src/models.py", MODELS)
        self.write(f"{knowledge.RULES_DIR}/{knowledge.PRODUCT}", product)
        self.write(f"{knowledge.DOMAIN_DIR}/{knowledge.ENTITIES}", entities)

    def problems(self) -> list[str]:
        return [str(p) for p in knowledge.validate(self.ctx())]


class TestEntityParsing(unittest.TestCase):
    def test_parses_names_and_keys(self):
        entities = knowledge.parse_entities(GOOD_ENTITIES)
        self.assertEqual([e.name for e in entities], ["Invoice", "Client", "Payment"])
        self.assertEqual(entities[0].code, "Invoice @ src/models.py")
        self.assertIn("sum of line items", entities[0].invariants)

    def test_ignores_comments_and_blank_lines(self):
        entities = knowledge.parse_entities("# a comment\n\nA:\n  what: thing\n")
        self.assertEqual([e.name for e in entities], ["A"])

    def test_unknown_keys_are_dropped(self):
        entities = knowledge.parse_entities("A:\n  what: thing\n  nonsense: x\n")
        self.assertEqual(entities[0].what, "thing")
        self.assertFalse(hasattr(entities[0], "nonsense"))


class TestAnchors(KnowledgeCase):
    def test_resolving_anchor_passes(self):
        self.seed()
        self.assertEqual(self.problems(), [])

    def test_renamed_symbol_breaks_the_anchor(self):
        """The whole point: a rename fails loudly instead of describing a ghost."""
        self.seed()
        self.write("src/models.py", MODELS.replace("class Invoice:", "class Bill:"))
        problems = self.problems()
        self.assertTrue(any("no longer resolves" in p for p in problems), problems)

    def test_moved_file_breaks_the_anchor(self):
        self.seed()
        (self.repo / "src" / "models.py").unlink()
        self.assertTrue(any("no longer resolves" in p for p in self.problems()))

    def test_bare_path_anchor_is_accepted(self):
        self.seed(entities=GOOD_ENTITIES.replace("Invoice @ src/models.py", "src/models.py"))
        self.assertEqual(self.problems(), [])


class TestCaps(KnowledgeCase):
    def test_product_without_non_goals_is_refused(self):
        self.seed(product="# Product\n\n## What this is\nA thing.\n")
        self.assertTrue(any("non-goals" in p for p in self.problems()))

    def test_oversized_product_is_refused(self):
        self.seed(product=GOOD_PRODUCT + "\n".join(f"line {i}" for i in range(80)))
        self.assertTrue(any("over 60 lines" in p for p in self.problems()))

    def test_too_many_entities_is_refused(self):
        blocks = "".join(
            f"E{i}:\n  what: w\n  code: src/models.py\n  invariants: i\n"
            f"  depends_on: d\n  breaks_if_wrong: b\n"
            for i in range(15)
        )
        self.seed(entities=blocks)
        self.assertTrue(any("entities; keep between" in p for p in self.problems()))

    def test_missing_entity_key_is_refused(self):
        self.seed(entities="Invoice:\n  what: a doc\n  code: Invoice @ src/models.py\n")
        self.assertTrue(any("missing" in p for p in self.problems()))

    def test_prescriptive_glossary_line_is_refused(self):
        self.seed()
        self.write(
            f"{knowledge.RULES_DIR}/{knowledge.GLOSSARY}",
            "# Glossary\nRun — you should always use this term.\n",
        )
        self.assertTrue(any("prescriptive" in p for p in self.problems()))

    def test_overlong_glossary_line_is_refused(self):
        self.seed()
        self.write(
            f"{knowledge.RULES_DIR}/{knowledge.GLOSSARY}",
            "# Glossary\nRun — " + "x" * 200 + "\n",
        )
        self.assertTrue(any("over 160 chars" in p for p in self.problems()))


class TestDecisions(KnowledgeCase):
    def decision(self, name: str, body: str) -> None:
        self.write(f"{knowledge.DECISIONS_DIR}/{name}", body)

    def test_valid_record_passes(self):
        self.seed()
        self.decision(
            "0001-use-sqlite.md",
            "---\ntitle: Use SQLite\npaths: src/**\n---\n\n## Decision\nSQLite.\n\n"
            "## Why\nOne process, no ops.\n\n## Rejected\n- Postgres: needs a server we will not run.\n",
        )
        self.assertEqual(self.problems(), [])

    def test_record_without_rejected_section_is_refused(self):
        self.seed()
        self.decision(
            "0001-x.md", "---\ntitle: X\npaths: src/**\n---\n\n## Decision\nX.\n\n## Why\nBecause.\n"
        )
        self.assertTrue(any("Rejected" in p for p in self.problems()))

    def test_record_without_paths_is_refused(self):
        """Without a path scope it loads in every session forever."""
        self.seed()
        self.decision(
            "0001-x.md",
            "---\ntitle: X\n---\n\n## Decision\nX.\n\n## Why\nY.\n\n## Rejected\n- Z: no.\n",
        )
        self.assertTrue(any("no `paths:`" in p for p in self.problems()))

    def test_paths_glob_matching_nothing_is_refused(self):
        self.seed()
        self.decision(
            "0001-x.md",
            "---\ntitle: X\npaths: gone/**\n---\n\n## Decision\nX.\n\n## Why\nY.\n\n"
            "## Rejected\n- Z: no.\n",
        )
        self.assertTrue(any("matches nothing" in p for p in self.problems()))

    def test_oversized_record_is_refused(self):
        self.seed()
        body = "---\ntitle: X\npaths: src/**\n---\n\n## Decision\nX.\n\n## Why\nY.\n\n## Rejected\n"
        body += "\n".join(f"- alt{i}: no" for i in range(60))
        self.decision("0001-x.md", body)
        self.assertTrue(any("over 40 lines" in p for p in self.problems()))


class TestIndex(KnowledgeCase):
    def test_index_lists_records(self):
        self.seed()
        self.write(
            f"{knowledge.DECISIONS_DIR}/0001-a.md",
            "---\ntitle: First\npaths: src/**\n---\n\n## Rejected\n- x: no\n",
        )
        index = knowledge.build_index(self.ctx())
        self.assertIn("First", index)
        self.assertIn("0001-a.md", index)

    def test_superseded_records_drop_out_of_the_index(self):
        """Retired by a later record, never deleted. The history stays true."""
        self.seed()
        self.write(
            f"{knowledge.DECISIONS_DIR}/0001-old.md",
            "---\ntitle: Old way\npaths: src/**\n---\n\n## Rejected\n- x: no\n",
        )
        self.write(
            f"{knowledge.DECISIONS_DIR}/0002-new.md",
            "---\ntitle: New way\npaths: src/**\nsupersedes: 0001\n---\n\n## Rejected\n- x: no\n",
        )
        index = knowledge.build_index(self.ctx())
        self.assertNotIn("Old way", index)
        self.assertIn("New way", index)
        self.assertTrue((self.repo / knowledge.DECISIONS_DIR / "0001-old.md").exists())

    def test_index_respects_its_line_cap(self):
        self.seed()
        for i in range(30):
            self.write(
                f"{knowledge.DECISIONS_DIR}/{i:04d}-d.md",
                f"---\ntitle: D{i}\npaths: src/**\n---\n\n## Rejected\n- x: no\n",
            )
        lines = knowledge.build_index(self.ctx()).splitlines()
        self.assertLessEqual(len(lines), knowledge.INDEX_MAX_LINES)


class TestSubagentBrief(KnowledgeCase):
    def test_carries_non_goals_and_entities(self):
        self.seed()
        brief = knowledge.subagent_brief(self.ctx())
        self.assertIn("Payroll", brief)
        self.assertIn("Invoice", brief)
        self.assertIn("breaks if wrong", brief)

    def test_respects_its_budget(self):
        self.seed()
        self.assertLessEqual(len(knowledge.subagent_brief(self.ctx(), max_chars=200)), 200)

    def test_empty_layer_yields_an_empty_brief(self):
        self.assertEqual(knowledge.subagent_brief(self.ctx()), "")

    def test_it_never_ends_inside_an_entry(self):
        """The budget was applied as a raw character slice, so the brief ended inside
        whichever line it landed on — and the line it lands on is usually an entity, which
        left the anchor with its file sliced off. A half anchor is worse than a missing one:
        it names a path that does not exist, to a subagent that inherits no project rules
        and has nothing to check it against.

        Swept rather than pinned to one budget, because the failure is a property of where
        the cut falls and any single number passes by luck.
        """
        self.seed()
        full = knowledge.subagent_brief(self.ctx(), max_chars=10_000)
        self.assertIn("[", full, "the fixture carries no anchor, so this proves nothing")

        for budget in range(20, len(full) + 1, 3):
            brief = knowledge.subagent_brief(self.ctx(), max_chars=budget)
            with self.subTest(budget=budget):
                self.assertLessEqual(len(brief), budget)
                self.assertFalse(brief.rstrip().endswith("## Entities"),
                                 "a heading with nothing under it claims there are none")
                for line in brief.splitlines():
                    self.assertEqual(line.count("["), line.count("]"),
                                     f"anchor cut in half: {line!r}")


class TestCli(KnowledgeCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "claude-bp-knowledge"), *args],
            capture_output=True,
            text=True,
            cwd=str(self.repo),
            timeout=120,
        )

    def test_init_scaffolds_then_validate_reports_the_gaps(self):
        proc = self.run_cli("init")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((self.repo / knowledge.RULES_DIR / knowledge.PRODUCT).exists())
        # Templates are placeholders, so validation must NOT pass yet.
        self.assertEqual(self.run_cli("validate").returncode, 1)

    def test_init_is_idempotent(self):
        self.run_cli("init")
        self.write(f"{knowledge.RULES_DIR}/{knowledge.PRODUCT}", GOOD_PRODUCT)
        self.run_cli("init")
        self.assertIn("Payroll", (self.repo / knowledge.RULES_DIR / knowledge.PRODUCT).read_text())

    def test_validate_passes_on_a_complete_layer(self):
        self.seed()
        proc = self.run_cli("validate")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("valid", proc.stdout)


class TestSubagentHook(KnowledgeCase):
    def hook(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "subagent-brief")],
            input=json.dumps(
                {
                    "session_id": "s1",
                    "hook_event_name": "SubagentStart",
                    "cwd": str(self.repo),
                    "agent_type": "Explore",
                }
            ),
            capture_output=True,
            text=True,
            cwd=str(self.repo),
            timeout=60,
        )

    def test_injects_the_brief(self):
        self.seed()
        proc = self.hook()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Payroll", body)

    def test_says_only_how_to_delegate_when_there_is_nothing_else_to_say(self):
        """Nothing of the repository, so no fenced block: the agent is told the one line every
        agent gets, and nothing that costs it more."""
        from helpers import gate_module

        proc = self.hook()
        self.assertEqual(proc.returncode, 0)
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(gate_module("subagent-brief").DELEGATION, body)


class TestEveryAgentIsToldHowToDelegate(KnowledgeCase):
    """General-purpose agents (Opus by the founder's env) were 22% of all agent spend and some
    wrote code past the roles; seven nested Explore ran on Opus. The line is the plugin's own
    voice, said before the fence that calls the rest data, and SubagentStart reaches nested
    agents too (seen at depth 2 and 3)."""

    def brief(self, kind: str) -> str:
        proc = self.run_hook("subagent-brief", {"session_id": "s1", "agent_id": "a1",
                                                "hook_event_name": "SubagentStart", "agent_type": kind})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_every_kind_of_agent_starts_with_it_unfenced(self):
        from helpers import gate_module

        line = gate_module("subagent-brief").DELEGATION
        self.seed()
        for kind in ("Explore", "Plan", "general-purpose", "bestpractice:implementer", "fork"):
            with self.subTest(kind):
                said = self.brief(kind)
                self.assertTrue(said.startswith(line + "\n"), said[:300])
                self.assertIn("Payroll", said)

    def test_it_says_what_was_measured(self):
        from helpers import gate_module

        line = gate_module("subagent-brief").DELEGATION
        for words in ("cannot answer by reading", "one agent per stream of work",
                      "bestpractice:implementer", "Explore"):
            self.assertIn(words, line)
        self.assertNotIn("\n", line)

    def test_it_takes_its_share_of_the_briefs_budget_rather_than_adding_to_it(self):
        from helpers import gate_module

        from claude_bestpractice import hookio

        budget = gate_module("subagent-brief").BRIEF_CHAR_BUDGET
        many = "\n".join(f"- Not a thing number {n} that this product deliberately skips" for n in range(80))
        self.seed(product=GOOD_PRODUCT.replace("- Payroll\n", f"- Payroll\n{many}\n"))
        fence = len(hookio.fence("", 10 ** 6))
        said = self.brief("Explore")
        self.assertGreater(len(knowledge.subagent_brief(self.ctx(), max_chars=10 ** 6)), budget,
                           "the layer fits the budget, so this proves nothing")
        self.assertLessEqual(len(said), budget + fence)


class TestTheRulesLayerIsWatchedForARatchet(RepoCase):
    """An instruction layer is appended to after every bug and almost never read back.
    The SIZE reads as acceptable for months while it doubles, because there is no moment
    at which it is obviously too big — so what is reported is the growth, not the size.

    Reported only. Which standing instruction has outlived its reason is a judgement about
    the founder's own words, and this plugin does not hold the pen on those (decision 0007).
    """

    def rules(self, size: int) -> None:
        path = self.repo / knowledge.RULES_DIR / "team.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x" * size)

    def test_a_first_reading_says_nothing(self):
        self.rules(1000)
        self.assertEqual("", knowledge.rules_growth(self.ctx(), now=1000.0))

    def test_growth_is_reported_with_both_numbers(self):
        self.rules(1000)
        knowledge.rules_growth(self.ctx(), now=1000.0)
        self.rules(3000)
        said = knowledge.rules_growth(self.ctx(), now=1000.0 + 2 * 86_400)
        self.assertIn("1000 -> 3000", said)
        self.assertIn("every turn", said)

    def test_a_layer_that_was_trimmed_back_stops_being_reported(self):
        """Otherwise the line becomes a permanent accusation about work already done."""
        self.rules(1000)
        knowledge.rules_growth(self.ctx(), now=1000.0)
        self.rules(3000)
        knowledge.rules_growth(self.ctx(), now=1000.0 + 2 * 86_400)
        self.rules(1100)
        self.assertEqual("", knowledge.rules_growth(self.ctx(), now=1000.0 + 3 * 86_400))

    def test_ordinary_drift_is_not_a_ratchet(self):
        self.rules(1000)
        knowledge.rules_growth(self.ctx(), now=1000.0)
        self.rules(1100)
        self.assertEqual("", knowledge.rules_growth(self.ctx(), now=1000.0 + 86_400))

    def test_a_reading_older_than_the_window_is_not_the_baseline(self):
        """A layer that grew over a year is not news; a layer that grew this week is."""
        self.rules(1000)
        knowledge.rules_growth(self.ctx(), now=1000.0)
        self.rules(3000)
        stale = 1000.0 + (knowledge.GROWTH_WINDOW_DAYS + 1) * 86_400
        self.assertEqual("", knowledge.rules_growth(self.ctx(), now=stale))

    def test_a_repository_with_no_rules_of_its_own_is_silent(self):
        self.assertEqual("", knowledge.rules_growth(self.ctx(), now=1000.0))

if __name__ == "__main__":
    unittest.main()


class TestASubagentIsNotBriefedWithATemplate(RepoCase):
    """A subagent's entire brief was three lines reading `<ANSWER THIS — …>`.

    Worse than nothing: it costs the subagent tokens, tells it nothing, and teaches it
    that this channel carries noise. Found by firing SubagentStart on a repository whose
    knowledge layer had been created and not yet answered — which is every repository for
    its first hour.
    """

    def test_an_unanswered_section_is_not_injected(self):
        from claude_bestpractice import knowledge, onboard

        onboard.write(self.ctx())
        self.assertEqual("", knowledge.subagent_brief(self.ctx()).strip())

    def test_an_answered_section_is_injected_verbatim(self):
        from claude_bestpractice import knowledge, onboard

        onboard.write(self.ctx())
        path = self.repo / knowledge.RULES_DIR / knowledge.PRODUCT
        text = path.read_text(encoding="utf-8")
        text = text.replace(
            "- <ANSWER THIS — something plausible this deliberately will not do>",
            "- Never send email; billing only",
        )
        path.write_text(text, encoding="utf-8")

        brief = knowledge.subagent_brief(self.ctx())
        self.assertIn("Never send email; billing only", brief)
        self.assertNotIn("ANSWER THIS", brief, "a template rode along with the answer")

    def test_the_counter_and_the_brief_agree_on_what_a_placeholder_is(self):
        """Two patterns for one concept is how they drift apart."""
        from claude_bestpractice import knowledge

        self.assertEqual(1, knowledge.placeholders("<ANSWER THIS. Who is it for?>"))
        self.assertTrue(knowledge.unanswered_only("- <a second one>\n- <a third one>\n"))
        self.assertFalse(knowledge.unanswered_only("- a real answer\n- <a second one>\n"))


class TestADecisionIsRetiredNotRewritten(RepoCase):
    """The retirement path existed, was documented, and nothing could reach it.

    A decision is a historical fact: it was made, and that stays true. It is retired by a
    later record naming it in `supersedes:`, never by editing history — and `build_index`
    has honoured that field all along. But nothing in the plugin ever WROTE it. `render`
    did not emit it and `accept` had no flag, so the only way to retire a decision was to
    hand-edit the markdown. In practice records piled up and contradictory policies stayed
    live side by side in every session's context.
    """

    def decide(self, number: int, paths: str, supersedes: str = "") -> None:
        from claude_bestpractice import knowledge

        body = ["---", f"title: policy {number}", f"paths: {paths}"]
        if supersedes:
            body.append(f"supersedes: {supersedes}")
        body += ["---", "", "## Decision", "x", "", "## Rejected", "- y", ""]
        path = self.repo / knowledge.DECISIONS_DIR / f"{number:04d}-policy.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(body), encoding="utf-8")

    def live(self) -> list[str]:
        from claude_bestpractice import knowledge

        return [n for n, _, _ in knowledge.live_decisions(self.ctx())]

    def test_a_retired_decision_leaves_the_context_but_not_the_disk(self):
        from claude_bestpractice import knowledge

        self.decide(1, "release.py")
        self.decide(2, "release.py", supersedes="0001")
        self.assertEqual(["0002"], self.live())
        self.assertNotIn("0001", knowledge.build_index(self.ctx()))
        self.assertTrue((self.repo / knowledge.DECISIONS_DIR / "0001-policy.md").exists())

    def test_one_record_can_retire_several(self):
        """A single policy commonly replaces more than one, and read as a single value
        the second and third stayed live beside the record that had replaced them."""
        self.decide(1, "release.py")
        self.decide(2, "ci/publish.yml")
        self.decide(3, "release.py", supersedes="0001, 0002")
        self.assertEqual(["0003"], self.live())

    def test_a_supersedes_pointing_nowhere_is_reported(self):
        from claude_bestpractice import knowledge

        self.decide(1, "release.py", supersedes="0042")
        problems = " ".join(str(p) for p in knowledge.validate_decisions(self.ctx()))
        self.assertIn("names no decision", problems)

    def test_a_quoted_number_retires_what_it_names(self):
        """YAML habit writes `supersedes: "0001"`, and read with its quotes it retired
        nothing — this repository's own 0004 and 0018 among the records it failed."""
        from claude_bestpractice import knowledge

        self.decide(1, "release.py")
        self.decide(2, "ci/publish.yml")
        self.decide(3, "release.py", supersedes='"0001"')
        self.decide(4, "ci/publish.yml", supersedes="['0002']")
        self.assertEqual(["0003", "0004"], self.live())
        self.assertNotIn("[0001]", knowledge.build_index(self.ctx()))

    def test_a_supersedes_that_names_no_number_is_reported(self):
        """It retires nothing, and said nothing about it: the record read as a retirement
        to anyone who looked, and to the index as none."""
        from claude_bestpractice import knowledge

        self.decide(1, "release.py")
        self.decide(2, "release.py", supersedes="the old release policy")
        problems = " ".join(str(p) for p in knowledge.validate_decisions(self.ctx()))
        self.assertIn("names no decision number", problems)
        self.assertEqual(["0001", "0002"], self.live())

    def test_a_record_naming_itself_is_reported(self):
        from claude_bestpractice import knowledge

        self.decide(1, "release.py", supersedes="0001")
        problems = " ".join(str(p) for p in knowledge.validate_decisions(self.ctx()))
        self.assertIn("names itself", problems)

    def test_the_collision_a_founder_needs_to_see(self):
        from claude_bestpractice import knowledge

        self.decide(1, "release.py")
        self.decide(2, "docs/guide.md")
        clashing = knowledge.covering(self.ctx(), ["release.py"])
        self.assertEqual(["0001"], [n for n, _, _ in clashing])

    def test_a_retired_record_no_longer_collides(self):
        """Otherwise every new policy would be flagged against the ones it replaced."""
        from claude_bestpractice import knowledge

        self.decide(1, "release.py")
        self.decide(2, "release.py", supersedes="0001")
        self.assertEqual(["0002"], [n for n, _, _ in knowledge.covering(self.ctx(), ["release.py"])])


class TestADecisionIsScopedToItsSubject(RepoCase):
    """`paths:` decides which sessions a record loads in, and it was always `src/**`.

    `render` read `subject_paths` as a list of dicts; `extract` stores plain strings. So
    for every real draft the list came back empty and the record fell through to its
    whole-source-tree default. The validator refuses a record with no `paths:` precisely
    because that means "loads in every session" — and `src/**` is the same thing said
    differently, so it passed while being exactly what it was meant to catch.
    """

    def test_the_files_the_draft_was_about_reach_the_record(self):
        from claude_bestpractice import drafts

        draft = drafts.extract(
            ["запомни навсегда: релизы во все три стора идут только через CI"],
            "main", "s1", ["release.py", "ci/publish.yml"],
        )[0]
        rendered = drafts.render(draft.to_dict())
        self.assertIn("paths: release.py, ci/publish.yml", rendered)
        self.assertNotIn("src/**", rendered)

    def test_stamped_paths_are_read_too(self):
        """`provenance.stamp` stores dicts; both shapes exist and both must be read."""
        from claude_bestpractice import drafts

        stamped = {"subject_paths": [{"path": "release.py", "blob": "abc"}, "ci/publish.yml"]}
        self.assertEqual(["release.py", "ci/publish.yml"], drafts.subject_paths(stamped))

    def test_a_draft_about_nothing_still_falls_back(self):
        from claude_bestpractice import drafts

        self.assertIn("paths: src/**", drafts.render({"quote": "x", "subject_paths": []}))
