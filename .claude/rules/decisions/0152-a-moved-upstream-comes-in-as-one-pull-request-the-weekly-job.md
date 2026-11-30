---
title: A moved upstream comes in as one pull request the weekly job opens
paths: tools/refresh_upstream.py,tools/vendor_skill.py,tools/check_upstream.py,.github/workflows/upstream.yml
date: 2026-11-30
---

## Decision
**Each week the upstream job rebuilds every moved pack skill from `tools/vendored.json`, bumps its
pack, and opens or updates one pull request on `upstream-refresh`**, the upstream's commits quoted
as text with the compare link and any licence change named (`tools/refresh_upstream.py`). Only
what it could not rebuild goes into an issue. **No workflow merges or approves**; a test holds every
workflow to that. `vendor_skill.py` refuses a symlink or a `../` path that leaves the upstream's
clone. Revises the "files an issue" of decisions 0100 and 0101.

A copy the job fails to rebuild is put back as shipped and named in the issue; the tool breaking
pushes nothing. **No shipped skill runs a package fetched at run time unasked** (`npx --yes`,
`npm exec`, `dlx`): expo-upgrade's move to `npx --yes @expo/agent-cli@latest` is patched back to
the project's own `npx expo` (`tools/vendor_patches/expo-upgrade.patch`), kept across refreshes.

## Why
#449: four copies moved; refreshing them was a clone and a command each, by hand, every week. The
refresh is mechanical; the review of what a third party wrote into skills every user loads is not,
and stays with a session before merge.

## Rejected
- **Merging the refresh automatically.** Third-party text into every session, read by nobody.

## Cost accepted
The job holds write access to contents and pull requests. Opening the pull request needs the
repository setting "Allow GitHub Actions to create and approve pull requests"; until it is on,
the issue names the `gh pr create` to run.
