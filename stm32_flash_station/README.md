# STM32 Flashing Station (J-Link)

A small, threaded Python application that turns a J-Link probe into an unattended
programming station for STM32 boards (F4, L4, ... — family is set in the
config). It detects the probe over USB, waits for
a board to be present/powered, flashes it, reads its **96-bit Unique Device ID
(UID)**, and logs the result to a CSV — skipping boards it has already seen.

Built around [`pylink-square`](https://pypi.org/project/pylink-square/), so it
works with any SEGGER J-Link — including an **ST-Link converted to J-Link-OB**.

## Features

- USB detection of the J-Link probe by `VID:PID` (with a SEGGER-DLL fallback).
- Two board-readiness strategies: SWD connect probe (default) or VTref voltage.
- Reads the STM32 UID and flashes a configurable firmware image.
- Deduplicates by UID: a board already in the CSV is skipped (logged as a warning).
- Three clear outcomes per board: `successful`, `warning`, `error_happen`.
- Non-blocking, threaded design (monitor / worker / logger + queue).
- Single INI config file; no code changes needed to retarget.
- Startup preflight that explains exactly what's missing if it can't run.
- Ships as a standalone executable via PyInstaller (no Python on the target).

## Installation

```bash
pip install -r requirements.txt
```

Requires SEGGER's **J-Link Software and Documentation Pack** installed (it
provides the DLL/`.so` that `pylink` loads). On Linux, `pyusb` needs `libusb`
(`sudo apt install libusb-1.0-0`) plus udev rules for the J-Link, or run with
sufficient permissions.

## Usage

1. Edit `configuration.cfg` (at least `[jlink] device` and `[firmware] path`).
2. Connect the J-Link and run:

```bash
python main.py                 # or: python main.py --config other.cfg --verbose
```

3. Insert/power boards one at a time. Each new board is flashed and logged —
   no typing per board.

### Dry run (bench connectivity check)

```bash
python main.py --dry-run
```

Detects each board, connects over SWD, and reads its UID — then reports it
**without flashing and without writing to the CSV**. Since `swd_connect` already
confirms the debug connection, dry run goes one step further by exercising the
full memory-read path (the actual UID read) and printing the value, so you can
validate wiring and that a board "reads" before committing to flashing or
touching the production log.

### Stopping the loop

Press **Ctrl+C**. The station stops cleanly: it lets the current board finish
(a flash is never aborted mid-write), closes the J-Link session, flushes the CSV,
and joins all threads before exiting. Press **Ctrl+C again** to force an immediate
exit if needed.

## How it works (3 threads + a queue)

```
                 +--------------+  presence     +--------------+
   USB (pyusb) ->| ProbeMonitor |-------------->| FlashWorker  |
                 +--------------+   (shared)    | (sole owner  |
                                                |  of J-Link)  |
                                                +------+-------+
                                     FlashRecord       | result_queue
                                                       v
                                                +--------------+   dedup + CSV
                                                |  CsvLogger   |-> DeviceRegistry -> flash_log.csv
                                                +--------------+
```

- **ProbeMonitor** polls USB for the VID (`0x1366`) and, optionally, specific
  PIDs. It only reports whether the flasher is connected. It never touches J-Link.
- **FlashWorker** is the only thread that opens the J-Link session. It detects a
  ready board (see below), runs the pipeline, and enqueues the result. It re-arms
  once the board is removed, so it flashes each board exactly once.
- **CsvLogger** consumes the queue and persists each row, keeping disk I/O off the
  flashing hot path.

### Per-board pipeline

1. Open a fresh J-Link session and attach to the target (SWD/JTAG).
2. Read the UID. If it matches the board already on the fixture, do nothing;
   if it's new, continue.
3. If the UID is already in the CSV and `reflash_duplicates=false` -> `warning`, skip.
4. Flash the firmware; the UID is marked known immediately.
5. Reset and re-read the UID as a verification step.
6. Classify: `successful` / `warning` / `error_happen`, then **close the session**.

The session is closed after each board and reopened for the next one on purpose:
J-Link's connection state does not recover cleanly when a target is physically
removed while the session stays open (afterwards `connect` can spuriously succeed
while memory reads fail with "Unspecified error"). A fresh attach per board avoids
that failure — important for a swap-and-flash station.

## Configuration reference (`configuration.cfg`)

| Section     | Key                      | Meaning                                                        |
|-------------|--------------------------|----------------------------------------------------------------|
| `jlink`     | `device`                 | Chip name as known by J-Link (e.g. `STM32L452RE`).            |
| `jlink`     | `interface`              | `SWD` or `JTAG`.                                                |
| `jlink`     | `speed`                  | kHz or `auto`.                                                  |
| `jlink`     | `vid` / `pids`           | USB IDs of the probe. `pids` empty = any PID of that VID.       |
| `jlink`     | `use_segger_enumeration` | `true` (default): enumerate via SEGGER DLL, no libusb. Cross-platform. |
| `jlink`     | `dll_path`               | Explicit DLL/.so path; empty = autodetect system install.      |
| `firmware`  | `path` / `flash_address` | Binary to flash and its base address (for `.bin`).             |
| `uid`       | `address` / `words`      | UID location (family-specific). L4=`0x1FFF7590`, F4=`0x1FFF7A10`; 3 words. |
| `power`     | `detection`              | `swd_connect` (default) or `vtref`.                            |
| `power`     | `vtref_threshold_mv`     | Voltage threshold for `vtref` mode.                            |
| `output`    | `csv_path`               | Log file. Created if missing.                                  |
| `output`    | `reflash_duplicates`     | Re-flash known UIDs (`false` recommended).                     |
| `general`   | `poll_interval_s`        | Poll cadence in seconds.                                        |

