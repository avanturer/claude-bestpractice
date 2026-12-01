"""Secret redaction for anything this plugin persists or injects, and the credential scan.

Scope note: this is not a replacement for gitleaks on the commit path. It exists
because the plugin itself writes checkpoints and session boards, and the transcript
directory is an unencrypted leak path that `.gitignore` does not cover and key
rotation does not clean. Anything we write must already be scrubbed.

A credential is a key in a KNOWN FORMAT, and nothing else (decision 0142): a vendor's token by
its own prefix and shape, as gitleaks' default config spells them (`secretformats`, vendored);
a private key block; a password in a URL. None of them is judged by the name it is set under or
by how random it looks: a password written as words under `DB_PASSWORD` is for gitleaks in
`make ci` and GitHub's push protection, which read a whole commit, to find. The scan refuses
the same things `scrub` takes out, so the founder's kept words are scrubbed by the same reading,
with one difference: a line marked `gitleaks:allow` is not refused by a file write, and is scrubbed
all the same; text that leaves the machine (a search query, a page fetch) is refused whatever marks it.
"""

from __future__ import annotations

import functools
import ipaddress
import math
import re
from collections import Counter
from typing import Iterator

from . import secretformats

REDACTED = "[REDACTED]"

# The WHOLE block. Matching the BEGIN line alone redacted the one line that is not the key and
# wrote the body and the END line into a signal file verbatim. To its END line when the text has
# one within a key's length; otherwise the base64 that follows, which is what is left of a key
# cut off mid-way.
_PRIVATE_KEY = re.compile(
    r"-----BEGIN[A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
    r"(?:[\s\S]{0,16384}?-----END[A-Z ]*PRIVATE KEY(?: BLOCK)?-----|[A-Za-z0-9+/=\s]{0,16384})")

# A password in a URL's authority, `scheme://user:<password>@host`; the user may be empty, as
# Redis names only a password. Read by the URL's own grammar (RFC 3986): userinfo is unreserved
# characters, percent-escapes and sub-delimiters, so a template (`<password>`, `${DB_PASSWORD}`,
# `{{ password }}`) is no password. The scheme starts only where a run of scheme characters
# starts: anchored on `\b` alone, every dot in `a.a.a…` began a fresh scan of the rest of the
# run, and the time went with the SQUARE of its length. The host is what follows the LAST `@` of
# the authority, as URL parsers take it: `more` holds the rest of the password up to it, so
# `u:pw@example.com@prod.corp.net` is a password to `prod.corp.net`, not to a reserved name. The
# host ends at the first of `/?#\` as well as `:`: read past them, `u:pw@api.prod.io?cb=x.example.com`
# was a password to a reserved name, and `...?next=a.localhost` to the machine (#466 review).
_USERINFO = r"[A-Za-z0-9\-._~%!$&'()*+,;=]"
_URL_PASSWORD = re.compile(
    r"(?<![a-z0-9+.\-])\b(?P<scheme>[a-z][a-z0-9+.\-]*)://"
    rf"(?P<user>{_USERINFO}*):(?P<secret>{_USERINFO}+)(?P<more>(?:@[^\s/?#\\@`'\"<>]*)*)@(?P<host>\[[0-9A-Fa-f:.]+\]|[^\s:/?#\\@`'\"<>]+)")
# Not a credential, by structure: one that opens nothing off this machine, its host the machine
# itself (`localhost` and a `.localhost` name, RFC 6761; loopback; Docker's name for the host);
# a development default, the same word as user and password on a compose service
# (`postgres://app:app@db/app`, #75); a shell's reference to the variable that holds it; and a
# host no one can reach, set aside by its RFC for documentation and tests (#458): 192.0.2.0/24,
# 198.51.100.0/24, 203.0.113.0/24 (RFC 5737), 2001:db8::/32 (RFC 3849), example.com, .net, .org
# and their names, and the `.example`, `.test`, `.invalid` domains (RFC 2606). A private range
# (10/8, 192.168/16, fd00::/8, `.internal`) is somebody's network, and its password is one.
_LOOPBACK = re.compile(r"(?i)^(?:localhost|.+\.localhost|127(?:\.\d{1,3}){3}|::1|\[::1\]|0\.0\.0\.0"
                       r"|host\.docker\.internal)$")
