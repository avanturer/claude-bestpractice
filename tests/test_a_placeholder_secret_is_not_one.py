"""A secret's placeholder is not a secret. A settings default whose value reads change-me, in
production, in `app/settings.py` was refused as assigned-secret by the end-to-end checkup of 2.25.0,
where only `change-me` itself was known. A value made only of placeholder words, with a word that says it
is to be replaced, is one in any file; a value with a random-looking part is still a credential."""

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


class TestARandomPartIsStillACredential(unittest.TestCase):
    def test_a_marker_beside_a_random_part(self):
        for parts in (("change-me-", "9f8a7b6c5d4e3f2a"), ("replace-me-", "Xk29fjQ81mZp"),
                      ("todo-", "kq81zx0pl2mn")):
            with self.subTest(value="".join(parts)):
                self.assertEqual(["assigned-secret"], redact.find(assigned("SECRET_KEY", *parts)))

    def test_placeholder_words_with_no_marker(self):
        """`production-secret-key` holds the words of its own name, `SECRET_KEY`, and nothing drawn:
        a placeholder by its shape (decision 0131), with no list of marker words asked. A drawn part
        makes it a key."""
        self.assertEqual([], redact.find(assigned("SECRET_KEY", "production-", "secret-key")))
        self.assertEqual(["assigned-secret"],
                         redact.find(assigned("SECRET_KEY", "production-", "secret-k3y-9f8a")))


if __name__ == "__main__":
    unittest.main()