## CSV output

`timestamp, uuid, flashed_firmware, result, details`

- `successful` — flash and verification OK.
- `warning` — duplicate skipped, or flashed with a non-fatal anomaly.
- `error_happen` — failure to connect, read the UID, or flash (details explain).

## Using an ST-Link V2 as a J-Link

- SEGGER's `STLinkReflash` tool converts **genuine on-board ST-Links**
  (Nucleo/Discovery, ST-Link/V2-1). Cheap standalone "ST-Link V2" clone dongles
  usually **cannot** be converted.
- After conversion, the probe enumerates with **SEGGER VID `0x1366`**, so USB
  detection works unchanged.
- The J-Link-OB firmware on ST-Link hardware **reports VTref poorly** (often 0).
  With separately-powered boards, use `detection = swd_connect` (the default): it
  detects the board by connecting and reading the core, independent of VTref.
- On Windows, the probe still needs SEGGER's **USB driver** for `JLinkARM.dll` to
  talk to it — shipping the DLL alone is not enough.
- Licensing: SEGGER restricts ST-Link-derived J-Links to evaluation/non-commercial
  use.
- Native alternative (no conversion): [pyOCD](https://pypi.org/project/pyocd/)
  talks to ST-Link directly and can read the UID and flash — all in Python.

## Packaging & deployment (PyInstaller)

### Does the target machine need Python?

**No.** PyInstaller embeds the Python interpreter and all pure-Python
dependencies into the executable. The target runs the binary without installing
Python. It does need two system pieces PyInstaller can't embed:

1. **The J-Link DLL** (`JLinkARM.dll` / `libjlinkarm.so`). Either install the
   SEGGER pack, or ship the DLL and set `[jlink] dll_path`.
2. **A USB backend (libusb)** — only if using pyusb detection. Set
   `use_segger_enumeration = true` to depend only on the J-Link DLL and drop the
   libusb requirement.

### Build

PyInstaller does **not** cross-compile: build on the **same OS** as the target.

```bash
./build.sh      # Linux / macOS
build.bat       # Windows
```

Output in `dist/` (a single executable plus the editable files placed next to it):

```
dist/
├── stm32flasher(.exe)      <- the whole app, one file
├── configuration.cfg        <- editable, NEXT TO the .exe
└── firmware/                <- drop your binary here
```

Distribute the whole `dist/` folder. The `.exe` is self-contained (it bundles
Python and all dependencies and self-extracts on launch); `configuration.cfg`,
`firmware/`, and `flash_log.csv` live **next to the executable** so the operator
can edit/read them. First launch is a little slower because the bundle unpacks to
a temp folder.

### Startup check (what happens if it isn't detected)

On start, the app runs a preflight and reports:

```
J-Link DLL : ...
Probe      : ...
USB backend: ...
Firmware   : ...
```

- **Missing DLL** -> hard error (exit code 2) with a remediation guide.
- **DLL OK but no probe** -> starts anyway; the probe is detected when connected.
- **pyusb without libusb** -> the monitor auto-falls back to SEGGER DLL
  enumeration (with `use_segger_enumeration = true`, the default, it's used from
  the start).
- **Firmware missing/empty** -> warning at startup (not per board), so you catch a
  bad `[firmware] path` before energizing anything. `.hex`/`.bin` are recognized;
  the flash address in the `.cfg` applies to `.bin` only (a `.hex` carries its own).

Skip the check with `--skip-preflight`.

## Windows installer (Inno Setup)

To ship a single `Setup.exe` that installs the app and, **if needed**, the J-Link
Software Pack (which brings the probe's USB driver, not just the DLL), see
`installer/installer.iss`:

```bash
build.bat                        # 1) PyInstaller -> dist\ (single .exe + cfg)
# 2) place SEGGER's installer in installer\redist\ (see the .txt there)
iscc installer\installer.iss     # 3) compile Setup.exe
```

The installer copies the app, installs to `C:\STM32FlashStation` (outside Program
Files, so the CSV is writable without admin per run), detects an existing J-Link
install (registry or DLL), and only then runs SEGGER's bundled installer. Review
SEGGER's licensing terms before redistributing their installer; leave
`installer\redist\` empty to have the installer prompt the operator instead.

## Notes

- The UID is 96 bits (3 words) but its address is family-specific: STM32L4 =
  `0x1FFF7590`, STM32F4 = `0x1FFF7A10`, F7 = `0x1FF0F420`, etc. Set it in
  `[uid] address`. The shipped config targets the NUCLEO-L452RE.
- To run multiple probes in parallel, instantiate one `FlashWorker` per serial
  number (`JLink.open(serial_no=...)`), each with its own session.

## License

MIT — see [LICENSE](LICENSE). Free to use, modify, and distribute; contributions
welcome. The runtime depends on SEGGER's J-Link software, which has its own terms;
this license covers only the code in this repository, not SEGGER's binaries.
