"""What a project's manifests say it depends on, read by each manifest's own grammar.

The stage probe asked whether a payment SDK's name appeared anywhere in the raw text of
`package.json`, so `pinstripe-css` described as "not paypal-related" was a payment dependency,
and the ratchet then held the repository at revenue for good. A dependency is a NAME in the
place its manifest lists dependencies: `dependencies` and `devDependencies` of `package.json`
(JSON), `[project] dependencies` and `[tool.poetry.dependencies]` of `pyproject.toml` and the
dependency tables of `Cargo.toml` (TOML, by `tomllib` where Python has it), a requirement line
of `requirements*.txt` (PEP 508's name), a `require` of `go.mod`, a `gem` of a `Gemfile`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.9 and 3.10, the floor this plugin runs on
    tomllib = None  # type: ignore[assignment]

# A manifest is read up to this much: one of megabytes is somebody's data, not a manifest.
_READ_AT_MOST = 400_000


def canonical(name: str) -> str:
    """A package name as its registry compares it: in any case, and with runs of `-`, `_` and
    `.` folded (PEP 503) where it is a bare name rather than a path (`@scope/name`, a Go
    module), whose dots are a domain's."""
    name = name.strip().lower()
    return name if "/" in name else re.sub(r"[-_.]+", "-", name)


def owner(name: str) -> str:
    """The namespace only its owner can publish into, or "": an npm scope (`@stripe/stripe-js`
    is `stripe`'s) or the account a Go module lives under (`github.com/stripe/stripe-go/v76`)."""
    if name.startswith("@") and "/" in name:
        return name[1:].split("/", 1)[0]
    parts = name.split("/")
    return parts[1] if len(parts) >= 3 and "." in parts[0] else ""


def dependencies(where: Path) -> dict[str, str]:
    """Every dependency the manifests directly in `where` name, canonical, each with the
    manifest that names it."""
    found: dict[str, str] = {}
    for path in sorted(where.glob("requirements*.txt")) + [
            where / name for name in sorted(_READERS) if name != "requirements.txt"]:
        if not path.is_file():
            continue
        read = _READERS.get(path.name, _READERS["requirements.txt"])
        for name in read(_text(path)):
            found.setdefault(canonical(name), path.name)
    return found


