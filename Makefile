.PHONY: check check-gates test-part test-part-run check-fast check-fast-steps replay replay-run test-run test-serial-run test-release-python-run replay-if-gates refusals checkup test test-serial test-release-python test-mod needs-pytest doctor lint budget docs knowledge slop ratchet shipped manifests payloads payloads-code-mode codex-agents clean help

PY := python3

# Every heavy target runs through this (card 0185): one at a time per working tree, a second one
# told which runs and since when, waiting for it and then reusing what it left. Not $(PY), which the
# suite's own tests stand a stub in for; the lock is the standard library's, on any python3.
ONE_AT_A_TIME = python3 tools/one_at_a_time.py

help:
	@echo "make check   - everything CI runs: lint, tests, doctor, budget"
	@echo "make test    - unit and end-to-end tests, across shards (tools/run_tests.py)"
	@echo "make test-serial - the same tests in one process, where state leaking between tests shows"
	@echo "make check-fast - every cheap check plus the sharded suite (~3 min, more when a gate parser changed and the replay runs; not the gate)"
	@echo "make replay     - this tree's gates vs the trunk's over the machine's real calls"
	@echo "make refusals   - each gate's refusals in two weeks of real sessions, and how many look wrong"
	@echo "make checkup    - live sessions of this tree on throwaway repos, before a release (a login, a few dollars)"
	@echo "make doctor  - prove each gate fires by attempting a known-bad action"
	@echo "make lint    - syntax check and the stdlib-only constraint"
	@echo "make docs    - the LLM-first documentation gate"
	@echo "make slop    - catch the code an LLM writes that a person would not"
	@echo "make ratchet - lower the structural budgets to what is actually there"
	@echo "make shipped - refuse a change to plugin/ that no installed copy could receive"
	@echo "make manifests - ask the claude CLI on this machine to validate both manifests"
	@echo "make knowledge - validate the decided layer and refresh its index"
	@echo "make budget  - assert the always-on context budget is not exceeded"
	@echo "make payloads - recapture the hook payloads from this Claude Code (a login, a few cents)"
	@echo "make payloads-code-mode - the same for a Code Mode script's calls, in this terminal"

# One definition of done, identical in every session, with no --no-verify path.
# Eight parallel sessions must not converge on eight notions of finished.
check: check-gates test
	@echo ""
	@echo "check: all green"

# Everything `check` holds but the suite. The release runs it as one job while the suite runs
# as `test-part` across a matrix of runners (decision 0157).
check-gates: lint docs slop polyglot knowledge shipped manifests doctor budget

# One part of the suite, `PART=i/N`, sharded over this machine's CPUs: a release matrix job.
test-part: needs-pytest
	@$(ONE_AT_A_TIME) test-part -- $(MAKE) --no-print-directory test-part-run
test-part-run:
	@$(PY) -X utf8 tools/run_tests.py --part $(PART)

# `claude plugin update` compares version strings and fetches nothing when they match, so
# a change under plugin/ that keeps the version is a change no installed copy can ever
# receive — while every attempt to get it reports success.
shipped:
	@$(PY) tools/check_shipped.py

# The CLI decides what a valid plugin is, and it changes its mind without saying so: 2.1.289
# reserved every plugin name starting `claude-`, this one's included. Asked on every check;
# with no `claude` on PATH there is nobody to ask, and the tool says so.
manifests:
	@$(PY) tools/check_manifests.py

# Defect classes have a permanent budget of zero. Structural debt is baselined on the
# first run and may only fall after that — a ratchet seeded at zero can never be
# satisfied by an existing codebase and gets disabled on day one.
slop:
	@$(PY) tools/check_slop.py --all

polyglot:
	@$(PY) tools/check_polyglot.py --all

ratchet:
	@$(PY) tools/check_slop.py --all --ratchet

