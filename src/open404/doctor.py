"""Environment, config, and installation health checks (`open404 doctor`)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Callable

from open404.config import config_path, load_config, open404_home

_OPTIONAL_MODULES: tuple[tuple[str, str], ...] = (
    ("mido", "live MIDI I/O"),
    ("rtmidi", "python-rtmidi backend"),
    ("serial", "pyserial USB CDC"),
    ("pythonosc", "python-osc adapter"),
    ("aalink", "Ableton Link sync"),
    ("numpy", "NumPy resampling fast path"),
)

REPAIR_HINT_CMD = (
    "curl -fsSL https://raw.githubusercontent.com/enkayz/open404/main/install.py | python3 - --repair"
)


def _path_contains(bin_dir: Path) -> bool:
    raw_path = os.environ.get("PATH", "")
    if not raw_path:
        return False
    target = os.path.normcase(os.path.normpath(str(bin_dir)))
    for entry in raw_path.split(os.pathsep):
        if not entry:
            continue
        if os.path.normcase(os.path.normpath(entry)) == target:
            return True
    return False


def run_doctor(
    *,
    fix: bool = False,
    home: str | Path | None = None,
    out: Callable[[str], None] = print,
) -> int:
    """Inspect Open404-Live health; return 0 when healthy or 1 if any check failed."""
    root = open404_home(home)
    failures = 0
    needs_repair = False

    # 1. Python version
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info >= (3, 11):
        out(f"[ok]    Python {py_ver} ({sys.executable})")
    else:
        out(f"[fail]  Python {py_ver} is too old; requires >= 3.11")
        failures += 1

    # 2. Config health
    cfg_file = config_path(root)
    cfg_res = load_config(root, auto_repair=fix)
    if cfg_res.recovered or cfg_res.repaired:
        tag = "[fixed]" if fix else "[warn] "
        out(f"{tag} Config {cfg_file} ({cfg_res.source})")
        for msg in cfg_res.messages:
            out(f"        - {msg}")
        if not fix:
            out("        run: open404 doctor --fix")
    else:
        out(f"[ok]    Config {cfg_file} ({cfg_res.source})")

    # 3-6. Install record checks
    install_rec = cfg_res.config.get("install")
    if not isinstance(install_rec, dict) or not install_rec:
        out("[warn]  not installed via install.py (running from source/pip)")
    else:
        lib_dir_str = str(install_rec.get("lib_dir", ""))
        bin_dir_str = str(install_rec.get("bin_dir", ""))
        lib_cli = Path(lib_dir_str) / "open404" / "cli.py" if lib_dir_str else Path("")
        if lib_dir_str and lib_cli.is_file():
            out(f"[ok]    Installed library {lib_dir_str}")
        else:
            out(f"[fail]  Missing installed library ({lib_cli})")
            failures += 1
            needs_repair = True

        launcher_name = "open404.cmd" if os.name == "nt" else "open404"
        launcher_path = Path(bin_dir_str) / launcher_name if bin_dir_str else Path("")
        if bin_dir_str and launcher_path.is_file():
            out(f"[ok]    Launcher {launcher_path}")
        else:
            out(f"[fail]  Missing launcher ({launcher_path})")
            failures += 1
            needs_repair = True

        path_info = install_rec.get("path_integration", {})
        path_kind = path_info.get("kind", "none") if isinstance(path_info, dict) else "none"
        if path_kind == "none":
            out(f"[ok]    PATH integration disabled (invoke {launcher_path})")
        elif bin_dir_str and _path_contains(Path(bin_dir_str)):
            out(f"[ok]    PATH contains {bin_dir_str}")
        else:
            out(f"[warn]  open a new terminal (or add {bin_dir_str} to PATH)")

        rs_dir_str = str(install_rec.get("remote_script_dir", ""))
        if rs_dir_str:
            rs_dir = Path(rs_dir_str)
            if rs_dir.is_dir():
                out(f"[ok]    Ableton Remote Script {rs_dir}")
            else:
                out(f"[warn]  Ableton Remote Script missing: {rs_dir}")

        m4l_dir_str = str(install_rec.get("m4l_dir", ""))
        if m4l_dir_str:
            m4l_dir = Path(m4l_dir_str)
            amxd_files = list(m4l_dir.glob("*.amxd")) if m4l_dir.is_dir() else []
            if amxd_files:
                out(f"[ok]    Max for Live devices ({len(amxd_files)}) in {m4l_dir}")
            else:
                out(f"[warn]  No .amxd devices found in {m4l_dir}")

    # 7. Optional Python modules
    for mod_name, desc in _OPTIONAL_MODULES:
        spec = importlib.util.find_spec(mod_name)
        if spec is not None:
            out(f"[ok]    Optional {mod_name} ({desc})")
        else:
            out(f"[skip]  optional {mod_name} not installed ({desc})")

    # 8. Optional ffmpeg
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path:
        out(f"[ok]    Optional ffmpeg ({ffmpeg_path})")
    else:
        out("[skip]  optional ffmpeg not found (only needed for MP3/FLAC/OGG import)")

    if fix and needs_repair:
        installer = root / "install.py"
        if installer.is_file():
            out(f"[fixed] Running repair: {installer} --repair --home {root}")
            rc = subprocess.call(
                [sys.executable, str(installer), "--repair", "--home", str(root)]
            )
            if rc == 0:
                out("[ok]    Repair completed successfully")
                return 0
            out(f"[fail]  Repair exited with code {rc}")
            return 1
        out(f"[warn]  No local installer found; run:\n        {REPAIR_HINT_CMD}")

    return 1 if failures > 0 else 0
