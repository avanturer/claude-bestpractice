"""Auto-draft decision records from what was already said.

Roughly half of repositories that adopt decision records stop under five entries, and
the ones that stop are the ones where writing a record started with a blank page. So
nothing here asks the founder to write anything. A Stop hook scans the turn's user
messages for correction markers — the moments where a human overruled the agent — and
appends a pre-filled draft to an inbox. Accepting is one command.

Correction markers are the signal because a correction is, by definition, information
the agent did not have and could not derive. "Use Postgres" is a preference. "No, not
Postgres, we already tried that and the ops burden killed us" is a decision record with
its Rejected section already written.

Extraction is textual and cheap. No model is called: a summariser here would cost
tokens on every turn to produce something the founder must read anyway, and it would
paraphrase away the exact wording that makes the record worth keeping.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

from . import founder, store
from .gitctx import GitContext

INBOX_FILE = "decision-inbox.jsonl"

# A policy is prose, and 400 characters cut the middle out of one. A founder laying out
# release rules for three app stores wrote 522, and the record kept 400 of them — ending
# mid-word, with the fragment presented under "## Why" as their own words. Tier B costs
# nothing here; the inbox listing already shows only the first 150.
MAX_DRAFT_CHARS = 1_000
MAX_DRAFTS_PER_TURN = 2

# Same wording the prompt gate uses, for the same reason: a fragment presented as the
# whole instruction is a claim the founder cannot check. Issue #41, in a second file.
TRUNCATED = " […truncated; this is not the whole instruction]"

# Ordered by strength. A turn matching a strong marker is far more likely to carry a
# durable decision than one matching a weak one, and only the strongest match is kept.
#
# Each marker carries its vocabulary in both languages, side by side, because the
# alternative was measured: the classifier was English-only, so a founder working in
# Russian had an inbox that was reliably EMPTY rather than reliably wrong — five markers
# out of five silent on the same instructions their English translations classified
# correctly. That is worse than the noise #44 removed, because an empty inbox reads
# exactly like a session that made no decisions.
#
# `\b` is Unicode-aware on `str` patterns, so it works on Cyrillic unchanged. `[её]`
# spellings are both accepted; Russian keyboards produce either.
_VOCABULARY: list[tuple[str, str]] = [
    (
        # Leads the table, because this is the least ambiguous decision record there is:
        # a founder saying "remember this" has already done the hard half of writing one.
        #
        # Every other marker here is CORRECTION-shaped — it fires on the moment a human
        # overruled the agent. That missed a whole class, and the commonest one: a
        # standing instruction, stated calmly, correcting nothing. «запомни навсегда»,
        # «на будущее», «правило для всех чатов», "from now on" all scored None, and so
        # did a 500-character message laying out release policy for three app stores.
        # The subsystem that exists to stop durable instructions being forgotten was
        # deaf to the exact sentence that says "do not forget this".
        #
        # `всегда`/`always` carry a verb list rather than standing alone, and that is a
        # deliberate precision choice with a known cost — #51 is about a verb list
        # missing natural phrasing. Bare `всегда` is far too common in description
        # ("это всегда падает") to file as policy, and the phrase branches above it
        # catch the general case without it.
        "standing",
        # Negation excluded explicitly: "I do not remember whether we shipped that" is a
        # question, not a policy, and the space before the verb is already consumed by the
        # boundary class, so the lookbehind lands exactly on the negation.
        r"(?:^|[\s(«\"])(?:(?<!not )(?<!n't )remember\b(?:\s+(?:this|that|forever))?|please remember\b|"
        r"from now on\b|going forward\b|as a rule\b|make it a rule\b|"
        r"standing (?:rule|instruction)\b|for (?:all|every) (?:chat|session|project|repo)s?\b)"
        r"|\balways\s+(?:use|write|do|keep|put|check|name|prefer|run|add|ship|tag)\b"
        r"|(?:^|[\s(«\"])(?:запомни|на будущее\b|впредь\b|с этого момента\b|"
        r"для всех (?:чатов|сессий|проектов)\b|во всех чатах\b|"
        r"(?:такое |новое |это )?правило(?: для|:)|"
        r"хочу,? что ?бы (?:всегда|везде))"
        r"|\b(?:всегда|по умолчанию)\s+(?:пиши|делай|используй|держи|ставь|проверяй|"
        r"указывай|добавляй|веди|называй|оформляй|ставим|делаем|пишем|держим)\b",
    ),
    (
        "decision",
        r"\b(?:we (?:decided|agreed|settled on)|let'?s go with|going with)\b"
        r"|\b(?:реш(?:или|ил|ила|ено)|договорились|остановились на|останов(?:имся|ились)|"
        r"бер[её]м|ид[её]м с|выбрали|выбираем|оста[её]мся на)\b",
    ),
    (
        # The English branch wanted `never` to be followed by a verb from a fixed list, so
        # "use Decimal here, never float" — the most natural way to say it — scored None.
        # A comma before `never` is the shape that carries the rejection, and it does not
        # fire on "I have never seen this".
        "rejection",
        r"\b(?:don'?t|do not|never|stop) (?:use|using|do|doing|add|adding)\b"
        r"|,\s*never\s+\w+"
        r"|\b(?:никогда не|больше не|не (?:использу(?:й|йте|ем)|надо|нужно|делай|дела(?:ем|йте))|"
        r"перестань|прекрати)\b",
    ),
    # The word boundary lives inside each branch. A trailing \b after a comma never
    # matches — comma to space is not a boundary — which silently kills the branch.
    (
        "correction",
        r"(?:^|[\s(«\"])(?:no,|actually,|not that\b|instead of\b|rather than\b)"
        # «или нет,» is the tail of a question — "ставили мы версию или нет" — and reading
        # it as a correction filed a draft for every time the founder wondered aloud.
        r"|(?:^|[\s(«\"])(?:(?<!или )нет,|не так\b|вместо (?:этого|того)\b|наоборот\b|не то\b)",
    ),
    (
        "constraint",
        r"\b(?:must (?:always|never)|cannot|has to be|required to)\b"
        r"|\b(?:должн(?:о|а|ы|ен) быть|обязательно|нельзя|только через)\b",
    ),
    (
        "rationale",
        r"\bbecause\b.{0,120}\b(?:cost|slow|break|broke|fail|risk|ops|team|legal)\b"
        r"|\b(?:потому что|иначе|из-за)\b.{0,120}"
        r"\b(?:слома|упад[её]т|поед(?:ет|ут)|пад[её]т|дорого|медленно|риск|тормоз)",
    ),
]

_MARKERS: list[tuple[str, re.Pattern[str]]] = [
    (name, re.compile(pattern, re.I)) for name, pattern in _VOCABULARY
]


# Turns that look like corrections but carry no durable decision. Filtering these is
# what keeps the inbox worth opening.
_NOISE = re.compile(
    r"^(?:no,? (?:thanks|thank you|worries|problem)|not (?:now|yet|today)|"
    r"actually,? never ?mind|stop\.?$|wait\.?$"
    r"|нет,? спасибо|не сейчас|неважно|не важно|ладно,? забудь|"
    r"стоп\.?$|погоди\.?$|подожди\.?$)",
    re.I,
)

# Not everything the transcript files under `type: "user"` came from a user. Claude Code
# feeds hook output, compaction preambles and interrupt markers back into the
# conversation as user records, and this plugin's own refusals are full of the words
# `classify` looks for — "not done yet", "must", a list of paths. So a blocked Stop wrote
# the gate's message into the inbox as a founder decision, and the loop fed itself: the
# more the gate blocked, the more "decisions" appeared. Measured on a live repository, 96
# drafts — 57 the gate quoting itself, 39 compaction boilerplate, 0 from a human.
#
# The plain-text lines the harness opens its own records with, read off one founder's 1.2 GB
# transcript (Claude Code 2.1.314): another session's message, a skill's expanded text, a
# compaction summary that held others' content, and a notice about another session going idle.
# The reader leaves them out by the harness's own marks; their text keeps them out of the drafts
# 2.11 made from them, which repair 0045 drops, and out of a record from before those marks.
#
# No element of the harness's is named here: `classify` reads the turn through
# `founder.strip_envelopes`, which takes every one off whatever its name. A list of tags here
# was a second list, and it let `<browser_instruction>` through as a 'rejection' (#441). The
# one tag left is a marker of what FOLLOWS it, the content others wrote, imported by name.
_SYNTHETIC = re.compile(
    r"(?i)^(?:"
    r"stop hook feedback\b|"
    r"\[[^\]]*hook[^\]]*\]|"
    r"this session is being continued from a previous conversation\b|"
    r"\[request interrupted\b|"
    r"caveat: the messages below\b|"
    r"another claude session sent a message\b|"
    r"base directory for this skill\b|"
    r"<" + re.escape(founder.AUTHORED_BY_OTHERS) + r"\b|"
    r"\[cross-session idle notice\]"
    r")"
)

# The plugin must never file its own voice as something the founder said, wherever in the
# turn it appears — a hook message quoted mid-record still has this in it.
_OWN_VOICE = "claude-bestpractice"


def is_synthetic(turn: str) -> bool:
    """Was this `type: "user"` record written by the harness rather than by a person?

    Deliberately textual. The transcript format is internal and a structural flag on
    injected records is not guaranteed to exist or to keep its name, so this degrades to
    string rules rather than raising — and the rules are anchored at the start of the
    record, where the harness puts its own prefixes, so a founder quoting one of these
    phrases mid-sentence is still heard.
    """
    return a_delivery(turn) or _OWN_VOICE in turn.lower()


@dataclass
class Draft:
    marker: str
    quote: str
    branch: str
    session_id: str
    created_at: float
    subject_paths: list[str]

    def to_dict(self) -> dict:
        return {
            "marker": self.marker,
            "quote": self.quote,
            "branch": self.branch,
            "session_id": self.session_id,
            "created_at": self.created_at,
            "subject_paths": self.subject_paths,
        }


# How much of a transcript's end is read for the founder's recent words. A draft comes from the
# turn that just ended; the whole file was read at every Stop, and a long session's runs to
# hundreds of megabytes.
TAIL_BYTES = 8 * 1024 * 1024


def user_turns(transcript_path: str) -> list[str]:
    """What the founder typed into this chat lately, oldest first, best effort.

    Read through `founder.messages`, the one reader of a person's words. Every `user` entry
    used to count, so a task's notification and a skill's expanded text were drafted as the
    founder's decisions, beside this plugin's own refusals the textual rules below still
    catch. Never raises: drafting is a convenience, and breaking a session over it would be
    absurd.
    """
    turns = founder.messages(transcript_path, TAIL_BYTES)
    typed = (founder.strip_envelopes(turn) for turn in turns if not is_synthetic(turn))
    return [turn for turn in typed if turn]


def classify(turn: str) -> str | None:
    """The strongest marker the founder's own part of this turn matches, or None. The harness's
    blocks are taken off first (`founder.strip_envelopes`): a block saying "you must always…"
    beside the founder's «ок» is no standing rule of theirs (#441)."""
    if is_synthetic(turn):
        return None
    turn = founder.strip_envelopes(turn)
    if len(turn) < 25 or _NOISE.match(turn) or is_synthetic(turn):
        return None
    for name, pattern in _MARKERS:
        if pattern.search(turn):
            return name
    return None


