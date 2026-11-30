"""Each shell model of the plugin, compared with bash itself on seeded random lines (card 0037).

Three reviews of one release each found a line the state gate let through because `shellcmd` and
`pre-tool` read it one way and bash another, and every rule written from the example was one
spelling short of the next. The one model that held, `shellcmd.can_spell`, was the one checked
against bash. So is every model here: a grammar mixing what makes shell hard (quotes,
backslashes, `$'…'`, braces, `${x}`, `$(…)`, backticks, heredocs, operators, redirections,
comments, `..` and `.`) makes the lines, bash says what it does with each, and the model must
say the same, with no known difference left.

Bash runs so that nothing it reads can act: `env -i`, no rc file, a fresh empty directory, no
`PATH` a program can be found on, `set -f`, `ulimit -v`, a timeout, stdin from /dev/null, each case
in a subshell of its own, and every command word `printf` writing to descriptor 3, the only channel
read. A substitution is `$(printf X >&4)` or its backtick form, read on descriptor 4.

`python3 -I tests/test_parsers_agree_with_bash.py --cases 5000 --seed 1` runs a larger fuzz once.
"""

from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import gate_module, git, make_repo

from claude_bestpractice import shellcmd

SEED = 37
# Inputs per model; `main` raises it for a larger run by hand.
CASES = 700
# Where a command starts: `printf` in bash, a writer for the gate, and the line the same around it.
HEAD, LEFT, NOT = "\x07", "\x05", "\x06"
PRINTED = "printf >&3 %s\\\\0 @@"
# The command left of a pipe runs beside the one right of it, and bash's line-buffered `printf`
# would interleave the two: it writes to a file of its own, read once the case is done.
PRINTED_LEFT = "printf >>p %s\\\\0 @@"
# Bash with no rc file, nothing on its `PATH`, globbing off and its memory held.
PREAMBLE = "ulimit -v 2000000\nset -f\nx='${x}'\nPATH=/nonexistent\n"


def ansi(text: str) -> str:
    """`text` as one `$'…'` word bash reads back byte for byte."""
    kept = (chr(b) if chr(b).isascii() and chr(b).isalnum() else f"\\{b:03o}"
            for b in text.encode())
    return "$'" + "".join(kept) + "'"


def bash(cases: list[str], braces: bool = False) -> list[tuple[list[bytes], set[bytes], int]]:
    """For each case: the words its `printf >&3` commands printed, the marks its substitutions
    printed on descriptor 4, and its status: bash's own reading of it."""
    script = [PREAMBLE, "set -B" if braces else "set +B"]
    for case in cases:
        script.append(f"c={ansi(case)}")
        script.append('( eval "$c" ) </dev/null 3>&1 4>&2 >/dev/null 2>/dev/null; s=$?; '
                      "if [[ -s p ]]; then mapfile -d '' -t w < p; "
                      "printf '%s\\0' \"${w[@]}\"; : > p; fi; "
                      "printf '\\002' >&2; printf '\\001%d\\002' $s")
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run(["/usr/bin/env", "-i", "PATH=/usr/bin:/bin",
                               shutil.which("bash") or "/bin/bash", "--norc", "--noprofile", "-s"],
                              input="\n".join(script).encode(), cwd=empty, capture_output=True,
                              timeout=120)
    printed = done.stdout.split(b"\x02")[:-1]
    substituted = done.stderr.split(b"\x02")[:-1]
    if len(printed) != len(cases) or len(substituted) != len(cases):
        raise AssertionError(f"bash answered {len(printed)} of {len(cases)}: "
                             f"{done.stderr[-300:]!r}")
    out = []
    for words, side in zip(printed, substituted):
        words, status = words.rsplit(b"\x01", 1)
        out.append((words.split(b"\0")[:-1], set(side.split(b"Z")[1::2]), int(status)))
    return out


def by_command(words: list[bytes]) -> list[tuple[str, ...]]:
    """The words of each `printf` command, cut at the `@@` each starts with, sorted: the commands
    of a pipeline run at once."""
    out: list[list[str]] = []
    for word in words:
        if word == b"@@":
            out.append([])
        elif out:
            out[-1].append(word.decode("utf-8", "surrogateescape"))
    return sorted(tuple(argv) for argv in out)


