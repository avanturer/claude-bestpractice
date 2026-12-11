"""A busy session start, a compaction's restore included, stays inside the always-on budget the
founder set from measurement (11.12).

Main sessions of December 2026 on three repositories (chars / 3.55) put SessionStart's
additionalContext at p95 195-885 tokens on a startup, 227-956 on a resume and 803-1,580 after a
compaction, the restore block (~520) its largest part. The ceiling is 1,700 tokens: what the
plugin's own caps (`board.SESSION_START_BYTES`, `MAX_RESTORED` in `session-start`) allow
on a start that has everything to say at once. Written in English, whose characters are one
byte each, because the board's cap is in bytes and English fits the most characters under it:
this fixture measured ~1,340 tokens, Russian ~1,320.
"""

from __future__ import annotations

import json
import time
import unittest

from helpers import RepoCase, session_record_for, sid

from claude_bestpractice import attempts, board, plan, sessions, verbatim

# The rate the 11.12 measurement counted by, and the ceiling it set.
CHARS_PER_TOKEN = 3.55
START_TOKEN_CAP = 1_700


class TestABusyStartFitsItsBudget(RepoCase):
    def crowd(self) -> None:
        """Other live sessions on cards, a held card, paused and next lists, dead ends, open items,
        the founder's long words and twenty changed files: everything a start can carry."""
        ctx = self.ctx()
        me = sid(self.repo, "s1")
        held = plan.add(ctx, "Login screen by emailed code " * 3, paths=["src/login.py"],
                        done_when="the emailed code logs in, no password is asked, " * 6)
        plan.claim(ctx, held.id, me, ctx.branch)
        for n in range(4):
            tree = self.add_worktree(f"peer{n}")
            from claude_bestpractice.gitctx import resolve

            theirs = resolve(tree)
            rec = session_record_for(theirs, f"peer-{n}")
            sessions.register(ctx, rec)
            card = plan.add(ctx, f"peer task {n}: " + "description " * 8, paths=[f"src/p{n}.py"],
                            done_when="x")
            plan.claim(ctx, card.id, rec.session_id, theirs.branch)
        for n in range(8):
            card = plan.add(ctx, f"paused {n}: " + "description " * 8, paths=[f"src/z{n}.py"],
                            done_when="x")
            plan.claim(ctx, card.id, me, ctx.branch)
            plan.pause(ctx, card.id, "waits on the founder " * 4, me)
        for n in range(12):
            plan.add(ctx, f"next {n}: " + "description " * 8, paths=[f"src/t{n}.py"],
                     done_when="x")
            attempts.record(ctx, f"approach {n}", "did not work because " * 6, ["src/login.py"])
            board.add_open_item(ctx, f"item-{n}", f"open question {n} about the module " * 5,
                                ctx.branch, "s0", [])
        for n in range(6):
            verbatim.keep(ctx, "s1", "Build the login screen by emailed code, no password, and check on the emulator that the code arrives and the login goes through. " * 4,
                          at=time.time() + n)
        for n in range(20):
            self.write(f"src/f{n:02d}.py", f"x = {n}\n")

    def start(self, source: str) -> str:
        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                               "source": source})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_a_compaction_with_everything_to_say_stays_under_the_cap(self):
        self.start("startup")
        self.crowd()
        proc = self.run_hook("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                            "trigger": "auto"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        body = self.start("compact")
        # The fixture proves nothing unless the start carried what makes it busy.
        self.assertIn("RESTORED AFTER COMPACTION", body)
        self.assertIn("OTHER LIVE SESSIONS", body)
        self.assertIn("this session holds", body)
        tokens = len(body) / CHARS_PER_TOKEN
        self.assertLessEqual(tokens, START_TOKEN_CAP, f"~{tokens:.0f} tokens:\n{body}")


if __name__ == "__main__":
    unittest.main()
