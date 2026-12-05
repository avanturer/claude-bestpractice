"""Card 0180: a rule probe leaves no session behind.

Live 05.12: the founder's VS Code "Claude Code: Sessions" list filled with sessions named "Чтение
backend/run.py", "Файл mobile/.gitignore"..., one per `claude-bp rules --probe` run of a rule, that
never went away: 31 on the machine, about 800 KB each. `rulescope._probe_one` starts `claude -p` per
rule and reads the session's transcript, so the session cannot go unpersisted; it is removed once
read, whatever the verdict. The same transcript stood under two project folders (the tree and the
main checkout), byte for byte, so every copy goes. Repair 0082 takes the ones earlier probes left:
only a transcript a subprocess started whose first prompt is the probe's, word for word.

`claude -p` is stubbed where the module calls it: no real session starts.
"""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from test_a_scoped_rule_is_in_the_conversation import ScopeCase

from claude_bestpractice import migrate, rulescope

REPAIR = "0082-take-out-the-sessions-rule-probes-left"
PROBED = "a1b2c3d4-0000-4000-8000-000000000001"
OTHER = "a1b2c3d4-0000-4000-8000-000000000002"


def record(kind: str, **fields) -> str:
    return json.dumps({"type": kind, **fields}) + "\n"


def derived(via: str = "subprocess") -> str:
    return record("derived-from", v=1, sessions=[{"type": "claude_code_session", "id": "parent",
                                                    "via": via, "started": "x"}])


def prompt(text) -> str:
    return record("user", message={"role": "user", "content": text})


def transcript(*lines: str) -> str:
    return record("session-owner", via="x") + "".join(lines) + record(
        "assistant", message={"role": "assistant", "content": "done"})


class SessionsCase(ScopeCase):
    def projects(self) -> Path:
        return self.home / "projects"

    def session(self, folder: str, name: str, body: str, sidecar: bool = True) -> Path:
        path = self.projects() / folder / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        if sidecar:
            (path.parent / name / "subagents").mkdir(parents=True, exist_ok=True)
            (path.parent / name / "subagents" / "agent-1.jsonl").write_text("{}\n")
        return path

    def gone(self, path: Path) -> bool:
        return not path.exists() and not (path.parent / path.stem).exists()


class ProbeCase(SessionsCase):
    """One scoped rule to probe, and a neighbour's session in the same project folder that stays."""

    def setUp(self) -> None:
        super().setUp()
        self.ctx_ = self.ctx()
        self.rule = next(r for r in rulescope.rules(self.ctx_) if r.path.name == "design.md")
        self.key = rulescope.re.sub(r"[^A-Za-z0-9]", "-", str(self.ctx_.worktree_root))
        self.neighbour = self.session(self.key, OTHER, transcript(prompt("hello")))


class TestAProbeRemovesWhatItRead(ProbeCase):
    def probe(self) -> str:
        answer = subprocess.CompletedProcess([], 0, stdout=json.dumps({"session_id": PROBED}), stderr="")
        with mock.patch.object(rulescope.subprocess, "run", return_value=answer):
            return rulescope._probe_one(self.ctx_, self.rule, "mobile/app.json", "claude")

    def written(self, body: str) -> list[Path]:
        return [self.session(self.key, PROBED, body), self.session("-main-checkout", PROBED, body)]

    def test_a_rule_that_loaded(self) -> None:
        copies = self.written(transcript(prompt("Read"), record("attachment", path=str(self.rule.path))))
        self.assertEqual("loaded", self.probe())
        self.assertEqual([], [str(p) for p in copies if not self.gone(p)])
        self.assertTrue(self.neighbour.exists())
        self.assertTrue((self.neighbour.parent / OTHER).exists())

    def test_a_rule_that_did_not_load(self) -> None:
        copies = self.written(transcript(prompt("Read")))
        self.assertEqual("not loaded", self.probe())
        self.assertEqual([], [str(p) for p in copies if not self.gone(p)])
        self.assertTrue(self.neighbour.exists())

    def test_a_transcript_that_cannot_be_read(self) -> None:
        copies = self.written(transcript(prompt("Read")))
        with mock.patch.object(Path, "read_text", side_effect=OSError("refused")):
            verdict = self.probe()
        self.assertNotIn(verdict, ("loaded", "not loaded"))
        self.assertEqual([], [str(p) for p in copies if not self.gone(p)])
        self.assertTrue(self.neighbour.exists())


class TestTheRepairTakesOnlyProbes(SessionsCase):
    def asked(self, file: str) -> str:
        return rulescope.PROBE_PROMPT.format(file=file)

    def repair(self) -> str:
        self.assertIn(REPAIR, migrate._REPAIRS)
        return migrate._REPAIRS[REPAIR][1](self.ctx())

    def test_probes_go_and_nothing_else(self) -> None:
        probes = [self.session("-fuddy", "p1", transcript(derived(), prompt(self.asked("backend/run.py")))),
                  self.session("-fuddy-bp-apply", "p2", transcript(derived(), prompt(self.asked("mobile/.gitignore"))),
                               sidecar=False),
                  self.session("-fuddy-bp-apply", "p3", transcript(
                      derived(), prompt([{"type": "text", "text": self.asked("a.py")}])))]
        kept = [
            # a person's session that asked the same words: no subprocess started it
            self.session("-fuddy", "person", transcript(prompt(self.asked("backend/run.py")))),
            # started by a subprocess, but it only mentions the prompt
            self.session("-fuddy", "mentions", transcript(derived(), prompt(
                f"Why does '{self.asked('backend/run.py')}' show up in my list?"))),
            # the probe's words come later, not first
            self.session("-fuddy", "later", transcript(derived(), prompt("hi"),
                                                       prompt(self.asked("backend/run.py")))),
            # started otherwise than by a subprocess
            self.session("-fuddy", "forked", transcript(derived("fork"), prompt(self.asked("x.py")))),
            # not a transcript a session reads
            self.session("-fuddy", "broken", "not json\n" + prompt(self.asked("x.py"))),
        ]
        detail = self.repair()
        self.assertEqual([], [p.name for p in probes if not self.gone(p)])
        self.assertEqual([], [p.name for p in kept if not p.exists() or not (p.parent / p.stem).exists()])
        self.assertIn("3", detail)

    def test_the_prompt_is_the_probes_own(self) -> None:
        with mock.patch.object(rulescope, "PROBE_PROMPT", "Open {file} and say: ok"):
            new = self.session("-p", "new", transcript(derived(), prompt("Open a.py and say: ok")))
            old = self.session("-p", "old", transcript(derived(), prompt(
                "Read the file a.py with the Read tool, then reply with the single word: done")))
            self.repair()
        self.assertTrue(self.gone(new))
        self.assertTrue(old.exists())

    def test_nothing_to_take(self) -> None:
        self.assertEqual("", self.repair())
        self.session("-fuddy", "person", transcript(prompt("hello")))
        self.assertEqual("", self.repair())


if __name__ == "__main__":
    unittest.main()
