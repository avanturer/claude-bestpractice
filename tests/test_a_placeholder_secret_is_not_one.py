"""A secret's placeholder is not a secret. A settings default whose value reads change-me, in
production, in `app/settings.py` was refused as assigned-secret by the end-to-end checkup of 2.25.0,
where only `change-me` itself was known. No value is judged by the name it is set under now
(decision 0142): a placeholder is let through in any file, and so is any value with no key's format."""

from __future__ import annotations

import unittest

from helpers import RepoCase  # noqa: F401  (ensures sys.path is set up)

from claude_bestpractice import redact

QUOTE = '"'


def assigned(name: str, *parts: str) -> str:
    """A settings line, its value assembled so this file does not itself hold one."""
    return name + " = " + QUOTE + "".join(parts) + QUOTE + "\n"


class TestAPlaceholderInAnyFileIsLetThrough(unittest.TestCase):
    def test_the_value_the_checkup_was_refused(self):
        self.assertEqual([], redact.find(assigned("DEFAULT_SECRET_KEY", "change-me-", "in-production")))

    def test_every_marker_of_a_value_to_replace(self):
        for parts in (("replace-me-", "with-a-real-key"), ("set-me-", "before-deploy"),
                      ("fill-me-", "in"), ("todo-", "set-a-real-secret"), ("changeme-", "in-prod"),
                      ("change_me_", "in_production")):
            with self.subTest(value="".join(parts)):
                self.assertEqual([], redact.find(assigned("SECRET_KEY", *parts)))

    def test_bare_in_an_env_file(self):
        self.assertEqual([], redact.find("JWT_SECRET=" + "change-me-" + "in-production\n"))



if __name__ == "__main__":
    unittest.main()
