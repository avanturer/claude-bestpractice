"""The fast runner splits by class, weighs by last time, and runs as wide as the machine.

`tools/run_tests.py` sharded whole modules, at most eight at once: on 24 threads the
heaviest module was the wall clock, 383-407s, while sixteen threads sat idle. These hold the
pieces that replaced it — what a unit is, what it weighs, how many run at once — each as a
function, since a full sharded run is minutes and proves none of them on its own.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO_ROOT

from claude_bestpractice import hostos

RUNNER = REPO_ROOT / "tools" / "run_tests.py"


def runner():
    """`tools/run_tests.py` loaded by path — `tools/` is not a package."""
    spec = importlib.util.spec_from_file_location("claude_bp_run_tests_units", RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestAClassIsTheUnit(unittest.TestCase):

    def test_one_modules_classes_land_on_different_shards(self):
        """By module, a heavy module was one shard's whole load; by class it spreads."""
        buckets = runner().shards([("m.A", 10.0), ("m.B", 10.0), ("n.C", 5.0)], 2)
        self.assertEqual(2, len(buckets))
        self.assertNotEqual(
            [b for b in buckets if "m.A" in b], [b for b in buckets if "m.B" in b])

    def test_a_shard_runs_its_classes_in_name_order(self):
        """Adjacent, so a module's `setUpModule` runs once per shard, not once per class."""
        buckets = runner().shards([("b.X", 1.0), ("a.Y", 9.0), ("a.Z", 1.0)], 1)
        self.assertEqual([["a.Y", "a.Z", "b.X"]], buckets)

    def test_the_heaviest_goes_first_onto_the_lightest(self):
        buckets = runner().shards([("a", 6.0), ("b", 5.0), ("c", 4.0), ("d", 3.0)], 2)
        self.assertCountEqual([["a", "d"], ["b", "c"]], buckets)

    def test_a_class_is_named_as_a_shard_loads_it(self):
        loader = unittest.defaultTestLoader
        test = next(iter(loader.loadTestsFromTestCase(TestAClassIsTheUnit)))
        self.assertEqual(f"{__name__}.TestAClassIsTheUnit", runner().unit_of(test))

    def test_a_module_that_cannot_import_is_its_own_unit(self):
        """So the shard that loads it prints the import error rather than nothing."""
        failed = unittest.defaultTestLoader.loadTestsFromName("no_such_module_for_the_runner")
        test = next(iter(runner().each_test(failed)))
        self.assertEqual("no_such_module_for_the_runner", runner().unit_of(test))


