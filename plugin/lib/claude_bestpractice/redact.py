"""Secret redaction for anything this plugin persists or injects, and the credential scan.

Scope note: this is not a replacement for gitleaks on the commit path. It exists
because the plugin itself writes checkpoints and session boards, and the transcript
directory is an unencrypted leak path that `.gitignore` does not cover and key
rotation does not clean. Anything we write must already be scrubbed.

A credential is found two ways. By its published FORMAT (`_PATTERNS`): a GitHub token, an AWS
key, a private key block, a password in a URL. And as a LITERAL set under a secret's name, which
the file's own grammar says is one (`literals.read`). Under a name that is the secret itself it
is one by structure alone (`refuses`); elsewhere it is judged by its characters
(`is_credential`): a key drawn at random changes character class at nearly every other
character, and a word, a sentence, a name, a placeholder or a template does not. The thresholds
are fitted on this machine's committed writes (`tools/fit_secret_judge.py`), not chosen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import literals, testcount

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("stripe-key", re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{20,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    # The WHOLE block. Matching the BEGIN line alone redacted the one line that is not the
    # key and wrote the body and the END line into a signal file verbatim. To its END line
    # when the text has one within a key's length; otherwise the base64 that follows, which
    # is what is left of a key cut off mid-way.
    ("private-key-block", re.compile(
        r"-----BEGIN[A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
        r"(?:[\s\S]{0,16384}?-----END[A-Z ]*PRIVATE KEY(?: BLOCK)?-----|[A-Za-z0-9+/=\s]{0,16384})")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("bearer", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}")),
    # A Telegram bot's token, as @BotFather hands it out: the bot's id, a colon, 35 characters.
    ("telegram-bot-token", re.compile(r"(?<![A-Za-z0-9_])\d{8,10}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])")),
    # Connection strings leak credentials in the authority component. The scheme starts only
    # where a run of scheme characters starts: anchored on `\b` alone, every dot in `a.a.a…`
    # began a fresh scan of the rest of the run, so the time went with the SQUARE of its
    # length — a 20 KB Write took a second in the gate that scans every write, 40 KB 3.6 s.
    # The user may be EMPTY: Redis names only a password, `redis://:<password>@host`, and a
    # production one was written into a signal file whole.
    ("url-credentials", re.compile(
        r"(?<![a-z0-9+.\-])\b([a-z][a-z0-9+.\-]*)://"
        r"(?P<user>[^\s:/@]*):(?P<secret>[^\s:/@]+)@(?P<host>[^\s:/@`'\"<>]+)")),
]


# What an HTTP header carries by its name: `Authorization: Basic …`, an API key, a cookie.
# Only `Bearer` was known, so a signal quoting the headers of a failed request was written
# down with the credential in it. Scrubbed and never refused: read by the header's name,
# a value has no shape of its own to be told from prose by, and one word too many taken
# out of a note costs nothing where a refused write costs the turn. A value is taken when
# a scheme names it or it carries a digit, and never when it is a template — `${TOKEN}`.
# The digit is looked for within a bounded stretch: unbounded, every `cookie:` in a line of
# them scanned to the end of the line, and the time went with the square of its length.
_HEADER_CREDENTIAL = re.compile(
    r"(?i)\b(?P<name>(?:proxy-)?authorization|x-api-key|api-key|x-auth-token|set-cookie|cookie)"
    r"(?P<sep>[\"']?[ \t]*[:=][ \t]*[\"']?)"
    r"(?P<value>(?:(?:basic|bearer|token|digest)[ \t]+[^\s\"'$<{]{6,}|[^\"'$<{\r\n]{0,1024}\d)"
    r"[^\r\n\"']*)"
)

REDACTED = "[REDACTED]"

# --- a literal judged by its characters --------------------------------------------------------

# A name that says what it holds: a secret, a password, a token, an API or private key, a
# credential. Read on the name a literal is set under (`literals.read`). What is only scrubbed is
# read under more names (`_SCRUBBED_NAME`), since a word too many taken out of a note costs
# nothing where a refused write costs the turn: `PASS`, `PWD`, `KEY` and `DSN` name a sort key
# and a working directory as often as a secret.
_SECRET_NAME = re.compile(r"(?i)SECRET|PASSWORD|PASSWD|TOKEN|APIKEY|API_KEY|PRIVATE_KEY|CREDENTIAL")
_SCRUBBED_NAME = re.compile(r"(?i)PASS|PWD|SECRET|TOKEN|KEY|DSN|PRIVATE|CREDENTIAL")
# And one that ENDS in it is that thing itself: `DB_PASSWORD`, `secretKey`, `next_page_token`.
# Ending in another word, it names something about one: `token_type`, `password_mismatch`,
# `max_tokens`, `TOKEN_URL`, `ascApiKeyId`, `yookassa_token_env`.
_IS_ONE = re.compile(r"(?i)(?:secret|pass(?:word|wd)?|pwd|token|key|dsn|credentials?)[\"'`]?$")

# A run of one class of character as an identifier is read into words: a word in lower case,
# Capitalised or in capitals, a number, punctuation, a space.
_RUN = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[0-9]+|[^A-Za-z0-9\s]+|\s+")
# Wrapped whole in a bracket: a template to fill in (`<your-key>`, `{{ token }}`, `[REDACTED]`).
_TEMPLATE = re.compile(r"^(?:<[^<>]*>|\{.*\}|\[[^\[\]]*\]|\([^()]*\))$", re.S)


@dataclass(frozen=True)
class Thresholds:
    """What `is_credential` asks of a value. FITTED, not chosen: `tools/fit_secret_judge.py`
    measures them on this machine's sessions' committed writes against generated keys."""

    min_length: int
    under_its_name: int
    anywhere: int
    digit_changes: int


# Fitted 2026-11-30 on 2,700 committed Writes and Edits of 14 days on this machine (8,047 literals,
# 39 of them under a secret's name) against 3,011 generated keys and the audit's 11 misses: recall
# 0.997 under a secret's own name and 0.977 in doubt; none of the 39 refused; 141 of the 8,047
# (1.75%) taken where in doubt, nearly all of them digests and ids, random by construction.
# Measured again the same day on 2,826 writes (8,218 literals, 40 named): the same recall, none of
# the 40 refused, 141 in doubt; the grid then put `digit_changes` at 12, for 0.0003 more recall
# and 21 more refused in doubt, and it is left at 14.
FITTED = Thresholds(min_length=8, under_its_name=1, anywhere=3, digit_changes=14)


def switches(value: str) -> int:
    """How often `value` changes class where words do not: a letter beside a digit, or a run of
    one or two letters beside another run of letters (`Xk9pQ2`: `Xk|9|p|Q|2`). A word, a
    sentence, a name in snake or camel case, a path or an address changes at none or few of its
    characters, and a key drawn at random at about every other one."""
    runs = _RUN.findall(value)
    return sum(1 for left, right in zip(runs, runs[1:]) if _changes(left, right))


def _changes(left: str, right: str) -> bool:
    if left[0].isalpha() and right[0].isalpha():
        return len(left) <= 2 or len(right) <= 2
    return left[0].isdigit() and right[0].isalpha() or left[0].isalpha() and right[0].isdigit()


def digit_changes(value: str) -> int:
    """How many neighbouring digits differ: a number's evidence of having been drawn at random."""
    return sum(1 for left, right in zip(value, value[1:])
               if left.isdigit() and right.isdigit() and left != right)


