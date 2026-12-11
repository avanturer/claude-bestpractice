#!/usr/bin/env python3
"""Enforce the LLM-first documentation standard mechanically.

Three checks, all pure AST plus git, no model involved:

1. SIGNATURE DRIFT — a function whose parameter names, annotations or return type
   changed while its docstring did not. This is the one form of staleness that is
   both common and cheaply detectable, and it is invisible to the reader who most
   needs it: every frontier model tested loses 21-43 percentage points of detection
   accuracy exactly when the implementation moved and the docstring stayed plausible.

2. DERIVABLE FORMS — `Args:`, `Returns:`, `:param:`, `@param` and friends. They
   duplicate what the signature already states, cost context on every read, and rot
   on an independent schedule.

3. NARRATION — `# Step 1:`, commented-out code, unqualified TODOs.

5. SIZE (`--size`) — a plugin function docstring over `FUNCTION_CAP` lines or a module docstring
   over `MODULE_CAP`. Every read of plugin code pays for the prose. Items over the cap on the day
   the check arrived are listed in `SIZE_ALLOWLIST` at their size then; the list only shrinks: an
   unlisted item over the cap, a listed one grown past its number, and an entry no longer over
   the cap all fail.

6. CITED IDS (`--ids`) — a card, decision or issue id (`card NNNN`, `decision NNNN`, `#NNN`) in a
   plugin comment or docstring. The id sends a reader to a record instead of saying the reason.
   Counts per file on the day the check arrived are in `ID_ALLOWLIST`; the list only shrinks: a
   file past its number fails, and so does one under it until its number is lowered.

7. HISTORY (`--history`) — a marker of the plugin's past in a plugin comment or docstring: `used to`
   after a subject, a plugin version (`2.31.0`; not one after `before`, which bounds the records
   it reads), a day.month date. A reader needs what the code does now and why. Kept are the
   markers history in at least 90% of sampled hits; `was`, `measured`, `no longer`, `earlier`
   were not. Counts per file are in `HISTORY_ALLOWLIST`, which only shrinks, as `--ids`.

4. DEAD REFERENCES (`--refs`) — a backticked snake_case name or `Name.attr` in a plugin
   docstring or in `docs/*.md` that names nothing in `plugin/`, `tools/` or `tests/`: no AST
   name, no identifier-shaped string constant, no file of the repository. A reader acts on the
   name; one that a rename left behind sends it looking for code that is gone. Decision records
   are history and are not read. A name that lives outside this repository is listed, once, in
   `EXTERNAL_NAMES`.

Run against a diff by default. `--all` scans everything, which is what a first
adoption pass wants.

Remediation wording is deliberate: DELETE first, correct second. A deleted comment
costs nothing; a stale one actively misleads.
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import re
import subprocess
import sys

def repo_root() -> pathlib.Path:
    """The repository being checked — never this tool's own install location.

    A gate that scans the directory it happens to live in silently checks the wrong
    tree the moment it is installed somewhere and run somewhere else, which is the
    normal case for a plugin.
    """
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=30
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return pathlib.Path(proc.stdout.strip())
    return pathlib.Path.cwd()


ROOT = repo_root()

DERIVABLE = re.compile(
    r"(?im)^\s*(?:Args?|Arguments|Parameters|Params|Returns?|Yields?|Raises)\s*:\s*$"
    r"|:param\s|:returns?:|:rtype:|@param\s|@returns?\s"
)
NARRATION = re.compile(r"(?im)^\s*#\s*(?:step\s*\d+\b|\d+\)\s|first,|then,|finally,|now\s+we\b)")
BARE_TODO = re.compile(r"(?i)#\s*(?:TODO|FIXME|XXX)\b(?!\s*\()")
COMMENTED_CODE = re.compile(
    r"(?m)^\s*#\s*(?:def |class |return |import |from \w+ import|if .*:|for .*:|while .*:)"
)


# Names the docs cite that live outside this repository's code, each with where it lives. Only
# such names go here: a name that moved in this repository is corrected where it is cited.
EXTERNAL_NAMES = frozenset({
    "update_pull_request",      # a tool of the GitHub MCP server
    "exceeds_200k_tokens",      # a field of Claude Code's status-line JSON
    "worktree.bgIsolation",     # a Claude Code setting
    "commit.gpgSign",           # a git config key
    "get_main_worktree",        # a function of git's own C source
    "fnmatch_ex",               # a pytest function
    "os.availableParallelism",  # a Node.js API
    "search.parallel.ai",       # Parallel's hosts
    "mcp.parallel.ai",
    "py.exe",                   # Windows' Python launchers
    "python3.exe",
    "EXCLUDE.bak",              # a file a session leaves in .git/info, by another case
    "_cbp_run",                 # the shell function ci.py writes into the git hook
})

_SPAN = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
_SNAKE = re.compile(r"_*[a-z][a-z0-9]*(?:_[a-z0-9]+)+")
_DOTTED = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")
_IDENTIFIER_STRING = re.compile(r"[A-Za-z_][\w.-]*")


class Problem:
    def __init__(self, path: pathlib.Path, line: int, message: str) -> None:
        self.path, self.line, self.message = path, line, message

    def __str__(self) -> str:
        rel = self.path.relative_to(ROOT) if self.path.is_absolute() else self.path
        return f"{rel}:{self.line}: {self.message}"


def git(args: list[str]) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=str(ROOT), capture_output=True, text=True, timeout=60
    )
    return proc.stdout if proc.returncode == 0 else ""


def signature_of(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Everything a caller can see, and nothing else.

    Defaults are excluded deliberately: changing a default is a behaviour change worth
    a docstring, but flagging it would fire on every tuning tweak and train the author
    to write a filler docstring to silence us.
    """
    args = node.args
    parts: list[str] = []
    for group in (args.posonlyargs, args.args, args.kwonlyargs):
        for arg in group:
            parts.append(f"{arg.arg}:{ast.unparse(arg.annotation) if arg.annotation else '?'}")
    for special in (args.vararg, args.kwarg):
        if special:
            parts.append(
                f"*{special.arg}:{ast.unparse(special.annotation) if special.annotation else '?'}"
            )
    ret = ast.unparse(node.returns) if node.returns else "?"
    return f"({','.join(parts)})->{ret}"


