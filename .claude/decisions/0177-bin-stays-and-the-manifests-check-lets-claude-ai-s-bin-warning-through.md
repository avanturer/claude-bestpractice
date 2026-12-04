---
title: bin/ stays, and the manifests check lets claude.ai's bin/ warning through
paths: tools/check_manifests.py, plugin/bin
date: 2026-12-04
---

## Decision
**The plugin keeps its executables in `plugin/bin/`.** `tools/check_manifests.py` lets exactly
one `claude plugin validate --strict` warning through, `ALLOWED_WARNING`: path `bin`, message
opening "claude.ai refuses a plugin with files in its bin/ folder". It is matched against the
`path: message` line the CLI prints, only among warnings; the same words as an error, another
warning about `bin`, or any other warning still fail. The pass line names the target it was
seen on and why it is allowed.

## Why
Claude Code 2.1.336 added the warning: claude.ai's catalog refuses a plugin with files in `bin/`,
though Claude Code loads it. Under `--strict` it failed `make manifests`, and with it check-fast,
check and the pre-push, on every branch. This plugin is installed from its own marketplace, not
published on claude.ai, and `bin/` is how Claude Code puts a plugin's commands on PATH: the
hooks run from it, and `claude-bp-*` and every `!` line of the commands find it by name.

## Rejected
- **Moving the files and running them by path**, as the warning suggests: every `claude-bp-*` the
  founder and the sessions type would leave PATH, and every `!` line would change to a path, for a catalog the plugin is not in.
- **Matching a code**: 2.1.336 gives the warning `"code": null`, and `--json` has no other id.
- **Dropping `--strict`, or letting every warning about `bin` through**: `--strict` is how a new
  refusal (2.1.289's reserved name) reached this repository the day it shipped.

## Cost accepted
A reworded warning fails the check again until the match is updated. Publishing on claude.ai
would need `bin/` emptied first, and this check would not say so.
