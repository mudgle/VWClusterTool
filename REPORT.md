# VW Golf MK4 / Passat B5 VDO instrument-cluster reverse engineering

**Scope:** VDO clusters using **VWK501** and **VWK503** software (Immo3, 2048-byte 93C86 EEPROM), including the
DashDumpEdit v3.1.1 EEPROM tool and the supplied dump collection.

**Main results**

1. **The immobilizer warning LED cannot be turned off by the "Disable immobil activated message" mod.**
   That mod only sets a "hide message / warning beep" flag in the immobilizer-status bytes. I verified its
   complete byte-level effect.
2. **The LED is driven by the cluster's own immobilizer logic** (key/transponder read, stored key data,
   immobilizer key, adaptation status and the cluster/ECU immobilizer relationship). It is not a single EEPROM
   bit. On a car whose ECU immobilizer is deleted, the cluster still needs to recognize a valid key and matching
   adaptation data. The working EEPROM solution is to **clone the complete immobilizer data** from the car's
   original working cluster (and have the matching transponder key / pill), or adapt keys normally. Otherwise
   the practical options are a firmware patch (needs the cluster ROM) or removing/taping the LED. The
   `vwcluster-main` repo confirms that the EEPROM memory-patch module can load 6502 code and patch ROM; an
   LED-off EEPROM patch is technically feasible, but the ROM and LED routine/port are still missing (section 2.8).
   See [section 2](#2-immobilizer-led-why-it-stays-on-and-how-to-turn-it-off).
3. A standalone tool was built: **[`tools/vwcluster_tool.py`](tools/vwcluster_tool.py)**. It identifies dumps,
   decodes the known fields, applies the mapped mods (48 forward/reverse cases verified byte-for-byte against
   DashDumpEdit v3.1.1 plus community/standard display mods), clones immobilizer data across VWK501/VWK503 with
   address translation, checks the K-value/speedo checksum and parses the Micronas EEPROM patch module.
4. The public **"xxx 920 xxx" community spreadsheet** was extracted and cross-checked. It matches and extends
   the mapping: it confirms the core layout, the brightness ranges and the MFA brightness fields, and adds the
   **MFA/clock display-type byte** (`0x1F5`/`0x222`), the **clock-enable bit**, and the EEPROM
   **panel-number / software-version** strings. It also documents additional functions inside bytes where
   DashDumpEdit exposes only a whole-byte toggle — most importantly, DDE's *"Disable Black ice warning
   (for ColorMFA)"* writes `0x11` to the display-type byte, which the sheet defines as **"no board computer"**.
   See [section 4.9](#49-cross-check-against-the-community-xxx-920-xxx-spreadsheet).
5. The display/lighting controls that *do* live in EEPROM were mapped: clock/odometer LCD brightness and its
   Auto-bit registers, gauge-scale brightness, needle-LED brightness, the dash-illumination mask
   (displays/gauges/needles), the MFA/clock display type, the clock-enable bit, VWK503 seat-belt coding,
   the "current mileage at the top of the odometer" flag, the FullFIS welcome message, MFA brightness, the MFA
   language, the soft-coding country (units/clock/consumption/default language), the vehicle type/car image and the
   other display-related feature flags.
6. **True control of the small LCDs (arbitrary digits/segments) is not possible from the supplied EEPROM dumps.**
   Those dumps hold configuration, not the segment font/display RAM. The main MCU is a Micronas CDC16xxF-E with
   an on-chip LCD driver; its firmware (not supplied) creates the segment data. A ROM dump is required for the
   next step. The EEPROM memory-patch module (6502 code + ROM byte patches, already active in many factory dumps)
   is the practical place to hook the firmware once the ROM is available. A working example is the published
   VWK503MH 00AE needle-sweep patch: it writes a 452-byte firmware patch block at `0x4F6`–`0x6B9` and is
   byte-identical to a DashDumpEdit resource (section 3.6.1). A second published variant by hayperek writes a
   380-byte Led FullSweep block and sweeps all four gauge needles (section 3.6.2); the VW501MH full-sweep
   counterparts for ROM IDs `92A3`/`00A4`/`10A4` are in section 3.6.3. These demonstrate the EEPROM-patch route,
   but they are not LED-off patches. See [section 5](#5-controlling-the-small-lcds--going-further).

**Validation limits:** no cluster hardware was available in this session. Byte-level field/tool effects are
verified against the dumps and DashDumpEdit; car-level LED behavior and the LCD driver architecture are
supported by the dump contents, the tool behavior and published community/datasheet evidence, not by a bench
test here. The community spreadsheet is community-maintained and explicitly not 100% tested; its entries were
used as untested hints and cross-checked against the dumps where possible (section 4.9). The published Graeme/Bodie
needle-sweep, hayperek VWK503MH Led FullSweep and hayperek VW501MH full-sweep patches (ROM IDs `92A3`/`00A4`/`10A4`)
were validated at the patch-format, checksum and ROM-ID level against their published hex and the identical DDE
resources; their car-level behavior is the authors' claim and was not bench-tested here.

---

## 1. Scope, data set and method

### 1.1 Data set

The workspace contains 228 `.bin` files in `1J0920/` and `3b0920/`:

| Size | Count | What it is |
|---:|---:|---|
| 2048 | 176 | Full VDO 93C86 EEPROM images (target format) and some other 2 K families |
| 368 | 20 | Bosch/Motometer "BOO" EEPROM images (different family) |
| 1024 / 1280 / 1290 | 8 / 6 / 2 | Other clusters or images with tool headers |
| 2058 / 2068 / 2078 | 5 / 3 / 3 | 2048-byte images with 10/20/30-byte tool headers |
| 256 / 512 | 3 / 2 | Other EEPROM sizes |

I scanned the 176 2048-byte images with the layout detector (not by filename):

* **125 files (122 distinct images) match the VWK501/VWK503 layout**: **96 VWK501 files** and **29 VWK503 files**.
  Three files are exact duplicates of others.
* **38 VDO-named 2048-byte images are a different layout** (Audi/Immo2-era `A4-KOMBIINSTR ... VDO` dumps; they do
  not have the VWZ immobilizer ID at 0x0A2 or 0x0E0).
* The remaining 13 2048-byte files have no "VDO" in the name (mostly Bosch RB4/RB8 and similar families).

The 125-file set includes 22 files with an X-erased VIN (new/clone templates). They are included because they
have the correct VWK501/VWK503 layout and are useful for understanding new/unadapted states.

Immo-status distribution of the **122 unique images**:

| Family | Images | status 6 (adapted) | status 4 (new/unmatched) | status 5 (service locked) | status 1 (new/auto-match) |
|---|---:|---:|---:|---:|---:|
| VWK501 | 94 | 76 | 15 | 2 | 1 |
| VWK503 | 28 | 24 | 3 | 0 | 1 |

Our "immo data looks complete/adapted" heuristic passes 75/94 VWK501 and 24/28 VWK503 unique images. The
failures are the status 1/4/5/new-template images plus one VWK501 real-VIN dump whose immobilizer-key area is
blank (section 2.6).

**Checksum:** the K-value/speedo checksum is valid on all 125 recognized files (details in section 3.4).

**Memory patch blocks:** 65 VWK501 files and 27 VWK503 files contain a valid patch block; the rest have no
valid block at the documented address. Valid VWK501 ROM IDs found: `10A4` (54 files), `92A3` (9), `88A6` (2).
Valid VWK503 ROM IDs: `00AE` (22), `00B1` (5). (File counts; a few duplicates are included in these totals.)

### 1.2 Method and evidence levels

* **Dump analysis:** byte-differential analysis across the collection, family/layout detection, immo/key
  success/failure heuristics, checksum and patch-header validation, odometer decoding.
* **DashDumpEdit reverse engineering:** static analysis of the 32-bit native Delphi/VCL `DashDumpEdit_v3.1.1.exe`
  (Ghidra 12.2 and the binary's embedded resources), plus **empirical UI automation**. The tool's options are
  Win32 controls; I drove them with window messages, generated reference output files and diffed them against the
  input. The mods listed throughout this report were derived from those diffs and then independently implemented
  in our tool.
* **Published community/datasheet evidence** for behavior that cannot be seen in an EEPROM image (immo LED,
  cluster hardware, ROM dumping).
* **Community 920 map:** the public **"xxx 920 xxx"** Google Sheet (credited on the sheet to FILL.SA, VampireLo,
  elpaso544, Hadmig and other contributors) was extracted through the browser and cross-checked. The sheet is
  explicitly community-maintained and not 100% tested; its entries are treated as untested hints, and the
  entries we independently confirmed are marked as such in section 4.9. The **"Сравнительная карта"** tab is
  currently broken in the published sheet (`#REF!`/empty); the usable tabs are **"Описание цветное"** and
  **"Описание Ч\Б"** (the latter focuses only on 2001–2003 VWK501 and 2004+ VWK503). Local copies:
  [`analysis/vwk_920_sheet_gid0.json`](analysis/vwk_920_sheet_gid0.json) (color),
  [`analysis/vwk_920_sheet_gid0_rows.txt`](analysis/vwk_920_sheet_gid0_rows.txt),
  [`analysis/vwk_920_sheet_bw.json`](analysis/vwk_920_sheet_bw.json) (B/W) and
  [`analysis/vwk_920_sheet_bw_rows.txt`](analysis/vwk_920_sheet_bw_rows.txt).
* **Standard VW display tables:** the Ross-Tech adaptation-channel-4 language values and Graeme86's country-code
  table were cross-checked against the dumps. The 1/2 language and 1/2 country values match (`test501` =
  German/ECE, `test503_golf` = English/USA, stock Passat = English/ECE); see section 4.9.
* **Published sweep patches:** the Graeme86/Bodie **"sweep503mh"** page, the hayperek **"VWK503MH Led FullSweep"**
  page and the hayperek **"VW501MH Led FullSweep"** page (three ROM-ID variants) were fetched through the browser;
  their 452-byte, 380-byte and 386/370/386-byte patches were extracted. All were compared byte-for-byte with the
  matching DashDumpEdit type-100 resource blocks (some VW501 blocks are prefixes of longer DDE resources) and
  validated with our patch parser; none was executed on hardware. See sections 3.6.1, 3.6.2 and 3.6.3.
* **Forum / cross-generation search:** MHH AUTO (Golf 5 VDO 24C16 and Golf 5 MED9.5.10 threads; indexed snippets),
  Golf4.de, CarMasters (Passat B5 VDO V08), VWvortex and Ross-Tech threads were checked for an EEPROM-level
  immobilizer-LED fix. The MHH three-byte fix is already `FF` in all 125 MK4 dumps; the Golf 5 "status 0/1" claim is
  a different cluster. See section 2.3.1.
* **`vwcluster-main` review:** the repo's `PatchModule.md`, `EEPROM.md`, `README.md`, `RomVersion.md`, `SeedKey.md`,
  `Logins.md` and `NeedleSweep` patch files were reviewed for the EEPROM-patch, ROM/RAM-dump and LED-patch route. The
  five local NeedleSweep patch blocks were parsed and validated; they target other ROM IDs and are gauge needle/LED
  sweeps, not the immobilizer LED. The repo has no main CPU ROM or LED output/port map.

Evidence labels used below:

* **Observed** — seen directly in the dumps or in the output of DashDumpEdit in this session.
* **Inferred** — the best explanation of observed data plus published behavior; not bench-verified here.
* **Unknown** — requires hardware or ROM/firmware dumps.

### 1.3 DashDumpEdit notes

`DashDumpEdit_v3.1.1.exe` is a 32-bit native Delphi/VCL program by Black-Light. Its `.rsrc` contains:

* Type-100 resources `STR1`…`STR97`: hex-encoded patch blocks used for the needle-sweep / gauge-LED mods, and
  two embedded language files (the English one is the supplied
  [`English_examle.lng`](Dash_Dump_Edit/lng/English_examle.lng)).
* `STREAM0` and `STREAM1`: byte-identical 287,744-byte .NET executables (an embedded updater/archive extractor);
  `STREAM2` is a GIF ("ads" image). These are not cluster logic.

The tool applies a mod to a copy of the source dump named `!New_<source-name>` in the source folder; the original
file is not changed. The user interface has no cluster immobilizer-LED option. The option labelled
**"Immo Off (eeprom me7.5)"** is for a Bosch ME7.5 **engine ECU** EEPROM, not for the cluster. The only
immobilizer-related cluster option is **"Disable 'immobil activated' message (vdo immo2/3)"**.

The tool supports the ROM IDs its strings list: `VWK501MH ROM ID-10A4/92A3/00A4`,
`VWK501LL ROM ID-00A7/88A6`, `VWK503MH ROM ID-00AE/00AB`. Some supplied dumps have other patch headers (e.g.
`00B1`), and some mods are silently skipped on unsupported dump patterns (observed for MFA brightness and the
welcome message). Our tool raises a clear error for those cases instead.

---

## 2. Immobilizer LED: why it stays on and how to turn it off

### 2.1 How the VDO Immo3 cluster decides

On Immo3 VW/Audi clusters the **instrument cluster is the immobilizer master**. It stores the transponder key
IDs, the immobilizer key, key count, immobilizer status, immobilizer ID, SKC and VINs. It reads the key
transponder through the ignition-coil antenna and communicates the immobilizer challenge to the engine ECU.
The warning lamp and the FIS message are separate firmware outputs.

Relevant measuring-block semantics (Ross-Tech Immo3 table):

| Status | Meaning |
|---:|---|
| 4 | New or replacement cluster, not matched / adapted |
| 5 | Customer-service locked; adaptation data programmed |
| 6 | Immobilizer adapted, **normal operating condition** |
| 7 | Key adaptation in progress via scan tool |

A new/unadapted cluster, a missing/invalid key, a missing immobilizer key or a cluster whose key data does not
match the key in the ignition will leave the LED flashing even when the ECU's own immobilizer has been deleted.

The cluster performs its own key/transponder check and also exchanges immobilizer data with the ECU. Published
reports show that both the key data and the cluster's adaptation/immo-ID data matter: a replacement cluster with
the wrong data can flash the LED even when a key is present, and a car with no ECU immobilizer still needs a
valid key/pill to satisfy the cluster. This is why "ECU immo off" does not by itself extinguish the cluster LED.
The safest EEPROM fix is therefore to reproduce the complete immobilizer dataset of the car's original (working)
cluster.

For the central FIS message, a user report on a 2002 Golf says a flashing icon means the cluster/ECU still have
an immobilizer mismatch; fully disabling the ECU immo does not clear the cluster's key requirement. Another
report (a 99.5 Golf with no immobilizer in the ECU) needed an immobilizer coil with a glass ID48 pill under the
dash to make the cluster accept a key. These are consistent with the LED being key/adaptation-driven.

### 2.2 What the DashDumpEdit "disable message" mod actually changes

Observed by comparing `analysis/test501.bin` (VWK501) with the tool's output:

| Family | Key-count bytes | Immo-status bytes |
|---|---|---|
| VWK501 | `0x08A`–`0x08C` | `0x08D`–`0x08F` |
| VWK503 | `0x0C8`–`0x0CA` | `0x0CB`–`0x0CD` |

The mod performs, on all three copies:

* key count byte `& 0x0F` (e.g. `0x33` → `0x03`; high nibble cleared);
* immo status byte `| 0x10` (e.g. `0x06` → `0x16`; bit 4 set).

That is the **entire** EEPROM change: six bytes. No key-ID, immobilizer-key, SKC, VIN or other field is touched.
The language file describes it as *"Disable 'immobil activated' message and warning beep"*. The message/beep
flag is bit 4 (`0x10`) of the immo-status bytes. The LED output is driven by the cluster's key/adaptation logic and
is unaffected.

Some supplied dumps already have that flag:

* VWK501 `3B0920845AX ... VDO V13 ...` — immo status `11 11 11`, key count `03 03 03`, **no key IDs**.
* VWK503 `3B0920849B ... VDO V05 ...` — immo status `16 16 16`, key count `04 04 04`, two key entries.

The first is not an "LED off" image; it is a new/unadapted state with the message flag set. The second is a
normal adapted cluster with the message hidden.

### 2.3 Evidence that the LED is not a simple EEPROM flag

* DashDumpEdit's full option list and its resource strings contain no LED-off feature. Its only cluster
  immo-related option is the message/beep mod above. A string search of the executable for `LED` finds only the
  gauge **needle-sweep/LED-lamp** options (`Needles sweep LED`, `ALL Needles sweep and LED`, etc.), not an
  immobilizer-LED option.
* A community thread on a 2002 Golf with the ECU immo deleted reports exactly the same DDE limitation:
  *"It can disable the msg, but led needs desoldering. Will keep flashing."*
* MHH AUTO/Golf forum reports for the same class of clusters likewise say the message can be removed, but the
  LED keeps flashing unless a key is learned / the cluster is matched.
* The dump collection's unusual immo states are consistent with status semantics, not with a hidden LED-off flag:
  status 4/5/1 images have missing or unmatched key data; the status 6 images with keys are the normal ones.
* The `3B0920847E V08` dump in `3b0920/`
  (`3B0920847E__KOMBI_WEGFAHRSP_VDO_V08_WVWZZZ3BZ3E324183_____VWZ7Z0C6818785.bin`, from a Passat with an ECU immo
  delete and a broken key transponder signal) has status `04` (new/unmatched), two key entries and a message flag
  of 0; this matches the reported flashing-LED behavior. The owner in that thread was told to repair the key/coil
  or use the message-off mod; the LED was not fixed by the message edit.
* In the immo-data copy thread, downloading the key IDs, immobilizer key, key count, immobilizer status,
  immobilizer ID, SKC and VIN from the original cluster made the flashing LED stop. That is the behavior expected
  if the LED tracks key adaptation, not a cosmetic flag.

#### 2.3.1 Cross-generation leads checked

Later-Golf forum reports look relevant but do not transfer directly to the MK4/VWK dumps:

* **MHH AUTO, Golf 5 2004 VDO 24C16:** the indexed thread text says three EEPROM bytes, `0x6A9`, `0x6AE` and
  `0x6BD`, switch off an immobilizer warning when set to `FF`. The live thread was Cloudflare-blocked to our
  fetcher. In **all 125 recognized MK4 dumps** those same offsets are already `FF` (see
  [`analysis/check_led_leads.py`](analysis/check_led_leads.py) and
  [`analysis/check_led_leads.txt`](analysis/check_led_leads.txt)), including the unadapted status-1/4/5 images, so
  the same three-byte switch cannot be what the Golf 5 thread describes for the MK4 LED. The Golf 5 VDO 24C16
  cluster is also a different EEPROM/cluster generation.
* **MHH AUTO, Golf 5 MED9.5.10:** a reply says "In the speedometer set the status to 0 or 1, then lamp is made.
  Or learn a key to the speedometer." (The MHH archive page was also Cloudflare-blocked; this quote is from the
  indexed page text.) That "status" is not identified with the VWK501/VWK503 immo-status bytes; the Golf 5 cluster
  is a different family. Our dumps use immo-status low nibbles `1`/`4`/`5`/`6`; status 1 is the
  unadapted/new state (one VWK503 dump has `01 01 01`, one VWK501 has `11 11 11` with the message bit), not a
  documented lamp-off state. There is no MK4 status-0 example and no MK4 bench evidence that setting 0/1 turns the
  LED off.
* **Passat B5 VDO V08 / 3B0 920 847 E:** the CarMasters thread describes an EDC15 immo-off car with a broken key
  signal (fault 01176). Replies confirm that DashDumpEdit removes the message/beep but not the LED and suggest
  taping/removing the LED or repairing the key/coil. A VWvortex swap thread likewise lists only: pair everything,
  tape/remove the LED, or match all data in the EEPROM.
* **Golf4.de "IMMO3 VDO EEPROM Editor":** a user reports that after applying the VW501MH LED sweep patch the
  **middle warning lamps above the small MFA no longer light with ignition on**. That is a safety-relevant side
  effect of the sweep patch, not a targeted immobilizer-LED-off feature; the thread does not say which lamps are
  affected or whether the immobilizer LED is among them. See section 3.6.3.

The VWvortex/MHH MK4 threads still point to key adaptation/cloning or LED removal as the working routes. A search
of the `vwcluster`/`kw1281test` repository trees, the available `vwcluster` forks, the indexed GitHub issues and the
indexed forums found no public main-ROM image for VWK501/VWK503; GitHub repository search returned no VWK503MH or
VWK501MH repository, and GitHub code search required sign-in and was not used. DashDumpEdit itself also contains no
firmware image: its 100 type-100 resources are 63 patch-hex blocks plus text/metadata, two 287,744-byte x64 PE
helpers with 7-Zip extraction strings (`STREAM0`/`STREAM1`) and a GIF (`STREAM2`); the only RCDATA is `PACKAGEINFO`.
The resource inventory is reproducible with [`analysis/pe_resources.py`](analysis/pe_resources.py). The
firmware-patch route still needs a hardware ROM dump.

### 2.4 Turning the LED off

There is no known EEPROM byte that simply forces the LED off for an arbitrary cluster. The practical choices:

**A. Recommended EEPROM-level solution: clone the immobilizer dataset from a matched cluster.**

Use the original cluster from the car, or a donor cluster whose matching transponder key (or immobilizer pill) is
available. Copy the following fields with address translation:

| Field | VWK501 | VWK503 | Length |
|---|---|---:|---:|
| Key IDs | `0x020` | `0x070` | 64 |
| Immo key | `0x072` | `0x0B0` | 24 |
| Key count | `0x08A` | `0x0C8` | 3 |
| Immo status | `0x08D` | `0x0CB` | 3 |
| Immo ID | `0x0A2` | `0x0E0` | 42 |
| SKC | `0x0CC` | `0x10A` | 6 |
| VIN 1 | `0x0D2` | `0x110` | 17 |
| VIN 2 | `0x0E4` | `0x122` | 17 |
| Odometer | `0x0F5` | `0x133` | 23 |
| Cluster ID (radio) | `0x398` | `0x3CC` | 2 |

The first eight rows are the immobilizer-relevant set; the odometer and cluster ID are for a full clone. The
tool implements the mapping both ways:

```text
python tools/vwcluster_tool.py clone ORIGINAL_CLUSTER.bin REPLACEMENT_CLUSTER.bin OUT.bin --immo-only
python tools/vwcluster_tool.py clone ORIGINAL_CLUSTER.bin REPLACEMENT_CLUSTER.bin OUT.bin
```

`--immo-only` leaves the target's odometer and radio cluster ID alone. The full form also copies those.
The donor's key data is now in the target. **The car must then present a transponder key (or a working pill) that
matches the donor's key IDs and immobilizer key.** If the donor is the car's original cluster, the existing keys
match. If it is a different donor, keep its key/pill with the cluster.

The clone includes the immobilizer ID as well as the key data. If the car's original cluster (with its LED
working correctly) is the donor, the replacement now has the same immobilizer/adaptation data the car originally
had; this is the best software-only way to reproduce the original LED behavior. If the original cluster's LED was
already flashing, cloning it will reproduce that state too; fix the key/ECU/key-read problem first. A donor
cluster that is not the original may still have a different immobilizer-ID relationship with the car's ECU, even
with the ECU immo disabled, so the original-cluster donor is strongly preferred.

This is the method with direct community confirmation: copying keys + immo key + key count + immo status + immo
ID + SKC + VIN is reported to stop the flashing LED. It is also what the `vwcluster` author describes for
cloning clusters (the 10 areas above).

**B. Adapt keys properly** (VCDS/kw1281test adaptation, SKC login). This needs a working transponder read path
(key, ignition coil, wiring). If the key-signal fault is the cause, fix that first or use an ID48 pill. The
cluster must see a valid key.

**C. Firmware patch to force the lamp off** — no EEPROM flag for this was found. This needs the cluster's ROM
image and identification of the LED/immobilizer output logic. The EEPROM memory-patch module can then carry a
small 6502 patch block (section 3.6 / 5.4). We could not do this without ROM dumps.

**D. Physical LED removal / tape** — works, but loses the warning function for real immobilizer faults and is
not a software solution.

Caveats:

* ECU immo-off only bypasses the engine ECU's engine-start check; the cluster's own key, adaptation and
  immobilizer-ID checks still run. The clone should reproduce the original cluster's behavior; it is not a magic
  bypass of the cluster's immobilizer logic.
* Cloning data without the matching key/pill will **not** extinguish the LED.
* A broken transponder/coil (e.g. the `3B0920847E` case) cannot be fixed by any EEPROM edit; the cluster never
  sees a key.
* The message-off mod destroys the key-count high nibble (DDE does this as part of its transformation). Keep a
  backup if you may want to restore it; our tool's `immo_msg_off` is also not reversible from the modified dump
  alone. The message flag itself can be restored with raw byte edits, but the key-count high nibble cannot.

### 2.5 Cloning with the tool

`samples/1J0920927A_from_1J0920846C_immo_clone.bin` is a worked example: a VWK501 donor's immobilizer data was
translated into a VWK503 target (the same bytes are also in `analysis/clone_immo_501_to_503.bin`). The tool prints:

```text
Cloning VWK501 -> VWK503: keys, immo_key, keycount, immo_status, immo_id, skc, vin1, vin2
  keys         donor 0x020 -> target 0x070 (64 bytes)
  immo_key     donor 0x072 -> target 0x0B0 (24 bytes)
  keycount     donor 0x08A -> target 0x0C8 (3 bytes)
  immo_status  donor 0x08D -> target 0x0CB (3 bytes)
  immo_id      donor 0x0A2 -> target 0x0E0 (42 bytes)
  skc          donor 0x0CC -> target 0x10A (6 bytes)
  vin1         donor 0x0D2 -> target 0x110 (17 bytes)
  vin2         donor 0x0E4 -> target 0x122 (17 bytes)
```

After the clone, the target's immo diagnosis is:

```text
status raw 06 06 06 (status 6: immobilizer adapted, normal operating condition);
keys bank1/bank2 3/3; immo key present
```

Remember: this only gives the cluster a matched dataset. The matching key/pill is still required.

### 2.6 Dumps that illustrate the states

| File (folder) | Family | Immo status | Key data | Reading |
|---|---|---:|---|---|
| `3B0920806AX_..._VDO_V01_...` | VWK501 | `05` | 0 keys | New/service-locked; LED would flash |
| `3B0920845AX_..._VDO_V13_...` (WVWZZZ3BZ1E262017) | VWK501 | `11` | 0 keys | New/auto-match state + message flag `0x10`; **not** an LED-off dump |
| `3B0920847E_..._VDO_V08_...` (WVWZZZ3BZ3E324183) | VWK501 | `04` | 2 keys | New/replacement cluster not matched; matches the flashing-LED report |
| `3B0920847__..._VDO_X21_...` (WVWZZZ3BZ2E147263) | VWK501 | `06` | 3 keys, **immo key all FF** | Status says adapted but immobilizer key is missing; incomplete |
| `3B0920849B_..._VDO_V05_...` (WVWZZZ3BZ5E052675) | VWK503 | `16` | 2 keys | Normal adapted cluster with message/beep hidden |
| `1J0920846F_..._VDO_V16_...` | VWK501 | `06` | 2 keys + one stray key-area word | Adapted; the tool shows a non-blocking key-count warning |

The 3B0920847E case is the most instructive: the owner's ECU immo was already deleted, the key transponder signal
was too low, and the cluster was a replacement (status 4). The message could be hidden, but the LED stayed
flashing. That is exactly the situation the user's question describes.

### 2.7 What does not work

* Updating only the message flag (`0x10`): hides the FIS message and (per the DDE description) the warning beep;
  **does not turn off the LED**.
* Setting a "new" status (4/5/1) or clearing keys: makes the cluster less adapted, not more.
* Editing VIN/immo ID/SKC alone: the cluster needs the key IDs and the immobilizer key, and a key that matches
  them.
* Changing the ECU to immo-off without providing the cluster a key: the cluster still checks its own key.

### 2.8 Can an EEPROM firmware patch disable the LED?

**In principle yes, but it is not ready.** The `vwcluster-main` repository provides the mechanism and the tools, but
not the target firmware or the LED output mapping:

* [`PatchModule.md`](vwcluster-main/vwcluster-main/PatchModule.md) documents the EEPROM memory-patch module: a
  6-byte header, a 6502 code block loaded into RAM, and up to roughly 6–10 ROM byte patches. The 00AE needle-sweep
  patches in sections 3.6.1/3.6.2 are working examples of this mechanism.
* [`README.md`](vwcluster-main/vwcluster-main/README.md) gives the `kw1281test` commands to dump the RAM/register
  space and the 6 ROM banks. [`RomVersion.md`](vwcluster-main/vwcluster-main/RomVersion.md) explains the ROM
  version/ROM ID block.
* [`EEPROM.md`](vwcluster-main/vwcluster-main/EEPROM.md) maps the immo data into RAM (for VWK501MH 01.10: keys at
  `0x0100`, immo key at `0x0140`, key count/status at `0x15A6`–`0x15AB`, immo ID at `0x15BE`; patch code at
  `0x0E7C`). These are the starting points for finding the immo logic in the ROM; confirm the VWK503 map.
* [`SeedKey.md`](vwcluster-main/vwcluster-main/SeedKey.md) lists **VWK503MH-09.00** (part `1J0920927`) with seed table
  `$01/$00` and "Always Allowed"; [`Logins.md`](vwcluster-main/vwcluster-main/Logins.md) says the factory login
  **50315** allows RAM reads/writes and EEPROM writes outside protected regions. That gives us a direct RAM-test path
  once a suspected LED port is identified.
* The repo has five local NeedleSweep patch files for other ROM IDs (`008F`, `00CD`, `88A3`, `00AD`, `00B1`); its
  [`NeedleSweep/ReadMe.md`](vwcluster-main/vwcluster-main/NeedleSweep/ReadMe.md) also links the Graeme 00AE patch.
  **None of these is an immobilizer-LED-off patch**; they are gauge needle/LED sweeps. The repo contains **no main
  CPU ROM image and no LED output/port map**.

The plan for an LED-off patch is therefore:

1. Dump the main ROM, the RAM/register space and the EEPROM with the repo's `kw1281test` commands (section 5.3).
2. Use the RAM map above to find the code that reads the immo data and drives the immobilizer lamp. A RAM/register
   dump with the LED flashing vs off, or the cluster's lamp test, can identify the output port. The `ramdiff`
   command (section 6.1) compares two full `DumpMem 0 0x2000` images, annotates the known VWK501MH 01.10 RAM fields
   and highlights changes in the 0x1800–0x1FFF register area.
3. Patch either the instruction that turns the LED on or redirect the LED routine to a small 6502 stub in the
   memory-patch module that forces the lamp off. The NeedleSweep patch blocks are the template for the header,
   code/data layout, trailer and boot hook. A one-byte branch patch may be enough if the logic is simple.
4. Install with `LoadEeprom`/Reset or build the EEPROM image with our tool, and validate on hardware against a full
   EEPROM backup.

The repo's NeedleSweep ReadMe warns that a wrong patch can fail to boot the cluster and require an EEPROM programmer
to recover. Do not experiment on a daily cluster without a backup. No LED-off patch is included here because the ROM
and the LED control location are still missing.

---

## 3. EEPROM layout and decoding

### 3.1 Address map

| Field | VWK501 | VWK503 | Length | Notes |
|---|---|---:|---:|---|
| Key IDs | `0x020` | `0x070` | 64 | Two 32-byte banks of 4-byte key halves |
| Immo key | `0x072` | `0x0B0` | 24 | Three 8-byte copies |
| Key count | `0x08A` | `0x0C8` | 3 | Three copies; low nibble is the count; high nibble is cleared by DDE message mod |
| Immo status | `0x08D` | `0x0CB` | 3 | Three copies; low nibble = MB23 status; bit `0x10` = message/beep hidden |
| Immo ID | `0x0A2` | `0x0E0` | 42 | Three 14-character copies, e.g. `VWZ7Z0...` |
| SKC | `0x0CC` | `0x10A` | 6 | Three little-endian 16-bit copies; display as 5 decimal digits |
| VIN 1 | `0x0D2` | `0x110` | 17 | ASCII |
| VIN 2 | `0x0E4` | `0x122` | 17 | Second copy (can be X-erased) |
| Odometer | `0x0F5` | `0x133` | 23 | 7-byte checksum + 8 little-endian 16-bit counters |
| Cluster ID (radio) | `0x398` | `0x3CC` | 2 | Used for radio challenge/response |
| Access level | `0x436` | `0x056` | 2 / 6 | Obfuscated; VWK503 has three 2-byte copies |
| CAN source | `0x065` | `0x065` | 1 | `0x80` normal, `0x81` speed via CAN, `0x82` coolant temp via CAN, `0x83` speed + coolant via CAN (community map; bit field) |
| Panel number | `0x11C` | `0x15A` | 11 | ASCII, e.g. `1J0920846C`; VWK503 offset found by scanning the dumps |
| Platform / VDO version | `0x127` | `0x165` | 6 | ASCII, e.g. ` A4V08`, ` B5V03`; strip spaces |
| Soft-coding last digit | `0x140` | `0x182` | 1 | repeated last coding digit |
| Soft coding | `0x141`–`0x144` | `0x183`–`0x186` | 4 | stored reversed; see section 4.9 |
| MFA language | `0x147` | `0x189` | 1 | adaptation channel 4; standard VW values 1=German..8=Czech; test dumps use 1/2 |
| Display/clock type | `0x1F5` | `0x222` | 1 | high nibble MFA/FIS type, low nibble clock type (section 4.9) |
| Vehicle type | `0x1F7` | `0x223` | 1 | family (`00` Golf, `01` Passat, ...); also affects K-value family |
| Patch header | `0x4F4` | `0x4F6` | 6 | Memory-patch module header |
| K-value/speedo checksum | `0x14E` | `0x190` | 1 | See 3.4 |
| K-value | `0x150` | `0x192` | 2 | Little-endian; inside the checksum region; see 3.4 |
| Service interval record | `0x15E` | `0x1A0` | 18 | Days/km since service, interval days, min/max km; see 3.7 |
| Speed calibration map | `0x220` | `0x258` | 16 | Eight little-endian 16-bit values; primary speed map |
| Tachometer maps | `0x240` | `0x278` | 16 | Two four-value little-endian 16-bit maps |

The family is identified by the immobilizer-ID position: a `VWZ...` string at `0x0A2` means VWK501; at `0x0E0`
means VWK503. The VIN positions and the layout of the other fields follow. The tool uses this rather than the
filename.

The **panel number** and **platform/VDO software version** are stored as ASCII in the dump. The community sheet
lists `0x11C`–`0x126` for the VWK501 panel number and `0x127`–`0x12C` for the type/version; scanning the
collection found the equivalent VWK503 fields at `0x15A`–`0x164` and `0x165`–`0x16A` (the sheet's VWK503 column
is blank for those rows). Examples: test501 → `1J0920846C` / `A4V08`; test503_golf → `1J0920927A` / `A4V03`;
test503_passat → `3B0920809C` / `B5V03`; 3B0920849C → `3B0920849C` / `B5V04`. The tool's `identify` output
displays both, which gives a filename-independent identity check.

### 3.2 Keys, immo key, SKC, immo status

* **Key IDs:** the 64-byte area is two 32-byte banks. Each bank holds up to eight 4-byte key halves; a key uses
  one half in each bank at the same index. The key-count low nibble is the number of keys. Example from a normal
  three-key dump (`analysis/test501.bin`):
  * bank 1: `5879356C 589400D8 587973E7 FF...`
  * bank 2: `A786CA93 A76BFF27 A7868C18 FF...`
  The tool counts non-erased halves in both banks and reports disagreements as warnings. A key half can contain an
  `FF` byte, so the count is only a heuristic; it is not a cryptographic parse.
* **Immo key:** three 8-byte copies (`430EDDDF3A0F29FF` repeated in the example). If all copies are `FF`, the key
  data alone cannot authenticate a key.
* **SKC:** three copies of a 16-bit little-endian value. Example: `0x1D8D` = 7565 → SKC 07565.
* **Immo status:** low nibble 6 = adapted, 4 = new/unmatched, 5 = service locked, 7 = key adaptation in progress.
  Low nibble 1 is reported by the community as a new-cluster automatic-key-matching state; a VWK503 new template
  in this collection has status 1 and no keys. Bit `0x10` is the DDE message/beep flag.
* **Access level:** the obfuscated byte pair is `(0xE2 - level*0x0F)` / `(0xC0 - level*0x0F)`. Most dumps decode
  to level 4; one VWK501 dump decodes to level 7. Access level does not affect the LED.
* **New mode reset:** the reference VDO IMMO3 EEPROM editor exposes "Set cluster to status 4 'New mode'":
  set status 04, clear the stored adaptation data and require 0 km. Our `new_mode` action implements that reset
  and additionally sets the odometer to 0 km itself. It sets `0x000-0x01E` to `09 00 ... 00`, the three status
  bytes to `04`, the key-ID area to `FF`, key-count copies to `00`, both VIN copies to `X`, immobilizer IDs to
  `VWZ7Z0` + eight `FF`, the WFS key's first seven bytes to zero (the eighth byte is preserved), SKC to `1000`,
  and the odometer to 0 km. This is a destructive action; keep a backup. It is not bench-verified on hardware.

### 3.3 Odometer

The 23-byte block is a 7-byte checksum followed by eight little-endian 16-bit counters. The counters rotate: each
2 km decrements the next counter; after eight decrements the cycle repeats. The odometer in 2 km units is:

```text
units_2km = sum(0xFFFF - word_i)   for i = 0..7
km        = 2 * units_2km
```

Example: `analysis/test501.bin` → 141,288 km; `analysis/test503_golf.bin` → 9,144 km;
`analysis/test503_passat.bin` → 405,016 km. The displayed odometer can show 1 km resolution from RAM, but the
EEPROM value is even. The 7-byte odometer checksum was not reverse engineered here; clone implementations should
copy the whole 23-byte block to keep it intact.

### 3.4 K-value / speedo checksum

From `vwcluster/Distance Impulse Number.md` and `Checksums.md`, and confirmed on all 125 recognized dumps:

* VWK501: checksum byte at `0x14E`; protected region 1 is `0x14F`–`0x156` (8 bytes), region 2 is
  `0x220`–`0x23F` (32 bytes).
* VWK503: checksum byte at `0x190`; region 1 is `0x191`–`0x198`, region 2 is `0x258`–`0x277`.
* The stored checksum is `0xFF - (sum of all protected bytes)` modulo 256. Equivalently, checksum + all protected
  bytes = 0xFF.

The K-value is inside region 1 (`0x150` VWK501 / `0x192` VWK503); the speedometer X/Y axes are in region 2.
If you edit those, recalculate the checksum or the cluster displays `dEF`. Our tool's `checksum` and
`apply --fix-checksum` handle this.

### 3.5 Access level

VWK501 stores the obfuscated 2-byte access level at `0x436`; VWK503 stores three copies at `0x056`–`0x05B`.
The tool decodes it. The normal default is 4; this is separate from the `0x10` message flag in the immo-status
bytes.

### 3.6 Memory-patch module

Many dumps contain a valid patch block. The format (from `vwcluster/PatchModule.md`) is:

* header 6 bytes at `0x4F4` (VWK501) or `0x4F6` (VWK503):
  * H0 = checksum (sum of H1 low 7 bits + H2..H5 + code + data, modulo 256; the documented complement case is
    handled);
  * H1 low 7 bits = data length, high bit = "always install";
  * H2/H3 = code length (little-endian);
  * H4/H5 = ROM-version match bytes (the "ROM ID"), located at `0x4F8`–`0x4F9` for VWK501 and
    `0x4FA`–`0x4FB` for VWK503 (the community sheet lists the same two addresses as "ROM ID панель");
* code block: 6502 instructions, loaded to RAM (`0x0E7C` for VWK501MH 01.10);
* data block: 4-byte records `A2 A1 A0 D0` (24-bit physical ROM address + replacement byte), followed by a
  2-byte trailer encoding the number of patches.

Example (VWK503, dump `3B0920849C ... VDO V04 ...`):

```text
patch offset 0x4F6, header 5A 9A 34 00 00 AE
valid: yes, ROM ID 00AE, code 52 bytes, data 26 bytes, always-install=True
trailer 00 7F (decoded 127); mask covers patch count: True (exact: True)
ROM byte patches:
  0x016685 <- 0x83
  0x016686 <- 0x0E
  0x01064A <- 0x4C
  0x01064B <- 0xA7
  0x01064C <- 0x0E
  0x0136E9 <- 0x0F
```

Other valid ROM IDs in the collection: VWK501 `10A4`, `92A3`, `88A6`; VWK503 `00AE`, `00B1`. The DDE-supplied
needle-sweep patches target the DDE-supported ROM IDs (`10A4`, `92A3`, `00A4`, `00A7`, `88A6`, `00AE`, `00AB`). The patch
blocks in the EEPROM are what the community calls the "memory patch module": a small boot-time 6502 program that
replaces a few ROM bytes. This is the available hook for firmware changes without desoldering the ROM, but you
need to know which ROM bytes to patch.

#### 3.6.1 Published VWK503MH 00AE needle-sweep patch (Graeme86/Bodie)

A concrete, published example of an EEPROM-only firmware patch is the **VWK503MH ROM ID 00AE needle-sweep
patch** by "Bodie", hosted by Graeme at <https://www.graeme86.com/sweep503mh/sweep503mh.html> (page last updated
3 June 2018; the page calls it "sweep503mh"). We extracted the published hex block and validated it with the same
checks used by our tool. It is a **452-byte block at `0x4F6`–`0x6B9`**:

| Property | Value |
|---|---|
| Header | `56 1A A4 01 00 AE` |
| ROM ID | `00AE` |
| Code / data / total | 420 / 26 / 452 bytes |
| Always-install (H1 bit 0x80) | false (`H1 = 0x1A`) |
| Data-block trailer | `00 7F` (127 = 2^(6+1)-1), matches 6 records |
| ROM patches | `0x0055F9 <- 0x4C`, `0x0055FA <- 0x83`, `0x0055FB <- 0x0E`, `0x016686 <- 0x0F`, `0x010653 <- 0x0F`, `0x0136E9 <- 0x0F` |
| H0 checksum | valid |

The first three ROM patches at `0x0055F9`–`0x0055FB` form `4C 83 0E` (JMP `0x0E83`). The vwcluster note gives
`0x0E7C` as the code-block RAM load address for VWK501MH 01.10; the VWK503 load address/entry should be confirmed
before treating `0x0E83` as an entry point for disassembly.

The data-block addresses in these patch sections are **physical ROM addresses**, while the `DumpMem` images are
**mapped addresses**. Use the mapping and `romaddr` helper in section 5.3 when comparing them. For this patch,
physical `0x016686` maps to `0x2E686`, `0x010653` to `0x28653` and `0x0136E9` to `0x2B6E9`; the first three at
`0x0055F9`–`0x0055FB` map to themselves. The same distinction applies to the 3.6.2/3.6.3 tables.

The patch **overwrites the existing factory patch block**. In our `3B0920849C` Highline dump the factory patch is
only 84 bytes (header `5A 9A 34 00 00 AE`, code 52, data 26, 6 patches, always-install true). The published patch
replaces it with the 452-byte block above and extends to `0x6B9`. The source page states that the new patch
"includes all the existing known factory updates"; in our comparison, the new code block contains the complete
36-byte factory-patch routine that is the whole factory patch in our Midline `test503_golf` dump (and the first 36
bytes of the 52-byte Highline factory patch). It is not a byte-for-byte superset of every larger factory-patch
variant, and its ROM-patch record set differs from the factory record set. We did not verify the "all known factory
updates" claim on hardware.

The H1 always-install bit is **clear**, unlike the factory patch's set bit. The page says the sweep only activates
after the cluster has performed an RPZD once, roughly 30 s after everything is switched off (the needles twitch
backwards just before sleep). That is consistent with the vwcluster description of the always-install bit: with the
bit clear the patch is installed after a cluster reset but not in some other situations.

The same 452-byte block appears byte-for-byte in DashDumpEdit v3.1.1 type-100 resources `STR50`, `STR54`, `STR62`,
`STR90` and `STR92` (`STR54` has an extra 100 bytes of FF padding after the block). This confirms that DDE carries the
same Graeme/Bodie basic needle-sweep patch. DDE's resources also contain other 00AE patch variants; a strict
catalog is in [`analysis/dde_patch_resources.txt`](analysis/dde_patch_resources.txt):

| DDE resources | Header | Total | Code/Data | Patches | Always | Notes |
|---|---:|---:|---:|---:|---:|---|
| `STR61`, `STR65`, `STR91` | `46 8A 24 00 00 AE` | 52 | 36/10 | 2 | yes | factory-patch variant (same as `test503_golf`) |
| `STR63`, `STR66`, `STR93` | `8D 96 44 00 00 AE` | 96 | 68/22 | 5 | yes | factory-patch variant (same as `3B0920849B`) |
| `STR52`, `STR57` | `F4 16 60 01 00 AE` | 380 | 352/22 | 5 | no | hayperek Led FullSweep patch (section 3.6.2) |
| `STR50`, `STR54`, `STR62`, `STR90`, `STR92` | `56 1A A4 01 00 AE` | 452 | 420/26 | 6 | no | the Graeme/Bodie basic needle-sweep patch |
| `STR51`, `STR55` | `3E 0E 14 02 00 AE` | 552 | 532/14 | 3 | no | 00AE variant, not mapped to a UI option |

DDE's language strings also mention "Needles sweep LED", "ALL Needles sweep and LED", "Needles sweep vwk503mh ROM
ID - 00AB", "Needle sweep & DSG needles", etc. We have not mapped each UI option to a resource; the 452-byte block
is the Graeme/Bodie basic sweep, the 380-byte block is the hayperek VWK503MH full sweep (section 3.6.2), and the
VW501MH `92A3`/`00A4`/`10A4` 386/370-byte blocks are mapped in section 3.6.3. The 552-byte 00AE variant, the 00AB
variants, and the other VW501 variants remain unmapped. (The "LED" in those DDE option names is in the
gauge-illumination/needle-sweep context, not the immobilizer LED.)

**Requirements and behavior (from the page):**

* Only VWK503MH (Midline half-FIS or Highline full-FIS) with **ROM ID 00AE**; do not use on Lowline (no central
  display) or any other software/ROM ID.
* The ROM ID is read from the existing factory patch at `0x4FA`/`0x4FB`; the page also says sticker code `09.00` =
  ROM ID 00AE. If there is no existing patch and no sticker, do not proceed.
* The patch includes safeguards: the sweep does not activate on low voltage or if the needles are not at zero.
* During the sweep the FIS "welcome" message is shown if the welcome field is enabled (`0x44F` in VWK503); open
  doors/warnings override it. The sweep patch itself does not enable the welcome field.
* It updates the Micronas MCU via the EEPROM patch module; no other cluster modification is required.
* It overwrites the factory patch. Back up the EEPROM and keep the original dump. The tool never modifies the input
  file.

**Tool support and samples:** `needle_sweep` selects this 00AE standard block after checking VWK503, an existing
valid 00AE factory patch and a half/full-FIS display type; the same command selects the other standard blocks listed
in section 3.6.4. The generic `apply-patch` command applies any validated patch block after checking its H0
checksum/trailer and the target ROM ID; `--expect-rom 00AE` allows a dump with no existing patch when the ROM ID is
known from the sticker. The tool refuses wrong/unmapped ROM IDs and Lowline displays. Two
generated samples are in `samples/` (Midline and Highline-with-welcome). We validated the patch format and
checksums; the car-level behavior is the author's claim and has not been bench-tested here.

This is the clearest evidence so far that the EEPROM patch module can deliver a real firmware modification. It
supports the firmware-patch route for the immobilizer LED in section 5.4, but does not by itself provide an LED-off
patch: the 6502 code here implements the needle sweep, not the immobilizer LED logic.

#### 3.6.2 Hayperek "VWK503MH Led FullSweep" patch (380 bytes, ROM ID 00AE)

A second published 00AE sweep variant is the **"VWK503MH Led FullSweep Patch"** by **hayperek**:
<https://hayperek.pl/pl_pl/2024/12/16/vwk503mh-led-fullsweep-patch/> (posted 16 December 2024). The page credits
**Bodie** for the original VW503MH sweep work, says the patches were heavily re-engineered and sometimes written
from scratch, and publishes them under **LGPL v3**. It says the patch "not only sweeps the speedometer and rpm, but
also does the same thing with the fuel and coolant needles". We extracted the patch and validated it with the same
checks as the Graeme/Bodie block.

It is a **380-byte block at `0x4F6`–`0x671`**:

| Property | Value |
|---|---|
| Header | `F4 16 60 01 00 AE` |
| ROM ID | `00AE` |
| Code / data / total | 352 / 22 / 380 bytes |
| Always-install (H1 bit 0x80) | false (`H1 = 0x16`) |
| Data-block trailer | `00 3F` (63 = 2^(5+1)-1), matches 5 records |
| ROM patches | `0x0055F9 <- 0x4C`, `0x0055FA <- 0x83`, `0x0055FB <- 0x0E`, `0x014659 <- 0x26`, `0x01465A <- 0x0F` |
| H0 checksum | valid |

The code block contains the author markers `[patch\x00by]` and `[hayperek]`, which is a useful way to distinguish it
from the Graeme/Bodie basic sweep. It is a different 00AE full-sweep implementation, not the 452-byte basic patch.
It overwrites the factory patch block. The first three ROM patches at `0x0055F9`–`0x0055FB` again form `4C 83 0E`
(JMP `0x0E83`); the other two hooks are different from the basic patch.

The 380-byte block is **byte-identical to DDE resource `STR52` and the first 380 bytes of `STR57`** (`STR57` has 172
bytes of FF padding). This maps the 380-byte DDE 00AE variant to the hayperek page. The DDE UI option names still
need to be tied to the individual resources; the 552-byte 00AE variant, the 00AB variants, and the other VW501
variants remain unmapped (the VW501MH `92A3`/`00A4`/`10A4` variants are mapped in section 3.6.3).

**Requirements and behavior (from the page):**

* The page says it is for **VWK503MH** instrument clusters with **ROM ID 00AE** (SW 09.00 on the sticker). VWK503MH
  is the Midline/Highline software; the tool enforces the same half/full-FIS display check as the basic patch.
* It is a full gauge needle sweep: speedometer, tachometer/RPM, fuel and coolant needles. The title calls it "Led
  FullSweep"; the page description explicitly lists the four needles. We have not independently verified a separate
  gauge-LED illumination behavior.
* The page says to paste the block at `0x4F6`; it does not mention the Graeme page's RPZD/sleep delay or the
  welcome-message behavior. The H1 always-install bit is clear, so a cluster reset is needed to load it; we did not
  verify any additional activation condition.
* It overwrites the factory patch. Back up the EEPROM and keep the original dump.
* The patch is published under **LGPL v3**; credit **hayperek** (and Bodie for the original work) when redistributing
  it.

**Tool support and samples:** `full_sweep` applies this exact block after the same safety checks as `needle_sweep`
(VWK503, an existing valid 00AE factory patch, and a half/full-FIS display). `apply-patch` can apply the hex file
manually. Two samples are in `samples/` (Midline and Highline). The test script
[`analysis/verify_full_sweep_patch.py`](analysis/verify_full_sweep_patch.py) passes **19/19 checks**. The page is
community-published; we validated the block format/checksums and DDE resource identity, not car-level behavior.

This is also a gauge needle-sweep patch, not an immobilizer-LED-off patch. The "LED" in the title is in the
gauge-illumination/needle-sweep context.

#### 3.6.3 Hayperek "VW501MH Led FullSweep" patches (three ROM IDs)

The same Hayperek set includes a **VW501MH Led FullSweep** patch:
<https://hayperek.pl/pl_pl/2024/12/07/vw501mh-led-fullsweep-patch/> (posted 7 December 2024; LGPL v3; credits
Bodie). The page gives three variants, all at EEPROM offset **`0x4F4`** (the VWK501 patch area):

