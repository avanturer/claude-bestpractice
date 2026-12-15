"""Claude Code 2.1.346 delivered the review separately from its task notification (#561)."""

import tempfile
import unittest
from pathlib import Path

from helpers import a_transcript, turn
from test_the_agents_a_chat_counts_at_work import notified

from vibecode_bestway import subagents


def handback(agent: str, report: str, at: float) -> dict:
    body = f"[Subagent hand-back]\n{report}"
    return turn(f'<agent-message from="{agent}">{body}</agent-message>', at,
                isMeta=True, promptSource="system", turnOrigin="peer",
                origin={"kind": "peer", "from": agent, "senderTaskId": agent,
                        "handback": True, "handbackReportText": report, "body": body,
                        "handbackToolUseId": f"toolu_handback_{agent}"})


class TestAReviewersHandback(unittest.TestCase):
    def test_only_the_reviewers_own_report_counts_at_the_time_it_was_sent(self):
        clean = "Checked.\nVERDICT: 0 blocking on 730e69ac, 1 worth fixing"
        other = "VERDICT: 2 blocking on 730e69ac"
        placeholder = "The agent sent its report separately."
        with tempfile.TemporaryDirectory() as directory:
            path = a_transcript(
                Path(directory) / "chat.jsonl",
                notified("toolu_spawn", 100, "a1", result=placeholder),
                handback("a1", clean, 101),
                handback("a2", other, 102),
                turn(f'<agent-message from="a1">\n{other}\n</agent-message>', 103),
            )
            replies = subagents.came_back(str(path), "independent-reviewer", frozenset({"a1"}))

        self.assertEqual([("a1", clean, 101)], [row for row in replies if row[1] != placeholder])
