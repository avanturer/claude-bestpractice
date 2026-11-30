#!/usr/bin/env python3
"""Make `plugin/lib/claude_bestpractice/secretformats.py` from gitleaks' default config.

    curl -sSfLo /tmp/gitleaks.toml \
      https://raw.githubusercontent.com/gitleaks/gitleaks/<commit>/config/gitleaks.toml
    curl -sSfLo /tmp/gitleaks.LICENSE https://raw.githubusercontent.com/gitleaks/gitleaks/<commit>/LICENSE
    python3 tools/vendor_gitleaks.py /tmp/gitleaks.toml /tmp/gitleaks.LICENSE --commit <commit>

The credential scan refuses a write only for a key in a known format (decision 0142): a token's
own prefix and shape, which an ordinary project does not write by accident. gitleaks keeps those
formats for every vendor it knows, so they are taken from it rather than written here. Taken: a
rule that matches the token itself. Left out: every rule that finds a value by the NAME it is set
under (gitleaks' `generic-api-key` and the vendor rules built on a keyword and an assignment,
which `_ASSIGNED` recognises by the operator group gitleaks generates for them), and the few
in `_NOT_A_FORMAT`, each with what makes it no token format. The regexes are translated from
Go's RE2 to Python's `re` (`_python`) and every one is compiled before anything is written.
"""

from __future__ import annotations

import argparse
import re
import sys
import textwrap
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "plugin" / "lib" / "claude_bestpractice" / "secretformats.py"
UPSTREAM = "gitleaks/gitleaks"

# The operator group gitleaks' `GenerateSemiGenericRegex` puts between a keyword and its value:
# a rule holding it finds a value by the name before it, not by the value's own format.
_ASSIGNED = r"(?:=|>|:{1,3}=|\|\||:|=>|\?=|,)"
_NOT_A_FORMAT = {
    "curl-auth-header": "a header named on a curl line; its value is any shape",
    "curl-auth-user": "a user and password given to curl; any shape",
    "kubernetes-secret-yaml": "any value under a Secret's data",
    "nuget-config-password": "any value under a Password key",
    "freemius-secret-key": "a value under the name secret_key",
    "facebook-access-token": "digits, a bar and letters: no prefix of its own",
    "sourcegraph-access-token": "one alternative is any 40 hex digits, every git commit id",
    "twilio-api-key": "SK and 32 hex digits with no boundary: the tail of any word",
    "vault-service-token": "s. and 24 letters or digits: a member read in code",
    "private-key": "a private key block, cut off or whole, is redact's own private-key-block",
}


def taken(rule: dict) -> bool:
    """Whether `rule` is a token's own format, by `_ASSIGNED` and `_NOT_A_FORMAT`."""
    regex = rule.get("regex") or ""
    return bool(regex) and _ASSIGNED not in regex and rule["id"] not in _NOT_A_FORMAT


def _python(regex: str) -> str:
    r"""`regex`, written for Go's RE2, as Python's `re` reads the same: a flag group past the
    start applies to the rest of its enclosing group in RE2 and is an error in Python, so it is
    made a scoped group closed where the enclosing one closes; POSIX `[[:alnum:]]` is spelled
    out and RE2's `\z` is Python's `\Z`."""
    out = regex.replace("[[:alnum:]]", "[0-9A-Za-z]").replace("\\z", "\\Z")
    while (flag := re.compile(r"(?<=.)\(\?i\)", re.S).search(out)) is not None:
        close = _enclosing_close(out, flag.end())
        out = out[:flag.start()] + "(?i:" + out[flag.end():close] + ")" + out[close:]
    return out


def _enclosing_close(regex: str, at: int) -> int:
    """Where the group enclosing `at` closes in `regex` (its end when none does)."""
    depth, escaped, in_class = 0, False, False
    for index in range(at, len(regex)):
        char = regex[index]
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif in_class:
            in_class = char != "]"
        elif char == "[":
            in_class = True
        elif char == "(":
            depth += 1
        elif char == ")":
            if depth == 0:
                return index
            depth -= 1
    return len(regex)