class TestAUnitWeighsWhatItTookLastTime(unittest.TestCase):

    def test_a_recorded_class_weighs_its_seconds(self):
        weighed = dict(runner().weigh({"m.A": 1, "m.B": 50}, {"m.A": 80.0, "m.B": 5.0}))
        self.assertEqual({"m.A": 80.0, "m.B": 5.0}, weighed)

    def test_an_unrecorded_class_weighs_its_tests_at_the_recorded_rate(self):
        """Seconds and test counts in one balance would compare apples with pears."""
        weighed = dict(runner().weigh({"m.A": 4, "m.New": 3}, {"m.A": 8.0}))
        self.assertEqual(6.0, weighed["m.New"])

    def test_with_no_record_every_test_weighs_one(self):
        weighed = dict(runner().weigh({"m.A": 4, "m.B": 2}, {}))
        self.assertEqual({"m.A": 4, "m.B": 2}, weighed)

    def test_a_run_merges_into_the_record_and_keeps_what_it_did_not_see(self):
        """Another worktree on another branch reads the same file."""
        module = runner()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "times.json"
            path.write_text(json.dumps({"classes": {"old.K": 3.0, "m.A": 1.0}}))
            module.record_times(path, [{"classes": {"m.A": 2.5}, "peak_kb": 900},
                                       {"classes": {"m.B": 1.5}, "peak_kb": 1200}])
            data = json.loads(path.read_text())
        self.assertEqual({"old.K": 3.0, "m.A": 2.5, "m.B": 1.5}, data["classes"])
        self.assertEqual(1200, data["shard_peak_kb"])

    def test_an_unreadable_record_is_no_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "times.json"
            path.write_text("{not json")
            self.assertEqual({"classes": {}}, runner().read_times(path))
            self.assertEqual({"classes": {}}, runner().read_times(Path(tmp) / "absent.json"))

    def test_a_shard_records_seconds_per_class_and_its_memory(self):
        """End to end on a module of its own: the shard's record is what the next run weighs."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "runner_probe_mod.py").write_text(
                "import time, unittest\n"
                "class Slow(unittest.TestCase):\n"
                "    def test_a(self): time.sleep(0.2)\n"
                "class Quick(unittest.TestCase):\n"
                "    def test_b(self): pass\n")
            out = Path(tmp) / "shard.json"
            env = dict(os.environ, PYTHONPATH=tmp)
            proc = subprocess.run(
                [sys.executable, str(RUNNER), "--shard", str(out),
                 "runner_probe_mod.Slow", "runner_probe_mod.Quick"],
                env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            record = json.loads(out.read_text())
        self.assertGreaterEqual(record["classes"]["runner_probe_mod.Slow"], 0.2)
        self.assertLess(record["classes"]["runner_probe_mod.Quick"], 0.2)
        if sys.platform != "win32":
            self.assertGreater(record["peak_kb"], 0)


class TestItRunsAsWideAsTheMachineHolds(unittest.TestCase):

    def test_one_shard_per_cpu_when_memory_is_plentiful(self):
        self.assertEqual(24, runner().default_jobs(24, 40_000_000, 300_000))

    def test_memory_caps_the_shards_at_its_share_of_what_is_available(self):
        """1000 MB free, 100 MB a shard: six shards, sixty percent of it."""
        self.assertEqual(6, runner().default_jobs(24, 1_000_000, 100_000))

    def test_never_fewer_than_one(self):
        self.assertEqual(1, runner().default_jobs(24, 50_000, 100_000))
        self.assertEqual(1, runner().default_jobs(0, 0, 0))

    def test_unknown_memory_bounds_nothing(self):
        self.assertEqual(8, runner().default_jobs(8, 0, 100_000))

    def test_the_cpus_are_the_ones_this_process_may_use(self):
        """An affinity mask, the Stop gate's or the founder's, narrows the run with it."""
        if not hasattr(os, "sched_getaffinity"):
            self.skipTest("no affinity mask on this platform")
        self.assertEqual(len(os.sched_getaffinity(0)), runner().usable_cpus())

    def test_the_load_takes_the_cpus_other_work_is_using(self):
        """Load 7 on 24 CPUs: 17 shards, and memory still bounds what is left."""
        self.assertEqual(17, runner().default_jobs(24, 40_000_000, 300_000, 7.2))
        self.assertEqual(6, runner().default_jobs(24, 1_000_000, 100_000, 7.2))

    def test_the_load_never_leaves_fewer_than_half_the_cpus_or_two(self):
        self.assertEqual(12, runner().default_jobs(24, 40_000_000, 300_000, 40.0))
        self.assertEqual(2, runner().default_jobs(3, 40_000_000, 300_000, 40.0))
        self.assertEqual(1, runner().default_jobs(1, 40_000_000, 300_000, 40.0))

    def test_an_unreadable_load_bounds_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = runner()
            self.assertEqual(0.0, module.machine_load(Path(tmp) / "absent"))
            garbled = Path(tmp) / "loadavg"
            garbled.write_text("")
            self.assertEqual(0.0, module.machine_load(garbled))
            garbled.write_text("6.86 6.89 9.75 8/693 2376735\n")
            self.assertEqual(6.86, module.machine_load(garbled))
        self.assertEqual(24, module.default_jobs(24, 40_000_000, 300_000, 0.0))

    def test_a_count_asked_for_wins_over_the_machine(self):
        module = runner()
        with mock.patch.dict(os.environ, {module.JOBS_ENV: "3"}):
            self.assertEqual(3, module.choose_jobs(None, {})[0])
            self.assertEqual(5, module.choose_jobs(5, {})[0])

    def test_available_memory_is_read_from_meminfo(self):
        with tempfile.TemporaryDirectory() as tmp:
            meminfo = Path(tmp) / "meminfo"
            meminfo.write_text("MemTotal:  48000000 kB\nMemAvailable:  41000000 kB\n")
            self.assertEqual(41_000_000, runner().available_kb(meminfo))
            self.assertEqual(0, runner().available_kb(Path(tmp) / "absent"))

    def test_j_still_decides(self):
        self.assertEqual((3, "-j"), runner().choose_jobs(3, {"classes": {}}))

    def test_it_still_says_the_serial_run_is_the_gate(self):
        """One process is what catches state leaking between tests; the shards hide it."""
        self.assertIn("state leaking between tests", runner().__doc__)


class TestWhatARunLeavesBehind(unittest.TestCase):
    """Review of 2.25.0: a failing shard was reported as a bare line, and a git dir the runner
    could not write turned a green run into a traceback."""

    def test_a_failing_shard_names_what_it_held_and_how_it_ended(self):
        import signal

        log = Path(tempfile.mkdtemp()) / "shard.log"
        self.addCleanup(hostos.remove_tree, log.parent)
        said = runner().failure([f"m.C{i}" for i in range(8)], -signal.SIGKILL, log)
        self.assertIn("killed by SIGKILL", said)
        self.assertIn("m.C0", said)
        self.assertIn("2 more", said)
        self.assertIn("printed nothing", said)
        log.write_text("FAILED (failures=1)\n")
        self.assertIn("exit 1", runner().failure(["m.A"], 1, log))
        self.assertIn("FAILED (failures=1)", runner().failure(["m.A"], 1, log))

    def test_times_that_cannot_be_written_are_not_a_failure(self):
        where = Path(tempfile.mkdtemp())
        self.addCleanup(hostos.remove_tree, where)
        where.chmod(0o500)
        self.addCleanup(where.chmod, 0o700)
        if os.access(where, os.W_OK):
            self.skipTest("running as a user every directory is writable to")
        self.assertFalse(runner().keep_times(where / "times.json", []))


if __name__ == "__main__":
    unittest.main()


class TestAPartNarrowsTheRun(unittest.TestCase):
    """Without these, a part that ran the whole suite would be slower and still green."""

    def test_only_part_keeps_that_part_alone(self):
        import argparse
        mod = runner()
        counts = {"a.X": 4, "b.Y": 3, "c.Z": 2, "d.W": 1}
        parser = argparse.ArgumentParser()
        kept = [mod.only_part(parser, counts, f"{i}/2") for i in (1, 2)]
        self.assertTrue(all(kept))
        self.assertCountEqual(list(counts), [n for part in kept for n in part])
        self.assertLess(len(kept[0]), len(counts))

    def test_the_make_target_passes_the_part(self):
        makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
        recipe = makefile.split("\ntest-part:")[1].split("\n\n")[0]
        self.assertIn("tools/run_tests.py --part $(PART)", recipe)

    def test_main_narrows_when_a_part_is_given(self):
        source = RUNNER.read_text(encoding="utf-8")
        main = source[source.index("def main()"):]
        self.assertIn("counts = only_part(parser, counts, args.part)", main)
