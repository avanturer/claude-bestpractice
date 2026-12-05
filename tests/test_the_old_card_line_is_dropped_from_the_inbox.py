"""Card 0167, repair 0080: the Stop's old line naming the card that holds a session's files,
queued and undelivered, is dropped; every other note, and a box that does not read, is left."""

from __future__ import annotations

from helpers import RepoCase

from claude_bestpractice import inbox, migrate, store

from test_bookkeeping_never_interrupts_a_turn import AN_OLD_LINE, SAYS_WROTE

REPAIR = migrate._drop_the_queued_lines_of_what_a_card_names


class TestTheRepair(RepoCase):
    def texts(self, session: str) -> list[str]:
        return [str(note.get("text")) for note in
                store.read_json(inbox._path(self.ctx(), session), default=[])]

    def test_only_the_undelivered_old_line_goes(self):
        ctx = self.ctx()
        inbox.post(ctx, "s1-tree", AN_OLD_LINE, sender="claude-bestpractice")
        inbox.post(ctx, "s1-tree", "removed the worktree x and its branch y", sender="claude-bestpractice")
        inbox.post(ctx, "s2-tree", AN_OLD_LINE.replace("0023", "0150"), sender="claude-bestpractice")
        box = inbox._path(ctx, "s2-tree")
        with store.guarded_json(box, default=[]) as held:
            held[0][0]["delivered_at"] = 1.0

        said = REPAIR(ctx)

        self.assertIn("1 queued line", said)
        self.assertEqual(["removed the worktree x and its branch y"], self.texts("s1-tree"))
        self.assertTrue([text for text in self.texts("s2-tree") if SAYS_WROTE in text],
                        "a line already delivered is history, not a queued turn")
        self.assertEqual("", REPAIR(ctx))

    def test_a_box_that_does_not_read_is_left_as_it_is(self):
        box = inbox._path(self.ctx(), "s1-tree")
        box.parent.mkdir(parents=True, exist_ok=True)
        torn = '[{"text": "' + SAYS_WROTE + '", "delivered_at": nu'
        box.write_text(torn, encoding="utf-8")

        self.assertEqual("", REPAIR(self.ctx()))
        self.assertEqual(torn, box.read_text(encoding="utf-8"))


if __name__ == "__main__":
    import unittest

    unittest.main()