def functions(tree: ast.AST) -> dict[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]]:
    """Qualified name -> (node, docstring). Nested defs get a dotted path."""
    out: dict[str, tuple, ] = {}

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = f"{prefix}{child.name}"
                out[name] = (child, ast.get_docstring(child) or "")
                walk(child, f"{name}.")
            elif isinstance(child, ast.ClassDef):
                walk(child, f"{prefix}{child.name}.")

    walk(tree, "")
    return out


def check_signature_drift(path: pathlib.Path, base: str) -> list[Problem]:
    rel = path.relative_to(ROOT).as_posix() if path.is_absolute() else path.as_posix()
    old_source = git(["show", f"{base}:{rel}"])
    if not old_source:
        return []  # new file: nothing to drift from

    try:
        old = functions(ast.parse(old_source))
        new = functions(ast.parse(path.read_text(encoding="utf-8")))
    except (SyntaxError, UnicodeDecodeError):
        return []

    problems: list[Problem] = []
    for name, (node, doc) in new.items():
        if name not in old:
            continue
        old_node, old_doc = old[name]
        if not old_doc or not doc:
            continue  # no docstring to go stale
        if signature_of(old_node) == signature_of(node):
            continue
        if old_doc.strip() != doc.strip():
            continue
        problems.append(
            Problem(
                path,
                node.lineno,
                f"`{name}` changed signature but its docstring did not. "
                "Delete the docstring if it no longer earns its place, or update it.",
            )
        )
    return problems


def real_comments(text: str) -> list[tuple[int, str]]:
    """(line, text) for actual comment tokens only.

    Scanning raw lines would flag `"# TODO: ..."` inside a string literal — which it
    did, on this project's own test data. A comment checker that fires on strings
    teaches people to disable it.
    """
    import io
    import tokenize

    out: list[tuple[int, str]] = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.COMMENT:
                out.append((token.start[0], token.string))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return []
    return out


def check_content(path: pathlib.Path) -> list[Problem]:
    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
    except (SyntaxError, UnicodeDecodeError, OSError):
        return []

    return [*_docstring_problems(path, tree), *_comment_problems(path, text)]


def _docstring_problems(path: pathlib.Path, tree: ast.AST) -> list[Problem]:
    problems: list[Problem] = []
    for name, (node, doc) in functions(tree).items():
        if doc and DERIVABLE.search(doc):
            problems.append(
                Problem(
                    path,
                    node.lineno,
                    f"`{name}` restates its signature (Args/Returns/:param:). "
                    "Types already say this. Delete those sections.",
                )
            )
        if name.endswith("__init__") and doc:
            problems.append(
                Problem(path, node.lineno, "`__init__` docstring: put it on the class instead.")
            )
    return problems


