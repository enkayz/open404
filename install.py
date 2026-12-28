#!/usr/bin/env python3
"""Single-interaction cross-platform installer for Open404-Live.

Works from a local clone, curl/PowerShell pipe, `python -c`, or interactive
REPL / IDLE / IPython / Jupyter shells. Pure Python stdlib only, ASCII-only
output, parses on Python 3.7+ (installing Open404-Live requires Python 3.11+).

For use with Roland SP-404MKII and Ableton Live. Not affiliated with or
endorsed by Roland Corporation or Ableton AG.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import site
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import urllib.error
import urllib.request

REPO = os.environ.get("OPEN404_REPO", "enkayz/open404")
DEFAULT_REF = "main"
MIN_PY = (3, 11)
RC_BEGIN = "# >>> open404 >>>"
RC_END = "# <<< open404 <<<"
MARKER = ".open404-installed"
LIB_BACKUPS_KEEP = 3

TRANSPORT_PKGS = ("mido", "python-rtmidi", "pyserial", "python-osc", "aalink")
DSP_PKGS = ("numpy",)


def _ts():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")


def _is_interactive_shell():
    return (
        hasattr(sys, "ps1")
        or "ipykernel" in sys.modules
        or "IPython" in sys.modules
        or "idlelib" in sys.modules
    )


def _resolve_home(home_arg=None):
    if home_arg:
        return Path(home_arg).expanduser().resolve()
    env_home = os.environ.get("OPEN404_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return (Path.home() / ".open404").resolve()


def _resolve_launcher_python():
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        sibling = exe.with_name("python.exe")
        if sibling.is_file():
            return str(sibling)
    return str(exe)


def _find_newer_python():
    candidates = [
        "python3.14",
        "python3.13",
        "python3.12",
        "python3.11",
        "python3",
        "python",
    ]
    probe = "import sys; print(int(sys.version_info[:2] >= (3, 11)))"
    for name in candidates:
        exe = shutil.which(name)
        if not exe:
            continue
        try:
            res = subprocess.run(
                [exe, "-c", probe],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=10,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip() == "1":
                return [exe]
        except (OSError, subprocess.SubprocessError):
            continue
    if os.name == "nt":
        py_launcher = shutil.which("py")
        if py_launcher:
            try:
                res = subprocess.run(
                    [py_launcher, "-3", "-c", probe],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if res.returncode == 0 and res.stdout.strip() == "1":
                    return [py_launcher, "-3"]
            except (OSError, subprocess.SubprocessError):
                return None
    return None


def _print_python_help():
    print("[fail]  Open404-Live requires Python 3.11 or newer.")
    print("        Detected: Python %d.%d.%d (%s)" % (
        sys.version_info.major, sys.version_info.minor, sys.version_info.micro, sys.executable
    ))
    print("        Install Python 3.12+ using one of:")
    print("          - Any OS:  https://www.python.org/downloads/")
    print("          - macOS:   brew install python@3.12")
    print("          - Windows: winget install Python.Python.3.12")
    print("          - Debian/Ubuntu: sudo apt install python3.12")


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="install.py",
        description="Single-interaction cross-platform installer for Open404-Live.",
    )
    parser.add_argument("-y", "--yes", action="store_true", help="Proceed without prompting.")
    parser.add_argument("--full", action="store_true", help="Install optional transport + dsp extras.")
    parser.add_argument("--with-transport", action="store_true", help="Install live MIDI/CDC/OSC/Link extras.")
    parser.add_argument("--with-dsp", action="store_true", help="Install optional numpy DSP fast path.")
    parser.add_argument("--ableton-user-library", default=None, help="Explicit Ableton User Library path.")
    parser.add_argument("--no-ableton", action="store_true", help="Skip Ableton Remote Script and M4L install.")
    parser.add_argument("--no-path", action="store_true", help="Do not modify shell rc files or PATH.")
    parser.add_argument("--no-pth", action="store_true", help="Do not write open404.pth into site-packages.")
    parser.add_argument("--home", default=None, help="Install root (default: ~/.open404 or $OPEN404_HOME).")
    parser.add_argument("--source", default=None, help="Path to local open404 source checkout.")
    parser.add_argument("--ref", default=DEFAULT_REF, help="Git ref/branch/SHA when downloading from GitHub.")
    parser.add_argument("--archive-url", default=None, help="Override tarball URL (supports file://).")
    parser.add_argument("--repair", action="store_true", help="Repair existing installation without prompting.")
    parser.add_argument("--uninstall", action="store_true", help="Uninstall Open404-Live (keeps user config).")
    parser.add_argument("--purge", action="store_true", help="With --uninstall, delete entire OPEN404_HOME.")
    parser.add_argument("--status", action="store_true", help="Show install health via open404 doctor.")
    parser.add_argument("--recover-config", action="store_true", help="Validate/recover config.json and exit.")
    return parser


def _detect_ableton_user_library(home_dir=None):
    base_home = Path(home_dir).expanduser() if home_dir is not None else Path.home()
    cfg_globs = []
    if sys.platform == "darwin":
        prefs_root = base_home / "Library" / "Preferences" / "Ableton"
        if prefs_root.is_dir():
            cfg_globs.extend(prefs_root.glob("Live */Library.cfg"))
    elif sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            prefs_root = Path(appdata) / "Ableton"
            if prefs_root.is_dir():
                cfg_globs.extend(prefs_root.glob("Live */Preferences/Library.cfg"))

    cfg_globs.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    ul_block_re = re.compile(r"<UserLibrary>(.*?)</UserLibrary>", re.DOTALL)
    path_re = re.compile(r'ProjectPath\s+Value="([^"]*)"')
    name_re = re.compile(r'ProjectName\s+Value="([^"]*)"')
    for cfg_file in cfg_globs:
        try:
            text = cfg_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        block_match = ul_block_re.search(text)
        if not block_match:
            continue
        block = block_match.group(1)
        p_match = path_re.search(block)
        n_match = name_re.search(block)
        if p_match and n_match:
            cand = Path(p_match.group(1)) / n_match.group(1)
            if cand.is_dir():
                return cand, "Library.cfg"

    defaults = []
    if sys.platform == "darwin":
        defaults.append(base_home / "Music" / "Ableton" / "User Library")
    elif sys.platform.startswith("win"):
        defaults.append(base_home / "Documents" / "Ableton" / "User Library")
        defaults.append(base_home / "OneDrive" / "Documents" / "Ableton" / "User Library")

    for cand in defaults:
        if cand.is_dir():
            return cand, "default location"
    return None, ""


def _safe_extract_tar(tar, dest):
    dest_resolved = Path(dest).resolve()
    if hasattr(tarfile, "data_filter"):
        tar.extractall(path=dest_resolved, filter="data")
        return
    for member in tar.getmembers():
        member_path = (dest_resolved / member.name).resolve()
        if member_path != dest_resolved and dest_resolved not in member_path.parents:
            raise ValueError("Unsafe archive path: %s" % member.name)
        if member.issym() or member.islnk():
            link_target = (member_path.parent / member.linkname).resolve()
            if link_target != dest_resolved and dest_resolved not in link_target.parents:
                raise ValueError("Unsafe archive link: %s" % member.name)
    tar.extractall(path=dest_resolved)


def _find_source_root(base_dir):
    base = Path(base_dir)
    if (base / "src" / "open404" / "cli.py").is_file():
        return base
    for child in sorted(base.iterdir()):
        if not child.is_dir():
            continue
        if (child / "src" / "open404" / "cli.py").is_file():
            return child
        for grandchild in sorted(child.iterdir()):
            if grandchild.is_dir() and (grandchild / "src" / "open404" / "cli.py").is_file():
                return grandchild
    return None


def _acquire_source(args, tmp_dir):
    if args.source:
        src = Path(args.source).expanduser().resolve()
        if not (src / "src" / "open404" / "cli.py").is_file():
            raise RuntimeError("Source path does not contain src/open404/cli.py: %s" % src)
        return src, "local checkout %s" % src

    script_file = globals().get("__file__")
    if script_file and script_file not in ("<stdin>", "<string>") and not args.archive_url:
        script_path = Path(script_file)
        if script_path.is_file():
            script_dir = script_path.resolve().parent
            if (script_dir / "src" / "open404" / "cli.py").is_file():
                return script_dir, "local checkout %s" % script_dir

    url = args.archive_url or ("https://github.com/%s/archive/%s.tar.gz" % (REPO, args.ref))
    label = args.archive_url if args.archive_url else ("github %s@%s" % (REPO, args.ref))
    archive_path = Path(tmp_dir) / "open404_src.tar.gz"
    req = urllib.request.Request(url, headers={"User-Agent": "open404-installer"})
    downloaded = False
    last_err = None
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            archive_path.write_bytes(resp.read())
        downloaded = True
    except (urllib.error.URLError, OSError, ValueError) as exc:
        last_err = exc

    if downloaded:
        extract_dir = Path(tmp_dir) / "extracted"
        extract_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive_path, "r:*") as tar:
            _safe_extract_tar(tar, extract_dir)
        found = _find_source_root(extract_dir)
        if found is None:
            raise RuntimeError("Downloaded archive missing src/open404/cli.py")
        return found, label

    # Fallback: git clone if available (handles macOS python.org SSL cert quirks)
    git_exe = shutil.which("git")
    if not args.archive_url and git_exe:
        clone_dir = Path(tmp_dir) / "clone"
        repo_url = "https://github.com/%s.git" % REPO
        proc = subprocess.run(
            [git_exe, "clone", "--depth", "1", "--branch", args.ref, repo_url, str(clone_dir)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and (clone_dir / "src" / "open404" / "cli.py").is_file():
            return clone_dir, "git clone %s@%s" % (REPO, args.ref)

    hint = (
        "Download failed: %s\n"
        "Hints:\n"
        "  - macOS python.org build: run 'Install Certificates.command'\n"
        "  - Or clone manually: git clone https://github.com/%s.git && python3 open404/install.py"
        % (last_err, REPO)
    )
    raise RuntimeError(hint)


def _read_version(src_root):
    init_file = Path(src_root) / "src" / "open404" / "__init__.py"
    try:
        text = init_file.read_text(encoding="utf-8")
        match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
        if match:
            return match.group(1)
    except OSError:
        return "unknown"
    return "unknown"


def _load_config_module(src_root):
    cfg_file = Path(src_root) / "src" / "open404" / "config.py"
    spec = importlib.util.spec_from_file_location("open404_config_bootstrap", str(cfg_file))
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load config module from %s" % cfg_file)
    module = importlib.util.module_from_spec(spec)
    sys.modules["open404_config_bootstrap"] = module
    spec.loader.exec_module(module)
    return module


def _ignore_pycache(_directory, names):
    return [n for n in names if n == "__pycache__" or n.endswith(".pyc") or n.endswith(".pyo")]


def _prune_backups(directory, pattern, keep):
    if not directory.is_dir():
        return
    entries = sorted(directory.glob(pattern), key=lambda p: p.name, reverse=True)
    for stale in entries[keep:]:
        try:
            if stale.is_dir():
                shutil.rmtree(stale)
            else:
                stale.unlink()
        except OSError:
            continue


def _upsert_rc_block(rc_path, bin_dir):
    path = Path(rc_path)
    block = '%s\nexport PATH="%s:$PATH"\n%s\n' % (RC_BEGIN, bin_dir, RC_END)
    existing = ""
    if path.is_file():
        existing = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        re.escape(RC_BEGIN) + r".*?" + re.escape(RC_END) + r"\n?",
        re.DOTALL,
    )
    if pattern.search(existing):
        updated = pattern.sub(block, existing, count=1)
    elif existing:
        sep = "" if existing.endswith("\n") else "\n"
        updated = existing + sep + "\n" + block
    else:
        updated = block
    if updated == existing:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(updated, encoding="utf-8")
    return True


def _remove_rc_block(rc_path):
    path = Path(rc_path)
    if not path.is_file():
        return False
    existing = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        r"\n?" + re.escape(RC_BEGIN) + r".*?" + re.escape(RC_END) + r"\n?",
        re.DOTALL,
    )
    if not pattern.search(existing):
        return False
    updated = pattern.sub("", existing, count=1)
    if updated == existing:
        return False
    path.write_text(updated, encoding="utf-8")
    return True


def _select_posix_rc_files(home_dir):
    shell_name = Path(os.environ.get("SHELL", "")).name.lower()
    files = []
    if shell_name == "zsh":
        files.append(home_dir / ".zshrc")
    elif shell_name == "bash":
        files.append(home_dir / ".bashrc")
        if sys.platform == "darwin":
            files.append(home_dir / ".bash_profile")
    elif shell_name == "fish":
        files.append(home_dir / ".config" / "fish" / "conf.d" / "open404.fish")
    else:
        files.append(home_dir / ".profile")
    profile = home_dir / ".profile"
    if profile.is_file() and profile not in files and shell_name != "fish":
        files.append(profile)
    return files


def _write_fish_conf(conf_path, bin_dir):
    content = "# Managed by open404 install.py\nfish_add_path -g %s\n" % shlex.quote(str(bin_dir))
    conf_path.parent.mkdir(parents=True, exist_ok=True)
    conf_path.write_text(content, encoding="utf-8")


def _update_windows_user_path(bin_dir, *, remove=False):
    if os.name != "nt":
        return False
    import winreg  # type: ignore[import-not-found]
    import ctypes

    target = str(bin_dir)
    target_norm = os.path.normcase(os.path.normpath(target))
    key = winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        "Environment",
        0,
        winreg.KEY_READ | winreg.KEY_WRITE,
    )
    try:
        try:
            current_val, reg_type = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            current_val, reg_type = "", winreg.REG_EXPAND_SZ
        parts = [p for p in current_val.split(";") if p]
        filtered = [p for p in parts if os.path.normcase(os.path.normpath(p)) != target_norm]
        if remove:
            if len(filtered) == len(parts):
                return False
            new_val = ";".join(filtered)
        else:
            if len(filtered) != len(parts):
                return False
            new_val = ";".join(parts + [target])
        winreg.SetValueEx(key, "Path", 0, reg_type, new_val)
    finally:
        winreg.CloseKey(key)

    try:
        result = ctypes.c_ulong(0)
        ctypes.windll.user32.SendMessageTimeoutW(
            0xFFFF, 0x1A, 0, "Environment", 2, 5000, ctypes.byref(result)
        )
    except Exception:
        return True
    return True


def _detect_pth_target():
    if site.ENABLE_USER_SITE:
        user_site = site.getusersitepackages()
        if user_site:
            return Path(user_site) / "open404.pth"
    if sys.prefix != sys.base_prefix:
        purelib = sysconfig.get_paths().get("purelib", "")
        if purelib:
            p = Path(purelib)
            if p.is_dir() and os.access(str(p), os.W_OK):
                return p / "open404.pth"
    return None


def _write_marker(directory, version):
    marker_path = Path(directory) / MARKER
    payload = {
        "version": version,
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    marker_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _write_launchers(bin_dir, lib_dir, launcher_python):
    bin_dir.mkdir(parents=True, exist_ok=True)
    launcher_py = bin_dir / "open404_launcher.py"
    launcher_code = (
        '"""Open404-Live launcher generated by install.py."""\n'
        "import os\n"
        "import sys\n"
        "\n"
        "_BIN = os.path.dirname(os.path.abspath(__file__))\n"
        "_HOME = os.path.dirname(_BIN)\n"
        'os.environ.setdefault("OPEN404_HOME", _HOME)\n'
        'if sys.version_info < (3, 11):\n'
        '    sys.stderr.write("open404 requires Python 3.11+\\n")\n'
        "    raise SystemExit(1)\n"
        '_LIB = os.path.join(_HOME, "lib")\n'
        "if _LIB not in sys.path:\n"
        "    sys.path.insert(0, _LIB)\n"
        "from open404.cli import main\n"
        "raise SystemExit(main())\n"
    )
    launcher_py.write_text(launcher_code, encoding="utf-8")

    posix_sh = bin_dir / "open404"
    posix_body = (
        "#!/bin/sh\n"
        "# Open404-Live launcher generated by install.py (repair: python3 ~/.open404/install.py --repair)\n"
        "OPEN404_PY=%s\n"
        'if [ ! -x "$OPEN404_PY" ]; then OPEN404_PY="$(command -v python3 || command -v python)"; fi\n'
        'exec "$OPEN404_PY" %s "$@"\n'
    ) % (shlex.quote(launcher_python), shlex.quote(str(launcher_py)))
    posix_sh.write_text(posix_body, encoding="utf-8")
    try:
        os.chmod(str(posix_sh), 0o755)
    except OSError:
        posix_sh.stat()

    win_cmd = bin_dir / "open404.cmd"
    win_body = (
        "@echo off\r\n"
        "setlocal\r\n"
        'set "OPEN404_PY=%s"\r\n'
        'if not exist "%%OPEN404_PY%%" set "OPEN404_PY=py"\r\n'
        '"%%OPEN404_PY%%" "%%~dp0open404_launcher.py" %%*\r\n'
    ) % launcher_python
    win_cmd.write_text(win_body, encoding="utf-8", newline="")
    return launcher_py


def _read_install_record_tolerant(home):
    cfg_file = home / "config.json"
    if cfg_file.is_file():
        try:
            data = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("install"), dict):
                return data
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            data = None
    cfg_py = home / "lib" / "open404" / "config.py"
    if cfg_py.is_file():
        try:
            spec = importlib.util.spec_from_file_location("open404_cfg_uninstall", str(cfg_py))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod.load_config(home, auto_repair=False).config
        except Exception:
            return {}
    return {}


def _uninstall(home, purge=False):
    print("Uninstalling Open404-Live from %s" % home)
    cfg = _read_install_record_tolerant(home)
    rec = cfg.get("install", {}) if isinstance(cfg.get("install"), dict) else {}
    removed = []

    bin_dir = Path(rec.get("bin_dir", str(home / "bin")))
    home_dir = Path.home()

    # 1. Remove shell rc blocks / fish file
    rc_candidates = [
        home_dir / ".bashrc",
        home_dir / ".zshrc",
        home_dir / ".bash_profile",
        home_dir / ".profile",
    ]
    path_info = rec.get("path_integration", {})
    if isinstance(path_info, dict):
        for f in path_info.get("files", []):
            p = Path(f)
            if p not in rc_candidates and p.name != "open404.fish":
                rc_candidates.append(p)
    for rc_path in rc_candidates:
        if rc_path.is_file():
            try:
                text = rc_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if RC_BEGIN in text:
                rc_bak_dir = home / "backups" / "rc"
                rc_bak_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(rc_path), str(rc_bak_dir / ("%s-%s" % (rc_path.name, _ts()))))
                if _remove_rc_block(rc_path):
                    removed.append("PATH block in %s" % rc_path)
    fish_file = home_dir / ".config" / "fish" / "conf.d" / "open404.fish"
    if fish_file.is_file():
        fish_file.unlink()
        removed.append(str(fish_file))

    if os.name == "nt":
        try:
            if _update_windows_user_path(bin_dir, remove=True):
                removed.append("Windows PATH entry %s" % bin_dir)
        except Exception as exc:
            print("[warn]  Could not update Windows PATH: %s" % exc)

    # 2. Remove .pth files pointing into home
    pth_candidates = []
    if rec.get("pth_file"):
        pth_candidates.append(Path(rec["pth_file"]))
    detected_pth = _detect_pth_target()
    if detected_pth is not None and detected_pth not in pth_candidates:
        pth_candidates.append(detected_pth)
    purelib = sysconfig.get_paths().get("purelib", "")
    if purelib:
        pl_pth = Path(purelib) / "open404.pth"
        if pl_pth not in pth_candidates:
            pth_candidates.append(pl_pth)
    for pth in pth_candidates:
        if not pth.is_file():
            continue
        try:
            content = pth.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if str(home) in content:
            pth.unlink()
            removed.append(str(pth))

    # 3. Remove marker-verified Ableton Remote Script / M4L dirs
    ableton_targets = []
    for key in ("remote_script_dir", "m4l_dir"):
        if rec.get(key):
            ableton_targets.append(Path(rec[key]))
    ul_det, _how = _detect_ableton_user_library()
    if ul_det is not None:
        ableton_targets.append(ul_det / "Remote Scripts" / "Open404_MK2")
        ableton_targets.append(ul_det / "Open404 Devices")
    seen_targets = set()
    for target in ableton_targets:
        key_str = str(target)
        if key_str in seen_targets:
            continue
        seen_targets.add(key_str)
        if target.is_dir() and (target / MARKER).is_file():
            shutil.rmtree(target)
            removed.append(str(target))

    # 4. Remove install directories inside home
    for rel in ("bin", "lib", "lib.new", "share", "venv", os.path.join("backups", "lib")):
        p = home / rel
        if p.exists():
            shutil.rmtree(p)
            removed.append(str(p))

    if purge:
        if home.exists():
            shutil.rmtree(home)
            removed.append(str(home))
    else:
        cfg_file = home / "config.json"
        if isinstance(cfg, dict) and home.exists():
            cfg["install"] = {}
            cfg_file.write_text(json.dumps(cfg, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if removed:
        print("[ok]    Removed:")
        for item in removed:
            print("          - %s" % item)
    else:
        print("[ok]    Nothing to remove.")
    if not purge:
        print("[ok]    Preserved user config and backups under %s" % home)
    return 0


def _append_log(log_path, message):
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(log_path), "a", encoding="utf-8") as handle:
            handle.write("[%s] %s\n" % (_ts(), message))
    except OSError:
        return None
    return None


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)

    # 1. Python version check with transparent relaunch
    if sys.version_info[:2] < MIN_PY:
        newer = _find_newer_python()
        script_file = globals().get("__file__")
        if newer and script_file and script_file not in ("<stdin>", "<string>") and Path(script_file).is_file():
            print("[warn]  Python %d.%d is older than 3.11; relaunching with %s" % (
                sys.version_info.major, sys.version_info.minor, " ".join(newer)
            ))
            return subprocess.call(newer + [script_file] + list(argv or []))
        _print_python_help()
        return 1

    # 2. Resolve home & launcher python
    home = _resolve_home(args.home)
    os.environ["OPEN404_HOME"] = str(home)
    base_python = _resolve_launcher_python()
    launcher_py = home / "bin" / "open404_launcher.py"

    # 3. --status
    if args.status:
        if not launcher_py.is_file():
            print("open404 is not installed in %s" % home)
            return 1
        return subprocess.call([base_python, str(launcher_py), "doctor"])

    # 4. --uninstall
    if args.uninstall:
        return _uninstall(home, purge=args.purge)

    # 5. Acquire source
    with tempfile.TemporaryDirectory(prefix="open404_install_") as tmp_dir:
        try:
            src_root, source_label = _acquire_source(args, tmp_dir)
        except RuntimeError as exc:
            print("[fail]  %s" % exc)
            return 1

        version = _read_version(src_root)

        # 6. Load config module directly from source
        try:
            cfg_mod = _load_config_module(src_root)
        except Exception as exc:
            print("[fail]  Could not load config bootstrap: %s" % exc)
            return 1

        cfg_res = cfg_mod.load_config(home, auto_repair=True)
        prev = cfg_res.config.get("install", {}) if isinstance(cfg_res.config.get("install"), dict) else {}

        if args.recover_config:
            print("Config path: %s" % cfg_mod.config_path(home))
            print("Source:      %s" % cfg_res.source)
            for msg in cfg_res.messages:
                print("  - %s" % msg)
            return 0

        # 7. Plan
        extras = []
        if args.full:
            extras = ["transport", "dsp"]
        else:
            if args.with_transport:
                extras.append("transport")
            if args.with_dsp:
                extras.append("dsp")
            if not extras and args.repair and isinstance(prev.get("extras"), list):
                extras = [str(e) for e in prev.get("extras", [])]

        ableton_ul = None
        ableton_how = ""
        if not args.no_ableton:
            if args.ableton_user_library:
                ableton_ul = Path(args.ableton_user_library).expanduser().resolve()
                ableton_how = "--ableton-user-library"
            elif prev.get("ableton_user_library") and Path(prev["ableton_user_library"]).is_dir():
                ableton_ul = Path(prev["ableton_user_library"])
                ableton_how = "previous install"
            elif cfg_res.config.get("ableton_user_library") and Path(cfg_res.config["ableton_user_library"]).is_dir():
                ableton_ul = Path(cfg_res.config["ableton_user_library"])
                ableton_how = "config.json"
            else:
                ableton_ul, ableton_how = _detect_ableton_user_library()

        prev_path_kind = ""
        if isinstance(prev.get("path_integration"), dict):
            prev_path_kind = str(prev["path_integration"].get("kind", ""))
        do_path = not args.no_path
        if args.repair and not args.no_path and prev_path_kind == "none":
            do_path = False

        pth_target = None if args.no_pth else _detect_pth_target()
        rc_files = _select_posix_rc_files(Path.home()) if (do_path and os.name != "nt") else []

        # 8. Summary & single interaction
        py_ver = "%d.%d.%d" % (sys.version_info.major, sys.version_info.minor, sys.version_info.micro)
        print("=== Open404-Live Installer (v%s) ===" % version)
        print("Python   %s  %s [ok]" % (py_ver, base_python))
        print("Source   %s" % source_label)
        print("Install  %s" % home)
        if ableton_ul is not None:
            print("Ableton  %s (%s) -> Remote Script + M4L devices" % (ableton_ul, ableton_how))
        elif args.no_ableton:
            print("Ableton  skipped (--no-ableton)")
        else:
            print("Ableton  not found (skip; re-run with --ableton-user-library PATH)")
        if not do_path:
            print("PATH     unchanged (--no-path)")
        elif os.name == "nt":
            print("PATH     add %s via HKCU\\Environment\\Path" % (home / "bin"))
        else:
            print("PATH     add %s via %s" % (home / "bin", ", ".join(str(p) for p in rc_files)))
        if pth_target is not None:
            print("Shells   import open404 via %s" % pth_target)
        else:
            print("Shells   skipped (--no-pth or non-writable site-packages)")
        if extras:
            print("Extras   %s (inside %s)" % (", ".join(extras), home / "venv"))
        else:
            print("Extras   none (choose [f]ull for live MIDI/Link/numpy)")
        cfg_line = "Config   %s" % cfg_res.source
        if cfg_res.messages:
            cfg_line += " (%s)" % "; ".join(cfg_res.messages)
        print(cfg_line)

        if args.yes or args.repair:
            choice = "y"
        elif _is_interactive_shell() or sys.stdin.isatty():
            try:
                raw_ans = input("Proceed? [Y]es / [f]ull (adds live MIDI/Link/numpy extras) / [n]o: ")
            except KeyboardInterrupt:
                print("\nAborted - nothing changed.")
                return 130
            except EOFError:
                raw_ans = ""
            choice = raw_ans.strip().lower() or "y"
        else:
            print("non-interactive: proceeding with defaults")
            choice = "y"

        if choice.startswith("n"):
            print("Cancelled - nothing changed.")
            return 1
        if choice.startswith("f"):
            extras = ["transport", "dsp"]

        # 9. Execute
        log_path = home / "install.log"
        step = "init"
        lib_dir = home / "lib"
        lib_new = home / "lib.new"
        bin_dir = home / "bin"
        share_dir = home / "share"
        venv_dir = home / "venv"
        backups_lib = home / "backups" / "lib"
        backups_rc = home / "backups" / "rc"
        backups_ableton = home / "backups" / "ableton"
        launcher_python = base_python
        installed_venv = ""
        lib_backup_created = None
        remote_script_dir = ""
        m4l_dir = ""
        path_integration = {"kind": "none"}
        pth_written = ""

        def _log(msg):
            print(msg)
            _append_log(log_path, msg)

        try:
            # Step 1: directories
            step = "create directories"
            for d in (
                home,
                home / "backups" / "config",
                backups_lib,
                backups_rc,
                backups_ableton,
                share_dir,
            ):
                d.mkdir(parents=True, exist_ok=True)
            _log("[ok]    Prepared directories under %s" % home)

            # Step 2: atomic lib swap
            step = "copy library"
            if lib_new.exists():
                shutil.rmtree(lib_new)
            shutil.copytree(
                str(src_root / "src" / "open404"),
                str(lib_new / "open404"),
                ignore=_ignore_pycache,
            )
            if lib_dir.exists():
                lib_backup_created = backups_lib / ("lib-%s" % _ts())
                shutil.move(str(lib_dir), str(lib_backup_created))
                _prune_backups(backups_lib, "lib-*", LIB_BACKUPS_KEEP)
            os.replace(str(lib_new), str(lib_dir))
            _log("[ok]    Installed library to %s" % lib_dir)

            # Step 3: share assets + copy of installer
            step = "copy share assets"
            rs_src = src_root / "ableton_remote_script" / "Open404_MK2"
            rs_share = share_dir / "Open404_MK2"
            if rs_share.exists():
                shutil.rmtree(rs_share)
            if rs_src.is_dir():
                shutil.copytree(str(rs_src), str(rs_share), ignore=_ignore_pycache)

            m4l_share = share_dir / "max_for_live"
            m4l_share.mkdir(parents=True, exist_ok=True)
            for maxpat in (src_root / "max_for_live").glob("*.maxpat"):
                shutil.copy2(str(maxpat), str(m4l_share / maxpat.name))

            readme_src = src_root / "README.md"
            if readme_src.is_file():
                shutil.copy2(str(readme_src), str(share_dir / "README.md"))

            installer_src = src_root / "install.py"
            if installer_src.is_file():
                shutil.copy2(str(installer_src), str(home / "install.py"))
            _log("[ok]    Copied share assets and installer to %s" % share_dir)

            # Step 4: optional extras venv
            step = "install extras"
            if extras:
                pkgs = []
                if "transport" in extras:
                    pkgs.extend(TRANSPORT_PKGS)
                if "dsp" in extras:
                    pkgs.extend(DSP_PKGS)
                try:
                    rc_venv = subprocess.call([base_python, "-m", "venv", str(venv_dir)])
                    venv_py = (
                        venv_dir / "Scripts" / "python.exe"
                        if os.name == "nt"
                        else venv_dir / "bin" / "python"
                    )
                    if rc_venv != 0 or not venv_py.is_file():
                        raise RuntimeError("venv creation failed (exit %d)" % rc_venv)
                    rc_pip = subprocess.call(
                        [str(venv_py), "-m", "pip", "install", "--upgrade"] + pkgs
                    )
                    if rc_pip != 0:
                        raise RuntimeError("pip install failed (exit %d)" % rc_pip)
                    launcher_python = str(venv_py)
                    installed_venv = str(venv_dir)
                    _log("[ok]    Installed extras (%s) in %s" % (", ".join(extras), venv_dir))
                except Exception as exc:
                    if venv_dir.exists():
                        shutil.rmtree(venv_dir, ignore_errors=True)
                    _log("[warn]  extras skipped: %s (Linux: sudo apt install python3-venv)" % exc)
                    extras = []

            # Step 5: launchers
            step = "write launchers"
            launcher_py = _write_launchers(bin_dir, lib_dir, launcher_python)
            _log("[ok]    Wrote launchers in %s" % bin_dir)

            # Step 6: smoke test
            step = "smoke test"
            smoke = subprocess.run(
                [launcher_python, str(launcher_py), "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if smoke.returncode != 0:
                if lib_backup_created is not None and lib_backup_created.is_dir():
                    if lib_dir.exists():
                        shutil.rmtree(lib_dir)
                    shutil.move(str(lib_backup_created), str(lib_dir))
                raise RuntimeError("smoke test failed: %s" % (smoke.stderr.strip() or smoke.stdout.strip()))
            _log("[ok]    Smoke test passed (%s)" % smoke.stdout.strip())

            # Step 7: Ableton Remote Script + M4L .amxd devices
            step = "install Ableton assets"
            if ableton_ul is not None:
                ableton_ul.mkdir(parents=True, exist_ok=True)
                rs_dest = ableton_ul / "Remote Scripts" / "Open404_MK2"
                rs_dest.parent.mkdir(parents=True, exist_ok=True)
                if rs_dest.exists():
                    shutil.move(str(rs_dest), str(backups_ableton / ("Open404_MK2-%s" % _ts())))
                shutil.copytree(str(rs_share), str(rs_dest), ignore=_ignore_pycache)
                _write_marker(rs_dest, version)
                remote_script_dir = str(rs_dest)
                _log("[ok]    Installed Remote Script to %s" % rs_dest)

                m4l_build_dir = share_dir / "m4l_build"
                build_res = subprocess.run(
                    [
                        launcher_python,
                        str(launcher_py),
                        "build-m4l",
                        "--output-dir",
                        str(m4l_build_dir),
                        "--confirm",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                if build_res.returncode != 0:
                    _log("[warn]  Could not compile M4L devices: %s" % build_res.stderr.strip())
                else:
                    m4l_dest = ableton_ul / "Open404 Devices"
                    if m4l_dest.exists():
                        shutil.move(str(m4l_dest), str(backups_ableton / ("Open404_Devices-%s" % _ts())))
                    m4l_dest.mkdir(parents=True, exist_ok=True)
                    amxd_count = 0
                    for amxd in sorted(m4l_build_dir.glob("*.amxd")):
                        shutil.copy2(str(amxd), str(m4l_dest / amxd.name))
                        amxd_count += 1
                    _write_marker(m4l_dest, version)
                    m4l_dir = str(m4l_dest)
                    _log("[ok]    Installed %d Max for Live .amxd devices to %s" % (amxd_count, m4l_dest))
                _log("[ok]    Ableton: restart Live, then Preferences > Link, Tempo & MIDI > Control Surface: Open404_MK2")

            # Step 8: PATH integration
            step = "update PATH"
            if do_path:
                try:
                    if os.name == "nt":
                        _update_windows_user_path(bin_dir, remove=False)
                        path_integration = {"kind": "windows_registry", "entry": str(bin_dir)}
                        _log("[ok]    Updated Windows user PATH with %s" % bin_dir)
                    else:
                        updated_files = []
                        for rc_path in rc_files:
                            if rc_path.name == "open404.fish":
                                _write_fish_conf(rc_path, bin_dir)
                                updated_files.append(str(rc_path))
                            else:
                                if rc_path.is_file():
                                    shutil.copy2(
                                        str(rc_path),
                                        str(backups_rc / ("%s-%s" % (rc_path.name, _ts()))),
                                    )
                                _upsert_rc_block(rc_path, str(bin_dir))
                                updated_files.append(str(rc_path))
                        path_integration = {"kind": "posix_rc", "files": updated_files}
                        _log("[ok]    Updated PATH in %s" % ", ".join(updated_files))
                except Exception as exc:
                    path_integration = {"kind": "none"}
                    _log("[warn]  PATH update skipped: %s" % exc)

            # Step 9: .pth file for Python shells
            step = "write .pth"
            if pth_target is not None:
                try:
                    pth_target.parent.mkdir(parents=True, exist_ok=True)
                    pth_target.write_text(str(lib_dir) + "\n", encoding="utf-8")
                    pth_written = str(pth_target)
                    _log("[ok]    Wrote %s" % pth_target)
                except OSError as exc:
                    _log("[warn]  Could not write %s: %s" % (pth_target, exc))

            # Step 10: save config
            step = "save config"
            cfg = cfg_res.config
            if ableton_ul is not None:
                cfg["ableton_user_library"] = str(ableton_ul)
            cfg["install"] = {
                "version": version,
                "installed_at": datetime.now(timezone.utc).isoformat(),
                "home": str(home),
                "lib_dir": str(lib_dir),
                "bin_dir": str(bin_dir),
                "share_dir": str(share_dir),
                "launcher_python": launcher_python,
                "base_python": base_python,
                "source": source_label,
                "extras": extras,
                "venv": installed_venv,
                "ableton_user_library": str(ableton_ul) if ableton_ul is not None else "",
                "remote_script_dir": remote_script_dir,
                "m4l_dir": m4l_dir,
                "path_integration": path_integration,
                "pth_file": pth_written,
            }
            cfg_mod.save_config(cfg, home, backup=True)
            _log("[ok]    Saved config to %s" % cfg_mod.config_path(home))
        except Exception as exc:
            _log("[fail]  %s: %s" % (step, exc))
            _log("Previous install/config preserved in %s. Re-run with --repair." % (home / "backups"))
            return 1

        # Step 11: doctor output (display only)
        print("")
        print("--- Health Check ---")
        subprocess.call([launcher_python, str(launcher_py), "doctor"])

        # Step 12: final summary box
        inv = "open404" if do_path else str(bin_dir / ("open404.cmd" if os.name == "nt" else "open404"))
        print("")
        print("+------------------------------------------------------------------+")
        print("| Open404-Live v%s installed successfully" % version)
        print("+------------------------------------------------------------------+")
        print("| Try:       %s --help" % inv)
        print("| Health:    %s doctor" % inv)
        print("| Config:    %s config show" % inv)
        if pth_written:
            print("| Shells:    python -m open404 --help")
        if do_path:
            print("| Note:      open a NEW terminal so PATH updates take effect")
        else:
            print("| Launcher:  %s" % inv)
        print("| Repair:    python3 %s --repair" % (home / "install.py"))
        print("| Uninstall: python3 %s --uninstall" % (home / "install.py"))
        print("+------------------------------------------------------------------+")
        return 0


def _entry():
    if _is_interactive_shell():
        argv = shlex.split(os.environ.get("OPEN404_INSTALL_ARGS", ""))
        code = main(argv)
        print("open404 installer finished (exit code %d)" % code)
        return code
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    _entry()
