# Open404-Live (`open404`)

Production-ready, clean-room MIT-licensed Python 3.11+ SDK, CLI, Ableton Live 11/12 Remote Script (`ableton.v3`), Max for Live device generator, and Asyncio Link/OSC/USB-CDC bridge daemon for use with the **Roland SP-404MKII** (firmware v4.04–v5.52+ and Klangfeld DOOM OS v0.7.4+) and **Ableton Live 11/12**.

> **Disclaimer:** For use with Roland SP-404MKII and Ableton Live. Not affiliated with or endorsed by Roland Corporation or Ableton AG.

---

## Install in One Step

One command installs Open404-Live with a **single `[Y/f/n]` prompt** across macOS, Linux, Windows, and any Python 3.11+ shell (terminal, `python -c`, REPL, IDLE, IPython, or Jupyter). The core install uses pure stdlib file copy — **no `pip` or `venv` required**.

### macOS / Linux

```bash
curl -fsSL https://raw.githubusercontent.com/enkayz/open404/main/install.py | python3 -
```

### Windows (PowerShell)

```powershell
irm https://raw.githubusercontent.com/enkayz/open404/main/install.py | py -
```

### Any Python Shell (REPL, IDLE, IPython, Jupyter)

```python
import urllib.request as u; exec(u.urlopen("https://raw.githubusercontent.com/enkayz/open404/main/install.py").read())
```

To pass installer flags inside an interactive Python shell, set `OPEN404_INSTALL_ARGS` before running:

```python
import os, urllib.request as u
os.environ["OPEN404_INSTALL_ARGS"] = "--full"
exec(u.urlopen("https://raw.githubusercontent.com/enkayz/open404/main/install.py").read())
```

### From a Local Clone

```bash
python3 install.py          # macOS / Linux
py install.py               # Windows
```

### What the Installer Does

- Copies `open404` into `~/.open404/lib` (or `$OPEN404_HOME/lib`) with atomic swap and rollback backups.
- Writes cross-platform launchers (`~/.open404/bin/open404` and `open404.cmd`).
- Adds `~/.open404/bin` to your shell profile (`~/.zshrc`, `~/.bashrc`, `~/.bash_profile`, `~/.profile`, fish `conf.d/open404.fish`, or Windows `HKCU\Environment\Path`).
- Writes `open404.pth` into your user site-packages so `import open404` and `python -m open404` work in every shell.
- Auto-detects Ableton Live's User Library (macOS/Windows), installs `Open404_MK2` into `Remote Scripts/`, compiles all 3 Max for Live `.amxd` devices into `Open404 Devices/`, and marks managed folders for safe uninstall.
- Optionally creates `~/.open404/venv` with live MIDI/Link/OSC/USB-CDC/NumPy extras when you choose `[f]ull` (or pass `--full`).

### Single Prompt

```text
Proceed? [Y]es / [f]ull (adds live MIDI/Link/numpy extras) / [n]o:
```

When stdin is not a TTY (for example, piped via `curl | python3 -`), the installer prints `non-interactive: proceeding with defaults` and installs the zero-dependency core automatically. Pass flags after `--` (or `-`) when piping:

```bash
curl -fsSL https://raw.githubusercontent.com/enkayz/open404/main/install.py | python3 - --full
```

### Installer Flags

