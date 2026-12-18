"""One user confirmation for one visible Codex action in a registered workspace."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from pathlib import Path

from . import founder, gitctx, gitpolicy, hookio, hostos, shellcmd, store, workspace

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
    key = hashlib.sha256(event.harness_id.encode()).hexdigest()
    return workspace.registry().parent / "publish" / f"{key}.json"


def _fresh(record) -> bool:
    return (isinstance(record, dict) and isinstance(record.get("at"), int)
            and 0 <= time.time() - record["at"] < _TTL)


def capture(event: hookio.HookEvent) -> None:
    """Only a standalone user reply can arm the pending action. Another turn cancels it."""
    if not hookio.codex() or event.agent_id or not event.harness_id:
        return
    path = _path(event)
    if not hostos.is_file(path):
        return
    with store.file_lock(path.with_suffix(".lock")):
        record = store.read_json(path)
        prompt = event.prompt.strip()
        if (_fresh(record) and record.get("code") and prompt == founder.founders_word(prompt).strip()
                and prompt == "+publish " + record["code"]):
            del record["code"]
            record["approved"] = True
            store.write_json(path, record)
        else:
            hostos.unlink(path)


def _claim(event: hookio.HookEvent, action: str) -> str:
    """Issue a challenge or consume its grant under the same lock, storing no command or text."""
    path = _path(event)
    with store.file_lock(path.with_suffix(".lock")):
        record = store.read_json(path)
        if _fresh(record) and record.get("approved") is True and record.get("action") == action:
            hostos.unlink(path)
            return ""
        code = secrets.token_hex(6)
        store.write_json(path, {"at": int(time.time()), "code": code, "action": action})
        return code


def _remote(program: str, args: list[str]) -> bool:
    if program in ("gh", "glab"):
        return len(args) < 2 or args[0] == "api" or args[1] not in _READS
    if program == "docker":
        return bool({"push", "login", "--push", "deploy", "publish"} & set(args))
    if program in _REMOTE:
        return not args or args[0] not in _READS
    if program in ("npm", "pnpm", "yarn", "uv", "cargo", "poetry", "make", "just"):
        return bool({"publish", "deploy", "release", "push", "ship"} & set(args))
    return program in _SEND


def _program(argv: list[str]) -> list[str]:
    """Identify the executable behind a launcher, including the plugin's own CLIs."""
    name = shellcmd.program_name(argv[0])
    if name in {"uv", "poetry", "pipenv", "pdm", "hatch", "rye", "npx", "pnpx", "bunx"}:
        for i, word in enumerate(argv[1:], 1):
            if shellcmd.program_name(word) in _REMOTE | _SEND | {"git"}:
                return argv[i:]
    if name.startswith("python"):
        for i, word in enumerate(argv[1:], 1):
            if not word.startswith("-"):
                return argv[i:] if shellcmd.program_name(word) == "vbw-ship" else argv
    return argv


def _visible(argv: list[str]) -> bool:
    if gitpolicy.split_git(argv)[1] in ("push", "send-email", "send-pack", "request-pull"):
        return True
    program = shellcmd.program_name(argv[0])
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


def _targets(line: str, cwd: Path, promotes, places: set[Path]):
    """Include nested targets in the scope check, even when the command must be split."""
    here = cwd
    for part in _commands(line):
        if part[0] == "cd":
            named = [word for word in part[1:] if not word.startswith("-")]
            if len(named) == 1:
                here = hostos.resolve(here / Path(named[0]).expanduser())
                places.add(here)
            continue
        argv = _program(part)
        if _visible(argv) or promotes(argv):
            target = hostos.resolve(here.joinpath(*gitpolicy.split_git(argv)[0]))
            places.add(target)
            yield argv, target


