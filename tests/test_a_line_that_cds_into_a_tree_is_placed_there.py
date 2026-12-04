"""Card 0135, release review: a line that starts with `cd <tree>` is placed in that tree.

A chat standing outside every repository ran `cd /repo && python3 /tmp/gen.py`, and gen.py wrote
src/gen.py with a stub in it. `pre-tool` placed the call where the shell stood, outside every
repository, so no record of the chat was made in /repo before the write; the Stop then adopted it
there with a snapshot that already held src/gen.py, and the chat's own stub went on no card and
through no suite. `hookio.placed` now follows the `cd` a line starts with, so the call is placed,
and the chat adopted, in that tree before the command runs.

Left uncovered: a command that writes into a repository it never cd's into (a script given an
absolute path) has its first write there, before any hook in that tree, read as what the tree
held.
"""

from __future__ import annotations

import subprocess

from claude_bestpractice import hookio

from test_a_tree_entered_to_read_files_no_card import EnteredCase


class TestALineThatCdsIntoATreeIsPlacedThere(EnteredCase):
    CLEAN = True

    def test_what_a_line_that_cds_in_writes_is_the_chats(self):
        gen = self.tmp / "gen.py"
        gen.write_text("open('src/gen.py', 'w').write("
                       "'def f():\\n    raise NotImplementedError\\n')\n", encoding="utf-8")
        command = f"cd {self.repo} && python3 {gen}"
        gated = self.gate("pre-tool", self.event(self.elsewhere, hook_event_name="PreToolUse",
                                                 tool_name="Bash",
                                                 tool_input={"command": command}))
        self.assertNotEqual("deny", self.hook_decision(gated), self.hook_reason(gated))
        subprocess.run(command, shell=True, cwd=str(self.elsewhere), check=True,
                       capture_output=True)

        proc = self.stops_in(self.repo)

        self.assertIn("src/gen.py", self.carded(self.repo), proc.stderr)
        self.assertEqual(1, self.suite_runs(), proc.stderr)

    def test_the_cd_a_line_starts_with_places_it(self):
        for command in (f"cd {self.repo} && ls", f"cd {self.repo}; ls", f"cd -P {self.repo}"):
            event = hookio.HookEvent({"cwd": str(self.elsewhere), "tool_name": "Bash",
                                      "tool_input": {"command": command}})
            self.assertEqual(str(self.repo), hookio.placed(event).place, command)

    def test_a_cd_it_cannot_name_or_a_subshell_moves_nothing(self):
        for command in ("cd $SOMEWHERE && ls", f"(cd {self.repo} && ls)", f"ls && cd {self.repo}"):
            event = hookio.HookEvent({"cwd": str(self.elsewhere), "tool_name": "Bash",
                                      "tool_input": {"command": command}})
            self.assertNotEqual(str(self.repo), hookio.placed(event).place, command)
