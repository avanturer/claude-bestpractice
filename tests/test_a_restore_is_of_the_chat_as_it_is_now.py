"""Card 0141: what a compaction hands back is the chat as it is when the window restarts.

Read off one chat (Claude Code 2.1.336, 04.12.2026). It began outside the repository and entered
it 45 minutes later, so the record of the founder's words in that repository began with a later
aside, cut by the founder's own typing ("elegram в РФ…"), restored as the opening request. Its
compaction was precomputed: PreCompact fired when the summary began, the boundary came eight
minutes later, and the checkpoint from the start of that wait was restored as current. A chat
that only read the main checkout was told to move into a worktree after it, and a Stop that ran
the tests changed in a chat holding no card said "the card's tests" failed.
"""

from __future__ import annotations

import json

from helpers import a_transcript, sid
from test_gates import GateCase

from vibecode_bestway import config, evidence, hookio, suites, verbatim

FIRST = "смотри, нам глобально нужно понять, что мы в итоге хотим показывать"
ASIDE = "elegram в РФ без VPN почти недоступен. НАМ ЭТО НЕ ВАЖНО"
LATER = "так же добавь в контекст западные проекты, уже окупаемые"


def said(text: str, at: str) -> dict:
    return {"type": "user", "timestamp": at, "message": {"role": "user", "content": text}}


class RestoreCase(GateCase):
    def setUp(self) -> None:
        super().setUp()
        self.transcript = self.tmp / "chat.jsonl"
        self.transcript.write_text("", encoding="utf-8")

    def tell(self, text: str, at: str) -> None:
        """The founder's message, as the harness files it and then hands it to the hook."""
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(said(text, at)) + "\n")
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": text, "transcript_path": str(self.transcript)})

    def precompact(self) -> None:
        self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                 "trigger": "auto", "transcript_path": str(self.transcript)})

    def restored(self) -> str:
        proc = self.gate("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                           "source": "compact",
                                           "transcript_path": str(self.transcript)})
        said_back = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("RESTORED AFTER COMPACTION", said_back)
        return said_back.split("RESTORED AFTER COMPACTION", 1)[1]


class TestTheOpeningRequestIsTheChatsFirst(RestoreCase):
    def entered_late(self) -> None:
        """The first message was sent before the chat stood in this repository, so no hook here
        heard it; the transcript holds it."""
        self.start()
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(said(FIRST, "2026-12-04T14:13:50.000Z")) + "\n")
        self.tell(ASIDE, "2026-12-04T15:02:24.000Z")

    def test_the_restore_names_the_first_message_and_not_the_aside(self):
        self.entered_late()
        self.precompact()
        opening = self.restored().split("## Opening request", 1)[1].split("## Recent turns", 1)[0]
        self.assertIn(FIRST, opening)
        self.assertNotIn("elegram", opening)

    def test_an_agent_is_told_the_same_opening_request(self):
        self.entered_late()
        self.assertEqual([FIRST, ASIDE], verbatim.said(self.ctx(), "s1"))

    def test_a_command_typed_first_is_not_the_request(self):
        """The chat above opened with `/model`, which asks nothing."""
        self.start()
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(said("<command-name>/model</command-name>\n"
                                         "<command-message>model</command-message>\n"
                                         "<command-args></command-args>",
                                         "2026-12-04T14:10:09.000Z")) + "\n")
        self.entered_late()
        self.assertEqual([FIRST, ASIDE], verbatim.said(self.ctx(), "s1"))

    def test_a_first_message_past_the_cap_is_kept_once(self):
        """The hook's copy is cut and marked; the transcript's must be held the same way."""
        long = "длинное первое сообщение " * 1_000
        self.start()
        self.tell(long, "2026-12-04T14:13:50.000Z")
        self.tell(LATER, "2026-12-04T14:20:00.000Z")
        kept = verbatim.said(self.ctx(), "s1")
        self.assertEqual(2, len(kept), [text[:40] for text in kept])
        self.assertTrue(kept[0].endswith(verbatim.CUT))

    def test_a_first_message_ending_in_a_newline_is_kept_once(self):
        self.start()
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(said(FIRST + "\n", "2026-12-04T14:13:50.000Z")) + "\n")
        for text in (FIRST + "\n", LATER):
            verbatim.keep(self.ctx(), "s1", text, at=0.0, transcript_path=str(self.transcript))
        self.assertEqual([FIRST, LATER], verbatim.said(self.ctx(), "s1"))

    def test_with_nothing_kept_the_restore_reads_the_transcripts_head(self):
        """No record of the chat's words here, and a transcript past the 8 MB its tail is read
        from, ending in `/compact`: that command was restored as the opening request."""
        self.start()
        filler = {"type": "assistant", "timestamp": "2026-12-04T14:20:00.000Z",
                  "message": {"role": "assistant", "content": "x" * 100_000}}
        compact = said("<command-name>/compact</command-name>\n"
                       "<command-message>compact</command-message>\n"
                       "<command-args></command-args>", "2026-12-04T15:47:00.000Z")
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(said(FIRST, "2026-12-04T14:13:50.000Z")) + "\n")
            handle.write((json.dumps(filler) + "\n") * 90)
            handle.write(json.dumps(compact) + "\n")
        self.precompact()
        opening = self.restored().split("## Opening request", 1)[1].split("## Recent turns", 1)[0]
        self.assertIn(FIRST, opening)
        self.assertNotIn("/compact", opening)

    def test_a_chat_heard_from_its_first_message_is_kept_once(self):
        self.start()
        self.tell(FIRST, "2026-12-04T14:13:50.000Z")
        self.tell(LATER, "2026-12-04T14:20:00.000Z")
        self.assertEqual([FIRST, LATER], verbatim.said(self.ctx(), "s1"))


