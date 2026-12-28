"""FAT32 & exFAT (>32GB) SD card validator, loader, and safe PROJECT_nn builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re

from open404.core.constants import (
    PADCONF_LEGACY_SIZE_BYTES,
    PADCONF_SIZE_BYTES,
    TOTAL_PADS,
    WAV_FORMAT_IEEE_FLOAT,
    pattern_filename,
    sample_filename,
)
from open404.core.dsp_resample import AudioDecodeError, inspect_wav_format_tag
from open404.core.models import SPProject
from open404.formats.padconf import (
    PadConfOverlay,
    create_timestamped_backup,
    save_padconf,
)
from open404.formats.pattern import (
    decode_pattern_bin,
    save_pattern_bin,
    save_pattern_smf,
)
from open404.formats.smp import (
    SMPContainer,
    decode_smp,
    encode_canonical_wav,
    encode_smp,
)

# Windows / FAT32 / exFAT illegal filename characters
_ILLEGAL_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_FAT32_MAX_FILE_BYTES = 4 * 1024 * 1024 * 1024 - 1  # 4 GiB - 1


@dataclass(slots=True)
class ValidationIssue:
    """Single SD validation finding (error or warning)."""

    severity: str  # "error" or "warning"
    path: str
    message: str


@dataclass(slots=True)
class ValidationReport:
    """Aggregated FAT32 / exFAT SD validation report."""

    root: Path
    issues: list[ValidationIssue] = field(default_factory=list)
    projects_found: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)


@dataclass(slots=True)
class SDWriteReport:
    """Summary of planned or executed PROJECT_nn writes."""

    project_dir: Path
    dry_run: bool
    files_planned: list[str] = field(default_factory=list)
    backups_created: list[str] = field(default_factory=list)


def sanitize_sd_filename(name: str, *, max_length: int = 48) -> str:
    """Sanitize a filename for safe storage on both FAT32 and exFAT SD cards."""
    cleaned = _ILLEGAL_CHARS_RE.sub("_", name.strip())
    cleaned = cleaned.rstrip(" .")
    if not cleaned:
        cleaned = "OPEN404"
    return cleaned[:max_length].rstrip(" .") or "OPEN404"


def _parse_project_number(dirname: str) -> int:
    match = re.fullmatch(r"PROJECT_(\d{2})", dirname.upper())
    if match:
        num = int(match.group(1))
        if 1 <= num <= 16:
            return num
    return 1


def validate_sd_tree(root: Path, *, filesystem: str = "exfat") -> ValidationReport:
    """Validate an SP-404MKII SD card root or single PROJECT_nn directory."""
    report = ValidationReport(root=root)
    if not root.exists():
        report.issues.append(ValidationIssue("error", str(root), "Directory does not exist"))
        return report

    check_fat32 = filesystem.lower() == "fat32"
    for entry in root.rglob("*"):
        rel = str(entry.relative_to(root))
        name = entry.name
        if name == ".DS_Store" or name.startswith("._"):
            report.issues.append(
                ValidationIssue("warning", rel, "macOS metadata artifact should be removed")
            )
        if _ILLEGAL_CHARS_RE.search(name):
            report.issues.append(
                ValidationIssue("error", rel, "Contains FAT32/exFAT illegal character")
            )
        if name.endswith(" ") or name.endswith("."):
            report.issues.append(
                ValidationIssue("error", rel, "Trailing dot/space is invalid on FAT32/exFAT")
            )
        if entry.is_file():
            size = entry.stat().st_size
            if check_fat32 and size > _FAT32_MAX_FILE_BYTES:
                report.issues.append(
                    ValidationIssue("error", rel, "Exceeds FAT32 4 GiB single-file limit")
                )
            upper = name.upper()
            if upper == "PADCONF.BIN":
                if size not in (PADCONF_SIZE_BYTES, PADCONF_LEGACY_SIZE_BYTES):
                    report.issues.append(
                        ValidationIssue(
                            "error",
                            rel,
                            f"Invalid PADCONF.BIN size: {size} (expected {PADCONF_SIZE_BYTES})",
                        )
                    )
                elif size == PADCONF_LEGACY_SIZE_BYTES:
                    report.issues.append(
                        ValidationIssue(
                            "warning",
                            rel,
                            "Legacy 31,488-byte PADCONF.BIN detected (will upgrade on write)",
                        )
                    )
            elif upper.endswith(".SMP"):
                try:
                    decode_smp(entry.read_bytes())
                except ValueError as exc:
                    report.issues.append(ValidationIssue("error", rel, f"Invalid .SMP: {exc}"))
            elif upper.startswith("PTN") and upper.endswith(".BIN"):
                try:
                    decode_pattern_bin(entry.read_bytes())
                except ValueError as exc:
                    report.issues.append(ValidationIssue("error", rel, f"Invalid PTN: {exc}"))
            elif upper.endswith(".WAV") and "IMPORT" in (p.upper() for p in entry.parts):
                try:
                    tag = inspect_wav_format_tag(entry.read_bytes())
                    if tag == WAV_FORMAT_IEEE_FLOAT:
                        report.issues.append(
                            ValidationIssue(
                                "error",
                                rel,
                                "IEEE 32-bit float WAV rejected by SP-404MKII SD import",
                            )
                        )
                except AudioDecodeError as exc:
                    report.issues.append(ValidationIssue("warning", rel, str(exc)))

    if (root / "PADCONF.BIN").exists():
        report.projects_found.append(root.name)
    else:
        for padconf in sorted(root.rglob("PADCONF.BIN")):
            report.projects_found.append(padconf.parent.name)
    return report


def load_sp_project(project_dir: Path) -> SPProject:
    """Load PADCONF.BIN, SMPL/*.SMP, and PTN/*.BIN into an SPProject instance."""
    padconf_path = project_dir / "PADCONF.BIN"
    if not padconf_path.exists():
        raise FileNotFoundError(f"Missing PADCONF.BIN in {project_dir}")
    overlay = PadConfOverlay.from_file(padconf_path)
    project_num = _parse_project_number(project_dir.name)
    project = overlay.to_project(project_number=project_num)

    smpl_dir = project_dir / "SMPL"
    if smpl_dir.is_dir():
        for slot in range(TOTAL_PADS):
            smp_path = smpl_dir / sample_filename(slot)
            if smp_path.exists():
                container = decode_smp(smp_path.read_bytes())
                pad = project.pads[slot]
                pad.populated = True
                pad.sample_rate = container.sample_rate
                pad.channels = container.channels
                pad.raw_pcm = container.pcm_bytes
                pad.header_remnant = container.header_remnant
                if pad.end_frame == 0:
                    pad.end_frame = container.num_frames
                if pad.loop_frame == 0 and container.loop_start > 0:
                    pad.loop_frame = container.loop_start

    ptn_dir = project_dir / "PTN"
    if ptn_dir.is_dir():
        for slot in range(TOTAL_PADS):
            ptn_path = ptn_dir / pattern_filename(slot)
            if ptn_path.exists():
                project.patterns[slot] = decode_pattern_bin(
                    ptn_path.read_bytes(), slot_index=slot
                )
    return project


def build_sp_project_dir(
    project: SPProject,
    target_dir: Path,
    *,
    existing_padconf: bytes | None = None,
    dry_run: bool = True,
    confirm: bool = False,
    write_import_wav_mirror: bool = False,
    write_midi_backups: bool = True,
    raw_bmp: bytes | None = None,
) -> SDWriteReport:
    """Build or safely patch an SP-404MKII PROJECT_nn directory tree."""
    report = SDWriteReport(project_dir=target_dir, dry_run=dry_run or not confirm)
    base_raw = existing_padconf or project.raw_padconf
    overlay = (
        PadConfOverlay(base_raw)
        if base_raw is not None
        else PadConfOverlay.create_default(name=project.name, bpm=project.bpm)
    )
    overlay.apply_project(project)

    report.files_planned.append(str(target_dir / "PADCONF.BIN"))
    smpl_dir = target_dir / "SMPL"
    ptn_dir = target_dir / "PTN"
    pict_dir = target_dir / "PICTURE"
    import_dir = target_dir / "IMPORT"

    for pad in project.populated_pads:
        if pad.raw_pcm is not None:
            report.files_planned.append(str(smpl_dir / pad.smp_filename))
            if write_import_wav_mirror:
                report.files_planned.append(
                    str(import_dir / f"{pad.label}_{sanitize_sd_filename(pad.name or 'sample')}.wav")
                )
    for slot_idx in sorted(project.patterns):
        report.files_planned.append(str(ptn_dir / pattern_filename(slot_idx)))
        if write_midi_backups:
            report.files_planned.append(str(ptn_dir / f"PTN{slot_idx + 1:05d}.mid"))
    if raw_bmp is not None:
        report.files_planned.append(str(pict_dir / "startup_1.bmp"))

    if dry_run or not confirm:
        return report

    target_dir.mkdir(parents=True, exist_ok=True)
    smpl_dir.mkdir(parents=True, exist_ok=True)
    ptn_dir.mkdir(parents=True, exist_ok=True)

    bak = save_padconf(target_dir / "PADCONF.BIN", overlay, dry_run=False, confirm=True)
    if bak is not None:
        report.backups_created.append(str(bak))

    for pad in project.populated_pads:
        if pad.raw_pcm is None:
            continue
        smp_path = smpl_dir / pad.smp_filename
        smp_bak = create_timestamped_backup(smp_path)
        if smp_bak is not None:
            report.backups_created.append(str(smp_bak))
        container = SMPContainer(
            sample_rate=pad.sample_rate,
            channels=pad.channels,
            bit_depth=16,
            pcm_bytes=pad.raw_pcm,
            loop_start=pad.loop_frame,
            loop_end=pad.end_frame if pad.loop_enabled else 0,
            header_remnant=pad.header_remnant or (b"\x00" * 480),
        )
        smp_path.write_bytes(encode_smp(container))
        if write_import_wav_mirror:
            import_dir.mkdir(parents=True, exist_ok=True)
            wav_name = f"{pad.label}_{sanitize_sd_filename(pad.name or 'sample')}.wav"
            wav_path = import_dir / wav_name
            wav_bak = create_timestamped_backup(wav_path)
            if wav_bak is not None:
                report.backups_created.append(str(wav_bak))
            wav_path.write_bytes(
                encode_canonical_wav(
                    pad.raw_pcm,
                    channels=pad.channels,
                    sample_rate=pad.sample_rate,
                    loop_start=pad.loop_frame if pad.loop_enabled else None,
                    loop_end=pad.end_frame if pad.loop_enabled else None,
                )
            )

    for slot_idx, pattern in sorted(project.patterns.items()):
        ptn_path = ptn_dir / pattern_filename(slot_idx)
        ptn_bak = save_pattern_bin(ptn_path, pattern, dry_run=False, confirm=True)
        if ptn_bak is not None:
            report.backups_created.append(str(ptn_bak))
        if write_midi_backups:
            mid_path = ptn_dir / f"PTN{slot_idx + 1:05d}.mid"
            mid_bak = save_pattern_smf(mid_path, pattern, dry_run=False, confirm=True)
            if mid_bak is not None:
                report.backups_created.append(str(mid_bak))

    if raw_bmp is not None:
        pict_dir.mkdir(parents=True, exist_ok=True)
        bmp_path = pict_dir / "startup_1.bmp"
        bmp_bak = create_timestamped_backup(bmp_path)
        if bmp_bak is not None:
            report.backups_created.append(str(bmp_bak))
        bmp_path.write_bytes(raw_bmp)

    return report
