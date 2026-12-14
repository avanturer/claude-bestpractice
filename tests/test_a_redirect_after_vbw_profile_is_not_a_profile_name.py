"""Card 0229: a redirect, a pipe or another word after `vbw profile` is not a profile name.

Seen live 06.12 ~23:58 мск in a fuddy session: `(vbw profile 2>&1 || ls …/bin | head); cat
.git/vibecode-bestway/profile.json` was refused with "the founder has not asked for profile 2".
The shell reader hands `2>&1` on as the words `2`, `>&`, `1`, and `profiles_switched` took the
first word after `profile` for a name. Only `lite` and `full` (`config.PROFILES`) name a profile,
read from the words the program receives (`shellcmd.without_redirections`); a look at the profile
is let through however its output is redirected or piped, and a switch still needs the founder's line.
"""

from __future__ import annotations

from test_a_session_cannot_switch_its_own_profile import ProfileGateCase

# The fuddy line as it was refused, the plugin's install path written out.
LIVE = ("(vbw profile 2>&1 || ls /home/x/.claude/plugins/cache/vibecode-bestway/vibecode-bestway/"
        "2.32.0/bin | head); cat .git/vibecode-bestway/profile.json")

LOOKS = (
    LIVE,
    "vbw profile 2>/dev/null",
    "vbw profile >out",
    "vbw profile | head",
    "vbw profile 2>&1",
    "vbw profile >lite",
    "vbw profile 2> lite",
    "env -u CLAUDECODE vbw profile 2>&1 | tail -1",
    "bash -c 'vbw profile 2>&1'",
)

STILL_SWITCHES = (
    "vbw profile lite 2>&1",
    "vbw profile lite | head",
    "(vbw profile lite 2>&1 || true); cat .git/vibecode-bestway/profile.json",
    "env -u CLAUDECODE vbw profile lite >/dev/null",
    "bash -c 'vbw profile lite 2>&1'",
    "vbw profile 'lite'",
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