def extract(turns: list[str], branch: str, session_id: str, subject_paths: list[str]) -> list[Draft]:
    now = time.time()
    drafts: list[Draft] = []
    seen: set[str] = set()

    for turn in reversed(turns):  # most recent first: a later correction supersedes
        marker = classify(turn)
        if not marker:
            continue
        flat = " ".join(turn.split())
        quote = flat[:MAX_DRAFT_CHARS] + (TRUNCATED if len(flat) > MAX_DRAFT_CHARS else "")
        key = quote[:80].lower()
        if key in seen:
            continue
        seen.add(key)
        drafts.append(Draft(marker, quote, branch, session_id, now, list(subject_paths[:8])))
        if len(drafts) >= MAX_DRAFTS_PER_TURN:
            break
    return drafts


def draft_key(quote: str) -> str:
    """What makes two drafts the same one: the opening of the founder's own sentence.

    Spelled once because three readers used to spell it separately, and a dedup rule that
    lives in three places is a dedup rule that will disagree with itself.
    """
    return " ".join(str(quote).split())[:80].lower()


def record(ctx: GitContext, drafts: list[Draft]) -> int:
    """File each draft, or count it again if it is already waiting.

    The extractor re-reads the same recent turns every time it runs, and `record` appended
    unconditionally — so the inbox reached SIXTY rows carrying four distinct sentences,
    89KB of them, while `claude-bp status` pointed at it as the next action. Nobody reviews
    a list that is fifteen copies deep, and a list nobody can act on drifts without limit.

    Same shape the board already uses for a re-derived finding: the repeat count replaces
    the repeats, and it is the more useful signal anyway — a correction the founder has
    made four times is one they mean.
    """
    path = store.tier_b(ctx, INBOX_FILE)
    waiting = {draft_key(str(item.get("quote", ""))): item for item in pending(ctx)}
    filed = 0
    for draft in drafts:
        body = draft.to_dict()
        prior = waiting.get(draft_key(draft.quote))
        if prior is None:
            store.append_jsonl(path, {**body, "seen": 1})
            filed += 1
            continue
        # Superseding row rather than an edit: this file is append-only, and `pending`
        # keeps the newest row for a key. The first sighting's time is kept, because that
        # is when the founder said it.
        store.append_jsonl(path, {
            **body,
            "created_at": float(prior.get("created_at", draft.created_at)),
            "seen": int(prior.get("seen", 1)) + 1,
            "last_seen_at": draft.created_at,
        })
    if _size(path) > COMPACT_BYTES:
        collapse(ctx)
    return filed