| Flag | Description |
| --- | --- |
| `-y`, `--yes` | Proceed without prompting |
| `--full` | Install optional `transport` + `dsp` extras inside `~/.open404/venv` |
| `--with-transport` | Install live MIDI, USB CDC, OSC, and Ableton Link extras |
| `--with-dsp` | Install optional NumPy resampling fast path |
| `--ableton-user-library PATH` | Override or specify Ableton User Library path (useful on Linux/custom setups) |
| `--no-ableton` | Skip Remote Script and Max for Live `.amxd` installation |
| `--no-path` | Do not modify shell rc files or Windows `PATH` |
| `--no-pth` | Do not write `open404.pth` into site-packages |
| `--home PATH` | Install root (default: `~/.open404` or `$OPEN404_HOME`) |
| `--source PATH` | Install from a local repository checkout |
| `--ref REF` | Git branch, tag, or SHA when downloading from GitHub (default: `main`) |
| `--archive-url URL` | Override source tarball URL (supports `file://`) |
| `--repair` | Repair existing installation without prompting (keeps backups) |
| `--status` | Show install health via `open404 doctor` |
| `--recover-config` | Validate/recover `config.json` and exit |
| `--uninstall` | Remove installed files, PATH hooks, `.pth`, and marker-verified Ableton folders (preserves user config) |
| `--purge` | With `--uninstall`, delete the entire `OPEN404_HOME` directory |

---

## Architecture Overview

```mermaid
flowchart LR
    SP["SP-404MKII Hardware & SD Card\n(PROJECT_nn / PADCONF.BIN / .SMP / PTN*.BIN)"]
    CORE["open404.core + open404.formats\n(Zero-Dependency Python 3.11+ Stdlib)"]
    DAW["open404.daw\n(.als XML Connector & .amxd Packer)"]
    LIVE["Ableton Live 11/12\n(.als Sets + Open404_MK2 Remote Script + M4L)"]
    TR["open404.transport\n(MIDI Mode A/B, FX Bus, CDC, Link/OSC Clock)"]

    SP <--> CORE
    CORE <--> DAW
    DAW <--> LIVE
    SP <--> TR
    TR <--> LIVE
```

### Design Guardrails

- **Zero-Dependency Core**: Everything under `src/open404/core/`, `src/open404/formats/`, `src/open404/daw/`, and `src/open404/cli.py` uses strictly Python 3.11+ standard library modules (with an optional `numpy` fast path inside `dsp_resample.py`).
- **Isolated Transport Adapters**: Optional live I/O packages (`mido`, `python-rtmidi`, `pyserial`, `python-osc`, `aalink`) live strictly under `src/open404/transport/` behind `typing.Protocol` interfaces with deterministic in-memory mock transports for unit tests.
- **Byte-Preserving Binary Round-Trips**: `PADCONF.BIN` (52,000 bytes, plus legacy 31,488-byte upgrade) and `PTNnnnnn.BIN` are mutated through `OverlayBuffer`, preserving unknown firmware v3–v5.52 and DOOM OS extended flags untouched.
- **Destructive Write Guards**: All disk writers default to `dry_run=True` (and USB CDC defaults to `readonly=True`). Overwriting an existing file with `dry_run=False, confirm=True` creates a timestamped `<filename>.<YYYYMMDDTHHMMSSZ>.bak` copy first.

---

## Manual / Developer Installation

### 1. Clone & Editable Install (Core Only — Zero Dependencies)

```bash
git clone https://github.com/enkayz/open404.git
cd open404
pip install -e .
```

### 2. Optional Extras

```bash
# NumPy fast path for windowed-sinc 48 kHz resampling
pip install -e ".[dsp]"

# Live hardware MIDI, USB CDC serial, OSC, and Ableton Link I/O
pip install -e ".[transport]"

# Developer test runner (stdlib unittest works out of the box too)
pip install -e ".[dev]"

# Everything together
pip install -e ".[dsp,transport,dev]"
```

### 3. Zero-Install Stdlib Execution

If you prefer not to install the package into a virtual environment, run directly with `PYTHONPATH`:

```bash
PYTHONPATH=src python3 -m open404.cli --help
```

> **Note:** Optional compressed audio import (`.mp3`, `.flac`, `.ogg`, `.m4a`, `.aac`) in `als-to-sp` shells out to `ffmpeg` only if present on `PATH`. Native `.wav` (8/16/24/32-bit int PCM, 32/64-bit IEEE float, `WAVE_FORMAT_EXTENSIBLE`) and `.aiff`/`.aifc` require zero external binaries.

---

## SP-404MKII Hardware & SD Card Preparation