docs:
	@$(PY) tools/check_docstrings.py --all
	@$(PY) tools/check_docstrings.py --refs
	@$(PY) tools/check_docstrings.py --size
	@$(PY) tools/check_docstrings.py --ids
	@$(PY) tools/check_docstrings.py --history

# Validates caps, entity anchors and decision records, then refreshes the index. The
# anchor check is what makes a rename fail loudly instead of leaving the layer
# describing a symbol that no longer exists.
knowledge:
	@$(PY) plugin/bin/claude-bp-knowledge index >/dev/null
	@$(PY) plugin/bin/claude-bp-knowledge validate

# The suite across shards, one per CPU (tools/run_tests.py): about two minutes on 24 threads where
# one process took twenty (card 0142). A failing shard prints its unittest log, which names the test
# and its error, and the exit is 1.
test: needs-pytest
	@$(ONE_AT_A_TIME) test --passed $(SUITE_PASSED) -- $(MAKE) --no-print-directory test-run
test-run:
	@tree="$$($(CLEAN_TREE))"; $(PY) -X utf8 tools/run_tests.py && $(SUITE_PASSED_ON)

# The suite in one process, the only run in which state leaking between tests shows. The release's
# `serial` job runs it beside the tag (decision 0157); here, to chase a failure only it shows.
test-serial: needs-pytest
	@$(ONE_AT_A_TIME) test-serial -- $(MAKE) --no-print-directory test-serial-run
test-serial-run:
	@tree="$$($(CLEAN_TREE))"; $(PY) -X utf8 -m unittest discover -s tests -t tests && $(SUITE_PASSED_ON)

# The suite once per tree (card 0138). A whole-suite run that passes on a tree with nothing
# uncommitted writes `HEAD^{tree}` to `suite-passed` in the git common dir, and check-fast's suite,
# the one the pre-push hook runs, skips a tree written there: the v2.29.5 push started 16 s after
# a green `make check` on the same HEAD and ran the suite again for ten minutes. The hash is the
# content, so one edit, an uncommitted or untracked file, or a commit landing while it ran, and it
# runs again. A pass on any Python covers check-fast's run on the release's: the release workflow
# runs the suite on that Python before it cuts a tag (decision 0157), and the card asks that a
# green `make check` be enough to push. `make test` and `make test-serial` record and never skip,
# but `make test` that waited for another heavy check of this tree reuses the pass it wrote.
# Not the plugin's green record: that is what the plugin watched, and a pass a session reports is
# never written there (decision 0013); this is the project's own, read by its own check.
CLEAN_TREE = git status --porcelain 2>/dev/null | grep -q . || git rev-parse -q --verify 'HEAD^{tree}' 2>/dev/null
SUITE_PASSED = "$$(git rev-parse --git-common-dir)/suite-passed"
SUITE_PASSED_ON = { if [ -n "$$tree" ] && [ "$$($(CLEAN_TREE))" = "$$tree" ]; then \
	{ tail -n 49 $(SUITE_PASSED) 2>/dev/null; echo "$$tree"; } > $(SUITE_PASSED).new && \
	mv $(SUITE_PASSED).new $(SUITE_PASSED); fi || true; }

# The plugin imports only the standard library; its SUITE does not. Several tests build a
# throwaway project and require the Stop gate to drive `python3 -m pytest` over it, which is
# what it does in a user's repository. Without pytest those fail on assertions about the
# gate and never mention pytest, so the missing tool is named here, once, instead. Named the
# way a shell names a missing program, `pytest: not found`, which is how the Stop gate tells
# a suite that never ran from one that failed: said any other way, a missing pytest was filed
# as a red `make test` that no later run in this repository could clear.
#
# pytest-xdist too: `pytest.ini` runs the suite with `-n auto`, and a pytest without xdist refuses
# that option, so `$(PY) -m pytest tests/test_x.py` by hand would fail on an unknown argument.
needs-pytest:
	@$(PY) -c "import pytest" 2>/dev/null || { \
		echo "pytest: not found — the suite needs it, because the Stop gate it tests drives \`$(PY) -m pytest\`." >&2; \
		echo "      $(PY) -m pip install pytest pytest-xdist" >&2; \
		exit 1; }
	@$(PY) -c "import xdist" 2>/dev/null || { \
		echo "pytest-xdist: not found — pytest.ini runs the suite with \`-n auto\`, which pytest without it refuses." >&2; \
		echo "      $(PY) -m pip install pytest-xdist" >&2; \
		exit 1; }