# A command's or a skill's text as the harness expands it into the turn: `# /loop — …`.
_EXPANDED_COMMAND = re.compile(r"^#{1,2}\s*/[\w:.-]+")


def a_delivery(text: str) -> bool:
    """Whether a turn opens as the harness opens what it delivers, not as a person types: another
    session's message, a hook's feedback, a compaction's summary, a notice (`_SYNTHETIC`). Read at
    the start only, so a founder quoting one of these lines mid-message is still heard."""
    return bool(_SYNTHETIC.match(str(text).lstrip()))


def nobodys_words(quote: str) -> bool:
    """Whether a draft's quote is text no person typed: harness envelopes with nothing of a
    person's beside them, a hook's or the harness's own line, or a command's expanded text, or
    a quote whose marker was in a block of the harness's, its founder's part drafting nothing.

    What 2.11 drafted from, reading every user record of the transcript, and what drafts made
    before 2.26 classified in a block like `<browser_instruction>` (#441). The reader takes
    only the founder's own words since; this tells the rows it left behind, read as the stored
    records they are, cut at `MAX_DRAFT_CHARS`.
    """
    text = " ".join(str(quote).split())
    typed = founder.strip_envelopes(text, stored=True)
    return (not typed or is_synthetic(text) or bool(_EXPANDED_COMMAND.match(typed))
            or (typed != text and classify(typed) is None))