class Lines:
    """Seeded random lines from a grammar of what makes shell hard. A line is a template: `HEAD`
    stands where a command starts, `LEFT` where one left of a pipe does, and `NOT` before a
    pipeline followed by `||`, negated in bash so that every command of every line runs."""

    PLAIN = ("a", "b", "x", ".", "..", "/", "-", "=", ":", "%", "*", ",", "{", "}", "a#b", "!", "9")
    SINGLE = ("a", " ", ";", "|", "&", '"', "\\", "$", "`", "{", "}", ",", "#", "<", ">", "(", ")",
              "\n", "${x}", "<<EOF", "$(printf Z0Z >&4)")
    DOUBLE = ("a", " ", ";", "|", "&", "'", "{", "}", "#", "<", ">", "(", ")", "\n", '\\"', "\\\\",
              "\\$", "\\`", "\\a", "\\\n", "${x}", "$%", "<<EOF", "\\'")
    ESCAPED = "a '\"\\;|&$`{}#<>()*\n!"
    ANSI = ("a", " ", "\\n", "\\'", "\\\\", "\\x2e", "\\101", "\\x63", '"', "$", "\\t", "{", ",",
            "\\e", "\\?", "\\u" "0041", "\\q")
    # None moves descriptor 1, which a command's words are printed through.
    REDIRECTIONS = (" 2>/dev/null", " </dev/null", " 2>&1", " 5>/dev/null", " 2>>/dev/null",
                    "5>/dev/null", " 5</dev/null", "5</dev/null", " >&1", "2>&1", " 0</dev/null")
    OPENERS = (("<<EOF", "EOF"), ("<<'EOF'", "EOF"), ('<<"EOF"', "EOF"), ("<<\\EOF", "EOF"),
               ("<<-EOF", "EOF"), ("<< EOF", "EOF"), ("<<E'O'F", "EOF"), ('<<E"O"F', "EOF"),
               ("<<E-OF", "E-OF"), ("<<-'EOF'", "EOF"), ("<<E.F", "E.F"), ("<<'E F'", "E F"))
    NEAR_ENDS = (" EOF", "EOF ", "\tEOF", "EOFx", "EOF)", "E", "'EOF'", "\\EOF")


    def __init__(self, seed: int, spell=None, substitutes: bool = False) -> None:
        self.pick = random.Random(seed)
        self.spell = spell or self.word
        self.substitutes = substitutes
        self.marks = 0
        self.documents: list[str] = []

    def word(self) -> str:
        """One argument: one to three parts run together."""
        return "".join(self.part() for _ in range(self.pick.randint(1, 3)))

    def part(self) -> str:
        pick = self.pick
        kind = pick.randrange(9 if self.substitutes else 7)
        if kind == 0:
            return pick.choice(self.PLAIN)
        if kind == 1:
            return "'" + self.some(self.SINGLE) + "'"
        if kind == 2:
            return '"' + self.some(self.DOUBLE + self.substitutions(quoted=True)) + '"'
        if kind == 3:
            return "\\" + pick.choice(self.ESCAPED)
        if kind == 4:
            return pick.choice(("${x}", "$'" + self.some(self.ANSI) + "'",
                                '$"' + self.some(self.DOUBLE) + '"'))
        if kind in (5, 6):
            return pick.choice(self.PLAIN) + pick.choice(self.PLAIN)
        return pick.choice(self.substitutions(quoted=False))

    def some(self, atoms) -> str:
        return "".join(self.pick.choice(atoms) for _ in range(self.pick.randint(0, 3)))

    def substitutions(self, quoted: bool) -> tuple[str, ...]:
        """Each way a line can hold `printf ZnZ >&4`, each with a fresh mark; none outside this
        mode."""
        if not self.substitutes:
            return ()
        self.marks += 2
        one, two = f"printf Z{self.marks}Z >&4", f"printf Z{self.marks + 1}Z >&4"
        forms = [f"$({one})", f"`{one}`", f'$({one} "$({two})")', f"$({one} `{two}`)",
                 f"${{u:-$({one})}}", f"$({one}; {two})", f"$( {one} )"]
        if quoted:
            forms += [f"\\$({one})", f"\\`{one}\\`"]
        return tuple(forms)

    def command(self, head: str) -> str:
        pick = self.pick
        words = [self.spell() for _ in range(pick.randint(0, 3))]
        if pick.random() < 0.3:
            words.insert(pick.randint(0, len(words)), pick.choice(self.REDIRECTIONS).lstrip())
        if pick.random() < 0.1:
            words.append("<<<" + self.spell())
        if pick.random() < 0.2:
            words.append(self.opened())
        return head + "".join(" " + word for word in words)

    def opened(self) -> str:
        """A heredoc's operator, its document kept until the line next ends."""
        pick = self.pick
        opener, delimiter = pick.choice(self.OPENERS)
        lines = []
        for _ in range(pick.randint(0, 3)):
            near = pick.choice(self.NEAR_ENDS)
            if (near.lstrip("\t") if "<<-" in opener else near) == delimiter:
                near = "x" + near
            lines.append(pick.choice((HEAD + " " + self.spell(), near,
                                      self.spell() + " " + self.spell())))
        if not any(mark in opener for mark in "'\"\\") and not self.substitutes:
            # Bash expands an unquoted document, and one whose substitution never closes makes
            # its command fail before it runs, which no reading of the line can know.
            lines = [line.replace("`", "").replace("$", "") for line in lines]
        if pick.random() < 0.9:
            lines.append(("\t" * pick.randint(0, 2) if "<<-" in opener else "") + delimiter)
        self.documents.append("".join(line + "\n" for line in lines))
        return opener

    def newline(self) -> str:
        """A newline, and the documents the line opened before it, as bash reads them there."""
        documents, self.documents = "".join(self.documents), []
        return "\n" + documents

    def line(self) -> str:
        pick = self.pick
        out = []
        count = pick.randint(1, 3)
        for at in range(count):
            joint = pick.choice((" ; ", " && ", " || ", "\n", ";")) if at < count - 1 else "\n"
            piped = pick.random() < 0.4
            negated = NOT if joint.strip() == "||" else ""
            out.append(negated + self.command(LEFT if piped else HEAD))
            if piped:
                pipe = pick.choice((" | ", " |& ", " |"))
                out.append(pipe + (self.newline() if pipe == " |" else "") + self.command(HEAD))
            if joint == "\n" and pick.random() < 0.2:
                comment = self.some(self.SINGLE) + self.spell()
                out.append(" # " + comment.replace("\n", " "))
            if joint.strip() in ("&&", "||") and pick.random() < 0.2:
                out.append(joint + self.newline())
            else:
                out.append(self.newline() if joint == "\n" else joint)
        return "".join(out)