# The sharded suite, once, under the Python the release workflow runs, read off release.yml: 3.10,
# the floor the README declares, so what passes here passes where the tag is cut and on the oldest
# Python a founder runs. v2.24.0 and v2.25.0 cut no tag: argparse below 3.12 refused
# `freeze <card> --refactor <test>`, and Python's parser below 3.12 could not read a deep
# migration, while every local run was on 3.13. `check-fast` ran the suite twice, on 3.13 and
# on that Python; the everyday runs of single modules are what 3.13 sees (decision 0159).
# Through uv, which fetches that Python once; without uv on `python3`, and it says so.
RELEASE_PY := $(shell sed -n 's/.*python-version: *"\([0-9.]*\)".*/\1/p' .github/workflows/release.yml | head -1)
test-release-python:
	@$(ONE_AT_A_TIME) test-release-python -- $(MAKE) --no-print-directory test-release-python-run
test-release-python-run:
	@tree="$$($(CLEAN_TREE))"; \
	if [ -n "$$tree" ] && grep -qsx "$$tree" $(SUITE_PASSED); then \
		echo "test-release-python: the suite already passed on this tree, skipped ('make test' runs it)"; \
	elif command -v uv >/dev/null 2>&1; then \
		echo "test-release-python: the suite on Python $(RELEASE_PY), as the release runs it"; \
		uv run -q --python $(RELEASE_PY) --with pytest --with pytest-xdist python tools/run_tests.py && $(SUITE_PASSED_ON); \
	else \
		echo "test-release-python: no uv here, so the suite runs on $(PY), not Python $(RELEASE_PY) as the release runs it"; \
		$(PY) tools/run_tests.py && $(SUITE_PASSED_ON); \
	fi

# The hooks module's own tests (plugin/tests/*.test.ts), run by Claude Code's mod runner: nothing
# else runs them, so the module's Explore-on-Sonnet and spawn rules shipped tested only by hand.
# Under a second; where no `claude` is on the PATH (CI) it says so and passes.
test-mod:
	@if command -v claude >/dev/null 2>&1; then \
		claude plugin test plugin; \
	else \
		echo "test-mod: no claude here, so the hooks module's tests were not run"; \
	fi

# The edit loop's whole gate: every cheap check (2s together), the doctor (`make doctor`, 16s on a
# 24-thread machine) and the sharded suite, once. `check` stays what decides — this is what you run
# twenty times before you get there. The doctor is here because nothing else before a merge runs it:
# v2.29.1 merged with three of its checks red and cut no tag; v2.29.0, which carried the same change,
# failed earlier at the Python 3.9 setup and never reached the doctor (card 0117). `manifests` (~5s) is
# here because it is the only typecheck of the hooks module (`claude plugin validate --strict`) and no
# CI job has `claude`: #476 passed check-fast with a TS2367 in plugin/hooks/bestpractice.ts (card
# 0123). Without `claude` on PATH it says "not checked" and passes, as `test-mod` does.
# Held one at a time with every other heavy target of this tree (card 0185): a second check-fast, or a
# `make replay` beside it, waits, then its replay and suite skip what this one passed.
check-fast:
	@$(ONE_AT_A_TIME) check-fast -- $(MAKE) --no-print-directory check-fast-steps
check-fast-steps: lint docs slop polyglot knowledge shipped manifests doctor replay-if-gates test-mod test-release-python
	@echo ""
	@echo "check-fast: green — 'make check' is still what decides"

