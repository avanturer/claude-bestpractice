"""One user confirmation per visible workspace action or corporate commit."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
import time
from pathlib import Path

from . import config, founder, gitctx, gitpolicy, hookio, hostos, shellcmd, store, workspace

_TTL = 600
_READS = {"view", "list", "diff", "status", "checks", "show", "get", "describe", "logs", "ls"}
_REMOTE = {"gh", "glab", "kubectl", "helm", "docker", "aws", "gcloud", "az", "gsutil",
           "jira", "slack", "huggingface-cli", "hf", "wandb", "mlflow", "dvc"}
_SEND = {"ssh", "scp", "sftp", "rsync", "sbatch", "srun", "qsub", "sendmail", "mail",
         "vbw-ship", "twine", "curl", "wget", "http", "httpie", "grpcurl", "rclone"}
_PUBLIC = re.compile(
    r"(github_|gitlab_|slack_|gmail_|jira_)?((add|create|update|edit|delete|send|post|publish"
    r"|submit|merge|approve|close|reopen|assign|invite|upload|share|deploy|trigger|start|run|reply|comment|request|resolve"
    r"|cancel|rerun|enable|disable|push|set|remove|mark|lock|unlock|label|dismiss|convert|unresolve|forward|schedule"
    r"|archive|react|write)_.*|chat_post.*|.*_write)"
)


def _path(event: hookio.HookEvent) -> Path:
    host = "codex" if hookio.codex() else "claude"
    key = hashlib.sha256(f"{host}:{event.harness_id}".encode()).hexdigest()
    return workspace.registry().parent / "publish" / f"{key}.json"


def _fresh(record) -> bool:
    return (isinstance(record, dict) and isinstance(record.get("at"), int)
            and 0 <= time.time() - record["at"] < _TTL)


def capture(event: hookio.HookEvent) -> None:
    """Only a standalone user reply can arm the pending action. Another turn cancels it."""
    if event.agent_id or not event.harness_id:
        return
    path = _path(event)
    if not hostos.is_file(path):
        return
    with store.file_lock(path.with_suffix(".lock")):
        record = store.read_json(path)
        prompt = event.prompt.strip()
        if (_fresh(record) and record.get("code") and prompt == founder.founders_word(prompt).strip()
                and prompt == record.get("word", "+publish") + " " + record["code"]):
            del record["code"]
            record["approved"] = True
            store.write_json(path, record)
        else:
            hostos.unlink(path)


def _claim(event: hookio.HookEvent, action: str, word: str) -> str:
    """Issue a challenge or consume its grant under the same lock, storing no command or text."""
    path = _path(event)
    with store.file_lock(path.with_suffix(".lock")):
        record = store.read_json(path)
        if _fresh(record) and record.get("approved") is True and record.get("action") == action:
            hostos.unlink(path)
            return ""
        code = secrets.token_hex(6)
        store.write_json(path, {"at": int(time.time()), "word": word, "code": code, "action": action})
        return code


def _remote(program: str, args: list[str]) -> bool:
    if program == "glab":
        return _glab_action(args) not in _READS
    if program == "gh":
        return len(args) < 2 or args[0] == "api" or args[1] not in _READS
    if program == "docker":
        return bool({"push", "login", "--push", "deploy", "publish"} & set(args))
    if program in _REMOTE:
        return not args or args[0] not in _READS
    if program in ("npm", "pnpm", "yarn", "uv", "cargo", "poetry", "make", "gmake", "just"):
        return bool({"publish", "deploy", "release", "push", "ship"} & set(args))
    return program in _SEND


# Options which consume a separate word before the command in `uv run --help`.
_UV_VALUES = frozenset("""
    --extra --no-extra --group --no-group --only-group --no-editable-package --env-file
    -w --with --with-editable --with-requirements --package --python-platform --index
    --default-index -i --index-url --extra-index-url -f --find-links --index-strategy
    --keyring-provider -P --upgrade-package --upgrade-group --resolution --prerelease
    --prerelease-package --fork-strategy --exclude-newer --exclude-newer-package
    --no-sources-package --reinstall-package --link-mode -C --config-setting
    --config-settings-package --no-build-isolation-package --no-build-package
    --no-binary-package --cache-dir --refresh-package -p --python --color
    --allow-insecure-host --directory --project --config-file
