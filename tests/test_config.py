import unittest
from tests import helpers  # noqa: F401
from notify_me.config import Settings, is_interactive

P = "CLAUDE_PLUGIN_OPTION_"


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        s = Settings.from_env({})
        self.assertEqual((s.reminder_minutes, s.stall_minutes), (5, 10))
        self.assertEqual((s.subagent_alerts, s.sound, s.show_details), (True, True, True))

    def test_values_are_read(self):
        s = Settings.from_env({P + "REMINDER_MINUTES": "0", P + "STALL_MINUTES": "2.5",
                               P + "SOUND": "false", P + "SHOW_DETAILS": "0"})
        self.assertEqual((s.reminder_minutes, s.stall_minutes), (0, 2.5))
        self.assertEqual((s.sound, s.show_details), (False, False))

    def test_bad_values_use_defaults(self):
        for bad in ("abc", "-3", "nan", "inf", ""):
            with self.subTest(bad):
                self.assertEqual(Settings.from_env({P + "REMINDER_MINUTES": bad}).reminder_minutes, 5)
        self.assertTrue(Settings.from_env({P + "SOUND": "maybe"}).sound)

    def test_interactive(self):
        self.assertTrue(is_interactive({"CLAUDE_CODE_ENTRYPOINT": "cli"}))
        self.assertFalse(is_interactive({"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}))
        self.assertFalse(is_interactive({}))
