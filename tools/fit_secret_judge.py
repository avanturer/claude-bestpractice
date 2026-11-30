#!/usr/bin/env python3
"""Fit and measure `redact.is_credential`: what it takes a literal under a secret's name for.

    python3 tools/fit_secret_judge.py [--days N]

Positives are keys of the shapes services hand out, drawn here at random from a fixed seed
(`fake_keys`), and the values the audit of 2026-11-30 found missed (`MISSED`). Negatives are
the literals of every Write and Edit this machine's sessions made in the last `--days` days to a
file git has committed, in any repository, read by `literals.read` as the gate reads them; this
repository's `tests/` is left out, its fake credentials being there to be caught.

Each value is asked twice, as the gate asks: as a literal under a name that IS a secret
(`API_KEY` in a `.env`), and as one of doubtful standing (a bare word in a note, or a name like
`SECRET_KEY_BASE`). The grid is searched for the thresholds that catch the most positives while
refusing no negative under a secret's own name and at most `BUDGET` of all negatives, and the
precision and recall at the chosen ones are printed. Nothing leaves the machine; no value of
the corpus is printed.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import re
import string
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin" / "lib"))
sys.path.insert(0, str(ROOT / "tools"))

from claude_bestpractice import literals, redact  # noqa: E402

import replay  # noqa: E402

SEED = 20261130
# Of every literal committed, the share the judge may take for a key where the name is in doubt.
BUDGET = 0.02

# What the audit found the example rules let through. Made up, of the shapes it named.
MISSED = (
    "Xk9pQ2mLr7tB", "a8F3kQ9zP2mX7rT1", "Kx9fQ2.pLm7RtZq", "xxxk9F2mQ8rT3pL7", "your_k9F2mQ8rT3pL7",
    "config.Xk9pQ2mLr7tB", "k9F%sQ8m", "Xk9pQ2mLr7tB...", "X-Kx9fQ2-Lm7RtZq", "Xk9(pQ2]mLr7",
    "48203917564829301746",
)
_B62 = string.ascii_letters + string.digits
_SHAPES = (
    lambda pick: pick("0123456789abcdef", pick.choice((32, 40, 64))),
    lambda pick: pick(_B62, pick.choice((16, 20, 24, 32, 40, 48))),
    lambda pick: pick(_B62 + "+/", pick.choice((20, 32, 44))),
    lambda pick: pick(_B62 + "-_", pick.choice((22, 32, 43))),
    lambda pick: str(uuid.UUID(int=pick.getrandbits(128), version=4)),
    lambda pick: pick(_B62 + "!@#$%^&*-_=+", pick.choice((12, 14, 16, 20))),
    lambda pick: pick(string.digits, 20),
    lambda pick: pick(string.ascii_lowercase + string.digits, pick.choice((16, 24, 32))),
    lambda pick: pick(string.ascii_uppercase + "234567", pick.choice((16, 32))),
    lambda pick: pick.choice(("glpat-", "npm_", "hf_", "dop_v1_", "pk_live_", "whsec_", "SG."))
    + pick(_B62, pick.choice((20, 32, 36))),
)


class _Pick(random.Random):
    def __call__(self, chars: str, length: int) -> str:
        return "".join(self.choice(chars) for _ in range(length))


def fake_keys(count: int = 3000, seed: int = SEED) -> list[str]:
    """`count` keys of the shapes in `_SHAPES`, the same ones for the same seed."""
    pick = _Pick(seed)
    return [_SHAPES[index % len(_SHAPES)](pick) for index in range(count)]


def positives() -> list[str]:
    return fake_keys() + list(MISSED)


# --- the corpus ---------------------------------------------------------------------------------

_LINKED = re.compile(r"^(?P<repo>.+?)/\.claude/worktrees/[^/]+/(?P<rel>.+)$")


def committed_writes(days: float) -> list[tuple[str, str]]:
    """(path, text) of each Write and Edit of the last `days` days to a path git has committed."""
    seen: dict[tuple[str, str], None] = {}
    for transcript in replay.transcripts(days):
        for path, text in _writes_in(transcript):
            seen.setdefault((path, text))
    history: dict[str, set[str]] = {}
    return [(path, text) for path, text in seen if _committed(path, history)]


def _writes_in(transcript: Path):
    try:
        lines = transcript.open(encoding="utf-8", errors="replace")
    except OSError:
        return
    with lines:
        for line in lines:
            content = (replay._tool_use_record(line).get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                given = block.get("input") if isinstance(block, dict) else None
                if block.get("name") in ("Write", "Edit") and isinstance(given, dict):
                    text = given.get("content") or given.get("new_string")
                    if text and given.get("file_path"):
                        yield str(given["file_path"]), str(text)


def _committed(path: str, history: dict[str, set[str]]) -> bool:
    repo, rel = _placed(path)
    if repo is None or (repo == _own_repository() and rel.startswith("tests/")):
        return False
    if repo not in history:
        done = subprocess.run(["git", "log", "--all", "--format=", "--name-only"], cwd=repo,
                              capture_output=True, timeout=300, check=False)
        history[repo] = set(done.stdout.decode("utf-8", "replace").splitlines())
    return rel in history[repo]


def _placed(path: str) -> tuple[str | None, str]:
    """The repository a path was written in, and the path in it; a linked tree since removed is
    placed in the repository it was made from."""
    linked = _LINKED.match(path)
    if linked and os.path.isdir(linked["repo"]):
        return linked["repo"], linked["rel"]
    for parent in Path(path).parents:
        if (parent / ".git").exists():
            return str(parent), str(Path(path).relative_to(parent))
    return None, ""


def _own_repository() -> str:
    done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                          cwd=ROOT, capture_output=True, text=True, check=False)
    return str(Path(done.stdout.strip()).parent)


def negatives(writes: list[tuple[str, str]]) -> list[literals.Literal]:
    found: dict[tuple[str, str, bool], literals.Literal] = {}
    for path, text in writes:
        for literal in literals.read(text, path):
            found.setdefault((literal.name, literal.value, literal.certain), literal)
    return list(found.values())


# --- measuring ----------------------------------------------------------------------------------

def measure(keys: list[str], literal_set: list[literals.Literal], fitted: redact.Thresholds) -> dict:
    """Recall on `keys` under a secret's own name and in doubt; what is refused of the negatives
    as they were written, and of all of them were each in doubt under a secret's name."""
    caught_named = sum(redact.is_credential("API_KEY", key, True, fitted) for key in keys)
    caught_doubt = sum(redact.is_credential("SECRET_KEY_BASE", key, False, fitted) for key in keys)
    as_written = sum(redact.is_credential(lit.name, lit.value, lit.certain, fitted) for lit in literal_set
                     if redact._SECRET_NAME.search(lit.name))
    in_doubt = sum(redact.is_credential("SECRET_KEY_BASE", lit.value, False, fitted) for lit in literal_set)
    named = sum(1 for lit in literal_set if redact._SECRET_NAME.search(lit.name))
    return {"keys": len(keys), "recall_named": caught_named / len(keys),
            "recall_in_doubt": caught_doubt / len(keys), "negatives": len(literal_set),
            "under_a_secret_name": named, "refused_as_written": as_written,
            "refused_in_doubt": in_doubt, "precision_named": _precision(caught_named, as_written),
            "precision_in_doubt": _precision(caught_doubt, in_doubt)}