def is_credential(name: str, value: str, certain: bool = True,
                  fitted: Thresholds = FITTED) -> bool:
    """Whether `value`, set under `name`, is a credential by its characters (the name is the
    caller's to have read as a secret's).

    Keys and passwords are printable ASCII, as the headers and variables that carry them are, and
    a template to fill in is none. A number is one when its digits change as a random draw's do.
    Otherwise the evidence is `switches`: one is enough under a name that is the thing itself
    when the grammar says the value is a literal, and more where either is in doubt."""
    value = value.strip()
    if len(value) < fitted.min_length or not value.isascii() or not value.isprintable():
        return False
    if _TEMPLATE.match(value):
        return False
    if not any(char.isalpha() for char in value):
        return digit_changes(value) >= fitted.digit_changes
    needed = fitted.under_its_name if certain and _IS_ONE.search(name) else fitted.anywhere
    return switches(value) >= needed


# A development default is not a secret: `postgres://app:app@localhost/app` has nothing to leak
# and nothing to rotate (#75). The host must be local AND the user must equal the password: a real
# credential that happens to point at localhost still has a distinct password. Any other password
# in a URL is judged as a literal set under a password's own name is (`refuses`).
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "host.docker.internal", "db", "postgres"}


def _is_local_default(user: str, secret: str, host: str, kept_out: bool = False) -> bool:
    """A URL's password with nothing to leak: a development default, or no credential at all."""
    if host.lower() in _LOCAL_HOSTS and user == secret:
        return True
    written = literals.Literal("password", literals.substituted(secret), 0, 0,
                               env_default="$" in secret)
    return not refuses(written, kept_out)


