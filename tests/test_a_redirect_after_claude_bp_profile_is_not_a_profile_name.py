"""Card 0229: a redirect, a pipe or another word after `claude-bp profile` is not a profile name.

Seen live 06.12 ~23:58 мск in a fuddy session: `(claude-bp profile 2>&1 || ls …/bin | head); cat
.git/claude-bestpractice/profile.json` was refused with "the founder has not asked for profile 2".
The shell reader hands `2>&1` on as the words `2`, `>&`, `1`, and `profiles_switched` took the
first word after `profile` for a name. Only `lite` and `full` (`config.PROFILES`) name a profile,
read from the words the program receives (`shellcmd.without_redirections`); a look at the profile
is let through however its output is redirected or piped, and a switch still needs the founder's line.
"""

from __future__ import annotations

from test_a_session_cannot_switch_its_own_profile import ProfileGateCase

# The fuddy line as it was refused, the plugin's install path written out.
LIVE = ("(claude-bp profile 2>&1 || ls /home/x/.claude/plugins/cache/claude-bestpractice/bestpractice/"
        "2.32.0/bin | head); cat .git/claude-bestpractice/profile.json")

LOOKS = (
    LIVE,
    "claude-bp profile 2>/dev/null",
    "claude-bp profile >out",
    "claude-bp profile | head",
    "claude-bp profile 2>&1",
    "claude-bp profile >lite",
    "claude-bp profile 2> lite",
    "env -u CLAUDECODE claude-bp profile 2>&1 | tail -1",
    "bash -c 'claude-bp profile 2>&1'",
)

STILL_SWITCHES = (
    "claude-bp profile lite 2>&1",
    "claude-bp profile lite | head",
    "(claude-bp profile lite 2>&1 || true); cat .git/claude-bestpractice/profile.json",
    "env -u CLAUDECODE claude-bp profile lite >/dev/null",
    "bash -c 'claude-bp profile lite 2>&1'",
    "claude-bp profile 'lite'",
)


class TestARedirectIsNotAName(ProfileGateCase):

    def test_a_look_redirected_or_piped_is_let_through(self):
        self.start()
        for command in LOOKS:
            with self.subTest(command=command):
                decision, reason = self.shell(command)
                self.assertNotEqual("deny", decision, reason)
                self.assertNotIn("has not asked for profile", reason)

    def test_a_switch_with_a_redirect_or_a_pipe_is_still_refused_unasked(self):
        self.start()
        for command in STILL_SWITCHES:
            with self.subTest(command=command):
                decision, reason = self.shell(command)
                self.assertEqual("deny", decision, reason)
                self.assertIn("profile lite", reason)

    def test_the_founders_line_lets_those_switches_through(self):
        self.start()
        self.say("profile lite")
        for command in STILL_SWITCHES:
            with self.subTest(command=command):
                decision, reason = self.shell(command)
                self.assertNotEqual("deny", decision, reason)