def _precision(true: int, false: int) -> float:
    return true / (true + false) if true + false else 1.0


def fit(keys: list[str], literal_set: list[literals.Literal]) -> tuple[redact.Thresholds, dict]:
    """The thresholds that catch the most keys within the budget, and their measure."""
    best = None
    for grid in itertools.product((6, 8, 10), (1, 2, 3), (2, 3, 4, 5), (10, 12, 14, 16)):
        fitted = redact.Thresholds(*grid)
        scores = measure(keys, literal_set, fitted)
        if scores["refused_as_written"] or scores["refused_in_doubt"] > BUDGET * len(literal_set):
            continue
        rank = (scores["recall_named"] + scores["recall_in_doubt"], -scores["refused_in_doubt"])
        if best is None or rank > best[0]:
            best = (rank, fitted, scores)
    if best is None:
        raise SystemExit("fit_secret_judge: no thresholds refuse nothing written under a secret's name")
    return best[1], best[2]


def held_by_their_name(writes: list[tuple[str, str]]) -> list[tuple[str, literals.Literal]]:
    """(path, literal) for each literal `redact.refuses` takes where its characters alone would not:
    a value under a name that is the secret itself, in a file a commit carries (decision 0138)."""
    found: dict[tuple[str, str, str], tuple[str, literals.Literal]] = {}
    for path, text in writes:
        stand_in = redact.kept_out(path)
        for literal in literals.read(text, path):
            if redact._SECRET_NAME.search(literal.name) and redact.refuses(literal, stand_in) and \
                    not redact.is_credential(literal.name, literal.value, literal.certain):
                found.setdefault((path, literal.name, literal.value), (path, literal))
    return list(found.values())


def _shown(path: str, literal: literals.Literal) -> str:
    """Where and under what name, and the value's shape only: it may be a real password."""
    value = literal.value.strip()
    return f"{path}: {literal.name} = {value[:2]}… ({len(value)} characters, {redact.switches(value)} switches)"


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--days", type=float, default=14)
    args = parser.parse_args()
    writes = committed_writes(args.days)
    literal_set = negatives(writes)
    fitted, scores = fit(positives(), literal_set)
    held = held_by_their_name(writes)
    print(json.dumps({"writes": len(writes), "fitted": fitted.__dict__, "shipped": redact.FITTED.__dict__,
                      "at_fitted": scores,
                      "at_shipped": measure(positives(), literal_set, redact.FITTED),
                      "held_by_their_name": len(held)}, indent=1))
    for path, literal in held:
        print(" ", _shown(path, literal))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