| Variant | Header | ROM ID | Total | Code/Data | ROM patches | Trailer |
|---|---|---:|---:|---:|---:|---|
| SW 00.92 | `2A 16 66 01 92 A3` | `92A3` | 386 | 358/22 | 5 | `00 7F` |
| SW 01.00 | `FB 16 56 01 00 A4` | `00A4` | 370 | 342/22 | 5 | `00 7F` |
| SW 01.10 | `A9 16 66 01 10 A4` | `10A4` | 386 | 358/22 | 5 | `00 7F` |

All three have valid H0 checksums and the always-install bit clear. The trailer is `00 7F` (127), which enables six
slots, while the data block has only five patch records. DDE's resources carry the same 5-record/`0x7F` pattern, so
our standalone validator accepts a trailer mask that covers all records and reports exactness separately
(`trailer_exact` is false for these blocks). This is an empirical DDE/community convention; the vwcluster note
describes the exact mask for the number of records, and we have not independently verified the hardware's handling
of the extra slot.

ROM-patch records:

* **92A3 and 10A4:** `0x01452A <- 0x16`, `0x01452B <- 0x0F`, `0x005749 <- 0x4C`, `0x00574A <- 0x7C`,
  `0x00574B <- 0x0E`.
* **00A4:** `0x005749 <- 0x4C`, `0x00574A <- 0x7A`, `0x00574B <- 0x0E`, `0x014491 <- 0x14`,
  `0x014492 <- 0x0F`.