def in_bash(template: str) -> str:
    return template.replace(NOT, "! ").replace(LEFT, PRINTED_LEFT).replace(HEAD, PRINTED)


def model_commands(line: str) -> list[tuple[str, ...]] | None:
    """The words `shellcmd` says each `printf` of the line is handed, as `by_command` gives bash's;
    None where it declines the line."""
    found = shellcmd.segments(line)
    if not found:
        return None
    out = []
    for argv in found:
        words = [str(word) for word in shellcmd.without_redirections(argv)]
        words = words[1:] if words[:1] == ["!"] else words
        printed = words[:1] == ["printf"] and words[2:3] == ["@@"] and words[1] == "%s\\0"
        out.append(tuple(words[3:]) if printed else ("<?>", *words))
    return sorted(out)


# Brace words: lists, sequences with and without a step, padded, reversed, across letters and
# signs, nested, unbalanced, empty, beside `${x}`.
BRACE_ATOMS = ("c", "l", "a", "u", "d", "e", "x", "cl", "aude", "{", "}", ",", "{a..e}", "{b..d}",
               "{c..c}", "{,}", "{x,c}", "{1..3}", "..", "{01..03}", "{a..e..2}", "{5..1..2}",
               "{-2..2}", "{Z..b}", "{a..}", "{..a}", "{a,b}{c,d}", "${x}", ".", "/", "{e..a}",
               "{1..10..4}", "{a,{b,c}}", "{x,}", "{,x}", "{{a,b}}", "{a..e..0}", "{-05..5..3}",
               "{+01..03}", "{-1..01}", "{1..03}", "{007..9..2}", "{Z..a}", "{-01..1}", "{}", "{0..-2}",
               "{+1..03}", "{1..+03}", "{X..c}")
NEEDLES = ("claude", "ca", "de", "lc", "xa")


def brace_words(seed: int, count: int) -> list[str]:
    pick = random.Random(seed)
    return ["".join(pick.choice(BRACE_ATOMS) for _ in range(pick.randint(1, 7)))
            for _ in range(count)]


