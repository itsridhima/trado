"""The cursor setting and the engine hook that the cursor front end uses."""

import os
import unittest
from unittest import mock

from trado import config
from tests.test_engine_events import Run, says


def load(**env):
    base = {"GROQ_API_KEY": "gsk_FAKE0123456789abcdefghijklmnop"}
    base.update(env)
    with mock.patch.dict(os.environ, base, clear=True), mock.patch("trado.config.find_env_file", return_value=None):
        return config.load_settings()


class CursorSettingTests(unittest.TestCase):
    def test_the_cursor_is_on_by_default_and_can_be_turned_off(self):
        self.assertTrue(load().cursor)
        self.assertFalse(load(TRADO_CURSOR="false").cursor)
        self.assertTrue(load(TRADO_CURSOR="true").cursor)

    def test_the_engine_can_send_its_events_somewhere_else(self):
        r = Run(["What is a SIP?"], [says("A SIP invests regularly.")])
        elsewhere = []
        r.engine.set_emit(elsewhere.append)
        r.ask()
        self.assertEqual(r.events, [])
        self.assertTrue(elsewhere)


if __name__ == "__main__":
    unittest.main()