def _text(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.read(_READ_AT_MOST)
    except OSError:
        return ""


def package_json(text: str) -> list[str]:
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []
    return [name for field in ("dependencies", "devDependencies")
            if isinstance(data.get(field), dict) for name in data[field]]


def _table(doc: dict, *keys: str):
    for key in keys:
        doc = doc.get(key) if isinstance(doc, dict) else None
    return doc


def pyproject(text: str) -> list[str]:
    doc = toml(text)
    listed = _table(doc, "project", "dependencies")
    names = [requirement_name(line) for line in listed if isinstance(line, str)] \
        if isinstance(listed, list) else []
    poetry = _table(doc, "tool", "poetry", "dependencies")
    names += list(poetry) if isinstance(poetry, dict) else []
    return [name for name in names if name]


_CARGO_TABLES = ("dependencies", "dev-dependencies", "build-dependencies")


def cargo(text: str) -> list[str]:
    doc = toml(text)
    tables = [doc.get(name) for name in _CARGO_TABLES]
    targets = doc.get("target")
    if isinstance(targets, dict):
        tables += [target.get(name) for target in targets.values() if isinstance(target, dict)
                   for name in _CARGO_TABLES]
    return [str(spec["package"]) if isinstance(spec, dict) and isinstance(spec.get("package"), str)
            else name
            for table in tables if isinstance(table, dict) for name, spec in table.items()]


# PEP 508: a name is letters and digits, with `.`, `_` and `-` inside it. What may follow it is
# whitespace, extras, a version, a marker or `@ url`; anything else (`https:`, `./pkg`) is a
# line that names no package.
_REQUIREMENT = re.compile(r"\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*(?=$|[\[(<>=!~;@,])")


def requirement_name(line: str) -> str:
    match = _REQUIREMENT.match(line)
    return match.group(1) if match else ""


def requirements(text: str) -> list[str]:
    """The packages a pip requirements file names. An option line (`-r`, `-e`, `--hash`) names
    none, `#` at the start of a line or after whitespace begins a comment, and a line ending in
    `\\` goes on with the next, as pip reads it."""
    names = []
    for line in re.sub(r"\\\r?\n", "", text).splitlines():
        line = re.sub(r"(?:^|\s)#.*", "", line).strip()
        if line and not line.startswith("-"):
            names.append(requirement_name(line))
    return [name for name in names if name]


_GO_COMMENT = re.compile(r"//.*")
_GO_MAJOR = re.compile(r"/v[0-9]+$")


def go_mod(text: str) -> list[str]:
    """The modules `require` names, on its own line or in a `require ( … )` block, each without
    its major version suffix (`/v76`): Go's import versioning, which keeps one module one name."""
    names, block = [], False
    for line in text.splitlines():
        words = _GO_COMMENT.sub("", line).split()
        if not words:
            continue
        if block:
            block = words != [")"]
            names += [words[0].strip('"`')] if block else []
        elif words[0] == "require":
            block = words[1:] == ["("]
            names += [words[1].strip('"`')] if len(words) >= 3 else []
    return [_GO_MAJOR.sub("", name) for name in names]


_GEM = re.compile(r"""^\s*gem\s*\(?\s*(["'])([^"'\s]+)\1""", re.M)


def gemfile(text: str) -> list[str]:
    return [match.group(2) for match in _GEM.finditer(text)]


_READERS = {
    "package.json": package_json,
    "pyproject.toml": pyproject,
    "Cargo.toml": cargo,
    "requirements.txt": requirements,
    "go.mod": go_mod,
    "Gemfile": gemfile,
}


def reader(name: str):
    """The reader of the manifest called `name`, which lists its dependencies' names; None for a
    file that is no manifest. Every `requirements*.txt` is a pip requirements file."""
    if name.startswith("requirements") and name.endswith(".txt"):
        return requirements
    return _READERS.get(name)


def toml(text: str) -> dict:
    """A TOML document as a dict, {} where it is not one. `tomllib` where Python has it; below
    3.11, `_Toml`, which reads the same grammar and is held to `tomllib` by the tests."""
    try:
        return tomllib.loads(text) if tomllib is not None else _Toml(text).document()
    except (ValueError, IndexError):
        return {}


_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}
# A value that is neither a string, an array nor a table: a number, a boolean or a date, whose
# own types nothing here reads. A date may hold one space before its time.
_SCALAR = re.compile(r"\d{4}-\d{2}-\d{2}[ Tt]\d{2}:\d{2}[^\s,\]}#]*|[^\s,\]}#]+")


