"""`vbw move-install` takes out the trust Codex kept of each hook the 3.x plugin registered.

Its hooks are gone with the old plugin; a trust key left under the old id is a stale grant that a
later hook of the same key would inherit. The keys go through the app-server, Codex's one writer of
its config, with the rest of what the move writes there.
"""

from __future__ import annotations

import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401 - the sandbox HOME and the plugin's lib on the path

from vibecode_bestway import codexinstall, formerly, moveinstall


class TestTheOldHooksTrustGoes(unittest.TestCase):
    def test_each_trust_key_of_the_old_id_is_written_away_and_the_founders_kept(self):
        old = f"{formerly.PLUGIN}@{formerly.MARKETPLACE}:hooks/codex.json:session_start:0:0"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".codex").mkdir()
            (home / ".codex" / "config.toml").write_text(
                f'[hooks.state."{old}"]\ntrusted_hash = "sha256:1"\n\n'
                '[hooks.state."/home/me/.codex/hooks.json:stop:0:0"]\ntrusted_hash = "sha256:2"\n',
                encoding="utf-8")
            with mock.patch.dict("os.environ", {"CODEX_HOME": ""}):
                found = moveinstall._codex_plan(home, "")
            server = mock.Mock()

            @contextlib.contextmanager
            def opened(_codex, _timeout):
                yield server

            done: list[str] = []
            manual: list[str] = []
            with mock.patch.object(codexinstall, "_opened", opened):
                moveinstall._codex_settings(found, "codex", done, manual)

        self.assertEqual([], manual)
        server.call.assert_called_once_with("config/batchWrite", {"edits": [
            {"keyPath": f'hooks.state."{old}"', "value": None, "mergeStrategy": "replace"}]})


if __name__ == "__main__":
    unittest.main()