The code contains the same `[patch\x00by]`/`[hayperek]` markers and lookup tables as the VWK503 full-sweep patch.
The page explicitly says it sweeps the speedometer, RPM, fuel and coolant needles. Like the other Hayperek pages, it
does not state the Graeme page's RPZD/sleep delay or welcome-message timing; the H1 always-install bit is clear, so a
cluster reset is needed. The page says to paste the block at `0x4F4`.

A Golf4.de user reports that after applying the VW501MH LED sweep patch, the **middle warning lamps above the small
MFA no longer light with ignition on** (section 2.3.1). This is a safety-relevant side effect of the sweep patch,
is not mentioned on the Hayperek page, and is not a targeted immobilizer-LED-off feature; the thread does not say
which lamps are affected or whether the immobilizer LED is among them. Whether the VWK503MH variant behaves the same
way is unknown.

**DDE identity:**

* `92A3`: the 386-byte block is the first 386 bytes of DDE `STR29` (414-byte resource).
* `00A4`: equals DDE `STR11` (370 bytes) and is the first 370 bytes of `STR26` (416-byte resource).
* `10A4`: the 386-byte block is the first 386 bytes of DDE `STR30` (414-byte resource).

The extra bytes beyond each header-declared block total are not part of the patch; the patch loader uses the header
lengths. The DDE catalog (section 6.2) now maps these resources.

**Requirements and behavior:**

* VW501MH instrument clusters with ROM IDs `92A3` (SW 00.92), `00A4` (SW 01.00) or `10A4` (SW 01.10). The page says
  VW501MH; the tool enforces VWK501 + matching existing ROM ID + half/full-FIS display.
* It overwrites the factory patch block. Back up the EEPROM.
* It is a full gauge-needle sweep (speedometer, RPM, fuel, coolant) in the "Led FullSweep" family. It is **not** an
  immobilizer-LED-off patch.
* LGPL v3; credit hayperek and Bodie.

**Tool support and samples:** `full_sweep_501` auto-selects the `92A3`/`00A4`/`10A4` block from the target's
existing ROM ID and applies it at `0x4F4`; it requires VWK501, a matching factory patch and a half/full-FIS display.
`apply-patch` accepts the individual hex files. Two samples are in `samples/` (10A4 and 92A3); the 00A4 variant is
supported but no matching base dump is in the collected set. The test script
[`analysis/verify_full_sweep_501_patch.py`](analysis/verify_full_sweep_501_patch.py) passes **30/30 checks**. The
car-level behavior is the author's claim and is not bench-tested here.

#### 3.6.4 ROM-selected sweep variants

The editor layout also embeds a larger sweep catalog. Its variant arrays are keyed by the four-hex-digit ROM ID
stored in the existing patch block (`0x4F8`/`0x4F9` for VWK501, `0x4FA`/`0x4FB` for VWK503). The blocks are
written at `0x4F4` (VWK501) or `0x4F6` (VWK503), overwriting the factory patch block:

| Variant | Family | ROM ID -> block length in bytes |
|---|---|---|
| Standard needle sweep (speedometer + RPM) | VWK501 | `88A3` 416, `90A3` 414, `92A3` 414, `00A4` 416, `10A4` 414, `00A7` 192 |
| Standard needle sweep (speedometer + RPM) | VWK503 | `00AB` 216, `00AE` 452 |
| LED sweep (speedometer/RPM LEDs, no fuel/coolant needles) | VWK501 | `92A3` 386, `00A4` 370, `10A4` 386 |
| LED sweep (speedometer/RPM LEDs, no fuel/coolant needles) | VWK503 | `00AE` 552 |
| LED FullSweep (all needles) | VWK501 | `92A3` 386, `00A4` 370, `10A4` 386, `00A7` 748, `88A6` 748 |
| LED FullSweep (all needles) | VWK503 | `00AE` 380, `00B9` 746 |

