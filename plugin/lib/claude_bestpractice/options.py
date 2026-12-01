"""Decisions taken from compared options, not from the first idea that worked.

The failure is specific and it is not laziness. An agent asked to add caching adds
Redis, because Redis is what the training data says caching is. It works, the tests
pass, and nobody ever learns that the project had 200 requests a minute and a dict with
a TTL would have done it — with one fewer service to run, pay for and secure. The
decision was never made; a default was executed.

A new dependency is the moment a default gets executed, and it is read off the manifest's
own grammar. It used to refuse the finish until a comparison was recorded; that refusal
fired 88 times in thirty days and changed no choice, so the session that adds one is told
so in one line, once (decision 0144), and `claude-bp-options add` records a comparison
where one was made.

What is compared, and against what metrics, is chosen by whoever writes the record.
Fixing the metric list here would be worse than useless: the metrics that matter for a
queue are not the ones that matter for a CSS framework, and a fixed list gets filled in
ritually. What is enforced is that alternatives were named, scored on something stated,
and that the winner won on the numbers rather than on the write-up.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from . import hostos, manifests, store
from .gitctx import GitContext, fork_point

OPTIONS_DIR = "options"
MIN_OPTIONS = 2



@dataclass
class Option:
    name: str
    scores: dict[str, float] = field(default_factory=dict)
    note: str = ""

    def total(self, weights: dict[str, float] | None = None) -> float:
        weights = weights or {}
        return sum(value * weights.get(metric, 1.0) for metric, value in self.scores.items())


@dataclass
class Comparison:
    id: str
    problem: str
    metrics: list[str]
    options: list[Option]
    chosen: str
    why: str
    subjects: list[str] = field(default_factory=list)
    recorded_at: float = 0.0
    path: Path | None = None

    def winner_on_numbers(self) -> str:
        """Whichever option scores highest — the check on the write-up matching reality."""
        if not self.options:
            return ""
        return max(self.options, key=lambda o: o.total()).name

    def is_consistent(self) -> tuple[bool, str]:
        """A comparison that names one winner and scores another is theatre."""
        if len(self.options) < MIN_OPTIONS:
            return False, f"only {len(self.options)} option(s); a comparison needs at least {MIN_OPTIONS}"
        if not self.metrics:
            return False, "no metrics named — 'better' with no axis is a preference"
        missing = [o.name for o in self.options if set(self.metrics) - set(o.scores)]
        if missing:
            return False, f"not scored on every metric: {', '.join(missing)}"
        if self.chosen not in {o.name for o in self.options}:
            return False, f"the chosen option {self.chosen!r} is not among the compared ones"
        best = self.winner_on_numbers()
        if best != self.chosen and not self.why.strip():
            return False, (
                f"{best!r} scores highest but {self.chosen!r} was chosen, with no reason given. "
                "Overriding the numbers is allowed; doing it silently is not."
            )
        return True, ""

    def line(self) -> str:
        names = ", ".join(f"{o.name}={o.total():.1f}" for o in self.options)
        return f"[{self.id}] {self.problem} → {self.chosen} ({names})"


def options_dir(ctx: GitContext) -> Path:
    return store.tier_a(ctx, OPTIONS_DIR)


def _slug(text: str) -> str:
    return "-".join(store.ascii_words(text)[:6]) or "comparison"


def load_all(ctx: GitContext) -> list[Comparison]:
    directory = options_dir(ctx)
    if not hostos.is_dir(directory):
        return []
    loaded = (_from_json(path, store.read_json(path, default=None))
              for path in sorted(directory.glob("[0-9][0-9][0-9][0-9]-*.json")))
    return [c for c in loaded if c]


def _from_json(path: Path, raw: object) -> Comparison | None:
    if not isinstance(raw, dict) or not raw.get("problem"):
        return None
    return Comparison(
        id=path.name.split("-", 1)[0],
        problem=raw.get("problem", ""),
        metrics=list(raw.get("metrics") or []),
        options=[
            Option(o.get("name", ""), dict(o.get("scores") or {}), o.get("note", ""))
            for o in raw.get("options") or []
            if isinstance(o, dict)
        ],
        chosen=raw.get("chosen", ""),
        why=raw.get("why", ""),
        subjects=list(raw.get("subjects") or []),
        recorded_at=float(raw.get("recorded_at") or 0),
        path=path,
    )


def record(ctx: GitContext, comparison: Comparison) -> tuple[Comparison | None, str]:
    """File a comparison, or refuse it with the reason it is not one."""
    ok, complaint = comparison.is_consistent()
    if not ok:
        return None, complaint

    with store.file_lock(store.tier_b(ctx, "options-alloc.lock")):
        highest = max((int(c.id) for c in load_all(ctx) if c.id.isdigit()), default=0)
        comparison.id = f"{highest + 1:04d}"
        path = options_dir(ctx) / f"{comparison.id}-{_slug(comparison.problem)}.json"
        store.write_json(
            path,
            {
                "problem": comparison.problem,
                "metrics": comparison.metrics,
                "options": [
                    {"name": o.name, "scores": o.scores, "note": o.note} for o in comparison.options
                ],
                "chosen": comparison.chosen,
                "why": comparison.why,
                "subjects": comparison.subjects,
                "recorded_at": time.time(),
            },
            mode=0o644,
        )
    comparison.path = path
    return comparison, ""


# What the session that added a dependency was told about it, so each is said once (decision 0144).
# Under a `_` name: `pre-tool` keeps the Stop gate's own `_` keys of `tool_signatures`.
SAID = "_dependencies_said"


def added(ctx: GitContext, changed: list[str]) -> list[str]:
    """Dependencies a manifest among `changed` lists, by its own grammar (`manifests`), that the
    same manifest did not list where this branch left the trunk, on the trunk as it stands, or
    in a merge under way. A version bump adds no name; a manifest new on the branch is new in
    full; a commit does not make an addition old."""
    found: list[str] = []
    refs = [fork_point(ctx), *_arriving(ctx)]
    for rel in changed:
        read = manifests.reader(Path(rel).name)
        if read is None:
            continue
        before = {manifests.canonical(name) for ref in refs if ref
                  for name in read(_show(ctx, ref, rel))}
        now = {manifests.canonical(name): name for name in read(_text(ctx.worktree_root / rel))}
        found.extend(sorted(name for key, name in now.items() if key not in before))
    return found


def note_added(ctx: GitContext, rec, changed: list[str]) -> None:
    """Tell the session, in one line at its next call, the dependencies it added that it has not
    been told of. Never a refusal: one blocked a session 62 times, and 88 in thirty days changed
    no choice (decision 0144)."""
    from . import inbox, sessions

    said = [str(name) for name in rec.tool_signatures.get(SAID) or []]
    new = [name for name in added(ctx, changed) if name not in said]
    if not new:
        return
    inbox.post(ctx, rec.session_id,
               f"claude-bestpractice: new dependencies {', '.join(new[:6])}. Where another was "
               "weighed, `claude-bp-options add` records the comparison.",
               sender="claude-bestpractice")
    rec.tool_signatures = {**rec.tool_signatures, SAID: (said + new)[-64:]}
    sessions.touch(ctx, rec.session_id, tool_signatures=rec.tool_signatures)


def _arriving(ctx: GitContext) -> tuple[str, ...]:
    """The refs a branch is taking in rather than adding: a merge in progress, and the trunk as
    it stands, except on the trunk itself, where its tip is HEAD."""
    from .gitctx import trunk

    found = trunk(ctx)
    if not found.name or ctx.branch == found.name:
        return ("MERGE_HEAD",)
    return ("MERGE_HEAD", *dict.fromkeys(ref for ref in (found.remote, found.name) if ref))


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace") if hostos.is_file(path) else ""
    except OSError:
        return ""


def _show(ctx: GitContext, ref: str, rel: str) -> str:
    """`rel` as `ref` has it; "" where it has none or git cannot read the ref."""
    import subprocess

    proc = subprocess.run(
        ["git", "show", f"{ref}:{rel}"],
        cwd=str(ctx.worktree_root), capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=30,
    )
    return proc.stdout if proc.returncode == 0 else ""