def _allowed(rule: dict, key: str) -> tuple[str, ...]:
    lists = rule.get("allowlists") or ([rule["allowlist"]] if rule.get("allowlist") else [])
    return tuple(_python(value) if key == "regexes" else value
                 for entry in lists for value in entry.get(key, ()))


def rules(config: dict) -> list[tuple]:
    """(id, keywords, regex, secret group, entropy, allowed regexes, allowed paths) of each rule
    taken, every regex compiled as the scan compiles it."""
    out = []
    for rule in config["rules"]:
        if not taken(rule):
            continue
        regex = _python(rule["regex"])
        if re.search(regex, repr(regex)) or re.search(regex, regex):
            # A rule that is one fixed key (Bedrock's short-lived prefix) would read its own line
            # here as a key: its last letter goes in a class, the same language, no self-match.
            last = max(i for i, char in enumerate(regex) if char.isalnum())
            regex = f"{regex[:last]}[{regex[last]}]{regex[last + 1:]}"
        # An allowed value that is itself a key of the rule's format (gitleaks lists Google's
        # published sample keys) is dropped: a whole key in this repository is what GitHub's
        # push protection refuses, and the copy would be a leak to every other scanner.
        allowed = tuple(value for value in _allowed(rule, "regexes") if not re.search(regex, value))
        row = (rule["id"], tuple(word.lower() for word in rule.get("keywords", ())),
               regex, int(rule.get("secretGroup") or 0),
               float(rule.get("entropy") or 0), allowed, _allowed(rule, "paths"))
        for pattern in (row[2], *row[5], *row[6]):
            re.compile(pattern, re.ASCII)
        out.append(row)
    return out


def module(config: dict, licence: str, commit: str) -> str:
    """The text of `secretformats.py` for `config` at `commit`."""
    found = rules(config)
    left = sorted(rule["id"] for rule in config["rules"] if rule.get("regex") and not taken(rule))
    glob = config.get("allowlist") or {}
    about = (
        f"Made by `tools/vendor_gitleaks.py` from {UPSTREAM}@{commit}, config/gitleaks.toml: run "
        "it again to take a newer config, never edit this by hand. Each rule is gitleaks' own: its "
        "keywords (a rule is run only where one occurs), its regex translated from RE2 to Python "
        "(compiled ASCII, as RE2 reads word, digit and space classes), the group holding the "
        "secret, the entropy the secret must exceed, and its allowlist. Left out, as finding a "
        "value by its name or as no format of a token's own: " + ", ".join(left) + ".")
    lines = [
        '"""Credential formats, vendored from gitleaks\' default config: what a key of each vendor',
        "looks like, and nothing judged by the name it is set under (decision 0142).",
        "",
        *textwrap.wrap(about, 96, break_on_hyphens=False),
        "",
        "gitleaks' licence:",
        "",
        *licence.strip().splitlines(),
        '"""',
        "",
        f"UPSTREAM = {{'repo': {UPSTREAM!r}, 'path': 'config/gitleaks.toml', 'commit': {commit!r}, "
        "'license': 'MIT'}",
        "",
        "# (id, keywords, regex, secret group, entropy, allowed regexes, allowed paths)",
        "RULES = (",
        *(f"    {row!r}," for row in found),
        ")",
        "",
        f"ALLOWED = {tuple(_python(value) for value in glob.get('regexes', ()))!r}",
        f"ALLOWED_PATHS = {tuple(glob.get('paths', ()))!r}",
        f"STOPWORDS = {tuple(glob.get('stopwords', ()))!r}",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("config", type=Path, help="gitleaks.toml at the commit")
    parser.add_argument("licence", type=Path, help="gitleaks' LICENSE at the commit")
    parser.add_argument("--commit", required=True, help="the commit both were taken at")
    args = parser.parse_args()
    config = tomllib.loads(args.config.read_text(encoding="utf-8"))
    OUT.write_text(module(config, args.licence.read_text(encoding="utf-8"), args.commit),
                   encoding="utf-8")
    print(f"vendor_gitleaks: {len(rules(config))} rule(s) written to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
