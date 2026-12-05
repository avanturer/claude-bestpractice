"""Card 0150: a message that is only a paste is the founder's words.

Read off one chat (you_kassa_mcp, 05.12.2026 00:08 MSK, session 4028d48c). Its first prompt was
11k characters, all of it one `<pasted_content>` block: the founder's own paste, which
`founder.strip_envelopes` never touches. `statements.is_harness_block` took it for the harness's,
because nothing stood outside its markup, so the record of the founder's words began with a later
side question, and all five agents of the chat were briefed that question as "the opening request".

What still holds (#118): markup alone that is the harness's (`!` shell mode's two elements, a
task notification, a notice) is never the record of what the founder asked.
"""

from __future__ import annotations

import json

from helpers import sid
from test_gates import GateCase

from claude_bestpractice import founder, plan, sessions, statements, verbatim

ASK = ("Сделай MCP-сервер для ЮKassa: платежи, возвраты и чеки по 54-ФЗ, ключи из окружения, "
       "тесты на каждый метод. Ниже спецификация API, которую надо покрыть целиком.")
PASTE = f'<pasted_content id="1">\n{ASK}\n</pasted_content id="1">'
ASIDE = "а какой у них лимит запросов в секунду на тестовом магазине?"
TERMINAL = ('<pasted_content id="2">\n(.venv) hedge@AVANTURER-PC:~/dev/shop$ ./deploy.sh\n'
            "deploying...\nhedge@AVANTURER-PC:~/dev/shop$ \n</pasted_content id=\"2\">")


def said(text: str, at: str) -> dict:
    return {"type": "user", "timestamp": at, "message": {"role": "user", "content": text}}


class TestAPasteAloneIsTheirs(GateCase):
    def test_it_is_not_a_harness_block(self):
        self.assertFalse(statements.is_harness_block(PASTE))
        self.assertTrue(verbatim.the_founders(PASTE))
        self.assertTrue(statements.is_statement_of_work(PASTE, []))

    def test_an_unclosed_paste_alone_is_theirs_too(self):
        unclosed = f'<pasted_content id="1">\n{ASK}'
        self.assertFalse(statements.is_harness_block(unclosed))

    def test_it_is_recorded_and_becomes_the_task(self):
        self.start()
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": PASTE})
        self.assertEqual([PASTE], verbatim.said(self.ctx(), "s1"))
        self.assertIn(ASK, sessions.get(self.ctx(), sid(self.repo, "s1")).task_statement)

    def test_a_later_aside_does_not_open_the_record(self):
        self.start()
        for text in (PASTE, ASIDE):
            self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                         "prompt": text})
        self.assertEqual([PASTE, ASIDE], verbatim.said(self.ctx(), "s1"))

    def test_a_paste_of_terminal_output_alone_is_kept_but_states_no_task(self):
        """#106 holds for a paste as for typed output: a shell session is shown, not asked for."""
        self.assertTrue(statements.is_pasted_output(TERMINAL))
        self.assertFalse(statements.is_statement_of_work(TERMINAL, []))
        self.start()
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": TERMINAL})
        self.assertEqual("", sessions.get(self.ctx(), sid(self.repo, "s1")).task_statement)
        self.assertEqual([TERMINAL], verbatim.said(self.ctx(), "s1"))

    def test_an_instruction_after_a_pasted_log_is_still_one(self):
        typed = f"{TERMINAL}\nпочини деплой, он падает на миграциях"
        self.assertFalse(statements.is_pasted_output(typed))
        self.assertTrue(statements.is_statement_of_work(typed, []))


class TestTheChatsFirstMessageIsReadOffItsTranscript(GateCase):
    """The chat began outside the repository, so no hook here heard its paste: the record opens
    with it all the same, read off the transcript (`verbatim._opening`, card 0141)."""

    def test_a_paste_that_opened_the_chat_opens_the_record(self):
        transcript = self.tmp / "chat.jsonl"
        transcript.write_text(json.dumps(said(PASTE, "2026-12-04T21:08:00.000Z")) + "\n"
                              + json.dumps(said(ASIDE, "2026-12-04T21:40:00.000Z")) + "\n",
                              encoding="utf-8")
        self.start()
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": ASIDE, "transcript_path": str(transcript)})
        self.assertEqual([PASTE, ASIDE], verbatim.said(self.ctx(), "s1"))

    def test_a_record_an_older_version_began_with_the_aside_is_mended_at_the_next_message(self):
        """The repair: the chat in 4028d48c holds the aside first. Its next message reads the
        transcript's head again and puts the paste back in front (`verbatim.keep`)."""
        transcript = self.tmp / "chat.jsonl"
        transcript.write_text(json.dumps(said(PASTE, "2026-12-04T21:08:00.000Z")) + "\n",
                              encoding="utf-8")
        self.start()
        verbatim.keep(self.ctx(), "s1", ASIDE, at=1.0)
        later = "и добавь тесты на возвраты частями"
        verbatim.keep(self.ctx(), "s1", later, at=2.0, transcript_path=str(transcript))
        self.assertEqual([PASTE, ASIDE, later], verbatim.said(self.ctx(), "s1"))


