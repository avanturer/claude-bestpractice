#!/usr/bin/env bash
# claude-bestpractice installer. One command, no configuration, works in any repository.
#
#   curl -fsSL https://raw.githubusercontent.com/avanturer/claude-bestpractice/HEAD/install.sh | bash
#
# or, from a clone:
#
#   ./install.sh
#
# Everything is idempotent. Running it twice changes nothing the second time.

set -euo pipefail

REPO_URL="${CLAUDE_BESTPRACTICE_REPO:-https://github.com/avanturer/claude-bestpractice.git}"
INSTALL_DIR="${CLAUDE_BESTPRACTICE_DIR:-$HOME/.claude-bestpractice}"
MARKETPLACE="claude-bestpractice"
PLUGIN="bestpractice"
# The plugin's id until 2.0.0, when Claude Code 2.1.289 reserved plugin names that start
# `claude-`. Taken out before the new one goes in, so the two never run side by side.
FORMER_PLUGIN="claude-bestpractice"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
dim()  { printf '\033[2m%s\033[0m\n' "$*"; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || die "git is required"
command -v claude >/dev/null 2>&1 || die "the claude CLI is required — see https://code.claude.com"

# python3 only. Every executable in plugin/bin/ carries `#!/usr/bin/env python3`, so a
# machine where only `python` exists would pass this check and then have every single
# gate fail to launch — installed, reported working, enforcing nothing.
# MIN_PYTHON in plugin/lib/claude_bestpractice/__init__.py, written out because this runs before
# the clone; tests/test_an_old_python_is_told_to_upgrade.py holds the two together.
FLOOR="3.10"
PY=""
if command -v python3 >/dev/null 2>&1 &&
   python3 -c "import sys; sys.exit(0 if sys.version_info >= tuple(map(int, '$FLOOR'.split('.'))) else 1)" 2>/dev/null; then
  PY=python3
fi
if [ -z "$PY" ]; then
  # A python3 that is too old is not a missing one. Told "found \`python\` but not
  # \`python3\`" over a 3.8 python3, the founder was handed a symlink that changes nothing:
  # the old python3 is still the first one `env` finds.
  if command -v python3 >/dev/null 2>&1; then
    die "the first python3 on PATH is $(python3 --version 2>&1) at $(command -v python3), and
  $FLOOR or newer is required. Every gate here is launched by \`env python3\`, so that is the
  one that has to be new enough: put a newer python3 ahead of it on PATH, then run this again."
  fi
  if command -v python >/dev/null 2>&1; then
    die "found \`python\` but not \`python3\`. Every gate here is launched by \`env python3\`,
  so they would install and then never run. Install python3, or symlink it:
    ln -s \"\$(command -v python)\" ~/.local/bin/python3"
  fi
  die "python $FLOOR or newer is required (no other dependency is)"
fi

bold "claude-bestpractice"
dim  "python: $($PY --version 2>&1) · claude: $(claude --version 2>&1 | head -1)"

# ---------------------------------------------------------------- fetch or update
if [ -d "$INSTALL_DIR/.git" ]; then
  dim "updating $INSTALL_DIR"
  # Unguarded under `set -e`, an offline machine aborted the whole installer with a raw
  # git error and exit 128 — on a re-run whose only purpose was to re-register a copy
  # that was already on disk and perfectly usable. Being unable to reach the network is
  # not a reason to refuse to install what has already been downloaded.
  #
  # Fast-forward only. A hard reset to origin/HEAD came first here, and it threw away a
  # commit and an uncommitted edit made in this directory with nothing said but
  # "updating". Whatever git will not fast-forward over is kept, and said to be.
  if git -C "$INSTALL_DIR" fetch --quiet origin 2>/dev/null; then
    git -C "$INSTALL_DIR" pull --quiet --ff-only 2>/dev/null \
      || dim "work of your own in $INSTALL_DIR does not fast-forward to origin — kept, and installing the checkout as it stands"
  else
    dim "offline or origin unreachable — installing the copy already here"
  fi
elif [ -f "$(dirname "$0")/plugin/.claude-plugin/plugin.json" ]; then
  # Running from a clone: install in place rather than fetching a second copy.
  INSTALL_DIR="$(cd "$(dirname "$0")" && pwd)"
  dim "installing from $INSTALL_DIR"
else
  dim "cloning into $INSTALL_DIR"
  git clone --quiet --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

# The POSIX gates only. A clone made under a umask that drops the executable bit has
# gates that cannot launch, so this is not optional — but `.cmd` shims are Windows batch
# files that nothing here executes, and chmodding them showed up as twenty modified files
# in `git status` when the installer was run from a founder's own clone. An installer
# whose first act is to dirty the repository it was run from has no business shipping in
# a product whose entire premise is state you can check.
find "$INSTALL_DIR/plugin/bin" -maxdepth 1 -type f ! -name '*.cmd' \
    -exec chmod +x {} + 2>/dev/null || true

# ------------------------------------------------------------------ prove it works
# The gates are proven by attempting known-bad actions BEFORE anything is registered.
# Installing a plugin whose gates silently do nothing is worse than not installing it.
bold "verifying"
# mktemp, not a fixed /tmp path: a predictable name that an attacker (or a stale
# symlink) already created is followed by the redirect, truncating whatever it points at.
DOCTOR_LOG="$(mktemp -t claude-bp-doctor.XXXXXX)"
trap 'rm -f "$DOCTOR_LOG" "${LOG:-}"' EXIT
if ! "$PY" "$INSTALL_DIR/plugin/bin/claude-bp-doctor" >"$DOCTOR_LOG" 2>&1; then
  cat "$DOCTOR_LOG"
  die "the doctor failed — refusing to install gates that do not fire"
fi
dim "$(tail -1 "$DOCTOR_LOG")"

# ---------------------------------------------------------------------- register
# The CLI installs a COPY into its own plugin cache, pinned to a commit. So a second run
# over new source used to leave the old gates running while the doctor certified the new
# ones and the script printed "installed" — an update mechanism that updated nothing.
# `update` is what refreshes the cache; `install` on an existing plugin is a no-op.
bold "registering"
if ! claude plugin marketplace add "$INSTALL_DIR" >/dev/null 2>&1; then
  claude plugin marketplace update "$MARKETPLACE" >/dev/null 2>&1 \
    || dim "marketplace already registered"
fi

# `claude plugin list` indents and bullets its entries, so a "^name@" grep never matched
# and the upgrade branch was dead. Matched after whitespace instead, because the current id
# is the tail of the former one: `bestpractice@…` alone also matches `claude-bestpractice@…`.
# `update` is also a no-op when the version string has not changed, which is exactly the
# case during development — so uninstall and reinstall, which does refresh the cache.
LOG="$(mktemp -t claude-bestpractice-register.XXXXXX)"
listed() { claude plugin list 2>/dev/null | grep -qE "[[:space:]]$1@${MARKETPLACE}([[:space:]]|\$)"; }
if listed "$FORMER_PLUGIN"; then
  dim "taking out ${FORMER_PLUGIN}@${MARKETPLACE}, which this version replaces"
  claude plugin uninstall "${FORMER_PLUGIN}@${MARKETPLACE}" >"$LOG" 2>&1 || true
fi
if listed "$PLUGIN"; then
  dim "refreshing the installed copy"
  claude plugin uninstall "${PLUGIN}@${MARKETPLACE}" >"$LOG" 2>&1 || true
fi
claude plugin install "${PLUGIN}@${MARKETPLACE}" >"$LOG" 2>&1 \
  || { cat "$LOG"; die "could not install the plugin"; }

# Prove the registered COPY is the code the doctor just verified. The doctor ran against
# the source tree; the CLI executes a pinned copy in its own cache, and a run that
# certified one while shipping the other is worse than no check at all.
# Content only, never paths: the CLI stores its copy under a version directory, so
# hashing relative paths compared `plugin/x` against `1.0.0/plugin/x` and every install
# aborted on byte-identical trees. What matters is that the same code is there.
FINGERPRINT="$("$PY" - "$INSTALL_DIR/plugin" <<'EOF'
import hashlib, pathlib, sys
root = pathlib.Path(sys.argv[1])
digests = sorted(
    hashlib.sha256(p.read_bytes()).hexdigest()
    for p in root.rglob("*")
    if p.is_file() and "__pycache__" not in p.parts
)
print(hashlib.sha256("\n".join(digests).encode()).hexdigest())
EOF
)"
# ASK THE CLI where it put the copy. Do not go looking for it.
#
# Two rounds of this check were wrong in the same way. Searching by `-name claude-bestpractice`
# cannot work at all: the cache is `cache/<marketplace>/<plugin>/<version>/`, MARKETPLACE and
# PLUGIN were both the literal string "claude-bestpractice" until 2.0.0, and the matching
# directories are version-UNSCOPED — so `cache/claude-bestpractice` and `cache/claude-bestpractice/claude-bestpractice`
# hash identically, and after one version bump either of them hashes both versions at
# once against a source tree containing one. Neither "-print -quit" nor "newest by mtime"
# fixes that; the search itself is the bug, whatever the two names are.
#
# `installed_plugins.json` carries `installPath`, which is the exact versioned directory
# the CLI actually executes from. That is the only thing worth fingerprinting.
CACHED="$("$PY" - "$HOME/.claude/plugins/installed_plugins.json" "${PLUGIN}@${MARKETPLACE}" <<'EOF'
import json, pathlib, sys
registry = pathlib.Path(sys.argv[1])
try:
    entries = json.loads(registry.read_text()).get("plugins", {}).get(sys.argv[2], [])
except (OSError, ValueError, AttributeError):
    entries = []
paths = [e.get("installPath", "") for e in entries if isinstance(e, dict)]
print(next((p for p in paths if p and pathlib.Path(p).is_dir()), ""))
EOF
)"
if [ -n "$CACHED" ]; then
  CACHED_FINGERPRINT="$("$PY" - "$CACHED" <<'EOF'
import hashlib, pathlib, sys
root = pathlib.Path(sys.argv[1])
digests = sorted(
    hashlib.sha256(p.read_bytes()).hexdigest()
    for p in root.rglob("*")
    if p.is_file() and "__pycache__" not in p.parts
)
print(hashlib.sha256("\n".join(digests).encode()).hexdigest())
EOF
)"
  if [ "$FINGERPRINT" != "$CACHED_FINGERPRINT" ]; then
    # The remedy has to be runnable. It used to end in "$0", which under the install form
    # the README actually documents — `curl -fsSL … | bash` — expands to the literal word
    # `bash`: a founder who followed it uninstalled the plugin and was dropped into an
    # interactive subshell. Print the documented command instead of guessing at $0.
    die "the registered copy at $CACHED is NOT the code just verified.
  Clear the cache and re-install:
    claude plugin uninstall ${PLUGIN}@${MARKETPLACE}
    rm -rf \"\$HOME/.claude/plugins/cache/${MARKETPLACE}\"
    curl -fsSL https://raw.githubusercontent.com/avanturer/claude-bestpractice/HEAD/install.sh | bash"
  fi
  dim "registered copy matches the verified source"
fi

# The plugin's bin/ is on the Bash tool's PATH inside a session automatically. This
# symlink is only so the commands also work in the founder's own terminal.
LINK_DIR="$HOME/.local/bin"
mkdir -p "$LINK_DIR"
# Derived from what is actually in bin/, never from a list kept in step by hand. The
# hand-kept list is how this shipped linking `claude-bestpractice`, which does not exist
# — a dangling symlink — while never linking `claude-bp`, which does and is the
# dispatcher. Every command the installer's own closing message tells you to run was
# `command not found`. The list had simply not been updated when the commands were
# renamed, and nothing checked that a link pointed at a real file.
#
# The rule is the naming convention: user commands are `claude-bp` and `claude-bp-*`,
# gates are bare event names (`pre-tool`, `session-start`) that nobody should invoke by
# hand and that have no business on a founder's PATH.
for target in "$INSTALL_DIR"/plugin/bin/claude-bp "$INSTALL_DIR"/plugin/bin/claude-bp-*; do
  case "$target" in *.cmd) continue ;; esac
  [ -f "$target" ] || continue
  ln -sf "$target" "$LINK_DIR/$(basename "$target")"
done

# ------------------------------------------------------------------------ codex
# Where codex is on this machine the plugin goes into it too, with no click: added from this
# clone, its hooks and this repository trusted, its agent roles and approval settings in place
# (card 0285). A session start keeps it there at every new version; `claude-bp codex remove`
# takes all of it out.
if command -v codex >/dev/null 2>&1 && [ -f "$INSTALL_DIR/plugin/bin/claude-bp" ]; then
  bold "codex"
  "$PY" "$INSTALL_DIR/plugin/bin/claude-bp" codex install --source "$INSTALL_DIR" \
    || dim "codex: not every step went through; \`claude-bp codex status\` says what is there"
fi

echo
bold "installed"
cat <<TEXT

  $INSTALL_DIR

  Plugin changes take effect in your NEXT session, not this one.

  In any repository:
    claude-bp init      derive the knowledge layer from the code that is there
    claude-bp status    what is known, in flight, planned and enforced
    claude-bp doctor    prove every gate still fires

  Inside a Claude session:
    /bestpractice:status   the same view, read by the agent
    /bestpractice:plan     the work ledger
    /bestpractice:review   fresh-context review of the current diff

TEXT

case ":$PATH:" in
  *":$LINK_DIR:"*) ;;
  *) dim "add $LINK_DIR to PATH to use these outside a Claude session" ;;
esac