# A template to copy by the suffix every ecosystem names one with: `.env.example`,
# `config.example.yaml`, `settings.py.dist`, `app.sample.json`, `compose.template.yml`.
_TEMPLATE_FILE = re.compile(r"(?i)\.(?:example|sample|template|dist)(?:\.|$)")
# A word of a name or a value: `DB_PASSWORD` is db and password, `your-api-key-here` four.
_WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")


def kept_out(path: str | None) -> bool:
    """Whether the file at `path` holds stand-ins by what it is: a test's (`testcount`'s
    classifier, which card 0047 makes the one), or a template to copy."""
    if not path:
        return False
    posix = str(path).replace("\\", "/")
    return testcount.is_test_file(posix) or bool(_TEMPLATE_FILE.search(posix.rsplit("/", 1)[-1]))


def refuses(literal: "literals.Literal", in_a_stand_in: bool = False) -> bool:
    """Whether a literal set under a secret's name is a credential.

    Under a name that ends in what it holds (`DB_PASSWORD`), where the file's own grammar says
    the value is a literal, in a file a commit carries, it is one whatever its characters: a password a
    person chose (`postgres`, a passphrase) reads as words, as a placeholder does, and only
    structure tells them apart. So it is passed only where structure says so: the file is a
    test's or a template (`kept_out`), the value is what an environment lookup falls back to,
    or it is a placeholder by its shape (`_a_placeholder`). There, under every other name, and in
    text of no known grammar, where even being a literal is a guess, its characters judge it (`is_credential`), at the fitted
    thresholds: a drawn default and a drawn fixture are still keys. A number is judged by its
    digits everywhere: no quantity under `loss_per_token` is a key.
    """
    value = literal.value.strip()
    if _a_placeholder(literal.name, value):
        return False
    held = literal.known and literal.certain and _IS_ONE.search(literal.name) and \
        any(char.isalpha() for char in value)
    if held and not (in_a_stand_in or literal.env_default):
        return len(value) >= FITTED.min_length and value.isascii() and value.isprintable()
    return is_credential(literal.name, value, literal.certain)


def _a_placeholder(name: str, value: str) -> bool:
    """A value that stands for one by its shape: nothing, one character over and over
    (`xxxx`, `****`, `0000`), a template in brackets, or the words of its own name with no
    drawn part (`your-api-key-here` under `API_KEY`, `postgres` under `POSTGRES_PASSWORD`)."""
    if not value or len({char for char in value if char.isalnum()} or set(value)) == 1:
        return True
    if _TEMPLATE.match(value):
        return True
    own = {word.lower() for word in _WORD.findall(name)}
    return bool(own & {word.lower() for word in _WORD.findall(value)}) and switches(value) == 0


def credentials(text: str, path: str | None = None, names: re.Pattern[str] = _SECRET_NAME) -> list:
    """Each literal of `text` set under one of `names` that `refuses` takes, read by the grammar
    of `path`; and inside every literal, what it sets in turn (`?token=…` in an address,
    `password=…` in a connection string), read as text."""
    stand_in = kept_out(path)
    found = []
    for literal in literals.read(text or "", path):
        if names.search(literal.name) and refuses(literal, stand_in):
            found.append(literal)
        if literal.certain and "=" in literal.value:
            found += [_at(literal, inner) for inner in literals.read(literal.value)
                      if names.search(inner.name) and refuses(inner, stand_in)]
    return found


def _at(outer: "literals.Literal", inner: "literals.Literal") -> "literals.Literal":
    """`inner`, read inside `outer`'s value, placed where `outer` is."""
    return literals.Literal(inner.name, inner.value, outer.start, outer.end, inner.certain,
                            inner.env_default or outer.env_default, inner.known)


def _scrub_url_user(match: "re.Match") -> str:
    user = match.group("user")
    if REDACTED in user or not is_credential("", user, certain=False):
        return match.group(0)
    return f"{match.group('scheme')}://{REDACTED}@{match.group('host')}"


