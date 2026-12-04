#!/usr/bin/env python3
"""Fail if a module under plugin/ reads a global it never defines, imports or gets from builtins.

Python resolves a global at call time, so `compileall` and the suite pass while the one path that
calls it raises NameError. Card 0105 (4760e48) removed `startup._bytes` and left two callers:
`claude-bp status` crashed in v2.29.0 to v2.29.5 (#480, card 0130). `witness.TIMEOUT` was the
same class in #160. Over the 233 first-parent commits on main to v2.29.5 these two are the only
findings; the tree after card 0130 has none.

Read off `symtable`: a name a function, class or the module itself reads as global is an
error unless the module binds it (assignment, def, class, import, or `global x` then `x = ...`
in some function) or it is a builtin or a module attribute such as `__file__`. A module with
`from x import *` is skipped: what it binds is not in its source.

Usage: check_undefined_globals.py [path ...]  (default: plugin/lib and plugin/bin's scripts)
"""

from __future__ import annotations

import ast
import builtins
import pathlib
import symtable
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
_KNOWN = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__spec__", "__loader__",
                               "__package__", "__builtins__", "__path__", "__cached__"}


def default_files() -> list[pathlib.Path]:
    """plugin/lib's modules and plugin/bin's extensionless Python scripts (its .cmd are batch)."""
    files = sorted((ROOT / "plugin" / "lib").rglob("*.py"))
    return files + sorted(p for p in (ROOT / "plugin" / "bin").iterdir()
                          if p.is_file() and not p.suffix)


def _tables(table: symtable.SymbolTable):
    yield table
    for child in table.get_children():
        yield from _tables(child)


def _bound(top: symtable.SymbolTable) -> set[str]:
    """Every name the module itself binds, a `global` assignment in a function included."""
    names = {s.get_name() for s in top.get_symbols()
             if s.is_assigned() or s.is_imported() or s.is_namespace()}
    return names | {s.get_name() for table in _tables(top) for s in table.get_symbols()
                    if s.is_declared_global() and s.is_assigned()}


def _reads_global(table: symtable.SymbolTable, symbol: symtable.Symbol) -> bool:
    if not symbol.is_referenced():
        return False
    if table.get_type() == "module":  # a str on 3.10, a StrEnum from 3.13
        return not (symbol.is_assigned() or symbol.is_imported())
    return symbol.is_global()


def undefined(path: pathlib.Path) -> list[str]:
    """`<path>:<line>: <name> read in <scope>, never bound` for each one, per scope."""
    source = path.read_text(encoding="utf-8")
    try:
        top = symtable.symtable(source, str(path), "exec")
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"{path}: cannot parse ({exc})"]
    if any(isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names)
           for node in ast.walk(tree)):
        return []
    known = _bound(top) | _KNOWN
    return [f"{path}:{table.get_lineno()}: {symbol.get_name()} read in {table.get_name()}, never bound"
            for table in _tables(top) for symbol in table.get_symbols()
            if symbol.get_name() not in known and _reads_global(table, symbol)]


def main(argv: list[str]) -> int:
    """Exit 1 and name each unbound global; else print one line of what was read."""
    files = [pathlib.Path(arg) for arg in argv] or default_files()
    problems = [problem for path in files for problem in undefined(path)]
    if problems:
        print("undefined globals (NameError when the line runs):")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print(f"globals: {len(files)} files, every global read is bound")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
