"""Self-contained configuration manager with automatic recovery and backups.

Strictly Python 3.11+ stdlib only; imports no other open404 modules so the
standalone installer can load this file directly via importlib.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
from typing import Any, Callable

SCHEMA_VERSION: int = 1
CONFIG_BACKUPS_KEEP: int = 20
CORRUPT_KEEP: int = 10

_VALID_MIDI_MODES: tuple[str, ...] = ("mode_a", "mode_b")
_TRUE_STRINGS: frozenset[str] = frozenset({"true", "1", "yes", "on"})
_FALSE_STRINGS: frozenset[str] = frozenset({"false", "0", "no", "off"})

DEFAULTS: dict[str, Any] = {
    "schema_version": SCHEMA_VERSION,
    "midi_mode": "mode_b",
    "osc_host": "127.0.0.1",
    "osc_port": 9000,
    "daemon_bpm": 120.0,
    "idle_safe_clock": True,
    "auto_mono": True,
    "sd_root": "",
    "ableton_user_library": "",
    "install": {},
}

USER_KEYS: tuple[str, ...] = tuple(
    key for key in DEFAULTS if key not in ("schema_version", "install")
)


def _timestamp_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")


def open404_home(home: str | Path | None = None) -> Path:
    """Resolve Open404 home directory: explicit arg > OPEN404_HOME > ~/.open404."""
    if home is not None:
        return Path(home).expanduser().resolve()
    env_home = os.environ.get("OPEN404_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return (Path.home() / ".open404").resolve()


def config_path(home: str | Path | None = None) -> Path:
    return open404_home(home) / "config.json"


def backups_dir(home: str | Path | None = None) -> Path:
    return open404_home(home) / "backups" / "config"


def _clone_defaults() -> dict[str, Any]:
    out = dict(DEFAULTS)
    out["install"] = {}
    return out


def _validate_midi_mode(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError(f"expected string in {_VALID_MIDI_MODES}, got {value!r}")
    normalized = value.strip().lower()
    if normalized not in _VALID_MIDI_MODES:
        raise ValueError(f"must be one of {_VALID_MIDI_MODES}, got {value!r}")
    return normalized


def _validate_osc_host(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"expected non-empty host string, got {value!r}")
    return value.strip()


def _validate_osc_port(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError(f"expected integer port 0..65535, got {value!r}")
    try:
        port = int(value) if not isinstance(value, float) or value.is_integer() else -1
    except (TypeError, ValueError) as exc:
        raise ValueError(f"expected integer port 0..65535, got {value!r}") from exc
    if not (0 <= port <= 65535):
        raise ValueError(f"port must be in 0..65535, got {value!r}")
    return port


def _validate_daemon_bpm(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError(f"expected float BPM 40..200, got {value!r}")
    try:
        bpm = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"expected float BPM 40..200, got {value!r}") from exc
    if not (40.0 <= bpm <= 200.0):
        raise ValueError(f"BPM must be in 40..200, got {value!r}")
    return bpm


def _validate_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _TRUE_STRINGS:
            return True
        if low in _FALSE_STRINGS:
            return False
    raise ValueError(f"expected boolean (true/false/1/0/yes/no/on/off), got {value!r}")


def _validate_str(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError(f"expected string, got {value!r}")
    return value


def _validate_install(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"expected dict, got {type(value).__name__}")
    return dict(value)


def _validate_schema_version(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError(f"expected integer schema_version, got {value!r}")
    try:
        ver = int(value) if not isinstance(value, float) or value.is_integer() else -1
    except (TypeError, ValueError) as exc:
        raise ValueError(f"expected integer schema_version, got {value!r}") from exc
    if ver < 1:
        raise ValueError(f"schema_version must be >= 1, got {value!r}")
    return ver


VALIDATORS: dict[str, Callable[[Any], Any]] = {
    "schema_version": _validate_schema_version,
    "midi_mode": _validate_midi_mode,
    "osc_host": _validate_osc_host,
    "osc_port": _validate_osc_port,
    "daemon_bpm": _validate_daemon_bpm,
    "idle_safe_clock": _validate_bool,
    "auto_mono": _validate_bool,
    "sd_root": _validate_str,
    "ableton_user_library": _validate_str,
    "install": _validate_install,
}


def validate_config(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Validate and normalize a config dict, preserving unknown keys."""
    cfg = _clone_defaults()
    messages: list[str] = []

    if "schema_version" not in raw:
        cfg["schema_version"] = SCHEMA_VERSION
        messages.append(f"schema_version missing -> migrated to {SCHEMA_VERSION}")
    else:
        try:
            ver = _validate_schema_version(raw["schema_version"])
            if ver < SCHEMA_VERSION:
                cfg["schema_version"] = SCHEMA_VERSION
                messages.append(f"schema_version migrated {ver} -> {SCHEMA_VERSION}")
            elif ver > SCHEMA_VERSION:
                cfg["schema_version"] = ver
                messages.append(
                    f"config written by newer open404 (schema_version {ver} > {SCHEMA_VERSION})"
                )
            else:
                cfg["schema_version"] = ver
        except ValueError:
            cfg["schema_version"] = SCHEMA_VERSION
            messages.append(
                f"schema_version: invalid value {raw['schema_version']!r} -> reset to default {SCHEMA_VERSION}"
            )

    for key, validator in VALIDATORS.items():
        if key == "schema_version" or key not in raw:
            continue
        try:
            cfg[key] = validator(raw[key])
        except ValueError:
            default_val = DEFAULTS[key]
            cfg[key] = {} if isinstance(default_val, dict) else default_val
            messages.append(
                f"{key}: invalid value {raw[key]!r} -> reset to default {default_val!r}"
            )

    for key, val in raw.items():
        if key not in VALIDATORS:
            cfg[key] = val

    return cfg, messages