# This tree's gates against the trunk's, over every call this machine's sessions made in two
# weeks, in every project: a call refused here that the trunk let through fails it. Reads the
# transcripts under ~/.claude/projects and sends nothing anywhere; with none, as in CI, passes.
# `--once` by default (card 0185): over sources that already passed, as right after a check-fast
# that replayed them, it answers at once; `make replay REPLAY_ONCE=` runs it again.
REPLAY_ONCE ?= --once
replay:
	@$(ONE_AT_A_TIME) replay -- $(MAKE) --no-print-directory replay-run
replay-run:
	@$(PY) tools/replay.py $(REPLAY_ONCE) --sources $(REPLAY_WHEN)

# The founder's measure of a stable plugin: refusals per rule over two weeks of this machine's
# sessions, and the share where the session retried the same call or the founder had to speak.
# Decides nothing, so it is in no check.
refusals:
	@$(PY) tools/refusals.py

# What the replay asks: `guarded_state_named` in pre-tool and `redact.find`. pre-tool loads 25
# library modules, so the honest boundary is the whole library: a change only to tests, docs, CI
# or the Makefile cannot move an answer and skips it. Since card 0071 `check-fast` replays only
# where one of these changed from origin/main: the replay reads every transcript on the machine
# (about six minutes on 9.5 GB in December 2026, growing with them). `make replay` and the release
# (RELEASING.md) run it whatever changed; with no origin/main it runs too. Both remember a pass by
# the content of these paths here and on origin/main, and here `--once` skips a set already passed:
# in the v2.29.6 push this target alone ran about ten minutes (card 0138).
REPLAY_WHEN := plugin/bin/pre-tool plugin/lib/claude_bestpractice tools/replay.py \
	tools/replay-accepted.json
replay-if-gates:
	@if git diff --quiet origin/main -- $(REPLAY_WHEN) 2>/dev/null; then \
		echo "replay: no gate parser changed from origin/main, skipped ('make replay' runs it)"; \
	else \
		$(PY) tools/replay.py --once --sources $(REPLAY_WHEN); \
	fi

# The release's end-to-end step (decision 0130): headless sessions of this tree's plugin on
# throwaway repositories, two at a time, each judged on its stream-json log against the scenarios
# in tools/checkup_scenarios.py. It needs the founder's Claude login and spends a few dollars, so
# it is in neither check-fast nor CI. ARGS="--only NAME" runs one scenario.
checkup:
	@$(PY) tools/checkup.py $(ARGS)

doctor:
	@$(PY) plugin/bin/claude-bp-doctor

lint:
	@$(PY) -m compileall -q plugin/lib plugin/bin tests tools
	@$(PY) tools/check_stdlib_only.py

budget:
	@$(PY) tools/check_budget.py

# A skill's dated verdicts age while its file stays the same (#365): each says when it was
# last checked, and one past its recheck date is printed rather than failed.

# After a Claude Code upgrade. `tests/test_hook_payloads.py` then holds every field the gates
# read against what this version sends. One headless session on a throwaway repository.
payloads:
	@$(PY) tools/capture_payloads.py

# Whether PostToolUse and a mod's `tool.call` still reach a Code Mode script's calls (decision 0116).
# Interactive: Code Mode starts in no `-p`, no cloud session and no IDE panel, only a terminal.
payloads-code-mode:
	@$(PY) tools/capture_payloads.py --code-mode

# Codex's agent roles, written from plugin/agents/*.md: Codex takes no agents from a plugin, so the
# installer copies these to ~/.codex/agents. Run after editing a definition or bumping the version;
# tests/test_codex_agents_are_written_from_the_definitions.py fails until then.
codex-agents:
	@$(PY) tools/codex_agents.py

clean:
	@find . -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
	@find . -name '*.pyc' -delete 2>/dev/null || true
	@echo "clean"
