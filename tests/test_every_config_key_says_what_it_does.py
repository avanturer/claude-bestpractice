"""Every key of `config.Config` has a comment saying what it does, directly above it.

The dataclass is the one place a key is written (card 0248): `to_dict` and `_EXPECTED` are
read off it, and its comments are the only document of what each switch does.
"""

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin" / "lib"))

from claude_bestpractice import config  # noqa: E402

SOURCE = ROOT / "plugin" / "lib" / "claude_bestpractice" / "config.py"


class EveryConfigKeySaysWhatItDoes(unittest.TestCase):
    def test_each_key_has_a_comment_above_it(self):
        text = SOURCE.read_text(encoding="utf-8")
        lines = text.splitlines()
        cls = next(n for n in ast.parse(text).body if isinstance(n, ast.ClassDef) and n.name == "Config")
        silent = []
        for node in cls.body:
            if isinstance(node, ast.AnnAssign):
                above = lines[node.lineno - 2].strip()
                if not above.startswith("#"):
                    silent.append(node.target.id)
        self.assertEqual(silent, [])

    def test_a_key_written_once_reaches_the_file_and_the_schema(self):
        keys = list(config.Config().to_dict())
        self.assertEqual(keys, list(config._EXPECTED))
        self.assertIs(config._EXPECTED["lease_ttl_seconds"], float)
        self.assertIs(config._EXPECTED["exempt_paths"], list)


if __name__ == "__main__":
    unittest.main()