@dataclass(slots=True)
class ConfigLoadResult:
    """Result returned by load_config, describing recovery or field repairs."""

    config: dict[str, Any]
    source: str  # "file" | "backup" | "defaults"
    recovered: bool = False
    repaired: bool = False
    messages: list[str] = field(default_factory=list)
    backup_used: Path | None = None


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _prune_matching(directory: Path, pattern: str, keep: int) -> None:
    if not directory.is_dir():
        return
    matches = sorted(directory.glob(pattern), key=lambda p: p.name, reverse=True)
    for stale in matches[keep:]:
        try:
            stale.unlink()
        except OSError:
            continue


def list_backups(home: str | Path | None = None) -> list[Path]:
    """Return config backup files newest first."""
    bdir = backups_dir(home)
    if not bdir.is_dir():
        return []
    return sorted(bdir.glob("config-*.json"), key=lambda p: p.name, reverse=True)


def _quarantine_corrupt(path: Path, home: str | Path | None) -> Path | None:
    bdir = backups_dir(home)
    try:
        bdir.mkdir(parents=True, exist_ok=True)
        dest = bdir / f"config.corrupt-{_timestamp_utc()}.json"
        shutil.move(str(path), str(dest))
        _prune_matching(bdir, "config.corrupt-*", CORRUPT_KEEP)
        return dest
    except OSError:
        return None


def _find_valid_backup(home: str | Path | None) -> tuple[dict[str, Any], list[str], Path] | None:
    for cand in list_backups(home):
        parsed = _read_json_dict(cand)
        if parsed is None:
            continue
        cfg, msgs = validate_config(parsed)
        return cfg, msgs, cand
    return None