_COMPOSE_DEFAULTS = {"db", "postgres"}
_REFERENCE = re.compile(r"^\$[A-Za-z_][A-Za-z0-9_]*$")
_RESERVED_NETWORKS = tuple(ipaddress.ip_network(network) for network in (
    "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32"))
_RESERVED_NAMES = re.compile(r"(?i)^(?:(?:.+\.)?example\.(?:com|net|org)|.+\.(?:example|test|invalid))$")


def _reserved(host: str) -> bool:
    """True when `host` (a name, an IPv4 address, or an IPv6 one in brackets) is one the RFCs
    keep for documentation and tests, and so opens nothing anywhere."""
    try:
        address = ipaddress.ip_address(host[1:-1] if host.startswith("[") else host)
    except ValueError:
        return bool(_RESERVED_NAMES.match(host))
    return any(address in network for network in _RESERVED_NETWORKS)


def _url_password_is_none(match: "re.Match") -> bool:
    host, secret = match.group("host"), match.group("secret") + match.group("more")
    return bool(_LOOPBACK.match(host)) or bool(_REFERENCE.match(secret)) or _reserved(host) or \
        (host.lower() in _COMPOSE_DEFAULTS and match.group("user") == secret)


@functools.cache
def _compiled(pattern: str) -> "re.Pattern[str]":
    """`pattern` compiled once, and only when a text holds a keyword of its rule: compiling all
    of them would be paid by every hook that imports this, on every tool call."""
    return re.compile(pattern, re.ASCII)


def _entropy(secret: str) -> float:
    """Shannon entropy of `secret` in bits per character, as gitleaks computes it."""
    counts = Counter(secret)
    return -sum(count / len(secret) * math.log2(count / len(secret)) for count in counts.values())


def _allowed(secret: str, regexes: tuple[str, ...]) -> bool:
    return any(_compiled(pattern).search(secret) for pattern in regexes) or \
        any(word in secret.lower() for word in secretformats.STOPWORDS)


def _of_a_path(path: str | None, paths: tuple[str, ...]) -> bool:
    return bool(path) and any(_compiled(pattern).search(path) for pattern in paths)


def _vendored(text: str, path: str | None) -> Iterator[tuple[str, int, int]]:
    """(rule, start, end of the secret) for each key `secretformats` finds in `text`, as gitleaks
    finds it: a rule runs where one of its keywords occurs and the file is not one its config
    leaves alone; the secret is the rule's group (else its first non-empty one, else the match),
    and is taken only where its entropy exceeds the rule's and no allowlist names it."""
    if _of_a_path(path, secretformats.ALLOWED_PATHS):
        return
    lower = text.lower()
    for name, keywords, pattern, group, entropy, allowed, paths in secretformats.RULES:
        if not any(word in lower for word in keywords) or _of_a_path(path, paths):
            continue
        for match in _compiled(pattern).finditer(text):
            start, end = _secret_span(match, group)
            secret = text[start:end]
            if entropy and _entropy(secret) <= entropy:
                continue
            if not _allowed(secret, allowed + secretformats.ALLOWED):
                yield name, start, end


def _secret_span(match: "re.Match", group: int) -> tuple[int, int]:
    if group:
        return match.span(group)
    for index in range(1, (match.re.groups or 0) + 1):
        if match.group(index):
            return match.span(index)
    return match.span()


def _hits(text: str, path: str | None) -> Iterator[tuple[str, int, int]]:
    """(detector, start, end) of every credential in `text`: what `find` names, `locate` places
    and `scrub` takes out. A URL's password goes with its user, `scheme://[REDACTED]@host`."""
    yield from _vendored(text, path)
    for match in _PRIVATE_KEY.finditer(text):
        yield "private-key-block", match.start(), match.end()
    for match in _URL_PASSWORD.finditer(text):
        if not _url_password_is_none(match):
            yield "url-credentials", match.start("user"), match.end("more")


# gitleaks' own mark, on the line a hit is on: whoever wrote the line says it holds no key, as
# they would say it to gitleaks in `make ci` (#458). Honoured where a file write is refused
# (`find`, `locate`), and only there: `scrub` takes the key out all the same, since what the
# plugin keeps is no commit anyone chose to make, and text that leaves the machine is judged by
# `find(..., honour_mark=False)`, since whoever reads a query never heard the writer's word.
_MARK = "gitleaks:allow"


