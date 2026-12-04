"""Card 0153 (#491): `claude-bp rules --probe` tests a rule on a file it may read, and probes at once.

A file the project's or the founder's `permissions.deny` keeps from `Read` is never the probe's
file: a headless session refused the read, and a rule that loads was reported "not loaded"
(fuddy's `prod.md` was tried on `infra/.env.example`). Where every file a rule matches is denied,
the verdict says so. And the probes run a few at once: fifteen in a row held a turn 3 min 39 s.

The runner is stubbed where the module calls it, `_probe_one`: no real `claude -p` starts.
"""

from __future__ import annotations

import json
import threading
import time
import unittest
from unittest import mock

from test_a_scoped_rule_is_in_the_conversation import ScopeCase

from claude_bestpractice import rulescope

PROD = '---\npaths:\n  - "infra/**"\n---\n\n# Prod\n\nNever deploy on Friday.\n'


class ProbeCase(ScopeCase):
    def setUp(self) -> None:
        super().setUp()
        self.write(".claude/rules/prod.md", PROD)
        self.write("infra/.env.example", "KEY=\n")
        self.write("infra/main.tf", "# infra\n")
        self.commit("prod")
        self.tried: list[str] = []

    def runner(self, _ctx, _rule, target: str, _claude: str) -> str:
        self.tried.append(target)
        return "loaded"

    def probe(self) -> list[tuple[str, str, str]]:
        with mock.patch.object(rulescope, "_probe_one", self.runner):
            return rulescope.probe(self.ctx(), only="prod")

    def deny(self, settings, *patterns: str) -> None:
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps({"permissions": {"deny": list(patterns)}}))


class TestAFileItMayRead(ProbeCase):
    def test_without_a_deny_the_first_match_is_read(self) -> None:
        self.assertEqual([(".claude/rules/prod.md", "infra/.env.example", "loaded")], self.probe())

    def test_the_projects_deny_is_passed_over(self) -> None:
        self.deny(self.repo / ".claude/settings.json", "Read(./**/.env.*)")
        self.assertEqual([(".claude/rules/prod.md", "infra/main.tf", "loaded")], self.probe())
        self.assertEqual(["infra/main.tf"], self.tried)

    def test_the_local_and_the_founders_deny_are_passed_over(self) -> None:
        self.deny(self.repo / ".claude/settings.local.json", "Read(/infra/.env.example)")
        self.assertEqual("infra/main.tf", self.probe()[0][1])
        self.deny(self.repo / ".claude/settings.local.json")
        self.deny(self.home / "settings.json", "Read(.env.*)")
        self.assertEqual("infra/main.tf", self.probe()[0][1])

    def test_an_absolute_deny_is_read_from_the_root(self) -> None:
        self.deny(self.home / "settings.json", f"Read(/{self.repo.resolve()}/infra/.env.example)")
        self.assertEqual("infra/main.tf", self.probe()[0][1])

    def test_a_denied_folder_covers_what_is_under_it(self) -> None:
        self.deny(self.repo / ".claude/settings.json", "Read(./infra)")
        verdict = self.probe()
        self.assertEqual([], self.tried)
        self.assertNotIn("not loaded", verdict[0][2])

    def test_every_match_denied_is_said_and_no_session_starts(self) -> None:
        self.deny(self.repo / ".claude/settings.json", "Read(./infra/**)", "Edit(./mobile/**)")
        [(shown, target, verdict)] = self.probe()
        self.assertEqual((".claude/rules/prod.md", ""), (shown, target))
        self.assertIn("permissions.deny", verdict)
        self.assertNotEqual("not loaded", verdict)
        self.assertEqual([], self.tried)

    def test_one_folder_then_stars_is_denied_at_any_depth(self) -> None:
        """The documentation's own case: in a deny rule `src/**` matches `vendor/pkg/src/lib.js`."""
        self.write("infra/certs/ca.pem", "pem\n")
        self.commit("certs")
        self.deny(self.repo / ".claude/settings.json", "Read(./**/.env.*)", "Read(certs/**)")
        self.assertEqual("infra/main.tf", self.probe()[0][1])

    def test_two_folders_then_stars_stay_where_they_are_anchored(self) -> None:
        self.write("infra/certs/ca.pem", "pem\n")
        self.commit("certs")
        self.deny(self.repo / ".claude/settings.json", "Read(./**/.env.*)", "Read(ops/certs/**)")
        self.assertEqual("infra/certs/ca.pem", self.probe()[0][1])

    def test_a_deny_on_another_tool_keeps_the_file(self) -> None:
        self.deny(self.repo / ".claude/settings.json", "Edit(./**/.env.*)", "Bash(cat .env*)")
        self.assertEqual("infra/.env.example", self.probe()[0][1])


class TestProbesAtOnce(ScopeCase):
    RULES = 6

    def setUp(self) -> None:
        super().setUp()
        for n in range(self.RULES):
            self.write(f".claude/rules/area{n}.md", f'---\npaths: ["area{n}/**"]\n---\n\n# Area {n}\n')
            self.write(f"area{n}/a.txt", "a\n")
        self.commit("areas")

    def test_the_probes_overlap_up_to_the_bound_and_keep_their_order(self) -> None:
        lock = threading.Lock()
        full = threading.Event()
        state = {"now": 0, "most": 0}

        def runner(_ctx, rule, _target, _claude) -> str:
            with lock:
                state["now"] += 1
                state["most"] = max(state["most"], state["now"])
                if state["now"] >= rulescope.PROBES_AT_ONCE:
                    full.set()
            full.wait(2)
            time.sleep(0.2)  # held open, so a worker past the bound would be counted
            with lock:
                state["now"] -= 1
            return "loaded " + rule.shown

        with mock.patch.object(rulescope, "_probe_one", runner):
            verdicts = rulescope.probe(self.ctx(), only="area")
        self.assertEqual(4, rulescope.PROBES_AT_ONCE)
        self.assertEqual(rulescope.PROBES_AT_ONCE, state["most"])
        self.assertEqual([f".claude/rules/area{n}.md" for n in range(self.RULES)],
                         [shown for shown, _target, _verdict in verdicts])
        self.assertEqual(["loaded " + shown for shown, _target, _verdict in verdicts],
                         [verdict for _shown, _target, verdict in verdicts])

    def test_no_claude_is_said_once(self) -> None:
        verdicts = rulescope.probe(self.ctx(), only="area", claude=str(self.tmp / "absent"))
        self.assertEqual(1, len(verdicts), verdicts)
        self.assertIn("not on PATH", verdicts[0][2])


if __name__ == "__main__":
    unittest.main()