Configure these settings on the SP-404MKII (**`SHIFT` + `PAD 13` [UTILITY] -> `SYSTEM` -> `MIDI`**) before connecting via USB-MIDI or 5-pin TRS MIDI:

| Setting | Recommended Value | Notes |
| --- | --- | --- |
| **MIDI Mode** | **Mode B** (or Mode A) | Mode B maps Banks `A–J` to User Ch `1–10` (wire `0–9`), Notes `36–51` (`C1–D#2`), aligning 1:1 with Ableton Drum Racks. Mode A splits Banks `A–E` onto Ch `1` and `F–J` onto Ch `2` (`36–115`). |
| **MIDI Sync** | `USB` or `MIDI` | Prefer explicit `USB` or `MIDI` over `Auto` when slaving to the Link/OSC idle-safe clock daemon so the unit locks cleanly. |
| **PAD Note Out** | `ON` | Required for Remote Script `SESSION_CLIP_MATRIX` and `DRUM_AND_CHROMATIC` modes. |
| **USB Audio / MIDI** | Direct USB-C | Exposes MIDI ports and Roland USB CDC ACM (`VID 0x0582` / `PID 0x02E7`). |

### SD Card Export / Import Workflow (`SHIFT` + `PAD 14`)

1. Insert a FAT32 or exFAT (>32 GB SDXC) SD card into the SP-404MKII.
2. **Export**: Press **`SHIFT` + `PAD 14`** -> `EXPORT to SD-CARD` -> `PROJECT` -> choose `PROJECT_01`..`PROJECT_16`. Files land under `EXPORT/PROJECT/PROJECT_nn/` (`PADCONF.BIN`, `SMPL/SMPL0001.SMP..SMPL0160.SMP`, `PTN/PTN00001.BIN..PTN00160.BIN`, `PICTURE/`).
3. **Modify safely** with `open404` (always preview with default dry-run before adding `--confirm`).
4. **Validate**: Run `open404 validate-sd /path/to/SD_ROOT --filesystem exfat` (or `fat32`).
5. **Import**: Press **`SHIFT` + `PAD 14`** -> `IMPORT from SD-CARD` -> `PROJECT` on the SP-404MKII.

---

## Complete CLI Reference & Workflows

Every mutating subcommand runs in **dry-run mode by default**. Pass `--confirm` to write files to disk; existing targets are backed up to `<filename>.<YYYYMMDDTHHMMSSZ>.bak` before overwriting.

### 1. `open404 sp-to-als` — SP-404MKII Project -> Ableton Live Project Folder

Converts `PROJECT_nn` into `<Output_Name> Project/` containing `<Output_Name>.als`, `Samples/Imported/Bank_A..Bank_J/*.wav`, `MIDI_Clips/PTN_*.mid`, and `Ableton Project Info/Project8_1.cfg`.

```bash
# Dry-run preview
open404 sp-to-als /Volumes/SP404/EXPORT/PROJECT/PROJECT_01 ./live_out --name "LiveSet"

# Write 10-track Drum Rack project (Bank A..J, notes C1..D#2 / 36..51)
open404 sp-to-als /Volumes/SP404/EXPORT/PROJECT/PROJECT_01 ./live_out --name "LiveSet" --confirm

# Unified 128-pad Master Drum Rack (native cross-bank Choke Groups)
open404 sp-to-als /Volumes/SP404/EXPORT/PROJECT/PROJECT_01 ./live_out --single-rack --confirm

# Seed from your own Live 11/12 template Set
open404 sp-to-als /Volumes/SP404/EXPORT/PROJECT/PROJECT_01 ./live_out --template-als my_template.als --confirm
```

