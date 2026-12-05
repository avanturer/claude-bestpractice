"""The status line's plugin directory is written with forward slashes (card 0164, review of 0154).

`limits.command` writes a shell `for` loop over the plugin's version directories. On Windows the
path came from `str()`, backslashes and all, inside a glob that Git Bash expands; Claude Code's
documentation asks for forward slashes in a status line command. `as_posix()` writes them.
"""

from __future__ import annotations

import unittest
from pathlib import PureWindowsPath

from claude_bestpractice import limits

UNPACKED = PureWindowsPath(r"C:\Users\Jane Doe\.claude\plugins\cache\claude-bestpractice"
                           r"\bestpractice\2.30.0\bin\claude-bp-statusline")


class TheGlobIsWrittenWithForwardSlashes(unittest.TestCase):
    def test_a_windows_install_path_is_globbed_with_forward_slashes(self):
        command = limits.command(UNPACKED)
        self.assertIn("'C:/Users/Jane Doe/.claude/plugins/cache/claude-bestpractice/bestpractice'/*/",
                      command)
        self.assertNotIn("\\", command)


if __name__ == "__main__":
    unittest.main()