""".split())
_UV_TOOL_VALUES = _UV_VALUES | {
    "--from", "-c", "--constraints", "-b", "--build-constraints", "--overrides", "--torch-backend",
}
_PACKAGE_VALUES = frozenset("""
    --cache --prefix --registry --userconfig --globalconfig --package -p --workspace -w
    --loglevel --logs-dir --logs-max --tag --scope --access --auth-type --cache-min --cache-max
    --proxy --https-proxy --cafile --cert --key --fetch-retries --fetch-timeout --script-shell
    --location --before --os --cpu --libc --include --omit --node-options --otp --call -c
""".split())
_RUNNER_VALUES = {"-C", "--cwd", "--directory", "--project", "--package", "-p", "--prefix"}
_RUNNERS = {"uv": _UV_VALUES, "uvx": _UV_TOOL_VALUES,
            "pnpx": _PACKAGE_VALUES, "bunx": _PACKAGE_VALUES}


# npx-cli stops at the first positional word. Unknown npm options take a value
# unless another option follows. Keep Boolean settings and their aliases together.
_NPX_SWITCHES = frozenset("""
    all allow-same-version audit bin-links browser bypass-2fa color commit-hooks
    dangerously-allow-all-scripts description dev diff-ignore-all-space diff-name-only diff-no-prefix
    diff-text dry-run engine-strict expect-results force foreground-scripts format-package-lock fund
    git-tag-version global global-style if-present ignore-scripts include-staged include-workspace-root
    include-attestations init-private install-links json legacy-bundling legacy-peer-deps link long
    offline omit-lockfile-registry-resolved optional package-lock package-lock-only parseable
    allow-scripts-pending allow-scripts-pin prefer-dedupe prefer-offline prefer-online production
    progress provenance read-only rebuild-bundle save save-bundle save-dev save-exact save-optional
    save-peer save-prod packages-all shrinkwrap sign-git-commit sign-git-tag strict-peer-deps
    strict-allow-scripts strict-ssl timing unicode update-notifier usage version versions workspaces
    workspaces-update yes always-spawn ignore-existing shell-auto-fallback no-install quiet q v help h
    d dd ddd s silent verbose desc local no porcelain readonly iwr ws a f g l S B D E O P ? H y
