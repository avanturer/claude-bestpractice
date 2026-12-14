#!/usr/bin/env bash
# vibecode-bestway installer. One command, no configuration, works in any repository.
#
#   curl -fsSL https://raw.githubusercontent.com/avanturer/vibecode-bestway/HEAD/install.sh | bash
#
# or, from a clone:
#
#   ./install.sh
#
# Everything is idempotent. Running it twice changes nothing the second time.

set -euo pipefail

REPO_URL="${VIBECODE_BESTWAY_REPO:-https://github.com/avanturer/vibecode-bestway.git}"
INSTALL_DIR="${VIBECODE_BESTWAY_DIR:-$HOME/.vibecode-bestway}"
MARKETPLACE="vibecode-bestway"
PLUGIN="vibecode-bestway"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
dim()  { printf '\033[2m%s\033[0m\n' "$*"; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || die "git is required"
command -v claude >/dev/null 2>&1 || die "the claude CLI is required — see https://code.claude.com"

# python3 only. Every executable in plugin/bin/ carries `#!/usr/bin/env python3`, so a
# machine where only `python` exists would pass this check and then have every single
# gate fail to launch — installed, reported working, enforcing nothing.
# MIN_PYTHON in plugin/lib/vibecode_bestway/__init__.py, written out because this runs before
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

bold "vibecode-bestway"
dim  "python: $($PY --version 2>&1) · claude: $(claude --version 2>&1 | head -1)"

# ------------------------------------------------- an install under the plugin's old name
# Before 4.0.0 this installer cloned into a folder under the plugin's old name and linked the old
# commands. That clone moves here whole, the founder's own commits in it, and its links follow it.
# The old names are read from formerly.py, the one place that spells them: of the checkout this runs
# from, else of the install; with neither on disk yet, the clone is made first.
former() {
  [ -f "$1/plugin/lib/vibecode_bestway/formerly.py" ] || return 0
  "$PY" -c 'import runpy, sys; print(runpy.run_path(sys.argv[1]).get(sys.argv[2], ""))' \
    "$1/plugin/lib/vibecode_bestway/formerly.py" "$2" 2>/dev/null || true
}
HERE="$(dirname "$0")"
FRESH=""
if [ ! -d "$INSTALL_DIR/.git" ] && [ ! -f "$HERE/plugin/.claude-plugin/plugin.json" ]; then
  dim "cloning into $INSTALL_DIR"
  git clone --quiet --depth 1 "$REPO_URL" "$INSTALL_DIR"
  FRESH=1
fi
NAMES="$HERE"
[ -f "$NAMES/plugin/lib/vibecode_bestway/formerly.py" ] || NAMES="$INSTALL_DIR"
OLD_DIR=""
if [ -z "${VIBECODE_BESTWAY_DIR:-}" ]; then
  OLD_CLONE="$(former "$NAMES" HOME_CLONE)"
  if [ -n "$OLD_CLONE" ]; then OLD_DIR="$HOME/$OLD_CLONE"; fi
fi
if [ -n "$OLD_DIR" ] && [ -d "$OLD_DIR/.git" ]; then
  # A clone made a moment ago holds nothing of the founder's: the old one takes its place.
  if [ -n "$FRESH" ]; then rm -rf "$INSTALL_DIR"; FRESH=""; fi
  if [ -e "$INSTALL_DIR" ]; then
    dim "$OLD_DIR is left where it is: $INSTALL_DIR is there too"
  else
    mv "$OLD_DIR" "$INSTALL_DIR"
    dim "moved $OLD_DIR to $INSTALL_DIR, its commits with it"
    OLD_REPO="$(former "$NAMES" REPOSITORY)"
    ORIGIN="$(git -C "$INSTALL_DIR" remote get-url origin 2>/dev/null || true)"
    if [ -n "$OLD_REPO" ] && [ "${ORIGIN#*"$OLD_REPO"}" != "$ORIGIN" ]; then
      git -C "$INSTALL_DIR" remote set-url origin "$REPO_URL"
    fi
  fi
fi

# ---------------------------------------------------------------- fetch or update
if [ -n "$FRESH" ]; then
  :
elif [ -d "$INSTALL_DIR/.git" ]; then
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
else
  # Running from a clone: install in place rather than fetching a second copy.
  INSTALL_DIR="$(cd "$HERE" && pwd)"
  dim "installing from $INSTALL_DIR"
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
DOCTOR_LOG="$(mktemp -t vbw-doctor.XXXXXX)"
trap 'rm -f "$DOCTOR_LOG" "${LOG:-}"' EXIT
if ! "$PY" "$INSTALL_DIR/plugin/bin/vbw-doctor" >"$DOCTOR_LOG" 2>&1; then
  cat "$DOCTOR_LOG"
  die "the doctor failed — refusing to install gates that do not fire"
fi
dim "$(tail -1 "$DOCTOR_LOG")"

# ------------------------------------------------------------ off the old marketplace
# A machine whose Claude Code or Codex still holds the old marketplace is moved off it first, every
# value it holds carried (`vbw move-install`).
OLD_MARKET="$(former "$NAMES" MARKETPLACE)"
KNOWN="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/known_marketplaces.json"
CODEX_CONFIG="${CODEX_HOME:-$HOME/.codex}/config.toml"
if [ -n "$OLD_MARKET" ] && [ -f "$INSTALL_DIR/plugin/bin/vbw" ] \
   && { grep -qF "\"$OLD_MARKET\"" "$KNOWN" 2>/dev/null || grep -qF "[marketplaces.$OLD_MARKET]" "$CODEX_CONFIG" 2>/dev/null; }; then
  bold "moving off the old marketplace"
  "$PY" "$INSTALL_DIR/plugin/bin/vbw" move-install \
    || die "vbw move-install did not finish: what it printed above says why; run this again after"
fi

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
# and the upgrade branch was dead. Matched after whitespace instead, so that an id this one
# is the tail of is not taken for it.
# `update` is also a no-op when the version string has not changed, which is exactly the
# case during development — so uninstall and reinstall, which does refresh the cache.
LOG="$(mktemp -t vibecode-bestway-register.XXXXXX)"
listed() { claude plugin list 2>/dev/null | grep -qE "[[:space:]]$1@${MARKETPLACE}([[:space:]]|\$)"; }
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
# Two rounds of this check were wrong in the same way. Searching by `-name vibecode-bestway`
# cannot work at all: the cache is `cache/<marketplace>/<plugin>/<version>/`, MARKETPLACE and
# PLUGIN are one string (as they were before 2.0.0), and the matching directories are
# version-UNSCOPED — so `cache/<name>` and `cache/<name>/<name>` hash identically, and after one version bump either of them hashes both versions at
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
    curl -fsSL https://raw.githubusercontent.com/avanturer/vibecode-bestway/HEAD/install.sh | bash"
  fi
  dim "registered copy matches the verified source"
fi

# The plugin's bin/ is on the Bash tool's PATH inside a session automatically. This
# symlink is only so the commands also work in the founder's own terminal.
LINK_DIR="$HOME/.local/bin"
mkdir -p "$LINK_DIR"
# Derived from what is actually in bin/, never from a list kept in step by hand. The
# hand-kept list is how this shipped linking `vibecode-bestway`, which does not exist
# — a dangling symlink — while never linking `vbw`, which does and is the
# dispatcher. Every command the installer's own closing message tells you to run was
# `command not found`. The list had simply not been updated when the commands were
# renamed, and nothing checked that a link pointed at a real file.
#
# The rule is the naming convention: user commands are `vbw` and `vbw-*`,
# gates are bare event names (`pre-tool`, `session-start`) that nobody should invoke by
# hand and that have no business on a founder's PATH.
for target in "$INSTALL_DIR"/plugin/bin/vbw "$INSTALL_DIR"/plugin/bin/vbw-*; do
  case "$target" in *.cmd) continue ;; esac
  [ -f "$target" ] || continue
  ln -sf "$target" "$LINK_DIR/$(basename "$target")"
