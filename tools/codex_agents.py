#!/usr/bin/env python3
"""Write Codex's agent roles, plugin/codex/agents/*.toml, from Claude Code's plugin/agents/*.md.

Codex takes no agents from a plugin: a role is a TOML file in ~/.codex/agents (the installer copies
these there). Each one carries the definition's name, description and body as
`developer_instructions`, the founder's model and reasoning effort for that role, and a first line
naming the plugin version and its source, by which the installer knows a file it manages, and the
definition's `autoCompactWindow` as `model_auto_compact_token_limit`, so a role compacts where its
Claude Code agent does. One more,
explorer.toml, replaces Codex's built-in explorer. A role whose definition gives it neither Write nor
Edit gets `sandbox_mode = "read-only"`: Codex does not hold a subagent to it, so pre-tool refuses
that role's writes, reading the same definition (`subagents.writes_nothing`), not the TOML.

`make codex-agents` writes them; tests/test_codex_agents_are_written_from_the_definitions.py fails
when a file differs from what this writes. Standard library only, TOML written by hand.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "plugin" / "agents"
OUT = ROOT / "plugin" / "codex" / "agents"
VERSION_FILE = ROOT / "plugin" / "lib" / "claude_bestpractice" / "__init__.py"

# The founder's models, role by role: Astra for the main session's peers, Sol for the roles that
# only read. Never a gpt-5.6 model: OpenAI retires them on 2026-12-23.
MODELS = {
    "implementer": ("gpt-6.3-astra", "high"),
    "planner": ("gpt-6.3-astra", "xhigh"),
    "independent-reviewer": ("gpt-6.3-astra", "high"),
    "web-researcher": ("gpt-6.2-sol", "high"),
    "explorer": ("gpt-6.2-sol", "high"),
}

EXPLORER = {
    "name": "explorer",
    "description": "Read-only search of the repository; reports conclusions, not what it read.",
    "instructions": (
        "You search the repository the session works in and answer the question it hands you. You\n"
        "only read: you write, edit, move and delete no file, run no command that changes the tree,\n"
        "its git state or anything outside it, and commit nothing.\n"
        "\n"
        "Search before you read: find the place with a text search (rg, grep) or a file listing,\n"
        "then read the slice that answers, never a whole large file.\n"
        "\n"
        "Report conclusions only: the answer, each fact with the file and line it rests on, and\n"
        "what you could not settle. Never paste what you read beyond the line that proves a point.\n"
    ),
}

READ_ONLY_NOTE = ("# A read-only role. Codex does not hold a subagent to sandbox_mode; the plugin's "
                  "pre-tool does.")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def version() -> str:
    """The plugin version, as `claude_bestpractice.__version__` states it."""
    found = re.search(r'__version__\s*=\s*"([^"]+)"', VERSION_FILE.read_text(encoding="utf-8"))
    if not found:
        raise SystemExit(f"no __version__ in {VERSION_FILE}")
    return found[1]


def _escaped(text: str) -> str:
    """Text with what a TOML basic string must escape escaped: backslash, quote, control
    characters but tab and newline."""
    out = text.replace("\\", "\\\\").replace('"', '\\"')
    return _CONTROL.sub(lambda m: f"\\u{ord(m[0]):04x}", out)


def basic(text: str) -> str:
    """A TOML basic string, on one line."""
    return '"' + _escaped(text).replace("\t", "\\t").replace("\n", "\\n") + '"'


def multiline(text: str) -> str:
    """A TOML multi-line string: literal (the text as it is) where TOML lets it be, else basic."""
    if "'''" not in text and not text.endswith("'") and not _CONTROL.search(text):
        return "'''\n" + text + "'''"
    return '"""\n' + _escaped(text) + '"""'


def parse(path: Path) -> tuple[dict[str, str], str]:
    """A definition's front matter as {key: value} and its body, as Claude Code reads them."""
    text = path.read_text(encoding="utf-8")
    _, front, body = text.split("---\n", 2)
    fields = {}
    for line in front.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()
    return fields, body.lstrip("\n")


def read_only(fields: dict[str, str]) -> bool:
    """Whether the definition gives its role no tool that writes a file."""
    tools = {name.strip() for name in fields.get("tools", "").split(",")}
    return not tools & {"Write", "Edit", "NotebookEdit"}


def render(name: str, description: str, instructions: str, source: str, ro: bool,
           compact: int | None = None) -> str:
    """One role's TOML file; `compact`: the definition's autoCompactWindow, where it names one."""
    if name not in MODELS:
        raise SystemExit(f"no Codex model for the role {name!r}: add it to MODELS in {__file__}")
    model, effort = MODELS[name]
    lines = [f"# managed by bestpractice {version()}; {source}",
             f"name = {basic(name)}",
             f"description = {basic(description)}",
             f"model = {basic(model)}",
             f"model_reasoning_effort = {basic(effort)}"]
    if compact is not None:
        lines.append(f"model_auto_compact_token_limit = {compact}")
    if ro:
        lines += [READ_ONLY_NOTE, 'sandbox_mode = "read-only"']
    lines.append(f"developer_instructions = {multiline(instructions)}")
    return "\n".join(lines) + "\n"


def render_all() -> dict[str, str]:
    """Every file plugin/codex/agents should hold, by file name, as this tool writes it."""
    files = {}
    for path in sorted(AGENTS.glob("*.md")):
        fields, body = parse(path)
        name = fields.get("name") or path.stem
        compact = int(fields["autoCompactWindow"]) if fields.get("autoCompactWindow") else None
        files[f"{name}.toml"] = render(name, fields.get("description", ""), body,
                                       f"generated from plugin/agents/{path.name}", read_only(fields), compact)
    files["explorer.toml"] = render(EXPLORER["name"], EXPLORER["description"],
                                    EXPLORER["instructions"],
                                    "generated by tools/codex_agents.py", True)
    return files


def main() -> int:
    """Write every file and remove a .toml no definition makes any more."""
    files = render_all()
    OUT.mkdir(parents=True, exist_ok=True)
    for stale in OUT.glob("*.toml"):
        if stale.name not in files:
            stale.unlink()
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} agent roles to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