""".split())
_NPX_REQUIRED = {"package", "p", "cache", "userconfig", "call", "c", "shell", "npm", "node-arg", "n"}


def _npx_key(key: str) -> str:
    """npm expands a group only if every letter is a shorthand. The last can take a value."""
    if key in _NPX_SWITCHES or key in _NPX_REQUIRED or key == "ca":
        return {"no": "no-yes", "local": "no-global"}.get(key, key)
    if re.fullmatch(r"[dqsnacfgLlmpCSBDEOP?Hhvwy]{2,}", key):
        # Inside a group p and n expand to parseable and no-yes, unlike standalone npx options.
        return {"p": "parseable", "n": "no-yes"}.get(key[-1], key[-1])
    return key


# Extra literal values in npm's Boolean union types. Browser also accepts a string.
_NPX_LITERALS = {
    "color": {"always"}, "expect-results": {"null"}, "optional": {"null"},
    "production": {"null"}, "workspaces": {"null"}, "yes": {"null"},
}


def _npx_literal(raw: str, key: str, word: str) -> bool:
    """Only groups and negated settings reach npm with a separate Boolean value."""
    if raw == key and not raw.startswith("no-"):
        return False
    if key in {"q", "s", "d", "no-install"}:
        return False
    name = "yes" if key == "y" else key.removeprefix("no-")
    if name == "browser":
        # npm's string union excludes short options. Even "--" can be the string itself.
        return bool(word) and not re.match(r"^-[^-]", word)
    return word in {"true", "false"} or word in _NPX_LITERALS.get(name, ())


def _npx_option(argv: list[str], i: int) -> tuple[str, str, int]:
    raw, sep, value = argv[i].lstrip("-").partition("=")
    key = _npx_key(raw)
    i += 1
    if sep or i == len(argv):
        return key, value, i
    if key.removeprefix("no-") in _NPX_SWITCHES or key == "no-install":
        return key, "", i + int(_npx_literal(raw, key, argv[i]))
    if key in _NPX_REQUIRED or not argv[i].startswith("-"):
        return key, argv[i], i + 1
    return key, "", i


def _npx(argv: list[str]) -> tuple[list[str], list[str]]:
    """--call runs a shell script instead of a positional executable."""
    scripts = []
    i = 1
    while i < len(argv):
        if argv[i] == "--" or not argv[i].startswith("-"):
            return (argv if scripts else argv[i + (argv[i] == "--"):]), scripts
        key, value, i = _npx_option(argv, i)
        if key in ("call", "c") and value:
            scripts.append(value)
    return argv, scripts


def _takes_value(word: str, valued: set | frozenset) -> bool:
    """A short option consumes the remainder of its group before taking a separate word."""
    if not word.startswith("-") or word.startswith("--"):
        return word in valued
    for i, letter in enumerate(word[1:], 1):
        if "-" + letter in valued:
            return i == len(word) - 1
    return False


def _launched(argv: list[str]) -> list[str]:
    """The first positional command after the runner's options, regardless of its name."""
    name = shellcmd.program_name(argv[0])
    ready = name in ("pnpx", "bunx", "uvx")
    valued = _RUNNERS.get(name, _RUNNER_VALUES)
    words = iter(enumerate(argv[1:], 1))
    for index, word in words:
        if _takes_value(word, valued):
            next(words, None)
        elif word == "--" and ready:
            return argv[index + 1:]
        elif not word.startswith("-"):
            if ready:
                return argv[index:]
            if word == "tool" and name == "uv":
                valued = _UV_TOOL_VALUES
            elif word == "run":
                ready = True
            else:
                break
    return argv


def _program(argv: list[str]) -> list[str]:
    """Identify the executable behind a launcher, including the plugin's own CLIs."""
    name = shellcmd.program_name(argv[0])
    if name == "npx":
        return _npx(argv)[0]
    if name in {"uv", "uvx", "poetry", "pipenv", "pdm", "hatch", "rye", "pnpx", "bunx"}:
        return _launched(argv)
    if name.startswith("python"):
        for i, word in enumerate(argv[1:], 1):
            if not word.startswith("-"):
                return argv[i:] if shellcmd.program_name(word) in ("vbw-ship", "vbw-report") else argv
    return argv