done
# A link into the clone that moved now leads into the moved one, where its command still is; a link
# into either that leads nowhere goes.
for link in "$LINK_DIR"/*; do
  [ -L "$link" ] || continue
  target="$(readlink "$link")"
  if [ -n "$OLD_DIR" ] && [ ! -e "$OLD_DIR" ] && [ "${target#"$OLD_DIR"/}" != "$target" ]; then
    moved="$INSTALL_DIR/${target#"$OLD_DIR"/}"
    if [ -e "$moved" ]; then ln -sf "$moved" "$link"; else rm -f "$link"; fi
  elif [ "${target#"$INSTALL_DIR"/}" != "$target" ] && [ ! -e "$link" ]; then
    rm -f "$link"
  fi
done

# ------------------------------------------------------------------------ codex
# Where codex is on this machine the plugin goes into it too, with no click: added from this
# clone, its hooks and this repository trusted, its agent roles and approval settings in place
# (card 0285). A session start keeps it there at every new version; `vbw codex remove`
# takes all of it out.
if command -v codex >/dev/null 2>&1 && [ -f "$INSTALL_DIR/plugin/bin/vbw" ]; then
  bold "codex"
  "$PY" "$INSTALL_DIR/plugin/bin/vbw" codex install --source "$INSTALL_DIR" \
    || dim "codex: not every step went through; \`vbw codex status\` says what is there"
fi

echo
bold "installed"
cat <<TEXT

  $INSTALL_DIR

  Plugin changes take effect in your NEXT session, not this one.

  In any repository:
    vbw init      derive the knowledge layer from the code that is there
    vbw status    what is known, in flight, planned and enforced
    vbw doctor    prove every gate still fires

  Inside a Claude session:
    /vibecode-bestway:status   the same view, read by the agent
    /vibecode-bestway:plan     the work ledger
    /vibecode-bestway:review   fresh-context review of the current diff

TEXT

case ":$PATH:" in
  *":$LINK_DIR:"*) ;;
  *) dim "add $LINK_DIR to PATH to use these outside a Claude session" ;;
esac