The standard/LED/FullSweep arrays are catalogued in [`tools/vwcluster_sweeps.py`](tools/vwcluster_sweeps.py).
The 00AE standard, 00AE LED FullSweep and 92A3/00A4/10A4 FullSweep blocks are the published blocks documented in
sections 3.6.1-3.6.3. The `88A6` and `00A7` FullSweep arrays declare a 746-byte block in their headers but the
editor applies 748 bytes (two trailing `FF` bytes); the tool reproduces that write length. The source 10A4
LED-sweep array has one trailing byte after its 386-byte block that is not applied. The supplied VWK503 00AE
LED-sweep block is the 552-byte block at `0x4F6`–`0x71D` and matches the installed catalog entry. The VWK503
`00B9` entry is FullSweep-only; no 00B9 LED-sweep block was supplied. The 00B9 FullSweep block is the
**Patch by Feche** for `VCLM09MH / Lingyu` listed in the external IMMO3 VDO EEPROM Editor v0.2.7 catalog, not
the hayperek VWK503MH 00AE block; the same 746-byte block is present in the v0.2.8 editor executable and is not in
the supplied VWK503HM XDF. The tool groups it under the VWK503 table because it has no separate VCLM09 family. The
companion hayperek
[VW501MH Led Sweep page](https://hayperek.pl/en/2024/11/22/vw501-led-sweep-patch/) publishes the LED-sweep blocks
for VWK501 ROM IDs `92A3`, `00A4` and `10A4`; all three are present in `SWEEP_LED` and match the page bytes. The
10A4 LED-sweep page carries one extra trailing `FF` after its 386-byte declared block; the tool writes the declared
block only. The matching 501 LED FullSweep page's three ROMs are also present, and `SWEEP_FULLSWEEP` additionally
retains `00A7`/`88A6`.

Implementation and gating:

* `needle_sweep` selects the Standard block from the existing factory patch's ROM ID and family;
  `full_sweep` selects the LED FullSweep block; `led_sweep` selects the LED sweep block (speedometer/RPM and
  gauge LEDs, without moving the fuel and coolant needles). All three require an existing valid factory patch
  with a matching ROM ID, and a half-FIS/full-FIS display. Another ROM's block is never substituted.
* `full_sweep_501` remains a VWK501-only compatibility alias for the 92A3/00A4/10A4 FullSweep blocks.
* The GUI presents three sweep actions, **Needle sweep**, **LED FullSweep** and **LED sweep**, in the quick-mod
  palette. The detected input file's family and ROM determine whether each button is enabled; an unsupported
  ROM, an invalid factory patch block or a non-FIS display leaves the affected actions disabled and the status
  line names the reason. Editor file loads prefill the Apply input when empty, so the palette follows the loaded
  dump. For VWK503, LED sweep currently supports ROM 00AE; the 00B9 FullSweep entry remains FullSweep-only.
* A copy of the user's `3B0920926A` VDO V01 dump reports direct ROM ID `5703` with an invalid factory patch; it is
  not in any sweep variant map, so all sweep actions are intentionally disabled for that file.

The variant/gating test script is [`analysis/verify_sweep_variants.py`](analysis/verify_sweep_variants.py);
**36/36 checks pass**, covering the maps, VWK501 10A4/92A3, a synthetic 88A6 FIS target, VWK503 00AE, the 5703
invalid-patch case, the 00B1 unsupported-ROM case, the LED-sweep refusal paths, the 501 LED-sweep/FullSweep
coverage and the family-specific mod gates. The overall verification suite is **370/370 checks across 14 scripts**.

---

### 3.7 Service interval, warning sounds, gauge curves and modification bits

The service-interval data is an 18-byte record at `0x15E` (VWK501) or `0x1A0` (VWK503); the VWK503 record spans
`0x1A0`–`0x1B1`. Fields are little-endian:

| Offset | Size | Meaning |
|---|---:|---|
| `+0x00` | 2 | unknown (usually 0) |
| `+0x02` | 2 | days since the last service |
| `+0x04` | 2 | distance since the last service, in 100 km units |
| `+0x06` | 2 | unknown |
| `+0x08` | 2 | unknown |
| `+0x0A` | 1 | reset/status byte (`0x00` or `0xFF` observed; service reset writes `0xFF`) |
| `+0x0B` | 1 | minimum service interval in 1,000 km units |
| `+0x0C` | 1 | service code (1, 2 and 4 observed) |
| `+0x0D` | 1 | maximum service interval in 1,000 km units |
| `+0x0E` | 2 | service interval in days (365 fixed, 730 flexible) |
| `+0x10` | 1 | warning threshold in 100 km units (`0x1E` = 3,000 km in the examples) |
| `+0x11` | 1 | secondary threshold in 100 km units, `round(2/3 × +0x10)` (`0x14` = 2,000 km) |

Examples: `3B0920807A` (VWK501) has
`00 00 84 00 74 00 45 00 EC 00 FF 0F 04 32 DA 02 1E 14`: 132 days, 11,600 km since service, 730-day
interval, code 4, 15,000 km minimum, 50,000 km maximum, 3,000 km warning threshold and 2,000 km secondary
threshold. `test503_passat` (VWK503) has
`00 00 55 00 78 00 6B 00 41 01 00 0F 01 0F 6D 01 1E 14`: 85 days, 12,000 km, 365-day interval, code 1,
15,000 km minimum and maximum, 3,000 km warning threshold and 2,000 km secondary threshold. The last two bytes
are thresholds, not constants.

The interval presets are: fixed = 365 days / 15,000 km minimum / 15,000 km maximum; gasoline long-life =
730 / 15,000 / 30,000; diesel long-life = 730 / 15,000 / 50,000; anything else is individual. Applying a preset
writes `+0x0B`, `+0x0D`, `+0x0E` and the two thresholds, and leaves the service code at `+0x0C` untouched. A
service reset clears `+0x02`–`+0x09` (days, distance and the two unknown words) and writes `0xFF` to `+0x0A`;
it does not change the interval, minimum, maximum or thresholds. The exact meaning of the unknown words at
`+0x06` and `+0x08` is not established.

The speed map is eight little-endian 16-bit values at `0x220` (VWK501) or `0x258` (VWK503), in 1/16 km/h units;
the speed stepper curve is eight words at `0x230`/`0x268`. The RPM curve is four words at `0x240`/`0x278` and the
RPM stepper curve four words at `0x248`/`0x280`. The displayed scales are derived from the last calibration
point: `speed_scale = round((last_speed_word / 16) / 10) * 10` and
`tach_scale = round(last_rpm_word / 500) * 500`. This gives 260 km/h and 5,500 rpm for `3B0920807A`, 290 km/h
for a 4587 speed point (not 300), 280 km/h for 4404, and 7,500 rpm for 7375. The curves are direct EEPROM data;
the derived scale is not a lookup table and is not bench-verified against a physical cluster. Across the analyzed
dump corpus the observed speed scales are 220, 260, 280 and 290 km/h and the tach scales are 5,500, 7,000 and
7,500 rpm. The Editor exposes those choices as dropdowns; selecting one proportionally rescales the corresponding
X-axis (speed or RPM) while preserving the existing stepper-position curve. The speed/tach steppers are
4500-step motors and the fuel/coolant steppers are 1500-step motors; the stored calibration positions are not
normalized to those hardware limits by the scale selectors. This is an axis calibration scaling, not a
factory-curve lookup, and remains bench-unverified.

The other gauge and control fields used by the editor are:

* **Warning sounds:** four bytes at `0x1D2`–`0x1D5` (VWK501) or `0x204`–`0x207` (VWK503): beep frequency,
  chime frequency, beep volume and chime volume, each 0–255. The 120 km/h warning is bit 3 of `0x1E5`/`0x217`;
  the forgotten-light buzzer is bit 0 of `0x1EF`/`0x221`.
* **Fuel gauge:** parallel-shift byte at `0x146`/`0x188` (128 = centre; liters = (raw − 128)/4); refuel-warning
  bytes at `0x1FC`–`0x1FF`/`0x234`–`0x237`, first byte / 8 L and repeated as `[v, v+16, v, v+16]`; 8-point fuel
  curve volumes (1/8 L units) at `0x280`–`0x28F`/`0x2B8`–`0x2C7` and stepper positions at
  `0x290`–`0x29F`/`0x2C8`–`0x2D7`.
* **Coolant gauge:** warning bytes at `0x20C`–`0x20F`/`0x244`–`0x247`; the second byte is the first warning
  (119 °C in the example), the fourth is the second warning (124 °C), and the pair is written as
  `[first−6, first, first+1, second]` when edited. Six-point temperature curve (1/8 °C units) at
  `0x2D4`–`0x2DF`/`0x30C`–`0x317` and six stepper positions at `0x2E0`–`0x2EB`/`0x318`–`0x323`.
* **Modification bits:** cruise active-only bit 4 of `0x1EE`/`0x220`; glow-plug bit 7 of `0x1EA`/`0x21C`;
  outside-temperature-via-CAN bit 3 of `0x1EF`/`0x220`; navigation via CAN bit 2 of `0x17B`/`0x1BD`;
  wheel-speed signal bit 0 of `0x65`; automatic gear display bit 1 of `0x174`/`0x1B6`; brake-pedal request
  bit 6 of `0x42E`/`0x466`; door status via CAN uses the whole byte at `0x177`/`0x1B9` (`0x3E` = on,
  `0x00` = off). Bit fields use read-modify-write; the door-status byte does not.

### 3.8 Editor field model and implementation differences

For reference, the decoded platform markers map to models as follows: `A4` = VW Golf 4 / Bora, `B5` = VW
Passat, `W8` = VW Passat W8, `M7` = SEAT Alhambra, `M3` = VW Sharan, `A+` = Skoda Octavia, `SB` = Skoda
Superb and `S5` = SEAT Toledo. The tool's dump-identity decoder uses this platform mapping before falling back to
the vehicle type byte.

The editor layout exposes direct working-copy fields for the SKC (three copies), odometer, immobilizer ID
(three copies), immobilizer key (three copies), VIN 1, key count and MFA language/display selection. Its
key-slot grid is read-only. The grouped dialogs cover the service interval (fixed/gasoline/diesel/individual
presets, days, minimum/maximum/target and reset), warning sounds (two frequencies, two volumes and the two
enable bits), fuel and coolant characteristic curves (plus fuel shift and refuel warning), speed and RPM
characteristic curves, and the modification/signal-input switches. Brightness, ignition illumination, single-byte
editing and raw hex viewing are separate tools.

Our Editor/engine implements the same field model with these deliberate differences:

* The SKC is written to all three copies. The compared VWK503 code path has a copy-address bug (one SKC byte
  is written twice and another is skipped); our implementation writes all three copies correctly.
* The key count is read from and written to the low nibble; the high nibble (message/beep and related flags) is
  preserved. The compared layout reads the high nibble and writes both nibbles, which would clear those flags.
  Our round-trip test confirms byte-identical output on both families.
* VIN 2 is editable in addition to VIN 1. The immobilizer key is written to all three copies as seven bytes;
  the optional eighth byte is preserved. A 16-hex value is accepted for convenience when that byte is present.
* The service editor also exposes days/km since service and the warning/secondary thresholds, and its reset
  clears only the two counters plus the unknown words, matching the layout.
* The characteristic-curve windows are editable in this tool rather than display-only, and edits are applied to
  the working copy with the checksum recalculated.
* The key-slot grid remains read-only, matching the layout; only the adapted-key count is a direct field.

All of these setters are covered by the byte-identical round-trip tests in section 6.2.

## 4. Display and lighting controls

Addresses marked as DDE-derived were established from actual DDE output diffs and verified with our tool;
unless noted, the value change is byte-exact. Entries marked as **community map** come from the public
"xxx 920 xxx" spreadsheet (section 4.9); those are not DDE- or bench-verified. `on`/`off` in the tool means
"set/clear the relevant bit".

### 4.1 The displays involved

* **Small segment LCDs:** the odometer/trip display under the speedometer and the clock display under the
  tachometer. These are the "small little screens under speedo and rpm".
* **Central MFA/FIS:** the larger multi-function display between the gauges (half-FIS "MFA" or full-FIS graphics).
  Some EEPROM options (welcome message, MFA brightness) apply to this display, not to the two small LCDs.

The EEPROM controls the **backlight/brightness/layout/feature configuration** of these displays. It does not
contain the segment font or the digit data.

The **MFA/clock display type** is stored at `0x1F5` (VWK501) / `0x222` (VWK503). The community map gives the
high nibble as `1` = no board computer, `2` = board computer with clock, `4` = half-FIS, `8` = full-FIS, and the
low nibble as the clock-display type. Our data confirms this and explains several earlier observations:

* `analysis/test501.bin`: `0x1F5 = 0x81` (full-FIS), `0x39E = 0x32`, welcome field present (`0x02`).
* `analysis/test503_golf.bin`: `0x222 = 0x41` (half-FIS), `0x3D6 = 0x22`, welcome field absent (`0x00`).
* `analysis/test503_passat.bin`: `0x222 = 0x11` (no board computer), `0x3D6 = 0xFF`, welcome field absent.
* VWK503 FullFIS dumps `3B0920849C`, `3B0920849B` and `1J0920846G`: `0x222 = 0x81`, `0x3D6 = 0x32`, welcome
  field present (`0x02`), and the DDE welcome mod applies to them.

The welcome-message and MFA-brightness mods are only effective on the matching display type; this is why DDE
silently skipped them on the wrong clusters. The low nibble is the small clock-screen type (`1` = the standard
clock in our VWK501/VWK503 dumps). See section 4.9 for the community-map details and the DDE/community-map
label conflicts.

### 4.2 Clock/odometer LCD brightness (small screens)

VWK501 value pair `0x3C4`/`0x3C5`; VWK503 value pair `0x3FC`/`0x3FD`.

| Combo index | Meaning | Value written to both bytes |
|---:|---|---:|
| 0 | 100% | `FF` |
| 1 | 90% | `EF` |
| 2 | 80% | `DF` |
| 3 | 70% | `CF` |
| 4 | 60% | `BF` |
| 5 | 50% | `AF` |
| 6 | 40% | `9F` |
| 7 | 30% | `8F` |
| 8 | 20% | `7F` |
| 9 | 10% | `6F` |
| 10 | Auto | value pair `FF` plus Auto registers |

Auto registers:

| Family | Auto registers | Auto-on value | Numeric-mode (off) values |
|---|---|---|---|
| VWK501 | `0x3C0`, `0x3C2`, `0x3C3` | `8F 0F 0F` | `FF FF BF` |
| VWK503 | `0x3F8`, `0x3FA`, `0x3FB` | `7F 0F 0F` | `FF FF BF` |

Switching between numeric and Auto was verified in both directions (the tool clears or sets the Auto registers
and sets the value pair to `FF` for Auto). The same structure applies to the scale and needle brightness
controls.

### 4.3 Scale and needle brightness

| Control | VWK501 value pair | VWK501 Auto registers | VWK503 value pair | VWK503 Auto registers |
|---|---|---|---|---|
| Gauge scales | `0x3CC`/`0x3CD` | `0x3C8`, `0x3CA`, `0x3CB` | `0x404`/`0x405` | `0x400`, `0x402`, `0x403` |
| Needle LEDs | `0x3D4`/`0x3D5` | `0x3D0`, `0x3D2`, `0x3D3` | `0x40C`/`0x40D` | `0x408`, `0x40A`, `0x40B` |

Numeric values are the same `FF`..`6F` table. Auto uses `8F 0F 0F` (VWK501) or `7F 0F 0F` (VWK503), verified for
VWK501 and for VWK503 clock/scales/needles.

### 4.4 Dash illumination mask

VWK501 byte `0x1ED`; VWK503 byte `0x21F`. The **low nibble** is a mask and the high nibble is preserved by the
DDE mod:

| Nibble | Option |
|---:|---|
| 0 | Disabled |
| `0x03` | Displays only |
| `0x05` | Gauges only |
| `0x07` | Displays + gauges |
| `0x09` | Needles only |
| `0x0B` | Displays + needles |
| `0x0D` | Needles + gauges |
| `0x0F` | All lit up |

So bit 1 (`0x02`) = displays, bit 2 (`0x04`) = gauges, bit 3 (`0x08`) = needle LEDs, and bit 0 (`0x01`) is set
for every enabled option. This is a lighting mask, not a display-content control. VWK501 examples: `0x30` disabled
→ `0x3F` all lit. VWK503: `0x70` disabled → `0x7F` all lit; the high nibble can also encode the seat-belt style
(see 4.5).

The community map also assigns the high bits of this byte: bit `0x80` = gauge backlight only after engine start
(possibly only on W503), bit `0x40` = US seat-belt warning. DDE's dash-illumination mod preserves the high
nibble. Our VWK503 dumps start at `0x70` (bit `0x40` set = US style) or `0x30` (Basic); the DDE seat-belt mod
sets/clears bit `0x40`.

### 4.5 VWK503 seat-belt style and current-mileage flag

On VWK503 the high nibble of `0x21F` is shared with the intelligent seat-belt warning:

| Style | `0x21F` bit `0x40` | `0x21A` bit `0x40` |
|---|---|---|
| Basic | clear | clear |
| US style | set | clear |
| Euro-NCAP | clear | set |

The low nibble of `0x21F` remains the dash-illumination mask. The DDE combo values map exactly to these bits.

**Current mileage on top of the odometer display** (VWK503 only in DDE): `0x21B` bit `0x40`. Example: `A8` → `E8`
(on); off reverses the bit. The VWK501 equivalent checkbox is disabled in DDE and did not change a test dump.

### 4.6 Welcome message and MFA brightness

**Welcome message** (FullFIS clusters only):

* VWK501 `0x417`; VWK503 `0x44F`.
* Field default `0x02` → enabled `0x6B`. Verified on VWK501 and on VWK503 FullFIS dumps. DDE skips it when the
  field is `0x00`/absent (half-FIS clusters).

**MFA/FIS display bytes** (community map, matching our DDE diffs):

| Address (VWK501 / VWK503) | Community-map meaning | DDE "MFA brightness" effect |
|---|---|---|
| `0x39E` / `0x3D6` | Pixel-heating/display-type byte. High nibble: `0x3` full-FIS, `0x2` half-FIS, `0xF` no display. Low nibble `2` default; changing to `1` balances the heating of active pixels. | Low nibble `2` → `1` (high nibble preserved) |
| `0x39F` / `0x3D7` | Backlight brightness during errors/warnings; default `0x33`, higher = brighter. | `0x33` → `0xE6` |
| `0x3A0` / `0x3D8` | First half raises heating of unused/background pixels (the sheet warns not to touch); second half raises heating of active/text pixels. | Low nibble → N (1..10) |
| `0x3A1` / `0x3D9` | Value depends on display type; probably screen brightness. | not touched by DDE |
| `0x3A3` / `0x3DB` | Error display time on the FIS. | not touched by DDE |

The DDE mod at N×10% is therefore not a single brightness byte: it changes the pixel-heating distribution
(`0x39E` low nibble), the warning/error backlight (`0x39F`), and the active-pixel heating (`0x3A0` low nibble).
The supported base pattern in our tests was first byte low nibble `2`, second byte `0x33`, third byte `0x00`.
DDE leaves the dump unchanged for N=0 and skipped the no-display pattern (`FF 33 00` in our test503 Passat); our
tool raises a clear error instead.

### 4.7 Other display-related feature flags

| Feature | VWK501 | VWK503 | Value / bit |
|---|---|---|---|
| Distance-to-empty (DTE) | `0x416` | `0x44E` | bit `0x20` |
| Average fuel consumption from 15.5 L/100 km | `0x42E` | `0x466` | bit `0x04` (off `18`, on `1C`) |
| Oil level/temperature sensor G266 | `0x1EB` | `0x21D` | DDE byte disable `0C` / enable `2B`; sheet: bit0 oil temp, bit1 oil level (plus other bits) |
| Multi-wheel via CAN | `0x1EC` | `0x21E` | DDE bit `0x20`; sheet assigns the top bits to the radio-clock input |
| Outside-temperature source | `0x1EF` | `0x221` | DDE whole byte `0x01`/`0x08`; sheet: multiple temperature/door/buzzer bits (not bench-verified) |
| Rear-door warning | `0x1E6` | `0x218` | DDE bit `0x20`; sheet: driver-door/trunk input |
| Cruise lamp mod | `0x1EE` | `0x220` | bit `0x10`; sheet: same bit = cruise lamp mode, bit0x01 = CAN comfort bus |
| DDE "black ice" byte | `0x1F5` | `0x222` | DDE disable `0x11` / enable `0x81` (VWK501) or `0x41` (VWK503); the same byte is the display/clock type — see 4.9 |
| Display/clock type | `0x1F5` | `0x222` | high nibble 1/2/4/8; low nibble clock type (community map) |
| Digital-clock enable bit | `0x1E6` bit `0x02` | `0x218` bit `0x02` | 0 = digital clock on, 1 = absent/analog (community map) |
| CAN source | `0x065` | `0x065` | `0x80` normal, `0x81` speed via CAN, `0x82` coolant temp via CAN, `0x83` both via CAN (community map; test dumps include `0x80` and `0x81`) |
| Gong manner (door-open) | `0x143` / `0x1E5` | `0x185` / `0x217` | DDE on `06`/`27`, off `01`/`2F`; the sheet places `0x143`/`0x185` inside the soft coding |
| Welcome message | `0x417` | `0x44F` | `02` → `6B` |
| MFA brightness | `0x39E`–`0x3A0` | `0x3D6`–`0x3D8` | see 4.6 |
| MFA language | `0x147` | `0x189` | adaptation channel 4; standard VW values 1=German..8=Czech (Ross-Tech Golf 1K table; corroborated by our 1/2 values) |
| Current mileage top | — | `0x21B` | DDE bit `0x40`; the sheet describes `0x21B` as bulb monitoring |
| Seat-belt style | — | `0x21F` / `0x21A` | see 4.5 |

Sound/gong values (partially mapped): the sheet gives `0x1D2`–`0x1D6` (VWK501) / `0x204`–`0x208` (VWK503) for
"buzzer frequency 1, buzzer frequency 2, volume, sound volume". DDE sample changes observed: `0x1D3` (frequency,
option 1 → `0x26`), `0x1D4` (volume, 50% → `0x7F`) and `0x1D6` (gong style, option 1 → `0x03`). The full option
tables and VWK503 behavior were not mapped; the DDE labels may not correspond one-to-one to the sheet's field
names.

### 4.8 What is not in the EEPROM

The supplied dumps have no segment font, no display RAM contents and no routine that writes the LCDs. Values such
as the odometer digits, clock time and trip are generated by firmware/RAM. The EEPROM only holds configuration and
vehicle/immobilizer data.

### 4.9 Cross-check against the community "xxx 920 xxx" spreadsheet

The user supplied the public Google Sheet **"xxx 920 xxx"**:
<https://docs.google.com/spreadsheets/d/1gO_maljLsCBg20_xGRXMHmzeezDvPsONfMFRK5fLWcs/pubhtml#>. The sheet credits
FILL.SA, VampireLo, elpaso544, Hadmig and other contributors. The user who supplied it notes that the information
is not 100% tested; we therefore treated it as a set of community hints and cross-checked what we could against
the dumps and the DDE-verified effects. We extracted it through the browser (direct CSV export is login-gated) and
saved local copies:

* [`analysis/vwk_920_sheet_gid0.json`](analysis/vwk_920_sheet_gid0.json) / [`analysis/vwk_920_sheet_gid0_rows.txt`](analysis/vwk_920_sheet_gid0_rows.txt)
  — the color tab ("Описание цветное", 150 rows; includes 1999–2000, 2001–2003 VWK501, 2004+ VWK503 and T5).
* [`analysis/vwk_920_sheet_bw.json`](analysis/vwk_920_sheet_bw.json) / [`analysis/vwk_920_sheet_bw_rows.txt`](analysis/vwk_920_sheet_bw_rows.txt)
  — the black-and-white tab ("Описание Ч\Б", 143 rows; only 2001–2003 VWK501 and 2004+ VWK503, with some explicit
  bit values).
* The **"Сравнительная карта"** tab is broken in the published sheet (`#REF!`/empty), so it was not used.

The sheet's reference addresses are the **2001–2003 VWK501** clusters; its 2004+ column is VWK503. The B/W tab
does not list the 1999–2000 and T5 columns.

**Bit-order convention.** The sheet's eight-entry rows list their "1 / 1 / 1 ..." placeholders MSB-first (first
entry = bit 7, last = bit 0). We confirmed this convention on the bytes where we have exact DDE bit mappings:
`0x1ED`/`0x21F` (dash illumination), `0x1EE`/`0x220` (cruise lamp), and `0x416` (the sheet's first three entries
are average fuel, instantaneous fuel and DTE; DDE's DTE bit is `0x20` = bit 5, the third entry). The sheet does not
print a bit number next to each entry, so this is an interpretation; several rows are incomplete or explicitly
uncertain ("probably").

**Confirmed or strongly cross-checked**

* **Immobilizer/identity layout:** the sheet's VWK501 addresses for keys (`0x20`/`0x40`), key count (`0x8A`–`0x8C`),
  immo status (`0x8D`–`0x8F`), immo ID (`0xA2`–`0xCB`), SKC (`0xCC`–`0xD1`), VINs (`0xD2`–`0xE2`, `0xE4`–`0xF4`),
  odometer (`0xFC`–`0x10B`), K-value (`0x150`–`0x151`), checksum (`0x14E`), patch space (`0x4F4`) and ROM ID
  (`0x4F8`–`0x4F9`) match our tool and the DDE diffs. The sheet calls the immo-key/adaptation bytes (`0x72`–`0x89`)
  "panel-to-engine-ECU binding", which is the same data we call Immo key.
* **Brightness ranges:** the sheet gives `0x3BE`–`0x3C5` / `0x3F6`–`0x3FD` for clock/odometer brightness and
  self-regulation from the light sensor, `0x3C6`–`0x3CD` / `0x3FE`–`0x405` for scales, and `0x3CE`–`0x3D5` /
  `0x406`–`0x40D` for needles. Our DDE-mapped value pairs and Auto registers fall inside those ranges. The sheet's
  "self-regulation from the light sensor" is the same feature as our Auto registers.
* **MFA brightness fields:** the sheet's `0x39E`/`0x3D6`, `0x39F`/`0x3D7`, `0x3A0`/`0x3D8`, `0x3A1`/`0x3D9`,
  `0x3A3`/`0x3DB` match our DDE diffs. The sheet's default values for full/half/no display (`0x32`/`0x22`/`0xFF`)
  match our data, and its description of `0x39E`/`0x39F`/`0x3A0` explains what the DDE "brightness" mod really
  changes (section 4.6).
* **Panel number / VDO version:** the sheet gives `0x11C`–`0x126` and `0x127`–`0x12C` for VWK501. We verified those
  and found the VWK503 equivalents at `0x15A`–`0x164` and `0x165`–`0x16A` by scanning the dumps (the sheet's
  VWK503 column is blank for these rows). The strings are ASCII, e.g. `1J0920846C` / `A4V08`, `1J0920927A` /
  `A4V03`, `3B0920809C` / `B5V03`, `3B0920849C` / `B5V04`. Eleven-character part numbers such as `1J0920846GX` and
  `3B0920806AX` also occur.
* **Display type:** the sheet's `0x1F5`/`0x222` high-nibble mapping (`1` no board computer, `2` board computer with
  clock, `4` half-FIS, `8` full-FIS) is confirmed by our data:

