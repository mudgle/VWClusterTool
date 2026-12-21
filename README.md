# VW Golf MK4 / Passat B5 VDO cluster reverse engineering (VWK501/VWK503)

This workspace contains the dump collection (`1J0920/`, `3b0920/`), the supplied
`vwcluster-main/` documentation, the `Dash_Dump_Edit/` tool, and the results of a
reverse-engineering pass focused on **VDO VWK501/VWK503** 2048-byte EEPROM clusters.

## Read this first

***[`REPORT.md`](REPORT.md)*** is the full technical report with addresses, evidence, sources and limitations.

Key answers:

1. **Immobilizer LED:** the DashDumpEdit option *"Disable 'immobil activated' message"* only hides the
   message/warning beep. It sets a flag (`0x10`) in the three immobilizer-status bytes and clears the key-count
   high nibble. It **does not turn the LED off**. The LED is driven by the cluster's own key/transponder and
   adaptation state. With the ECU immo deleted, the cluster still needs a valid key. The EEPROM solution is to
   **clone the complete immobilizer data** from a matched cluster (and use the matching transponder key/pill);
   otherwise the remaining options are a firmware patch (needs ROM) or removing the LED. The `vwcluster-main`
   repo's memory-patch module can load 6502 code, so an **EEPROM LED-off patch is technically feasible**, but the
   main ROM and LED output mapping are still needed. See
   [report section 2](REPORT.md#2-immobilizer-led-why-it-stays-on-and-how-to-turn-it-off) and
   [section 2.8](REPORT.md#28-can-an-eeprom-firmware-patch-disable-the-led).
2. **Small LCDs:** the EEPROM holds brightness/illumination/layout configuration, not the segment data. The
   clock/odometer LCD brightness, Auto-bit registers, dash illumination mask, MFA/clock display type, digital-clock
   enable bit, VWK503 seat-belt coding, current-mileage-top flag, FullFIS welcome message, MFA brightness, MFA
   language, soft-coding country/units/clock and vehicle-type/car-image controls were mapped. The panel number and
   VDO software version are also stored as ASCII in the dump. Arbitrary digit/segment control needs the firmware
   ROM; the report explains how to dump it and how to use the EEPROM memory-patch module for a firmware patch.
   Display-type details and community-map caveats are in
   [report section 4.9](REPORT.md#49-cross-check-against-the-community-xxx-920-xxx-spreadsheet); the ROM route is
   in [section 5](REPORT.md#5-controlling-the-small-lcds--going-further).

## Executable

The packaged release is [`dist/VWClusterTool.exe`](dist/VWClusterTool.exe): a
single-file dark/black Editor-only GUI containing the current feature set. No
Python install is needed. It unpacks to the Windows temporary folder at startup
and requires a writable `TEMP`/`TMP`.

The console CLI source ([`tools/vwcluster_tool.py`](tools/vwcluster_tool.py) and
[`tools/vwcluster_cli.py`](tools/vwcluster_cli.py)) remains in the workspace for
testing and scripting, and the optional staged Apply-tab GUI can still be run
from the developer GUI source (`tools/vwcluster_gui.py`), but they are not
packaged in this release.

The repository contains the source, documentation, assets, build script and
`dist/VWClusterTool.exe`. It deliberately excludes the local cluster-dump
collection, test fixtures, `.build`, Ghidra projects and third-party tool
copies. Tests that require local cluster dumps need those files supplied
separately; the build script skips its smoke tests when the two test dumps are
absent.

## Releases

GitHub Actions (`.github/workflows/release.yml`) builds `VWClusterTool.exe`
from source and publishes it:

* A push to `main` refreshes the asset attached to the rolling `beta` release.
* A push of a `v*` tag creates or updates a versioned release, for example:
  `git tag v0.3` then `git push origin v0.3`.
* The workflow can also be run manually from the Actions tab with a chosen tag.

The GUI uses the same EEPROM engine as the console source and adds the direct
Editor, curve dialogs and quick-mod palette. Build and usage details are in
[`BUILD.md`](BUILD.md), and [`build_exe.ps1`](build_exe.ps1) rebuilds only
`dist/VWClusterTool.exe`.

The GUI opens on an **Editor** tab for direct editing of the working copy:
part number, VINs, SKC, odometer, immobilizer ID/key and key count, soft coding,
MFA language, display type, vehicle type and CAN source, service-interval
preset/counters/reset, warning-sound frequencies/volumes and their two enable
bits, fuel and coolant thresholds, gauge curves, and the modification/signal-input
switches. **Apply edits**
validates and applies the fields, recalculates the K-value/speedo checksum and
refreshes the displayed values; **Save copy** writes a separate output file and
never overwrites the source. Selecting a source dump with **Browse** loads it
immediately; there is no separate Load button. Press Enter in the Source dump
field or use **Reload** to re-read the current path. The **Coding / MFA** card
edits display type, vehicle type and CAN source through validated dropdowns; the
MFA-language dropdown is enabled only when the selected display supports it. The
curve buttons open a small editable plot for
the speed, RPM, fuel and coolant characteristic curves. The shared bottom Output
panel is hidden while the Editor tab is active, giving the cards more room;
Editor messages remain in the status bar and are mirrored into Text output > Output.
The same Editor tab contains a **Quick mods** card. Click a mod to choose its value
(if it takes one) and apply it immediately to the working copy; action buttons ask
for confirmation, and any pending field edits are applied first. The **Actions**
group also includes **Passat cluster in Golf**, which sets the vehicle/equipment
byte to 0x63 at 0x1E4 (VWK501) or 0x216 (VWK503); it is disabled when the byte is
already 0x63, and **Set New mode (status 4)**, which performs the destructive
status-04 reset described below after a warning confirmation.

The **Overview** tab shows the full decoded dump in one scrollable view,
including immobilizer ID/status, all eight key slots, the 18-byte service
record, VIN/SKC/odometer, dump identity, soft coding, warning sounds, fuel and
coolant curves, modification bits, K-value and gauge scales. A **Print info to txt**
button, enabled after Analyze, writes the displayed Overview data to a UTF-8 text file
beside the source dump with the dump's base name and a `.txt` extension; it asks before
overwriting an existing file. The **Text output** tab has **Available mods** and
**Output** sub-tabs: the mod catalogue fills its own scrollable pane under the buttons,
while Identify results appear in the Output sub-tab. The shared bottom Output panel is
hidden on this tab to give both sub-tabs more room. A **Hex view** button opens the raw
2048-byte image.

The **Sweep patches** group contains three family-independent actions:
**Needle sweep** (the standard speedometer/RPM sweep), **LED FullSweep** (all four
gauge needles), and **LED sweep** (the LED sweep that leaves the fuel and coolant
needles alone). Each asks the engine to select the block for the detected family
and existing patch-block ROM ID; a button is enabled only when that family/ROM has
a matching block, an existing valid factory patch and a half/full-FIS display. The
status line above the palette reports the detected family and ROM. An unsupported
ROM or an invalid factory patch leaves the affected sweep actions disabled; the tool
never substitutes another ROM's patch. In the Editor Quick mods card these sweep
actions apply immediately after confirmation. VWK503 **LED sweep** is available for ROM ID `00AE`;
the VWK503 `00B9` FullSweep entry remains FullSweep-only (the 00B9 block is the
Lingyu/VCLM09MH patch by Feche from the external editor's catalog, not a VWK503MH
00AE variant). `full_sweep_501` remains a compatibility alias for the three VWK501
MH full-sweep blocks.

Mod value prompts use dropdowns for enumerated settings (display type, CAN source, MFA language, country, vehicle
type, seat-belt style, brightness and similar options). Numeric settings use spin boxes, and the composite service
and warning-sound values use separate labelled rows. The CAN source choices are Normal (0x80), Speed via CAN
(0x81), Coolant temperature via CAN (0x82) and Speed + coolant via CAN (0x83). The last one is a single combined
byte, not two separate inputs; it is inferred from the two bit fields and is not bench-verified. Speed via CAN may
disable cruise control. Undocumented raw values for CAN source and the outside-temperature byte are rejected by
the engine; use the documented choices instead.

![CAN source mod chooser showing the four CAN modes](assets/can-source-dialog.png)

![VW Cluster Tool black GUI, Editor tab](assets/gui.png)

The **Coding / MFA** card edits display type, vehicle type and CAN source through
validated dropdowns:

![VW Cluster Tool Coding / MFA card with editable dropdowns](assets/editor-coding-fields.png)

The Editor scrolls to the service, warning-sound, fuel/coolant and gauge-curve
cards (the service reset and curve-dialog actions are in these lower cards):

![VW Cluster Tool Editor service and gauge settings](assets/editor-service.png)

The **Gauge curves** card makes **Speed scale** and **Tach scale** selectable.
The choices are the scale values observed across the dump corpus: 220, 260, 280
and 290 km/h, and 5,500, 7,000 and 7,500 rpm. Selecting one proportionally
rescales that calibration axis while leaving the stepper-position curve unchanged;
the change applies immediately to the working copy. The speed/tach steppers are the
4500-step type and the fuel/coolant steppers are the 1500-step type; scale selection
intentionally preserves the stored calibration positions rather than normalizing them
to those hardware ranges. As with the derived scales, these values are field-map
calibrations and are not bench-verified.

![Gauge curves card with selectable speed and tach scales](assets/editor-gauge-scales.png)

The Editor tab's **Quick mods** card applies a chosen mod immediately to the working
copy; ordinary value mods open their chooser, and action buttons ask for confirmation.

![VW Cluster Tool Editor with immediate Quick mods card](assets/editor-quickmods.png)

The separate Overview tab shows the complete decoded dump, including the new
warning-sound, fuel, coolant and modification cards:

![VW Cluster Tool black GUI, Overview tab](assets/overview.png)

The Text output tab uses internal Available mods and Output sub-tabs; the shared bottom
Output panel is hidden while it is active:

![VW Cluster Tool Text output tab with available mods sub-tab](assets/text-output.png)

## Community spreadsheet

The public **["xxx 920 xxx"](https://docs.google.com/spreadsheets/d/1gO_maljLsCBg20_xGRXMHmzeezDvPsONfMFRK5fLWcs/pubhtml#)**
spreadsheet (credited to FILL.SA, VampireLo, elpaso544, Hadmig and other contributors) was extracted and
cross-checked. It is community-maintained and, as the user who supplied it notes, not 100% tested. It confirms and
extends the EEPROM map, including:

* the MFA/clock display-type byte (`0x1F5`/`0x222`),
* the digital-clock enable bit (`0x1E6`/`0x218` bit `0x02`),
* the ASCII panel number/VDO version (`0x11C`/`0x127` for VWK501, `0x15A`/`0x165` for VWK503),
* brightness/MFA-brightness ranges, CAN source, MFA language, soft-coding country/units, vehicle type, calibration
  maps and screen-related ranges.

Important caveat: the sheet also shows that several DashDumpEdit labels are simplified. Most importantly, DDE's
"Disable Black ice warning (for ColorMFA)" writes `0x11` to the display-type byte, which the sheet defines as
"no board computer" — this can disable the MFA. The sheet's "Сравнительная карта" tab is broken (`#REF!`). Details
and conflicting entries are in [report section 4.9](REPORT.md#49-cross-check-against-the-community-xxx-920-xxx-spreadsheet).
Local extracts: [`analysis/vwk_920_sheet_gid0.json`](analysis/vwk_920_sheet_gid0.json),
[`analysis/vwk_920_sheet_gid0_rows.txt`](analysis/vwk_920_sheet_gid0_rows.txt),
[`analysis/vwk_920_sheet_bw.json`](analysis/vwk_920_sheet_bw.json),
[`analysis/vwk_920_sheet_bw_rows.txt`](analysis/vwk_920_sheet_bw_rows.txt).

## Sweep patches (family/ROM-selected)

The published [sweep503mh page](https://www.graeme86.com/sweep503mh/sweep503mh.html) by Bodie/Graeme86 documents a
452-byte EEPROM patch (420-byte code, 26-byte data, 6 ROM patches) that **overwrites the factory patch** and enables
the basic needle sweep on VWK503MH Midline/Highline clusters with ROM ID 00AE. It must not be used on Lowline or
other ROM IDs. The same 452-byte block is embedded in DashDumpEdit v3.1.1 as resources
STR50/STR54/STR62/STR90/STR92. It is one entry in the tool's family/ROM-selected standard sweep catalog:
`needle_sweep` selects it only when the target is VWK503 with ROM ID 00AE, a matching existing factory patch and
a half/full-FIS display. The sweep only activates after one RPZD/sleep cycle (~30 s after key-off); the
FIS welcome message appears during the sweep if the welcome field is enabled. Back up the EEPROM first. It is a
gauge needle-sweep patch, not an immobilizer-LED-off patch.

A second published variant is the
[hayperek VWK503MH Led FullSweep patch](https://hayperek.pl/pl_pl/2024/12/16/vwk503mh-led-fullsweep-patch/)
(LGPL v3; credits Bodie). It is a 380-byte block (352-byte code, 22-byte data, 5 ROM patches) that sweeps the
speedometer, RPM, fuel and coolant needles. It is byte-identical to DDE resource STR52 and the first 380 bytes of
STR57. It is one entry in the family/ROM-selected FullSweep catalog: `full_sweep` selects it only for VWK503 with
ROM ID 00AE, a matching existing factory patch and a Midline/Highline display. The Hayperek page does not state the
Graeme page's RPZD/welcome details, but the H1 always-install bit is clear. Credit hayperek and Bodie.

A third published Hayperek family is the
[VW501MH Led FullSweep patch](https://hayperek.pl/pl_pl/2024/12/07/vw501mh-led-fullsweep-patch/) (LGPL v3; credits
Bodie). It has three VW501MH variants at `0x4F4`: `92A3` (SW 00.92, 386 bytes), `00A4` (SW 01.00, 370 bytes) and
`10A4` (SW 01.10, 386 bytes), each with five ROM patches. They are the starts of DDE STR29/STR30 and, for `00A4`,
STR26; `00A4` also equals STR11 exactly. They are also entries in the generic family/ROM-selected `full_sweep`
catalog (and remain available through the VWK501 compatibility alias `full_sweep_501`). They require VWK501, a
matching factory patch and a Midline/Highline display. All three use a
five-record/`0x7F` trailer; our parser accepts a mask that covers all records and reports exactness separately.
Credit hayperek and Bodie. A Golf4.de user reports the VW501MH LED sweep stops the middle warning lamps above the
small MFA from lighting at ignition-on; this is a safety-relevant side effect, not an immobilizer-LED-off feature, so
verify before use (see report section 3.6.3).

The [hayperek VW501MH Led Sweep patch](https://hayperek.pl/en/2024/11/22/vw501-led-sweep-patch/) page publishes the
LED-sweep blocks for the same three VW501MH ROM IDs (`92A3`, `00A4`, `10A4`). Our `SWEEP_LED` catalog stores all
three (386/370/386 bytes), so both **LED sweep** and **LED FullSweep** are available for those ROM IDs; FullSweep
additionally retains `00A7`/`88A6`. The 10A4 LED-sweep page has one extra trailing `FF` after its 386-byte block; the
header declares 386 bytes and the tool writes the declared block, not the extra byte.

A VWK501 10A4 dump shows all three sweep actions available:

![VWK501 sweep actions: Needle sweep, LED FullSweep and LED sweep](assets/editor-501-sweeps.png)

The GUI's sweep buttons (Needle sweep, LED FullSweep and LED sweep) use the detected family and patch-block ROM ID
to enable only matching entries. The full ROM-ID table, including standard/LED sweep/FullSweep blocks not described
above, is in the catalog module and in [report section 3.6.4](REPORT.md#364-rom-selected-sweep-variants). The
generic `apply-patch` command applies any validated hex block after checking its H0/trailer and ROM ID. See also
[report section 3.6.1](REPORT.md#361-published-vwk503mh-00ae-needle-sweep-patch-graeme86bodie), [section
3.6.2](REPORT.md#362-hayperek-vwk503mh-led-fullsweep-patch-380-bytes-rom-id-00ae) and [section
3.6.3](REPORT.md#363-hayperek-vw501mh-led-fullsweep-patches-three-rom-ids).

## Set New mode (status 04)

The **Set New mode (status 4)** action mirrors the reference VDO IMMO3 editor's
New mode operation, with one addition requested for this tool: it also sets the
odometer to 0 km in the same operation, so the caller does **not** need to set 0 km
first. It performs a full adaptation reset:

* odometer -> 0 km;
* status bytes at `0x08D-0x08F` (VWK501) or `0x0CB-0x0CD` (VWK503) -> `04 04 04`;
* mode bytes `0x000-0x01E` -> `09 00 ... 00`;
* the 64-byte key-ID area -> `FF`, key-count copies -> `00 00 00`;
* both 17-byte VIN copies -> `XXXXXXXXXXXXXXXXX`;
* immobilizer IDs -> `VWZ7Z0` followed by eight `FF` bytes, in all three copies;
* WFS key's first seven bytes -> zero in all three copies (its eighth byte is
  preserved), and SKC copies -> `1000`.

This is a destructive action and cannot be undone from the resulting dump alone;
keep a backup. It is available in the Editor Actions group and the CLI source as
`new_mode`. It is not bench-verified on hardware.

## Tool

[`tools/vwcluster_tool.py`](tools/vwcluster_tool.py) — Python 3, standard library only.

```text
python tools/vwcluster_tool.py identify dump.bin
python tools/vwcluster_tool.py mods
python tools/vwcluster_tool.py apply in.bin out.bin --mod immo_msg_off
python tools/vwcluster_tool.py apply in.bin out.bin --mod new_mode
python tools/vwcluster_tool.py apply in.bin out.bin --mod passat_cluster_in_golf
python tools/vwcluster_tool.py apply in.bin out.bin --mod brightness_clock=5 --mod dash_illum=7
python tools/vwcluster_tool.py apply in.bin out.bin --mod display_type=full:1 --mod clock=on
python tools/vwcluster_tool.py apply in.bin out.bin --mod mfa_language=en
python tools/vwcluster_tool.py apply in.bin out.bin --mod country=usa
python tools/vwcluster_tool.py apply in.bin out.bin --mod vehicle_type=wagon
python tools/vwcluster_tool.py apply in.bin out.bin --mod glow_plug=off --mod speed_warning=off
python tools/vwcluster_tool.py apply in.bin out.bin --mod service_interval=730:15000:50000:3000
python tools/vwcluster_tool.py apply in.bin out.bin --mod warning_sounds=64:12:255:128
python tools/vwcluster_tool.py apply in.bin out.bin --mod needle_sweep
python tools/vwcluster_tool.py apply in.bin out.bin --mod full_sweep
python tools/vwcluster_tool.py apply in.bin out.bin --mod led_sweep
python tools/vwcluster_tool.py apply in.bin out.bin --mod full_sweep_501
python tools/vwcluster_tool.py apply-patch in.bin out.bin --hex analysis/sweep503mh_00AE.hex
python tools/vwcluster_tool.py apply-patch in.bin out.bin --hex analysis/fullsweep503mh_00AE.hex
python tools/vwcluster_tool.py clone original.bin replacement.bin out.bin --immo-only
python tools/vwcluster_tool.py checksum dump.bin
python tools/vwcluster_tool.py patchinfo dump.bin
python tools/vwcluster_tool.py ramdiff led_flashing_ram.bin led_off_ram.bin
python tools/vwcluster_tool.py romaddr 0x16686
python tools/vwcluster_tool.py romrefs cluster_rom.bin
```

The tool identifies VWK501 vs VWK503, decodes the immobilizer/odometer/display fields plus the ASCII panel
number/VDO software version, the field-map fields (display/clock type, vehicle type, CAN source, coding,
MFA language) and the decoded soft coding (equipment/country/service interval/speed pulses), applies the 48
verified mod cases, the field-map/standard mods (`display_type`, `clock`, `can_source`, `vehicle_type`,
`mfa_language`, `country`, marked `[map]`/`[standard]` in `mods`), the Passat-cluster-in-Golf fit fix, the
service/warning-sound/fuel/coolant and
modification-bit mods, and the family/ROM-selected `needle_sweep`, `led_sweep` and `full_sweep` patches
(`led_sweep` is the LED sweep variant and `full_sweep_501` is a VWK501 compatibility alias). It clones
immobilizer data across the two layouts, checks/fixes the K-value/speedo checksum and parses the Micronas
memory-patch block. The identify output also decodes all eight key slots, the service-interval record (days and
km since service, interval days, min/max km, warning and secondary thresholds, reset flag), dump identity
(model/software/VDO version), the K-value, primary speed/tach calibration curves and the derived gauge scales,
the fuel and coolant characteristic curves, warning-sound bytes/bits and the modification/signal-input bits. The `ramdiff` command compares two `DumpMem 0 0x2000` images, annotates the known
VWK501MH 01.10 RAM fields and lists changes in the `0x1800`–`0x1FFF` register area (the likely output-latch area).
The `romaddr` command translates the physical ROM addresses used by the patch-module data block to/from the mapped
addresses used by the `DumpMem` bank files (see [report section 5.3](REPORT.md#53-firmware-dump-plan)).
The `romrefs` command searches a concatenated `cluster_rom.bin` for the 0x2100 block/markers and 16-bit little-endian
references to the known immobilizer/cluster RAM addresses, reporting mapped/physical locations.
The generic `apply-patch` command applies any validated hex patch block after checking its H0/trailer and ROM ID.

## Samples

[`samples/`](samples/) contains demonstration dumps (message-off for both families, a VWK501→VWK503 immo clone,
a VWK503 display demo, a VWK501 display-language/country demo, four VWK503MH 00AE sweep samples and two VW501MH
full-sweep samples). See [`samples/README.md`](samples/README.md).

## Evidence and automation

* 125 of the 176 2048-byte dumps match the VWK501/VWK503 layout (96 VWK501, 29 VWK503; 122 distinct images).
* 48/48 DashDumpEdit mod cases match our implementation byte-for-byte.
* The community "xxx 920 xxx" spreadsheet was extracted and cross-checked against the dumps and DDE effects;
  confirmations, additional fields and label conflicts are in report section 4.9. Its comparison tab is broken.
* The original three community-map mods (`display_type`, `clock`, `can_source`) and the new decoders are
  implementation-tested in [`analysis/verify_community_mods.py`](analysis/verify_community_mods.py) (18/18 checks
  pass) but are not DDE/bench verified.
* The MFA-language, country and vehicle-type controls plus the soft-coding decoder are tested in
  [`analysis/verify_display_mods.py`](analysis/verify_display_mods.py) (29/29 checks pass), including the
  Passat-cluster-in-Golf fit fix on both families. The language/country values use standard VW tables (Ross-Tech /
  Graeme86) and match our 1=German/ECE and 2=English/USA test dumps; they are not bench-verified on VWK501/VWK503.
* The Overview data set (key-slot layout, both service-interval record layouts, dump identity, derived gauge
  scales, complete overview structure and identify text) is tested in
  [`analysis/verify_overview.py`](analysis/verify_overview.py) (50/50 checks pass). The gauge scales use the
  last calibration point, rounded to the nearest 10 km/h or 500 rpm, and the same script verifies every exposed
  speed/tach scale choice rescales its axis while keeping the stepper positions; they are not bench-verified on
  hardware.
* The status-04 New mode reset (odometer 0, cleared keys, VIN/immo/SKC reset and mode
  bytes) is tested on both families in [`analysis/verify_new_mode.py`](analysis/verify_new_mode.py)
  (25/25 checks pass). The reset is not bench-verified on hardware.
* The service/threshold, warning-sound, fuel/coolant curve and modification-bit decoders, all corresponding
  setters, the service reset and the setter round-trips are tested in
  [`analysis/verify_layout_fields.py`](analysis/verify_layout_fields.py) (33/33 checks pass). The current
  verification suite is **370/370 checks across 14 scripts**. A setter round-trip is byte-identical on both a
  VWK501 and a VWK503 dump.
* The non-writing apply preview, per-step byte diffs, overlapping-write detection, checksum preview, malformed
  set-byte rejection, strict CAN-source/outside-temperature validation and the mod probes used for palette
  gating are tested in [`analysis/verify_preview.py`](analysis/verify_preview.py) (22/22 checks pass).
* The family/ROM-selected sweep variants (standard, LED sweep and FullSweep) are tested in
  [`analysis/verify_sweep_variants.py`](analysis/verify_sweep_variants.py) (36/36 checks pass). The tests cover
  VWK501 10A4/92A3 and a synthetic 88A6 FIS target, VWK503 00AE, the 5703 invalid-patch/unsupported-ROM case,
  the no-FIS refusal, the LED-sweep refusal paths, the 501 LED-sweep/FullSweep coverage, the family-specific mod
  gates and the 748-byte 88A6 FullSweep range.
* The 452-byte Graeme/Bodie needle-sweep patch is validated in
  [`analysis/verify_sweep_patch.py`](analysis/verify_sweep_patch.py) (18/18 checks pass) and is byte-identical to
  DDE resources STR50/STR54/STR62/STR90/STR92. It overwrites the factory patch and is not bench-tested here.
* The 380-byte hayperek Led FullSweep patch is validated in
  [`analysis/verify_full_sweep_patch.py`](analysis/verify_full_sweep_patch.py) (19/19 checks pass) and is
  byte-identical to DDE resource STR52 and the first 380 bytes of STR57. It is LGPL v3; credit hayperek/Bodie. It
  also overwrites the factory patch and is not bench-tested here.
* The three hayperek VW501MH full-sweep variants (`92A3`/`00A4`/`10A4`) are validated in
  [`analysis/verify_full_sweep_501_patch.py`](analysis/verify_full_sweep_501_patch.py) (30/30 checks pass). They
  are the starts of DDE STR29/STR30 (and STR26 for `00A4`); `00A4` also equals STR11 exactly, and all use a
  five-record/`0x7F` trailer. The tool auto-selects them with `full_sweep_501`; they overwrite the factory patch
  and are not bench-tested here.
* The DDE patch catalog (`analysis/catalog_dde_patches.py` → `analysis/dde_patch_resources.txt` / `.json`) lists
  63 valid patch resources in 26 unique signatures; it maps the 452-byte group to Graeme/Bodie, the 380-byte group
  to hayperek VWK503MH, and the 386/370-byte groups to hayperek VW501MH `92A3`/`00A4`/`10A4`. The other 00AE and
  VW501 variants are in report sections 3.6.1–3.6.3. DashDumpEdit's remaining type-100 resources are 7-Zip helper
  PEs and a GIF; the executable contains no firmware image.
* The `vwcluster-main` repo documents the memory-patch module, the EEPROM-to-RAM map, the ROM/RAM dump commands,
  seed/key and factory-login access, and five local NeedleSweep patch blocks (ROM IDs `008F`, `00CD`, `88A3`, `00AD`,
  `00B1`). None is an immobilizer-LED patch; the main ROM image and LED output map are still missing. See
  [report section 2.8](REPORT.md#28-can-an-eeprom-firmware-patch-disable-the-led) and
  [section 5.3](REPORT.md#53-firmware-dump-plan).
* The `ramdiff` command is tested in [`analysis/verify_ramdiff.py`](analysis/verify_ramdiff.py) (13/13 checks).
  [`analysis/check_led_leads.py`](analysis/check_led_leads.py) confirms the MHH AUTO Golf 5 bytes `0x6A9`/`0x6AE`/
  `0x6BD` are `FF` in all 125 recognized dumps (including unadapted states), so that later-VDO three-byte fix cannot
  be the MK4 switch. The public ROM search found no freely downloadable VWK501/VWK503 main-ROM image; a Drive2
  VDO-firmware collection by VampireLo lists an adapted firmware for the 3B0920826 VDO V01 cluster but has removed
  its direct links and shares them for a fee. See [report section 5.3](REPORT.md#53-firmware-dump-plan).
* The `romaddr` physical/mapped ROM address mapping is tested in
  [`analysis/verify_romaddr.py`](analysis/verify_romaddr.py) (18/18 checks): physical `0x016686` -> mapped `0x2E686`,
  physical `0x01452A` -> mapped `0x2C52A`, etc. The mapping is derived from the README's DumpMem bank sequence; the
  upstream `PatchModule.md` table's last rows appear to contain typos/omissions (report section 5.3).
* The `romrefs` scanner is tested in [`analysis/verify_romrefs.py`](analysis/verify_romrefs.py) (11/11 checks) with a
  synthetic 6-bank ROM: 0x2100-block/marker reporting and 16-bit little-endian RAM-reference hits in bank 0/1/2.
  It has not been run on a real cluster ROM.
* The K-value/speedo checksum is valid on all 125 recognized dumps.
* The DDE automation, mapping and verification scripts are in [`analysis/`](analysis/); the Ghidra project for
  `DashDumpEdit_v3.1.1.exe` is in `ghidra_proj/`.

No cluster hardware was available in this session; hardware-level LED/LCD conclusions are labelled as inferred and
are supported by the dump/tool data plus the published sources cited in the report. The published sweep patches were
validated at the format/checksum/ROM-ID level and against the identical DDE resources; that covers the VWK503MH
`00AE` 452/380-byte and VW501MH `92A3`/`00A4`/`10A4` 386/370-byte patches. Their car-level behavior is the authors'
claim and was not bench-tested here. A public-source search found no VWK501/VWK503 main-ROM image, so the hardware
ROM dump is still required. An EEPROM LED-off patch is technically feasible but not yet written: the main ROM image
and the LED output mapping are still missing.