def save_config(
    cfg: dict[str, Any],
    home: str | Path | None = None,
    *,
    backup: bool = True,
) -> Path:
    """Validate and atomically write config.json, backing up prior valid config."""
    validated, _msgs = validate_config(cfg)
    root = open404_home(home)
    root.mkdir(parents=True, exist_ok=True)
    target = config_path(root)
    bdir = backups_dir(root)

    if backup and target.is_file() and _read_json_dict(target) is not None:
        bdir.mkdir(parents=True, exist_ok=True)
        bak_path = bdir / f"config-{_timestamp_utc()}.json"
        shutil.copy2(target, bak_path)
        _prune_matching(bdir, "config-*.json", CONFIG_BACKUPS_KEEP)

    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(validated, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return target


def load_config(
    home: str | Path | None = None,
    *,
    auto_repair: bool = True,
) -> ConfigLoadResult:
    """Load config.json safely; auto-recover from backup or defaults on error."""
    root = open404_home(home)
    target = config_path(root)
    result: ConfigLoadResult

    if target.exists():
        raw = _read_json_dict(target)
        if raw is not None:
            cfg, msgs = validate_config(raw)
            repaired = any("invalid value" in m or "migrated" in m for m in msgs)
            result = ConfigLoadResult(
                config=cfg,
                source="file",
                recovered=False,
                repaired=repaired,
                messages=msgs,
            )
        else:
            quarantined = _quarantine_corrupt(target, root)
            q_note = (
                f"corrupt config moved to {quarantined}"
                if quarantined is not None
                else f"corrupt config detected at {target}"
            )
            found = _find_valid_backup(root)
            if found is not None:
                cfg, msgs, bak_path = found
                all_msgs = [q_note, f"recovered from backup {bak_path.name}"] + msgs
                result = ConfigLoadResult(
                    config=cfg,
                    source="backup",
                    recovered=True,
                    repaired=bool(msgs),
                    messages=all_msgs,
                    backup_used=bak_path,
                )
            else:
                result = ConfigLoadResult(
                    config=_clone_defaults(),
                    source="defaults",
                    recovered=True,
                    repaired=False,
                    messages=[q_note, "no valid backup found -> restored defaults"],
                )
    else:
        found = _find_valid_backup(root)
        if found is not None:
            cfg, msgs, bak_path = found
            all_msgs = [f"config missing; recovered from backup {bak_path.name}"] + msgs
            result = ConfigLoadResult(
                config=cfg,
                source="backup",
                recovered=True,
                repaired=bool(msgs),
                messages=all_msgs,
                backup_used=bak_path,
            )
        else:
            result = ConfigLoadResult(
                config=_clone_defaults(),
                source="defaults",
                recovered=False,
                repaired=False,
                messages=[],
            )

    if auto_repair and (result.recovered or result.repaired) and root.is_dir():
        save_config(result.config, root, backup=False)

    return result


def restore_backup(
    backup: str | Path | None = None,
    home: str | Path | None = None,
) -> tuple[dict[str, Any], Path]:
    """Restore a specific backup or the newest valid backup as current config."""
    root = open404_home(home)
    if backup is not None:
        bak_path = Path(backup).expanduser().resolve()
        if not bak_path.is_file():
            raise FileNotFoundError(f"backup file not found: {bak_path}")
        raw = _read_json_dict(bak_path)
        if raw is None:
            raise ValueError(f"backup file is not valid JSON object: {bak_path}")
        cfg, _msgs = validate_config(raw)
        save_config(cfg, root, backup=True)
        return cfg, bak_path

    found = _find_valid_backup(root)
    if found is None:
        raise FileNotFoundError(f"no valid config backups found in {backups_dir(root)}")
    cfg, _msgs, bak_path = found
    save_config(cfg, root, backup=True)
    return cfg, bak_path


def reset_config(home: str | Path | None = None) -> dict[str, Any]:
    """Reset user settings to defaults while preserving the install record."""
    root = open404_home(home)
    current = load_config(root, auto_repair=False).config
    fresh = _clone_defaults()
    if isinstance(current.get("install"), dict):
        fresh["install"] = dict(current["install"])
    save_config(fresh, root, backup=True)
    return fresh


def set_config_value(
    key: str,
    raw_value: Any,
    home: str | Path | None = None,
) -> dict[str, Any]:
    """Set a single user-editable config key with type coercion and validation."""
    if key not in USER_KEYS:
        raise KeyError(f"unknown or read-only key {key!r}; valid keys: {', '.join(USER_KEYS)}")
    validator = VALIDATORS[key]
    coerced = validator(raw_value)
    root = open404_home(home)
    cfg = load_config(root, auto_repair=True).config
    cfg[key] = coerced
    save_config(cfg, root, backup=True)
    return cfg
