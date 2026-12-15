#!/usr/bin/env python3
"""Setting provenance must not change which value the compatibility API returns."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wfcommon as common


class SettingSource(unittest.TestCase):
    def test_door_answers_are_final_including_none_and_false(self):
        for value in (None, False, "inside the door"):
            with self.subTest(value=value), \
                 patch.object(common, "_OWNER_SETTING_READER", return_value=value), \
                 patch.object(common, "_raw_owner_settings") as raw:
                self.assertEqual(common._resolve_setting("nested.key"), (value, "door-ctx"))
                self.assertIs(common.owner_setting("nested.key"), value)
                raw.assert_not_called()

    def test_config_fallback_distinguishes_explicit_null_from_absence(self):
        with patch.object(common, "_raw_owner_settings", return_value={"nested": {"key": None, "off": False}}):
            for reader in (None, lambda _: common.NO_READER):
                with self.subTest(reader=reader), patch.object(common, "_OWNER_SETTING_READER", reader):
                    self.assertEqual(common._resolve_setting("nested.key"), (None, "config-file"))
                    self.assertEqual(common._resolve_setting("nested.missing"), (None, "default"))
                    self.assertIsNone(common.owner_setting("nested.missing"))
            with patch.object(common, "_OWNER_SETTING_READER", side_effect=ValueError):
                self.assertEqual(common._resolve_setting("nested.off"), (False, "config-file"))
                self.assertIs(common.owner_setting("nested.off"), False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
