"""Stage inference and the ratchet. Stage is computed; it is never a setting."""

from __future__ import annotations

import subprocess
import unittest

from helpers import BIN, LIB, RepoCase, git

from claude_bestpractice import config, stage


class TestClassification(RepoCase):
    def test_bare_repo_is_prototype(self):
        resolved, _ = stage.current(self.ctx())
        self.assertEqual(resolved, stage.PROTOTYPE)

    def test_ci_plus_deploy_reaches_traction(self):
        self.write(".github/workflows/ci.yml", "on: push\n")
        self.write("fly.toml", "app = 'x'\n")
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(resolved, stage.TRACTION)
        self.assertTrue(signals.has_ci and signals.has_deploy_config)

    def test_ci_alone_is_still_prototype(self):
        """A test workflow is not a product. One signal must not promote."""
        self.write(".github/workflows/ci.yml", "on: push\n")
        resolved, _ = stage.current(self.ctx())
        self.assertEqual(resolved, stage.PROTOTYPE)

    def test_user_table_migration_reaches_traction(self):
        self.write("migrations/0001_init.sql", "CREATE TABLE users (id serial primary key);")
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(resolved, stage.TRACTION)
        self.assertTrue(signals.has_user_table)

    def test_auth_dependency_reaches_traction(self):
        self.write("package.json", '{"dependencies": {"next-auth": "^4.0.0"}}')
        resolved, _ = stage.current(self.ctx())
        self.assertEqual(resolved, stage.TRACTION)

    def test_payment_dependency_reaches_revenue(self):
        self.write("package.json", '{"dependencies": {"stripe": "^14.0.0"}}')
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(resolved, stage.REVENUE)
        self.assertTrue(signals.has_payment_dep)

    def test_a_nested_migrations_directory_is_read(self):
        """fuddy keeps them at backend/src/fuddy/db/migrations/: a root-only look said prototype
        for a product with users and store releases, and switched its migration gate off."""
        self.write("backend/src/app/db/migrations/0105_user_accounts.sql",
                   "CREATE TABLE users (id uuid primary key);")
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(stage.TRACTION, resolved)
        self.assertTrue(signals.has_migrations and signals.has_user_table)

    def test_migrations_inside_installed_packages_are_not_the_project(self):
        self.write("node_modules/some-orm/migrations/0001.sql", "CREATE TABLE users (id int);")
        self.write(".venv/lib/pkg/migrations/0001.sql", "CREATE TABLE users (id int);")
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(stage.PROTOTYPE, resolved)
        self.assertFalse(signals.has_migrations)

    def test_a_manifest_one_level_down_is_read(self):
        """A monorepo's manifests are backend/pyproject.toml and mobile/package.json."""
        self.write("mobile/package.json", '{"dependencies": {"expo-apple-authentication": "1"}}')
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(stage.TRACTION, resolved)
        self.assertTrue(signals.has_auth_dep)

    def test_payment_providers_beyond_stripe_reach_revenue(self):
        for dep in ("yookassa", "react-native-purchases", "cloudpayments"):
            with self.subTest(dep=dep):
                self.write("backend/pyproject.toml", f'[project]\ndependencies = ["{dep}>=1"]\n')
                sig = stage.probe(self.ctx())
                self.assertEqual(stage.REVENUE, stage.classify(sig))

    def test_a_deploy_config_one_level_down_counts(self):
        self.write(".github/workflows/ci.yml", "on: push\n")
        self.write("backend/Dockerfile", "FROM python:3.12\n")
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(stage.TRACTION, resolved)
        self.assertTrue(signals.has_deploy_config)

    def test_code_that_is_not_the_product_raises_nothing(self):
        """The ratchet never lowers, so a fixture or an example read as the product would hold a
        repository at traction or revenue for good."""
        self.write("tests/fixtures/migrations/0001.sql", "CREATE TABLE users (id int);")
        self.write("examples/shop/migrations/0001.sql", "CREATE TABLE users (id int);")
        self.write("docs/migration/guide.sql", "CREATE TABLE users (id int);")
        self.write("examples/shop/package.json", '{"dependencies": {"stripe": "1"}}')
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(stage.PROTOTYPE, resolved)
        self.assertFalse(signals.has_migrations or signals.has_payment_dep)

    def test_a_banks_name_or_a_token_library_is_not_a_product_signal(self):
        """`@tinkoff/utils`, `tinkoff-investments`, and PyJWT signing an App Store Connect token."""
        self.write("package.json", '{"dependencies": {"@tinkoff/utils": "2", "jsonwebtoken": "9"}}')
        self.write("requirements.txt", "tinkoff-investments\npyjwt\npython-jose\n")
        resolved, _ = stage.current(self.ctx())
        self.assertEqual(stage.PROTOTYPE, resolved)

    def test_a_workspace_two_levels_down_is_read(self):
        """turborepo and pnpm keep each app at apps/<name>/package.json."""
        self.write("package.json", '{"devDependencies": {"turbo": "2"}}')
        self.write("apps/web/package.json", '{"dependencies": {"next-auth": "4"}}')
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(stage.TRACTION, resolved)
        self.assertTrue(signals.has_auth_dep)

    def test_held_at_traction_the_tree_is_not_walked(self):
        """Decision 0081: a users table cannot move a stage held at traction, so the walk that
        finds nested migrations is not spent on every call there."""
        from unittest import mock

        from claude_bestpractice import store

        self.write("backend/src/app/db/migrations/0001.sql", "CREATE TABLE users (id int);")
        store.write_json(store.tier_a(self.ctx(), stage.STAGE_DIR, "reached-traction.json"),
                         {"stage": stage.TRACTION})
        with mock.patch.object(stage, "_migration_dirs", side_effect=AssertionError("walked")):
            resolved, _ = stage.current(self.ctx())
        self.assertEqual(stage.TRACTION, resolved)

    def test_the_walk_stops_at_its_entry_budget(self):
        from unittest import mock

        for n in range(40):
            self.write(f"data/batch{n:02d}/item.json", "{}")
        self.write("zz/app/migrations/0001.sql", "CREATE TABLE users (id int);")
        with mock.patch.object(stage, "_WALK_ENTRIES", 20):
            self.assertEqual([], stage._migration_dirs(self.ctx().worktree_root))
        self.assertEqual(["migrations"], [d.name for d in stage._migration_dirs(self.ctx().worktree_root)])

    def test_live_key_shape_in_committed_config_reaches_revenue(self):
        self.write("fly.toml", 'STRIPE = "sk_live_' 'abcdefghijklmnop"\n')
        resolved, _ = stage.current(self.ctx())
        self.assertEqual(resolved, stage.REVENUE)


