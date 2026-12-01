"""What the repository's files define and reference, and how central each file is.

`onboard.rank_entities` reads it for the Entities block: a graph where a file points at every
file whose symbols it references, and PageRank over it. What the rest of the codebase depends on
is what breaks when it is misunderstood.

Extraction is exact for Python via `ast` and regex-based elsewhere. Regex parsing is wrong in
the general case and right often enough for ranking, which only needs relative importance.

The map handed to each subagent's task went with card 0105 (decision 0162): it ranked by the
identifiers in the task's text, and the founder writes prose, so it named unrelated files.
"""

from __future__ import annotations

import ast
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import hostos
from .discipline import parse_quietly
from .gitctx import GitContext

MAX_FILES = 2_000
MAX_FILE_BYTES = 400_000

SOURCE_SUFFIXES = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".kt",
    ".rb", ".php", ".cs", ".swift", ".c", ".h", ".cpp", ".hpp",
}

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build",
    "target", ".next", ".tox", "vendor", ".mypy_cache", ".pytest_cache",
}

# Definition forms across the languages worth covering. Deliberately conservative:
# a missed definition costs ranking quality, a wrong one costs correctness.
_DEF_PATTERNS = [
    re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)", re.M),
    re.compile(r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)", re.M),
    re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(", re.M),
    re.compile(r"^\s*(?:export\s+)?(?:interface|type|enum)\s+([A-Za-z_$][\w$]*)", re.M),
    re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_][\w]*)", re.M),
    re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_][\w]*)", re.M),
    re.compile(r"^\s*(?:pub\s+)?(?:struct|trait|enum|impl)\s+([A-Za-z_][\w]*)", re.M),
    re.compile(r"^\s*(?:public|private|protected|internal)?\s*(?:static\s+)?(?:final\s+)?"
               r"(?:class|interface|record|enum)\s+([A-Za-z_][\w]*)", re.M),
    re.compile(r"^\s*def\s+([A-Za-z_][\w]*)", re.M),
    re.compile(r"^\s*(?:module|class)\s+([A-Z][\w]*)", re.M),
]

_IDENT = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")

# Identifiers so common that linking on them would connect every file to every other.
_STOPWORDS = {
    "self", "this", "true", "false", "null", "none", "return", "import", "from",
    "class", "def", "func", "function", "const", "let", "var", "type", "interface",
    "string", "number", "int", "str", "bool", "list", "dict", "map", "set", "new",
    "for", "while", "with", "async", "await", "export", "default", "public", "private",
    "static", "void", "error", "err", "data", "value", "result", "item", "items",
    "name", "path", "file", "test", "args", "kwargs", "print", "len", "range",
}


@dataclass
class FileFacts:
    path: str
    defines: set[str] = field(default_factory=set)
    references: set[str] = field(default_factory=set)


def _read(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def extract_python(text: str) -> tuple[set[str], set[str]]:
    """Exact extraction via the AST. Falls back to regex on a syntax error."""
    try:
        tree = parse_quietly(text)
    except (SyntaxError, ValueError):
        return extract_generic(text)

    defines: set[str] = set()
    references: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defines.add(node.name)
        else:
            references.update(_names_used(node))
    return defines, references - defines


def _names_used(node: ast.AST) -> list[str]:
    """The names one AST node refers to: a name, an attribute, an imported module and its names."""
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, ast.ImportFrom) and node.module:
        return [*node.module.split("."), *(alias.name for alias in node.names)]
    if isinstance(node, ast.Import):
        return [part for alias in node.names for part in alias.name.split(".")]
    return []


def extract_generic(text: str) -> tuple[set[str], set[str]]:
    defines: set[str] = set()
    for pattern in _DEF_PATTERNS:
        defines.update(match.group(1) for match in pattern.finditer(text))
    references = {
        ident for ident in _IDENT.findall(text) if ident.lower() not in _STOPWORDS
    }
    return defines, references - defines