class TestACardFiledFromItIsTitledByThePaste(GateCase):
    """The Stop files a card for what a session wrote from the founder's last statement of work
    (`evidence-gate._a_card_taken`), titled by its first line: of a paste alone, the marker."""

    def test_the_title_is_the_pastes_first_line_and_not_its_marker(self):
        self.write("src/app.py", "x = 1\n")
        self.commit("a project to work on")
        self.start()
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": PASTE})
        self.write("src/app.py", "x = 2\n")
        self.stop()
        held = plan.held_by(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(1, len(held), [card.title for card in held])
        self.assertNotIn(founder.PASTED, held[0].title)
        self.assertTrue(held[0].title.startswith("Сделай MCP-сервер для ЮKassa"), held[0].title)


class TestTheFirstWriteNamesItsWorkByThePaste(GateCase):
    """Review of round 2: the first write goes through `pre-tool`, which files the card from the
    statement (`plan.claim_for`) before any Stop runs, and names the branch and the tree the trunk
    and main-checkout refusals offer after its first words (`gitpolicy.violations`)."""

    def told_the_paste(self):
        self.write("src/app.py", "x = 1\n")
        self.commit("a project to work on")
        self.start()
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": PASTE})
        return sessions.get(self.ctx(), sid(self.repo, "s1")).task_statement

    def test_the_card_the_first_write_files_is_titled_by_the_paste(self):
        self.told_the_paste()
        from claude_bestpractice import config

        config.set_key(self.ctx(), "require_worktree", False)
        config.set_key(self.ctx(), "protect_trunk", False)
        proc = self.gate("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "src/app.py"), "content": "x = 2\n"}})
        held = plan.held_by(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(1, len(held), proc.stdout + proc.stderr)
        self.assertTrue(held[0].title.startswith("Сделай MCP-сервер для ЮKassa"), held[0].title)
        self.assertNotIn(founder.PASTED, held[0].title + held[0].done_when)
        self.assertIn("is on card", proc.stdout)
        self.assertNotIn(founder.PASTED, proc.stdout)

    def test_the_refusals_name_the_branch_and_the_tree_by_the_paste(self):
        from claude_bestpractice import gitpolicy

        said = "\n".join(gitpolicy.violations(self.ctx(), self.told_the_paste(), sid(self.repo, "s1")))
        self.assertIn("feat/сделай-mcp-сервер-для", said)
        self.assertNotIn("pasted", said)
        self.assertEqual("Сделай MCP-сервер", founder.words_of(PASTE)[:17])

    def test_typed_words_beside_a_paste_name_it(self):
        typed = f"{TERMINAL}\nпочини деплой, он падает на миграциях"
        self.assertEqual("почини деплой, он падает на миграциях", founder.words_of(typed))
        self.assertEqual(ASK, founder.words_of(f'<pasted_content id="1">\n{ASK}'))
        self.assertEqual(ASK, founder.words_of(ASK))


class TestHarnessMarkupAloneIsStillNotTheirs(GateCase):
    """#118 and the shapes it grew into: none of these is the founder's, paste or no paste."""

    def test_harness_markup_is_not(self):
        for text in (
            "<bash-input>ls</bash-input>\n<bash-stdout>a.py\nb.py</bash-stdout><bash-stderr></bash-stderr>",
            "<task-notification><task-id>b1</task-id><status>completed</status></task-notification>",
            f"<task-notification><result>{PASTE}</result></task-notification>",
            "<config><name>x</name></config>",
            '<pasted_content id="3">  \n </pasted_content id="3">',
            '[Cross-session idle notice] "fuddy-8b" is idle now. This is an automated notice '
            "from that session's harness — not a message from a person.",
        ):
            self.assertTrue(statements.is_harness_block(text), text)
            self.assertFalse(verbatim.the_founders(text), text)

    def test_the_paste_marker_is_still_read_off_the_founders_typing(self):
        self.assertEqual("", founder.founders_word(PASTE).strip())