**What gets mapped:**
- `SMPL*.SMP` -> lossless 48 kHz 16-bit PCM RIFF/WAVE with `smpl` and `cue ` loop chunks.
- `PADCONF.BIN` trim (`start_frame`/`end_frame`), `Gate`/`Trigger`, `LoopOn`/`LoopStart`, `TransposeKey`/`TransposeFine`, ADSR envelope, Mute Groups (`1–10` -> Drum Rack `<ChokeGroup>`), and `IsWarped` (`false` by default for one-shots, `true` only when Vinyl=Off and BPM Sync=On).
- `ReceivingNote` is encoded using Ableton's inverted XML convention (`128 - midi_note`, e.g., `92` for `C1` = `36`).
- `PTNnnnnn.BIN` (480 PPQN) -> aligned Session View `<MidiClip>` scenes + backup `.mid` files.
- Motion Recording CC moves (Bus 1–4 FX select + CTRL 1–6) -> dedicated **`SP-404 FX Bus`** MIDI track targeting `Open404_Bus_Recall.amxd`.

### 2. `open404 als-to-sp` — Ableton `.als` Set -> Ready-to-Load `PROJECT_nn`

Converts Drum Racks (or Session `<AudioClip>` fallbacks if no Drum Rack is present) and Session scenes from an `.als` Set into an SP-404MKII `PROJECT_nn/` directory.

```bash
# Preview import
open404 als-to-sp "./live_out/LiveSet Project/LiveSet.als" ./sd_out --project-number 1 --auto-mono

# Write PROJECT_01 preserving unknown bytes from an existing PADCONF.BIN
open404 als-to-sp "./live_out/LiveSet Project/LiveSet.als" ./sd_out \
  --project-number 1 \
  --existing-padconf /Volumes/SP404/EXPORT/PROJECT/PROJECT_01/PADCONF.BIN \
  --auto-mono \
  --import-mirror \
  --confirm
```

**Options:**
- `--project-number 1..16` — Target `PROJECT_nn` slot.
- `--existing-padconf PATH` — Overlay mutations onto an existing `PADCONF.BIN` so firmware v5+/DOOM OS extended bytes survive intact.
- `--auto-mono` — Collapse dual-mono stereo drum hits (`L-R` RMS below `-60 dBFS`) to 1-channel 48 kHz 16-bit PCM, doubling hardware polyphony from 16 stereo to **32 mono voices**.
- `--normalize` — Peak-normalize imported samples to `-0.3 dBFS`.
- `--quantize-ticks N` — Optional tick grid quantization at `480` PPQN (e.g., `120` = 1/16th note); omit to preserve micro-timing.
- `--import-mirror` — Also write sanitized 48 kHz 16-bit `.wav` copies under `PROJECT_nn/IMPORT/`.

**Audio sanitization performed automatically:**
- Rejects/transcodes Ableton's default 32-bit IEEE float WAV exports (`wFormatTag == 3`), which the SP-404MKII refuses on SD import.
- Resamples `44.1 kHz` / `88.2 kHz` / `96 kHz` to `48,000 Hz` via Kaiser-windowed polyphase sinc interpolation with `±1 LSB` TPDF dither.
- Rescales Simpler `SampleStart`, `SampleEnd`, and `LoopStart` frame offsets to `48 kHz` (`int(round(src_frame * 48000.0 / src_sr))`).
- Auto-generates `PICTURE/startup_1.bmp` (128×64 1-bit monochrome OLED boot screen with set name, BPM, date, and populated bank badges).

### 3. `open404 padconf-inspect` & `open404 padconf-diff`

```bash
open404 padconf-inspect path/to/PROJECT_01/PADCONF.BIN
open404 padconf-diff before_PADCONF.BIN after_PADCONF.BIN
```

Reads both standard **52,000-byte (`0xCB20`)** and legacy **31,488-byte** `PADCONF.BIN` files and reports field-annotated hex diffs (e.g., `pad[A06].bpm_hundredths`, `pad[A06].flags`).

### 4. `open404 transcode-smp`

Lossless `.SMP` <-> canonical 48 kHz 16-bit PCM `.WAV` converter.

