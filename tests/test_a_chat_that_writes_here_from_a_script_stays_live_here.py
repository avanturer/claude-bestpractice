"""What the final review of card 0231 found a chat in code mode lost: a chat whose shell is in
another repository writes a file here from a REPL script, by its path.

pre-tool hears the script's Write while it runs and keeps the chat's record here. Claude Code writes
the script's calls into the transcript only when the script ends, each as an assistant `tool_use`
line with an id `repl_…` and the call's own input, and with them the `poll_events` attachment that
delivers the result: every one of them stamped after that heartbeat, with the chat's shell's
directory, the other repository (measured in chat 808dde12 on 06.12, 2.1.337). A delivery is no act,
and a call is placed by what it writes, not by the directory on its line: the chat stays live here.

And the registry: Claude Code never removes the entry of a CLI that died (61 entries, 2 alive on
07.12; chat 313cfb0c listed in two projects). The entry of a live CLI holding the chat speaks for it,
and where none is alive, the newest one.
"""

from __future__ import annotations

import json
import os
import time
import uuid

from test_a_chat_that_writes_here_from_elsewhere_stays_live_here import ChatLines

from claude_bestpractice import claude_process


class ScriptLines(ChatLines):
    def a_script(self, where, at) -> None:
        """The REPL call itself and the Poll that waits on it: JavaScript, and a wait."""
        self.line(where, at, "assistant", message={"role": "assistant", "content": [
            {"type": "tool_use", "id": f"toolu_{uuid.uuid4().hex[:8]}", "name": "REPL",
             "input": {"code": f"await write('{self.repo / 'work.py'}', 'x = 1')"}}]})
        self.line(where, at + 0.05, "assistant", message={"role": "assistant", "content": [
            {"type": "tool_use", "id": f"toolu_{uuid.uuid4().hex[:8]}", "name": "Poll",
             "input": {}}]})

    def delivered(self, where, at) -> None:
        """The events the chat's Poll delivered: the script's result."""
        self.line(where, at, "attachment", attachment={
            "type": "poll_events", "deliveredVia": "poll_tool", "pollCall": "toolu_poll",
            "envelopes": [], "kinds": [], "remainingWakeCount": 0})

    def its_call(self, where, at, name, given) -> None:
        """One call the script made, as Claude Code writes it once the script has ended."""
        call = f"repl_{uuid.uuid4()}"
        self.line(where, at, "assistant", isVirtual=True, message={"role": "assistant", "content": [
            {"type": "tool_use", "id": call, "name": name, "input": given}]})
        self.line(where, at, "user", isVirtual=True, message={"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call, "content": "done"}]})


class TestAScriptThatWritesHereKeepsItLiveHere(ScriptLines):

    def setUp(self) -> None:
        super().setUp()
        self.lists(self.own)
        self.a_script(self.own, time.time() - 60)
        # pre-tool, hearing the script's Write of a file here, registers the chat here.
        self.rec = self.registered_in(self.repo)
        self.after = self.rec.heartbeat_at + 1

    def test_its_calls_written_after_the_delivery(self):
        """The order of 06.12: the delivery, then the script's calls, stamped at its end."""
        self.delivered(self.own, self.after + 0.002)
        self.its_call(self.own, self.after, "Write",
                      {"file_path": str(self.repo / "work.py"), "content": "x = 1\n"})
        self.assertIn(self.rec.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_its_calls_written_before_the_delivery(self):
        self.its_call(self.own, self.after, "Edit", {
            "file_path": str(self.repo / "README.md"), "old_string": "seed", "new_string": "x"})
        self.delivered(self.own, self.after + 0.002)
        self.assertIn(self.rec.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_cd_here_in_its_shell_line(self):
        self.its_call(self.own, self.after, "Bash", {"command": f"cd {self.repo} && make test"})
        self.delivered(self.own, self.after + 0.002)
        self.assertIn(self.rec.session_id, self.live())

    def test_a_shell_line_that_writes_here_by_path(self):
        """A redirect, `tee`, a copy, a move: pre-tool's reading of where a shell line writes."""
        for command in (f"echo x > {self.repo / 'out.txt'}", f"date | tee {self.repo / 'out.txt'}",
                        f"cp notes.txt {self.repo / 'notes.txt'}", f"mv a.txt {self.repo}/b.txt"):
            with self.subTest(command=command):
                self.its_call(self.own, self.after, "Bash", {"command": command})
                self.delivered(self.own, self.after + 0.002)
                self.assertIn(self.rec.session_id, self.live())

    def test_git_pointed_here_with_dash_c(self):
        self.its_call(self.own, self.after, "Bash", {"command": f"git -C {self.repo} commit -qm x"})
        self.delivered(self.own, self.after + 0.002)
        self.assertIn(self.rec.session_id, self.live())

    def test_a_compaction_summary_is_no_act(self):
        """Claude Code's summary after a compaction, auto or `/compact`, is a user line it marks
        `isCompactSummary` (measured in chats 808dde12 and 8c1fb747 on 2.1.337): not the chat's
        prompt, whatever the shell's directory on it."""
        self.its_call(self.own, self.after, "Write",
                      {"file_path": str(self.repo / "work.py"), "content": "x = 1\n"})
        self.line(self.own, self.after + 1, "system", subtype="compact_boundary",
                  compactMetadata={"trigger": "auto"})
        self.line(self.own, self.after + 1.1, "user", isCompactSummary=True,
                  isVisibleInTranscriptOnly=True, message={
                      "role": "user", "content": "This session is being continued from a previous one."})
        self.assertIn(self.rec.session_id, self.live())

    def test_its_next_script_is_no_act_before_its_calls(self):
        """The next REPL call and its Poll name no place: what the script does is its act."""
        self.its_call(self.own, self.after, "Write",
                      {"file_path": str(self.repo / "work.py"), "content": "x = 1\n"})
        self.a_script(self.own, self.after + 5)
        self.assertIn(self.rec.session_id, self.live())

    def test_a_call_of_its_script_at_home_takes_it_out(self):
        self.its_call(self.own, self.after, "Write",
                      {"file_path": str(self.repo / "work.py"), "content": "x = 1\n"})
        self.its_call(self.own, self.after + 0.001, "Bash", {"command": "make test"})
        self.delivered(self.own, self.after + 0.002)
        self.assertNotIn(self.rec.session_id, self.live())

    def test_a_write_at_home_takes_it_out(self):
        self.its_call(self.own, self.after, "Write",
                      {"file_path": str(self.own / "work.py"), "content": "x = 1\n"})
        self.assertNotIn(self.rec.session_id, self.live())


class TestARegistryEntryOfADeadCliSaysNothing(ScriptLines):
    """The chat works at home after its record here; only its project could keep it here."""

    def left_for_home(self):
        self.a_call(self.own, time.time() - 60)
        rec = self.registered_in(self.repo)
        self.a_call(self.own, rec.heartbeat_at + 1)
        return rec

    def left_behind(self, project, updated: float) -> None:
        """The entry of a CLI that held the chat and is gone: its pid is another process now."""
        pid = os.getppid()
        registry = claude_process.registry_dir()
        registry.mkdir(parents=True, exist_ok=True)
        (registry / f"{pid}.json").write_text(json.dumps({
            "pid": pid, "sessionId": self.chat, "cwd": str(project), "procStart": "1",
            "pidDomain": claude_process.pid_domain(), "updatedAt": int(updated * 1000),
            "kind": "interactive", "entrypoint": "cli", "version": "2.1.337",
        }), encoding="utf-8")

    def test_a_dead_entry_here_while_the_live_one_is_at_home(self):
        self.lists(self.own)
        self.left_behind(self.repo, time.time() + 60)
        rec = self.left_for_home()
        self.assertNotIn(rec.session_id, self.live())
        self.assertEqual([rec.session_id], self.reaped_by_a_start_here())

    def test_with_none_alive_the_newest_entry_speaks(self):
        self.left_behind(self.repo, time.time() - 600)
        older = claude_process.registry_dir() / f"{os.getppid()}.json"
        older.rename(older.with_name("1.json"))
        self.left_behind(self.own, time.time() - 60)
        rec = self.left_for_home()
        self.assertNotIn(rec.session_id, self.live())

    def test_with_none_alive_the_newest_entry_here_keeps_it(self):
        self.left_behind(self.own, time.time() - 600)
        older = claude_process.registry_dir() / f"{os.getppid()}.json"
        older.rename(older.with_name("1.json"))
        self.left_behind(self.repo, time.time() - 60)
        rec = self.left_for_home()
        self.assertIn(rec.session_id, self.live())