def _scrub_url_credentials(match: "re.Match") -> str:
    if _is_local_default(match.group("user"), match.group("secret"), match.group("host")):
        return match.group(0)
    return f"{match.group(1)}://{REDACTED}@{match.group('host')}"


def _scrub_header(match: "re.Match") -> str:
    return f"{match.group('name')}{match.group('sep')}{REDACTED}"


def _scrub_password_word(match: "re.Match") -> str:
    if not is_credential(match.group("name"), match.group("value"), certain=False):
        return match.group(0)
    return f"{match.group('name')}{match.group('sep')}{REDACTED}"


# Scrubbed and never refused, as a header is: a founder's message is kept whole for 14 days and
# put in every writer's brief (decision 0119), and pastes of `.env` files and chat came back with
# a Sentry DSN's key and a password after its Russian name in them:
# - the user part of a URL with no password, `https://<key>@o1.ingest.sentry.io/1`;
# - the word for a password, then a separator or a space, then a value: "password Zq8v…".
_URL_USER = re.compile(r"(?<![a-z0-9+.\-])\b(?P<scheme>[a-z][a-z0-9+.\-]*)://"
                       r"(?P<user>[^\s:/@]+)@(?P<host>[^\s:/@]+)")
_PASSWORD_WORD = re.compile(
    r"(?i)(?<![\w-])(?P<name>password|passwd|\u043f\u0430\u0440\u043e\u043b\u044c)"
    r"(?P<sep>[ \t]*[:=][ \t]*|[ \t]+)(?P<quote>[\"'`]?)(?P<value>[^\s\"'`,;]{6,})"
)
_SCRUBBED_ONLY = ((_HEADER_CREDENTIAL, _scrub_header), (_URL_USER, _scrub_url_user),
                  (_PASSWORD_WORD, _scrub_password_word))


def scrub(text: str) -> str:
    """Return `text` with anything that reads as a credential replaced: every format `find`
    refuses, each literal under a secret's name (more names than `find` reads), then the
    shapes only scrubbed (`_SCRUBBED_ONLY`)."""
    if not text:
        return text
    out = text
    for name, pattern in _PATTERNS:
        out = pattern.sub(_scrub_url_credentials if name == "url-credentials" else REDACTED, out)
    reached = len(out)
    for literal in sorted(credentials(out, None, _SCRUBBED_NAME), key=lambda lit: -lit.start):
        if literal.end <= reached and REDACTED not in out[literal.start:literal.end]:
            out = out[:literal.start] + REDACTED + out[literal.end:]
            reached = literal.start
    for pattern, replace in _SCRUBBED_ONLY:
        out = pattern.sub(replace, out)
    return out


def _refused(text: str, path: str | None):
    """(detector, offset, secret) for every format matched and every credential literal.
    Skipped rather than stopped at: one development default early in a file must not end the
    scan before a real credential."""
    for name, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            if name != "url-credentials":
                yield name, match.start(), match.group(0)
            elif not _is_local_default(match.group("user"), match.group("secret"), match.group("host"),
                                       kept_out(path)):
                yield name, match.start(), match.group("secret")
    for literal in credentials(text, path):
        yield "assigned-secret", literal.start, literal.value


def find(text: str, path: str | None = None) -> list[str]:
    """Names of the detectors that fired on `text`, read as the file at `path` would be (as text
    of no known grammar with none). Used by gates that must refuse a write."""
    return sorted({name for name, _, _ in _refused(text or "", path)})


def contains_secret(text: str) -> bool:
    return bool(find(text))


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
    for name, start, secret in _refused(text, path):
        number = text.count("\n", 0, start) + 1
        if (number, name) not in found:
            found[(number, name)] = _excerpt(lines[number - 1], secret)
    return [(name, number, excerpt) for (number, name), excerpt in sorted(found.items())]


def _excerpt(line: str, secret: str) -> str:
    """`line` scrubbed, and `secret` taken out of it besides where scrubbing did not reach it."""
    shown = scrub(line.rstrip("\r"))
    for piece in secret.split("\n"):
        if len(piece.strip()) >= 4 and piece.strip() in shown:
            shown = shown.replace(piece.strip(), REDACTED)
    return shown.strip()[:120]