```bash
# WAV (including 32-bit float / 44.1 kHz) -> SP-404 .SMP with dual-mono collapse
open404 transcode-smp kick_float_44k.wav SMPL0001.SMP --auto-mono --confirm

# Strictly reject IEEE 32-bit float input instead of transcoding
open404 transcode-smp kick_float.wav SMPL0001.SMP --reject-float --confirm

# SP-404 .SMP -> canonical 48 kHz 16-bit RIFF/WAVE (preserves loop chunks)
open404 transcode-smp SMPL0001.SMP kick_48k.wav --confirm
```

### 5. `open404 render-boot-bmp`

Generates an exact `1,086`-byte Windows 1-bit monochrome `128×64` `.BMP` with Atkinson dithering for the SP-404MKII OLED startup screen.

```bash
open404 render-boot-bmp "LIVE SET" --bpm 124.5 --banks A,B,C,J --date 20261228 -o startup_1.bmp --confirm
```

Copy to `EXPORT/PROJECT/PROJECT_nn/PICTURE/startup_1.bmp` (and/or `startup_2.bmp`), re-import the project on the SP-404MKII, and reboot to display the custom boot screen.

### 6. `open404 validate-sd`

Checks an SD card root or single `PROJECT_nn` directory for illegal FAT32/exFAT characters, trailing dots/spaces, macOS `._*`/`.DS_Store` artifacts, FAT32 4 GiB limits, malformed `PADCONF.BIN`/`.SMP`/`PTN*.BIN` files, and IEEE 32-bit float WAVs inside `IMPORT/`.

```bash
open404 validate-sd /Volumes/SP404 --filesystem exfat
open404 validate-sd /Volumes/SP404 --filesystem fat32
```

Exits `0` when valid and `2` when errors are found.

### 7. `open404 build-m4l`

Exports the 3 `.maxpat` source JSON patches and packs them into ready-to-drop binary `.amxd` containers (`ampf` + `meta` + `ptch`).

```bash
# Preview outputs
open404 build-m4l --output-dir ./max_for_live --dry-run

# Compile .maxpat and .amxd files onto disk
open404 build-m4l --output-dir ./max_for_live --confirm
```

### 8. `open404 cdc-inspect`

Read-only auto-discovery of Roland USB CDC ACM devices (`VID 0x0582` / `PID 0x02E7`) via `pyserial` (if installed) or Linux `/sys/class/tty` inspection.

```bash
open404 cdc-inspect
```

### 9. `open404 daemon`

Starts the drift-compensated monotonic 24 PPQN **Idle-Safe MIDI Clock** engine (`0xF8` continues streaming even while stopped so the SP-404MKII does not fall back to internal tempo) plus the `asyncio` UDP OSC 1.0 server. Defaults are read from `config.json`.

```bash
open404 daemon --bpm 124.0 --osc-host 127.0.0.1 --osc-port 9000 --midi-mode mode_b --duration 30
```

Add `--no-idle-safe` if you want `0xF8` ticks emitted only while transport is playing.

### 10. `open404 config` & `open404 doctor`

```bash
open404 config show
open404 config path
open404 config set midi_mode mode_a
open404 config set sd_root /Volumes/SP404
open404 config backups
open404 config recover
open404 config recover --from ~/.open404/backups/config/config-<ts>.json
open404 config reset
open404 doctor
open404 doctor --fix
```

---

## Configuration & Recovery

- **Config file**: `~/.open404/config.json` (override root with `OPEN404_HOME`).
- **Backups**: `~/.open404/backups/config/` (keeps the newest 20 valid backups and 10 quarantined corrupt files).
- **Automatic recovery**: Whenever `config.json` is unreadable or invalid JSON, Open404 moves it to `config.corrupt-<timestamp>.json`, restores the newest valid backup (or defaults), prints a notice to `stderr`, and atomically rewrites a clean `config.json`. Individual invalid fields are reset to defaults while preserving all other settings and unknown forward-compatible keys.
- **Standalone recovery**: Run `python3 ~/.open404/install.py --recover-config` or `open404 doctor --fix`.