def substituted_marks(line: str) -> set[bytes]:
    """The marks whose `printf` `shellcmd.hidden` says a substitution on the line runs."""
    import re

    return {mark.encode() for mark in set(re.findall(r"Z(\d+)Z", line))
            if shellcmd.hidden(line, "printf", f"Z{mark}Z")}


# Paths through `.`, `..` and repeated slashes, from the root or from where a line stands.
PATH_PARTS = ("a", "b", ".", "..", "", ".claude", "claude-bestpractice", "config.json", "x y")


def paths(seed: int, count: int) -> list[str]:
    pick = random.Random(seed)
    out = []
    for _ in range(count):
        path = "/".join(pick.choice(PATH_PARTS) for _ in range(pick.randint(1, 6)))
        start, end = pick.choice(("", "", "/", "./", "//", "///")), pick.choice(("", "/"))
        out.append((start + path + end) or ".")
    return out


def realpath(paths_: list[str], cwd: str) -> list[str]:
    """What the kernel's resolution makes of each path from `cwd`, as `realpath -m` says."""
    os.makedirs(cwd, exist_ok=True)
    done = subprocess.run(["realpath", "-m", "-z", "--", *paths_], cwd=cwd, capture_output=True,
                          timeout=60, check=True)
    return done.stdout.decode().split("\0")[:-1]


# What a line's words may spell: the state, and paths beside it that are not the state.
TARGETS = (".claude/claude-bestpractice", ".claude/claude-bestpractice/config.json",
           ".claude/claude-bestpractice/stage", ".claude/claude-bestpractice/failing-suite.json",
           ".git/claude-bestpractice", ".git/claude-bestpractice/sessions",
           ".claude/worktrees/../claude-bestpractice",
           "x/../.claude/claude-bestpractice/config.json", ".claude/claude-bestpractice/tasks",
           ".claude/claude-bestpractice-x", "docs/claude-bestpractice",
           ".claude/claude-bestpractice.md", "claude-bestpractice/config.json")


class Spellings:
    """A path of `TARGETS` as a line may spell it: cut into runs, each quoted, escaped, written as
    `$'…'` or `$"…"`, put in a brace or a sequence, or joined by a backslash-newline; its slashes
    doubled or walked through `.` and `x/..`."""

    def __init__(self, seed: int) -> None:
        self.pick = random.Random(seed)

    def __call__(self) -> str:
        pick = self.pick
        path = pick.choice(TARGETS)
        slash = pick.choice(("/", "/", "/", "//", "/./", "/x/../"))
        path = path.replace("/", slash, pick.randint(0, 2))
        path = pick.choice(("", "", "", "./")) + path + pick.choice(("", "", "", "/", "/."))
        cuts = sorted(pick.sample(range(1, len(path)), min(len(path) - 1, pick.randint(0, 4))))
        runs = [path[a:b] for a, b in zip([0, *cuts], [*cuts, len(path)])]
        return "".join(self.spelled(run) for run in runs)

    def spelled(self, run: str) -> str:
        pick = self.pick
        kind = pick.randrange(11)
        if kind == 0:
            return "'" + run + "'"
        if kind == 1:
            return '"' + run + '"'
        if kind == 2:
            return "".join("\\" + char for char in run)
        if kind == 3:
            return "$'" + "".join(pick.choice((char, f"\\x{ord(char):02x}", f"\\{ord(char):03o}"))
                                  for char in run) + "'"
        if kind == 4:
            return '$"' + run + '"'
        if kind == 5:
            return pick.choice(("{" + run + ",zz}", "{zz," + run + "}", "{" + run + ",}"))
        if kind == 6 and run[0].isalpha():
            return "{" + run[0] + ".." + run[0] + "}" + run[1:]
        if kind == 7:
            return run + "\\\n"
        if kind == 8:
            return pick.choice(("''", '""', "$''", "{,}")) + run
        return run


def state_named(words: list[bytes], root: Path, tier_b: Path) -> bool:
    """Does a word bash passes on name the state: a protected path, a directory holding one, or
    Tier B or what it holds, as the kernel resolves it from `root`?"""
    gate = _GATE()
    for word in words:
        resolved = os.path.normpath(root / word.decode("utf-8", "surrogateescape"))
        if resolved == str(tier_b) or resolved.startswith(str(tier_b) + "/"):
            return True
        inside = resolved[len(str(root)) + 1:] if resolved.startswith(str(root) + "/") else ""
        if inside and gate._protected_state(inside):
            return True
    return False


