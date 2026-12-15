"""Codex's agent roles are the plugin's own definitions, on the founder's models.

Codex takes no agents from a plugin, so plugin/codex/agents/*.toml are written from
plugin/agents/*.md by tools/codex_agents.py (`make codex-agents`) and the installer copies them to
~/.codex/agents. A definition edited, or a version bumped, without running it leaves Codex's roles
working from yesterday's instructions; a role on the wrong model, or a read-only role not marked for
pre-tool, gives the founder an agent he did not choose or a reviewer that can write.
"""

from __future__ import annotations

import importlib.util
import unittest

from helpers import REPO_ROOT

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10: the plugin's own reader, held to tomllib elsewhere
    tomllib = None

from vibecode_bestway import __version__, manifests

_SPEC = importlib.util.spec_from_file_location("codex_agents", REPO_ROOT / "tools" / "codex_agents.py")
codex_agents = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(codex_agents)

OUT = REPO_ROOT / "plugin" / "codex" / "agents"
DEFINITIONS = sorted((REPO_ROOT / "plugin" / "agents").glob("*.md"))


def read_toml(text: str) -> dict:
    return tomllib.loads(text) if tomllib is not None else manifests.toml(text)


class TestTheShippedRolesAreWhatTheToolWrites(unittest.TestCase):
    def test_every_file_is_what_the_tool_writes_and_no_other_is_there(self):
        want = codex_agents.render_all()
        have = {path.name: path.read_text(encoding="utf-8") for path in OUT.glob("*.toml")}
        self.assertEqual(sorted(have), sorted(want), "run `make codex-agents`")
        for name, text in want.items():
            with self.subTest(name):
                self.assertEqual(have[name], text,
                                 f"plugin/codex/agents/{name} is stale: run `make codex-agents`")


class TestEachRoleIsItsDefinitionOnTheFoundersModel(unittest.TestCase):
    # As the founder said it: model and effort, role by role.
    MODELS = {"implementer": "gpt-6.3-astra high", "planner": "gpt-6.3-astra xhigh",
              "independent-reviewer": "gpt-6.3-astra high", "web-researcher": "gpt-6.2-sol high",
              "explorer": "gpt-6.2-sol high"}
    READ_ONLY = {"independent-reviewer", "web-researcher", "explorer"}

    def roles(self) -> dict[str, dict]:
        return {path.stem: read_toml(path.read_text(encoding="utf-8")) for path in OUT.glob("*.toml")}

    def test_each_definition_is_a_role_with_its_name_description_and_body(self):
        roles = self.roles()
        for path in DEFINITIONS:
            with self.subTest(path.name):
                fields, body = codex_agents.parse(path)
                role = roles[fields["name"]]
                self.assertEqual(role["name"], fields["name"])
                self.assertEqual(role["description"], fields["description"])
                self.assertEqual(role["developer_instructions"], body)

    def test_each_role_runs_on_the_model_and_effort_the_founder_chose(self):
        roles = self.roles()
        self.assertEqual(set(roles), set(self.MODELS))
        for name, chosen in self.MODELS.items():
            with self.subTest(name):
                self.assertEqual(f'{roles[name]["model"]} {roles[name]["model_reasoning_effort"]}',
                                 chosen)
                self.assertFalse(roles[name]["model"].startswith("gpt-5.6"))

    def test_owners_and_reviewers_get_the_same_evidence_rules_on_both_hosts(self):
        roles = self.roles()
        for name in ("implementer", "independent-reviewer"):
            source = REPO_ROOT / "plugin" / "agents" / f"{name}.md"
            for host, body in (("Claude Code", codex_agents.parse(source)[1]),
                               ("Codex", roles[name]["developer_instructions"])):
                with self.subTest(name=name, host=host):
                    policy = " ".join(body.lower().split())
                    if name == "implementer":
                        self.assertRegex(policy, r"logs local[^.]*\. [^.]*excerpts")
                        self.assertRegex(policy, r"paths?[^.]*lines?[^.]*checks?[^.]*failures")
                    else:
                        self.assertRegex(policy, r"whole diff[^.]*cannot verify[^.]*earlier review")
                        self.assertRegex(policy, r"delta[^.]*callers[^.]*tests")
                        self.assertRegex(policy, r"check [^.]*blocking finding")

    def test_only_the_roles_that_cannot_write_are_marked_read_only_for_pre_tool(self):
        marked = {name for name, role in self.roles().items()
                  if role.get("sandbox_mode") == "read-only"}
        self.assertEqual(marked, self.READ_ONLY)

    def test_each_file_names_the_version_and_its_source_on_its_first_line(self):
        for path in OUT.glob("*.toml"):
            with self.subTest(path.name):
                first = path.read_text(encoding="utf-8").splitlines()[0]
                self.assertTrue(first.startswith(f"# managed by vibecode-bestway {__version__}; "), first)


class TestAnyDefinitionTextReadsBackAsItWasWritten(unittest.TestCase):
    """A body with the characters that end or escape a TOML string still reads back whole."""

    TEXTS = ("plain\n", "a ''' quote run\n", "ends with a quote'", 'say "hi" \\ `x`\n',
             "tab\there\n", "\"\"\" three doubles\n", "carriage\r\nreturn\n", "")

    def test_each_awkward_text_reads_back_unchanged(self):
        for text in self.TEXTS:
            with self.subTest(text=text):
                rendered = codex_agents.render("planner", 'a "quoted" \\ description', text,
                                               "generated from plugin/agents/planner.md", False)
                role = read_toml(rendered)
                self.assertEqual(role["developer_instructions"], text)
                self.assertEqual(role["description"], 'a "quoted" \\ description')


if __name__ == "__main__":
    unittest.main()