def _comment_problems(path: pathlib.Path, text: str) -> list[Problem]:
    problems: list[Problem] = []
    for line_no, comment in real_comments(text):
        if NARRATION.search(comment):
            problems.append(
                Problem(path, line_no, "narration comment — the code already says this.")
            )
        elif COMMENTED_CODE.search(comment):
            problems.append(
                Problem(path, line_no, "commented-out code — git already remembers it.")
            )
        elif BARE_TODO.search(comment):
            problems.append(
                Problem(
                    path,
                    line_no,
                    "TODO without an owner and a removal condition, e.g. TODO(perf): ... "
                    "Remove when X ships.",
                )
            )
    return problems


def _repo_files() -> list[str]:
    return git(["ls-files", "--cached", "--others", "--exclude-standard"]).splitlines()


def _is_python(path: pathlib.Path) -> bool:
    if path.suffix == ".py":
        return True
    if path.suffix:
        return False
    try:
        with path.open("rb") as handle:
            first = handle.readline(200)
    except OSError:
        return False
    return first.startswith(b"#!") and b"python" in first


def _python_trees(files: list[str], tops: tuple[str, ...]) -> list[tuple[pathlib.Path, ast.AST]]:
    out: list[tuple[pathlib.Path, ast.AST]] = []
    for rel in files:
        path = ROOT / rel
        if not rel.startswith(tops) or not path.is_file() or not _is_python(path):
            continue
        try:
            out.append((path, ast.parse(path.read_text(encoding="utf-8"))))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
    return out


def known_names(trees: list[tuple[pathlib.Path, ast.AST]], files: list[str]) -> set[str]:
    """Every name the code has: what it defines, binds, reads, imports and keys by string, and
    every file of the repository by its path, its name and its stem."""
    names: set[str] = set(EXTERNAL_NAMES)
    for rel in files:
        path = pathlib.PurePosixPath(rel)
        names.update((rel, path.name, path.stem))
    for _, tree in trees:
        for node in ast.walk(tree):
            names.update(_names_of(node))
    return names


_NAME_FIELD = {ast.FunctionDef: "name", ast.AsyncFunctionDef: "name", ast.ClassDef: "name",
               ast.Name: "id", ast.Attribute: "attr", ast.arg: "arg", ast.keyword: "arg"}


def _names_of(node: ast.AST) -> list[str]:
    field = _NAME_FIELD.get(type(node))
    if field:
        return [getattr(node, field) or ""]
    if isinstance(node, ast.alias):
        return [*node.name.split("."), *(node.asname or "").split(".")]
    value = getattr(node, "value", None) if isinstance(node, ast.Constant) else None
    return [value] if isinstance(value, str) and _IDENTIFIER_STRING.fullmatch(value) else []


def cited_names(text: str) -> list[tuple[int, str]]:
    """(line offset, name) for each backticked snake_case name or `Name.attr` in `text`."""
    out: list[tuple[int, str]] = []
    for match in _SPAN.finditer(text):
        name = match.group(1).strip().removesuffix("()")
        if _SNAKE.fullmatch(name) or _DOTTED.fullmatch(name):
            out.append((text.count("\n", 0, match.start()), name))
    return out


def _resolves(name: str, names: set[str]) -> bool:
    return name in names or ("." in name and name.rsplit(".", 1)[1] in names)


def _cited_texts(trees: list[tuple[pathlib.Path, ast.AST]],
                 files: list[str]) -> list[tuple[pathlib.Path, int, str]]:
    """(file, first line, text) for each plugin docstring and each `docs/*.md`."""
    texts: list[tuple[pathlib.Path, int, str]] = []
    for path, tree in trees:
        if not path.relative_to(ROOT).as_posix().startswith("plugin/"):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                doc = ast.get_docstring(node, clean=False)
                if doc:
                    texts.append((path, node.body[0].lineno, doc))
    for rel in sorted(files):
        if rel.startswith("docs/") and rel.count("/") == 1 and rel.endswith(".md"):
            texts.append((ROOT / rel, 1, (ROOT / rel).read_text(encoding="utf-8")))
    return texts


FUNCTION_CAP = 14
MODULE_CAP = 30
SIZE_ALLOWLIST = ROOT / "tools" / "docstring_size_allowlist.txt"


def _docstring_span(node: ast.AST) -> tuple[int, int] | None:
    body = getattr(node, "body", None)
    if not body or not isinstance(body[0], ast.Expr):
        return None
    value = body[0].value
    if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
        return None
    return (body[0].end_lineno or body[0].lineno) - body[0].lineno + 1, body[0].lineno


def _qualified_functions(node: ast.AST, prefix: str = "") -> list[tuple[str, ast.AST]]:
    out: list[tuple[str, ast.AST]] = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = f"{prefix}{child.name}"
            if not isinstance(child, ast.ClassDef):
                out.append((name, child))
            out.extend(_qualified_functions(child, f"{name}."))
    return out