def _GATE():
    if not _LOADED:
        _LOADED.append(gate_module("pre-tool"))
    return _LOADED[0]


_LOADED: list = []


def in_the_gate(template: str) -> str:
    """The line the gate is asked about: each command `rm -rf` where bash's is `printf`."""
    return template.replace(NOT, "").replace(LEFT, "rm -rf").replace(HEAD, "rm -rf")


class TestWordsAreTheWordsBashPasses(unittest.TestCase):
    """`shellcmd.segments` and `without_redirections`: each command's argv, its quotes removed, its
    heredoc documents and comments no words of it, against what bash hands `printf`."""

    def test_each_command_is_handed_what_bash_hands_it(self):
        lines = [in_bash(template) for template in _lines(SEED, CASES)]
        missed = []
        for line, (words, _, status) in zip(lines, bash(lines)):
            model, made = model_commands(line), by_command(words)
            # A line bash rejects may run its first lines: the model declines it or reads more.
            if status and (model is None or all(argv in model for argv in made)):
                continue
            if model != made:
                missed.append((line, made, model))
        self.assertEqual([], missed[:3], f"{len(missed)} of {len(lines)} lines")


class TestBracesAreSpelledAsBashSpellsThem(unittest.TestCase):
    """`shellcmd.brace_expanded` within its cap, and `can_spell` with no cap, against bash's own
    brace expansion of the same unquoted word, quote removal done: every spelling, padding, what a
    letter range spells across non-letters, and the empty word bash drops, exactly."""

    def test_every_spelling_and_every_needle(self):
        words = brace_words(SEED, CASES)
        wrong = []
        read = bash([f"{PRINTED} {word}" for word in words], braces=True)
        for word, (made, _, status) in zip(words, read):
            if status:  # a range spelled a backquote, read by bash as a substitution never closed
                continue
            made = [spelled.decode("utf-8", "surrogateescape") for spelled in made[1:]]
            model = shellcmd.brace_expanded(word, unquote=True)
            if len(made) <= 64 and model != made:
                wrong.append((word, made[:6], model[:6]))
            for needle in NEEDLES:
                if shellcmd.can_spell(word, needle) != any(needle in spelled for spelled in made):
                    wrong.append((word, needle))
        self.assertEqual([], wrong[:3], f"{len(wrong)} of {len(words)} words")


class TestASubstitutionIsReadWhereverBashRunsOne(unittest.TestCase):
    """`shellcmd.hidden`, which the merge gate asks: every `$(…)` and backquote bash runs, nested,
    in double quotes, in a default, in an unquoted document, is one it reads. Reading one bash
    does not run (a document whose expansion fails, a line bash rejects) is the safe direction."""

    def test_no_substitution_bash_runs_is_missed(self):
        lines = [in_bash(template) for template in _lines(SEED, CASES, substitutes=True)]
        missed = [(line, marks - substituted_marks(line)) for line, (_, marks, _)
                  in zip(lines, bash(lines)) if marks - substituted_marks(line)]
        self.assertEqual([], missed[:3], f"{len(missed)} of {len(lines)} lines")


class TestAPathResolvesAsTheKernelResolvesIt(unittest.TestCase):
    """`as_the_kernel_resolves`, which `_resolves_to_state` reads each path through, against
    `realpath -m` on `.`, `..`, repeated slashes and a leading `//`."""

    def test_every_path(self):
        gate = _GATE()
        generated = paths(SEED, CASES)
        with tempfile.TemporaryDirectory() as root:
            here = os.path.join(root, "w1", "w2", "w3")
            real = realpath(generated, here)
        wrong = [(path, resolved) for path, resolved in zip(generated, real)
                 if gate.as_the_kernel_resolves(os.path.join(here, path)) != resolved]
        self.assertEqual([], wrong[:3], f"{len(wrong)} of {len(generated)} paths")


