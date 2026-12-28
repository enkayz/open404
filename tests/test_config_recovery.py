"""Tests for open404.config auto-recovery, validation, backups, and CLI integration."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from open404 import cli
from open404.config import (
    DEFAULTS,
    backups_dir,
    config_path,
    list_backups,
    load_config,
    reset_config,
    restore_backup,
    save_config,
    set_config_value,
)


class TestConfigRecovery(unittest.TestCase):
    def test_missing_config_returns_defaults_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "h"
            res = load_config(home, auto_repair=True)
            self.assertEqual(res.source, "defaults")
            self.assertFalse(res.recovered)
            self.assertFalse(res.repaired)
            self.assertEqual(res.config["midi_mode"], DEFAULTS["midi_mode"])
            self.assertFalse(home.exists())
            self.assertFalse(config_path(home).exists())

    def test_corrupt_config_quarantined_and_recovered_from_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "h"
            cfg1 = dict(DEFAULTS)
            cfg1["daemon_bpm"] = 128.0
            save_config(cfg1, home)

            cfg2 = dict(cfg1)
            cfg2["osc_port"] = 9123
            save_config(cfg2, home)
            baks = list_backups(home)
            self.assertEqual(len(baks), 1)

            # Corrupt current config.json
            config_path(home).write_text("{not valid json", encoding="utf-8")

            res = load_config(home, auto_repair=True)
            self.assertTrue(res.recovered)
            self.assertEqual(res.source, "backup")
            self.assertEqual(res.config["daemon_bpm"], 128.0)

            quarantined = list(backups_dir(home).glob("config.corrupt-*.json"))
            self.assertEqual(len(quarantined), 1)

            # config.json is valid JSON again
            reparsed = json.loads(config_path(home).read_text(encoding="utf-8"))
            self.assertEqual(reparsed["daemon_bpm"], 128.0)

    def test_invalid_fields_repaired_individually_and_unknown_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "h"
            home.mkdir(parents=True)
            bad = {
                "schema_version": 1,
                "osc_port": "abc",
                "midi_mode": "x",
                "daemon_bpm": 135.5,
                "future_feature_flag": {"enabled": True},
            }
            config_path(home).write_text(json.dumps(bad), encoding="utf-8")

            res = load_config(home, auto_repair=True)
            self.assertTrue(res.repaired)
            self.assertEqual(res.config["osc_port"], DEFAULTS["osc_port"])
            self.assertEqual(res.config["midi_mode"], DEFAULTS["midi_mode"])
            self.assertEqual(res.config["daemon_bpm"], 135.5)
            self.assertEqual(res.config["future_feature_flag"], {"enabled": True})
            self.assertEqual(len(res.messages), 2)

    def test_set_config_value_coercion_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "h"
            updated = set_config_value("osc_port", "9100", home)
            self.assertIs(type(updated["osc_port"]), int)
            self.assertEqual(updated["osc_port"], 9100)

            with self.assertRaises(KeyError):
                set_config_value("install", "x", home)
            with self.assertRaises(ValueError):
                set_config_value("daemon_bpm", "999", home)

    def test_reset_preserves_install_and_restore_backup_returns_newest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "h"
            cfg = dict(DEFAULTS)
            cfg["midi_mode"] = "mode_a"
            cfg["install"] = {"version": "1.0.0", "home": str(home)}
            save_config(cfg, home)

            set_config_value("daemon_bpm", "140", home)
            fresh = reset_config(home)
            self.assertEqual(fresh["midi_mode"], DEFAULTS["midi_mode"])
            self.assertEqual(fresh["install"]["version"], "1.0.0")

            restored, used = restore_backup(home=home)
            self.assertTrue(used.name.startswith("config-"))
            self.assertEqual(restored["daemon_bpm"], 140.0)

    def test_cli_config_drives_daemon_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "h"
            with patch.dict(os.environ, {"OPEN404_HOME": str(home)}):
                rc = cli.main(["config", "set", "midi_mode", "mode_a"])
                self.assertEqual(rc, 0)
                parsed = cli.build_parser().parse_args(["daemon"])
                self.assertEqual(parsed.midi_mode, "mode_a")


if __name__ == "__main__":
    unittest.main()