| Dump | `0x1F5`/`0x222` | MFA byte `0x39E`/`0x3D6` | Welcome field | Observed DDE behavior |
|---|---:|---:|---:|---|
| `analysis/test501.bin` | `0x81` | `0x32` | `0x02` | welcome + MFA brightness mods apply |
| `analysis/test503_golf.bin` | `0x41` | `0x22` | `0x00` | welcome skipped; MFA brightness mod applies |
| `analysis/test503_passat.bin` | `0x11` | `0xFF` | `0x00` | welcome + MFA brightness skipped |
| `3B0920849C`, `3B0920849B`, `1J0920846G` | `0x81` | `0x32` | `0x02` | welcome mod applies |

  The low nibble (`1` on all our examples) is the clock-display type on the small clock screen.
* **Vehicle type:** the sheet's examples (`Golf 00`, `Passat 01`, one Passat 846MM also `00`, `Passat W8 0A`,
  `Octavia 35`, `Seat Leon 24`, `Superb 3B`, `Sharan 07/29`, `Transporter 06 00`) agree with our `0x1F7`/`0x223`
  values (`test501 = 0x00`, `test503_passat`, `3B0920849C`, `3B0920829A = 0x01`). A `vehicle_type` community-map
  mod now sets this byte (`golf`, `passat`, `wagon`, `pickup`, etc.). The car image is displayed only on full-FIS, and
  the byte is also tied to K-value/lamp-failure coding and other functions; treat it as a vehicle-family setting, not
  just a cosmetic image.
* **`0x1E4` / `0x216` cross-check:** the sheet says the Passat 847E/849A value is `0xF7`; our `3B0920847E`
  (VWK501) contains `0xF7` at `0x1E4`, and our `3B0920849C` (VWK503) contains `0xF7` at its `0x216` equivalent. This
  is a useful confirmation that the sheet's bit-row examples are grounded in real clusters, but it is not a
  guarantee for every row.
* **CAN source `0x65`:** the sheet describes two independent bits: bit 0 = speed via CAN, bit 1 = coolant
  temperature via CAN, with `0x80` normal, `0x81` speed, `0x82` coolant and `0x83` both. The reference's
  speed-via-CAN checkbox toggles bit 0 while preserving bit 1, which agrees with the bit-field reading. Our test
  dumps contain `0x80` and `0x81`; no `0x82` or `0x83` was observed. The sheet's claim that a 3B0920849-type cluster
  uses `0x82` did **not** match our `3B0920849C`; treat that example as variant-specific or untested. The tool
  supports `0x83` as an inferred combined mode and marks it as not bench-verified.

**Where DDE labels and the community map differ (use caution)**

| Byte / bit | DDE option and verified byte effect | Community-map reading | Assessment |
|---|---|---|---|
| `0x1F5`/`0x222` | "Disable Black ice warning (for ColorMFA)": writes `0x11`; "enable": `0x81` (VWK501) / `0x41` (VWK503) | MFA/clock display type; `0x11` = no board computer, `0x41` = half-FIS, `0x81` = full-FIS | Display-type meaning is confirmed by our data. DDE's "black ice" option is ColorMFA-specific and can disable the MFA/clock on a normal cluster. Do not treat it as a harmless warning toggle. |
| `0x1E6`/`0x218` bit `0x20` | "Rear door warning": clears/sets bit `0x20` | driver's door + trunk open input (third entry, bit 5) | DDE byte effect verified; the human label is unconfirmed/conflicting. |
| `0x1EF`/`0x221` | "outside temperature source": writes whole bytes `0x01`/`0x08` | several bits: outside-temperature candidate (top five), rear doors, passenger door, headlight buzzer | DDE writes a whole byte; the sheet's bit labels are "probably" and not bench-verified. Use with caution. |
| `0x1EC`/`0x21E` bit `0x20` | "Multi-wheel with CAN-bus": sets/clears bit `0x20` | top four bits are the radio-clock input function | DDE byte effect verified; label conflict. |
| `0x1EB`/`0x21D` | "Disable G266": byte `0x2B` ↔ `0x0C` | bit 0 = oil temperature, bit 1 = oil level (other bits present) | DDE's byte-level value changes more bits than the two named sensor functions. |
| `0x1E5`/`0x217` bit `0x08` | "Gong manner": e.g. `0x2F` → `0x27` | the sheet's `0x1E5` row lists 120 km/h beep, outside-temperature G17, odometer zeroing, etc.; it does not label a gong manner at bit `0x08` | DDE also changes `0x143`/`0x185`; the new soft-coding decode identifies those as the country digit. The gong-manner mod may affect other coded functions. |
| `0x21A` bit `0x40` | VWK503 "seat belt Euro": sets bit `0x40` | the sheet's `0x21A` row does not describe a seat-belt bit | Sheet is incomplete; DDE byte effect verified. |
| `0x21B` bit `0x40` | VWK503 "current mileage top": sets bit `0x40` | the sheet describes `0x21B` as bulb monitoring | Sheet is incomplete or the bit has an additional function; DDE byte effect verified. |
| `0x1EA`/`0x21C` bit `0x80` | DDE "Petrol"/"Diesel" radio buttons (not implemented in our tool) | bit 7: 0 = petrol, 1 = diesel | Not verified by us. |
| `0x1ED`/`0x21F` high bits | DDE dash illumination preserves the high nibble; seat-belt mod sets/clears bit `0x40` | bit 7 (`0x80`) = gauges only after engine start (possibly W503), bit 6 (`0x40`) = US seat-belt warning | Low bits and `0x40` confirmed by DDE; `0x80` not DDE-tested. |
| `0x143`/`0x185` | DDE gong manner changes `0x143` (`0x01`→`0x06`) / `0x185` (`0x02`→`0x06`) | soft-coding bytes `0x141`–`0x144` / `0x183`–`0x186` | The new soft-coding decode identifies this as the country digit. DDE's gong-manner change is a country change 1 (ECE) → 6 (Saudi Arabia) plus the `0x1E5`/`0x217` gong byte. The new `country` mod changes only the country digit; it does not replicate the gong byte. |

**Soft coding, country and MFA language (now implemented)**

* **Soft-coding layout:** `0x140`/`0x182` repeats the last digit (both nibbles equal the speed-pulses digit);
  `0x141`–`0x144`/`0x183`–`0x186` are stored reversed and decode to equipment (0–99), country (0–9), service
  interval (0–9) and speed pulses (0–9). The 5-digit soft coding is equipment (two digits) + country + service +
  speed. Our dumps decode as: `test501` = `21112` (equipment 21, ECE, service 1, speed 2), `test503_golf` =
  `15230` (15, USA, 3, 0), `test503_passat` = `05115` (05, ECE, 1, 5) and the stock Passat 3B0920826 = `04125`
  (04, ECE, 2, 5). The repeat bytes `22`/`00`/`55`/`55` all match the last digit. `identify` decodes this; the
  `coding` mod and the Editor write the whole 5-digit code (equipment byte and low nibbles of the country, service
  and speed bytes) plus the repeat byte.