| Key | Default | Used By |
| --- | --- | --- |
| `midi_mode` | `"mode_b"` | `daemon` (`mode_a` or `mode_b`) |
| `osc_host` | `"127.0.0.1"` | `daemon` |
| `osc_port` | `9000` | `daemon` (`0..65535`) |
| `daemon_bpm` | `120.0` | `daemon` (`40.0..200.0`) |
| `idle_safe_clock` | `true` | `daemon` |
| `auto_mono` | `true` | Default preference |
| `sd_root` | `""` | `validate-sd` default root when omitted |
| `ableton_user_library` | `""` | Reused by `install.py --repair` |

---

## Repair & Uninstall

```bash
# Check installation health and config
python3 ~/.open404/install.py --status
open404 doctor

# Repair broken launcher, library, Ableton assets, or config
python3 ~/.open404/install.py --repair

# Or re-run directly from GitHub
curl -fsSL https://raw.githubusercontent.com/enkayz/open404/main/install.py | python3 - --repair

# Uninstall (preserves config.json and config backups)
python3 ~/.open404/install.py --uninstall

# Uninstall and remove everything under OPEN404_HOME
python3 ~/.open404/install.py --uninstall --purge
```

---

## Ableton Live 11/12 Remote Script (`Open404_MK2`)

### Installation

Copy the `ableton_remote_script/Open404_MK2` folder into your Ableton User Library Remote Scripts directory:

```bash
# macOS
cp -r ableton_remote_script/Open404_MK2 "$HOME/Music/Ableton/User Library/Remote Scripts/Open404_MK2"

# Windows (PowerShell)
Copy-Item -Recurse .\ableton_remote_script\Open404_MK2 "$HOME\Documents\Ableton\User Library\Remote Scripts\Open404_MK2"
```

Restart Ableton Live, then open **Settings / Preferences -> Link, Tempo & MIDI**:
- **Control Surface**: `Open404_MK2`
- **Input / Output**: Select your SP-404MKII MIDI ports
- Enable **Track** and **Remote** on Input (and **Sync** on Output if clocking from Live).

### Mode Switching (`SUB PAD` = `CC 116` + Pads `1–4`)

| Combination | Active Mode | Behavior |
| --- | --- | --- |
| `SUB PAD + Pad 1` | **`SESSION_CLIP_MATRIX`** | 4×4 red Session Ring box mapped to physical pads `1–16` with LED velocity feedback and status-bar readouts. |
| `SUB PAD + Pad 2` | **`DRUM_AND_CHROMATIC`** | Direct passthrough (`set_feedback_channels`, forwarding enabled) for armed Drum Rack / Simpler tracks with zero double-triggering. |
| `SUB PAD + Pad 3` | **`DEVICE_AND_MIXER`** | Binds `CTRL 1–3` (`CC 16–18`) dynamically to Selected Device Parameters `1–3` (or Track Vol / Pan / Send A while `SUB PAD` is held). |
| `SUB PAD + Pad 4` | **`DJ_AND_LOOPER_TRANSPORT`** | Maps DJ/Looper CCs directly to Live Crossfader, Tempo Nudge/BPM, Record, Session Overdub, and Undo/Redo. |

### Mode 1 (`SESSION_CLIP_MATRIX`) Shift Layer

| Control | Action |
| --- | --- |
| Pads `1–16` (unshifted) | Launch Clips inside active 4-Track × 4-Scene ring |
| `SUB PAD + Pads 5–8` | Stop Clips on Ring Tracks `1–4` |
| `SUB PAD + Pads 9–12` | Launch Scenes `1–4` inside ring |
| `SUB PAD + Pad 13 / 14` | Shift Session Ring **Left / Right** |
| `SUB PAD + Pad 15 / 16` | Shift Session Ring **Up / Down** |

### Automatic Hardware FX Guard (Mode 3)

Whenever `Open404_Bus_Recall.amxd` is the selected device on the active track, `Open404_MK2` automatically engages the **Hardware FX Guard** and releases Live-side hijacking of wire channels `0–4` (User Ch `1–5`) `CC 16–18` so turning knobs modulates the SP-404MKII's internal DSP with no feedback loop.

