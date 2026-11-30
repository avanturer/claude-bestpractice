"""A new dependency demands a comparison — the moment a default gets executed."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase, git, sid


class OptionCase(RepoCase):
    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "claude-bp-options"), *args],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )

    def comparison(self, **overrides):
        from claude_bestpractice import options

        base = dict(
            id="", problem="cache layer", metrics=["latency", "ops"],
            options=[
                options.Option("redis", {"latency": 9, "ops": 3}),
                options.Option("dict-ttl", {"latency": 7, "ops": 9}),
            ],
            chosen="dict-ttl", why="200 rpm does not need a second service",
        )
        base.update(overrides)
        return options.Comparison(**base)


class TestWhatCountsAsAComparison(OptionCase):
    def test_one_option_is_not_a_comparison(self):
        from claude_bestpractice import options

        one = self.comparison(options=[options.Option("redis", {"latency": 9, "ops": 3})], chosen="redis")
        recorded, complaint = options.record(self.ctx(), one)
        self.assertIsNone(recorded)
        self.assertIn("at least", complaint)

    def test_better_with_no_axis_is_a_preference(self):
        from claude_bestpractice import options

        recorded, complaint = options.record(self.ctx(), self.comparison(metrics=[]))
        self.assertIsNone(recorded)
        self.assertIn("no metrics", complaint)

    def test_every_option_must_be_scored_on_every_metric(self):
        from claude_bestpractice import options

        half = self.comparison(
            options=[
                options.Option("redis", {"latency": 9, "ops": 3}),
                options.Option("dict-ttl", {"latency": 7}),
            ]
        )
        recorded, complaint = options.record(self.ctx(), half)
        self.assertIsNone(recorded)
        self.assertIn("not scored", complaint)

    def test_choosing_the_loser_silently_is_refused(self):
        """Overriding the numbers is allowed. Doing it without saying why is not."""
        from claude_bestpractice import options

        recorded, complaint = options.record(self.ctx(), self.comparison(chosen="redis", why=""))
        self.assertIsNone(recorded)
        self.assertIn("scores highest", complaint)

    def test_choosing_the_loser_with_a_reason_is_accepted(self):
        from claude_bestpractice import options

        recorded, _ = options.record(
            self.ctx(), self.comparison(chosen="redis", why="we already run redis for sessions")
        )
        self.assertIsNotNone(recorded)

    def test_a_real_comparison_is_recorded(self):
        from claude_bestpractice import options

        recorded, complaint = options.record(self.ctx(), self.comparison())
        self.assertIsNotNone(recorded, complaint)
        self.assertTrue(recorded.path.exists())
        self.assertEqual(options.load_all(self.ctx())[0].chosen, "dict-ttl")


class StopCase(RepoCase):
    def stop(self):
        return self.run_hook(
            "evidence-gate",
            {"session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": False},
        )

    def start_with_manifest(self, deps: dict) -> None:
        self.configure(require_task=False, manage_pull_requests=False,
                       test_command=["python3", "-c", "print('1 passed')"])
        self.write("package.json", json.dumps({"name": "app", "dependencies": deps}))
        self.write("app.js", "module.exports = 1;\n")
        self.commit()
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})

    def said(self) -> list[str]:
        from claude_bestpractice import inbox

        return [str(note.get("text")) for note in inbox.pending(self.ctx(), sid(self.repo, "s1"))]


class TestANewDependencyIsOneLineOnce(StopCase):
    """A new dependency used to refuse the finish until a comparison was recorded: 88 refusals
    in thirty days, one session blocked 62 times, none of them a decision anybody revisited. It
    is one line now, to the session, once per dependency (decision 0144)."""

    def test_adding_a_dependency_does_not_refuse_the_finish(self):
        self.start_with_manifest({"express": "^4.18"})
        self.write("package.json", json.dumps({"name": "app", "dependencies": {"express": "^4.18", "redis": "^4.0"}}))
        proc = self.stop()
        self.assertNotEqual(2, proc.returncode, proc.stderr)
        self.assertNotIn("no comparison on record", proc.stderr)
        lines = [line for line in self.said() if "redis" in line]
        self.assertEqual(1, len(lines), self.said())
        self.assertIn("claude-bp-options add", lines[0])

    def test_it_is_said_once(self):
        self.start_with_manifest({"express": "^4.18"})
        self.write("package.json", json.dumps({"name": "app", "dependencies": {"express": "^4.18", "redis": "^4.0"}}))
        self.stop()
        self.stop()
        self.assertEqual(1, len([line for line in self.said() if "redis" in line]), self.said())

    def test_bumping_a_version_says_nothing(self):
        self.start_with_manifest({"express": "^4.18"})
        self.write("package.json", json.dumps({"name": "app", "dependencies": {"express": "^4.19"}}))
        self.stop()
        self.assertEqual([], [line for line in self.said() if "dependenc" in line])

    def test_the_switch_and_the_demand_are_gone(self):
        from claude_bestpractice import config, options

        self.assertFalse(hasattr(options, "demand"))
        self.assertNotIn("compare_dependencies", config.Config().to_dict())


class TestOnlyWhatTheBranchAdded(RepoCase):
    """What a dependency is, is what its manifest's grammar lists (`manifests`, decision 0136);
    new is what the manifest lists that it did not where the branch left the trunk, nor on the
    trunk as it stands."""

    def repo_with_trunk_dependency(self) -> None:
        """A trunk carrying `react-native-view-shot`, and a branch that adds one package."""
        self.write("mobile/package.json", json.dumps(
            {"name": "app", "dependencies": {"react-native-view-shot": "4.0.3", "expo": "51.0.0"}}))
        self.commit()
        git(["switch", "-qc", "feat/thumbnails"], self.repo)
        self.write("mobile/package.json", json.dumps(
            {"name": "app", "dependencies": {
                "react-native-view-shot": "4.0.3", "expo": "51.0.0",
                "babel-preset-expo": "11.0.0"}}))

    def added(self, *changed: str) -> list[str]:
        from claude_bestpractice import options

        return options.added(self.ctx(), list(changed or ["mobile/package.json"]))

    def test_only_the_new_one_is_named(self):
        self.repo_with_trunk_dependency()
        self.assertEqual(["babel-preset-expo"], self.added())

    def test_a_manifest_this_branch_introduces_is_new_in_full(self):
        self.repo_with_trunk_dependency()
        self.write("api/package.json", json.dumps({"name": "api", "dependencies": {"fastify": "4.0.0"}}))
        self.assertEqual(["fastify"], self.added("api/package.json"))

    def test_committing_the_addition_does_not_hide_it(self):
        self.repo_with_trunk_dependency()
        self.commit("add the dependency")
        self.assertEqual(["babel-preset-expo"], self.added())

    def test_what_the_trunk_carries_now_is_not_this_branchs(self):
        self.repo_with_trunk_dependency()
        self.commit("the branch adds babel-preset-expo")
        git(["switch", "-q", "main"], self.repo)
        self.write("mobile/package.json", json.dumps(
            {"name": "app", "dependencies": {
                "react-native-view-shot": "4.0.3", "expo": "51.0.0", "expo-network": "8.0.0"}}))
        self.commit("the trunk adds expo-network")
        git(["switch", "-q", "feat/thumbnails"], self.repo)
        self.write("mobile/package.json", json.dumps(
            {"name": "app", "dependencies": {
                "react-native-view-shot": "4.0.3", "expo": "51.0.0",
                "babel-preset-expo": "11.0.0", "expo-network": "8.0.0"}}))
        self.assertEqual(["babel-preset-expo"], self.added())

    def test_a_word_in_a_comment_is_no_package(self):
        """Read by the manifest's grammar: `# versionadded 44.0.0` was once asked about."""
        self.write("requirements.txt", "requests>=2.31\n")
        self.commit()
        self.write("requirements.txt", "requests>=2.31  # http\n# flask>=3.0\nhttpx>=0.27\n")
        self.assertEqual(["httpx"], self.added("requirements.txt"))


class TestCLI(OptionCase):
    def test_add_then_list(self):
        add = self.cli(
            "add", "cache layer", "--metric", "latency", "--metric", "ops",
            "--option", "redis:9,3", "--option", "dict-ttl:7,9",
            "--chosen", "dict-ttl", "--why", "200 rpm needs no second service",
        )
        self.assertEqual(add.returncode, 0, add.stderr)
        self.assertIn("dict-ttl", self.cli("list").stdout)

    def test_a_score_count_mismatch_is_refused(self):
        proc = self.cli(
            "add", "cache", "--metric", "latency", "--metric", "ops",
            "--option", "redis:9", "--chosen", "redis",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("score", proc.stderr)


if __name__ == "__main__":
    unittest.main()