* **Country code (third soft-coding digit):** the [Graeme86 clusterprog page](http://www.graeme86.com/clusterprog/clusterprog.html)
  gives:

| Code | Region | Display/feature effect |
|---:|---|---|
| 1 | ECE | km, °C, 24 h clock, l/100 km, no key/door warning, default German |
| 2 | USA | miles, °F, 12 h clock, US mpg, key/door warning, default English |
| 3 | Canada | km, °C, 12 h clock, l/100 km, key/door warning, default English |
| 4 | GB | miles, °C, 24 h clock, Imperial mpg, no key/door warning, default English |
| 5 | Japan | km, °C, 24 h clock, km/l, no key/door warning |
| 6 | Saudi Arabia | km, °C, 24 h clock, l/100 km, key/door warning, 125 km/h speed warning |
| 7 | Australia | km, °C, 24 h clock, l/100 km, no key/door warning (RHD Rest-of-World) |

  The new `country` mod sets only this digit (name or raw 0–9). It changes units, clock, consumption, key/door
  warning and default language; it does not update the CAN module lists or other coded functions. It is not the
  same as the DDE gong-manner mod, which also changes `0x1E5`/`0x217`.
* **MFA language (adaptation channel 4):** the [Ross-Tech VW Golf 1K channel-4 table](https://wiki.ross-tech.com/wiki/index.php/VW_Golf_(1K)_Instrument_Cluster)
  gives 1 = German, 2 = English, 3 = French, 4 = Italian, 5 = Spanish, 6 = Portuguese, 7 = No Text, 8 = Czech.
  Our dumps corroborate the 1/2 values: `test501` = 1 (German), `test503_golf` and the stock Passat = 2
  (English), and the no-MFA `test503_passat` = 0. The new `mfa_language` mod sets 1–8 or a raw byte and refuses
  clusters without MFA/clock display. The mapping is standard VW, not bench-verified on VWK501/VWK503.

**Additional map information not fully implemented in our tool**

* **Fuel consumption/fuel-level calibration:** the fuel-gauge shift at `0x146` / `0x188` is now decoded and
  editable (section 3.7); the fuel-consumption factor at `0x145` / `0x187` remains unmapped.
* **`0x1E4` / `0x216` (vehicle/equipment bits):** the sheet describes ABS-via-analog, bulb-failure and
  handbrake-input function bits; our 847E (VWK501) and 849C (VWK503) dumps contain `0xF7`. Our tool now offers
  the user-supplied `passat_cluster_in_golf` fit action that writes `0x63` to this byte; it does not decode the
  individual bits. The Golf reference dumps (`test501`, `test503_golf`) already contain `0x63`.
* **Sensor/input quirks:** `0x1F8` (oil-level sensor bits, VWK501); an unknown sensor/voltage calibration at
  `0x1D7` (VWK501) / `0x209` (VWK503); temperature/coolant-level/washer-level inputs at `0x209`–`0x20B`
  (VWK501) / `0x241`–`0x243` (VWK503); comfort-CAN error suppression at `0x1DA`/`0x20C`.
* **Oil-pressure buzzer:** threshold `0x148`–`0x149` / `0x18A`–`0x18B`, duplicated at `0x14A`–`0x14B` /
  `0x18C`–`0x18D`.
* **Buzzer values:** the four bytes at `0x1D2`–`0x1D5` / `0x204`–`0x207` (beep frequency, chime frequency,
  beep volume, chime volume) are decoded and editable; any additional gong option table is not mapped.
* **Seat-belt Euro-NCAP thresholds:** `0x183`/`0x184` (VWK501) and `0x1C5`/`0x1C6` (VWK503).
* **Service-record extras:** the main service fields at `0x15E`–`0x16F` / `0x1A0`–`0x1B1` are decoded and editable
  in section 3.7; the two unknown words at `+0x06`/`+0x08` and the service code byte are still unresolved.
  **CAN gateway:** `0x130`–`0x13B` (VWK501;
  the sheet's VWK503 equivalent is not filled in); **engine-ECU binding:** the immo-key/adaptation bytes
  `0x72`–`0x89`.
* **CAN module lists:** `0x174`–`0x175` / `0x1B6`–`0x1B7` (powertrain) and `0x176`–`0x17B` / `0x1B8`–`0x1BD`
  (comfort); the sheet says these are auto-coded when the coding changes.
* **Possible cruise checksum:** the color sheet notes `0x438`–`0x439` (VWK501 column) may be a checksum that
  changed when the cruise mod was enabled on a 7M3920840N cluster. Our cruise-mod implementation changes only
  `0x1EE`/`0x220` bit `0x10`; treat this as a variant-specific open question.
* **Warning thresholds:** the refuel warning at `0x1FC`–`0x1FF`/`0x234`–`0x237` and the coolant overheat
  thresholds at `0x20C`–`0x20F`/`0x244`–`0x247` are decoded and editable (section 3.7). The black-ice warning
  temperatures at `0x200`–`0x203`/`0x238`–`0x23B` remain unmapped.
* **Calibration maps:** the speed/RPM maps and stepper curves (`0x220`–`0x24F` / `0x258`–`0x287`), the
  eight-point fuel curve (`0x280`–`0x29F` / `0x2B8`–`0x2D7`) and the six-point coolant curve
  (`0x2D4`–`0x2EB` / `0x30C`–`0x323`) are decoded and editable (section 3.7). The intermediate ranges
  `0x250`–`0x27F` / `0x288`–`0x2B7` and the extra needle maps at `0x43C`–`0x46B` (VWK501 column) remain
  unresolved.
* **Screen-related data ranges:** `0x35E`–`0x395`, `0x404`–`0x42D`, `0x486`–`0x4B0` (VWK501 column), plus
  `0x3BC` (possibly main-screen brightness, VWK501 only, untested). The sheet describes the ranges as "related to
  screen data / function set; on no-screen clusters they are 00". The color tab also lists `0x31E`–`0x35D` with no
  description. These are potential future targets for the LCD goal, but their meaning is not established.
* **Radio code / cluster ID:** `0x398`–`0x399` in the sheet (VWK501 column; our VWK503 cluster ID is at `0x3CC`)
  = our Cluster ID field.

**Warnings from the sheet**

* `0x1E0`–`0x1E1` / `0x212`–`0x213`: zeroing these disables **all warning lamps and gauge needles** (including the
  actuator test) and increases communication dropouts. Do not zero them.
* `0x204`–`0x205` / `0x23C`–`0x23D`: the sheet says zeroing these also disables all warning lamps and gauge needles.
* `0x1E7`/`0x219`: the sheet says one bit makes the coding number disappear, blocks the engine and reports a
  faulty cluster control unit. If the rows are MSB-first, that bit is `0x08`. Do not set it.
* The sheet reports one VWK501 cluster where changing `0x218` affected sleep current (about 2 mA → 100 mA); a
  missing 1.2 kΩ resistor fixed it. Treat this as a hardware/variant note, not a general rule.
* The color and B/W tabs disagree on the description of the `0x250`–`0x2D3` calibration maps (color: fuel level /
  coolant temperature; B/W: gauge needles). This is another unresolved sheet discrepancy.
* The "Сравнительная карта" tab is broken; the sheet is community-maintained and not 100% tested. The "probably"
  entries and the label conflicts above need bench verification.

**What still needs bench verification**

* The community-map/standard display mods: `display_type`, `clock`, `can_source`, `vehicle_type` (community map)
  and `mfa_language`, `country` (standard VW adaptation-channel-4/country tables with addresses from the sheet).
  They are not DDE- or bench-verified on VWK501/VWK503.
* The user-supplied `passat_cluster_in_golf` fit fix (write `0x63` to `0x1E4`/`0x216`). It matches the Golf
  reference dumps, but the resulting combination of vehicle/equipment bits has not been bench-verified across all
  Passat cluster variants.
* The DDE-label conflicts listed above, especially DDE's "black ice" toggle (display type) and the gong-manner
  soft-coding side effect.
* The exact bit assignments in the rows where the sheet's placeholders are ambiguous, and the "probably" entries.
* The CAN-source example values (our test dumps are all `0x80`; the sheet's `0x82` example did not match our
  `3B0920849C`).
* The `0x1E4`/`0x216` example matched our 847E/849C dumps, which is encouraging, but it does not validate every
  row.

---

## 5. Controlling the small LCDs / going further

### 5.1 Hardware (from published sources)

* The main board is powered by a **Micronas CDC16xxF-E**, a 65C816-based automotive controller with 6 KB RAM,
  more than 128 KB ROM and bank switching. The family datasheet lists an integrated **LCD driver** on its
  Universal Ports: up to 48 segment lines / 192 segments, with the U-port registers holding segment data. This is
  the likely driver for the small segment LCDs (inference; not measured on the board here).
* The cluster also has a small daughterboard for the LCD. The central FIS/MFA is an **88×64 graphic LCD module
  based on the SED1560TOB (D1560TOB) controller**, per VW/Audi VDO LCD-module listings. The `vwcluster` README
  notes the main board and the LCD daughterboard. Some clusters have a NEC display controller; kw1281test has
  NEC ROM/RAM read/write commands, so the exact display-controller topology can vary.
* The EEPROM controls backlight levels and layout/feature flags, not the glass content.

### 5.2 What the dumps can and cannot do

Possible from the supplied dumps/tool:

* Set clock/odometer backlight brightness and Auto mode.
* Set gauge scale and needle backlight brightness.
* Set the "displays/gauges/needles" illumination mask.
* Set the MFA/clock display type (full/half/clock/no board computer) and the digital-clock enable bit
  (community-map fields; not DDE/bench verified).
* Set VWK503 seat-belt style and the "current mileage at top of odometer" style.
* Set the FullFIS welcome message and MFA brightness.
* Set the MFA language (standard VW channel-4 values 1=German..8=Czech) and the soft-coding country (ECE/USA/
  Canada/GB/Japan/Saudi Arabia/Australia), which controls units, clock, consumption, key/door warning and default
  language. Decode the soft-coding equipment/service-interval/speed-pulse fields.
* Set the vehicle type/car-image byte (`vehicle_type`; the car image is full-FIS only, and the byte also affects
  K-value/lamp-failure coding).
* Set display-related feature flags (DTE, average fuel, outside-temp source, etc.).
* Decode the ASCII panel number/VDO version, vehicle type, soft coding and MFA language; set the CAN source
  (community map).
* Set the immobilizer message-off flag (cosmetic for the LED).

Not possible from the dumps alone:

* Writing arbitrary digits/segments to the small LCDs.
* Driving the LCD independently of the firmware.
* Changing the LED logic at firmware level.
* Adding custom text/icons to the FIS (the central FIS is also firmware-driven; the EEPROM contains no custom text).

### 5.3 Firmware dump plan

The next real step is a ROM dump from the main MCU (and the display controller if present). The `vwcluster`
README has the KW1281 procedure (adapt COM port and baud rate):

```text
kw1281test.exe COM4 10400 17 ReadSoftwareVersion
kw1281test.exe COM4 10400 17 DumpMem 0 0x2000
kw1281test.exe COM4 10400 17 DumpMem 0x02000 0x6000
kw1281test.exe COM4 10400 17 DumpMem 0x18000 0x8000
kw1281test.exe COM4 10400 17 DumpMem 0x28000 0x8000
kw1281test.exe COM4 10400 17 DumpMem 0x38000 0x8000
kw1281test.exe COM4 10400 17 DumpMem 0x48000 0x8000
kw1281test.exe COM4 10400 17 DumpMem 0x58000 0x8000
```

The README concatenates `cluster_mem_0x002000.bin` with the five bank files into `cluster_rom.bin` for a
SourceGen project. kw1281test handles the seed/key unlock; its `Cluster/VdoCluster.cs` and `VdoKeyFinder.cs` list
the VWK501/VWK503 seed tables and unlock codes. Keep the exact dump files and software version (`ReadSoftwareVersion`)
with the image: per `PatchModule.md`, the patch-header H4/H5 bytes (the ROM ID) must match the last two bytes of the
0x2100 block. The `ReadSoftwareVersion` text is generated from the VDO custom `$84` block by
`VdoCluster.SoftwareVersionToString` and can
differ from those two ROM-ID bytes: for example, VWK503MH SW 09.00 uses ROM ID `00AE`, and VWK501MH SW 01.10 uses ROM
ID `10A4`. The repo's `RomVersion.md` calls the 0x2100 block the ROM version; record both the `ReadSoftwareVersion`
text and the raw 0x2100 bytes (`romrefs` prints the latter) and compare them against the patch header when the ROM is
available. For NEC/FIS variants also check kw1281test's NEC dump commands (`VdoUpperBankDumper.cs`,
`NecUpperBankDumper.cs`).

The VDO implementation (`Cluster/VdoCluster.cs`) exposes `DumpMem` as custom command `0x86` with a 24-bit address;
that is the command behind the bank recipe above. The latest kw1281test also lists generic `DumpRom`/`DumpRam`
commands; for these VDO clusters the vwcluster recipe uses `DumpMem`.

**Physical vs mapped ROM addresses.** The patch-module data block stores **physical** ROM addresses; the `DumpMem`
bank files are at **mapped** addresses. The README's DumpMem bank sequence gives this mapping (the upstream
`PatchModule.md` table's last rows appear to contain typos and omit the `0x28000` row; the corrected table below is
consistent with all six dump commands):

| Physical range | Mapped range |
|---|---|
| `0x00000`–`0x07FFF` | `0x00000`–`0x07FFF` (bank 0; only `0x02000`–`0x07FFF` is ROM) |
| `0x08000`–`0x0FFFF` | `0x18000`–`0x1FFFF` |
| `0x10000`–`0x17FFF` | `0x28000`–`0x2FFFF` |
| `0x18000`–`0x1FFFF` | `0x38000`–`0x3FFFF` |
| `0x20000`–`0x27FFF` | `0x48000`–`0x4FFFF` |
| `0x28000`–`0x2FFFF` | `0x58000`–`0x5FFFF` |

For example, physical `0x016686` maps to `0x2E686`, physical `0x01452A` to `0x2C52A`, and physical `0x005749` to
itself. The tool's `romaddr` command translates both directions and reports bank/offset:

```text
python tools/vwcluster_tool.py romaddr 0x16686          # auto mode; shows both directions where valid
python tools/vwcluster_tool.py romaddr --mode mapped 0x2E686
```

The same mapping applies to the physical addresses in the 3.6.1–3.6.3 patch tables. The mapping is derived from the
README's bank sequence; it should be checked against the ROM once the dump is available.

Once the ROM is available, `romrefs` searches the concatenated `cluster_rom.bin` for 16-bit little-endian references
to the known immo/cluster RAM addresses (keys `0x0100`, immo key `0x0140`, key count/status `0x15A6`, immo ID
`0x15BE`, etc.) and prints mapped/physical addresses plus surrounding bytes. Use `--addr` to restrict; the hits are
candidates, so disassemble around them:

```text
python tools/vwcluster_tool.py romrefs cluster_rom.bin
python tools/vwcluster_tool.py romrefs cluster_rom.bin --addr 0x15A6 --addr 0x15BE
```

The repository's [`EEPROM.md`](vwcluster-main/vwcluster-main/EEPROM.md) also gives the EEPROM-to-RAM load map for
**VWK501MH 01.10**: keys at `0x0100`, immo key at `0x0140`, key count/status at `0x15A6`–`0x15AB`, immo ID at
`0x15BE`, and the patch code at `0x0E7C`. These are the starting addresses for finding the immo/LED logic in the
ROM; the VWK503 load addresses should be confirmed against its ROM.

[`SeedKey.md`](vwcluster-main/vwcluster-main/SeedKey.md) lists **VWK503MH-09.00** (part `1J0920927`) with seed table
`$01/$00` and "Always Allowed" for access-level changes. [`Logins.md`](vwcluster-main/vwcluster-main/Logins.md) says
the factory login **50315** allows RAM reads/writes and EEPROM reads/writes outside protected regions. That is a
direct experimental path for testing a suspected LED output port with kw1281test before writing a permanent patch.

The repo's [`NeedleSweep`](vwcluster-main/vwcluster-main/NeedleSweep/ReadMe.md) folder contains these local patch
blocks (all parse cleanly with our standalone patch validator; none is an immobilizer-LED patch):

| File | ROM ID | Block size | Load address |
|---|---|---:|---:|
| [`NeedleSweep-KB5M07HH-09.00.bin`](vwcluster-main/vwcluster-main/NeedleSweep/NeedleSweep-KB5M07HH-09.00.bin) | `008F` | 182 | `0x4F6` |
| [`NeedleSweep-VSQX01LM-01.00.bin`](vwcluster-main/vwcluster-main/NeedleSweep/NeedleSweep-VSQX01LM-01.00.bin) | `00CD` | 178 | `0x552` |
| [`NeedleSweep-VWK501MH-00.88.bin`](vwcluster-main/vwcluster-main/NeedleSweep/NeedleSweep-VWK501MH-00.88.bin) | `88A3` | 178 | `0x4F4` |
| [`NeedleSweep-VWK502MH-09.00.bin`](vwcluster-main/vwcluster-main/NeedleSweep/NeedleSweep-VWK502MH-09.00.bin) | `00AD` | 178 | `0x4F4` |
| [`NeedleSweep-VWK503LL-09.00.bin`](vwcluster-main/vwcluster-main/NeedleSweep/NeedleSweep-VWK503LL-09.00.bin) | `00B1` | 222 | `0x4F6` |

The 00AE VWK503MH patch is not local; the repo links to Graeme's page (sections 3.6.1/3.6.2). These files are gauge
needle/LED sweeps and are examples of the patch format, not the immobilizer LED.

A public-source search (section 2.3.1) did not find a main ROM image. The ROM is still the blocker for the firmware
LED patch. In the meantime, the `ramdiff` command (section 6.1) compares two 8 KB RAM/register dumps. Capture one
with the LED flashing and one with it off (or compare a lamp-test dump with a normal one) and send both; the tool
annotates the known VWK501MH 01.10 RAM map and highlights changes in the `0x1800`–`0x1FFF` register/port area. For
the LCD goal, the same command can compare RAM/register images with different display states to locate the
segment/U-port buffers once a cluster is available.

A later targeted search found the Drive2 VDO-firmware collection by VampireLo. It lists an adapted main firmware
for the same `3B0920826 VDO V01` cluster (item 19, based on a `1J0920826B VDO V20`) and VWK503 examples (item 3,
`1J0920927A VDO V03`). The direct links have been removed; the author says to ask in the comments and shares the
dumps for a small fee. This is a possible main-ROM source without a physical cluster, but the files are adapted for
other cars and would still need verification against the target ROM ID. A used 3B0920826 cluster (around €30–60 on
European marketplaces) is another route, and would also enable bench tests.

What to do with the ROM:

1. Load the concatenated ROM in a 65C816/6502 disassembler (SourceGen is the one referenced by the `vwcluster`
   project). Use the mapped addresses; translate the physical patch hooks with `romaddr` (for example, physical
   `0x016686` is mapped `0x2E686`).
2. Find the LCD refresh / segment-buffer code and the I/O writes to the MCU's U-port/LCD registers; separate the
   small segment LCD path from the central FIS module path.
3. For the LED: use the RAM map (key count/status at `0x15A6`–`0x15AB`, immo ID at `0x15BE`, immo key at `0x0140`)
   to find where the immobilizer state is read and where the lamp output is written. `romrefs` lists candidate
   references; disassemble around them. A one-byte branch/constant patch or a hook may be enough.
4. Put the patch into the EEPROM memory-patch module (section 3.6), or use the factory login 50315 / kw1281test RAM
   writes to test a suspected LED port first. The factory patches and the repo's NeedleSweep patches prove the
   mechanism runs at boot.

### 5.4 Firmware patch / EEPROM patch module route

The EEPROM patch module gives up to roughly 6–10 ROM byte replacements plus a 6502 code block. It is already used
by VW factory patches and by community needle-sweep/gauge-LED patches. A custom patch for the LED or the LCD would:

* patch the LED/LCD-related ROM instruction(s), or
* redirect a routine into the 6502 code block, which then writes the desired RAM/LCD register values.

The published VWK503MH 00AE needle-sweep patch (section 3.6.1) and the hayperek Led FullSweep patch (section 3.6.2)
are concrete proofs of the larger-code route: they replace the factory patch with a 452-byte block (6 ROM patches,
420-byte code) and a 380-byte block (5 ROM patches, 352-byte code), respectively. The hayperek VW501MH
`92A3`/`00A4`/`10A4` full-sweep variants (section 3.6.3) extend the same mechanism to the VWK501 family. All are
byte-identical to DDE resources. The `vwcluster-main` repo's `NeedleSweep` folder adds five local patch examples for ROM IDs `008F`,
`00CD`, `88A3`, `00AD` and `00B1` (section 5.3), plus links to the 00AE patches. The same mechanism should be able
to carry an LED-off or LCD-control patch, but the ROM addresses and the original LED/LCD logic still have to be
identified.

This is the most promising no-desoldering route, but it requires the ROM to choose the target addresses. Without
ROM there is no way to locate the LED output or the LCD segment-buffer code safely.

### 5.5 Direct LCD-control experiments (optional, needs hardware)

The main MCU's custom K-line command `0x87` writes 1–16 bytes to its 16-bit address space (kw1281test
`VdoCluster.CustomWriteMemory`). The U-port/LCD registers are memory-mapped. In principle you could:

1. read the CDC16xxF-E user manual for the U-port/LCD register map and initialise/set the segment data;
2. write the registers through custom K-line RAM writes and observe which LCD segments light;
3. determine the COM/SEG mapping by walking the bits.

This is an experimental path: the firmware may overwrite the registers on its next refresh, and the exact U-port
layout for the VDO board is not in the supplied data. The desktop `CDC16xxF-E` datasheet is the place to start;
the 88×64 FIS module is a separate SED1560 controller. It does not replace the firmware-analysis route for
persistent custom content.

---

## 6. The tool

Location: **[`tools/vwcluster_tool.py`](tools/vwcluster_tool.py)**. Python 3, no third-party packages.
The release build is the single-file dark GUI `dist\VWClusterTool.exe`; see [`BUILD.md`](BUILD.md). The
console CLI and optional staged Apply-tab GUI remain in the source tree for testing and development, but
are not packaged. The GUI wraps this engine and adds the direct Editor, curve dialogs and quick-mod
palette described in section 3.8.

### 6.1 Usage

```text
python tools/vwcluster_tool.py identify dump.bin
python tools/vwcluster_tool.py mods
python tools/vwcluster_tool.py apply in.bin out.bin --mod immo_msg_off
python tools/vwcluster_tool.py apply in.bin out.bin --mod new_mode
python tools/vwcluster_tool.py apply in.bin out.bin --mod brightness_clock=5 --mod dash_illum=7
python tools/vwcluster_tool.py apply in.bin out.bin --mod current_mileage=on --mod seat_belt=us
python tools/vwcluster_tool.py apply in.bin out.bin --mod display_type=full:1 --mod clock=on   # community-map fields
python tools/vwcluster_tool.py apply in.bin out.bin --mod mfa_language=en
python tools/vwcluster_tool.py apply in.bin out.bin --mod country=usa
python tools/vwcluster_tool.py apply in.bin out.bin --mod vehicle_type=wagon
python tools/vwcluster_tool.py apply in.bin out.bin --mod needle_sweep                          # standard sweep, selected by family/ROM
python tools/vwcluster_tool.py apply in.bin out.bin --mod full_sweep                           # LED FullSweep, selected by family/ROM
python tools/vwcluster_tool.py apply in.bin out.bin --mod led_sweep                            # LED sweep, selected by family/ROM
python tools/vwcluster_tool.py apply in.bin out.bin --mod full_sweep_501                       # legacy VW501 alias; 92A3/00A4/10A4
python tools/vwcluster_tool.py apply-patch in.bin out.bin --hex patch.hex [--expect-rom 00AE]
python tools/vwcluster_tool.py apply in.bin out.bin --set-byte 0x21B=0xE8 --fix-checksum
python tools/vwcluster_tool.py clone original.bin replacement.bin out.bin --immo-only
python tools/vwcluster_tool.py clone original.bin replacement.bin out.bin
python tools/vwcluster_tool.py checksum dump.bin [--fix out.bin]
python tools/vwcluster_tool.py patchinfo dump.bin
python tools/vwcluster_tool.py ramdiff led_flashing_ram.bin led_off_ram.bin
python tools/vwcluster_tool.py romaddr 0x16686 [--mode physical|mapped]
python tools/vwcluster_tool.py romrefs cluster_rom.bin [--addr 0x15A6]
```

The tool writes exactly the output path you give it. It never modifies the input.

Mods implemented (DDE-verified, `[community map]`, `[community/standard]` and `[published patch]` groups):

* `immo_msg_off` — DDE message/beep flag (does not affect LED).
* `new_mode` — set status 04 "New mode"; sets the odometer to 0 km, clears the stored key data, VIN copies,
  WFS ID/key, immobilizer ID and SKC, and sets mode bytes `0x000-0x01E`. Destructive; back up first and not
  bench-verified.
* `passat_cluster_in_golf` — user-supplied fit fix: set the vehicle/equipment byte at `0x1E4` (VWK501) or
  `0x216` (VWK503) to `0x63` when installing a Passat cluster in a Golf. Community-reported and not
  bench-verified; the tool disables the action when the byte is already `0x63`.
* `welcome=on|off`
* `dash_illum=0..7`
* `brightness_clock`, `brightness_scales`, `brightness_needles` = `0..9` or `auto`
* `mfa_brightness=0..10`
* `dte`, `avg_fuel`, `g266`, `multiwheel`, `rear_door`, `cruise`, `blackice`, `gong_manner`
* `outside_temp=0x01|0x08`
* `current_mileage=on|off` (VWK503)
* `seat_belt=basic|us|euro` (VWK503)
* `needle_sweep` — family/ROM-selected standard needle sweep (speedometer + RPM). VWK501 ROM IDs
  `88A3`/`90A3`/`92A3`/`00A4`/`10A4`/`00A7`; VWK503 ROM IDs `00AB`/`00AE`. Overwrites the factory patch; requires
  an existing valid matching factory patch and a Midline/Highline display. Not bench-verified; back up the EEPROM.
  See sections 3.6.1 and 3.6.4.
* `full_sweep` — family/ROM-selected LED FullSweep (all gauge needles). VWK501 ROM IDs
  `92A3`/`00A4`/`10A4`/`00A7`/`88A6`; VWK503 ROM IDs `00AE`/`00B9`. Overwrites the factory patch; requires an
  existing valid matching factory patch and a Midline/Highline display. Not bench-verified; back up the EEPROM.
  See sections 3.6.2 and 3.6.4.
* `led_sweep` — family/ROM-selected LED sweep (speedometer/RPM needles and gauge LEDs; no fuel or coolant
  needle sweep). VWK501 ROM IDs `92A3`/`00A4`/`10A4`; VWK503 ROM ID `00AE`. Requires a matching factory patch
  and a Midline/Highline display. Available in the GUI sweep buttons and from the CLI. See section 3.6.4.
* `full_sweep_501` — legacy VWK501-only alias for the `92A3`/`00A4`/`10A4` Led FullSweep blocks. It overwrites the
  factory patch at `0x4F4` with a 370/386-byte block (5 ROM patches each) and requires a matching factory patch
  plus a Midline/Highline display. Not bench-verified; back up the EEPROM. A Golf4.de user reports the VW501MH LED
  sweep suppresses the central warning-lamp test above the MFA at ignition-on (section 3.6.3); verify before use.
* `display_type=none|clock|half|full[:clockN]|0xNN` — **[community map]** MFA/clock display type; `0x11` = no
  board computer, `0x41` = half-FIS, `0x81` = full-FIS. Not DDE/bench verified.
* `clock=on|off` — **[community map]** digital-clock screen enable bit (`0x02` at `0x1E6`/`0x218`). Not DDE/bench
  verified.
* `can_source=0x80|0x81|0x82|0x83` — **[community map]** `0x65` is a two-bit selector: bit 0 = speed via CAN,
  bit 1 = coolant temperature via CAN; `0x80` normal, `0x81` speed, `0x82` coolant, `0x83` both. The GUI offers
  these four values in a dropdown. Not DDE/bench verified; speed via CAN may disable cruise control.
* `mfa_language=de|en|fr|it|es|pt|notext|cs|0xNN` — **[community/standard]** adaptation-channel-4 MFA language
  byte at `0x147`/`0x189`. Standard VW values 1=German..8=Czech; raw 0xNN accepted. Requires MFA/clock, half-FIS or
  full-FIS display; refused on no-MFA clusters. Not bench-verified on VWK501/VWK503.
* `country=ece|usa|canada|gb|japan|saudi|australia|<digit>` — **[community/standard]** soft-coding country digit at
  `0x143`/`0x185`. Changes display units, clock, consumption, key/door warning and default language; it does not
  update CAN module lists or the DDE gong byte. Not bench-verified on VWK501/VWK503.
* `vehicle_type=golf|passat|passat_w8|sharan|transporter|seat_leon|octavia|superb|wagon|pickup|ford_galaxy|0xNN` —
  **[community map]** `0x1F7`/`0x223`. The car image is full-FIS only; the byte is also tied to K-value/lamp-failure
  coding. Not DDE/bench verified.

The `ramdiff` command compares two full `DumpMem 0 0x2000` images. It annotates the known VWK501MH 01.10 RAM fields
(Keys, ImmoKey, KeyCount/ImmoStatus, ImmoId, SKC, VIN1/VIN2, odometer checksum and GWLogin) and separately lists
changes in the `0x1800`–`0x1FFF` register area, the likely U-port/output-latch region. Single-bit changes are marked;
identical files report no differences; `--max 0` shows all changed bytes and `--base ADDR` sets the address of byte 0.
The register-space annotation is a hypothesis (the RAM map is VWK501MH 01.10; confirm the VWK503 addresses and the
actual port map); section 5.3 has the dump commands.

The `romaddr` command translates the physical ROM addresses used by the patch-module data block to/from the mapped
addresses used by the `DumpMem` bank files. It reports the bank and offset and accepts `--mode physical` or
`--mode mapped` to suppress the other interpretation. The mapping table and the upstream-table caveat are in section
5.3.

The `romrefs` command expects a concatenated `cluster_rom.bin` (bank-0 0x6000 + 2–5 bank files of 0x8000). It prints
the 10-byte block at mapped `0x2100`, version-string markers and 16-bit little-endian references to the known
immo/cluster RAM addresses (or `--addr` choices), with mapped/physical addresses and context. It accepts 3–6 banks; the
README's DumpMem commands produce 4–6. Hits are candidates, not proof; disassemble around them.