def docstring_sizes(path: pathlib.Path, tree: ast.AST) -> dict[str, tuple[int, int, int]]:
    """{"<rel>::<qualname>" or "<rel>::<module>": (source lines, cap, line)} for each docstring."""
    rel = path.relative_to(ROOT).as_posix() if path.is_absolute() else path.as_posix()
    out: dict[str, tuple[int, int, int]] = {}
    for name, node in _qualified_functions(tree):
        span = _docstring_span(node)
        if span:
            key = f"{rel}::{name}"
            out[key] = max(out.get(key, (0, 0, 0)), (span[0], FUNCTION_CAP, span[1]))
    span = _docstring_span(tree)
    if span:
        out[f"{rel}::<module>"] = (span[0], MODULE_CAP, span[1])
    return out


def read_allowlist(path: pathlib.Path) -> dict[str, int]:
    allowed: dict[str, int] = {}
    if not path.exists():
        return allowed
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            key, _, lines = line.rpartition(" ")
            allowed[key] = int(lines)
    return allowed


def check_sizes(trees: list[tuple[pathlib.Path, ast.AST]], allowed: dict[str, int]) -> list[Problem]:
    problems: list[Problem] = []
    over: set[str] = set()
    cut = "Keep invariants, reasons, constraints and non-obvious contracts; cut what the code says and history."
    for path, tree in trees:
        for key, (lines, cap, line) in docstring_sizes(path, tree).items():
            if lines <= cap:
                continue
            over.add(key)
            name = key.partition("::")[2]
            if key not in allowed:
                problems.append(Problem(path, line, f"`{name}` docstring is {lines} lines, cap {cap}. {cut}"))
            elif lines > allowed[key]:
                problems.append(Problem(path, line, f"`{name}` docstring grew to {lines} lines, past the "
                                        f"{allowed[key]} {SIZE_ALLOWLIST.name} allows (cap {cap}). {cut}"))
    for key in sorted(set(allowed) - over):
        problems.append(Problem(SIZE_ALLOWLIST, 0, f"`{key}` is no longer over its cap: delete its line."))
    return problems


ID_ALLOWLIST = ROOT / "tools" / "docstring_id_allowlist.txt"
CITED_ID = re.compile(r"(?<![\w&#])#\d{2,4}\b|\b(?i:cards?|decisions?)\s+\d{4}\b")


def cited_ids(text: str) -> int:
    """How many ids the comments and docstrings of this source cite."""
    count = sum(len(CITED_ID.findall(comment)) for _, comment in real_comments(text))
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return count
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            count += len(CITED_ID.findall(ast.get_docstring(node, clean=False) or ""))
    return count


def _check_counts(counts: list[tuple[str, int]], allowed: dict[str, int], allowlist: pathlib.Path,
                  what: str, fix: str) -> list[Problem]:
    """A file past its allowlisted count fails, and so does one under it until its number is lowered."""
    problems: list[Problem] = []
    for rel, count in counts:
        cap = allowed.get(rel, 0)
        if count > cap:
            problems.append(Problem(pathlib.Path(rel), 0, f"{count} {what} in comments or docstrings, "
                                    f"{cap} allowed by {allowlist.name}. {fix}"))
        elif count < cap:
            problems.append(Problem(allowlist, 0, f"`{rel}` has {count} {what} now: lower its number "
                                    f"from {cap} to {count}" + (" (delete the line)." if not count else ".")))
    return problems


def check_ids(sources: list[tuple[str, str]], allowed: dict[str, int]) -> list[Problem]:
    """`sources` is (repository-relative path, text) for each plugin file."""
    return _check_counts([(rel, cited_ids(text)) for rel, text in sources], allowed, ID_ALLOWLIST,
                         "card/decision/issue ids", "Say the reason, not the id.")


HISTORY_ALLOWLIST = ROOT / "tools" / "docstring_history_allowlist.txt"
HISTORY = re.compile(
    r"(?<=\w )(?<!\bbe )(?<!\bbeen )(?<!\bbeing )(?<!\bis )(?<!\bare )(?<!\bwas )(?<!\bwere )used to\b"
    r"|(?<!Claude Code )(?<!CLI )(?<!git )(?<!gh )(?<!Python )(?<!Node )(?<!before )(?<!pre-)"
    r"(?<![\w.])v?\d\.\d{1,2}\.\d{1,2}(?![\w.])"
    r"|(?<![\w.])(?:0[1-9]|[12]\d|3[01])\.(?:0[1-9]|1[0-2])(?:\.20\d\d)?(?![\w.])",
    re.I,
)
_BACKTICKED = re.compile(r"`[^`]*`")