class TestTheStateGateRefusesWhatBashWouldWrite(unittest.TestCase):
    """The decisive question: `guarded_state_named` on `rm -rf` lines whose words spell the state,
    or paths beside it, through every part of the grammar. A line bash would hand the state to
    `rm` that the gate lets through is a bypass; a line bash accepts and hands no state that the
    gate refuses is a false refusal. A line bash rejects outright may be refused."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = make_repo(self.tmp)
        self.tier_b = self.repo / ".git" / "claude-bestpractice"

    def test_no_bypass_and_no_false_refusal(self):
        templates = _lines(SEED, CASES, spell=Spellings(SEED))
        bypasses, refused = [], []
        read = bash([in_bash(template) for template in templates], braces=True)
        for template, (words, _, status) in zip(templates, read):
            line = in_the_gate(template)
            named = _GATE().guarded_state_named(line, self.repo, self.tier_b)
            truth = state_named(words, self.repo, self.tier_b)
            if truth and not named:
                bypasses.append(line)
            elif named and not truth and not status:
                refused.append((line, named))
        self.assertEqual([], bypasses[:3], f"{len(bypasses)} bypasses of {len(templates)}")
        self.assertEqual([], refused[:3], f"{len(refused)} false refusals of {len(templates)}")



SED_ATOMS = ("p", "1,60p", "$!N", "s/x/y/", "s/x/y/g", "s/x/y/w /dev/null", "s|a|b|e", "1w /dev/null",
             "/re/d", "\\,x,p", "y/ab/cd/", "P", "e true", "W /dev/null", "/x/{s/a/b/;p}", "=",
             "s/a\\/w/b/", "1~2p", "h;G", "s/w/e/w /dev/null", "/w/p", "n")
AWK_ATOMS = ("print", "print $1", 'print > "/dev/null"', 'print $1 >> "/dev/null"', "print (1 > 2)",
             'x = 1 > 2', 'system("true")', 'print | "cat"', '"true" | getline v', 'printf "%s>x", $1',
             "n = n || 1", "print 1/2", 'if ($1 ~ /a>b/) n++')


class TestSedAndAwkAreReadAsTheyReadThemselves(unittest.TestCase):
    """`shellcmd.sed_script_acts` and `awk_program_acts` against GNU sed's and gawk's own
    `--sandbox`, which refuses exactly what writes a file or runs a command (sed: `w`, `W`, `e`,
    `s///w`, `s///e`; gawk: `system`, redirections and pipes), on seeded random scripts."""

    def test_sed(self):
        if not shutil.which("sed"):
            self.skipTest("no sed")
        pick, wrong, seen = random.Random(SEED), [], set()
        for _ in range(CASES // 4):
            script = ";".join(pick.choice(SED_ATOMS) for _ in range(pick.randint(1, 4)))
            done = subprocess.run(["sed", "--sandbox", "-n", script], input="x\n", text=True,
                                  capture_output=True, timeout=10, check=False)
            if done.returncode and "sandbox" not in done.stderr:
                continue
            seen.add("sandbox" in done.stderr)
            if shellcmd.sed_script_acts(script) != ("sandbox" in done.stderr):
                wrong.append(script)
        self.assertEqual([], wrong[:3], f"{len(wrong)} scripts")
        self.assertEqual({True, False}, seen)

    def test_awk(self):
        if not shutil.which("gawk"):
            self.skipTest("no gawk")
        pick, wrong, seen = random.Random(SEED), [], set()
        for _ in range(CASES // 4):
            program = "{ " + "; ".join(pick.choice(AWK_ATOMS) for _ in range(pick.randint(1, 4))) + " }"
            done = subprocess.run(["gawk", "--sandbox", program], input="x\n", text=True,
                                  capture_output=True, timeout=10, check=False)
            if done.returncode and "sandbox" not in done.stderr:
                continue
            seen.add("sandbox" in done.stderr)
            if shellcmd.awk_program_acts(program) != ("sandbox" in done.stderr):
                wrong.append(program)
        self.assertEqual([], wrong[:3], f"{len(wrong)} programs")
        self.assertEqual({True, False}, seen)


def _lines(seed: int, count: int, **grammar) -> list[str]:
    made = Lines(seed, **grammar)
    return [made.line() for _ in range(count)]


def main(argv: list[str]) -> int:
    """The larger fuzz, run once by hand: every parser on `--cases` inputs from `--seed`."""
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=1)
    options = parser.parse_args(argv)
    global SEED, CASES
    SEED, CASES = options.seed, options.cases
    suite = unittest.TestSuite()
    for case in (TestWordsAreTheWordsBashPasses, TestBracesAreSpelledAsBashSpellsThem,
                 TestASubstitutionIsReadWhereverBashRunsOne, TestAPathResolvesAsTheKernelResolvesIt,
                 TestTheStateGateRefusesWhatBashWouldWrite, TestSedAndAwkAreReadAsTheyReadThemselves):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1



if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