def _local_read(argv: list[str]) -> bool:
    """Plain loopback reads only. Redirects, uploads and extra URLs still need approval."""
    if len(argv) < 2 or shellcmd.program_name(argv[0]) != "curl":
        return False
    if not all(re.fullmatch(r"-[fsSIi]+|--silent|--show-error|--fail|--head", arg) for arg in argv[1:-1]):
        return False
    return bool(re.fullmatch(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:/[^\s]*)?", argv[-1]))


# Only recognise preparation when every option is a known switch without a value.
# In particular, what follows -m can look exactly like a switch.
_PREPARE = {
    "merge": ({"--squash", "--no-commit", "--ff-only"}, {"--no-ff", "--no-edit"}),
    # pull.rebase can replay commits even with --no-commit.
    "pull": ({"--ff-only"}, set()),
    "cherry-pick": ({"-n", "--no-commit"}, {"-x", "--no-edit"}),
    "revert": ({"-n", "--no-commit"}, {"--no-edit"}),
}


def _history(argv: list[str]) -> bool:
    _, verb, args = gitpolicy.split_git(argv)
    if verb == "commit":
        return _commit_mode(args) != "preview"
    if verb not in _PREPARE:
        return verb in ("rebase", "am", "commit-tree") and args not in (["--abort"], ["--quit"])
    if args in (["--abort"], ["--quit"]):
        return False
    flags = {arg for arg in args if arg.startswith("-")}
    prepare, modifiers = _PREPARE[verb]
    if "--no-ff" in flags:
        flags.discard("--ff-only")
    return not (flags & prepare and flags <= prepare | modifiers | {"--quiet", "-q"})


def _visible(argv: list[str]) -> bool:
    if gitpolicy.split_git(argv)[1] in ("push", "send-email", "send-pack", "request-pull"):
        return True
    program = shellcmd.program_name(argv[0])
    if program in ("vbw-report", "vbw-report.cmd"):
        return "send" in argv[1:]
    if program in ("vbw-ship", "vbw-ship.cmd"):
        return "--pr" in argv or "--p" in argv
    return _remote(program, argv[1:])


def _commands(line: str):
    lines = {line}
    for _ in range(shellcmd.MAX_DEPTH + 1):
        if not lines:
            return
        for item in lines:
            yield from shellcmd.commands_in_any_shape(item)
        lines = {inner for item in lines for inner in shellcmd.lines_inside(item)}


def binding(line: str) -> bool:
    if "--workspace" not in line:
        return False
    return any("profile" in argv and any(w.split("=")[0] == "--workspace" for w in argv)
               for argv in _commands(line))


_DIRECTORY_FLAGS = {
    "env": ("-C", "--chdir"), "sudo": ("-D", "--chdir"),
    "make": ("-C", "--directory"), "gmake": ("-C", "--directory"),
    "npm": ("--prefix",), "pnpm": ("-C", "--dir"), "yarn": ("--cwd",),
    "uv": ("--directory",), "uvx": ("--directory",), "cargo": ("-C",), "just": ("-d", "--working-directory"),
    "poetry": ("-C", "--directory"),
}


def _option_dirs(name: str, words: list[str]):
    """Only flags consumed by this program move it. Stop at forwarded arguments."""
    flags = _DIRECTORY_FLAGS.get(name, ())
    args = iter(words)
    for word in args:
        if word == "--":
            break
        if name in ("make", "gmake"):
            word = re.sub(r"^-[a-zA-Z]*?C", "-C", word)
        key, sep, value = word.partition("=")
        if key in flags:
            yield value if sep else next(args, "")
        elif len(word) > 2 and word[:2] in flags:
            yield word[2:]


def _wrapper_dirs(wrappers: list[list[str]]) -> list[str]:
    return [folder for wrapper in wrappers for folder in _directories(wrapper)]


def _normal(part: shellcmd.Command) -> shellcmd.Command:
    """Give child shells and direct executables the same words, preserving the cached parse."""
    start = 0
    for word in part.words:
        if word.quoted or word.value not in shellcmd._OPENING_WORDS:
            break
        start += 1
    if not start:
        return part
    normalized = copy.copy(part)
    normalized.words = part.words[start:]
    return normalized


def _invocation(part: shellcmd.Command) -> tuple[list[str], list[str]]:
    wrappers: list[list[str]] = []
    run = part.argv()
    for _ in range(shellcmd.MOST_WRAPPERS):
        argv = shellcmd.unwrapped(run, wrappers=wrappers)
        run = _program(argv) if argv else []
        if len(run) == len(argv):
            break
        wrappers.append(argv[:len(argv) - len(run)])
    return run, _wrapper_dirs(wrappers)


def _child_lines(read: shellcmd.Line, index: int, argv: list[str], here: set[Path], bases: set[Path]):
    """Substitutions run in the parent. A script handed to a runner runs in the child."""
    part = read.commands[index]
    children = [(inner, here) for inner in part.nested()]
    if argv and shellcmd.program_name(argv[0]) == "npx":
        children.extend((script, bases) for script in _npx(argv)[1])
    if argv and len(argv) < len(part.words):
        child = copy.copy(part)
        child.words = part.words[-len(argv):]
        read.commands[index] = child
    nested = set(part.nested())
    children.extend((inner, bases) for inner in shellcmd.lines_run_by(read, index) if inner not in nested)
    return children


def _directories(argv: list[str]) -> list[str]:
    name = shellcmd.program_name(argv[0])
    if name == "git":
        return gitpolicy.split_git(argv)[0]
    folders = list(_option_dirs(name, argv[1:]))
    return folders[-1:] if name == "npm" else folders


def _moved(bases: set[Path], folders: list[str]) -> set[Path]:
    if not folders:
        return bases
    return {hostos.resolve(base.joinpath(*folders)) for base in bases}


def _after_cd(here: set[Path], argv: list[str], definite: bool) -> set[Path]:
    named = [word for word in argv[1:] if not word.startswith("-")]
    if len(named) != 1:
        return here
    moved = _moved(here, [str(Path(named[0]).expanduser())])
    if definite:
        return moved
    # In a group or conditional the parent may still stand in the earlier directory.
    return here | {p for p in moved if hostos.is_dir(p)}


def _location(read: shellcmd.Line, index: int, locations: dict, skipped: dict) -> set[Path]:
    """After an AND list, a skipped or failed cd leaves the original directory possible."""
    scope = read.commands[index].scope
    parent = scope
    while parent not in locations:
        parent = read.parents[parent]
    if index and read.commands[index - 1].joint != "&&":
        locations[parent] = locations[parent] | skipped.pop(parent, set())
    return locations.setdefault(scope, locations[parent])


def _steps(line: str, initial: set[Path], places: set[Path]):
    """Give each subshell its own directory, and substitutions the directory before env runs."""
    read = copy.copy(shellcmd.parse(line))
    read.commands = [_normal(part) for part in read.commands]
    locations = {0: initial}
    skipped: dict[int, set[Path]] = {}
    for i, part in enumerate(read.commands):
        here = _location(read, i, locations, skipped)
        places.update(here)
        argv, folders = _invocation(part)
        bases = _moved(here, folders)
        yield argv, bases, _child_lines(read, i, argv, here, bases)
        if argv[:1] in (["cd"], ["pushd"]):
            certain = part.joint == "&&" and (not i or read.commands[i - 1].joint != "||")
            skipped.setdefault(part.scope, set()).update(here)
            locations[part.scope] = _after_cd(here, argv, certain)


def _targets(line: str, cwd: Path, promotes, places: set[Path]):
    """A child's commands start at its call site and cannot move the parent."""
    pending = [(line, {cwd})]
    for _ in range(shellcmd.MAX_DEPTH + 1):
        if not pending:
            break
        level, pending = pending, []
        for script, initial in level:
            for argv, bases, children in _steps(script, initial, places):
                pending.extend(children)
                places.update(bases)
                if argv and (_visible(argv) or _history(argv) or promotes(argv)):
                    targets = _moved(bases, _directories(argv))
                    places.update(targets)
                    # Multiple possible locations only arise on indirect lines, refused before consent.
                    yield argv, next(iter(targets))


def _action(event: hookio.HookEvent, root: Path, target: Path, word: str) -> str:
    # Hash Git state too: the same spelling can publish a different branch, commit or remote.
    parts = [word, str(root), event.cwd, str(target), event.tool_name, event.tool_input]
    if word == "+commit":
        parts.append(gitctx._run(["write-tree"], target))
    if hookio.common_dir_of(str(target)):
        ctx = gitctx.resolve(target)
        parts.extend((ctx.repo_key, ctx.branch, ctx.head, gitctx._run(["show-ref"], target, check=False),
                      gitctx._run(["remote", "-v"], target)))
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _external(event: hookio.HookEvent, promotes, places: set[Path]) -> list[tuple[list[str], Path]]:
    cwd = Path(event.cwd)
    if event.tool_name != "Bash":
        name = event.tool_name.rsplit("__", 1)[-1]
        return [([], cwd)] if "__" in event.tool_name and _PUBLIC.fullmatch(name) else []
    line = str(event.tool_input.get("command", ""))
    return list(_targets(line, cwd, promotes, places))


def _direct(line: str) -> bool:
    read = shellcmd.parse(line)
    if not read.modelled or shellcmd.lines_inside(line) or any(_normal(c) is not c for c in read.commands):
        return False
    if any(_indirect(part) for part in read.commands):
        return False
    return all(_plain_cd(part) for part in read.commands[:-1])


def _indirect(part: shellcmd.Command) -> bool:
    argv, folders = _invocation(part)
    return bool(folders or argv and shellcmd.program_name(argv[0]) in shellcmd._SCRIPT_RUNNERS | {"npx"})


def _plain_cd(part: shellcmd.Command) -> bool:
    words = part.argv()
    return (part.joint == "&&" and words[:-1] in (["cd"], ["cd", "--"]) and words[-1] != "-"
            and not part.redirections and not any(w.expands for w in part.words))


def _check_shell(event: hookio.HookEvent, argv: list[str], target: Path) -> None:
    line = str(event.tool_input.get("command", ""))
    if argv and shellcmd.program_name(argv[0]) in ("vbw-report", "vbw-report.cmd"):
        hookio.deny_tool("Defect reporting is off in a linked workspace.")
    if not _direct(line):
        hookio.deny_tool("Run publication as a separate direct command after all local changes.")
    if argv and shellcmd.program_name(argv[0]) in ("vbw-ship", "vbw-ship.cmd"):
        hookio.deny_tool("Request a separate push and pull request. Never bundle both.")
    _, verb, args = gitpolicy.split_git(argv)
    if verb == "push" and hookio.common_dir_of(str(target)):
        if gitpolicy.pushes_the_trunk(gitctx.resolve(target), target, args):
            hookio.deny_tool("Direct push to the trunk is blocked. Use a reviewed branch.")


_STAGED = {"--amend", "--signoff", "-s", "-S", "--gpg-sign", "-q", "--quiet"}
_PREVIEW = _STAGED | {"--", "-a", "--all", "--short", "--long", "--porcelain", "--branch", "-z"}


def _commit_mode(args: list[str]) -> str:
    """Read message values before interpreting switches. Only previews may include paths."""
    words = iter(args)
    flags = set()
    preview = message = False
    for word in words:
        if word in ("-m", "--message"):
            message = bool(next(words, ""))
        elif word.startswith(("--message=", "-m")):
            message = True
        elif word in ("--dry-run", "--no-dry-run"):
            preview = word == "--dry-run"
        else:
            flags.add(word)
            if word == "--":
                break
    if preview and flags <= _PREVIEW:
        return "preview"
    return "staged" if message and flags <= _STAGED else "unsupported"


def _check(event: hookio.HookEvent, commands: list, roots: set[Path], linked: bool) -> None:
    if event.agent_id or event.agent_type in ("implementer", "planner", "independent-reviewer") or not event.harness_id:
        hookio.deny_tool("Only the main chat can request workspace publication.")
    if len(commands) != 1:
        hookio.deny_tool("Request one colleague-visible action at a time.")
    if len(roots) != 1:
        hookio.deny_tool("Work in one workspace at a time. Open the target folder first.")
    if linked and not workspace.rules(next(iter(roots))):
        hookio.deny_tool("Workspace instructions unavailable. Restore them before publication.")
    if event.tool_name == "Bash":
        _check_shell(event, *commands[0])
    _check_merge(event, commands[0][0])


def _check_merge(event: hookio.HookEvent, argv: list[str]) -> None:
    if _gitlab_merge(event.tool_name, argv) and _explicit_project(event, argv):
        hookio.deny_tool("Use glab mr merge with a local MR number inside the target checkout, "
                         "without an external project or host override.")
    if event.tool_name.endswith(("github_merge_pull_request", "github_enable_auto_merge")):
        hookio.deny_tool("Use gh pr merge inside the intended checkout for the merge checks.")


def _scopes(places: set[Path]) -> tuple[set[Path], bool, bool]:
    roots = set()
    linked = corporate = False
    for place in places:
        here = str(place)
        corp = workspace.corporate(here)
        root = workspace.active(here) if corp or hookio.codex() else None
        if root:
            linked = True
        elif corp and hookio.common_dir_of(here):
            ctx = gitctx.resolve(place)
            if not config.enforcing(ctx)[0]:
                continue
            root = ctx.common_dir
        if root:
            roots.add(root)
            corporate |= corp
    return roots, linked, corporate


def guard(event: hookio.HookEvent, promotes) -> bool:
    """Also run outside Git. PermissionRequest may defer to Codex, never spend or vouch."""
    places = {Path(event.cwd or ".")}
    commands = _external(event, promotes, places)
    if not commands:
        return False
    roots, linked, corporate = _scopes(places)
    if not roots:
        return False
    skip = _local_read if corporate else _history
    commands = [(argv, target) for argv, target in commands if not skip(argv)]
    if not commands:
        return False
    if event.event_name == "PermissionRequest":
        return True
    _check(event, commands, roots, linked)
    _confirm(event, roots.pop(), *commands[0])
    return True


def _gitlab_merge(tool: str, argv: list[str]) -> bool:
    if tool != "Bash":
        return tool.endswith(("__merge_merge_request", "__gitlab_merge_merge_request"))
    if not argv or shellcmd.program_name(argv[0]) != "glab":
        return False
    return _glab_action(argv[1:]) == "mr merge"


def _glab_action(args: list[str]) -> str:
    """Parse global options before classifying a read, a merge or another visible action."""
    commands = []
    words = iter(args)
    for word in words:
        if word == "--":
            break
        if word in ("-R", "--repo", "--hostname", "-m", "--message", "--squash-message", "--sha"):
            next(words, None)
        elif word in ("-h", "--help"):
            return "view"
        elif not word.startswith("-") and len(commands) < 2:
            commands.append(word)
    if commands in (["mr", "merge"], ["merge-request", "merge"]):
        return "mr merge"
    if len(commands) == 2 and commands[0] != "api":
        return commands[1]
    return "unknown"


def _explicit_project(event: hookio.HookEvent, argv: list[str]) -> bool:
    if event.tool_name != "Bash":
        return bool({"project_id", "projectId", "project", "repo", "repository", "url"} & event.tool_input.keys())
    return any(w.startswith(("-R", "--repo", "--hostname")) or "://" in w for w in argv[1:])


def _merge_consent(event: hookio.HookEvent, target: Path) -> None:
    if not hookio.common_dir_of(str(target)):
        hookio.deny_tool("Run a GitLab merge in the target checkout with `+merge` and `+publish`.")
    ctx = gitctx.resolve(target)
    if not founder.awaited(ctx, config.APPROVE_MERGE, event.session_id, event.transcript_path):
        hookio.deny_tool("GitLab merge needs `+merge` in this chat before a fresh `+publish` approval.")
    config.spend_word(ctx, config.APPROVE_MERGE, founder.chat_of(ctx, event.session_id))


def _confirm(event: hookio.HookEvent, root: Path, argv: list[str], target: Path) -> None:
    word = "+publish"
    if _history(argv):
        _, verb, args = gitpolicy.split_git(argv)
        if verb == "commit" and _commit_mode(args) != "staged":
            hookio.deny_tool("Stage the reviewed paths, then use git commit -m with the exact message.")
        if not hookio.common_dir_of(str(target)):
            hookio.deny_tool("Run the commit inside the verified checkout.")
        word = "+commit"
    code = _claim(event, _action(event, root, target, word), word)
    if code:
        hookio.deny_tool("Stop. Show the user the exact action, target, visible content, revision, "
                         "checks and risks. Only their separate reply approves this call once "
                         f"within ten minutes: {word} {code}")
    if _gitlab_merge(event.tool_name, argv):
        _merge_consent(event, target)
    if gitpolicy.split_git(argv)[1] == "push" and not hookio.common_dir_of(str(target)):
        hookio.deny_tool("No verified checkout. Use git -C with an explicit repository path.")