class TestRatchet(RepoCase):
    def test_stage_never_regresses_when_a_signal_disappears(self):
        """Deleting a CI file must not silently switch off the gates it enabled."""
        self.write("package.json", '{"dependencies": {"stripe": "^14.0.0"}}')
        first, _ = stage.current(self.ctx())
        self.assertEqual(first, stage.REVENUE)

        (self.repo / "package.json").unlink()
        second, signals = stage.current(self.ctx())
        self.assertEqual(second, stage.REVENUE)
        self.assertTrue(any("ratchet held" in r for r in signals.reasons))

    def test_override_can_raise_but_not_lower(self):
        self.write("package.json", '{"dependencies": {"stripe": "^14.0.0"}}')
        resolved, _ = stage.current(self.ctx(), override=stage.PROTOTYPE)
        self.assertEqual(resolved, stage.REVENUE)

    def test_override_raises_a_prototype(self):
        resolved, _ = stage.current(self.ctx(), override=stage.REVENUE)
        self.assertEqual(resolved, stage.REVENUE)

    def test_stage_is_recorded_in_tier_a(self):
        from claude_bestpractice import store

        self.write("package.json", '{"dependencies": {"stripe": "^14.0.0"}}')
        ctx = self.ctx()
        stage.current(ctx)
        self.assertTrue(store.tier_a(ctx, stage.STAGE_DIR, "reached-revenue.json").exists())

    def test_the_floor_is_never_recorded(self):
        """`prototype` is order 0, so its marker can hold nothing back.

        There is nothing below the floor to regress to, so `reached-prototype.json` was
        never doing the ratchet's job — it was only putting an untracked file into the
        working tree of every repository that merely started a session. Reported from a
        real install, in a repository whose own rules require `git status` to be clean.
        """
        stage.current(self.ctx())
        untracked = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=str(self.repo), capture_output=True, text=True, timeout=30,
        ).stdout
        self.assertEqual(untracked.strip(), "", untracked)

    def test_the_committed_marker_holds_nothing_that_varies(self):
        """A timestamp or a signal dump in here is what made merges conflict."""
        from claude_bestpractice import store

        self.write("package.json", '{"dependencies": {"stripe": "^14.0.0"}}')
        ctx = self.ctx()
        stage.current(ctx)
        body = store.read_json(store.tier_a(ctx, stage.STAGE_DIR, "reached-revenue.json"))
        self.assertEqual(body, {"stage": stage.REVENUE})

    def test_the_volatile_half_is_not_committed(self):
        from claude_bestpractice import store

        ctx = self.ctx()
        stage.current(ctx)
        recorded = store.read_json(store.tier_b(ctx, stage.SIGNALS_FILE), default={})
        self.assertIn("signals", recorded)

        # Not "outside the repo directory" — Tier B is under .git/, which is inside it.
        # The property that matters is that git cannot see it, so ask git.
        untracked = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=str(self.repo), capture_output=True, text=True, timeout=30,
        ).stdout
        self.assertNotIn(stage.SIGNALS_FILE, untracked)

    def test_a_marker_alone_holds_the_ratchet(self):
        """The committed marker is the whole record; nothing else needs to survive."""
        from claude_bestpractice import store

        ctx = self.ctx()
        store.write_json(store.tier_a(ctx, stage.STAGE_DIR, "reached-revenue.json"),
                         {"stage": stage.REVENUE})
        resolved, signals = stage.current(ctx)
        self.assertEqual(resolved, stage.REVENUE)
        self.assertTrue(any("ratchet held" in r for r in signals.reasons))

    def test_two_branches_at_the_same_stage_merge_without_a_conflict(self):
        """The reason the shape changed, asserted against real git rather than reasoning.

        Two sessions that each merely ran a gate — no stage change, nothing deliberate —
        used to come back with a conflict in a file the founder has never heard of.
        """
        # The signal goes in the base commit and the marker does not, so each branch
        # creates the marker itself. That is add/add against real git — the case that
        # conflicted — rather than two branches inheriting one already-committed file.
        self.write("package.json", '{"dependencies": {"stripe": "^14.0.0"}}')
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "base"], self.repo)

        git(["switch", "-qc", "feat/a"], self.repo)
        self.write("a.txt", "a\n")
        stage.current(self.ctx())
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "a"], self.repo)

        git(["switch", "-q", "main"], self.repo)
        self.write("b.txt", "b\n")
        stage.current(self.ctx())
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "b"], self.repo)

        merged = subprocess.run(
            ["git", "merge", "--no-edit", "feat/a"],
            cwd=str(self.repo), capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(merged.returncode, 0, merged.stdout + merged.stderr)


class TestAHeldStageIsNotProbedForWhatCannotMoveIt(RepoCase):
    """The gates resolve the stage on every tool call (decision 0081). A users table only ever
    makes traction, and a Django or Alembic project never spells `create table` in its
    migrations, so every one of them was read on every call of a project already held there."""

    def held_at(self, held: str) -> None:
        from claude_bestpractice import store

        store.write_json(store.tier_a(self.ctx(), stage.STAGE_DIR, f"reached-{held}.json"), {"stage": held})

    def test_held_at_traction_its_migrations_are_not_read_again(self):
        from unittest import mock

        for n in range(30):
            self.write(f"migrations/{n:04d}_initial.py", "operations = [migrations.CreateModel('User')]\n")
        self.held_at(stage.TRACTION)
        read = []
        real = stage._read
        with mock.patch.object(stage, "_read", side_effect=lambda path, limit=200_000: read.append(path) or real(path, limit)):
            resolved, _ = stage.current(self.ctx())
        self.assertEqual(stage.TRACTION, resolved)
        self.assertEqual([], [path for path in read if "migrations" in str(path)])

    def test_held_at_the_top_nothing_is_probed(self):
        from unittest import mock

        from claude_bestpractice import store

        self.held_at(stage.REVENUE)
        with mock.patch.object(stage, "probe", side_effect=AssertionError("probed")):
            resolved, sig = stage.current(self.ctx())
        self.assertEqual(stage.REVENUE, resolved)
        self.assertIn("not probed", " ".join(sig.reasons))
        # Still written: `reindex` rebuilds the signals file through this call.
        recorded = store.read_json(store.tier_b(self.ctx(), stage.SIGNALS_FILE), default={})
        self.assertEqual(stage.REVENUE, recorded.get("stage"))

    def test_status_still_reads_what_a_gate_skips(self):
        """`claude-bp status` shows the reasons: a gate's "probe said prototype" over migrations
        it never read would be a claim nobody checked."""
        self.write("migrations/0001_initial.sql", "CREATE TABLE users (id serial);\n")
        self.held_at(stage.TRACTION)
        _, shown = stage.current(self.ctx(), record=False)
        self.assertIn("user-shaped table in 0001_initial.sql", shown.reasons)
        _, gated = stage.current(self.ctx())
        self.assertIn("not read", " ".join(gated.reasons))
        self.assertNotIn("user-shaped table in 0001_initial.sql", gated.reasons)

    def test_resolving_the_stage_starts_no_process(self):
        """It ran `git rev-list --count` on every tool call, for a number nothing read."""
        import subprocess
        from unittest import mock

        ctx = self.ctx()
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("a process ran")):
            stage.current(ctx)
            stage.current(ctx, record=False)