class TestTheRestoreIsWrittenWhenTheWindowRestarts(RestoreCase):
    def test_only_a_real_restore_prompts_a_revision_check_outside_the_checkpoint(self):
        self.start()
        self.tell(FIRST, "2026-12-04T15:40:00.000Z")
        self.precompact()
        for source in ("startup", "compact"):
            with self.subTest(source=source):
                proc = self.gate("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                                   "source": source, "transcript_path": str(self.transcript)})
                said = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
                guidance, _, data = said.partition(hookio.PROVENANCE)
                self.assertEqual(source == "compact", "HEAD" in guidance)
                self.assertNotIn(FIRST, guidance)
                if source == "compact":
                    self.assertIn(FIRST, data)

    def test_what_came_after_the_precompact_is_restored(self):
        """A precomputed compaction: PreCompact fires when the summary begins and the window
        restarts minutes later, with the founder's message and a change in between."""
        self.start()
        self.tell(FIRST, "2026-12-04T15:40:00.000Z")
        self.precompact()
        self.tell(LATER, "2026-12-04T15:56:41.000Z")
        self.write("written_after.py", "x = 1\n")
        restored = self.restored()
        self.assertIn(LATER, restored)
        self.assertIn("written_after.py", restored)


class TestATreeIsAdvisedToAChatWithWorkToPutThere(RestoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.configure(require_worktree=True)

    def test_a_chat_that_only_read_the_main_checkout_is_not_sent_to_a_tree(self):
        self.start()
        self.tell(FIRST, "2026-12-04T14:13:50.000Z")
        self.precompact()
        self.assertNotIn("worktree: work happens", self.restored_board())

    def test_a_new_chat_in_the_main_checkout_is_still_told(self):
        said_back = json.loads(self.start().stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("worktree: work happens", said_back)

    def restored_board(self) -> str:
        proc = self.gate("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                           "source": "compact",
                                           "transcript_path": str(self.transcript)})
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]


class TestAFailedRunNamesWhatRan(GateCase):
    def test_no_card_is_claimed_for_the_tests_changed(self):
        self.configure(test_command=["python3", "-m", "pytest"])
        self.write("app.py", "VERSION = 1\n")
        self.commit("app")
        self.write("app.py", "VERSION = 2\n")
        self.write("tests/test_changed.py", "def test_not_yet():\n    assert 1 == 2\n")
        ctx = self.ctx()
        changed = ["app.py", "tests/test_changed.py"]
        cfg = config.load(ctx)
        verdict = evidence.verify(ctx, changed, list(cfg.test_command),
                                  suites.for_changes(ctx, cfg, changed),
                                  only=["tests/test_changed.py"])
        self.assertFalse(verdict.ok, verdict.reason)
        self.assertNotIn("card", verdict.reason.split("\n", 1)[0])
        self.assertIn("tests/test_changed.py", verdict.reason.split("\n", 1)[0])