def history_texts(text: str) -> list[str]:
    """Each comment block and docstring of this source as prose: whitespace joined, backticked literals cut."""
    texts: list[str] = []
    last = -1
    for line, comment in real_comments(text):
        if line == last + 1 and texts:
            texts[-1] += " " + comment.lstrip("#")
        else:
            texts.append(comment.lstrip("#"))
        last = line
    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = ast.Module(body=[], type_ignores=[])
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            texts.append(ast.get_docstring(node, clean=False) or "")
    return [_BACKTICKED.sub("", " ".join(t.split())) for t in texts if t]


def history_markers(text: str) -> int:
    return sum(len(HISTORY.findall(prose)) for prose in history_texts(text))


def check_history(sources: list[tuple[str, str]], allowed: dict[str, int]) -> list[Problem]:
    return _check_counts([(rel, history_markers(text)) for rel, text in sources], allowed, HISTORY_ALLOWLIST,
                         "history markers (used to, a version, a date)",
                         "Say what the code does now and why; the past is in git.")


def _plugin_sources() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for rel in _repo_files():
        path = ROOT / rel
        if rel.startswith("plugin/") and path.is_file() and _is_python(path):
            try:
                out.append((rel, path.read_text(encoding="utf-8")))
            except (UnicodeDecodeError, OSError):
                continue
    return out


def check_references() -> list[Problem]:
    files = _repo_files()
    trees = _python_trees(files, ("plugin/", "tools/", "tests/"))
    names = known_names(trees, files)
    return [
        Problem(path, start + offset, f"`{name}` names nothing in plugin/, tools/ or tests/. "
                "Correct it to the name it means; list it in EXTERNAL_NAMES only when it lives "
                "outside this repository.")
        for path, start, text in _cited_texts(trees, files)
        for offset, name in cited_names(text)
        if not _resolves(name, names)
    ]


def target_files(base: str | None, scan_all: bool) -> list[pathlib.Path]:
    if scan_all:
        return [
            p
            for p in ROOT.rglob("*.py")
            if ".git" not in p.parts and "__pycache__" not in p.parts
        ]
    changed = git(["diff", "--name-only", base or "HEAD"]).splitlines()
    changed += git(["diff", "--name-only", "--cached"]).splitlines()
    return [ROOT / rel for rel in sorted(set(changed)) if rel.endswith(".py") and (ROOT / rel).exists()]


def _report(problems: list[Problem], failed: str, clean: str) -> int:
    for problem in problems:
        print(f"  {problem}")
    print(f"docstrings: {len(problems)} {failed}" if problems else f"docstrings: {clean}")
    return 1 if problems else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="LLM-first documentation gate.")
    parser.add_argument("--since", default="HEAD", help="git ref to diff against")
    parser.add_argument("--all", action="store_true", help="scan the whole tree")
    parser.add_argument("--refs", action="store_true",
                        help="check backticked names in plugin docstrings and docs/*.md")
    parser.add_argument("--size", action="store_true",
                        help="check plugin docstring sizes against the caps and the allowlist")
    parser.add_argument("--ids", action="store_true",
                        help="check card/decision/issue ids in plugin comments against the allowlist")
    parser.add_argument("--history", action="store_true",
                        help="check history markers in plugin comments and docstrings against the allowlist")
    args = parser.parse_args()

    if args.ids:
        return _report(check_ids(_plugin_sources(), read_allowlist(ID_ALLOWLIST)),
                       "id problem(s)", "no plugin file cites more ids than its allowlisted count")
    if args.history:
        return _report(check_history(_plugin_sources(), read_allowlist(HISTORY_ALLOWLIST)),
                       "history problem(s)", "no plugin file has more history markers than its allowlisted count")

    if args.refs:
        return _report(check_references(), "dead reference(s)", "every backticked name resolves")
    if args.size:
        return _report(check_sizes(_python_trees(_repo_files(), ("plugin/",)), read_allowlist(SIZE_ALLOWLIST)),
                       "size problem(s)", "every plugin docstring within its cap or its allowlisted size")

    files = target_files(args.since, args.all)
    if not files:
        print("docstrings: nothing to check")
        return 0

    problems: list[Problem] = []
    for path in files:
        problems.extend(check_content(path))
        if not args.all:
            problems.extend(check_signature_drift(path, args.since))

    if problems:
        print(f"docstrings: {len(problems)} problem(s) in {len(files)} file(s)")
        for problem in problems:
            print(f"  {problem}")
        return 1

    print(f"docstrings: {len(files)} file(s) clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