class TestGates(unittest.TestCase):
    def test_spine_fires_at_every_stage(self):
        """The evidence gate does not scale down. A lying prototype is still lying."""
        for name in (stage.PROTOTYPE, stage.TRACTION, stage.REVENUE):
            gates = stage.gates_for(name)
            self.assertTrue(gates["evidence_gate"], name)
            self.assertTrue(gates["scope_drift"], name)

    def test_expensive_gates_are_off_at_prototype(self):
        gates = stage.gates_for(stage.PROTOTYPE)
        self.assertFalse(gates["clean_rerun"])
        self.assertFalse(gates["migration_gate"])

    def test_revenue_enables_everything_traction_does(self):
        traction = stage.gates_for(stage.TRACTION)
        revenue = stage.gates_for(stage.REVENUE)
        for key, value in traction.items():
            if value:
                self.assertTrue(revenue[key], key)

    def test_no_gate_switches_off_as_the_stage_rises(self):
        """The table is a ratchet too, not just the stage it is keyed on.

        A gate that fires at prototype and stops at revenue would mean the founder's
        most valuable repository is the least protected one. Nothing in the table may
        be shaped that way, so assert the shape rather than any one row of it.
        """
        rows = [stage.gates_for(name) for name in (stage.PROTOTYPE, stage.TRACTION, stage.REVENUE)]
        for lower, higher in zip(rows, rows[1:]):
            for key, on in lower.items():
                if on:
                    self.assertTrue(higher[key], key)

    def test_every_declared_gate_has_a_consumer(self):
        """A flag no code reads is a claim, and this project's thesis forbids claims.

        `forbid_compat_shims` sat in this table for weeks, promised in three READMEs and
        read by nothing. It passed every test because the tests asserted the flag's value
        rather than its effect.
        """
        source = "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in list((LIB / "claude_bestpractice").rglob("*.py")) + list(BIN.iterdir())
            if path.is_file() and path.name != "stage.py"
        )
        for key in stage.gates_for(stage.REVENUE):
            self.assertIn(key, source, f"{key} is declared in stage.gates_for and read nowhere")