The generic `apply-patch` command applies a standalone hex patch file after validating its H0 checksum, trailer and
ROM ID; if the target has no existing patch it requires `--expect-rom XXXX` (from the sticker/known ROM ID). It is
the manual route for the other DDE/published patch variants. The `identify` output includes the immo diagnosis,
patch-block summary, brightness/Auto state, dash illumination, welcome/MFA state and all the feature flags. It also
reports the K-value checksum, the **panel number / VDO software version** (ASCII in the dump), the display/clock
type, vehicle type, CAN source, the decoded soft coding (equipment/country/service interval/speed pulses) and the
MFA language name (standard VW adaptation-channel-4 table, with the community-map address). It also prints dump
identity (model/software/VDO version), all eight key slots, the 18-byte service interval record, K-value, the
speed/RPM/fuel/coolant calibration curves, warning sounds and modification bits, and the derived gauge scales. It
flags the published sweep503mh and hayperek Led FullSweep patches when their 452/380/386/370-byte blocks match.

The GUI (same executable wrapper) opens on an **Editor** tab with direct fields for identity, service, warnings,
fuel/coolant, gauge curves and modification bits; changes are validated and checksum-corrected in the working
copy before a separate output is saved. Selecting a source dump with Browse loads it immediately; there is no
separate Load button (Enter in the Source dump field or Reload re-reads the current path). The Coding / MFA card
edits display type, vehicle type and CAN source through validated dropdowns, and disables MFA language when the
display has no board computer/FIS. The Editor tab also contains a **Quick mods** card whose palette uses the
same readiness probes; choosing a mod applies it immediately to the working copy, with pending field edits
committed first. Value mods use their chooser; action buttons and sweep patches ask for confirmation. The
**Actions** group includes Passat cluster in Golf and **Set New mode (status 4)**; the latter shows a destructive
warning before clearing the adaptation data and setting the odometer to 0 km. The **Gauge
curves** card also exposes the observed 220/260/280/290 km/h speed scales and 5,500/7,000/7,500 rpm tach scales as
immediate dropdowns; selecting one proportionally rescales that calibration axis and leaves the stepper geometry
unchanged. The release is Editor-only. A second
**Overview** tab presents all decoded fields in grouped cards and includes a raw 2048-byte **Hex view**. After
Analyze, its **Print info to txt** button writes the same decoded cards to a UTF-8 text file beside the source
dump, using the dump's base name with a `.txt` extension; it asks before overwriting. Every palette button is
preflighted against the loaded image; disabled buttons are listed with a short reason, not only the sweep
actions. The **Text output** tab
uses its own **Available mods** and **Output** sub-tabs; the shared bottom Output panel is hidden on that tab.
**Show available mods** fills the inner Available mods pane, and Identify results are mirrored into the inner Output
pane; the console retains the full identify log. The shared bottom Output panel is also hidden on the **Editor** tab;
Editor action messages remain in the status bar and are mirrored into the inner Output sub-tab.

### 6.2 Verified behavior

* **48/48 DDE-verified mod cases** (forward and reverse transitions, both families) match DashDumpEdit v3.1.1
  byte-for-byte. The verification script is [`analysis/verify_tool.py`](analysis/verify_tool.py); the reference
  outputs are in `analysis/work/...` and were produced by driving DDE through its Win32 UI.
* **Community-map implementation tests:** the three original community-map mods (`display_type`, `clock`,
  `can_source`) produce the bytes stated by the sheet at its addresses/bits, and the new decoders read the expected
  strings/nibbles. The test script is [`analysis/verify_community_mods.py`](analysis/verify_community_mods.py);
  **18/18 checks pass**. These tests verify our implementation, not the sheet's hardware semantics; the fields
  remain DDE/bench-unverified.
* **Display-language/country/vehicle tests:** `mfa_language`, `country` and `vehicle_type` mods, the MFA-language
  decoder, the soft-coding decoder and the Passat-cluster-in-Golf fit fix are tested in
  [`analysis/verify_display_mods.py`](analysis/verify_display_mods.py); **29/29 checks pass**. The MFA-language and country values use standard VW tables (Ross-Tech / Graeme86) and match
  our test dumps (1=German/ECE, 2=English/USA); they are not bench-verified on VWK501/VWK503.
* **New mode tests:** the status-04 reset, odometer-to-0, key/VIN/immo/SKC clearing, mode bytes and idempotence
  are tested on both families in [`analysis/verify_new_mode.py`](analysis/verify_new_mode.py); **25/25 checks
  pass**. The reset is not bench-verified on hardware.
* **Overview data tests:** key-slot layout, the 18-byte service interval record for both families, dump identity,
  derived gauge scales, the complete overview structure, the overview text export, the identify text and all exposed
  speed/tach scale rescalings are tested in [`analysis/verify_overview.py`](analysis/verify_overview.py);
  **50/50 checks pass**. The
  scales are derived from the last speed/RPM calibration point and round to the nearest 10 km/h or 500 rpm; they are
  not bench-verified on hardware. The expected values for 3B0920807A are 260 km/h and 5,500 rpm.
* **Editor field tests:** the service/threshold, warning-sound, fuel/coolant curve and modification-bit decoders,
  all corresponding setters, service reset and setter round-trips are tested in
  [`analysis/verify_layout_fields.py`](analysis/verify_layout_fields.py); **33/33 checks pass**. The complete
  verification suite is **370/370 checks across 14 scripts**. The round-trip is byte-identical on a VWK501 and a
  VWK503 dump.
* **Preview, conflict and probing tests:** non-writing apply previews, per-step byte diffs, overlapping-write
  detection, checksum previews, malformed set-byte rejection, strict CAN-source/outside-temperature validation and
  the mod probes used for palette gating are tested in
  [`analysis/verify_preview.py`](analysis/verify_preview.py); **22/22 checks pass**.
* **Family/ROM-selected sweep variants:** the standard, LED sweep and FullSweep maps, the availability helper,
  VWK501 10A4/92A3, a synthetic VWK501 88A6 FIS target, VWK503 00AE, the 5703 invalid-patch case, the 00B1
  unsupported-ROM case, the LED-sweep refusal paths, the 501 LED-sweep/FullSweep coverage and the 748-byte 88A6
  FullSweep range are tested in [`analysis/verify_sweep_variants.py`](analysis/verify_sweep_variants.py);
  **36/36 checks pass**.
* **Published needle-sweep patch:** the 452-byte Graeme/Bodie 00AE block validates
  ([`analysis/verify_sweep_patch.py`](analysis/verify_sweep_patch.py); **18/18 checks pass**). The embedded block equals the Graeme hex file and
  DDE resources `STR50`/`STR54` (first 452 bytes; `STR54` has 100 bytes of FF padding). It applies to the Midline
  `test503_golf` and Highline `3B0920849C` dumps; `needle_sweep` refuses unsupported ROM IDs (for example VWK503
  00B1), a Lowline/no-display cluster, a target with no existing factory patch and `=off`. The VWK501 10A4/92A3
  standard blocks are covered by the sweep-variant suite. The general `apply-patch` path accepts a no-patch target
  only with `--expect-rom 00AE`. This is patch-format and resource identity, not a bench test and not a DDE UI
  automation run.
* **Published full-sweep patch:** the 380-byte hayperek Led FullSweep block validates
  ([`analysis/verify_full_sweep_patch.py`](analysis/verify_full_sweep_patch.py); **19/19 checks pass**). It is
  byte-identical to DDE `STR52` and the first 380 bytes of `STR57` (`STR57` has 172 bytes of FF padding). It applies
  to the Midline `test503_golf` and Highline `3B0920849C` dumps; `full_sweep` refuses unsupported ROM IDs (for
  example VWK503 00B1), a Lowline/no-display cluster, a target with no existing factory patch and `=off`. The
  VWK501 10A4/92A3 FullSweep blocks are covered by the sweep-variant suite. The code contains the author
  markers `[patch\x00by]` and `[hayperek]`. This is patch-format and resource identity, not a bench test. The page
  publishes the patch under LGPL v3 and credits hayperek and Bodie.
* **Published VW501MH full-sweep patches:** the three hayperek blocks (386/370/386 bytes; ROM IDs `92A3`/`00A4`/`10A4`)
  validate ([`analysis/verify_full_sweep_501_patch.py`](analysis/verify_full_sweep_501_patch.py); **30/30 checks
  pass**). The `92A3` and `10A4` blocks are the starts of DDE `STR29`/`STR30`; `00A4` equals `STR11` and is the start
  of `STR26`. All use five ROM-patch records with the `0x7F` superset trailer. They apply to the 10A4 and 92A3 base
  dumps; the 00A4 variant is tested on a synthetic 00A4 target. `full_sweep_501` refuses VWK503, unsupported ROM IDs
  (`88A6`), Lowline/no-display, a target with no existing factory patch and `=off`. The code contains the same
  `[patch\x00by]`/`[hayperek]` markers and lookup tables. LGPL v3; credit hayperek/Bodie. This is patch-format and
  resource identity, not a bench test. A Golf4.de user reports the VW501MH LED sweep suppresses the central
  warning-lamp test above the small MFA at ignition-on; this is a safety-relevant side effect and is not verified
  here.
* **RAM-diff / cross-generation check:** `ramdiff` is tested in
  [`analysis/verify_ramdiff.py`](analysis/verify_ramdiff.py) (**13/13 checks**) with synthetic 8 KB images; it
  annotates the VWK501MH 01.10 RAM fields and lists register-space changes. [`analysis/check_led_leads.py`](analysis/check_led_leads.py)
  scanned all 125 recognized dumps and wrote [`analysis/check_led_leads.txt`](analysis/check_led_leads.txt): the MHH
  AUTO Golf 5 bytes `0x6A9`/`0x6AE`/`0x6BD` are `FF` in every dump, including the unadapted status states. The
  `0x1800`–`0x1FFF` register-space annotation is a VWK501MH 01.10 hypothesis, not a port map.
* **ROM address mapping:** `romaddr` is tested in [`analysis/verify_romaddr.py`](analysis/verify_romaddr.py) (**18/18
  checks**) against the README's bank windows and the published patch hooks (physical `0x016686` -> mapped
  `0x2E686`, physical `0x01452A` -> mapped `0x2C52A`, mapped `0x2E686` -> physical `0x16686`). The mapping is derived
  from the DumpMem bank sequence; the upstream `PatchModule.md` table's last rows have typos/omissions (section 5.3).
  It has not yet been validated against a real ROM/patch hook.
* **ROM reference scanner:** `romrefs` is tested in [`analysis/verify_romrefs.py`](analysis/verify_romrefs.py) (**11/11
  checks**) with a synthetic 6-bank ROM: the 10-byte block at mapped `0x2100`, the `VWK503MH` marker, and 16-bit
  little-endian references in bank 0/1/2 are reported with the expected mapped/physical addresses and file offsets.
  It has not been run on a real cluster ROM; its hits are candidates for disassembly.
* **DDE patch catalog:** [`analysis/catalog_dde_patches.py`](analysis/catalog_dde_patches.py) produced
  [`analysis/dde_patch_resources.txt`](analysis/dde_patch_resources.txt) and
  [`analysis/dde_patch_resources.json`](analysis/dde_patch_resources.json). It finds 63 valid patch resources in 26
  unique signatures. It identifies the 452-byte group (`STR50`/`STR54`/`STR62`/`STR90`/`STR92`) as the Graeme/Bodie
  basic sweep, the 380-byte group (`STR52`/`STR57`) as the hayperek VWK503MH full sweep, and the `92A3`/`00A4`/`10A4`
  386/370-byte groups (`STR29`, `STR11`/`STR26`, `STR30`) as the hayperek VW501MH full sweeps. The other 00AE and
  VW501 variants remain unmapped. Some DDE resources are truncated (header length longer than the stored hex) and
  remain excluded; the 5-record/`0x7F` trailer-superset groups are now included. The 452/380/386/370-byte sweep
  patches are fully present and valid. The other type-100 resources are text/metadata, the two 7-Zip helper PE
  streams (`STREAM0`/`STREAM1`) and a GIF (`STREAM2`); the executable contains no firmware image.
* **Identification strings** decoded from the dumps match the known part numbers and versions (e.g.
  `1J0920846C` / `A4V08`, `3B0920809C` / `B5V03`).
* **K-value/speedo checksum** valid on all 125 recognized files.
* **Patch parser** validates H0 checksum, code/data lengths and trailer; it accepts a trailer mask that covers all
  records (including DDE/community supersets such as `0x7F` for 5 records) and reports exactness separately. The
  standalone `apply-patch`/sweep path rejects truncated blocks and masks that do not cover all records. It lists the
  ROM byte patches.
* **Dump identification** matched the DDE family title on the worked examples.
* **Cross-family clone** tested VWK501 → VWK503 and the target's immo diagnosis became "adapted".

The automated DDE harness is in [`analysis/ddauto.py`](analysis/ddauto.py) plus the mapping/verification scripts.
It is not needed to use the tool; it is included as the evidence/reproduction path.

### 6.3 Samples

| Sample | What it demonstrates |
|---|---|
| [`samples/1J0920846C_VWK501_immo_msg_off.bin`](samples/1J0920846C_VWK501_immo_msg_off.bin) | VWK501 message/beep flag only (6 bytes changed) |
| [`samples/1J0920927A_VWK503_immo_msg_off.bin`](samples/1J0920927A_VWK503_immo_msg_off.bin) | VWK503 message/beep flag only |
| [`samples/1J0920927A_from_1J0920846C_immo_clone.bin`](samples/1J0920927A_from_1J0920846C_immo_clone.bin) | VWK501→VWK503 immobilizer-data clone (target must be used with the donor's key/pill) |
| [`samples/1J0920927A_VWK503_display_demo.bin`](samples/1J0920927A_VWK503_display_demo.bin) | dash illumination all, clock/scales/needles 50%, current mileage top, MFA +50% |
| [`samples/1J0920846C_VWK501_display_language_demo.bin`](samples/1J0920846C_VWK501_display_language_demo.bin) | VWK501 full-FIS: MFA language English, country USA (miles/°F/12 h/US mpg), wagon car image, welcome enabled |
| [`samples/1J0920927A_VWK503_needle_sweep_00AE.bin`](samples/1J0920927A_VWK503_needle_sweep_00AE.bin) | Midline (half-FIS) VWK503MH with the 452-byte Graeme/Bodie needle-sweep patch; ROM ID 00AE |
| [`samples/3B0920849C_VWK503_needle_sweep_00AE_welcome.bin`](samples/3B0920849C_VWK503_needle_sweep_00AE_welcome.bin) | Highline (full-FIS) with the same patch plus welcome enabled (`0x44F` `0x02` → `0x6B`) |
| [`samples/1J0920927A_VWK503_full_sweep_00AE.bin`](samples/1J0920927A_VWK503_full_sweep_00AE.bin) | Midline (half-FIS) VWK503MH with the 380-byte hayperek Led FullSweep patch; ROM ID 00AE |
| [`samples/3B0920849C_VWK503_full_sweep_00AE.bin`](samples/3B0920849C_VWK503_full_sweep_00AE.bin) | Highline (full-FIS) with the same full-sweep patch |
| [`samples/1J0920826AX_VWK501_full_sweep_10A4.bin`](samples/1J0920826AX_VWK501_full_sweep_10A4.bin) | VWK501MH SW 01.10 (ROM ID `10A4`) with the 386-byte hayperek full-sweep patch |
| [`samples/3B0920827A_VWK501_full_sweep_92A3.bin`](samples/3B0920827A_VWK501_full_sweep_92A3.bin) | VWK501MH SW 00.92 (ROM ID `92A3`) with the 386-byte hayperek full-sweep patch |

The clone sample is a data-consistency demonstration, not a claim that a specific car will start. Keep the donor
key/pill with the cloned cluster. Always keep original dumps; the message mod's key-count high-nibble change is
not reversible from the modified image alone.

The VWK501 display-language sample demonstrates the standard-VW MFA language/country and community-map
vehicle-type mods. The country/vehicle changes can affect other coded functions (units, warnings, K-value family,
lamp failure), and the language/country tables are not bench-verified on VWK501/VWK503; it is a data demonstration,
not a car-ready calibration.

The two needle-sweep samples overwrite the factory patch block by design. They are data demonstrations, not a claim
that a given car will sweep; they require VWK503MH/ROM ID 00AE and the sweep only activates after one RPZD/sleep
cycle. Keep the original factory-patch dump; the tool never modifies its input, but a written EEPROM does overwrite
the factory patch.

The two full-sweep samples similarly overwrite the factory patch with the 380-byte hayperek block (5 ROM patches).
They require VWK503MH/ROM ID 00AE; the hayperek page does not state the RPZD timing. The hayperek patch is LGPL v3;
credit hayperek and Bodie. Keep the original dump.

The two VW501 samples overwrite the factory patch with the 386-byte VW501MH hayperek blocks (5 records, `0x7F`
superset trailer). They require VWK501MH with the matching ROM ID (`10A4` or `92A3`). The `00A4` variant is
supported but no matching base dump is in the collection. LGPL v3; credit hayperek and Bodie.

### 6.4 Limitations

* Only 2048-byte VDO VWK501/VWK503 layout dumps. Other sizes/families (Bosch BOO/RB8, Immo2/Audi A4, images with
  tool headers) are rejected with an explanation.
* The DDE mods that transfer/calibrate data (speedo/tacho transfer, K-value/w code transfer, fuel/engine-temp
  calibration, speedo calibration, "set dash as new", ECU ME7.5 immo off) are not implemented. The clone command
  covers the immobilizer/identity/odometer/cluster-ID data.
* The four warning-sound bytes at `0x1D2`–`0x1D5` / `0x204`–`0x207` are mapped and editable (section 3.7); any
  additional gong option table is not mapped.
* The DDE "black-ice" byte is the display/clock type per the community map; the `0x11` value is "no board
  computer" (DDE labels the option for ColorMFA). Treat it as unsafe on a normal cluster. The VWK503 "enable"
  target (`0x41`) is based on an initial dump state and the DDE reverse transition on the `3B0920809C` test dump
  did not complete in automation.
* Community-map/standard fields/mods (`display_type`, `clock`, `can_source`, `vehicle_type`, `mfa_language`,
  `country`, soft-coding decode) come from a community-maintained sheet plus standard VW tables; they are not
  100% tested or bench-verified on VWK501/VWK503 here. Several DDE labels conflict with the sheet; see section 4.9.
* The `country` mod changes only the soft-coding country digit; it does not update the CAN module lists or the DDE
  gong-manner byte(s). The `vehicle_type` mod also affects K-value/lamp-failure coding; the car image is full-FIS
  only. The soft-coding equipment/service/speed fields are displayed and editable through the Editor/coding mod,
  and `mfa_language` is refused on no-MFA displays.
* The speed/RPM/fuel/coolant calibration curves, service interval fields and warning thresholds are decoded
  (section 3.7); the two service unknown words, the service code, some intermediate calibration ranges,
  screen-related data ranges and CAN gateway details remain unresolved. The derived gauge scales use the last
  calibration point and are not bench-verified.
* The published sweep patches (Bodie/Graeme basic, hayperek VWK503MH full sweep and hayperek VW501MH full sweep
  variants `92A3`/`00A4`/`10A4`) are third-party. The tool checks family, the existing factory-patch ROM ID, the
  display type, the patch format and checksums, but cannot independently verify the ROM software string or the
  car-level behavior. The Graeme page specifies one RPZD/sleep cycle; the hayperek pages do not state a timing. All
  overwrite the factory patch; back up the EEPROM. The hayperek patches are LGPL v3 (credit hayperek/Bodie). The
  VW501 patches use a five-record/`0x7F` trailer superset; the tool accepts masks that cover all records and reports
  exactness separately. The `00A4` variant has no matching base dump in the collection; the `10A4`/`92A3` variants
  have samples. A Golf4.de user reports the VW501MH LED sweep suppresses the central warning-lamp test above the
  small MFA at ignition-on; verify before use.
* The generic `apply-patch` command is advanced: it validates the patch block and ROM ID, but cannot prove a patch
  is safe for a particular cluster. The 552-byte 00AE variant, the 00AB variants, and the remaining VW501 414/416-byte
  DDE variants are not mapped to UI options or implemented. The VW501 `92A3`/`00A4`/`10A4`, VWK503 `00AE`, and
  Graeme/Bodie patches are implemented.
* The published sweep patches do not address the immobilizer LED. DDE's "Needle sweep LED" option names are in the
  gauge-illumination/needle-sweep context, not the immobilizer LED. The reported central-warning-lamp suppression is
  a side effect, not an LED-off feature.
* The `ramdiff` tool annotates the VWK501MH 01.10 RAM map and assumes `0x1800`–`0x1FFF` is the 2 KB register/output-latch
  area. The VWK503 RAM map and the actual output-port mapping are not confirmed; a changed register bit is a
  candidate, not proof of the LED output. The RAM-diff tests use synthetic data, not a real cluster.
* The physical/mapped ROM address mapping is derived from the README's DumpMem bank sequence. The upstream
  `PatchModule.md` table's last rows appear inconsistent, and the mapping has not been validated against a real
  ROM/patch hook. The `romaddr` tests use the published hook addresses and the bank windows, not a ROM image.
* `romrefs` searches for 16-bit little-endian address patterns in the concatenated ROM; it cannot distinguish code
  operands from coincidental data and has not been run on a real cluster ROM. Its header/marker reporting assumes the
  README's bank-0 0x6000 + 0x8000 bank-file concatenation; the hits require disassembly around them.
* Key-entry counting is a heuristic; it is not a cryptographic key parser.
* No hardware bench test was possible in this session. No public main-ROM image for VWK501/VWK503 was found.

---

## 7. Open questions and next steps

1. **Provide ROM and RAM/register dumps** for the specific clusters (main Micronas ROM; for FIS variants also the
   NEC/display controller ROM). The `vwcluster-main` commands in section 5.3 produce the 6 ROM banks and the 8 KB
   RAM/register space; the repo's RAM map (immo status at `0x15A6`–`0x15AB`, etc.) and its NeedleSweep patches are
   the starting point for locating the LED routine and designing the EEPROM patch. Meanwhile, capture one
   `DumpMem 0 0x2000` image with the LED flashing and one with it off (or a lamp-test image) and run `ramdiff`; it
   annotates the immo RAM fields and highlights the `0x1800`–`0x1FFF` register area. When the ROM arrives, use
   `romaddr` to translate the patch-module physical addresses to the mapped dump addresses and `romrefs` to list
   candidate immo references for disassembly (section 5.3). The main ROM is still required for the final LED patch.
   The Drive2 VDO-firmware collection by VampireLo lists an adapted firmware for the same 3B0920826 VDO V01 cluster
   (item 19) and VWK503 examples; its direct links were removed and the author shares for a small fee. A used
   3B0920826 cluster (around €30–60 on European marketplaces) is another route to a main ROM, and would also allow
   bench tests.
2. **Bench-verify** the clone route on the target car/cluster with the matching key or pill; confirm the LED goes
   out with the ECU immo still disabled. This is the highest-value confirmation for the main goal.
3. **Confirm the display controller topology** for the exact part number. If the small LCDs are driven by the
   Micronas on-chip LCD driver, the U-port/LCD register route and a firmware patch are the way forward. If the
   NEC drives them, use the NEC dump/patch path.
4. **Confirm the new-cluster status 1 semantics** and the 0x11 dump's provenance (the Chinese/community report
   says data-stream group 23 item 3 = 1 means a new instrument that can auto-match three keys). This does not
   change the LED recommendation, but it avoids misreading the status.