class _Toml:
    """TOML 1.0 without its scalar types, for the Pythons that have no `tomllib`."""

    def __init__(self, text: str) -> None:
        self.s, self.i = text.replace("\r\n", "\n"), 0

    def document(self) -> dict:
        root: dict = {}
        table = root
        while self._blank_lines() < len(self.s):
            if self.s.startswith("[[", self.i):
                self.i += 2
                keys = self._key()
                self._expect("]]")
                table = {}
                self._descend(root, keys[:-1]).setdefault(keys[-1], []).append(table)
            elif self.s[self.i] == "[":
                self.i += 1
                keys = self._key()
                self._expect("]")
                table = self._descend(root, keys)
            else:
                self._pair(table)
            self._end_of_line()
        return root

    def _pair(self, table: dict) -> None:
        keys = self._key()
        self._expect("=")
        self._descend(table, keys[:-1])[keys[-1]] = self._value()

    @staticmethod
    def _descend(table: dict, keys: list[str]) -> dict:
        for key in keys:
            table = table.setdefault(key, {})
            table = table[-1] if isinstance(table, list) else table
            if not isinstance(table, dict):
                raise ValueError(f"{key} is not a table")
        return table

    def _spaces(self) -> None:
        while self.i < len(self.s) and self.s[self.i] in " \t":
            self.i += 1

    def _blank_lines(self) -> int:
        """Past whitespace, newlines and comments; where that leaves the reader."""
        while True:
            self._spaces()
            if self.s.startswith("#", self.i):
                end = self.s.find("\n", self.i)
                self.i = len(self.s) if end < 0 else end
            if not self.s.startswith("\n", self.i):
                return self.i
            self.i += 1

    def _end_of_line(self) -> None:
        self._spaces()
        if self.s.startswith("#", self.i):
            end = self.s.find("\n", self.i)
            self.i = len(self.s) if end < 0 else end
        if self.i < len(self.s) and self.s[self.i] != "\n":
            raise ValueError(f"unexpected {self.s[self.i]!r} at {self.i}")

    def _expect(self, token: str) -> None:
        self._spaces()
        if not self.s.startswith(token, self.i):
            raise ValueError(f"expected {token!r} at {self.i}")
        self.i += len(token)

    def _key(self) -> list[str]:
        keys = []
        while True:
            self._spaces()
            keys.append(self._simple_key())
            self._spaces()
            if not self.s.startswith(".", self.i):
                return keys
            self.i += 1

    def _simple_key(self) -> str:
        if self.s.startswith('"', self.i):
            return self._basic()
        if self.s.startswith("'", self.i):
            return self._literal()
        match = _BARE_KEY.match(self.s, self.i)
        if not match:
            raise ValueError(f"no key at {self.i}")
        self.i = match.end()
        return match.group()

    def _value(self):
        self._spaces()
        for opening, read in (('"""', self._multiline_basic), ("'''", self._multiline_literal),
                              ('"', self._basic), ("'", self._literal),
                              ("[", self._array), ("{", self._inline_table)):
            if self.s.startswith(opening, self.i):
                return read()
        match = _SCALAR.match(self.s, self.i)
        if not match:
            raise ValueError(f"no value at {self.i}")
        self.i = match.end()
        return match.group()

    def _array(self) -> list:
        self.i += 1
        items = []
        while self._blank_lines() < len(self.s) and self.s[self.i] != "]":
            items.append(self._value())
            self._blank_lines()
            if self.s[self.i] == ",":
                self.i += 1
            elif self.s[self.i] != "]":
                raise ValueError(f"expected , or ] at {self.i}")
        self._expect("]")
        return items

    def _inline_table(self) -> dict:
        self.i += 1
        table: dict = {}
        self._spaces()
        if self.s.startswith("}", self.i):
            self.i += 1
            return table
        while True:
            self._pair(table)
            self._spaces()
            if self.s.startswith("}", self.i):
                self.i += 1
                return table
            self._expect(",")

    def _literal(self) -> str:
        end = self.s.index("'", self.i + 1)
        text, self.i = self.s[self.i + 1:end], end + 1
        if "\n" in text:
            raise ValueError("a literal string ends at its line")
        return text

    def _multiline_literal(self) -> str:
        return self._multiline("'''", escapes=False)

    def _multiline_basic(self) -> str:
        return self._multiline('"""', escapes=True)

    def _multiline(self, quotes: str, escapes: bool) -> str:
        self.i += 3
        if self.s.startswith("\n", self.i):
            self.i += 1
        out = []
        while not self.s.startswith(quotes, self.i):
            if escapes and self.s[self.i] == "\\":
                out.append(self._escape(multiline=True))
            else:
                out.append(self.s[self.i])
                self.i += 1
        run = len(self.s[self.i:]) - len(self.s[self.i:].lstrip(quotes[0]))
        out.append(quotes[0] * min(run - 3, 2))
        self.i += min(run, 5)
        return "".join(out)

    def _basic(self) -> str:
        self.i += 1
        out = []
        while self.s[self.i] != '"':
            if self.s[self.i] == "\n":
                raise ValueError("a basic string ends at its line")
            if self.s[self.i] == "\\":
                out.append(self._escape(multiline=False))
            else:
                out.append(self.s[self.i])
                self.i += 1
        self.i += 1
        return "".join(out)

    def _escape(self, multiline: bool) -> str:
        """The character an escape stands for, the reader past it. In a multi-line string a
        backslash ending its line takes the whitespace and newlines after it too."""
        code = self.s[self.i + 1]
        if multiline and code in " \t\n":
            after = self.i + 1
            while self.s[after] in " \t":
                after += 1
            if self.s[after] != "\n":
                raise ValueError("a backslash before spaces has to end its line")
            while after < len(self.s) and self.s[after] in " \t\n":
                after += 1
            self.i = after
            return ""
        if code in _ESCAPES:
            self.i += 2
            return _ESCAPES[code]
        width = {"u": 4, "U": 8}.get(code)
        if width is None:
            raise ValueError(f"no escape \\{code}")
        digits = self.s[self.i + 2:self.i + 2 + width]
        self.i += 2 + width
        return chr(int(digits, 16))
