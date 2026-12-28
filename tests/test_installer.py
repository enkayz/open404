"""Tests for the single-interaction cross-platform installer (`install.py`)."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALLER_PATH = REPO_ROOT / "install.py"


def _load_installer():
    spec = importlib.util.spec_from_file_location("open404_install", str(INSTALLER_PATH))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["open404_install"] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_repo_tarball(tar_path: Path) -> None:
    include_items = (
        "src",
        "ableton_remote_script",
        "max_for_live",
        "install.py",
        "README.md",
        "pyproject.toml",
    )

    def _filter(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
        if "__pycache__" in info.name or info.name.endswith(".pyc") or ".git" in info.name.split("/"):
            return None
        return info

    with tarfile.open(tar_path, "w:gz") as tar:
        for item in include_items:
            src = REPO_ROOT / item
            tar.add(str(src), arcname=f"open404-main/{item}", filter=_filter)


class TestInstaller(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.inst = _load_installer()

    def test_local_install_repair_corrupt_recovery_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            ul = root / "User Library"

            rc = self.inst.main(
                [
                    "--yes",
                    "--home",
                    str(home),
                    "--source",
                    str(REPO_ROOT),
                    "--no-path",
                    "--no-pth",
                    "--ableton-user-library",
                    str(ul),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((home / "lib" / "open404" / "cli.py").is_file())
            launcher = home / "bin" / "open404_launcher.py"
            self.assertTrue(launcher.is_file())
            self.assertTrue((home / "bin" / "open404.cmd").is_file())
            if os.name != "nt":
                self.assertTrue((home / "bin" / "open404").is_file())

            rs_dir = ul / "Remote Scripts" / "Open404_MK2"
            m4l_dir = ul / "Open404 Devices"
            self.assertTrue((rs_dir / "__init__.py").is_file())
            self.assertTrue((rs_dir / self.inst.MARKER).is_file())
            self.assertEqual(len(list(m4l_dir.glob("*.amxd"))), 3)

            cfg_data = json.loads((home / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg_data["install"]["version"], "1.0.0")

            # Smoke test launcher via Python and POSIX shim
            ver_run = subprocess.run(
                [sys.executable, str(launcher), "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(ver_run.returncode, 0)
            self.assertIn("open404 1.0.0", ver_run.stdout)

            if os.name != "nt":
                sh_run = subprocess.run(
                    [str(home / "bin" / "open404"), "--version"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                self.assertEqual(sh_run.returncode, 0)
                self.assertIn("open404 1.0.0", sh_run.stdout)

            # Repair creates lib backup and config backup
            rc_rep = self.inst.main(
                [
                    "--repair",
                    "--home",
                    str(home),
                    "--source",
                    str(REPO_ROOT),
                    "--no-path",
                    "--no-pth",
                ]
            )
            self.assertEqual(rc_rep, 0)
            self.assertGreaterEqual(len(list((home / "backups" / "lib").glob("lib-*"))), 1)
            self.assertGreaterEqual(len(list((home / "backups" / "config").glob("config-*.json"))), 1)

            # Corrupt config auto-recovers on next CLI call
            (home / "config.json").write_text("{broken json", encoding="utf-8")
            env = dict(os.environ)
            env["OPEN404_HOME"] = str(home)
            rec_run = subprocess.run(
                [sys.executable, str(launcher), "config", "show"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(rec_run.returncode, 0)
            self.assertIn("recovered", rec_run.stderr.lower())
            recovered_json = json.loads((home / "config.json").read_text(encoding="utf-8"))
            self.assertIn("midi_mode", recovered_json)

            # Uninstall keeps config.json with empty install record
            rc_un = self.inst.main(["--uninstall", "--home", str(home)])
            self.assertEqual(rc_un, 0)
            self.assertFalse((home / "lib").exists())
            self.assertFalse((home / "bin").exists())
            self.assertFalse(rs_dir.exists())
            after_un = json.loads((home / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(after_un["install"], {})

    def test_archive_url_install(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tar_path = root / "open404-main.tar.gz"
            _make_repo_tarball(tar_path)
            home2 = root / "h2"

            rc = self.inst.main(
                [
                    "--yes",
                    "--home",
                    str(home2),
                    "--archive-url",
                    tar_path.as_uri(),
                    "--no-path",
                    "--no-pth",
                    "--no-ableton",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((home2 / "lib" / "open404" / "cli.py").is_file())

    def test_rc_block_upsert_idempotent_and_remove(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc_file = Path(tmp) / ".zshrc"
            original = "export FOO=bar\n"
            rc_file.write_text(original, encoding="utf-8")

            changed1 = self.inst._upsert_rc_block(rc_file, "/tmp/open404/bin")
            self.assertTrue(changed1)
            changed2 = self.inst._upsert_rc_block(rc_file, "/tmp/open404/bin")
            self.assertFalse(changed2)
            text = rc_file.read_text(encoding="utf-8")
            self.assertEqual(text.count(self.inst.RC_BEGIN), 1)

            removed = self.inst._remove_rc_block(rc_file)
            self.assertTrue(removed)
            self.assertEqual(rc_file.read_text(encoding="utf-8"), original)

    def test_detect_ableton_user_library_macos_default_and_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            with patch.object(sys, "platform", "darwin"):
                found_none, how_none = self.inst._detect_ableton_user_library(home_dir=fake_home)
                self.assertIsNone(found_none)
                self.assertEqual(how_none, "")

                ul = fake_home / "Music" / "Ableton" / "User Library"
                ul.mkdir(parents=True)
                found, how = self.inst._detect_ableton_user_library(home_dir=fake_home)
                self.assertEqual(found, ul)
                self.assertEqual(how, "default location")

    def test_is_interactive_shell_detects_ps1(self) -> None:
        with patch.object(sys, "ps1", ">>> ", create=True):
            self.assertTrue(self.inst._is_interactive_shell())


if __name__ == "__main__":
    unittest.main()