def scan(ctx: GitContext, paths: list[str] | None = None) -> list[FileFacts]:
    root = ctx.worktree_root
    listed = list(_sources(ctx)) if paths is None else paths
    candidates = [root / rel for rel in listed or [] if hostos.is_file(root / rel)]

    facts: list[FileFacts] = []
    for path in candidates:
        text = _read(path)
        if not text:
            continue
        defines, references = (
            extract_python(text) if path.suffix == ".py" else extract_generic(text)
        )
        defines = {d for d in defines if d.lower() not in _STOPWORDS}
        if defines or references:
            facts.append(FileFacts(path.relative_to(root).as_posix(), defines, references))
    return facts


def build_graph(facts: list[FileFacts]) -> dict[str, dict[str, float]]:
    """File → files it depends on, weighted by how many symbols it borrows.

    A symbol defined in many files is a weak signal — it is probably a common name
    rather than a real dependency — so its weight is divided across its definers.
    """
    definers: dict[str, list[str]] = {}
    for fact in facts:
        for symbol in fact.defines:
            definers.setdefault(symbol, []).append(fact.path)

    graph: dict[str, dict[str, float]] = {fact.path: {} for fact in facts}
    for fact in facts:
        for symbol in fact.references:
            owners = definers.get(symbol)
            if not owners or len(owners) > 5:
                continue
            weight = 1.0 / len(owners)
            for owner in owners:
                if owner != fact.path:
                    graph[fact.path][owner] = graph[fact.path].get(owner, 0.0) + weight
    return graph


def pagerank(
    graph: dict[str, dict[str, float]],
    personalization: dict[str, float] | None = None,
    damping: float = 0.85,
    iterations: int = 30,
) -> dict[str, float]:
    """Power iteration. Dangling nodes redistribute through the personalisation vector.

    Without that redistribution a leaf file — which is most of a repository — leaks its
    rank out of the graph entirely and the scores stop summing to one.
    """
    nodes = list(graph)
    if not nodes:
        return {}

    if personalization:
        total = sum(personalization.values()) or 1.0
        base = {n: personalization.get(n, 0.0) / total for n in nodes}
        if not any(base.values()):
            base = {n: 1.0 / len(nodes) for n in nodes}
    else:
        base = {n: 1.0 / len(nodes) for n in nodes}

    rank = dict(base)
    for _ in range(iterations):
        nxt = {n: (1.0 - damping) * base[n] for n in nodes}
        dangling = 0.0
        for node in nodes:
            edges = graph[node]
            weight_sum = sum(edges.values())
            if weight_sum <= 0:
                dangling += rank[node]
                continue
            share = damping * rank[node]
            for target, weight in edges.items():
                nxt[target] += share * (weight / weight_sum)
        if dangling:
            for node in nodes:
                nxt[node] += damping * dangling * base[node]
        rank = nxt
    return rank


def _sources(ctx: GitContext) -> list[str]:
    """The source files git knows of here, tracked or new and not ignored, up to `MAX_FILES`.

    Not a walk of the tree: it read every file of `node_modules` and every virtualenv before it
    could skip them, and on a founder's repository of 2,000 sources it took seventeen seconds.
    """
    names = dict.fromkeys(filter(None, _git(ctx, ["ls-files", "-z"]).split("\0")))
    names.update(dict.fromkeys(filter(None, _git(ctx, ["ls-files", "-o", "--exclude-standard", "-z"])
                                      .split("\0"))))
    return [name for name in names if Path(name).suffix in SOURCE_SUFFIXES
            and not SKIP_DIRS & set(name.split("/")[:-1])][:MAX_FILES]


def _git(ctx: GitContext, args: list[str]) -> str:
    """What one git command prints in the tree, "" when it fails."""
    try:
        proc = subprocess.run(["git", *args], cwd=str(ctx.worktree_root), capture_output=True,
                              encoding="utf-8", errors="surrogateescape", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout if proc.returncode == 0 else ""