---

## Max for Live Suite (`max_for_live/`)

Run `open404 build-m4l --output-dir ./max_for_live --confirm` to compile the three `.maxpat` source patches into binary `.amxd` containers, then drag them onto tracks inside Ableton Live:

1. **`Open404_Bus_Recall.amxd`** (`mmmm` MIDI Effect):
   - Place on the **`SP-404 FX Bus`** MIDI track (routed to the SP-404MKII MIDI Out).
   - Provides 5 bus tabs (`BUS 1`, `BUS 2`, `BUS 3`, `BUS 4`, `INPUT FX`), named menus for all **37 MFX** and **17 Input FX** (`CC 83`), 6 macro dials (`CTRL 1–3` = `CC 16–18`, `CTRL 4–6` = `CC 80–82`), and an **EFX Grab** toggle (`CC 19`).
2. **`Open404_Pattern_Launcher.amxd`** (`mmmm` MIDI Effect):
   - Place on a MIDI track routed to the SP-404MKII.
   - Select Bank `A–J` and Pattern `1–16` and automate dummy clips to trigger SP-404 patterns via **Program Change** or **Note Trigger**.
3. **`Open404_Audio_Insert.amxd`** (`aaaa` Audio Effect):
   - Place on an audio track or return track feeding the SP-404MKII audio insert loop.
   - Adds ms-to-samples **Latency Compensation** (`delay~` + `mstosamps~`), Return Gain (`live.gain~`), Dry/Wet mix, and Bypass toggle.

---

## OSC 1.0 & Hardware MIDI Reference

### OSC UDP Routes (Default `127.0.0.1:9000`)

| OSC Address | Args | Action |
| --- | --- | --- |
| `/sp404/bus/<1..5>/fx` | `<effect_id: int>` | Select MFX (`0–37`) or Input FX (`0–17`) via `CC 83` |
| `/sp404/bus/<1..5>/ctrl/<1..6>` | `<value: int 0..127>` | Set `CTRL 1–6` (`CC 16–18`, `CC 80–82`) |
| `/sp404/bus/<1..5>/grab` | `<0 or 1: int>` | Engage (`1`) or release & restore (`0`) EFX Grab cache (`CC 19`) |
| `/sp404/pad/<0..9>/<0..15>` | `<velocity: int 1..127>` | Trigger pad using active MIDI Mode A/B addressing |
| `/sp404/tempo` | `<bpm: float>` | Update simulated Link session tempo |
| `/sp404/transport` | `<0 or 1: int>` | Start (`1`, quantized `0xFA`) or stop (`0`, `0xFC`) transport |

### 5-Channel FX Bus, DJ & Looper CC Matrix

| Scope | Channel (User / Wire) | CC | Parameter |
| --- | --- | --- | --- |
| FX Buses | Ch `1–5` / Wire `0–4` | `16, 17, 18` | `CTRL 1`, `CTRL 2`, `CTRL 3` (`0–127`) |
| FX Buses | Ch `1–5` / Wire `0–4` | `80, 81, 82` | `CTRL 4`, `CTRL 5`, `CTRL 6` (`0–127`) |
| FX Buses | Ch `1–5` / Wire `0–4` | `83` | Effect Select (`0` = Bypass, `1–37` MFX, `1–17` Input FX) |
| FX Buses | Ch `1–5` / Wire `0–4` | `19` | EFX Grab (`127` On / `0` Release & Restore) |
| DJ Mode | Ch `1` / `2` | `7` | Deck 1 / Deck 2 Volume |
| DJ Mode | Ch `1` / Wire `0` | `8` | Crossfader |
| DJ Mode | Ch `1` / Wire `0` | `24 / 25`, `26 / 27` | `BEND +/-`, `BPM +/-` |
| Looper | Ch `1` / Wire `0` | `86 / 87 / 88 / 89` | Reset Tempo / Delete / Record / Overdub (`127`) |
| Looper | Ch `1` / Wire `0` | `90`, `91` | Play Rate (`0–127`), Undo (`127`) / Redo (`0`) |

