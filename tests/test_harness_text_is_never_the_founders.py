"""Harness text is never the founder's words, whatever the harness names its block (#441).

Claude in Chrome and VS Code put a `<browser_instruction>` block in front of what the founder
types. No list knew the name, so the block became the session's task, the title of the card the
message opened, the words kept for its agents, and a 'rejection' draft of a decision. Two name
lists decided what is harness text (`founder.ENVELOPES`, `drafts._SYNTHETIC`), they disagreed
both ways, and neither could know a tag it had never seen. Now the name's SHAPE decides
(`founder.harness_element`), in one function every reader goes through
(`founder.strip_envelopes`), and repair 0068 takes the blocks off what older versions stored.
"""

from __future__ import annotations

import ast
import re
import time
from pathlib import Path

from helpers import BIN, sid

from claude_bestpractice import drafts, founder, plan, sessions, store, verbatim

from test_gates import GateCase

LIB = Path(founder.__file__).resolve().parent

INSTRUCTION = "перепиши импортер каталога, он падает на пустом csv"

BROWSER = (
    "<browser_instruction>\nThe user has the Claude in Chrome extension connected. You must "
    "always call tabs_context first, and never use a tab the user did not open for you. Do "
    "not use the browser unless the task needs it.\n</browser_instruction>"
)

# Leading tags counted in 1,025 real transcripts, then those met anywhere in a message, then
# the block #441 is about, then a name no harness has used yet.
SEEN = (
    "task-notification", "system-reminder", "command-name", "local-command-caveat",
    "local-command-stdout", "ide_opened_file", "artifact-content-authored-by-others",
    "cross-session-message", "fork-boilerplate", "agent-message", "command-message",
    "command-args", "tools-used-before-summary", "browser_instruction", "future_thing-x",
)


class TestTheBlockIsTakenOffWhateverItsName(GateCase):
    def test_an_unnamed_harness_block_before_the_founders_words_is_stripped(self):
        self.assertEqual(INSTRUCTION, founder.strip_envelopes(f"{BROWSER}\n{INSTRUCTION}"))

        self.start()
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": f"{BROWSER}\n{INSTRUCTION}"})
        record = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(INSTRUCTION, record.task_statement)
        self.assertEqual([INSTRUCTION], [card.title for card in plan.load_all(self.ctx())])

    def test_a_block_alone_opens_no_card_and_states_no_task(self):
        self.start()
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": BROWSER})
        self.assertEqual("", sessions.get(self.ctx(), sid(self.repo, "s1")).task_statement)
        self.assertEqual([], plan.load_all(self.ctx()))

    def test_every_tag_seen_in_transcripts_is_stripped(self):
        for name in SEEN:
            self.assertTrue(founder.harness_element(name), name)
            said = f'<{name} id="1">what the harness wrote\nover two lines</{name}>\n{INSTRUCTION}'
            self.assertEqual(INSTRUCTION, founder.strip_envelopes(said), name)
            self.assertEqual(INSTRUCTION, founder.strip_envelopes(f"{INSTRUCTION}\n<{name}/>"), name)

    def test_pasted_content_is_kept(self):
        """What the founder pasted is theirs to show, and the harness only marks where it is."""
        self.assertFalse(founder.harness_element("pasted_content"))
        pasted = f'{INSTRUCTION}\n<pasted_content id="2">Traceback: x</pasted_content id="2">'
        self.assertEqual(pasted, founder.strip_envelopes(pasted))

    def test_a_closing_tag_with_attributes_closes(self):
        said = f'<cross-session-message from="fuddy-8b">done</cross-session-message from="fuddy-8b"> {INSTRUCTION}'
        self.assertEqual(INSTRUCTION, founder.strip_envelopes(said))
        # The paste's closing tag carries its opener's id, and a `+merge` inside it is quoted.
        from claude_bestpractice import config

        self.assertEqual({}, config.approvals_in('<pasted_content id="2">\n+merge\n</pasted_content id="2">'))

    def test_a_record_cut_inside_a_block_is_nobodys(self):
        """`prompt-capture` kept 600 characters and the inbox 1,000, so a stored record holds the
        opening of a block and never its end: there is nothing of the founder's in it."""
        self.assertEqual("", founder.strip_envelopes(BROWSER[:100] + " […truncated; this is not"))

    def test_an_unknown_opener_nothing_closes_is_the_founders(self):
        """Only a known block can be a cut record: live text is stripped before it is cut, so
        an unclosed tag of any other name opening a message is something the founder typed."""
        typed = "<my-widget> renders blank on Safari, fix it"
        self.assertEqual(typed, founder.strip_envelopes(typed))
        self.assertEqual("<future_thing-x>cut here", founder.strip_envelopes("<future_thing-x>cut here"))

    def test_xml_the_founder_typed_is_left_alone(self):
        for typed in ("<config><name>x</name></config> fix README.md",
                      "напиши статью про <your-topic> и вставь ссылку",
                      "смотри что отдаёт апи, почему пусто?\n<response><items></items></response>"):
            self.assertEqual(typed, founder.strip_envelopes(typed))


class TestNoDraftIsMadeOfTheHarnesssWords(GateCase):
    def test_a_harness_block_with_words_of_command_is_not_drafted(self):
        blocks = (
            BROWSER,
            "<ide_opened_file>The user opened rules.md. You must always keep it short."
            "</ide_opened_file>",
            "<task-notification><result>From now on the suite runs first</result></task-notification>",
            "<local-command-caveat>Caveat: never use these outputs unless asked.</local-command-caveat>",
            "<command-name>/rules</command-name><command-args>must always run the suite</command-args>",
        )
        for block in blocks:
            self.assertIsNone(drafts.classify(block), block)
            self.assertIsNone(drafts.classify(f"{block}\nок"), block)

    def test_the_founders_words_beside_a_block_are_still_drafted(self):
        self.assertEqual("rejection", drafts.classify(f"{BROWSER}\nникогда не используй sqlite в проде"))


