"""What the repository defines and references, and how central each file is."""

from __future__ import annotations

import unittest

from helpers import RepoCase

from claude_bestpractice import repomap


class TestExtraction(unittest.TestCase):
    def test_python_uses_the_ast(self):
        defines, references = repomap.extract_python(
            "import os\n\ndef handler(x):\n    return os.path.join(x)\n\nclass Runner:\n    pass\n"
        )
        self.assertEqual(defines, {"handler", "Runner"})
        self.assertIn("join", references)

    def test_python_that_warns_is_read_without_printing_the_warning(self):
        """Read inside the hooks, whose stderr the founder sees (#236)."""
        import warnings

        with warnings.catch_warnings(record=True) as printed:
            warnings.simplefilter("always")
            defines, _ = repomap.extract_python('P = "' + chr(92) + 's"\ndef handler():\n    return P\n')
        self.assertEqual([], [str(w.message) for w in printed])
        self.assertEqual({"handler"}, defines)

    def test_python_falls_back_on_a_syntax_error(self):
        defines, _ = repomap.extract_python("def broken(:\nfunction other() {}\n")
        self.assertIn("other", defines)

    def test_generic_finds_js_and_ts_forms(self):
        defines, _ = repomap.extract_generic(
            "export function alpha() {}\nexport class Beta {}\n"
            "export const gamma = (x) => x\ninterface Delta {}\n"
        )
        self.assertEqual(defines, {"alpha", "Beta", "gamma", "Delta"})

    def test_generic_finds_go_and_rust_forms(self):
        defines, _ = repomap.extract_generic("func Serve() {}\npub fn parse() {}\nstruct Config {}\n")
        self.assertTrue({"Serve", "parse", "Config"} <= defines)

    def test_stopwords_are_not_references(self):
        _, references = repomap.extract_generic("const value = true; return value;")
        self.assertNotIn("return", references)
        self.assertNotIn("true", references)


class TestGraph(RepoCase):
    def facts(self) -> list[repomap.FileFacts]:
        return repomap.scan(self.ctx())

    def test_reference_creates_an_edge(self):
        self.write("core.py", "def compute_total():\n    return 1\n")
        self.write("api.py", "from core import compute_total\n\ndef handler():\n    return compute_total()\n")
        graph = repomap.build_graph(self.facts())
        self.assertIn("core.py", graph.get("api.py", {}))

    def test_no_edge_without_a_reference(self):
        self.write("a.py", "def alpha():\n    return 1\n")
        self.write("b.py", "def beta():\n    return 2\n")
        graph = repomap.build_graph(self.facts())
        self.assertEqual(graph.get("a.py"), {})
        self.assertEqual(graph.get("b.py"), {})

    def test_a_symbol_defined_everywhere_creates_no_edges(self):
        """Otherwise a common name connects every file to every other and ranking dies."""
        for i in range(8):
            self.write(f"m{i}.py", "def run():\n    return 1\n")
        self.write("caller.py", "def go():\n    return run()\n")
        graph = repomap.build_graph(self.facts())
        self.assertEqual(graph.get("caller.py"), {})

    def test_no_self_edges(self):
        self.write("solo.py", "def alpha():\n    return alpha()\n")
        self.assertEqual(repomap.build_graph(self.facts()).get("solo.py"), {})


class TestPageRank(unittest.TestCase):
    def test_a_referenced_file_outranks_its_referrers(self):
        graph = {"core.py": {}, "a.py": {"core.py": 1.0}, "b.py": {"core.py": 1.0}}
        ranks = repomap.pagerank(graph)
        self.assertGreater(ranks["core.py"], ranks["a.py"])

    def test_ranks_sum_to_one(self):
        """Dangling nodes must redistribute, or rank leaks out of the graph entirely."""
        graph = {"a.py": {"b.py": 1.0}, "b.py": {}, "c.py": {}}
        self.assertAlmostEqual(sum(repomap.pagerank(graph).values()), 1.0, places=5)

    def test_personalization_shifts_the_ranking(self):
        graph = {"a.py": {}, "b.py": {}}
        biased = repomap.pagerank(graph, {"b.py": 10.0})
        self.assertGreater(biased["b.py"], biased["a.py"])

    def test_empty_graph_is_safe(self):
        self.assertEqual(repomap.pagerank({}), {})


class TestItScales(RepoCase):
    """A founder's repository of 2,000 sources took seventeen seconds to map, past the fifteen
    the subagent hook is given: the walk read all of `node_modules` before it could skip it."""

    def test_an_ignored_dependency_tree_is_never_read(self):
        self.write(".gitignore", "node_modules/\n")
        self.write("src/app.py", "def handler():\n    return 1\n")
        self.write("node_modules/dep/index.js", "export function hidden() {}\n")
        self.commit("an app beside its dependencies")
        self.assertEqual(["src/app.py"], [fact.path for fact in repomap.scan(self.ctx())])

    def test_skips_vendor_directories(self):
        self.write("node_modules/pkg/index.js", "export function noise() {}\n")
        self.write("real.py", "def alpha():\n    return 1\n")
        paths = {f.path for f in repomap.scan(self.ctx())}
        self.assertIn("real.py", paths)
        self.assertFalse(any(p.startswith("node_modules/") for p in paths))


if __name__ == "__main__":
    unittest.main()