class TestConfigDetection(RepoCase):
    def test_detects_pytest_from_python_test_files(self):
        """A file, not a directory name — this assertion used to encode the defect.

        It asserted that an empty directory called `tests` meant pytest, which is what
        baked `python3 -m pytest -q` into Jekyll's pre-push hook and refused every push
        out of a Ruby repository.
        """
        self.write("tests/test_thing.py", "def test_x():\n    assert True\n")
        self.assertEqual(config.detect_test_command(self.repo)[:3], ["python3", "-m", "pytest"])

    def test_an_empty_tests_directory_is_not_evidence_of_python(self):
        (self.repo / "tests").mkdir()
        self.assertEqual([], config.detect_test_command(self.repo))

    def test_detects_cargo(self):
        self.write("Cargo.toml", "[package]\nname='x'\n")
        self.assertEqual(config.detect_test_command(self.repo)[0], "cargo")

    def test_ignores_a_package_json_without_a_real_test_script(self):
        self.write("package.json", '{"scripts": {"test": "echo \\"Error: no test specified\\""}}')
        self.assertEqual(config.detect_test_command(self.repo), [])

    def test_accepts_a_real_npm_test_script(self):
        self.write("package.json", '{"scripts": {"test": "vitest run"}}')
        self.assertEqual(config.detect_test_command(self.repo)[0], "npm")

    def test_no_signal_yields_no_command(self):
        self.assertEqual(config.detect_test_command(self.repo), [])

    def test_config_roundtrip_through_tier_a(self):
        ctx = self.ctx()
        cfg = config.load(ctx)
        cfg.max_tool_calls = 42
        config.save(ctx, cfg)
        self.assertEqual(config.load(ctx).max_tool_calls, 42)


if __name__ == "__main__":
    unittest.main()