5. **Map the remaining DDE features** (sound volume/frequency/gong style, calibration/transfer operations) if
   needed for a complete cluster reflash workflow.
6. **Bench-verify the community-map fields/mods:** the display/clock type (`0x1F5`/`0x222`), the clock-enable bit
   (`0x1E6`/`0x218` bit `0x02`), the CAN source (`0x65`), `vehicle_type`, the MFA language (`0x147`/`0x189`), the
   country/soft-coding digit (`0x143`/`0x185`) and the DDE-label conflicts (outside temperature, rear door,
   multi-wheel, gong/soft-coding). The sheet is explicitly not 100% tested; the language/country tables are standard
   VW mappings, not bench-verified on VWK501/VWK503.
7. **Investigate the sheet's screen-related ranges** (`0x35E`–`0x395`, `0x404`–`0x42D`, `0x486`–`0x4B0`) and the
   1999–2000/T5 rows. Comparing clusters of known display type and equipment may reveal per-display configuration
   that helps the LCD goal while ROM dumps are pending.
8. **Map and disassemble the remaining sweep variants:** DDE's 552-byte 00AE variant, its 00AB resources, and the
   other VW501 `414`/`416`-byte variants correspond to other UI options (LED/all-needle/DSG variants). The VWK503
   `00AE` 452-byte and 380-byte variants and the VW501MH `92A3`/`00A4`/`10A4` 386/370-byte variants are already
   mapped (sections 3.6.1–3.6.3). Mapping each option to its resource and disassembling the sweep code (the ROM
   patches form a JMP/hook vector) would give a concrete template for how an EEPROM-only LED-off patch could be
   structured.
9. **Bench-test the published sweep patches on matching clusters:** the VWK503MH `00AE` 452-byte Graeme/Bodie
   patch (RPZD activation, welcome-message interaction, low-voltage/needle-zero safeguards), the 380-byte hayperek
   full sweep (all four needles, any gauge-LED behavior, reset timing), and the VW501MH `92A3`/`00A4`/`10A4`
   hayperek full-sweep patches. Also check the reported central warning-lamp suppression on the VW501MH variant.
   This validates the published patch path without needing the immobilizer-LED firmware work.

---

## 8. References

Local project documents and tool:

* [`vwcluster-main/vwcluster-main/README.md`](vwcluster-main/vwcluster-main/README.md) — hardware, banking,
  ROM dump commands.
* [`vwcluster-main/vwcluster-main/EEPROM.md`](vwcluster-main/vwcluster-main/EEPROM.md) — field layout and the ten
  clone areas.
* [`vwcluster-main/vwcluster-main/PatchModule.md`](vwcluster-main/vwcluster-main/PatchModule.md) — memory patch
  format.
* [`vwcluster-main/vwcluster-main/Checksums.md`](vwcluster-main/vwcluster-main/Checksums.md),
  [`AccessLevel.md`](vwcluster-main/vwcluster-main/AccessLevel.md),
  [`Distance Impulse Number.md`](vwcluster-main/vwcluster-main/Distance%20Impulse%20Number.md),
  [`Odometer.md`](vwcluster-main/vwcluster-main/Odometer.md), [`SeedKey.md`](vwcluster-main/vwcluster-main/SeedKey.md).
* [`Logins.md`](vwcluster-main/vwcluster-main/Logins.md), [`RomVersion.md`](vwcluster-main/vwcluster-main/RomVersion.md),
  [`RadioChallengeResponse.md`](vwcluster-main/vwcluster-main/RadioChallengeResponse.md),
  [`VDO EEPROM Encryption.md`](vwcluster-main/vwcluster-main/VDO%20EEPROM%20Encryption.md) — login values, ROM version
  block, radio challenge, and encrypted-EEPROM notes.
* [`NeedleSweep/ReadMe.md`](vwcluster-main/vwcluster-main/NeedleSweep/ReadMe.md) and the five local
  `NeedleSweep-*.bin` patch blocks (ROM IDs `008F`, `00CD`, `88A3`, `00AD`, `00B1`) — patch-module examples and load
  offsets; none is an immobilizer-LED patch.
* [`Dash_Dump_Edit/lng/English_examle.lng`](Dash_Dump_Edit/lng/English_examle.lng) — DDE option descriptions
  (including the "Disable immobil activated message and warning beep" and "Immo Off (eeprom me7.5)" strings).
* [`analysis/pe_resources.py`](analysis/pe_resources.py) — DDE PE-resource inventory: 100 type-100 resources (63
  patch-hex blocks, `STREAM0`/`STREAM1` 7-Zip helper PEs and the `STREAM2` GIF); no embedded cluster firmware.
* Local extracts of the community **"xxx 920 xxx"** sheet:
  [`analysis/vwk_920_sheet_gid0.json`](analysis/vwk_920_sheet_gid0.json),
  [`analysis/vwk_920_sheet_gid0_rows.txt`](analysis/vwk_920_sheet_gid0_rows.txt),
  [`analysis/vwk_920_sheet_bw.json`](analysis/vwk_920_sheet_bw.json),
  [`analysis/vwk_920_sheet_bw_rows.txt`](analysis/vwk_920_sheet_bw_rows.txt). The "Сравнительная карта" tab is broken
  (`#REF!`); only the two description tabs were usable.
* Published sweep patches and DDE identity: [`analysis/sweep503mh_00AE.hex`](analysis/sweep503mh_00AE.hex),
  [`analysis/sweep503mh_00AE.bin`](analysis/sweep503mh_00AE.bin) (Graeme86/Bodie basic sweep),
  [`analysis/fullsweep503mh_00AE.hex`](analysis/fullsweep503mh_00AE.hex),
  [`analysis/fullsweep503mh_00AE.bin`](analysis/fullsweep503mh_00AE.bin) (hayperek Led FullSweep, LGPL v3), the DDE
  catalog [`analysis/dde_patch_resources.txt`](analysis/dde_patch_resources.txt) /
  [`analysis/dde_patch_resources.json`](analysis/dde_patch_resources.json), and the catalog script
  [`analysis/catalog_dde_patches.py`](analysis/catalog_dde_patches.py). The 452-byte block is byte-identical to DDE
  resources STR50/STR54/STR62/STR90/STR92; the 380-byte block is byte-identical to STR52 and the first 380 bytes of
  STR57.
* VW501MH full-sweep patches: [`analysis/vw501mh_led_fullsweep_92A3.hex`](analysis/vw501mh_led_fullsweep_92A3.hex),
  [`analysis/vw501mh_led_fullsweep_92A3.bin`](analysis/vw501mh_led_fullsweep_92A3.bin),
  [`analysis/vw501mh_led_fullsweep_00A4.hex`](analysis/vw501mh_led_fullsweep_00A4.hex),
  [`analysis/vw501mh_led_fullsweep_00A4.bin`](analysis/vw501mh_led_fullsweep_00A4.bin),
  [`analysis/vw501mh_led_fullsweep_10A4.hex`](analysis/vw501mh_led_fullsweep_10A4.hex),
  [`analysis/vw501mh_led_fullsweep_10A4.bin`](analysis/vw501mh_led_fullsweep_10A4.bin), and the extracted page JSON
  [`analysis/vw501mh_fullsweep_patches.json`](analysis/vw501mh_fullsweep_patches.json) (hayperek, LGPL v3). The DDE
  catalog identifies `92A3` with `STR29`, `00A4` with `STR11`/`STR26`, and `10A4` with `STR30`; see section 3.6.3.
* Patch tests: [`analysis/verify_sweep_patch.py`](analysis/verify_sweep_patch.py) (18/18 checks),
  [`analysis/verify_full_sweep_patch.py`](analysis/verify_full_sweep_patch.py) (19/19 checks) and
  [`analysis/verify_full_sweep_501_patch.py`](analysis/verify_full_sweep_501_patch.py) (30/30 checks).
* Preview/probe tests: [`analysis/verify_preview.py`](analysis/verify_preview.py) (22/22 checks) for
  non-writing apply previews, overlapping writes, checksum previews, strict raw-value rejection and the palette
  availability probes.
* Display-mod tests: [`analysis/verify_display_mods.py`](analysis/verify_display_mods.py) (29/29 checks) for
  `mfa_language`, `country`, `vehicle_type` and the soft-coding decoder. The VWK501 demonstration sample is
  [`samples/1J0920846C_VWK501_display_language_demo.bin`](samples/1J0920846C_VWK501_display_language_demo.bin).
* ROM address mapping: [`analysis/verify_romaddr.py`](analysis/verify_romaddr.py) (18/18 checks) and the
  `PatchModule.md` mapping caveat in section 5.3.
* ROM reference scanner: [`analysis/verify_romrefs.py`](analysis/verify_romrefs.py) (11/11 checks) with a synthetic
  6-bank ROM.
* RAM-diff and cross-generation check: [`analysis/verify_ramdiff.py`](analysis/verify_ramdiff.py) (13/13 checks),
  [`analysis/check_led_leads.py`](analysis/check_led_leads.py) and its output
  [`analysis/check_led_leads.txt`](analysis/check_led_leads.txt).

Web sources (accessed in this session):

* <https://www.graeme86.com/sweep503mh/sweep503mh.html> — **"Needle Sweep for Software version VWK503MH"** by
  "Bodie", hosted by Graeme86 (page last updated 3 June 2018). The 452-byte VWK503MH ROM ID 00AE patch, its
  requirements, RPZD activation note and welcome-message behavior.
* <https://hayperek.pl/pl_pl/2024/12/16/vwk503mh-led-fullsweep-patch/> — **"VWK503MH Led FullSweep Patch"** by
  hayperek (posted 16 December 2024; LGPL v3; credits Bodie). 380-byte VWK503MH ROM ID 00AE full gauge-needle
  sweep; byte-identical to DDE STR52 and the first 380 bytes of STR57.
* <https://hayperek.pl/en/2024/11/22/vw501-led-sweep-patch/> — **"VW501MH Led Sweep Patch"** by hayperek
  (posted 22 November 2024; LGPL v3; credits Bodie). Three VW501MH LED-sweep variants at `0x4F4`: `92A3`
  (SW 00.92, 386 bytes), `00A4` (SW 01.00, 370 bytes) and `10A4` (SW 01.10, 386 bytes; the page carries one extra
  trailing `FF` after the declared block). The tool stores those blocks in `SWEEP_LED`.
* <https://hayperek.pl/pl_pl/2024/12/07/vw501mh-led-fullsweep-patch/> — **"VW501MH Led FullSweep Patch"** by
  hayperek (posted 7 December 2024; LGPL v3; credits Bodie). Three VW501MH full gauge-needle-sweep variants at
  `0x4F4`: `92A3` (SW 00.92, 386 bytes), `00A4` (SW 01.00, 370 bytes) and `10A4` (SW 01.10, 386 bytes); five
  ROM-patch records each and a `0x7F` trailer. DDE resources `STR29`, `STR11`/`STR26` and `STR30`.
* <http://www.graeme86.com/clusterprog/clusterprog.html> — Graeme86 VDO cluster programming page. VCDS coding,
  country-code table (1=ECE, 2=USA, 3=Canada, 4=GB, 5=Japan, 6=Saudi Arabia, 7=Australia) and the associated
  units/clock/consumption/key-door-warning/default-language effects. Used for the country decoder/mod.
* <https://wiki.ross-tech.com/wiki/index.php/VW_Golf_(1K)_Instrument_Cluster> — Ross-Tech wiki, adaptation
  channel 004 (Language): 1=German, 2=English, 3=French, 4=Italian, 5=Spanish, 6=Portuguese, 7=No Text, 8=Czech.
  Used for the MFA-language decoder/mod; the 1/2 values match our test dumps.
* <https://www.drive2.ru/l/498874814874780131> — VampireLo, "Firmware for VDO instrument clusters (Golf IV,
  Passat, Octavia Tour, SuperB, T4, Seat…)". Lists an adapted firmware for 3B0920826 VDO V01 (item 19) and VWK503
  examples (item 3: 1J0920927A). Direct links were removed; the author says to ask in the comments and shares for a
  small fee. A possible main-ROM source without a physical cluster, but the files are adapted for other cars and
  would still need verification against the target ROM ID.
* <https://docs.google.com/spreadsheets/d/1gO_maljLsCBg20_xGRXMHmzeezDvPsONfMFRK5fLWcs/pubhtml#> — community
  **"xxx 920 xxx"** EEPROM map (FILL.SA, VampireLo, elpaso544, Hadmig and other contributors). The user who
  supplied it notes that the information is not 100% tested; it was cross-checked against our dumps and DDE
  results in section 4.9.
* <https://github.com/gmenounos/vwcluster> — VW MK4 cluster reverse engineering.
* <https://github.com/gmenounos/kw1281test> — KW1281 tool; `Cluster/VdoCluster.cs`, `Cluster/VdoKeyFinder.cs`,
  `Cluster/VdoUpperBankDumper.cs`, `Cluster/NecUpperBankDumper.cs`, wiki `Use-Case-Documentation`.
* <https://www.ross-tech.com/vag-com/cars/Immo3-measuring-blocks.html> — Immo3 measuring-block values.
* <https://forums.tdiclub.com/index.php?threads/immo-deleted-cant-pair-new-cluster.542198/> — ECU immo deleted,
  cluster swap, blinking LED; copying the ten areas; the immobilizer-coil + ID48-pill workaround for a car with
  no ECU immo.
* <https://forums.tdiclub.com/index.php?threads/help-with-immobilizer-immo3-cluster-in-immo2-car.373638/> — immo
  status 1 = immobilizer disabled (ECU adaptation context); immo3 cluster in an immo2 car.
* <http://nefariousmotorsports.com/forum/index.php?topic=12935.0> — copying key/immo data stops the flashing LED;
  VWK501/VWK503 field addresses.
* <https://mhhauto.com/printthread.php?tid=393633> — 2002 Golf, ECU immo off: DDE can disable the message but the
  LED keeps flashing / needs removal.
* <https://carmasters.org/topic/74074/> — VDO V08 `3B0920847E` with ECU immo off and a low key-transponder
  signal; flashing LED + IMMOBIL ACTIVATED message. The dump is in this collection. Replies confirm the message can
  be removed but the LED stays and suggest taping/removing it or fixing the key/coil.
* <https://mhhauto.com/archive/index.php?thread-500832.html> — Golf 5 2004, VDO 24C16 cluster; the indexed page
  text says setting EEPROM `0x6A9`, `0x6AE` and `0x6BD` to `FF` switches an immobilizer warning off. The live page
  was Cloudflare-blocked to our fetch. These offsets are already `FF` in all 125 MK4/VWK dumps (section 2.3.1).
* <https://mhhauto.com/archive/index.php?thread-552735.html> — Golf 5 MED9.5.10 immo-off thread; an indexed reply
  says to set the speedometer "status" to 0 or 1 or learn a key to make the lamp go off (indexed page text; the live
  page was Cloudflare-blocked). This is a later VDO cluster, not a VWK501/VWK503 example.
* <https://www.golf4.de/elektronik-tacho-alarmanlagen-zv/209277-immo3-vdo-eeprom-editor.html> — **"IMMO3 VDO
  EEPROM Editor"** thread. The v0.2.7 changelog lists "LED FullSweep für ROM ID: 00B9 (VCLM09MH / Lingyu Tacho) -
  Patch by Feche"; v0.2.8 also corrects the Lingyu dump identification from VWK503MH to VCLM09MH. Used to identify
  the 00B9 FullSweep block in our catalog.
* <https://www.golf4.de/printthread.php?t=209277&pp=40&page=2> — **"IMMO3 VDO EEPROM Editor"** thread. A user
  reports the VW501MH LED sweep patch stops the middle warning lamps above the small MFA from lighting at
  ignition-on (search-indexed page text; the live fetch was blocked). See section 3.6.3.
* <https://www.vwvortex.com/threads/2-8l-24v-bde-vr6-2002-swap-into-1-8l-20v-agn-4motion-1999-mk4-golf.9566307/> —
  swap thread with the summary that the blinking light can only be fixed by pairing everything, taping/removing the
  LED, or matching all the EEPROM data.
* <https://forums.ross-tech.com/index.php?threads/55366/> — Immo3 VDO cluster that would not stop flashing even
  after VIN/immo-ID edits; the immo-key was missing. Supports the key/adaptation conclusion.
* <https://www.drive2.ru/l/489065247009669745/> — DDE removes the "IMMOBIL ACTIVATED" message and beep.
* <https://github.com/PyroMix62/FIS_color_Audi_A3_8L_Golf_IV> — color TFT replacement/extension for Audi A3/Golf
  IV FIS.
* <https://m.pcauto.com.cn/x/4567/45675864.html> — community note: data-stream group 23 item 3 = 1 for a new
  instrument that can auto-match three keys (used only to interpret the status-1 dumps).
* <https://www.sourcengine.com/download-datasheet/CDC1631F-EQK-4004416891> and
  <https://pdf.product.network/89dae7a5/micronas.com/CDC1672F-CQK.html> — Micronas CDC16xxF-E family datasheets
  (65C816, integrated LCD driver, Universal Ports, up to 48 segment lines / 192 segments).
* <https://prom.ua/p1220509011-zhk-displej-pribornoj.html> — VW/Audi VDO replacement LCD module listing: 88×64
  graphic display, driver D1560TOB/SED1560TOB.