def drop_what_nobody_typed(ctx: GitContext) -> int:
    """Rewrite the inbox without the waiting drafts made from nobody's words, under the lock its
    rewrites take. How many drafts went; every resolved row, and every draft of a person's, stays."""
    def keep(rows: list) -> list:
        return [row for row in rows if not isinstance(row, dict) or row.get("resolved")
                or not nobodys_words(str(row.get("quote", "")))]

    before = len(pending(ctx))
    store.compact_jsonl(store.tier_b(ctx, INBOX_FILE), keep)
    return before - len(pending(ctx))


# Past this size the inbox is rewritten as `pending` reads it. Each sighting of a waiting
# draft appends a superseding row, so one founder's inbox reached 10.9 MB, sixty per cent of
# everything this plugin kept for the clone: 7,361 rows holding 591 distinct drafts, one of
# them 1,684 times over.
COMPACT_BYTES = 256 * 1024


def collapse(ctx: GitContext) -> tuple[int, int]:
    """Rewrite the inbox as one row per waiting draft and one per resolved one. Returns how many
    rows went and how many drafts wait."""
    path = store.tier_b(ctx, INBOX_FILE)
    rows = [row for row in store.read_jsonl(path) if isinstance(row, dict)]
    keep = pending(ctx)
    resolved = list({draft_key(str(row.get("quote", ""))): row
                     for row in rows if row.get("resolved")}.values())
    dropped = len(rows) - len(keep) - len(resolved)
    if dropped > 0:
        store.rewrite_jsonl(path, resolved + keep)
    return max(dropped, 0), len(keep)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