def _action(event: hookio.HookEvent, root: Path, target: Path) -> str:
    # Hash Git state too: the same spelling can publish a different branch, commit or remote.
    parts = [str(root), event.cwd, str(target), event.tool_name, event.tool_input]
    if hookio.common_dir_of(str(target)):
        ctx = gitctx.resolve(target)
        parts.extend((ctx.repo_key, ctx.branch, ctx.head, gitctx._run(["show-ref"], target, check=False),
                      gitctx._run(["remote", "-v"], target)))
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _wrapper_dirs(line: str, cwd: Path):
    for part in shellcmd.parse(line).commands:
        words = part.argv()
        if not words or shellcmd.program_name(words[0]) not in ("env", "sudo"):
            continue
        for i, word in enumerate(words):
            if word in ("-C", "-D", "--chdir") and i + 1 < len(words):
                yield hostos.resolve(cwd / words[i + 1])
            elif word.startswith("--chdir="):
                yield hostos.resolve(cwd / word.split("=", 1)[1])


def _external(event: hookio.HookEvent, promotes, places: set[Path]) -> list[tuple[list[str], Path]]:
    cwd = Path(event.cwd)
    if event.tool_name != "Bash":
        name = event.tool_name.rsplit("__", 1)[-1]
        return [([], cwd)] if "__" in event.tool_name and _PUBLIC.fullmatch(name) else []
    line = str(event.tool_input.get("command", ""))
    places.update(_wrapper_dirs(line, cwd))
    return list(_targets(line, cwd, promotes, places))


def _direct(line: str, cwd: Path) -> bool:
    read = shellcmd.parse(line)
    if not read.modelled or shellcmd.lines_inside(line) or any(_wrapper_dirs(line, cwd)):
        return False
    return all(part.joint == "&&" and part.tokens[:1] == ["cd"] and not any(w.expands for w in part.words)
               for part in read.commands[:-1])


def _check_shell(event: hookio.HookEvent, argv: list[str], target: Path) -> None:
    line = str(event.tool_input.get("command", ""))
    if not _direct(line, Path(event.cwd)):
        hookio.deny_tool("Run publication as a separate direct command after all local changes.")
    if argv and shellcmd.program_name(argv[0]) in ("vbw-ship", "vbw-ship.cmd"):
        hookio.deny_tool("Request a separate push and pull request. Never bundle both.")
    _, verb, args = gitpolicy.split_git(argv)
    if verb == "push" and hookio.common_dir_of(str(target)):
        if gitpolicy.pushes_the_trunk(gitctx.resolve(target), target, args):
            hookio.deny_tool("Direct push to the trunk is blocked. Use a reviewed branch.")


def _check(event: hookio.HookEvent, commands: list, roots: set[Path]) -> None:
    if event.agent_id or not event.harness_id:
        hookio.deny_tool("Only the main chat can request workspace publication.")
    if len(commands) != 1:
        hookio.deny_tool("Request one colleague-visible action at a time.")
    if len(roots) != 1:
        hookio.deny_tool("Work in one workspace at a time. Open the target folder first.")
    if not workspace.rules(next(iter(roots))):
        hookio.deny_tool("Workspace instructions unavailable. Restore them before publication.")
    if event.tool_name == "Bash":
        _check_shell(event, *commands[0])
    if event.tool_name.endswith(("github_merge_pull_request", "github_enable_auto_merge")):
        hookio.deny_tool("Use gh pr merge inside the intended checkout for the merge checks.")


def guard(event: hookio.HookEvent, promotes) -> bool:
    """Also run outside Git. PermissionRequest may defer to Codex, never spend or vouch."""
    if not hookio.codex() or not hostos.is_file(workspace.registry()):
        return False
    places = {Path(event.cwd)}
    commands = _external(event, promotes, places)
    if not commands:
        return False
    roots = {root for place in places if (root := workspace.active(str(place)))}
    if not roots:
        return False
    if event.event_name == "PermissionRequest":
        return True
    _check(event, commands, roots)
    _confirm(event, roots.pop(), *commands[0])
    return True


def _confirm(event: hookio.HookEvent, root: Path, argv: list[str], target: Path) -> None:
    code = _claim(event, _action(event, root, target))
    if code:
        hookio.deny_tool("Stop. Show the user the exact action, target, visible content, revision, "
                         "checks and risks. Only their separate reply approves this call once "
                         f"within ten minutes: +publish {code}")
    if gitpolicy.split_git(argv)[1] == "push" and not hookio.common_dir_of(str(target)):
        hookio.deny_tool("No verified checkout. Use git -C with an explicit repository path.")
