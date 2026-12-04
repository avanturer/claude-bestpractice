"""Half-done work, detected mechanically instead of hoped against.

The failure is not that the agent refuses. It is that it produces something
*shaped* like the answer: a function with the right name and signature whose body is
`pass`, a handler that raises NotImplementedError, a branch with `# TODO: handle this`.
The suite passes, because nothing calls it yet. The diff looks like progress. The founder
reads none of it, and the gap surfaces weeks later as a bug that reads like a mystery.

A stub is only ever detected in code the session actually wrote. Flagging pre-existing
ones would fire on every turn in any real codebase, and a check that always fires is a
check the agent learns to route around.

Language coverage is deliberately shallow and wide rather than deep and narrow. A regex
that catches `throw new Error("not implemented")` in five languages is worth more here
than an AST that catches everything in one, because the founder is shipping a frontend
and a backend and neither is Python.
"""

from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass
from pathlib import Path

from . import hostos
from .gitctx import GitContext

MAX_FILE_BYTES = 400_000

_MARKERS: list[tuple[str, re.Pattern[str]]] = [
    ("not-implemented", re.compile(
        r"(?i)(?:raise\s+NotImplementedError|NotImplementedException"
        # Go and Rust both spell it `panic(`, with and without the macro bang.
        r"|panic!?\s*\(\s*[\"'][^\"']*(?:not\s*implement|todo|unimplemented)"
        r"|todo!\s*\(|unimplemented!\s*\("
        # JS/TS/Java/C#: any throw whose message says it is not implemented.
        r"|throw\s+new\s+\w*Error\s*\(\s*[\"'][^\"']*not\s*implement)"
    )),
    # `TODO(alice)` and `TODO[PROJ-14]` name an owner or a ticket, so they are trackable
    # and allowed. `TODO: fix this` names nobody and will never be seen again.
    ("bare-todo", re.compile(r"(?://|#|/\*)\s*(?:TODO|FIXME|XXX|HACK)\b(?!\s*[(\[])")),
    ("placeholder-return", re.compile(
        r"(?im)^\s*(?:return\s+(?:null|None|nil|\{\}|\[\]|\"\"|''|0)\s*;?\s*"
        r"(?://|#)\s*(?:TODO|placeholder|stub|for now)\b)"
    )),
    ("commented-out-block", re.compile(
        r"(?m)^(?:\s*(?://|#)\s*(?:if|for|while|def |function |class |return |const |let )\S.*\n){3,}"
    )),
]

_SOURCE_SUFFIXES = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".rb", ".java", ".kt",
    ".swift", ".c", ".h", ".cc", ".cpp", ".cs", ".php", ".scala", ".sh",
}


@dataclass
class Finding:
    path: str
    line: int
    kind: str
    text: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.kind} — {self.text[:90]}"


