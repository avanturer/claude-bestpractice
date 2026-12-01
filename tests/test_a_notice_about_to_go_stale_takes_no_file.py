"""A waiting notice too old to go before it goes stale takes no next file (#468 review).

A notice goes once no file has joined it for `inbox.GATHER_SECONDS`, and one older than
`inbox.STALE_SECONDS` is retired unsent. A file joined to one older than the difference would
be retired with it, never said: it starts a notice of its own.
"""

from __future__ import annotations

import time
from unittest import mock

from helpers import RepoCase

from claude_bestpractice import inbox


class TestANoticeAboutToGoStaleTakesNoFile(RepoCase):
    def say(self, item: str, at: float) -> bool:
        with mock.patch.object(inbox.time, "time", return_value=at):
            return inbox.gather(self.ctx(), "s2", "editing-too:s1", item,
                                "session s1 is editing {items} too.", sender="s1")

    def test_the_next_file_starts_a_notice_of_its_own(self):
        start = time.time() - inbox.STALE_SECONDS + 60
        self.assertTrue(self.say("README.md", start))
        late = start + inbox.STALE_SECONDS - inbox.GATHER_SECONDS + 1
        self.assertTrue(self.say("plugin.json", late))
        texts = [note["text"] for note in inbox.pending(self.ctx(), "s2")]
        self.assertIn("session s1 is editing plugin.json too.", texts)
        self.assertNotIn("session s1 is editing README.md, plugin.json too.", texts)

    def test_a_younger_one_still_takes_it(self):
        start = time.time()
        self.say("README.md", start)
        self.say("plugin.json", start + inbox.STALE_SECONDS - inbox.GATHER_SECONDS - 1)
        self.assertEqual(["session s1 is editing README.md, plugin.json too."],
                         [note["text"] for note in inbox.pending(self.ctx(), "s2")])