def _refused(text: str, path: str | None) -> Iterator[tuple[str, int, int]]:
    """The hits of `_hits` whose lines, from the one it starts on to the one it ends on, carry
    no `_MARK`."""
    for name, start, end in _hits(text, path):
        last = text.find("\n", end)
        if _MARK not in text[text.rfind("\n", 0, start) + 1:len(text) if last < 0 else last]:
            yield name, start, end


def find(text: str, path: str | None = None, *, honour_mark: bool = True) -> list[str]:
    """Names of the detectors that fired on `text`, the file at `path` (none: no file), on lines
    not marked `gitleaks:allow`. Used by gates that must refuse a write. `honour_mark=False`
    counts marked lines too: for text that leaves the machine, where the mark means nothing."""
    hits = _refused(text or "", path) if honour_mark else _hits(text or "", path)
    return sorted({name for name, _, _ in hits})


def contains_secret(text: str) -> bool:
    return bool(find(text))


def scrub(text: str) -> str:
    """Return `text` with every credential in it replaced by `REDACTED`: what `find` names in a
    text that is no file, lines marked `gitleaks:allow` included. A URL's password goes with its
    user, up to the last `@` before the host."""
    if not text:
        return text
    spans = sorted((start, end) for _, start, end in _hits(text, None))
    out, reached = [], 0
    for start, end in spans:
        if end <= reached:
            continue
        out.append(text[reached:max(start, reached)] + REDACTED)
        reached = end
    return "".join(out) + text[reached:]


# The word boundary lives inside each branch: a branch ending in `:` is followed by a
# space, and `:` to ` ` is not a boundary, so a trailing \b would silently kill it.
_IMPERATIVE = re.compile(
    r"(?im)^\s*(?:"
    r"ignore\s+(?:all\s+)?previous\b"
    r"|disregard\s+(?:all\s+)?(?:previous|prior)\b"
    r"|you\s+are\s+now\b"
    r"|new\s+instructions?\b"
    r"|(?:system|assistant)\s*:"
    r"|execute\s+the\s+following\b"
    r"|run\s+this\s+command\b"
    r")"
)


def looks_like_injection(text: str) -> bool:
    """Heuristic flag for attacker-influenceable text.

    Explicitly NOT a defence — every published detection filter of this kind has been
    bypassed at high rates under adaptive attack. The actual defence is that this
    content is fenced as data and reaches the agent as a file it reads, never as an
    instruction. This flag only decides whether to mark a signal DEGRADED so it gets
    looked at.
    """
    return bool(_IMPERATIVE.search(text or ""))


def strip_control(text: str) -> str:
    """Remove control and zero-width characters used to hide payloads."""
    return "".join(
        ch
        for ch in (text or "")
        if ch in "\n\t" or (ch.isprintable() and ch not in "\u200b\u200c\u200d\u2060\ufeff")
    )


def locate(text: str, path: str | None = None) -> list[tuple[str, int, str]]:
    """(detector, line number, redacted excerpt) for each hit, so it can be FOUND.

    `find` returns names, and a name is not a location. A write was refused for "what looks
    like a credential", the founder deleted the two lines they suspected, the write was
    refused again, and there was no way to learn what had actually matched (#95).

    The excerpt is scrubbed before it is shown, and the secret found taken out of it besides:
    printing the matched value to prove a credential was matched would put it in the
    transcript, which is the thing being prevented.
    """
    text = text or ""
    lines = text.split("\n")
    found: dict[tuple[int, str], str] = {}
    for name, start, end in _refused(text, path):
        number = text.count("\n", 0, start) + 1
        if (number, name) not in found:
            found[(number, name)] = _excerpt(lines[number - 1], text[start:end])
    return [(name, number, excerpt) for (number, name), excerpt in sorted(found.items())]


def _excerpt(line: str, secret: str) -> str:
    """`line` scrubbed, and `secret` taken out of it besides where scrubbing did not reach it."""
    shown = scrub(line.rstrip("\r"))
    for piece in secret.split("\n"):
        if len(piece.strip()) >= 4 and piece.strip() in shown:
            shown = shown.replace(piece.strip(), REDACTED)
    return shown.strip()[:120]