def _read(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def parse_quietly(source: str) -> ast.Module:
    """`ast.parse`, without the warnings CPython prints about the file it is parsing.

    A regex written in a plain string rather than a raw one makes CPython warn about an
    invalid escape sequence, and from 3.12 that warning is printed by default. This runs
    inside the Stop hook, so the founder read `<unknown>:352: SyntaxWarning: invalid
    escape sequence` under a refusal about something else: line 352 of a file the refusal
    never named (#236). The file is theirs, and whether it warns is their linter's call.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(source)


def python_stubs(source: str, relpath: str) -> list[Finding]:
    """Functions whose entire body is a placeholder, via AST rather than pattern.

    Exact where it can be: a `pass`-only function is unambiguous, while a regex for the
    same thing cannot tell a stub from a deliberately empty protocol method.
    """
    try:
        tree = parse_quietly(source)
    except (SyntaxError, ValueError):
        # ValueError, not SyntaxError, is what a NUL byte raises before 3.11 — and 3.9
        # is the declared floor. Uncaught it escaped into the fail-closed Stop handler,
        # which blocks WITHOUT advancing the escalation counter: a permanent wedge.
        return []

    # A protocol's methods are its interface: a docstring or `...` is the whole body of each
    # one by design, because the implementations are the classes that match it. Read as
    # stubs, a `Protocol` with docstrings blocked a finish four times and then its merge (#258).
    # Only the protocol's own methods: a class that implements one is ordinary code.
    declared = {
        id(member)
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and any(_named(base, "Protocol") for base in node.bases)
        for member in node.body
    } | _overridden(tree)
    out: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and id(node) not in declared:
            finding = _stub_finding(node, relpath)
            if finding:
                out.append(finding)
    return out


def _overridden(tree) -> set[int]:
    """The methods a class in the same module overrides, as ids of their nodes: a hook whose
    empty body is its default, as `before_the_rules()` with only a docstring, which a subclass in
    its test file fills in, refused six turns on 04.12 (card 0134). A base is matched by its name,
    and a method overridden anywhere down the line counts."""
    classes = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
    out: set[int] = set()
    for cls in classes.values():
        written = {member.name for member in _methods(cls)}
        for ancestor in _ancestors(cls, classes):
            out |= {id(member) for member in _methods(ancestor) if member.name in written}
    return out


def _methods(cls) -> list:
    return [member for member in cls.body
            if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _ancestors(cls, classes: dict) -> list:
    """The classes of `classes` that `cls` derives from, at any depth, each once."""
    found: list = []
    todo = [cls]
    while todo:
        for base in todo.pop().bases:
            spelled = base.value if isinstance(base, ast.Subscript) else base
            parent = classes.get(getattr(spelled, "id", None) or getattr(spelled, "attr", None))
            if parent is not None and parent is not cls and parent not in found:
                found.append(parent)
                todo.append(parent)
    return found


def _named(node, name: str) -> bool:
    """Is this expression `name`, however it is spelled: bare, `typing.name`, or
    subscripted like `Protocol[T]`."""
    if isinstance(node, ast.Subscript):
        node = node.value
    return name in (getattr(node, "id", None), getattr(node, "attr", None))


def _is_declaration(node) -> bool:
    """Empty on purpose and says so: an abstract method, or one `@overload` signature of a
    function whose body is written once, after them."""
    return any(
        "abstract" in str(getattr(decorator, "id", "") or getattr(decorator, "attr", "")).lower()
        or _named(decorator, "overload")
        for decorator in node.decorator_list
    )


def _stub_finding(node, relpath: str):
    """One function: unfinished, or not."""
    if _is_declaration(node):
        return None
    body = [n for n in node.body if not isinstance(n, ast.Expr) or not isinstance(n.value, ast.Constant)]
    if not body:
        return Finding(relpath, node.lineno, "empty-function", f"{node.name}() has no body")
    if len(body) == 1 and isinstance(body[0], ast.Pass):
        return Finding(relpath, node.lineno, "stub", f"{node.name}() is `pass`")
    return None


def scan(root: Path, relpaths: list[str]) -> list[Finding]:
    """Every placeholder in the given files, cheapest checks first."""
    out: list[Finding] = []
    for rel in relpaths:
        path = root / rel
        if path.suffix not in _SOURCE_SUFFIXES or not hostos.is_file(path):
            continue
        source = _read(path)
        if not source:
            continue
        read = None
        if path.suffix == ".py":
            out.extend(python_stubs(source, rel))
            read = _python_read(source)
        out.extend(_line_markers(rel, source, read))
        block = _MARKERS[3][1].search(source)
        if block:
            line_number = source[: block.start()].count("\n") + 1
            out.append(Finding(rel, line_number, "commented-out-block", "3+ commented-out code lines"))
    return out


# The markers that are a comment's words. In Python they count only where a comment holds them:
# a test writing a bare to-do comment, as a string, into a throwaway repository was refused as
# unfinished work, and its turn let go UNVERIFIED over a fixture.
_COMMENT_MARKERS = ("bare-todo", "placeholder-return")


def _python_read(source: str) -> tuple[set[int], dict[int, str]] | None:
    """Python source as its tokenizer reads it, in one pass: the lines that hold a comment, and
    each line's tokens but its string literals. A marker inside a string is data: a test writing
    `'def f():\\n    raise NotImplementedError\\n'` into a fixture file was refused as unfinished
    work (card 0134). None where it does not tokenize, and the lines are then read as text."""
    import io
    import tokenize

    comments: set[int] = set()
    code: dict[int, str] = {}
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            name = tokenize.tok_name[token.type]
            if name == "COMMENT":
                comments.add(token.start[0])
            if name != "STRING" and not name.startswith(("FSTRING_", "TSTRING_")):
                line = token.start[0]
                code[line] = f"{code.get(line, '')} {token.string}"
    except (tokenize.TokenError, SyntaxError):
        return None
    return comments, code


def _line_markers(rel: str, source: str, read) -> list[Finding]:
    """The markers read line by line, each kept where it counts (`_said_in_code`)."""
    return [Finding(rel, number, kind, line.strip())
            for number, line in enumerate(source.splitlines(), 1)
            for kind, pattern in _MARKERS[:3]
            if _said_in_code(kind, pattern, number, line, read)]


def _said_in_code(kind: str, pattern, line_number: int, line: str, read) -> bool:
    """Does a marker of `kind` stand on this line where it counts: outside a string, and a
    comment's marker in a comment, where the tokenizer could read the file (`_python_read`)?"""
    if read is None:
        return bool(pattern.search(line))
    comments, code = read
    return bool(pattern.search(code.get(line_number, ""))) and (
        kind not in _COMMENT_MARKERS or line_number in comments)


def introduced(ctx: GitContext, relpaths: list[str], baseline: str,
               floor: str = "") -> list[Finding]:
    """Only what THIS session added. Pre-existing placeholders are not its fault.

    Subtracted by (path, kind, text) rather than by line number, because inserting a
    line above an old stub would otherwise report it as new every turn — and a check
    that cries wolf is one the agent stops reading.

    `floor` is where the diff is measured from once upstream has moved past the baseline
    (`gitctx.authored_floor`): a stub that arrived with a fast-forward is upstream's, and
    was reported as "introduced in this turn" in tests the session had never opened (#255).
    """
    now = scan(ctx.worktree_root, relpaths)
    if not baseline:
        return now

    # Only the files a finding could possibly be subtracted from. This used to fork one
    # `git show` per changed path with no filter at all, so an untracked build directory
    # — where every single lookup is guaranteed to miss, because untracked files are not
    # in the baseline — turned the Stop gate into a 94-second pause. The founder sees
    # that as the session hanging, on every turn.
    #
    # Two filters, both free: a suffix `scan` would ignore anyway, and a path with no
    # finding to explain. Nothing else changes; `git show` on a path absent from the
    # baseline returned empty and cost a process.
    interesting = {f.path for f in now}
    references = [baseline] + ([floor] if floor and floor != baseline else [])
    before = set()
    for rel in relpaths:
        if rel not in interesting:
            continue
        for reference in references:
            before |= {
                (f.path, f.kind, f.text)
                for f in _scan_text(_baseline_source(ctx, reference, rel), rel)
            }
    return [f for f in now if (f.path, f.kind, f.text) not in before]


def _scan_text(source: str, rel: str) -> list[Finding]:
    out: list[Finding] = []
    if rel.endswith(".py"):
        out.extend(python_stubs(source, rel))
    for line_number, line in enumerate(source.splitlines(), 1):
        for kind, pattern in _MARKERS[:3]:
            if pattern.search(line):
                out.append(Finding(rel, line_number, kind, line.strip()))
    return out


def _baseline_source(ctx: GitContext, baseline: str, rel: str) -> str:
    """The file as it was at the baseline, or empty. Never raises on its contents.

    A legacy source file encoded in latin-1 — a comment with an accent in it is enough —
    made this raise UnicodeDecodeError inside the fail-closed Stop gate, wedging every
    finish in the repository. `replace` is right here where it is wrong for filenames:
    this text is only ever scanned for stub markers, so a mangled byte costs at worst one
    missed TODO, while a raised exception costs the founder the ability to finish at all.
    """
    import subprocess

    proc = subprocess.run(
        ["git", "show", f"{baseline}:{rel}"],
        cwd=str(ctx.worktree_root), capture_output=True,
        encoding="utf-8", errors="replace", timeout=30,
    )
    return proc.stdout if proc.returncode == 0 else ""


def render(findings: list[Finding], limit: int = 8) -> str:
    """The refusal text, naming files rather than lecturing about diligence."""
    if not findings:
        return ""
    shown = findings[:limit]
    more = f"\n  ... and {len(findings) - limit} more" if len(findings) > limit else ""
    return (
        "Unfinished work introduced in this turn:\n"
        + "\n".join(f"  {f}" for f in shown)
        + more
        + "\nFinish these, or delete them. A stub that compiles is not progress — it is a "
        "gap that surfaces later as a bug nobody can trace back to this turn."
    )
