# VW Cluster Tool executable

The release build is in [`dist/`](dist/):

| File | What it is |
|---|---|
| [`dist/VWClusterTool.exe`](dist/VWClusterTool.exe) | Single-file dark/black GUI; **Editor-only** release. The Editor **Quick mods** card applies mods immediately to the working copy. No Python install needed. Extracts to the Windows temp folder at startup; requires a writable `TEMP`/`TMP`. |

The GUI uses the same EEPROM engine as the console tool and includes the direct
Editor, curve dialogs, Overview, patch/checksum/ROM helpers and the Quick mods
palette. The CLI source and the optional staged Apply-tab GUI remain in `tools\`
for development and testing, but they are not packaged in this release.

If the single-file **VWClusterTool.exe** reports **"Could not create a
temporary directory"**, point `TEMP`/`TMP` at a writable folder before launching
it. The exe does not use a portable-folder fallback:

```powershell
$env:TEMP = 'C:\Temp\vwcluster'
$env:TMP  = 'C:\Temp\vwcluster'
.\dist\VWClusterTool.exe
```

![VW Cluster Tool black GUI, Editor tab](assets/gui.png)

## Using the GUI

Double-click **VWClusterTool.exe**. The window is black with a cyan accent, a
dark title bar and a custom VW icon. File dialogs and message boxes use the
normal Windows theme. The window title includes `(Editor-only)`; there is no
separate Apply mods tab.

Tabs:

* **Editor** (default) — browse to a dump to load it immediately (there is no
  separate Load button; Enter in the Source dump field and *Reload* also load the
  current path), edit fields directly, use *Apply edits* to validate/apply the
  scalar changes and recalculate the checksum, then *Save copy* to a separate
  output. The curve buttons open editable speed, RPM, fuel
  and coolant plots. *Service reset* clears the service counters without
  changing the interval. The **Coding / MFA** card edits display type, vehicle
  type and CAN source with validated dropdowns; MFA language is enabled only on
  a display that supports it. The **Gauge curves** card offers **Speed scale**
  (220, 260, 280, 290 km/h) and **Tach scale** (5500, 7000, 7500 rpm) dropdowns;
  choosing one proportionally rescales that axis immediately while keeping the
  stepper geometry unchanged. The Editor also contains a **Quick mods** card:
  choosing a mod applies it immediately to the working copy (value mods use their
  chooser; action mods and sweep patches ask for confirmation). Pending field
  edits are applied first. The Actions row includes **Passat cluster in Golf**
  (sets 0x1E4/VWK501 or 0x216/VWK503 to 0x63; disabled when already 0x63) and
  **Set New mode (status 4)** (destructive adaptation reset; it also sets the
  odometer to 0 km and warns first).
* **Overview** — the full decoded dump in a scrollable view, including warning
  sounds, fuel/coolant curves and modification bits. The **Print info to txt**
  button (enabled after Analyze) writes the same decoded data to a UTF-8 `.txt`
  file beside the source dump, using the dump's base name; it asks before
  overwriting.
* **Text output** — identify the dump; the tab has inner **Available mods** and
  **Output** sub-tabs. *Show available mods* fills the inner catalogue pane, and
  Identify results go to the inner Output pane. The shared bottom Output panel
  is hidden on this tab for more room.
* **Patch** — show the Micronas patch block, or apply a validated patch-hex
  file (with an optional ROM ID).
* **Clone** — clone immobilizer/identity data from a donor EEPROM; the target
  must use the donor's matching key/pill for the LED result.
* **Checksum** — check or save a checksum-fixed copy.
* **RAM diff** — compare two 8 KB RAM/register images.
* **ROM tools** — translate physical/mapped CDC16xxF-E addresses and scan a
  concatenated main ROM for RAM references.

The output panel is copyable and saveable, and is hidden on the Editor, Overview
and Text output tabs. Long actions run in the background; the status bar shows
progress.

## Using the CLI source

The console interface is kept in `tools\` for testing and scripting; it is not
packaged as an exe in this release.

```text
python tools\vwcluster_cli.py identify dump.bin
python tools\vwcluster_cli.py mods
python tools\vwcluster_cli.py apply in.bin out.bin --mod mfa_language=en --mod country=usa
python tools\vwcluster_cli.py apply in.bin out.bin --mod vehicle_type=wagon
python tools\vwcluster_cli.py patchinfo dump.bin
python tools\vwcluster_cli.py checksum dump.bin
python tools\vwcluster_cli.py ramdiff led_on_ram.bin led_off_ram.bin
python tools\vwcluster_cli.py romaddr 0x16686
python tools\vwcluster_cli.py romrefs cluster_rom.bin
```

All commands and caveats are documented in [`README.md`](README.md) and
[`REPORT.md`](REPORT.md). The main ROM is still required for the firmware-level
immobilizer-LED patch and arbitrary LCD control.

## Building from source

Requirements: Python 3.10+ (tested on 3.12) and PyInstaller. If PyInstaller is
missing, the build script installs it for the current user.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_exe.ps1
```

The script builds only the single-file Editor-only GUI, smoke-tests it against
`analysis\test501.bin` and `analysis\test503_golf.bin` when those local fixtures
are present, and writes `.build\build_gui.log`. It also trims older
multi-variant artifacts from `dist\`. The build sets its temporary directory to
`.build\temp` so the single-file smoke tests work in restricted sessions. The
cluster-dump collection and test fixtures are not part of the repository, so a
fresh checkout without them skips the smoke tests.

* GUI source: [`tools/vwcluster_gui.py`](tools/vwcluster_gui.py)
* Editor-only release launcher: [`tools/vwcluster_gui_editor_only.py`](tools/vwcluster_gui_editor_only.py)
* CLI source entry point: [`tools/vwcluster_cli.py`](tools/vwcluster_cli.py), core [`tools/vwcluster_tool.py`](tools/vwcluster_tool.py)
* Sweep-patch variant catalog: [`tools/vwcluster_sweeps.py`](tools/vwcluster_sweeps.py)
* Icon generator (optional, needs Pillow): [`tools/make_icon.py`](tools/make_icon.py)
* Icon: [`assets/vwcluster.ico`](assets/vwcluster.ico)

The executable is not code-signed, so Windows SmartScreen may show a warning on
first launch.

## Automatic releases

[`.github/workflows/release.yml`](.github/workflows/release.yml) runs on GitHub
Actions. It builds `VWClusterTool.exe` from source and then:

* refreshes the `beta` release asset on a push to `main`;
* creates or updates a versioned release when a `v*` tag is pushed
  (`git tag v0.3` then `git push origin v0.3`);
* accepts a tag name through the manual `workflow_dispatch` input.

The workflow needs repository `contents: write` permission, which is declared
in the workflow file. It still skips the local-dump smoke tests because the
cluster fixtures are not committed.

The single-file build extracts to the system temp directory at startup and
requires a writable `TEMP`/`TMP`.

The GUI's window title bar, accent colour and icon follow the black/cyan theme;
the native Windows file dialogs and message boxes keep the OS theme.
