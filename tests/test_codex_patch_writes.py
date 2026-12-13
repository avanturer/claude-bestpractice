"""Card 0274: Codex's `apply_patch` is judged as the writes it makes, a deletion and a move included.

Each file a patch deletes is Claude Code's `rm -- <path>`, each it moves `mv -- <from> <to>`, and the
refusal is the one Claude Code's shell line gets. A patch the parser does not read is judged as one
shell line writing its whole text: never let past the credential scan for being malformed.
"""

from __future__ import annotations

from test_codex_gates_answer_as_codex_reads import TOKEN, CodexCase

from claude_bestpractice import patch

GUARDED = ".claude/claude-bestpractice/config.json"


def writes(text: str) -> list[tuple[str, dict]]:
    made = patch.as_writes({"tool_name": "apply_patch", "cwd": "/w", "tool_input": {"command": text}})
    return [(each["tool_name"], each["tool_input"]) for each in made]


class TestWhatAPatchWrites(CodexCase):
    def test_a_deletion_is_rm_and_a_move_is_mv_then_the_write_of_where_it_went(self):
        said = writes("*** Begin Patch\n*** Update File: a.py\n*** Move to: b c.py\n@@\n-x = 1\n"
                      "+x = 2\n*** End of File\n*** Delete File: old.py\n*** End Patch")
        self.assertEqual([("Bash", {"command": "mv -- a.py 'b c.py'"}),
                          ("Write", {"file_path": "/w/b c.py", "content": "x = 2\n"}),
                          ("Bash", {"command": "rm -- old.py"})], said)

    def test_another_tool_is_no_patch(self):
        self.assertIsNone(patch.as_writes({"tool_name": "Bash", "tool_input": {"command": "ls"}}))


class TestADeletionAndAMoveAreJudged(CodexCase):
    def claude_says(self, command: str) -> str:
        proc = self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": "Bash", "tool_input": {"command": command}})
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout)
        return self.hook_reason(proc).splitlines()[0]

    def test_deleting_the_founders_switches_is_refused_as_claude_codes_rm_is(self):
        self.write(GUARDED, "{}\n")
        proc = self.patch(f"*** Delete File: {GUARDED}")
        self.assert_refused(proc, self.claude_says(f"rm -- {GUARDED}"))

    def test_moving_a_file_onto_the_founders_switches_is_refused_as_claude_codes_mv_is(self):
        self.write("notes.txt", "a\n")
        proc = self.patch("*** Update File: notes.txt", f"*** Move to: {GUARDED}", "@@", " a")
        self.assert_refused(proc, self.claude_says(f"mv -- notes.txt {GUARDED}"))

    def test_deleting_an_ordinary_file_goes_through(self):
        self.write("old.py", "x = 1\n")
        self.assert_let_through(self.patch("*** Delete File: old.py"))

    def test_a_secret_in_a_patch_the_parser_cannot_read_is_still_refused(self):
        proc = self.patch("*** Add File: src/settings.py", f'API_TOKEN = "{TOKEN}"')
        self.assert_refused(proc, "credential")
