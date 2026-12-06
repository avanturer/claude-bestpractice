"""Card 0224: a background session that never got a prompt is known by its structure, not by the
sentence Claude Code shows for it.

fuddy, 05.12.2026 11:38 мск, Claude Code 2.1.337: two background sessions (28641d91, db85cbfb) were
made and never sent a prompt. Their `<config dir>/jobs/<id>/state.json` held `state: "working"`,
`firstTerminalAt: null`, `output: null`, `linkScanOffset: 0`, no `linkScanPath`, no `tokens`,
`intent: ""`, beside the folder no `timeline.jsonl`, and no transcript under
`<config dir>/projects/` (none there to this day, though `claude rm` keeps conversations). 2.31.0
(card 0217) takes such a session only while `needs` reads exactly "send a prompt to start", the
words 2.1.337 shows: a Claude Code that words it otherwise, or drops the field, leaves them in the
VS Code Sessions pane again, which is #532.

The structure asked for: state "working", firstTerminalAt and output null, and no turn anywhere,
neither in the state (no tokens spent, no transcript read) nor on disk (no transcript of its
sessionId). Two hours' grace (decision of card 0217, accepted by the founder 06.12) stays.

Synthetic fixtures only: a config directory of the test's own named by CLAUDE_CONFIG_DIR, jobs
written as 2.1.337 wrote fuddy's, nothing read from the real ~/.claude and no `claude` run.
"""

from __future__ import annotations

import json
import re
import time
import unittest
import uuid
from pathlib import Path

from helpers import turn
from test_finished_background_sessions_leave_the_list import HOUR, JobsCase, stamp

ABSENT = object()


class NeverPromptedCase(JobsCase):

    def never_prompted(self, short: str, ago: float = 3 * HOUR, session: str = "",
                       **changes) -> dict:
        """A background session as 2.1.337 left fuddy's 28641d91, field for field: its state.json
        and an empty tmp/, made `ago` seconds back and not moved since."""
        session = session or f"{short}-a450-479b-ab4e-{uuid.uuid4().hex[:12]}"
        state = {
            "state": "working", "detail": "(idle — send a prompt to start)", "tempo": "blocked",
            "needs": "send a prompt to start", "output": None, "children": None,
            "linkScanOffset": 0, "template": "bg",
            "respawnFlags": ["--effort", "high", "--model", "sonnet"],
            "providerEnv": {"CLAUDE_CODE_SUBAGENT_MODEL": "opus",
                            "CLAUDE_CODE_SUBAGENT_EFFORT": "high",
                            "CLAUDE_BG_SESSION_CREDENTIAL": "env-login"},
            "intent": "", "sessionId": session, "resumeSessionId": session, "daemonShort": short,
            "cwd": str(self.repo), "createdAt": stamp(ago), "updatedAt": stamp(ago - 1),
            "firstTerminalAt": None, "backend": "daemon",
        }
        for key, value in changes.items():
            if value is ABSENT:
                state.pop(key, None)
            else:
                state[key] = value
        where = self.config / "jobs" / short
        (where / "tmp").mkdir(parents=True, exist_ok=True)
        (where / "state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
        return state

    def its_transcript(self, session: str, prompt: str = "Ответь одним словом: ок.") -> Path:
        """The conversation Claude Code keeps for a session of this repository that got a prompt,
        where it keeps it: `<config dir>/projects/<the session's cwd, each character no letter or
        digit a ->/<sessionId>.jsonl`."""
        cwd = str(self.repo)
        path = self.config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd) / f"{session}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [turn(prompt, time.time() - 3 * HOUR, sessionId=session, cwd=cwd),
                 {"type": "assistant", "sessionId": session, "timestamp": stamp(3 * HOUR),
                  "message": {"role": "assistant", "content": [{"type": "text", "text": "ок"}]}}]
        path.write_text("".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines),
                        encoding="utf-8")
        return path


class TestItIsFoundWhateverItsSentence(NeverPromptedCase):

    def test_a_never_prompted_session_worded_otherwise_is_found(self):
        """The same session from a Claude Code that words its wait otherwise; the 2.1.337 one beside
        it is found as today, and one made half an hour ago stays for the grace."""
        self.never_prompted("ae11e001")
        self.never_prompted("ae11e002", needs="type a message to begin",
                            detail="(idle — type a message to begin)")
        self.never_prompted("ae11e003", ago=0.5 * HOUR, needs="type a message to begin",
                            detail="(idle — type a message to begin)")

        self.assertEqual({"ae11e001", "ae11e002"}, self.found())

    def test_a_never_prompted_session_with_no_needs_field_is_found(self):
        self.never_prompted("ae11e001")
        self.never_prompted("ae11e004", needs=ABSENT, detail=ABSENT, tempo=ABSENT)

        self.assertEqual({"ae11e001", "ae11e004"}, self.found())


class TestASessionThatHadATurnStays(NeverPromptedCase):
    """The sentence alone no longer decides: a session with a turn is no never-prompted one."""

    def test_one_that_spent_tokens_and_has_a_transcript_stays_though_its_needs_says_otherwise(self):
        self.job("d0e00001")
        session = f"70e00001-a450-479b-ab4e-{uuid.uuid4().hex[:12]}"
        transcript = self.its_transcript(session)
        self.never_prompted("70e00001", session=session, tokens=5400,
                            intent="Ответь одним словом: ок.", linkScanOffset=1832,
                            linkScanPath=str(transcript))

        self.assertEqual({"d0e00001"}, self.found())

    def test_one_whose_transcript_holds_a_prompt_stays_whatever_its_state_says(self):
        """Its state as a never-prompted one's, field for field, and a conversation on disk."""
        self.job("d0e00001")
        session = f"70e00002-a450-479b-ab4e-{uuid.uuid4().hex[:12]}"
        self.never_prompted("70e00002", session=session)
        self.its_transcript(session)

        self.assertEqual({"d0e00001"}, self.found())


if __name__ == "__main__":
    unittest.main()