# A draft nobody accepted or discarded in this long goes. The founder's product repository held
# 320 waiting drafts in November 2026, none touched: a queue that only grows is one nobody reads,
# and its length is the one number `status` showed about it. Its words are still in the
# transcript it was drafted from.
DRAFT_TTL_DAYS = 30


def pending(ctx: GitContext) -> list[dict]:
    """Drafts not yet accepted or discarded, newest first, one row per draft; none older than
    `DRAFT_TTL_DAYS`, which the next collapse drops from disk.

    Collapsed on read as well as on write, because the rows already on disk were written
    by a version that did neither.
    """
    resolved: set[str] = set()
    newest: dict[str, dict] = {}
    cutoff = time.time() - DRAFT_TTL_DAYS * 86_400
    for entry in store.read_jsonl(store.tier_b(ctx, INBOX_FILE)):
        if not isinstance(entry, dict):
            continue
        key = draft_key(str(entry.get("quote", "")))
        if entry.get("resolved"):
            resolved.add(key)
            continue
        newest[key] = entry
    out = [item for key, item in newest.items() if key not in resolved
           and not 0 < float(item.get("created_at") or 0) < cutoff]
    out.sort(key=lambda i: float(i.get("created_at", 0)), reverse=True)
    return out


def resolve(ctx: GitContext, quote: str) -> None:
    """Mark a draft handled. Append-only: nothing is ever rewritten in place."""
    store.append_jsonl(
        store.tier_b(ctx, INBOX_FILE),
        {"quote": quote, "resolved": True, "created_at": time.time()},
    )


def subject_paths(draft: dict) -> list[str]:
    """The files a draft is about, whichever shape they were stored in.

    Two shapes exist and only one was ever read. `extract` stores plain strings, taken
    from what the session touched; `provenance.stamp` stores dicts carrying a blob hash.
    `render` read dicts only, so for every real draft the list came back EMPTY and the
    record fell through to its `paths: src/**` default.

    That default is not a cosmetic loss. `paths:` is what stops a decision loading in
    sessions it has nothing to do with, and the validator refuses a record without one
    precisely because "no scope" means "every session". Claiming the whole source tree is
    the same thing said differently — so every accepted decision was global, and the
    scoping this layer's whole defence against bloat rests on had never once worked.
    """
    out: list[str] = []
    for entry in draft.get("subject_paths") or []:
        value = entry.get("path") if isinstance(entry, dict) else entry
        if isinstance(value, str) and value.strip():
            out.append(value.strip())
    return out


def render(draft: dict) -> str:
    """A record that is already most of the way written.

    The quote goes in verbatim under Why, because the founder's own words are the part
    that cannot be reconstructed later, and paraphrasing them is how a decision record
    turns into a summary nobody trusts.
    """
    paths = subject_paths(draft)
    scope = ", ".join(paths[:4]) if paths else "src/**"
    return "\n".join(
        [
            "---",
            f"title: <name the decision in five words>",
            f"paths: {scope}",
            f"date: {time.strftime('%Y-%m-%d', time.gmtime(draft.get('created_at', time.time())))}",
            # Emitted empty rather than omitted. A decision is a historical fact and is
            # retired by a later record naming it here, never by rewriting the old one —
            # that is the design, and the index has honoured this field all along. What
            # was missing was any way to fill it: nothing in the plugin wrote it, so the
            # retirement path existed and was unreachable, and records piled up with
            # contradictions live alongside each other in every session's context.
            f"supersedes: {draft.get('supersedes', '')}",
            "---",
            "",
            "## Decision",
            "<what was chosen>",
            "",
            "## Why",
            f"> {draft.get('quote', '')}",
            "",
            "## Rejected",
            "- <alternative>: <why it lost — the specific reason, not 'worse'>",
            "",
        ]
    )


def next_number(ctx: GitContext) -> int:
    """The next decision number, from the clone's counter (`numbering`, decision 0143).

    Decisions are committed per branch, so two worktrees each accepting a draft both wrote
    `0001-…md`: after the merge two records answered to one number, and one `supersedes:
    0001` would retire both. `claude-bp-knowledge decision` allocates from the same counter.

    Raises `GitError` when git cannot list the trees: this tree's records alone are the
    collision above (decision 0105).
    """
    from . import knowledge, numbering

    return numbering.next_number(ctx, "decisions", *knowledge.DECISIONS_DIRS)
