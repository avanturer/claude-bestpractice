"""Bootstrap the knowledge layer from the code that is already there.

The failure mode this exists to prevent: a plugin that requires the founder to fill in
templates before it does anything useful. Roughly half of repositories that adopt
decision records stop under five entries, and the ones that stop are the ones that
started with a blank page. The same applies to every knowledge file.

So onboarding produces a layer that is already mostly right, derived from the
repository, with every anchor verified before it is written. What it cannot derive —
the product, its users, its non-goals — is left as an explicit question rather than
invented, because a fabricated product description is worse than an absent one: the
agent will believe it.

Entities are chosen by structural centrality, not by name matching. The most-referenced
types in a codebase are the ones an agent must not get wrong, and they are exactly what
PageRank over the symbol graph surfaces.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import hostos, knowledge, repomap, testcount
from .gitctx import GitContext

MAX_ENTITIES = 10
MIN_ENTITY_REFERENCES = 2

# A type-shaped name: PascalCase, or snake_case ending in a domain-ish noun. Function
# names are excluded deliberately — an entity is a thing the product has, not an action.
_TYPE_NAME = re.compile(r"^[A-Z][A-Za-z0-9]*$")

_STACK_MARKERS: list[tuple[str, str]] = [
    ("package.json", "node"),
    ("pyproject.toml", "python"),
    ("requirements.txt", "python"),
    ("Cargo.toml", "rust"),
    ("go.mod", "go"),
    ("Gemfile", "ruby"),
    ("composer.json", "php"),
    ("pom.xml", "java"),
    ("build.gradle", "java"),
]

_FRAMEWORKS = [
    ("next", "Next.js"), ("react", "React"), ("vue", "Vue"), ("svelte", "Svelte"),
    ("django", "Django"), ("flask", "Flask"), ("fastapi", "FastAPI"),
    ("express", "Express"), ("nestjs", "NestJS"), ("rails", "Rails"),
    ("axum", "Axum"), ("actix", "Actix"), ("gin-gonic", "Gin"),
]


@dataclass
class Findings:
    stack: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    entities: list[tuple[str, str]] = field(default_factory=list)
    file_count: int = 0
    has_tests: bool = False


def has_test_files(paths: list[str], root: Path) -> bool:
    """Whether any of `paths` is a test of the runners of the tree at `root`, not a name that
    holds the word (`config/latest.py`)."""
    return any(testcount.a_test_path(path, root, support=False) for path in paths)


def _read(path: Path, limit: int = 200_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def detect(ctx: GitContext) -> Findings:
    root = ctx.worktree_root
    found = Findings()

    for marker, name in _STACK_MARKERS:
        if hostos.exists(root / marker) and name not in found.stack:
            found.stack.append(name)

    manifest = "\n".join(
        _read(root / marker).lower() for marker, _ in _STACK_MARKERS if hostos.exists(root / marker)
    )
    for needle, label in _FRAMEWORKS:
        if needle in manifest:
            found.frameworks.append(label)

    facts = repomap.scan(ctx)
    found.file_count = len(facts)
    found.has_tests = has_test_files([fact.path for fact in facts], root)

    found.entities = rank_entities(facts)
    return found


def rank_entities(facts: list) -> list[tuple[str, str]]:
    """The types an agent must not misunderstand, by structural centrality.

    Score is the file's PageRank times how often the name is referenced elsewhere.
    Naming heuristics would pick whatever sounds domain-ish; this picks what the rest of
    the codebase actually depends on, which is the thing that breaks when it is wrong.
    """
    if not facts:
        return []

    ranks = repomap.pagerank(repomap.build_graph(facts))
    by_path = {fact.path: fact for fact in facts}

    references: dict[str, int] = {}
    for fact in facts:
        for name in fact.references:
            references[name] = references.get(name, 0) + 1

    candidates: list[tuple[float, str, str]] = []
    for path, rank in ranks.items():
        fact = by_path.get(path)
        if not fact:
            continue
        for name in sorted(fact.defines):
            hits = references.get(name, 0)
            if _TYPE_NAME.match(name) and len(name) >= 3 and hits >= MIN_ENTITY_REFERENCES:
                candidates.append((rank * hits, name, path))

    picked: list[tuple[str, str]] = []
    seen: set[str] = set()
    for _score, name, path in sorted(candidates, reverse=True):
        if name not in seen:
            seen.add(name)
            picked.append((name, path))
        if len(picked) >= MAX_ENTITIES:
            break
    return picked


def render_entities(ctx: GitContext, found: Findings) -> str:
    """Only anchors that resolve are written. An unverified anchor is a future lie."""
    if not found.entities:
        return knowledge.load(ctx).entities_raw or _ENTITIES_EMPTY

    lines = [
        "# Derived from the code by `claude-bestpractice-onboard`, then edited by hand.",
        "# The `code:` anchor is checked on every `make knowledge` — a rename fails",
        "# validation rather than leaving this file describing something that is gone.",
        "",
    ]
    for name, path in found.entities:
        anchor = f"{name} @ {path}"
        if not knowledge.anchor_resolves(ctx, anchor):
            continue
        lines += [
            f"{name}:",
            f"  what: <one line — what this is in the product, not in the code>",
            f"  code: {anchor}",
            f"  invariants: <what must always hold>",
            f"  depends_on: <other entities, or none>",
            f"  breaks_if_wrong: <what visibly breaks when this is misunderstood>",
        ]
    return "\n".join(lines) + "\n"


_ENTITIES_EMPTY = (
    "# No types were central enough to derive automatically. Add 3-12 by hand:\n"
    "# Name:\n"
    "#   what: ...\n"
    "#   code: Name @ path/to/file.py\n"
    "#   invariants: ...\n"
    "#   depends_on: ...\n"
    "#   breaks_if_wrong: ...\n"
)


def render_product(found: Findings) -> str:
    """Facts where they are derivable, explicit questions where they are not.

    The stack goes in a comment rather than a section: it is derivable from the
    repository, and the harness's own doctor trims exactly that class of content.
    """
    stack = ", ".join(found.frameworks or found.stack) or "unknown"
    return "\n".join(
        [
            "# Product",
            "",
            f"<!-- detected: {stack}, {found.file_count} source files, "
            f"tests {'present' if found.has_tests else 'absent'} -->",
            "",
            "## What this is",
            "<ANSWER THIS. One or two sentences: the thing a user gets, not the tech.>",
            "",
            "## Who it is for",
            "<ANSWER THIS. The specific person. 'developers' is not an answer.>",
            "",
            "## Non-goals",
            "- <ANSWER THIS — something plausible this deliberately will not do>",
            "- <a second one>",
            "- <a third one>",
            "",
            "## Hard constraints",
            "- <legal, business or contractual limits that outrank technical preference>",
            "",
            "## Current priority",
            "<exactly one. If there are two, one of them is not the priority.>",
            "",
        ]
    )


def render_glossary(found: Findings) -> str:
    lines = [
        "# Glossary",
        "",
        "Definitions only. One line each: meaning, canonical identifier, banned synonyms.",
        "",
    ]
    for name, path in found.entities[:10]:
        lines.append(f"{name} — <definition>. Code: `{name}`. Not: <banned synonyms>.")
    return "\n".join(lines) + "\n"


# The files the layer is, relative to the repository, in the order they are written.
LAYER = (
    f"{knowledge.RULES_DIR}/{knowledge.PRODUCT}",
    f"{knowledge.DOMAIN_DIR}/{knowledge.ENTITIES}",
    f"{knowledge.RULES_DIR}/{knowledge.GLOSSARY}",
)


def write(ctx: GitContext, force: bool = False) -> list[str]:
    """Write what is missing. Never overwrites a file the founder has already answered.

    `force` regenerates what carries no answer yet, and still never a file that does.
    `claude-bp init` offered it as "use --force to regenerate", and it replaced an answered
    product.md and glossary with placeholders, keeping no copy: the one part of this layer
    that cannot be derived again, gone on the plugin's own suggestion.
    """
    root = ctx.worktree_root
    found = detect(ctx)
    written: list[str] = []

    targets = [
        (root / knowledge.RULES_DIR / knowledge.PRODUCT, render_product(found)),
        (root / knowledge.DOMAIN_DIR / knowledge.ENTITIES, render_entities(ctx, found)),
        (root / knowledge.RULES_DIR / knowledge.GLOSSARY, render_glossary(found)),
    ]
    for path, content in targets:
        if hostos.exists(path) and (not force or answered(path, content)):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        written.append(path.relative_to(root).as_posix())

    index = root / knowledge.RULES_DIR / knowledge.INDEX
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text(knowledge.build_index(ctx), encoding="utf-8")

    (root / knowledge.DECISIONS_DIR).mkdir(parents=True, exist_ok=True)
    return written


def answered(path: Path, fresh: str) -> bool:
    """Whether the file at `path` carries anything a person wrote.

    A line is this plugin's when it is blank, the detected-stack comment, or a line one of
    its templates writes — `fresh`, what would be written now, or the empty entities one —
    with nothing but the slots still unfilled. Anything else is somebody's answer, including
    a derived line that has since gone stale: this may keep a file it could have
    regenerated, and never loses one it should have kept.
    """
    ours = {_unslotted(line) for line in f"{fresh}\n{_ENTITIES_EMPTY}".splitlines()}
    for line in _read(path).splitlines():
        text = line.strip()
        if text and not text.startswith("<!--") and _unslotted(text) not in ours:
            return True
    return False


def _unslotted(line: str) -> str:
    return knowledge.PLACEHOLDER.sub("<>", line.strip())


def awaiting_you(ctx: GitContext, written: list[str]) -> list[str]:
    """Of the files just written, the ones that carry a question rather than an answer.

    `render_entities` emits a commented template when nothing in the repository was
    central enough to name — correct, since inventing entities is the one thing this must
    not do — but `init` announced the whole set as "derived from your code", including
    that one. The file is honest and the summary above it was not.
    """
    root = ctx.worktree_root
    out = []
    for rel in written:
        text = _read(root / rel).strip()
        if text and all(line.startswith("#") or not line.strip() for line in text.splitlines()):
            out.append(rel)
    return out


def present(ctx: GitContext) -> bool:
    """Has the knowledge layer been built at all?

    A missing layer and a broken one need different advice, and `status` gave the broken
    one to both: `Repair the knowledge layer` was the first line a fresh install printed,
    about something that had never existed.
    """
    root = ctx.worktree_root
    return hostos.exists(root / knowledge.RULES_DIR / knowledge.PRODUCT)


# What shape the instruction layer is in, which is a different question from whether one
# exists. Three answers, and the middle one is the whole of #112.
OURS = "ours"
ANOTHER = "another"
NONE = "none"


def shape(ctx: GitContext) -> str:
    """`ours` when this plugin's layer is here, `another` when one is here in a different
    shape, `none` when there is genuinely nothing.

    Asked separately from `present` because the advice differs and only one of the three
    is "run `claude-bp init`". Telling a repository with nine instruction files to start
    from scratch is not a smaller mistake than missing a repository that has none.
    """
    if present(ctx):
        return OURS
    return ANOTHER if knowledge.existing_rules(ctx) else NONE


def unanswered(ctx: GitContext) -> list[str]:
    """Placeholders still waiting on a human. Surfaced, never invented."""
    root = ctx.worktree_root
    out: list[str] = []
    for rel in LAYER:
        text = _read(root / rel)
        count = knowledge.placeholders(text)
        if count:
            out.append(f"{rel}: {count} placeholder(s)")
    return out


def state_json(ctx: GitContext) -> str:
    found = detect(ctx)
    return json.dumps(
        {
            "stack": found.stack,
            "frameworks": found.frameworks,
            "files": found.file_count,
            "has_tests": found.has_tests,
            "entities": [{"name": n, "path": p} for n, p in found.entities],
        },
        indent=2,
    )
