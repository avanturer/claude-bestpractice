"""A long defect report is matched against its refusals in well under a second (card 0178).

`defects._paths` read a report with one pattern that backtracked from every start of a long run
holding no `.` and no `/`: a 20 kB word took 1.7 s, 40 kB 7.0 s, and `claude-bp-report defect`
read stdin whole, so a pasted log could hold the reporter for minutes. The run is now read in one
pass, only the words the report keeps are matched, and stdin is read to a bound.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from helpers import BIN, LIB, RepoCase

from claude_bestpractice import defects, hookio, sessions

REFUSAL = "claude-bestpractice: nothing on the board covers src/app.py"
# 200 kB each, in the shapes the old pattern backtracked on: a word, a word ending in a dot, a
# run of dashes, a quoted word.
LONG = {
    "word": "a" * 200_000,
    "word then dot": "a" * 199_999 + ".",
    "dashes": "-" * 199_999 + "a",
    "quoted": '"' + "a" * 199_999,
}
# Matched in a child, so a regression fails on a deadline instead of holding the run for minutes.
TIMED = """
import json, sys, time
from claude_bestpractice import defects
shapes, said = json.loads(sys.stdin.read())
spent = {}
for name, text in shapes.items():
    started = time.monotonic()
    getattr(defects, sys.argv[1])(*([text, said] if sys.argv[1] == "refusal_meant" else [text]))
    spent[name] = time.monotonic() - started
print(json.dumps(spent))
"""


def timed(function: str) -> dict:
    proc = subprocess.run([sys.executable, "-c", TIMED, function],
                          input=json.dumps([LONG, [REFUSAL]]), capture_output=True, text=True,
                          timeout=20, env={**os.environ, "PYTHONPATH": str(LIB)})
    return json.loads(proc.stdout or "{}") or {"failed": proc.stderr}


class TestALongReportIsMatchedInTime(RepoCase):
    def test_a_200_kb_run_is_read_for_paths_in_well_under_a_second(self):
        for shape, seconds in timed("_paths").items():
            self.assertLess(seconds, 1.0, shape)

    def test_a_200_kb_report_is_matched_in_well_under_a_second(self):
        for shape, seconds in timed("refusal_meant").items():
            self.assertLess(seconds, 1.0, shape)

    def test_paths_are_read_as_before(self):
        self.assertEqual({"src/app.py", ".claude", ".env.example", "-./a"},
                         defects._paths("see `src/app.py`, .claude/, .env.example, -./a."))
        self.assertEqual(set(), defects._paths("a. a-b ./- 1.2 no/"))

    def test_a_refusal_named_past_what_the_report_keeps_is_not_carried(self):
        filler = "word " * (defects.MAX_MATCHED_CHARS // 5)
        self.assertEqual(REFUSAL, defects.refusal_meant(f"it refused src/app.py {filler}", [REFUSAL]))
        self.assertEqual("", defects.refusal_meant(f"{filler} it refused src/app.py", [REFUSAL]))

    def test_a_200_kb_report_on_stdin_is_filed(self):
        self.configure(report_defects="local")
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                        "source": "startup", "cwd": str(self.repo)})
        sessions.touch(self.ctx(), hookio.compose_session_id("s1", str(self.repo)),
                       refusal={"at": time.time(), "calls": 0, "said": REFUSAL}, refusals=[REFUSAL])
        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-report"), "defect"],
            input="it refused src/app.py wrongly " + LONG["word"], cwd=str(self.repo),
            capture_output=True, text=True, timeout=20,
            env={**os.environ, "CLAUDE_CODE_SESSION_ID": "s1"})
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        report = defects.load(self.ctx())[0]
        self.assertEqual(REFUSAL, report.get("refused"))
        self.assertLessEqual(len(report["error"]), defects.MAX_OBSERVATION_CHARS)

    def test_stdin_is_read_to_a_bound_and_not_to_its_end(self):
        self.configure(report_defects="local")
        proc = subprocess.Popen(
            [sys.executable, str(BIN / "claude-bp-report"), "defect"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=str(self.repo),
            env={**os.environ, "CLAUDE_CODE_SESSION_ID": "s1"})
        try:
            # More than the bound, and the pipe left open: a reader that waits for its end waits on.
            proc.stdin.write(b"the board view lists cards twice " * 3000)
            proc.stdin.flush()
            self.assertEqual(0, proc.wait(timeout=20), proc.stdout.read())
        finally:
            proc.kill()
            proc.stdin.close()
            proc.stdout.close()
            proc.wait()