class TestRepairTakesTheBlocksOffWhatWasStored(GateCase):
    REPAIR = "0068-take-harness-blocks-off-the-founders-words"

    def run_repair(self) -> str:
        from claude_bestpractice import migrate

        return migrate._REPAIRS[self.REPAIR][1](self.ctx())

    def stored(self):
        ctx = self.ctx()
        self.start("s1")
        self.start("s2")
        cut = BROWSER[:200] + " […truncated; this is not the whole instruction]"
        sessions.amend(ctx, sid(self.repo, "s1"), task_statement=cut)
        sessions.amend(ctx, sid(self.repo, "s2"),
                       task_statement=f"<browser_instruction>x</browser_instruction>\n{INSTRUCTION}")
        title = BROWSER.splitlines()[0]
        cards = {
            "unclaimed": plan.add(ctx, title, source=plan.FROM_THE_FOUNDER, opened_by="gone"),
            "worded": plan.add(ctx, f"<browser_instruction>x</browser_instruction> {INSTRUCTION}",
                               source=plan.FROM_THE_FOUNDER, opened_by="gone-too"),
            "held": plan.add(ctx, title, source=plan.FROM_THE_FOUNDER, opened_by="gone-three"),
            "sessions": plan.add(ctx, "<config> parser rewrite"),
        }
        plan.hold(ctx, cards["held"].id, "someone", "feat/x")
        verbatim.keep(ctx, "chat", BROWSER, at=time.time())
        verbatim.keep(ctx, "chat", f"{BROWSER}\n{INSTRUCTION}", at=time.time())
        inbox = store.tier_b(ctx, drafts.INBOX_FILE)
        for quote in (" ".join(BROWSER.split()), " ".join(f"{BROWSER} ок".split()),
                      "никогда не используй sqlite в проде, только postgres"):
            store.append_jsonl(inbox, {"marker": "rejection", "quote": quote, "branch": "main",
                                       "session_id": "s1", "created_at": time.time(),
                                       "subject_paths": [], "seen": 1})
        return cards

    def test_the_repair_strips_statements_cards_words_and_drafts(self):
        cards = self.stored()
        self.assertTrue(self.run_repair())
        ctx = self.ctx()
        self.assertEqual("", sessions.get(ctx, sid(self.repo, "s1")).task_statement)
        self.assertEqual(INSTRUCTION, sessions.get(ctx, sid(self.repo, "s2")).task_statement)
        self.assertIsNotNone(plan.withdrawn(ctx, cards["unclaimed"].id))
        self.assertEqual(INSTRUCTION, plan.find(ctx, cards["worded"].id).title)
        self.assertEqual("work on feat/x", plan.find(ctx, cards["held"].id).title)
        self.assertEqual("<config> parser rewrite", plan.find(ctx, cards["sessions"].id).title)
        self.assertEqual([INSTRUCTION], verbatim.said(ctx, "chat"))
        self.assertEqual(["никогда не используй sqlite в проде, только postgres"],
                         [row["quote"] for row in drafts.pending(ctx)])

    def test_the_repair_runs_once_to_the_same_end(self):
        self.stored()
        self.run_repair()
        ctx = self.ctx()
        board = sorted((card.id, card.state, card.title) for card in plan.load_all(ctx))
        self.assertEqual("", self.run_repair())
        self.assertEqual(board, sorted((card.id, card.state, card.title) for card in plan.load_all(ctx)))

    def test_the_upgrade_runs_it(self):
        from claude_bestpractice import migrate

        self.assertIn(self.REPAIR, migrate._REPAIRS)


# Text that names an element in a message and is no markup a reader matches.
_NOT_MARKUP = {("safetynet.py", "rule-id")}
_A_TAG = re.compile(r"(?<!\?P)</?([A-Za-z][\w:.-]*)")


def _literals(path: Path):
    """Every string and bytes literal of a module that is not a docstring, with its line."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                  if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                       ast.AsyncFunctionDef))
                  and node.body and isinstance(node.body[0], ast.Expr)
                  and isinstance(node.body[0].value, ast.Constant)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)) \
                and id(node) not in docstrings:
            value = node.value
            yield node.lineno, value.decode("latin-1") if isinstance(value, bytes) else value


def _modules():
    yield from sorted(LIB.glob("*.py"))
    yield from sorted(path for path in BIN.iterdir() if path.is_file() and not path.suffix)


class TestOneReaderKnowsTheHarnesssTags(GateCase):
    def test_no_module_but_founder_spells_a_harness_tag(self):
        """A second list of the harness's tags is how #441 happened: `drafts._SYNTHETIC` and
        `founder.ENVELOPES` each knew names the other did not. A reader that needs a tag for
        what it means imports its name from `founder`; one that strips calls
        `founder.strip_envelopes`."""
        spelled = []
        for path in _modules():
            if path.name == "founder.py":
                continue
            for line, text in _literals(path):
                spelled += [f"{path.name}:{line} <{name}" for name in _A_TAG.findall(text)
                            if founder.harness_element(name)
                            and (path.name, name) not in _NOT_MARKUP]
                if text.lower() in {name.lower() for name in founder.ENVELOPES}:
                    spelled.append(f"{path.name}:{line} {text!r}")
        self.assertEqual([], spelled)