---

## Python SDK Quick Example

```python
from pathlib import Path
from open404.formats.padconf import PadConfOverlay, save_padconf
from open404.transport.midi_driver import InMemoryMidiTransport, SP404MidiEngine

# Byte-preserving PADCONF.BIN patch
overlay = PadConfOverlay.from_file(Path("PROJECT_01/PADCONF.BIN"))
pad = overlay.read_pad(0)
pad.bpm = 128.0
pad.mute_group = 1
overlay.patch_pad(pad)
print(PadConfOverlay(overlay._original).format_diff(overlay))
save_padconf(Path("PROJECT_01/PADCONF.BIN"), overlay, dry_run=False, confirm=True)

# EFX Grab snapshot & restore using in-memory transport
tx = InMemoryMidiTransport()
engine = SP404MidiEngine(tx)
engine.set_bus_effect(0, 14)       # Bus 1 -> Slicer
engine.engage_efx_grab(0, grab_effect_id=31, ctrl_overrides={1: 120})
engine.release_efx_grab(0)         # Restores Slicer & prior CTRL values
```

---

## Repository Layout

```text
open404/
├── LICENSE
├── README.md
├── install.py
├── pyproject.toml
├── src/open404/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── config.py
│   ├── doctor.py
│   ├── core/        # constants.py, models.py, dsp_resample.py
│   ├── formats/     # padconf.py, smp.py, pattern.py, pict_bmp.py, sdcard.py
│   ├── daw/         # als_schema.py, sp_to_als.py, als_to_sp.py, m4l_builder.py
│   └── transport/   # midi_driver.py, serial_cdc.py, link_osc_daemon.py
├── ableton_remote_script/Open404_MK2/
│   ├── __init__.py, elements.py, skin.py
│   └── session_ring.py, device_bus_mode.py, sysex_handshake.py
├── max_for_live/
│   ├── Open404_Bus_Recall.maxpat
│   ├── Open404_Pattern_Launcher.maxpat
│   └── Open404_Audio_Insert.maxpat
└── tests/
    ├── test_padconf_roundtrip.py
    ├── test_smp_wav_transcode.py
    ├── test_midi_bus_and_modes.py
    ├── test_als_bidirectional.py
    ├── test_clock_drift_and_osc.py
    ├── test_config_recovery.py
    └── test_installer.py
```

---

## Running Tests & Troubleshooting

```bash
# Stdlib unittest (zero dependencies)
PYTHONPATH=src:ableton_remote_script python3 -m unittest discover -s tests -v

# Or with pytest (when installed via .[dev])
pytest -v
```

### Common Troubleshooting

- **SP-404MKII ignores imported WAV files**: Ableton exports 32-bit IEEE float WAVs by default (`wFormatTag == 3`). Pass your `.als` or WAVs through `open404 als-to-sp` or `open404 transcode-smp` to produce canonical 48 kHz 16-bit integer PCM.
- **Double-triggered drum pads in Live**: Switch `Open404_MK2` to Mode 2 (`SUB PAD + Pad 2` / `DRUM_AND_CHROMATIC`) when finger-drumming on armed Drum Racks.
- **Turning knobs hijacks hardware FX instead of SP-404 DSP**: Select `Open404_Bus_Recall.amxd` on the track so the automatic Hardware FX Guard passes Ch `1–5` `CC 16–18` directly to the SP-404MKII.
- **Missing live I/O module error**: Install optional extras via `pip install -e ".[transport]"` for `mido`, `python-rtmidi`, `pyserial`, `python-osc`, and `aalink`.

---

## License

MIT License — see [LICENSE](LICENSE) for full text.

> For use with Roland SP-404MKII and Ableton Live. Not affiliated with or endorsed by Roland Corporation or Ableton AG.
