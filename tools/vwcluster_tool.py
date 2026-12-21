#!/usr/bin/env python3
"""
VW MK4 / Passat B5 VDO instrument-cluster EEPROM tool (VWK501 / VWK503).

Reads 2048-byte 93C86 EEPROM dumps, identifies the VDO software family,
decodes the known immobilizer / odometer / feature fields, applies the
mapped EEPROM mods, clones immobilizer data between VWK501 and VWK503 dumps
(address-translated), and parses the Micronas memory-patch module.

It also decodes fields from the documented EEPROM field map (panel
number/version, display/clock type, vehicle type, CAN source, soft coding,
MFA language) and implements field-map/standard mods (display_type, clock,
can_source, vehicle_type, mfa_language, country).  The field-map fields/mods
are not hardware-bench verified; the MFA language and country values use the
standard VW adaptation-channel-4 and country tables.  Some option labels are
simplified; see REPORT.md section 4.9 for the cross-check.

The VWK503MH ROM ID 00AE needle-sweep patches are supported as
`needle_sweep` (452 bytes) and `full_sweep` (380 bytes).  The three VW501MH
full-sweep variants (ROM IDs 92A3/00A4/10A4) are supported as `full_sweep_501`.
These patches overwrite the factory patch block and are accepted only for the
matching family + existing ROM-ID factory patch + a Midline/Highline display.
The generic `apply-patch` command validates a hex patch block (H0 checksum and
trailer) and the target ROM ID before overwriting the patch module.  See
REPORT.md sections 3.6.1-3.6.3 for the checks and caveats.  A user report notes
that the VW501MH full-sweep variant stops the central warning lamps above the
small MFA from lighting at ignition-on; that is a safety-relevant side effect,
not an immobilizer-LED-off feature.

For the ROM/RAM investigation, `ramdiff` compares two 8 KB RAM/register dump
images (for example with the immobilizer LED flashing vs off).  It annotates
the known VWK501MH 01.10 RAM fields and lists changes in the 0x1800-0x1FFF
register area, the likely output-port/latch region.  This is the tool for the
next hardware experiment; it does not need the main ROM.  `romaddr` translates
the physical ROM addresses used in the patch-module data block to/from the
mapped addresses used by the memory-dump bank files; use it when matching the
patch hooks to a ROM dump.  `romrefs` searches a concatenated ROM for 16-bit
little-endian references to the known immobilizer/cluster RAM addresses and
prints the mapped/physical locations.

No third-party packages are required.

Some embedded sweep-patch blocks are third-party code; see REPORT.md for
license and attribution details.

Important limitation: the instrument-cluster immobilizer LED is NOT a
simple EEPROM flag.  The message-off mod only hides the FIS message/beep.
The LED is produced by the cluster firmware from the key/transponder and
adaptation state.  Use `clone` to move a matched immobilizer dataset to
another cluster (and use the matching key/pill), or patch the firmware /
remove the LED.  See REPORT.md.
"""
from __future__ import annotations

import argparse
import os
import re
import struct
import sys
from typing import Dict, List, Optional, Sequence, Tuple

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
if _MODULE_DIR not in sys.path:
    sys.path.insert(0, _MODULE_DIR)
from vwcluster_sweeps import SWEEP_STANDARD, SWEEP_FULLSWEEP, SWEEP_LED

EEPROM_SIZE = 2048

# Sweep patch variants are keyed by EEPROM family and patch-block ROM ID in
# vwcluster_sweeps.  These aliases keep the published blocks and tests stable.
SWEEP503MH_00AE = SWEEP_STANDARD["VWK503"]["00AE"]
FULLSWEEP503MH_00AE = SWEEP_FULLSWEEP["VWK503"]["00AE"]
VW501_FULLSWEEP_92A3 = SWEEP_FULLSWEEP["VWK501"]["92A3"]
VW501_FULLSWEEP_00A4 = SWEEP_FULLSWEEP["VWK501"]["00A4"]
VW501_FULLSWEEP_10A4 = SWEEP_FULLSWEEP["VWK501"]["10A4"]

# ---------------------------------------------------------------------------
# Layout tables
# ---------------------------------------------------------------------------
# Field addresses are taken from the documented EEPROM field map and were
# checked against the supplied dumps.  Addresses are byte offsets
# into the 2048-byte EEPROM.

LAYOUTS: Dict[str, dict] = {
    "VWK501": {
        "fields": {
            "keys": (0x020, 64),
            "immo_key": (0x072, 24),
            "keycount": (0x08A, 3),
            "immo_status": (0x08D, 3),
            "immo_id": (0x0A2, 42),
            "skc": (0x0CC, 6),
            "vin1": (0x0D2, 17),
            "vin2": (0x0E4, 17),
            "odometer": (0x0F5, 23),
            "cluster_id": (0x398, 2),
            "access": (0x436, 2),
            "patch": (0x4F4, 6),
            # Identification / field-map fields.
            "panel": (0x11C, 11),           # ASCII panel number
            "version": (0x127, 6),          # ASCII platform + VDO software version
            "coding_last": (0x140, 1),      # last soft-coding digit (repeated)
            "coding": (0x141, 4),           # soft coding, stored reversed
            "mfa_language": (0x147, 1),     # MFA language (adaptation channel 4)
            "can_source": (0x65, 1),        # CAN speed / coolant-temperature source
            "display_type": (0x1F5, 1),     # high nibble = MFA/FIS type, low nibble = clock type
            "vehicle_type": (0x1F7, 1),     # vehicle family / K-value family
            "vehicle_equipment": (0x1E4, 1),  # vehicle/equipment bits; 0x63 = Golf fit fix
            # Service interval record (18 bytes), K-value and calibration maps.
            "service": (0x15E, 18),
            "k_value": (0x150, 2),
            "speed_map": (0x220, 16),
            "speed_steps": (0x230, 16),
            "tach_maps": (0x240, 16),
            "rpm_curve": (0x240, 8),
            "rpm_steps": (0x248, 8),
            "fuel_curve": (0x280, 32),
            "coolant_curve": (0x2D4, 24),
            "warning_sounds": (0x1D2, 4),
            "fuel_shift": (0x146, 1),
            "fuel_warning": (0x1FC, 4),
            "coolant_warnings": (0x20C, 4),
            "door_status": (0x177, 1),
        },
        "checksum": {"byte": 0x14E, "regions": [(0x14F, 8), (0x220, 0x20)]},
        "brightness": {
            "clock": {"value": 0x3C4, "auto": (0x3C0, 0x3C2, 0x3C3), "auto_first": 0x8F},
            "scales": {"value": 0x3CC, "auto": (0x3C8, 0x3CA, 0x3CB), "auto_first": 0x8F},
            "needles": {"value": 0x3D4, "auto": (0x3D0, 0x3D2, 0x3D3), "auto_first": 0x8F},
        },
        "dash_illum": 0x1ED,
        "mfa_brightness": 0x39E,
        "welcome": 0x417,
        "dte": (0x416, 0x20),
        "avg_fuel": (0x42E, 0x04),
        "g266": 0x1EB,
        "g266_disabled": 0x0C,
        "g266_enabled": 0x2B,
        "multiwheel": (0x1EC, 0x20),
        "outside_temp": 0x1EF,
        "rear_door": (0x1E6, 0x20),
        "clock_enable": (0x1E6, 0x02),   # 0 = digital clock on, 1 = absent/analog (field map)
        "cruise": (0x1EE, 0x10),
        "blackice": {"addr": 0x1F5, "disabled": 0x11, "enabled": 0x81},
        "gong_manner": {"a": 0x143, "b": 0x1E5, "on_a": 0x06, "on_b": 0x27,
                         "off_a": 0x01, "off_b": 0x2F},
        "glow_plug": (0x1EA, 0x80),
        "auto_gear": (0x174, 0x02),
        "navi_can": (0x17B, 0x04),
        "outside_temp_can": (0x1EF, 0x08),
        "speed_warning": (0x1E5, 0x08),
        "forgotten_light_warning": (0x1EF, 0x01),
        "speed_signal_can": (0x65, 0x01),
        "brake_pedal_display": (0x42E, 0x40),
        "door_status": {"addr": 0x177, "on": 0x3E, "off": 0x00},
        "current_mileage": None,       # VWK503-only
        "seat_belt": None,             # VWK503-only
    },
    "VWK503": {
        "fields": {
            "keys": (0x070, 64),
            "immo_key": (0x0B0, 24),
            "keycount": (0x0C8, 3),
            "immo_status": (0x0CB, 3),
            "immo_id": (0x0E0, 42),
            "skc": (0x10A, 6),
            "vin1": (0x110, 17),
            "vin2": (0x122, 17),
            "odometer": (0x133, 23),
            "cluster_id": (0x3CC, 2),
            "access": (0x056, 6),
            "patch": (0x4F6, 6),
            # Identification / field-map fields.
            "panel": (0x15A, 11),           # ASCII panel number
            "version": (0x165, 6),          # ASCII platform + VDO software version
            "coding_last": (0x182, 1),      # last soft-coding digit (repeated)
            "coding": (0x183, 4),           # soft coding, stored reversed
            "mfa_language": (0x189, 1),     # MFA language (adaptation channel 4)
            "can_source": (0x65, 1),        # CAN speed / coolant-temperature source
            "display_type": (0x222, 1),     # high nibble = MFA/FIS type, low nibble = clock type
            "vehicle_type": (0x223, 1),     # vehicle family / K-value family
            "vehicle_equipment": (0x216, 1),  # vehicle/equipment bits; 0x63 = Golf fit fix
            # Service interval record (18 bytes), K-value and calibration maps.
            "service": (0x1A0, 18),
            "k_value": (0x192, 2),
            "speed_map": (0x258, 16),
            "speed_steps": (0x268, 16),
            "tach_maps": (0x278, 16),
            "rpm_curve": (0x278, 8),
            "rpm_steps": (0x280, 8),
            "fuel_curve": (0x2B8, 32),
            "coolant_curve": (0x30C, 24),
            "warning_sounds": (0x204, 4),
            "fuel_shift": (0x188, 1),
            "fuel_warning": (0x234, 4),
            "coolant_warnings": (0x244, 4),
            "door_status": (0x1B9, 1),
        },
        "checksum": {"byte": 0x190, "regions": [(0x191, 8), (0x258, 0x20)]},
        "brightness": {
            "clock": {"value": 0x3FC, "auto": (0x3F8, 0x3FA, 0x3FB), "auto_first": 0x7F},
            "scales": {"value": 0x404, "auto": (0x400, 0x402, 0x403), "auto_first": 0x7F},
            "needles": {"value": 0x40C, "auto": (0x408, 0x40A, 0x40B), "auto_first": 0x7F},
        },
        "dash_illum": 0x21F,
        "mfa_brightness": 0x3D6,
        "welcome": 0x44F,
        "dte": (0x44E, 0x20),
        "avg_fuel": (0x466, 0x04),
        "g266": 0x21D,
        "g266_disabled": 0x0C,
        "g266_enabled": 0x2B,
        "multiwheel": (0x21E, 0x20),
        "outside_temp": 0x221,
        "rear_door": (0x218, 0x20),
        "clock_enable": (0x218, 0x02),   # 0 = digital clock on, 1 = absent/analog (field map)
        "cruise": (0x220, 0x10),
        "blackice": {"addr": 0x222, "disabled": 0x11, "enabled": 0x41},
        "gong_manner": {"a": 0x185, "b": 0x217, "on_a": 0x06, "on_b": 0x27,
                         "off_a": 0x01, "off_b": 0x2F},
        "glow_plug": (0x21C, 0x80),
        "auto_gear": (0x1B6, 0x02),
        "navi_can": (0x1BD, 0x04),
        "outside_temp_can": (0x220, 0x08),
        "speed_warning": (0x217, 0x08),
        "forgotten_light_warning": (0x221, 0x01),
        "speed_signal_can": (0x65, 0x01),
        "brake_pedal_display": (0x466, 0x40),
        "door_status": {"addr": 0x1B9, "on": 0x3E, "off": 0x00},
        "current_mileage": (0x21B, 0x40),
        "seat_belt": {"flag_us": 0x21F, "mask_us": 0x40,
                       "flag_euro": 0x21A, "mask_euro": 0x40},
    },
}

# Fields that make up the complete clone set.
CLONE_FIELDS = ["keys", "immo_key", "keycount", "immo_status", "immo_id",
                "skc", "vin1", "vin2", "odometer", "cluster_id"]

IMMO_ONLY_FIELDS = ["keys", "immo_key", "keycount", "immo_status", "immo_id",
                    "skc", "vin1", "vin2"]

# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------

class ClusterError(Exception):
    pass


def load_dump(path: str) -> bytearray:
    with open(path, "rb") as f:
        b = f.read()
    if len(b) != EEPROM_SIZE:
        raise ClusterError(
            f"{path}: expected a 2048-byte VDO EEPROM dump, got {len(b)} bytes. "
            "The 368/512/1024/1280-byte files in the collection are other "
            "cluster families or include tool headers and are not supported here."
        )
    return bytearray(b)


def save_dump(path: str, b: bytes) -> None:
    with open(path, "wb") as f:
        f.write(b)


def read_hex_file(path: str) -> bytes:
    """Read a patch hex file (hex pairs separated by whitespace)."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    text = text.replace("\x00", "")
    compact = "".join(text.split())
    if not compact:
        raise ClusterError(f"{path}: no hex data")
    if any(ch not in "0123456789abcdefABCDEF" for ch in compact):
        raise ClusterError(f"{path}: file must contain only hex digits and whitespace")
    if len(compact) % 2:
        raise ClusterError(f"{path}: odd number of hex digits")
    return bytes.fromhex(compact)


def u16le(b: Sequence[int], off: int) -> int:
    return b[off] | (b[off + 1] << 8)


def me16le(v: int) -> bytes:
    return bytes((v & 0xFF, (v >> 8) & 0xFF))


def dots(raw: bytes) -> str:
    return "".join(chr(c) if 32 <= c < 127 else "." for c in raw)


def detect_family(b: bytes) -> str:
    """Identify VWK501 vs VWK503 from the immobilizer-ID position."""
    is501 = bytes(b[0x0A2:0x0A5]) == b"VWZ"
    is503 = bytes(b[0x0E0:0x0E3]) == b"VWZ"
    if is501 and not is503:
        return "VWK501"
    if is503 and not is501:
        return "VWK503"
    if is501 and is503:
        # Extremely unlikely; disambiguate with the 17-character VIN positions.
        v501 = valid_vin(bytes(b[0x0D2:0x0D2 + 17]))
        v503 = valid_vin(bytes(b[0x110:0x110 + 17]))
        if v503 and not v501:
            return "VWK503"
        return "VWK501"
    raise ClusterError(
        "This dump is not a VDO VWK501/VWK503 Immo3 layout "
        "(no VWZ... immobilizer ID at 0x0A2 or 0x0E0). "
        "It may be an Immo2/Audi/Bosch dump or a different EEPROM size."
    )


def valid_vin(seg: bytes) -> bool:
    if len(seg) != 17:
        return False
    if not all(32 <= c < 127 for c in seg):
        return False
    return seg[:1] in (b"W", b"V") or seg.startswith(b"X")


# ---------------------------------------------------------------------------
# Decoders
# ---------------------------------------------------------------------------

ACCESS_TABLE = {((0xE2 - k * 0x0F) & 0xFF): k for k in range(16)}


def access_level(b: bytes, fam: str) -> Tuple[Optional[int], bytes]:
    off, _ = LAYOUTS[fam]["fields"]["access"]
    n = 2 if fam == "VWK501" else 6
    raw = bytes(b[off:off + n])
    # First byte is enough; all copies should agree.
    lvl = ACCESS_TABLE.get(raw[0])
    if fam == "VWK503":
        # Three (2-byte) copies, deobfuscate each first byte.
        vals = [ACCESS_TABLE.get(raw[i]) for i in (0, 2, 4)]
        if len(set(vals)) == 1:
            lvl = vals[0]
    return lvl, raw


def skc_copies(b: bytes, fam: str) -> List[int]:
    off, _ = LAYOUTS[fam]["fields"]["skc"]
    return [u16le(b, off + 2 * i) for i in range(3)]


def odometer_km(b: bytes, fam: str) -> Tuple[int, List[int]]:
    off, _ = LAYOUTS[fam]["fields"]["odometer"]
    words = [u16le(b, off + 7 + 2 * i) for i in range(8)]
    units_2km = sum(0xFFFF - w for w in words)
    return units_2km * 2, words


def key_banks(b: bytes, fam: str) -> Tuple[List[bytes], List[bytes]]:
    off, _ = LAYOUTS[fam]["fields"]["keys"]
    keys = bytes(b[off:off + 64])
    bank1 = [keys[i * 4:(i + 1) * 4] for i in range(8)]
    bank2 = [keys[32 + i * 4:32 + (i + 1) * 4] for i in range(8)]
    return bank1, bank2


def immo_key_copies(b: bytes, fam: str) -> List[bytes]:
    off, _ = LAYOUTS[fam]["fields"]["immo_key"]
    raw = bytes(b[off:off + 24])
    return [raw[i * 8:(i + 1) * 8] for i in range(3)]


def immo_ids(b: bytes, fam: str) -> List[str]:
    off, _ = LAYOUTS[fam]["fields"]["immo_id"]
    raw = bytes(b[off:off + 42])
    return [dots(raw[i * 14:(i + 1) * 14]) for i in range(3)]


def vins(b: bytes, fam: str) -> Tuple[str, str]:
    off1, _ = LAYOUTS[fam]["fields"]["vin1"]
    off2, _ = LAYOUTS[fam]["fields"]["vin2"]
    return dots(bytes(b[off1:off1 + 17])), dots(bytes(b[off2:off2 + 17]))


def checksum_status(b: bytes, fam: str) -> Tuple[int, int, bool]:
    """Return (stored, expected, ok) for the K-value/speedo checksum."""
    cs = LAYOUTS[fam]["checksum"]
    stored = b[cs["byte"]]
    c = 0xFF
    for off, ln in cs["regions"]:
        for x in b[off:off + ln]:
            c = (c - x) & 0xFF
    return stored, c, stored == c


def fix_checksum(b: bytearray, fam: str) -> Tuple[int, int]:
    cs = LAYOUTS[fam]["checksum"]
    c = 0xFF
    for off, ln in cs["regions"]:
        for x in b[off:off + ln]:
            c = (c - x) & 0xFF
    old = b[cs["byte"]]
    b[cs["byte"]] = c
    return old, c


def decode_brightness(b: bytes, fam: str, which: str) -> dict:
    cfg = LAYOUTS[fam]["brightness"][which]
    off = cfg["value"]
    raw = bytes(b[off:off + 2])
    a0, a2, a3 = cfg["auto"]
    auto_raw = (b[a0], b[a2], b[a3])
    auto_on = (b[a0] == cfg["auto_first"] and b[a2] == 0x0F and b[a3] == 0x0F)
    if auto_on:
        label = "Auto"
    else:
        v = raw[0]
        if v in [0xFF - i * 0x10 for i in range(10)]:
            label = f"{100 - ((0xFF - v) // 0x10) * 10}%"
        else:
            label = f"raw 0x{v:02X}"
    return {"label": label, "raw": raw, "auto_raw": auto_raw, "auto_on": auto_on}


def decode_dash_illum(b: bytes, fam: str) -> dict:
    off = LAYOUTS[fam]["dash_illum"]
    v = b[off]
    low = v & 0x0F
    if low == 0:
        label = "Disabled"
    elif low & 0x01:
        n = low >> 1
        names = {0: "Disabled", 1: "Displays only", 2: "Gauges only",
                 3: "Displays + gauges", 4: "Needles only",
                 5: "Displays + needles", 6: "Needles + gauges",
                 7: "All lit up"}
        label = names.get(n, f"unknown mask 0x{low:X}")
    else:
        label = f"unknown mask 0x{low:X}"
    return {"raw": v, "low": low, "label": label}


def decode_mfa_brightness(b: bytes, fam: str) -> dict:
    off = LAYOUTS[fam]["mfa_brightness"]
    raw = bytes(b[off:off + 3])
    if (raw[0] & 0x0F) == 1 and raw[1] == 0xE6 and 1 <= raw[2] <= 10:
        label = f"{raw[2] * 10}% increase"
    else:
        label = f"raw {raw.hex(' ').upper()}"
    hint = {0x3: "full-FIS", 0x2: "half-FIS", 0xF: "no display"}.get(raw[0] >> 4)
    return {"raw": raw, "label": label, "display_hint": hint}


def decode_seat_belt(b: bytes, fam: str) -> Optional[str]:
    cfg = LAYOUTS[fam]["seat_belt"]
    if cfg is None:
        return None
    if b[cfg["flag_us"]] & cfg["mask_us"]:
        return "US style"
    if b[cfg["flag_euro"]] & cfg["mask_euro"]:
        return "Euro-NCAP"
    return "Basic"


def decode_panel(b: bytes, fam: str) -> Tuple[str, str]:
    poff, plen = LAYOUTS[fam]["fields"]["panel"]
    voff, vlen = LAYOUTS[fam]["fields"]["version"]
    panel = dots(bytes(b[poff:poff + plen])).strip(" .\x00")
    ver = dots(bytes(b[voff:voff + vlen])).strip(" .\x00")
    return panel, ver


def decode_display_type(b: bytes, fam: str) -> dict:
    off, _ = LAYOUTS[fam]["fields"]["display_type"]
    v = b[off]
    hi = v >> 4
    lo = v & 0x0F
    names = {0x1: "no board computer / no MFA",
             0x2: "board computer with clock",
             0x4: "half-FIS",
             0x8: "full-FIS"}
    return {"raw": v, "hi": hi, "lo": lo,
            "hi_name": names.get(hi, f"unknown 0x{hi:X}")}


# Standard VW adaptation-channel-4 language values.  The field map places the
# same adaptation channel at 0x147/0x189;
# our test501 dump has 1 (German), test503_golf and the stock Passat have
# 2 (English).  Not bench-verified on VWK501/VWK503.
VW_MFA_LANGUAGES = {
    1: "German",
    2: "English",
    3: "French",
    4: "Italian",
    5: "Spanish",
    6: "Portuguese",
    7: "No Text",
    8: "Czech",
}

# Country coding table; the country is the third digit of the 5-digit soft
# coding.  The description is what changes with the
# country selection (units, clock, consumption, key/door warning, default
# language).
VW_COUNTRY_CODES = {
    1: ("ECE", "km, deg C, 24h clock, l/100km, no key/door warning, default German"),
    2: ("USA", "miles, deg F, 12h clock, US mpg, key/door warning, default English"),
    3: ("Canada", "km, deg C, 12h clock, l/100km, key/door warning, default English"),
    4: ("GB", "miles, deg C, 24h clock, Imperial mpg, no key/door warning, default English"),
    5: ("Japan", "km, deg C, 24h clock, km/l, no key/door warning"),
    6: ("Saudi Arabia", "km, deg C, 24h clock, l/100km, key/door warning, 125 km/h speed warning"),
    7: ("Australia", "km, deg C, 24h clock, l/100km, no key/door warning (RHD Rest-of-World)"),
}


def decode_mfa_language(b: bytes, fam: str) -> Tuple[int, str]:
    off, _ = LAYOUTS[fam]["fields"]["mfa_language"]
    v = b[off]
    return v, VW_MFA_LANGUAGES.get(v, "unknown")


def decode_soft_coding(b: bytes, fam: str) -> dict:
    last, raw, rev = decode_coding(b, fam)
    if len(rev) != 4:
        return {"last": last, "raw": raw, "reversed": rev,
                "text": None, "repeat_ok": False, "equipment": None,
                "country": None, "service_interval": None, "speed_pulses": None,
                "country_name": "unknown", "country_description": ""}
    equipment = rev[0]
    country = rev[1] & 0x0F
    service = rev[2] & 0x0F
    speed = rev[3] & 0x0F
    valid = equipment <= 99 and country <= 9 and service <= 9 and speed <= 9
    text = (f"{equipment:02d}{country}{service}{speed}" if valid else None)
    repeat_ok = valid and ((last >> 4) == (last & 0x0F) == speed)
    cname, cdesc = VW_COUNTRY_CODES.get(country, ("unknown", ""))
    return {
        "last": last, "raw": raw, "reversed": rev, "text": text,
        "equipment": equipment, "country": country,
        "service_interval": service, "speed_pulses": speed,
        "country_name": cname, "country_description": cdesc,
        "repeat_ok": repeat_ok,
    }


def decode_vehicle_type(b: bytes, fam: str) -> Tuple[int, str]:
    off, _ = LAYOUTS[fam]["fields"]["vehicle_type"]
    v = b[off]
    names = {0x00: "Golf (also one Passat 846MM and Transporter 06 00 in the field map)",
             0x01: "Passat",
             0x0A: "Passat W8",
             0x07: "Sharan",
             0x29: "Sharan (alternate)",
             0x06: "Transporter",
             0x24: "Seat Leon",
             0x35: "Octavia",
             0x3B: "Superb",
             0x42: "wagon/variant (car-image override, full-FIS only)",
             0x3C: "pickup (car-image override, full-FIS only)",
             0x48: "Ford Galaxy"}
    return v, names.get(v, "unknown")


def decode_can_source(b: bytes, fam: str) -> Tuple[int, str]:
    off, _ = LAYOUTS[fam]["fields"]["can_source"]
    v = b[off]
    names = {0x80: "normal: coolant temp and speed via hardware",
             0x81: "speed via CAN, coolant temp via hardware (cruise control may not work)",
             0x82: "speed via hardware, coolant temp via CAN (W8 / 3B0920849-type per map)",
             0x83: "speed and coolant temp via CAN (cruise control may not work)"}
    return v, names.get(v, "unknown/other")


def decode_coding(b: bytes, fam: str) -> Tuple[int, bytes, bytes]:
    loff, _ = LAYOUTS[fam]["fields"]["coding_last"]
    coff, clen = LAYOUTS[fam]["fields"]["coding"]
    last = b[loff]
    raw = bytes(b[coff:coff + clen])
    return last, raw, raw[::-1]


ROM_SUBTYPES = {
    ("VWK501", "88A6"): "VWK501LL",
    ("VWK501", "00A7"): "VWK501LL",
    ("VWK501", "10A4"): "VWK501MH",
    ("VWK501", "92A3"): "VWK501MH",
    ("VWK501", "00A4"): "VWK501MH",
    ("VWK503", "00B1"): "VWK503LL",
    ("VWK503", "00AE"): "VWK503MH",
    ("VWK503", "00AB"): "VWK503MH",
}

MODEL_LABELS = {
    0x00: "VW Golf / other",
    0x01: "VW Passat",
    0x0A: "VW Passat W8",
    0x07: "VW Sharan",
    0x29: "VW Sharan",
    0x06: "VW Transporter",
    0x24: "Seat Leon",
    0x35: "Skoda Octavia",
    0x3B: "Skoda Superb",
    0x42: "VW wagon / variant",
    0x3C: "VW pickup",
    0x48: "Ford Galaxy",
}

SERVICE_INTERVAL_MODES = {
    0: "fixed service intervals, no oil level/temperature sensor",
    1: "flexible service intervals, oil level/temperature sensor",
    2: "fixed service intervals, oil level/temperature sensor",
    3: "no service intervals (USA/Canada)",
}


def format_part_number(panel: str) -> str:
    s = (panel or "").strip()
    if not s:
        return "(blank)"
    if " " in s:
        return s
    if len(s) >= 10:
        return f"{s[:3]} {s[3:6]} {s[6:9]} {s[9:]}"
    return s


def format_vdo_version(version: str) -> str:
    m = re.search(r"V(\d{2})", version or "")
    return f"VDO V{m.group(1)}" if m else (version or "unknown")


def format_skc(skc: int) -> str:
    return f"{skc:04d}"


def format_hex_groups(data: bytes, width: int = 4) -> str:
    return " ".join(data[i:i + width].hex(" ").upper()
                    for i in range(0, len(data), width))


def decode_immo_key(b: bytes, fam: str) -> dict:
    copies = immo_key_copies(b, fam)
    raw = copies[0] if copies else b""
    display = raw.rstrip(b"\xff")
    return {"raw": raw, "display": display, "present": bool(display)}


def decode_key_data(b: bytes, fam: str) -> dict:
    bank1, bank2 = key_banks(b, fam)
    kc_off = LAYOUTS[fam]["fields"]["keycount"][0]
    adapted = b[kc_off] & 0x0F
    slots = []
    for i, (top, bottom) in enumerate(zip(bank1, bank2)):
        slots.append({
            "slot": i + 1,
            "top": top,
            "bottom": bottom,
            "full": top + bottom,
            "adapted": i < adapted,
        })
    return {"adapted": adapted, "slots": slots}


def decode_service_interval(b: bytes, fam: str) -> dict:
    off, _ = LAYOUTS[fam]["fields"]["service"]
    raw = bytes(b[off:off + 18])
    days_since = int.from_bytes(raw[2:4], "little")
    km_since = int.from_bytes(raw[4:6], "little") * 100
    interval_days = int.from_bytes(raw[14:16], "little")
    code = raw[12]
    max_km = raw[13] * 1000
    min_km = raw[11] * 1000
    threshold_km = raw[16] * 100
    secondary_threshold_km = raw[17] * 100
    return {
        "offset": off, "raw": raw,
        "days_since": days_since,
        "km_since": km_since,
        "interval_days": interval_days,
        "code": code,
        "min_km": min_km,
        "max_km": max_km,
        "threshold_km": threshold_km,
        "secondary_threshold_km": secondary_threshold_km,
        "reset_flag": raw[10],
        "unknown_words": (int.from_bytes(raw[6:8], "little"),
                          int.from_bytes(raw[8:10], "little")),
    }


def decode_map_words(b: bytes, fam: str, field: str, count: int) -> List[int]:
    off, _ = LAYOUTS[fam]["fields"][field]
    return [int.from_bytes(b[off + i * 2:off + i * 2 + 2], "little")
            for i in range(count)]


# Standard scale values observed across the VWK501/VWK503 dump corpus.  The
# Editor exposes these as menu choices; arbitrary positive targets are still
# accepted by set_speed_scale/set_tach_scale for calibration work.
SPEED_SCALE_OPTIONS = (220, 260, 280, 290)
TACH_SCALE_OPTIONS = (5500, 7000, 7500)


def decode_scaling(b: bytes, fam: str) -> dict:
    speed_map = decode_map_words(b, fam, "speed_map", 8)
    speed_steps = decode_map_words(b, fam, "speed_steps", 8)
    rpm_curve = decode_map_words(b, fam, "rpm_curve", 4)
    rpm_steps = decode_map_words(b, fam, "rpm_steps", 4)
    speed_max = max(speed_map) if speed_map else 0
    tach_max = max(rpm_curve) if rpm_curve else 0
    # Derived formulas: the main scaling display is derived from the
    # last speed/RPM point, rounded to the nearest 10 km/h or 500 rpm.
    speed_scale = int(round((speed_map[-1] / 16.0) / 10.0) * 10) if speed_map else None
    tach_scale = int(round(rpm_curve[-1] / 500.0) * 500) if rpm_curve else None
    return {
        "speed_map": speed_map,
        "speed_steps": speed_steps,
        "tach_map": rpm_curve + rpm_steps,
        "rpm_curve": rpm_curve,
        "rpm_steps": rpm_steps,
        "speed_max": speed_max,
        "tach_max": tach_max,
        "speed_scale": speed_scale,
        "tach_scale": tach_scale,
    }


def decode_speed_curve(b: bytes, fam: str) -> dict:
    words = decode_map_words(b, fam, "speed_map", 8)
    steps = decode_map_words(b, fam, "speed_steps", 8)
    return {"kmh": [w / 16.0 for w in words], "steps": steps,
            "kmh_raw": words, "speed_scale": decode_scaling(b, fam)["speed_scale"]}


def decode_rpm_curve(b: bytes, fam: str) -> dict:
    curve = decode_map_words(b, fam, "rpm_curve", 4)
    steps = decode_map_words(b, fam, "rpm_steps", 4)
    return {"rpm": curve, "steps": steps,
            "tach_scale": decode_scaling(b, fam)["tach_scale"]}


BIT_FLAG_NAMES = (
    "cruise", "glow_plug", "auto_gear", "navi_can", "outside_temp_can",
    "speed_warning", "forgotten_light_warning", "speed_signal_can",
    "brake_pedal_display",
)


def decode_mod_flags(b: bytes, fam: str) -> dict:
    out = {}
    for name in BIT_FLAG_NAMES:
        off, mask = LAYOUTS[fam][name]
        out[name] = {"addr": off, "mask": mask, "raw": b[off],
                     "on": bool(b[off] & mask)}
    ds = LAYOUTS[fam]["door_status"]
    out["door_status_can"] = {
        "addr": ds["addr"], "raw": b[ds["addr"]],
        "on": b[ds["addr"]] == ds["on"],
    }
    return out


def decode_warning_sounds(b: bytes, fam: str) -> dict:
    off, _ = LAYOUTS[fam]["fields"]["warning_sounds"]
    raw = bytes(b[off:off + 4])
    flags = decode_mod_flags(b, fam)
    return {
        "offset": off, "raw": raw,
        "beep_hz": raw[0], "gong_hz": raw[1],
        "beep_volume": raw[2], "gong_volume": raw[3],
        "speed_warning": flags["speed_warning"]["on"],
        "forgotten_light_warning": flags["forgotten_light_warning"]["on"],
    }


def decode_fuel_gauge(b: bytes, fam: str) -> dict:
    shift = b[LAYOUTS[fam]["fields"]["fuel_shift"][0]]
    woff, _ = LAYOUTS[fam]["fields"]["fuel_warning"]
    warning = bytes(b[woff:woff + 4])
    words = decode_map_words(b, fam, "fuel_curve", 16)
    return {
        "shift_raw": shift,
        "shift_liters": (shift - 128) / 4.0,
        "fuel_warning": warning,
        "refuel_warning_liters": warning[0] / 8.0,
        "volumes": [x / 8.0 for x in words[:8]],
        "positions": words[8:],
    }


def decode_coolant_gauge(b: bytes, fam: str) -> dict:
    woff, _ = LAYOUTS[fam]["fields"]["coolant_warnings"]
    warning = bytes(b[woff:woff + 4])
    words = decode_map_words(b, fam, "coolant_curve", 12)
    return {
        "first_warning": warning[1],
        "second_warning": warning[3],
        "warning_raw": warning,
        "temperatures": [x / 8.0 for x in words[:6]],
        "positions": words[6:],
    }


PLATFORM_MODELS = {
    "A4": "VW Golf 4 / Bora",
    "B5": "VW Passat",
    "W8": "VW Passat W8",
    "M7": "Seat Alhambra",
    "M3": "VW Sharan",
    "A+": "Skoda Octavia",
    "SB": "Skoda Superb",
    "S5": "Seat Toledo",
}


def decode_dump_info(b: bytes, fam: str) -> dict:
    panel, version = decode_panel(b, fam)
    patch = parse_patch(b, fam)
    rom_id = patch.get("rom_id") if patch.get("valid") else None
    subtype = ROM_SUBTYPES.get((fam, rom_id), "unknown")
    vt_off, _ = LAYOUTS[fam]["fields"]["vehicle_type"]
    platform = (version or "").strip()[:2]
    model = PLATFORM_MODELS.get(platform) or MODEL_LABELS.get(b[vt_off], "unknown")
    vdo = format_vdo_version(version)
    summary = f"{model} / {subtype} / {vdo}"
    return {
        "panel": panel, "version": version, "rom_id": rom_id,
        "subtype": subtype, "model": model, "vdo": vdo,
        "summary": summary, "patch": patch,
    }


def _write_ascii(b: bytearray, fam: str, field: str, value: str,
                 exact: bool = False) -> str:
    off, ln = LAYOUTS[fam]["fields"][field]
    value = (value or "").strip()
    if exact:
        if len(value) != ln:
            raise ValueError(f"{field} must be exactly {ln} characters")
    else:
        if len(value) > ln:
            raise ValueError(f"{field} must be at most {ln} characters")
        value = value.ljust(ln)
    try:
        raw = value.encode("ascii")
    except UnicodeEncodeError:
        raise ValueError(f"{field} must be ASCII")
    b[off:off + ln] = raw
    return f"{field} at 0x{off:03X}: {value!r}"


def set_odometer(b: bytearray, fam: str, km: int) -> str:
    if km < 0:
        raise ValueError("odometer must not be negative")
    if km % 2:
        raise ValueError("odometer is stored in 2 km units; use an even value")
    units = km // 2
    base = units // 8
    extra = units % 8
    if base > 0xFFFF:
        raise ValueError("odometer is too large for the 16-bit counter layout")
    off, _ = LAYOUTS[fam]["fields"]["odometer"]
    start = off + 7
    old_km, _ = odometer_km(b, fam)
    words = []
    for i in range(8):
        value = 0xFFFF - (base + (1 if i < extra else 0))
        words.append(value)
        b[start + i * 2:start + i * 2 + 2] = value.to_bytes(2, "little")
    return (f"odometer at 0x{start:03X}: {old_km:,} -> {km:,} km "
            "(the 7-byte odometer prefix is preserved)")


def set_vin1(b: bytearray, fam: str, value: str) -> str:
    return _write_ascii(b, fam, "vin1", value)


def set_vin2(b: bytearray, fam: str, value: str) -> str:
    return _write_ascii(b, fam, "vin2", value)


def set_skc(b: bytearray, fam: str, value: int) -> str:
    if not 0 <= value <= 0xFFFF:
        raise ValueError("SKC must be 0..65535")
    off, ln = LAYOUTS[fam]["fields"]["skc"]
    old = bytes(b[off:off + ln])
    raw = value.to_bytes(2, "little") * 3
    b[off:off + ln] = raw
    return (f"SKC at 0x{off:03X}: {old.hex(' ').upper()} -> "
            f"{raw.hex(' ').upper()} ({value:04d})")


def set_immo_id(b: bytearray, fam: str, value: str) -> str:
    value = (value or "").strip().replace(" ", "")
    if len(value) != 14:
        raise ValueError("immobilizer ID must be exactly 14 characters")
    try:
        raw = value.encode("ascii")
    except UnicodeEncodeError:
        raise ValueError("immobilizer ID must be ASCII")
    off, ln = LAYOUTS[fam]["fields"]["immo_id"]
    b[off:off + ln] = raw * 3
    return f"immobilizer ID at 0x{off:03X}: {value} (written to all three copies)"


def set_immo_key(b: bytearray, fam: str, value: str) -> str:
    value = (value or "").strip().replace(" ", "")
    if len(value) not in (14, 16):
        raise ValueError("immobilizer key must be 14 hexadecimal characters "
                         "(a trailing 8th byte may be included, 16 characters)")
    try:
        key = bytes.fromhex(value)[:7]
    except ValueError:
        raise ValueError("immobilizer key must be 14 hexadecimal characters")
    off, _ = LAYOUTS[fam]["fields"]["immo_key"]
    for i in range(3):
        b[off + i * 8:off + i * 8 + 7] = key
    return (f"immobilizer key at 0x{off:03X}: {key.hex(' ').upper()} "
            "(written to all three copies; the 8th byte is preserved)")


def set_keycount(b: bytearray, fam: str, count: int) -> str:
    if not 0 <= count <= 8:
        raise ValueError("adapted-key count must be 0..8")
    off, ln = LAYOUTS[fam]["fields"]["keycount"]
    old = bytes(b[off:off + ln])
    for i in range(ln):
        b[off + i] = (b[off + i] & 0xF0) | count
    return (f"key-count low nibble at 0x{off:03X}: {old.hex(' ').upper()} -> "
            f"{bytes(b[off:off + ln]).hex(' ').upper()} (high nibble preserved)")


def set_part_number(b: bytearray, fam: str, value: str) -> str:
    return _write_ascii(b, fam, "panel", value)


def set_soft_coding(b: bytearray, fam: str, value: str) -> str:
    s = str(value or "").strip()
    if not s.isdigit() or len(s) not in (4, 5):
        raise ValueError("coding must be 4 or 5 decimal digits")
    s = s.zfill(5)
    equipment = int(s[:2])
    country = int(s[2])
    service = int(s[3])
    speed = int(s[4])
    off, ln = LAYOUTS[fam]["fields"]["coding"]
    loff, _ = LAYOUTS[fam]["fields"]["coding_last"]
    old = bytes(b[off:off + ln])
    b[off + 0] = (b[off + 0] & 0xF0) | speed
    b[off + 1] = (b[off + 1] & 0xF0) | service
    b[off + 2] = (b[off + 2] & 0xF0) | country
    b[off + 3] = equipment
    b[loff] = (speed << 4) | speed
    return (f"soft coding at 0x{off:03X}: {old.hex(' ').upper()} -> "
            f"{bytes(b[off:off + ln]).hex(' ').upper()} ({s})")


def set_service_interval(b: bytearray, fam: str, interval_days: int = None,
                         min_km: int = None, max_km: int = None,
                         threshold_km: int = None, days_since: int = None,
                         km_since: int = None) -> str:
    off, _ = LAYOUTS[fam]["fields"]["service"]
    changes = []
    if interval_days is not None:
        if not 0 <= interval_days <= 0xFFFF:
            raise ValueError("service interval days must be 0..65535")
        b[off + 14:off + 16] = interval_days.to_bytes(2, "little")
        changes.append(f"interval_days={interval_days}")
    if min_km is not None:
        if min_km % 1000 or not 0 <= min_km <= 255000:
            raise ValueError("service minimum must be 0..255000 km in 1000 km steps")
        b[off + 11] = min_km // 1000
        changes.append(f"min_km={min_km}")
    if max_km is not None:
        if max_km % 1000 or not 0 <= max_km <= 255000:
            raise ValueError("service maximum must be 0..255000 km in 1000 km steps")
        b[off + 13] = max_km // 1000
        changes.append(f"max_km={max_km}")
    if threshold_km is not None:
        if threshold_km % 100 or not 0 <= threshold_km <= 25500:
            raise ValueError("service warning threshold must be 0..25500 km in 100 km steps")
        threshold_byte = threshold_km // 100
        b[off + 16] = threshold_byte
        secondary = int(round(threshold_byte * 2.0 / 3.0))
        b[off + 17] = min(0xFF, secondary)
        changes.append(f"threshold_km={threshold_km}")
    if days_since is not None:
        if not 0 <= days_since <= 0xFFFF:
            raise ValueError("days since service must be 0..65535")
        b[off + 2:off + 4] = days_since.to_bytes(2, "little")
        changes.append(f"days_since={days_since}")
    if km_since is not None:
        if km_since < 0 or km_since % 100 or km_since > 0xFFFF * 100:
            raise ValueError("km since service must be 0..6553500 in 100 km steps")
        b[off + 4:off + 6] = (km_since // 100).to_bytes(2, "little")
        changes.append(f"km_since={km_since}")
    if not changes:
        raise ValueError("no service interval values supplied")
    new_min = b[off + 11] * 1000
    new_max = b[off + 13] * 1000
    if new_min > new_max:
        raise ValueError("service interval minimum must not exceed maximum")
    return f"service interval at 0x{off:03X}: " + ", ".join(changes)


def service_reset(b: bytearray, fam: str) -> str:
    off, _ = LAYOUTS[fam]["fields"]["service"]
    b[off + 2:off + 10] = b"\x00" * 8
    b[off + 10] = 0xFF
    return (f"service reset at 0x{off:03X}: days/km since service and the six "
            "unknown bytes cleared; reset flag set to 0xFF")


def set_warning_sounds(b: bytearray, fam: str, beep_hz: int, gong_hz: int,
                       beep_volume: int, gong_volume: int) -> str:
    vals = [beep_hz, gong_hz, beep_volume, gong_volume]
    for name, value in zip(("beep_hz", "gong_hz", "beep_volume", "gong_volume"), vals):
        if not 0 <= value <= 255:
            raise ValueError(f"{name} must be 0..255")
    off, _ = LAYOUTS[fam]["fields"]["warning_sounds"]
    b[off:off + 4] = bytes(vals)
    return f"warning sounds at 0x{off:03X}: {bytes(vals).hex(' ').upper()}"


def set_mod_flag(b: bytearray, fam: str, name: str, on: bool) -> str:
    if name not in BIT_FLAG_NAMES:
        raise ValueError(f"unknown modification flag {name}")
    off, mask = LAYOUTS[fam][name]
    old = b[off]
    if on:
        b[off] |= mask
    else:
        b[off] &= (~mask) & 0xFF
    return f"{name} at 0x{off:03X}: 0x{old:02X} -> 0x{b[off]:02X} ({'on' if on else 'off'})"


def set_door_status_can(b: bytearray, fam: str, on: bool) -> str:
    cfg = LAYOUTS[fam]["door_status"]
    new = cfg["on"] if on else cfg["off"]
    old = b[cfg["addr"]]
    b[cfg["addr"]] = new
    return f"door-status via CAN at 0x{cfg['addr']:03X}: 0x{old:02X} -> 0x{new:02X}"


def set_fuel_settings(b: bytearray, fam: str, shift_raw: int = None,
                      refuel_liters: float = None) -> str:
    changes = []
    if shift_raw is not None:
        if not 0 <= shift_raw <= 255:
            raise ValueError("fuel shift must be 0..255")
        off, _ = LAYOUTS[fam]["fields"]["fuel_shift"]
        b[off] = shift_raw
        changes.append(f"shift={shift_raw} ({(shift_raw - 128) / 4.0:+.2f} L)")
    if refuel_liters is not None:
        if refuel_liters < 0 or refuel_liters > 29.875:
            raise ValueError("refuel warning must be 0..29.875 L")
        raw = int(round(refuel_liters * 8.0))
        if raw + 16 > 255:
            raise ValueError("refuel warning exceeds the byte range with the +2 L secondary value")
        off, _ = LAYOUTS[fam]["fields"]["fuel_warning"]
        b[off:off + 4] = bytes([raw, raw + 16, raw, raw + 16])
        changes.append(f"refuel_warning={raw / 8.0:.3f} L")
    if not changes:
        raise ValueError("no fuel settings supplied")
    return "fuel gauge: " + ", ".join(changes)


def set_fuel_curve(b: bytearray, fam: str, volumes, positions) -> str:
    if len(volumes) != 8 or len(positions) != 8:
        raise ValueError("fuel curve needs 8 volumes and 8 positions")
    vol_words = [int(round(float(v) * 8.0)) for v in volumes]
    pos_words = [int(round(float(v))) for v in positions]
    for w in vol_words + pos_words:
        if not 0 <= w <= 0xFFFF:
            raise ValueError("fuel curve value outside 16-bit range")
    off, _ = LAYOUTS[fam]["fields"]["fuel_curve"]
    for i, w in enumerate(vol_words + pos_words):
        b[off + i * 2:off + i * 2 + 2] = w.to_bytes(2, "little")
    return f"fuel curve at 0x{off:03X}: 8 volume + 8 position words updated"


def set_coolant_thresholds(b: bytearray, fam: str, first_warning: int = None,
                           second_warning: int = None) -> str:
    off, _ = LAYOUTS[fam]["fields"]["coolant_warnings"]
    changes = []
    if first_warning is not None:
        if not 6 <= first_warning <= 254:
            raise ValueError("first coolant warning must be 6..254 C")
        b[off + 0] = first_warning - 6
        b[off + 1] = first_warning
        b[off + 2] = first_warning + 1
        changes.append(f"first={first_warning} C")
    if second_warning is not None:
        if not 0 <= second_warning <= 255:
            raise ValueError("second coolant warning must be 0..255 C")
        b[off + 3] = second_warning
        changes.append(f"second={second_warning} C")
    if not changes:
        raise ValueError("no coolant warning thresholds supplied")
    return f"coolant warnings at 0x{off:03X}: " + ", ".join(changes)


def set_coolant_curve(b: bytearray, fam: str, temperatures, positions) -> str:
    if len(temperatures) != 6 or len(positions) != 6:
        raise ValueError("coolant curve needs 6 temperatures and 6 positions")
    temp_words = [int(round(float(v) * 8.0)) for v in temperatures]
    pos_words = [int(round(float(v))) for v in positions]
    for w in temp_words + pos_words:
        if not 0 <= w <= 0xFFFF:
            raise ValueError("coolant curve value outside 16-bit range")
    off, _ = LAYOUTS[fam]["fields"]["coolant_curve"]
    for i, w in enumerate(temp_words + pos_words):
        b[off + i * 2:off + i * 2 + 2] = w.to_bytes(2, "little")
    return f"coolant curve at 0x{off:03X}: 6 temperature + 6 position words updated"


def set_speed_curve(b: bytearray, fam: str, kmh, steps) -> str:
    if len(kmh) != 8 or len(steps) != 8:
        raise ValueError("speed curve needs 8 km/h points and 8 stepper positions")
    speed_words = [int(round(float(v) * 16.0)) for v in kmh]
    step_words = [int(round(float(v))) for v in steps]
    for w in speed_words + step_words:
        if not 0 <= w <= 0xFFFF:
            raise ValueError("speed curve value outside 16-bit range")
    off, _ = LAYOUTS[fam]["fields"]["speed_map"]
    soff, _ = LAYOUTS[fam]["fields"]["speed_steps"]
    for i, w in enumerate(speed_words):
        b[off + i * 2:off + i * 2 + 2] = w.to_bytes(2, "little")
        b[soff + i * 2:soff + i * 2 + 2] = step_words[i].to_bytes(2, "little")
    return f"speed curve at 0x{off:03X}/0x{soff:03X}: 8 km/h + 8 stepper words updated"


def set_rpm_curve(b: bytearray, fam: str, rpm, steps) -> str:
    if len(rpm) != 4 or len(steps) != 4:
        raise ValueError("RPM curve needs 4 RPM points and 4 stepper positions")
    rpm_words = [int(round(float(v))) for v in rpm]
    step_words = [int(round(float(v))) for v in steps]
    for w in rpm_words + step_words:
        if not 0 <= w <= 0xFFFF:
            raise ValueError("RPM curve value outside 16-bit range")
    off, _ = LAYOUTS[fam]["fields"]["rpm_curve"]
    soff, _ = LAYOUTS[fam]["fields"]["rpm_steps"]
    for i, w in enumerate(rpm_words):
        b[off + i * 2:off + i * 2 + 2] = w.to_bytes(2, "little")
        b[soff + i * 2:soff + i * 2 + 2] = step_words[i].to_bytes(2, "little")
    return f"RPM curve at 0x{off:03X}/0x{soff:03X}: 4 RPM + 4 stepper words updated"


def set_speed_scale(b: bytearray, fam: str, target_scale) -> str:
    """Proportionally rescale the speed-axis calibration for a new scale.

    The stepper-position curve is deliberately left untouched: the existing
    needle geometry stays the same while the km/h values at those positions are
    scaled so the derived scale becomes the selected one.
    """
    current = decode_scaling(b, fam)
    old_scale = current["speed_scale"]
    if old_scale is None:
        raise ValueError("speed scale is unavailable for this dump")
    try:
        target = float(target_scale)
    except (TypeError, ValueError):
        raise ValueError("speed scale must be a number")
    if target <= 0:
        raise ValueError("speed scale must be greater than zero")
    factor = target / float(old_scale)
    words = [int(round(w * factor)) for w in current["speed_map"]]
    if any(not 0 <= w <= 0xFFFF for w in words):
        raise ValueError("scaled speed curve value outside 16-bit range")
    set_speed_curve(b, fam, [w / 16.0 for w in words],
                    current["speed_steps"])
    new_scale = decode_scaling(b, fam)["speed_scale"]
    return (f"speed scale {old_scale} -> {target:g} km/h: speed-axis x{factor:.4f}, "
            f"stepper curve unchanged; derived scale {new_scale} km/h")


def set_tach_scale(b: bytearray, fam: str, target_scale) -> str:
    """Proportionally rescale the RPM-axis calibration for a new tach scale."""
    current = decode_scaling(b, fam)
    old_scale = current["tach_scale"]
    if old_scale is None:
        raise ValueError("tach scale is unavailable for this dump")
    try:
        target = float(target_scale)
    except (TypeError, ValueError):
        raise ValueError("tach scale must be a number")
    if target <= 0:
        raise ValueError("tach scale must be greater than zero")
    factor = target / float(old_scale)
    words = [int(round(w * factor)) for w in current["rpm_curve"]]
    if any(not 0 <= w <= 0xFFFF for w in words):
        raise ValueError("scaled RPM curve value outside 16-bit range")
    set_rpm_curve(b, fam, words, current["rpm_steps"])
    new_scale = decode_scaling(b, fam)["tach_scale"]
    return (f"tach scale {old_scale} -> {target:g} rpm: RPM-axis x{factor:.4f}, "
            f"stepper curve unchanged; derived scale {new_scale} rpm")


def decode_feature_flags(b: bytes, fam: str) -> Dict[str, dict]:
    L = LAYOUTS[fam]
    out: Dict[str, dict] = {}

    def bit(name: str, cfg) -> None:
        off, mask = cfg
        out[name] = {"addr": off, "raw": b[off], "on": bool(b[off] & mask),
                     "mask": mask}

    bit("distance_to_empty", L["dte"])
    bit("avg_fuel_15_5", L["avg_fuel"])
    bit("multiwheel_can", L["multiwheel"])
    bit("rear_door_warning", L["rear_door"])
    bit("cruise_lamp", L["cruise"])

    g = L["g266"]
    out["g266"] = {"addr": g, "raw": b[g],
                   "disabled": b[g] == L["g266_disabled"]}
    ot = L["outside_temp"]
    out["outside_temp"] = {"addr": ot, "raw": b[ot]}
    bi = L["blackice"]
    out["blackice_warning"] = {"addr": bi["addr"], "raw": b[bi["addr"]],
                               "disabled": b[bi["addr"]] == bi["disabled"]}
    gm = L["gong_manner"]
    out["gong_manner"] = {"a": gm["a"], "b": gm["b"], "raw_a": b[gm["a"]],
                          "raw_b": b[gm["b"]],
                          "on": b[gm["a"]] == gm["on_a"] and b[gm["b"]] == gm["on_b"]}
    w = L["welcome"]
    out["welcome"] = {"addr": w, "raw": b[w],
                      "enabled": b[w] == 0x6B, "present": b[w] == 0x02}
    if L["current_mileage"] is not None:
        off, mask = L["current_mileage"]
        out["current_mileage"] = {"addr": off, "raw": b[off],
                                  "on": bool(b[off] & mask)}
    else:
        out["current_mileage"] = None
    sb = decode_seat_belt(b, fam)
    out["seat_belt"] = {"label": sb}
    return out


# ---------------------------------------------------------------------------
# Immobilizer diagnostics
# ---------------------------------------------------------------------------

STATUS_NAMES = {
    0: "unknown / not adapted",
    1: "new cluster / automatic key-matching state (reported)",
    4: "new or replacement cluster, not matched/adapted",
    5: "customer-service locked, adaptation data programmed",
    6: "immobilizer adapted, normal operating condition",
    7: "key adaptation in progress",
}


def immo_diagnosis(b: bytes, fam: str) -> dict:
    L = LAYOUTS[fam]
    kc_off = L["fields"]["keycount"][0]
    st_off = L["fields"]["immo_status"][0]
    kc = bytes(b[kc_off:kc_off + 3])
    st = bytes(b[st_off:st_off + 3])
    bank1, bank2 = key_banks(b, fam)
    # Key storage is two 32-byte banks of 4-byte halves (see EEPROM.md).
    # Count non-erased halves.  A key half can legitimately contain an FF byte,
    # so do not require four non-FF bytes; an occasional stray/corrupt word is
    # reported as a count warning rather than treated as a hard failure.
    n1 = sum(1 for x in bank1 if x != b"\xff" * 4)
    n2 = sum(1 for x in bank2 if x != b"\xff" * 4)
    ikc = immo_key_copies(b, fam)
    ik_present = any(x != b"\xff" * 8 for x in ikc)
    ids = immo_ids(b, fam)
    low = st[0] & 0x0F
    msg_off = bool(st[0] & 0x10)
    keys_present = n1 > 0 and n2 > 0
    adapted = (low == 6 and keys_present and ik_present)
    reasons = []
    warnings = []
    if low != 6:
        reasons.append(f"immo status low nibble is {low} ({STATUS_NAMES.get(low, 'unknown')})")
    if not keys_present:
        reasons.append("no complete key ID entries stored")
    if not ik_present:
        reasons.append("no immobilizer key stored")
    if not keys_present:
        pass
    elif n1 != n2:
        warnings.append(f"key banks disagree ({n1} vs {n2} non-empty key entries)")
    if keys_present and n1 != (kc[0] & 0x0F):
        warnings.append(f"key-count low nibble ({kc[0] & 0x0F}) != non-empty key entries in bank1 ({n1})")
    if len(set(kc)) != 1:
        warnings.append(f"key-count copies differ: {kc.hex(' ').upper()}")
    if len(set(st)) != 1:
        warnings.append(f"immo-status copies differ: {st.hex(' ').upper()}")
    if len(set(ids)) != 1:
        warnings.append(f"immo-ID copies differ: {ids}")
    return {
        "keycount": kc, "status": st, "status_low": low,
        "status_name": STATUS_NAMES.get(low, "unknown"),
        "message_off": msg_off, "keys_bank1": n1, "keys_bank2": n2,
        "keys_present": keys_present,
        "immo_key_present": ik_present, "immo_id": ids[0],
        "adapted": adapted, "reasons": reasons, "warnings": warnings,
        "raw_immo_key": bytes(b[L["fields"]["immo_key"][0]:
                                  L["fields"]["immo_key"][0] + 8]).hex().upper(),
    }


# ---------------------------------------------------------------------------
# Memory-patch module parser
# ---------------------------------------------------------------------------

def parse_patch(b: bytes, fam: str) -> dict:
    off = LAYOUTS[fam]["fields"]["patch"][0]
    h = bytes(b[off:off + 6])
    if len(h) != 6:
        return {"valid": False, "reasons": ["patch header outside dump"]}
    h0, h1, h2, h3, h4, h5 = h
    dl = h1 & 0x7F
    cl = h2 | (h3 << 8)
    total = 6 + cl + dl
    reasons = []
    if h0 == h1:
        reasons.append("H0 == H1 (no patch / invalid)")
    if dl <= 3:
        reasons.append("data length <= 3")
    if dl % 4 != 2:
        reasons.append("data length is not 2 mod 4")
    if (cl + dl) % 2 != 0:
        reasons.append("code+data length is odd")
    if ((h2 + h3 + dl) & 0xFF) == 0:
        reasons.append("code+data length sum is 0")
    if off + total > len(b):
        reasons.append("patch block extends past the EEPROM")
    patches: List[Tuple[int, int]] = []
    code = b""
    data = b""
    trailer = b""
    trailer_val = None
    trailer_ok = None
    trailer_exact = None
    if not reasons:
        s = ((h1 & 0x7F) + h2 + h3 + h4 + h5 +
             sum(b[off + 6:off + total])) & 0xFF
        expected = s
        if s == (h1 & 0x7F):
            # The complement is used in this case.
            expected = (-s) & 0xFF
        if h0 != expected:
            reasons.append(f"H0 checksum mismatch (H0={h0:02X}, calculated={expected:02X})")
        code = bytes(b[off + 6:off + 6 + cl])
        data = bytes(b[off + 6 + cl:off + total])
        trailer = data[-2:] if len(data) >= 2 else b""
        if len(data) >= 2:
            trailer_val = (data[-2] << 8) | data[-1]
        for i in range((dl - 2) // 4 if dl >= 2 else 0):
            rec = data[i * 4:i * 4 + 4]
            if len(rec) == 4:
                patches.append(((rec[0] << 16) | (rec[1] << 8) | rec[2], rec[3]))
        n = len(patches)
        if trailer_val is not None:
            required_mask = (1 << (n + 1)) - 1
            trailer_exact = (trailer_val == required_mask)
            # Some known patches enable the full 6-slot mask
            # (0x7F) while carrying only 5 records.  Accept a superset mask as
            # long as it covers every record; report exactness separately.
            trailer_ok = ((trailer_val & required_mask) == required_mask)
    return {
        "valid": not reasons,
        "reasons": reasons,
        "offset": off,
        "header": h,
        "h0": h0, "h1": h1, "h2": h2, "h3": h3, "h4": h4, "h5": h5,
        "data_len": dl, "code_len": cl, "total": total,
        "rom_id": f"{h4:02X}{h5:02X}",
        "always_flag": bool(h1 & 0x80),
        "code": code, "data": data, "trailer": trailer,
        "trailer_value": trailer_val, "trailer_ok": trailer_ok,
        "trailer_exact": trailer_exact,
        "patches": patches,
    }


def parse_patch_bytes(patch: bytes, fam: str) -> dict:
    """Validate a standalone patch block against the family's patch area."""
    off = LAYOUTS[fam]["fields"]["patch"][0]
    if len(patch) < 6:
        return {"valid": False, "reasons": ["patch shorter than the 6-byte header"]}
    if len(patch) > EEPROM_SIZE - off:
        return {"valid": False, "reasons": ["patch longer than the EEPROM patch area"]}
    h1 = patch[1]
    total = 6 + (patch[2] | (patch[3] << 8)) + (h1 & 0x7F)
    if len(patch) < total:
        reasons = [f"patch has {len(patch)} bytes but its header declares {total}"]
        return {"valid": False, "reasons": reasons}
    tmp = bytearray(EEPROM_SIZE)
    tmp[off:off + len(patch)] = patch
    info = parse_patch(tmp, fam)
    if info.get("valid") and not info.get("trailer_ok"):
        info["valid"] = False
        info.setdefault("reasons", []).append(
            "trailer does not match the number of ROM-patch records")
    return info


def apply_patch_block(b: bytearray, fam: str, patch: bytes,
                      expected_rom: Optional[str] = None,
                      require_existing: bool = True,
                      check_display: bool = False,
                      write_length: Optional[int] = None) -> str:
    """Write a validated patch block into the EEPROM patch area.

    This is the common implementation for the needle-sweep patch and the generic
    `apply-patch` command.  It refuses to overwrite an existing
    patch unless the ROM IDs match, and never writes an invalid block.
    """
    off = LAYOUTS[fam]["fields"]["patch"][0]
    info = parse_patch_bytes(patch, fam)
    if not info.get("valid"):
        raise ClusterError("patch block is invalid: " +
                           "; ".join(info.get("reasons", ["unknown"])))
    total = int(info["total"])
    write_len = total if write_length is None else int(write_length)
    if not total <= write_len <= len(patch):
        raise ClusterError(
            f"write length {write_len} is outside the patch's validated range "
            f"({total}..{len(patch)})")
    new = bytes(patch[:write_len])
    old = parse_patch(b, fam)
    if require_existing and not old.get("valid"):
        raise ClusterError(
            "target has no valid existing patch block; the ROM ID cannot be confirmed. "
            "Do not proceed without a known ROM ID.")
    expected = expected_rom.upper() if expected_rom is not None else None
    if expected is not None and info["rom_id"] != expected:
        raise ClusterError(f"patch ROM ID {info['rom_id']} does not match expected {expected}")
    if old.get("valid"):
        if expected is not None and old["rom_id"] != expected:
            raise ClusterError(
                f"target's existing patch ROM ID {old['rom_id']} does not match expected {expected}")
        if expected is None and old["rom_id"] != info["rom_id"]:
            raise ClusterError(
                f"patch ROM ID {info['rom_id']} does not match target's existing patch "
                f"ROM ID {old['rom_id']}")
    if check_display:
        dt = decode_display_type(b, fam)
        if dt["hi"] not in (4, 8):
            raise ClusterError(
                "this patch requires a Midline/Highline display (half-FIS or full-FIS); "
                f"found display type {dt['hi_name']}")
    b[off:off + write_len] = new
    after = parse_patch(b, fam)
    if not after.get("valid") or after.get("rom_id") != info["rom_id"]:
        raise ClusterError("internal error: the patched block did not validate")
    old_label = old["rom_id"] if old.get("valid") else "no patch"
    return (f"patch at 0x{off:03X}-0x{off + write_len - 1:03X}: ROM ID {info['rom_id']}, "
            f"code {info['code_len']} bytes, data {info['data_len']} bytes, "
            f"{len(info['patches'])} ROM patches, always-install={info['always_flag']}, "
            f"trailer={info['trailer'].hex(' ').upper()} (exact={info.get('trailer_exact')}); "
            f"replaced {old_label}")


# ---------------------------------------------------------------------------
# Mod application
# ---------------------------------------------------------------------------

class ModError(ClusterError):
    pass


def _need(b: bytes, fam: str, name: str) -> int:
    return LAYOUTS[fam]["fields"][name][0]


def mod_immo_msg_off(b: bytearray, fam: str, val: Optional[str]) -> str:
    """Disable the immobilizer-activated message.  Also clears the keycount high nibble."""
    kc = _need(b, fam, "keycount")
    st = _need(b, fam, "immo_status")
    for i in range(3):
        b[kc + i] &= 0x0F
        b[st + i] |= 0x10
    return "immobilizer message/beep flag set (0x10); key-count high nibble cleared. LED is NOT affected."


def mod_new_mode(b: bytearray, fam: str, val: Optional[str]) -> str:
    if val is not None and val.strip().lower() not in (
            "1", "on", "true", "enable", "yes"):
        raise ModError("new_mode is an action; use no value or =on")
    return set_cluster_new_mode(b, fam)


def set_cluster_new_mode(b: bytearray, fam: str) -> str:
    """Set status 04 'New mode', clear adaptation data and zero the odometer."""
    L = LAYOUTS[fam]
    km, _ = odometer_km(b, fam)
    # New-mode marker block used by the VDO clusters: 09 00 00 ... 00 for
    # 0x000-0x01E.  The other new-mode fields follow the VDO editor's
    # immobilizer reset: no key data, status 04, blank VIN, VWZ7Z0 + FF
    # immobilizer ID, zero WFS key and SKC 1000.
    b[0x000] = 0x09
    b[0x001:0x01F] = b"\x00" * 0x1E

    set_odometer(b, fam, 0)

    off, ln = L["fields"]["keys"]
    b[off:off + ln] = b"\xff" * ln
    off, ln = L["fields"]["keycount"]
    b[off:off + ln] = b"\x00" * ln
    off, ln = L["fields"]["immo_status"]
    b[off:off + ln] = b"\x04" * ln
    off, ln = L["fields"]["immo_id"]
    new_id = b"VWZ7Z0" + b"\xff" * 8
    b[off:off + ln] = new_id * 3
    set_immo_key(b, fam, "00" * 7)
    set_skc(b, fam, 1000)
    for name in ("vin1", "vin2"):
        off, ln = L["fields"][name]
        b[off:off + ln] = b"X" * 17
    return (f"new mode status 04: odometer {km:,} -> 0 km; key data cleared; "
            "VIN cleared; immobilizer ID VWZ7Z0+FF; WFS key zeroed; SKC 1000")


def mod_welcome(b: bytearray, fam: str, val: Optional[str]) -> str:
    off = LAYOUTS[fam]["welcome"]
    on = (val is None or val.lower() in ("1", "on", "true", "enable"))
    cur = b[off]
    if on:
        if cur == 0x6B:
            return "welcome message already enabled"
        if cur != 0x02:
            raise ModError(
                f"welcome field at 0x{off:03X} is 0x{cur:02X}, not the expected 0x02. "
                "This option is only present on FullFIS clusters and is skipped on "
                "half-FIS clusters.")
        b[off] = 0x6B
        return f"welcome message enabled at 0x{off:03X} (0x02 -> 0x6B)"
    else:
        if cur == 0x02:
            return "welcome message already disabled"
        if cur != 0x6B:
            raise ModError(f"welcome field at 0x{off:03X} is 0x{cur:02X}; cannot turn off")
        b[off] = 0x02
        return f"welcome message disabled at 0x{off:03X} (0x6B -> 0x02)"


def mod_dash_illum(b: bytearray, fam: str, val: Optional[str]) -> str:
    if val is None:
        raise ModError("dash_illum needs a value 0..7")
    idx = int(val, 0)
    if not 0 <= idx <= 7:
        raise ModError("dash_illum must be 0..7 (0=Disabled, 1=Displays, 2=Gauges, 3=Displays+Gauges, 4=Needles, 5=Displays+Needles, 6=Needles+Gauges, 7=All)")
    off = LAYOUTS[fam]["dash_illum"]
    low = 0 if idx == 0 else ((idx << 1) | 1)
    old = b[off]
    b[off] = (old & 0xF0) | (low & 0x0F)
    return f"dash illumination at 0x{off:03X}: 0x{old:02X} -> 0x{b[off]:02X} (index {idx})"


def _brightness(b: bytearray, fam: str, which: str, val: Optional[str]) -> str:
    if val is None:
        raise ModError(f"brightness_{which} needs a value 0..10 or 'auto'")
    cfg = LAYOUTS[fam]["brightness"][which]
    if val.lower() in ("auto", "a"):
        idx = 10
    else:
        idx = int(val, 0)
    if not 0 <= idx <= 10:
        raise ModError("brightness value must be 0..9 (100%..10%) or 10/auto")
    off = cfg["value"]
    a0, a2, a3 = cfg["auto"]
    old = (b[a0], b[a2], b[a3], b[off], b[off + 1])
    if idx == 10:
        b[a0], b[a2], b[a3] = cfg["auto_first"], 0x0F, 0x0F
        b[off] = b[off + 1] = 0xFF
        label = "Auto"
    else:
        b[a0], b[a2], b[a3] = 0xFF, 0xFF, 0xBF
        v = 0xFF - idx * 0x10
        b[off] = b[off + 1] = v
        label = f"{100 - idx * 10}%"
    return (f"brightness_{which} at 0x{off:03X} set to {label}; "
            f"auto registers 0x{a0:03X}/0x{a2:03X}/0x{a3:03X} updated")


def _mfa_brightness(b: bytearray, fam: str, val: Optional[str]) -> str:
    if val is None:
        raise ModError("mfa_brightness needs a value 1..10 (10%..100%) or 0")
    idx = int(val, 0)
    if not 0 <= idx <= 10:
        raise ModError("mfa_brightness must be 0..10")
    off = LAYOUTS[fam]["mfa_brightness"]
    raw = bytes(b[off:off + 3])
    if idx == 0:
        return "mfa_brightness=0: no change"
    if not ((raw[0] & 0x0F) == 2 and raw[1] == 0x33 and raw[2] == 0x00):
        raise ModError(
            f"MFA brightness field at 0x{off:03X} is {raw.hex(' ').upper()}, not the "
            "supported 0x?2 0x33 0x00 pattern; no modification made.")
    b[off] = (raw[0] & 0xF0) | 0x01
    b[off + 1] = 0xE6
    b[off + 2] = idx
    return f"MFA brightness increase {idx * 10}% at 0x{off:03X} ({raw.hex(' ').upper()} -> {bytes(b[off:off+3]).hex(' ').upper()})"


def _set_bit_mod(b: bytearray, fam: str, name: str, val: Optional[str], addr_key: str = None) -> str:
    cfg = LAYOUTS[fam][name]
    off, mask = cfg
    on = (val is None or val.lower() in ("1", "on", "true", "enable"))
    old = b[off]
    if on:
        b[off] |= mask
    else:
        b[off] &= (~mask) & 0xFF
    return f"{name} at 0x{off:03X}: 0x{old:02X} -> 0x{b[off]:02X} ({'on' if on else 'off'})"


def mod_dte(b, fam, val): return _set_bit_mod(b, fam, "dte", val)
def mod_avg_fuel(b, fam, val): return _set_bit_mod(b, fam, "avg_fuel", val)
def mod_multiwheel(b, fam, val): return _set_bit_mod(b, fam, "multiwheel", val)
def mod_rear_door(b, fam, val): return _set_bit_mod(b, fam, "rear_door", val)
def mod_cruise(b, fam, val): return _set_bit_mod(b, fam, "cruise", val)


def mod_g266(b, fam, val) -> str:
    off = LAYOUTS[fam]["g266"]
    if val is None or val.lower() in ("1", "on", "enable"):
        new = LAYOUTS[fam]["g266_enabled"]
        label = "enabled"
    elif val.lower() in ("0", "off", "disable", "disabled"):
        new = LAYOUTS[fam]["g266_disabled"]
        label = "disabled (G266 ignored)"
    else:
        raise ModError("g266 value must be on/off")
    old = b[off]
    b[off] = new
    return f"g266 at 0x{off:03X}: 0x{old:02X} -> 0x{new:02X} ({label})"


def mod_outside_temp(b, fam, val) -> str:
    if val is None:
        raise ModError("outside_temp needs a raw byte value (0x01 or 0x08)")
    off = LAYOUTS[fam]["outside_temp"]
    new = int(val, 0)
    if new not in (0x01, 0x08):
        raise ModError("outside_temp must be 0x01 or 0x08 (the documented whole-byte "
                       "values; other raw bytes are not accepted)")
    old = b[off]
    b[off] = new
    return (f"outside-temperature source byte at 0x{off:03X}: 0x{old:02X} -> 0x{new:02X} "
            "(whole-byte values 0x01/0x08; the field map says the same byte also carries "
            "rear/passenger-door and headlight-buzzer bits; not bench-verified)")


def mod_blackice(b, fam, val) -> str:
    cfg = LAYOUTS[fam]["blackice"]
    off = cfg["addr"]
    if val is None or val.lower() in ("0", "off", "disable", "disabled"):
        new = cfg["disabled"]
        label = "disabled"
    elif val.lower() in ("1", "on", "enable"):
        new = cfg["enabled"]
        label = "enabled"
    else:
        raise ModError("blackice value must be on/off")
    old = b[off]
    b[off] = new
    return (f"black-ice byte at 0x{off:03X}: 0x{old:02X} -> 0x{new:02X} ({label}). "
            "CAUTION: the field map identifies this byte as the MFA/clock display type; "
            "0x11 means 'no board computer' and can disable the FIS/clock on a normal cluster. "
            "The option is often labeled 'Disable Black ice warning'; the byte is actually "
            "the display type.")


def mod_gong_manner(b, fam, val) -> str:
    cfg = LAYOUTS[fam]["gong_manner"]
    on = (val is None or val.lower() in ("1", "on", "enable"))
    if on:
        new_a, new_b = cfg["on_a"], cfg["on_b"]
        label = "on (driver-door gong style)"
    else:
        new_a, new_b = cfg["off_a"], cfg["off_b"]
        label = "off (target 0x01/0x2F; the dump's original off value can differ)"
    old_a, old_b = b[cfg["a"]], b[cfg["b"]]
    b[cfg["a"]], b[cfg["b"]] = new_a, new_b
    return (f"gong manner 0x{cfg['a']:03X}: 0x{old_a:02X}->0x{new_a:02X}, "
            f"0x{cfg['b']:03X}: 0x{old_b:02X}->0x{new_b:02X} ({label}). "
            "Note: the field map places 0x143/0x185 inside the soft-coding bytes; "
            "the gong-manner change may affect other coded functions.")


def mod_current_mileage(b, fam, val) -> str:
    cfg = LAYOUTS[fam]["current_mileage"]
    if cfg is None:
        raise ModError("current_mileage is only available on VWK503 dumps")
    return _set_bit_mod(b, fam, "current_mileage", val)


def mod_seat_belt(b, fam, val) -> str:
    cfg = LAYOUTS[fam]["seat_belt"]
    if cfg is None:
        raise ModError("seat_belt is VWK503-only")
    if val is None:
        raise ModError("seat_belt needs basic|us|euro")
    v = val.lower()
    if v not in ("basic", "us", "euro", "euro-ncap", "euro_ncap"):
        raise ModError("seat_belt must be basic, us or euro")
    us_off, us_mask = cfg["flag_us"], cfg["mask_us"]
    eu_off, eu_mask = cfg["flag_euro"], cfg["mask_euro"]
    old_u, old_e = b[us_off], b[eu_off]
    if v == "us":
        b[us_off] |= us_mask
        b[eu_off] &= (~eu_mask) & 0xFF
        label = "US style"
    elif v.startswith("euro"):
        b[us_off] &= (~us_mask) & 0xFF
        b[eu_off] |= eu_mask
        label = "Euro-NCAP"
    else:
        b[us_off] &= (~us_mask) & 0xFF
        b[eu_off] &= (~eu_mask) & 0xFF
        label = "Basic"
    return (f"seat-belt warning set to {label} "
            f"(0x{us_off:03X}: 0x{old_u:02X}->0x{b[us_off]:02X}, "
            f"0x{eu_off:03X}: 0x{old_e:02X}->0x{b[eu_off]:02X})")


def _direct_rom_id(b, fam) -> str:
    """Read the ROM ID just as the edit layout does, even if the block is bad."""
    off = LAYOUTS[fam]["fields"]["patch"][0] + 4
    return f"{b[off]:02X}{b[off + 1]:02X}"


def _sweep_family_ok(fam: str) -> bool:
    return fam in ("VWK501", "VWK503")


def sweep_availability(b, fam) -> dict:
    """Return the sweep variants the detected family/ROM can actually use."""
    result = {
        "family": fam,
        "rom_id": None,
        "patch_valid": False,
        "display_ok": False,
        "standard": False,
        "led": False,
        "fullsweep": False,
        "standard_reason": "",
        "led_reason": "",
        "fullsweep_reason": "",
    }
    if not _sweep_family_ok(fam):
        for key in ("standard", "led", "fullsweep"):
            result[key + "_reason"] = "unsupported family"
        return result
    try:
        result["rom_id"] = _direct_rom_id(b, fam)
        old = parse_patch(b, fam)
        result["patch_valid"] = bool(old.get("valid"))
        display = decode_display_type(b, fam)
        result["display_ok"] = display["hi"] in (4, 8)
    except (KeyError, IndexError, ClusterError, ValueError):
        for key in ("standard", "led", "fullsweep"):
            result[key + "_reason"] = "could not decode the patch/display fields"
        return result
    if not result["patch_valid"]:
        for key in ("standard", "led", "fullsweep"):
            result[key + "_reason"] = "invalid factory patch block"
        return result
    if not result["display_ok"]:
        for key in ("standard", "led", "fullsweep"):
            result[key + "_reason"] = "requires half/full-FIS"
        return result
    rom = old["rom_id"]
    for key, table in (("standard", SWEEP_STANDARD),
                       ("led", SWEEP_LED),
                       ("fullsweep", SWEEP_FULLSWEEP)):
        if rom in table.get(fam, {}):
            result[key] = True
        else:
            result[key + "_reason"] = (
                f"no {key} block for ROM {rom}")
    return result


def _apply_sweep_variant(b, fam, val, mod_name, table, kind_label) -> str:
    if val is not None and val.lower() not in ("1", "on", "enable", "true"):
        raise ModError(
            f"{mod_name} is a one-way patch; use no value or =on "
            "(restore from a backup to revert)")
    old = parse_patch(b, fam)
    if not old.get("valid"):
        raise ModError(
            f"{mod_name} requires an existing valid factory patch to confirm "
            "the ROM ID; do not proceed without a known ROM ID")
    rom = old["rom_id"]
    patch = table.get(fam, {}).get(rom)
    if patch is None:
        choices = "/".join(sorted(table.get(fam, {}))) or "none this family"
        raise ModError(
            f"{mod_name} has no {kind_label} block for {fam} ROM ID {rom}; "
            f"available {fam} ROM IDs: {choices}")
    if not _sweep_family_ok(fam):
        raise ModError(f"{mod_name} does not support family {fam}")
    family_label = "VW501MH" if fam == "VWK501" else "VWK503MH"
    return (f"{family_label} {rom} {kind_label} patch: " +
            apply_patch_block(b, fam, patch, expected_rom=rom,
                              require_existing=True, check_display=True,
                              write_length=len(patch)))


def mod_needle_sweep(b, fam, val) -> str:
    return _apply_sweep_variant(b, fam, val, "needle_sweep",
                                SWEEP_STANDARD, "needle-sweep")


def mod_full_sweep(b, fam, val) -> str:
    return _apply_sweep_variant(b, fam, val, "full_sweep",
                                SWEEP_FULLSWEEP, "Led FullSweep")


def mod_led_sweep(b, fam, val) -> str:
    return _apply_sweep_variant(b, fam, val, "led_sweep",
                                SWEEP_LED, "LED sweep")


def mod_full_sweep_501(b, fam, val) -> str:
    if fam != "VWK501":
        raise ModError(
            f"the VW501MH Led FullSweep patch is VWK501 only (target is {fam})")
    if val is not None and val.lower() not in ("1", "on", "enable", "true"):
        raise ModError(
            "full_sweep_501 is a one-way patch; use no value or =on (restore from a backup to revert)")
    old = parse_patch(b, fam)
    if not old.get("valid"):
        raise ModError(
            "full_sweep_501 requires an existing valid factory patch to confirm the ROM ID "
            "(92A3/00A4/10A4)")
    variants = {
        "92A3": VW501_FULLSWEEP_92A3,
        "00A4": VW501_FULLSWEEP_00A4,
        "10A4": VW501_FULLSWEEP_10A4,
    }
    if old["rom_id"] not in variants:
        raise ModError(
            "full_sweep_501 supports ROM IDs 92A3/00A4/10A4; "
            f"the target's existing patch is {old['rom_id']}")
    patch = variants[old["rom_id"]]
    return (f"VW501MH Led FullSweep patch [{old['rom_id']}]: " +
            apply_patch_block(b, fam, patch, expected_rom=old["rom_id"],
                              require_existing=True, check_display=True))


def mod_display_type(b, fam, val) -> str:
    off, _ = LAYOUTS[fam]["fields"]["display_type"]
    if val is None:
        raise ModError("display_type needs none|clock|half|full[:clockN] or a raw byte such as 0x81")
    s = val.strip().lower()
    cur = b[off]
    lo = cur & 0x0F
    if ":" in s:
        main, c = s.split(":", 1)
        try:
            lo = int(c, 0) & 0x0F
        except ValueError:
            raise ModError("display_type clock nibble must be 0..15")
    else:
        main = s
    names = {"none": 0x1, "no_mfa": 0x1, "nobc": 0x1,
             "clock": 0x2, "bc": 0x2,
             "half": 0x4, "full": 0x8}
    if main in names:
        new = (names[main] << 4) | lo
    else:
        try:
            new = int(main, 0)
        except ValueError:
            raise ModError("display_type must be none|clock|half|full[:clockN] or a raw byte")
        if not 0 <= new <= 0xFF:
            raise ModError("display_type raw value out of range")
    old = b[off]
    b[off] = new
    return (f"display/clock type at 0x{off:03X}: 0x{old:02X} -> 0x{new:02X} "
            f"(high nibble 0x{new >> 4:X} = {decode_display_type(b, fam)['hi_name']}, "
            f"clock type 0x{new & 0x0F:X}; field-map value, not hardware-bench verified; "
            "0x11 = no board computer, 0x41 = half-FIS, 0x81 = full-FIS)")


def mod_clock(b, fam, val) -> str:
    off, mask = LAYOUTS[fam]["clock_enable"]
    if val is None:
        on = True
    else:
        v = val.lower()
        if v in ("1", "on", "true", "enable"):
            on = True
        elif v in ("0", "off", "false", "disable", "disabled"):
            on = False
        else:
            raise ModError("clock value must be on/off")
    old = b[off]
    if on:
        b[off] &= (~mask) & 0xFF
        label = "on (bit clear: digital clock present)"
    else:
        b[off] |= mask
        label = "off (bit set: clock absent/analog; screen may show 0000 per field map)"
    return (f"digital-clock enable bit at 0x{off:03X}: 0x{old:02X} -> 0x{b[off]:02X} "
            f"({label}; field-map value, not hardware-bench verified)")


def mod_can_source(b, fam, val) -> str:
    if val is None:
        raise ModError("can_source needs 0x80|0x81|0x82|0x83 "
                       "(or normal|speed_can|coolant_can|both)")
    off, _ = LAYOUTS[fam]["fields"]["can_source"]
    s = val.strip().lower()
    names = {"normal": 0x80, "default": 0x80,
             "speed": 0x81, "speed_can": 0x81, "can_speed": 0x81,
             "coolant": 0x82, "coolant_can": 0x82, "can_coolant": 0x82,
             "both": 0x83, "speed_coolant": 0x83, "speed+coolant": 0x83}
    if s in names:
        new = names[s]
    else:
        try:
            new = int(s, 0)
        except ValueError:
            raise ModError("can_source needs 0x80|0x81|0x82|0x83 "
                           "(or normal|speed_can|coolant_can|both)")
        if new not in (0x80, 0x81, 0x82, 0x83):
            raise ModError("can_source must be 0x80, 0x81, 0x82 or 0x83 "
                           "(documented CAN source values)")
    old = b[off]
    b[off] = new
    label = decode_can_source(b, fam)[1] if new in (0x80, 0x81, 0x82, 0x83) else "raw/other"
    note = " (speed via CAN may disable cruise control per field map)" if new in (0x81, 0x83) else ""
    return (f"CAN source byte at 0x{off:03X}: 0x{old:02X} -> 0x{new:02X} "
            f"({label}{note}; field-map value, not hardware-bench verified)")


def _parse_mod_int(s: str, name: str) -> int:
    s = s.strip()
    if s.isdigit():
        return int(s, 10)
    try:
        return int(s, 0)
    except ValueError:
        raise ModError(f"{name}: invalid integer '{s}'")


def mod_mfa_language(b, fam, val) -> str:
    if val is None:
        raise ModError("mfa_language needs de|en|fr|it|es|pt|notext|cs or a raw byte")
    dt_off, _ = LAYOUTS[fam]["fields"]["display_type"]
    if (b[dt_off] >> 4) not in (2, 4, 8):
        raise ModError(
            "mfa_language requires a display with MFA/clock, half-FIS or full-FIS "
            "(display-type high nibble 2/4/8); this cluster has no board computer")
    names = {
        "de": 1, "german": 1, "en": 2, "english": 2, "fr": 3, "french": 3,
        "it": 4, "italian": 4, "es": 5, "spanish": 5, "pt": 6, "portuguese": 6,
        "notext": 7, "no_text": 7, "none": 7, "cs": 8, "czech": 8,
    }
    s = val.strip().lower()
    v = names[s] if s in names else _parse_mod_int(s, "mfa_language")
    if not 0 <= v <= 0xFF:
        raise ModError("mfa_language raw value must be 0..255")
    off, _ = LAYOUTS[fam]["fields"]["mfa_language"]
    old = b[off]
    b[off] = v
    label = VW_MFA_LANGUAGES.get(v, "unknown")
    return (f"mfa_language at 0x{off:03X}: 0x{old:02X} -> 0x{v:02X} ({label}); "
            "standard VW adaptation-channel-4 mapping; not bench-verified on VWK501/VWK503")


def mod_country(b, fam, val) -> str:
    if val is None:
        raise ModError("country needs ece|usa|canada|gb|japan|saudi|australia or a digit 0..9")
    names = {
        "ece": 1, "europe": 1, "eu": 1,
        "usa": 2, "us": 2, "canada": 3, "ca": 3,
        "gb": 4, "uk": 4, "japan": 5, "jp": 5,
        "saudi": 6, "sa": 6, "australia": 7, "au": 7,
    }
    s = val.strip().lower()
    v = names[s] if s in names else _parse_mod_int(s, "country")
    if not 0 <= v <= 9:
        raise ModError("country code must be one decimal digit (0..9)")
    coff, _ = LAYOUTS[fam]["fields"]["coding"]
    off = coff + 2  # coding is stored reversed: [equipment, country, service, speed]
    old = b[off]
    b[off] = (old & 0xF0) | v
    dec = decode_soft_coding(b, fam)
    cname, cdesc = VW_COUNTRY_CODES.get(v, ("unknown", "unknown country"))
    return (f"country at 0x{off:03X}: 0x{old:02X} -> 0x{v:02X} ({cname}); "
            f"soft coding {dec['text'] or 'unknown'}; {cdesc}. The country is the third digit "
            "of the soft coding; it changes units, clock, consumption, key/door warning and "
            "default language. CAN module lists/other coded functions are not updated; "
            "standard mapping, not bench-verified on VWK501/VWK503")


def mod_vehicle_type(b, fam, val) -> str:
    if val is None:
        raise ModError("vehicle_type needs golf|passat|passat_w8|sharan|transporter|"
                       "seat_leon|octavia|superb|wagon|pickup|ford_galaxy or a raw byte")
    names = {
        "golf": 0x00, "hatch": 0x00, "passat": 0x01, "passat_w8": 0x0A, "w8": 0x0A,
        "sharan": 0x07, "sharan_alt": 0x29, "transporter": 0x06, "t4": 0x06,
        "seat_leon": 0x24, "leon": 0x24, "octavia": 0x35, "superb": 0x3B,
        "wagon": 0x42, "variant": 0x42, "pickup": 0x3C,
        "ford_galaxy": 0x48, "galaxy": 0x48,
    }
    s = val.strip().lower()
    v = names[s] if s in names else _parse_mod_int(s, "vehicle_type")
    if not 0 <= v <= 0xFF:
        raise ModError("vehicle_type raw value must be 0..255")
    off, _ = LAYOUTS[fam]["fields"]["vehicle_type"]
    old = b[off]
    b[off] = v
    name = decode_vehicle_type(b, fam)[1]
    return (f"vehicle_type at 0x{off:03X}: 0x{old:02X} -> 0x{v:02X} ({name}); "
            "the car image is displayed only on full-FIS. The byte is also tied to "
            "K-value/lamp-failure coding and other functions; field-map value, "
            "not bench-verified on VWK501/VWK503")


def mod_passat_cluster_in_golf(b, fam, val=None) -> str:
    if val is not None and val.strip().lower() not in (
            "1", "on", "true", "enable", "golf", "fit"):
        raise ModError("passat_cluster_in_golf is an action; use no value or =on")
    off = _need(b, fam, "vehicle_equipment")
    old = b[off]
    b[off] = 0x63
    if old == 0x63:
        return (f"vehicle/equipment byte at 0x{off:03X} is already 0x63; "
                "Passat cluster in Golf fit fix already applied")
    return (f"vehicle/equipment byte at 0x{off:03X}: 0x{old:02X} -> 0x63 "
            "(Passat cluster in Golf fit fix; community-reported, "
            "not bench-verified)")


def mod_family_supported(name: str, fam: str) -> bool:
    """Whether a mod is available for the detected EEPROM family."""
    if name in ("current_mileage", "seat_belt"):
        return fam == "VWK503"
    if name == "full_sweep_501":
        return fam == "VWK501"
    return True


def _bool_arg(val: Optional[str], default: bool = True) -> bool:
    if val is None:
        return default
    s = val.strip().lower()
    if s in ("1", "on", "true", "enable", "yes"):
        return True
    if s in ("0", "off", "false", "disable", "disabled", "no"):
        return False
    raise ModError("value must be on/off")


def _csv_ints(value: Optional[str], count: int, name: str) -> list:
    if value is None:
        raise ModError(f"{name} needs {count} colon-separated values")
    parts = [p.strip() for p in value.replace(",", ":").split(":")]
    if len(parts) != count:
        raise ModError(f"{name} needs {count} colon-separated values")
    try:
        return [int(p, 0) for p in parts]
    except ValueError:
        raise ModError(f"{name}: invalid integer in {value!r}")


def _csv_floats(value: Optional[str], count: int, name: str) -> list:
    if value is None:
        raise ModError(f"{name} needs {count} colon-separated values")
    parts = [p.strip() for p in value.replace(",", ":").split(":")]
    if len(parts) != count:
        raise ModError(f"{name} needs {count} colon-separated values")
    try:
        return [float(p) for p in parts]
    except ValueError:
        raise ModError(f"{name}: invalid number in {value!r}")


def _field_flag_mod(name: str):
    def fn(b, fam, val):
        try:
            return set_mod_flag(b, fam, name, _bool_arg(val))
        except ValueError as exc:
            raise ModError(str(exc))
    return fn


def mod_service_reset(b, fam, val):
    if val is not None and val.strip().lower() not in ("1", "on", "true", "enable", "yes", "reset"):
        raise ModError("service_reset is an action; use no value or =on")
    return service_reset(b, fam)


def mod_odometer(b, fam, val):
    if val is None:
        raise ModError("odometer needs a km value (even)")
    try:
        return set_odometer(b, fam, int(val))
    except (ValueError, OverflowError) as exc:
        raise ModError(str(exc))


def mod_vin(b, fam, val):
    if val is None:
        raise ModError("vin needs 17 characters")
    try:
        return set_vin1(b, fam, val)
    except ValueError as exc:
        raise ModError(str(exc))


def mod_skc(b, fam, val):
    if val is None:
        raise ModError("skc needs a decimal value 0..65535")
    try:
        return set_skc(b, fam, int(val, 0))
    except (ValueError, OverflowError) as exc:
        raise ModError(str(exc))


def mod_immo_id(b, fam, val):
    if val is None:
        raise ModError("immo_id needs 14 characters")
    try:
        return set_immo_id(b, fam, val)
    except ValueError as exc:
        raise ModError(str(exc))


def mod_immo_key(b, fam, val):
    if val is None:
        raise ModError("immo_key needs 14 hexadecimal characters")
    try:
        return set_immo_key(b, fam, val)
    except ValueError as exc:
        raise ModError(str(exc))


def mod_part_number(b, fam, val):
    if val is None:
        raise ModError("part_number needs up to 11 characters")
    try:
        return set_part_number(b, fam, val)
    except ValueError as exc:
        raise ModError(str(exc))


def mod_coding(b, fam, val):
    if val is None:
        raise ModError("coding needs a 5-digit decimal value")
    try:
        return set_soft_coding(b, fam, val)
    except ValueError as exc:
        raise ModError(str(exc))


def mod_keycount(b, fam, val):
    if val is None:
        raise ModError("keycount needs 0..8")
    try:
        return set_keycount(b, fam, int(val, 0))
    except (ValueError, OverflowError) as exc:
        raise ModError(str(exc))


def mod_warning_sounds(b, fam, val):
    vals = _csv_ints(val, 4, "warning_sounds")
    try:
        return set_warning_sounds(b, fam, *vals)
    except ValueError as exc:
        raise ModError(str(exc))


def mod_service_interval(b, fam, val):
    vals = _csv_ints(val, 4, "service_interval")
    try:
        return set_service_interval(b, fam, interval_days=vals[0], min_km=vals[1],
                                     max_km=vals[2], threshold_km=vals[3])
    except ValueError as exc:
        raise ModError(str(exc))


def mod_fuel_shift(b, fam, val):
    if val is None:
        raise ModError("fuel_shift needs a byte value 0..255")
    try:
        return set_fuel_settings(b, fam, shift_raw=int(val, 0))
    except (ValueError, OverflowError) as exc:
        raise ModError(str(exc))


def mod_refuel_warning(b, fam, val):
    if val is None:
        raise ModError("refuel_warning needs liters (0..29.875)")
    try:
        return set_fuel_settings(b, fam, refuel_liters=float(val))
    except (ValueError, OverflowError) as exc:
        raise ModError(str(exc))


def mod_coolant_warn1(b, fam, val):
    if val is None:
        raise ModError("coolant_warn1 needs a temperature in C")
    try:
        return set_coolant_thresholds(b, fam, first_warning=int(val, 0))
    except (ValueError, OverflowError) as exc:
        raise ModError(str(exc))


def mod_coolant_warn2(b, fam, val):
    if val is None:
        raise ModError("coolant_warn2 needs a temperature in C")
    try:
        return set_coolant_thresholds(b, fam, second_warning=int(val, 0))
    except (ValueError, OverflowError) as exc:
        raise ModError(str(exc))


def mod_speed_curve(b, fam, val):
    vals = _csv_floats(val, 16, "speed_curve")
    try:
        return set_speed_curve(b, fam, vals[:8], vals[8:])
    except ValueError as exc:
        raise ModError(str(exc))


def mod_rpm_curve(b, fam, val):
    vals = _csv_ints(val, 8, "rpm_curve")
    try:
        return set_rpm_curve(b, fam, vals[:4], vals[4:])
    except ValueError as exc:
        raise ModError(str(exc))


def mod_fuel_curve(b, fam, val):
    vals = _csv_floats(val, 16, "fuel_curve")
    try:
        return set_fuel_curve(b, fam, vals[:8], vals[8:])
    except ValueError as exc:
        raise ModError(str(exc))


def mod_coolant_curve(b, fam, val):
    vals = _csv_floats(val, 12, "coolant_curve")
    try:
        return set_coolant_curve(b, fam, vals[:6], vals[6:])
    except ValueError as exc:
        raise ModError(str(exc))


def mod_door_status_can(b, fam, val):
    try:
        return set_door_status_can(b, fam, _bool_arg(val))
    except ValueError as exc:
        raise ModError(str(exc))


MODS = {
    "immo_msg_off": {
        "help": "Disable the immobilizer-activated message/beep. Sets the 0x10 flag in the "
                "three immo-status bytes and clears the key-count high nibble. Does NOT turn off the LED.",
        "fn": mod_immo_msg_off, "arg": "none"},
    "new_mode": {
        "help": "Set status 04 'New mode' and clear the stored adaptation data: odometer to "
                "0 km, key slots, key count, VIN copies, WFS ID/key, immobilizer ID "
                "VWZ7Z0+FF and SKC to 1000; mode bytes 0x000-0x01E are set. Back up the "
                "EEPROM first; not bench-verified on hardware.",
        "fn": mod_new_mode, "arg": "none", "source": "map"},
    "passat_cluster_in_golf": {
        "help": "Fitting a Passat cluster into a Golf: set the vehicle/equipment byte "
                "0x1E4 (VWK501) or 0x216 (VWK503) to 0x63. Community-reported fit fix, "
                "not bench-verified; back up the EEPROM first.",
        "fn": mod_passat_cluster_in_golf, "arg": "none", "source": "map"},
    "welcome": {
        "help": "Enable/disable the FIS welcome message (FullFIS only; 0x417/0x44F: 0x02->0x6B).",
        "fn": mod_welcome, "arg": "on|off"},
    "dash_illum": {
        "help": "Dash illumination mask (0=off,1=displays,2=gauges,3=displays+gauges,4=needles,5=displays+needles,6=needles+gauges,7=all).",
        "fn": mod_dash_illum, "arg": "0..7"},
    "brightness_clock": {
        "help": "Clock/odometer LCD brightness (0=100%,...,9=10%,10/auto=Auto).",
        "fn": lambda b, f, v: _brightness(b, f, "clock", v), "arg": "0..10|auto"},
    "brightness_scales": {
        "help": "Gauge scale illumination brightness (0=100%,...,9=10%,10/auto=Auto).",
        "fn": lambda b, f, v: _brightness(b, f, "scales", v), "arg": "0..10|auto"},
    "brightness_needles": {
        "help": "Needle LED brightness (0=100%,...,9=10%,10/auto=Auto).",
        "fn": lambda b, f, v: _brightness(b, f, "needles", v), "arg": "0..10|auto"},
    "mfa_brightness": {
        "help": "Increase MFA/FIS display brightness (0=no change,1..10 = 10%..100%).",
        "fn": _mfa_brightness, "arg": "0..10"},
    "dte": {
        "help": "Distance-to-empty (DTE) display on/off.",
        "fn": mod_dte, "arg": "on|off"},
    "avg_fuel": {
        "help": "Average fuel consumption display starting at 15.5 L/100km on/off.",
        "fn": mod_avg_fuel, "arg": "on|off"},
    "g266": {
        "help": "Disable/enable the oil-level/temperature sensor G266 (disabled=0x0C, enabled=0x2B).",
        "fn": mod_g266, "arg": "on|off"},
    "multiwheel": {
        "help": "Multi-function steering wheel wired via CAN on/off.",
        "fn": mod_multiwheel, "arg": "on|off"},
    "outside_temp": {
        "help": "Whole-byte outside-temperature toggle (0x01/0x08). The field map says the same byte also carries rear/passenger-door and headlight-buzzer bits; not bench-verified.",
        "fn": mod_outside_temp, "arg": "0x01|0x08"},
    "rear_door": {
        "help": "Rear-door warning on/off.",
        "fn": mod_rear_door, "arg": "on|off"},
    "cruise": {
        "help": "Cruise-control lamp mod (lamp on only when cruise is set / enabled).",
        "fn": mod_cruise, "arg": "on|off"},
    "blackice": {
        "help": "Black-ice warning byte. CAUTION: the field map identifies the same byte as the MFA/clock display type; 0x11 = 'no board computer' and can disable the FIS/clock on a normal cluster.",
        "fn": mod_blackice, "arg": "on|off"},
    "gong_manner": {
        "help": "Driver-door gong manner (on=0x06/0x27, off=0x01/0x2F). The field map places 0x143/0x185 in the soft-coding bytes; may affect other coded functions.",
        "fn": mod_gong_manner, "arg": "on|off"},
    "current_mileage": {
        "help": "VWK503 only: show current mileage at the top of the odometer display (bit 0x40 at 0x21B).",
        "fn": mod_current_mileage, "arg": "on|off"},
    "seat_belt": {
        "help": "VWK503 only: intelligent seat-belt warning style (basic|us|euro).",
        "fn": mod_seat_belt, "arg": "basic|us|euro"},
    "needle_sweep": {
        "help": "SWEEP PATCH: standard needle sweep (speedometer + RPM only), selected from the existing "
                "patch ROM ID. VWK501 ROM IDs 88A3/90A3/92A3/00A4/10A4/00A7; VWK503 ROM IDs 00AB/00AE. "
                "Overwrites the factory patch; requires an existing valid matching factory patch and a "
                "Midline/Highline display. Not bench-verified here; back up the EEPROM.",
        "fn": mod_needle_sweep, "arg": "none", "source": "patch"},
    "full_sweep": {
        "help": "SWEEP PATCH: LED FullSweep (all gauge needles), selected from the existing patch ROM ID. "
                "VWK501 ROM IDs 00A4/10A4/92A3/00A7/88A6; VWK503 ROM IDs 00AE/00B9. Overwrites the factory "
                "patch; requires an existing valid matching factory patch and a Midline/Highline display. "
                "Not bench-verified here; back up the EEPROM.",
        "fn": mod_full_sweep, "arg": "none", "source": "patch"},
    "led_sweep": {
        "help": "SWEEP PATCH: LED sweep (speedometer/RPM needles and gauge LEDs; does not sweep the fuel "
                "or coolant needles), selected from the existing patch ROM ID. VWK501 ROM IDs "
                "00A4/10A4/92A3; VWK503 ROM ID 00AE. Overwrites the factory patch; requires an existing "
                "valid matching factory patch and a Midline/Highline display. Not bench-verified here; "
                "back up the EEPROM.",
        "fn": mod_led_sweep, "arg": "none", "source": "patch"},
    "full_sweep_501": {
        "help": "SWEEP PATCH: VWK501-only LED FullSweep alias for ROM IDs 92A3/00A4/10A4. Kept for "
                "scripts that already use this name; the generic full_sweep now selects the same blocks "
                "from the detected ROM ID and also covers the other supported families/ROMs. Requires an "
                "existing matching factory patch and a Midline/Highline display. Not bench-verified here; "
                "back up the EEPROM. A user report notes the VW501MH LED sweep can stop the central warning "
                "lamps above the MFA from lighting at ignition-on; verify before use.",
        "fn": mod_full_sweep_501, "arg": "none", "source": "patch"},
    "display_type": {
        "help": "FIELD MAP (not hardware-bench verified): MFA/clock display type byte 0x1F5/0x222. "
                "none=no board computer, clock=board computer with clock, half=half-FIS, full=full-FIS; "
                "optional :clockN (e.g. full:1) or a raw byte 0xNN. 0x11/0x41/0x81 are the common values. "
                "Changing this can disable the central display.",
        "fn": mod_display_type, "arg": "none|clock|half|full[:clockN]|0xNN", "source": "map"},
    "clock": {
        "help": "FIELD MAP (not hardware-bench verified): digital-clock screen enable bit (0x02 of 0x1E6/0x218). "
                "on=bit clear (digital clock present), off=bit set (clock absent/analog; screen may show 0000).",
        "fn": mod_clock, "arg": "on|off", "source": "map"},
    "can_source": {
        "help": "FIELD MAP (not hardware-bench verified): 0x65 is a bit field: bit 0 = speed via "
                "CAN, bit 1 = coolant temp via CAN. 0x80 normal, 0x81 speed via CAN (cruise may not "
                "work), 0x82 coolant temp via CAN, 0x83 both via CAN (cruise may not work; "
                "0x83 is inferred from the two bit fields and is not bench-verified).",
        "fn": mod_can_source, "arg": "0x80|0x81|0x82|0x83", "source": "map"},
    "mfa_language": {
        "help": "STANDARD MAP: MFA language / adaptation-channel-4 byte at 0x147/0x189. "
                "Standard VW values 1=German, 2=English, 3=French, 4=Italian, 5=Spanish, "
                "6=Portuguese, 7=No Text, 8=Czech; raw 0xNN accepted. Requires MFA/clock, "
                "half-FIS or full-FIS display. Not bench-verified on VWK501/VWK503.",
        "fn": mod_mfa_language, "arg": "de|en|fr|it|es|pt|notext|cs|0xNN",
        "source": "standard"},
    "country": {
        "help": "STANDARD MAP: country code (third digit of soft coding) at 0x143/0x185. "
                "1=ECE,2=USA,3=Canada,4=GB,5=Japan,6=Saudi Arabia,7=Australia. Changes units, clock, "
                "consumption, key/door warning and default language; does not update CAN module "
                "lists. Not bench-verified on VWK501/VWK503.",
        "fn": mod_country, "arg": "ece|usa|canada|gb|japan|saudi|australia|<digit>",
        "source": "standard"},
    "vehicle_type": {
        "help": "FIELD MAP (not hardware-bench verified): vehicle type at 0x1F7/0x223: "
                "golf/hatch=0, passat=1, passat_w8=0A, sharan=07, transporter=06, seat_leon=24, "
                "octavia=35, superb=3B, wagon=42, pickup=3C, ford_galaxy=48; raw 0xNN. "
                "The car image is full-FIS only; the byte is also tied to K-value/lamp-failure coding.",
        "fn": mod_vehicle_type, "arg": "name|0xNN", "source": "map"},
    "service_reset": {
        "help": "Reset service counters (days/km since service and the six unknown counter bytes); "
                "sets the 0xFF reset flag. Does not change the interval, minimum, maximum or threshold.",
        "fn": mod_service_reset, "arg": "none", "source": "map"},
    "service_interval": {
        "help": "Service interval preset (days:min_km:max_km:threshold_km). Writes the interval days, "
                "min/max km (1000 km steps) and warning threshold (100 km steps).",
        "fn": mod_service_interval, "arg": "days:min:max:threshold", "source": "map"},
    "warning_sounds": {
        "help": "Warning-sound bytes (beep_hz:gong_hz:beep_volume:gong_volume), each 0..255.",
        "fn": mod_warning_sounds, "arg": "beepHz:gongHz:beepVol:gongVol", "source": "map"},
    "speed_warning": {
        "help": "Beep above 120 km/h warning (bit 3 of 0x1E5/0x217).",
        "fn": _field_flag_mod("speed_warning"), "arg": "on|off", "source": "map"},
    "forgotten_light_warning": {
        "help": "Forgotten-light (door-open, lights-on) buzzer (bit 0 of 0x1EF/0x221).",
        "fn": _field_flag_mod("forgotten_light_warning"), "arg": "on|off", "source": "map"},
    "glow_plug": {
        "help": "Glow-plug lamp enable (bit 7 of 0x1EA/0x21C).",
        "fn": _field_flag_mod("glow_plug"), "arg": "on|off", "source": "map"},
    "auto_gear": {
        "help": "Automatic-transmission gear selection in the MFA (bit 1 of 0x174/0x1B6).",
        "fn": _field_flag_mod("auto_gear"), "arg": "on|off", "source": "map"},
    "navi_can": {
        "help": "Navigation via CAN instead of the 3LB line (bit 2 of 0x17B/0x1BD).",
        "fn": _field_flag_mod("navi_can"), "arg": "on|off", "source": "map"},
    "outside_temp_can": {
        "help": "Outside temperature via CAN (bit 3 of 0x1EF/0x220). This can share a byte with other flags.",
        "fn": _field_flag_mod("outside_temp_can"), "arg": "on|off", "source": "map"},
    "speed_signal_can": {
        "help": "Wheel speed instead of gearbox speed (bit 0 of the 0x65 CAN-source byte; the "
                "same speed bit as can_source=0x81/0x83).",
        "fn": _field_flag_mod("speed_signal_can"), "arg": "on|off", "source": "map"},
    "brake_pedal_display": {
        "help": "Show the brake-pedal request in the FIS (bit 6 of 0x42E/0x466; full-FIS clusters).",
        "fn": _field_flag_mod("brake_pedal_display"), "arg": "on|off", "source": "map"},
    "door_status_can": {
        "help": "Door status via CAN (0x3E in 0x177/0x1B9; whole-byte field, can affect other modules).",
        "fn": mod_door_status_can, "arg": "on|off", "source": "map"},
    "odometer": {
        "help": "Set the odometer in km (must be even). Re-encodes the eight rotating counters and "
                "preserves the 7-byte odometer prefix.",
        "fn": mod_odometer, "arg": "km", "source": "map"},
    "vin": {
        "help": "Set VIN1 (up to 17 ASCII characters, padded with spaces).",
        "fn": mod_vin, "arg": "17 chars", "source": "map"},
    "skc": {
        "help": "Set the three SKC copies (decimal 0..65535).",
        "fn": mod_skc, "arg": "decimal", "source": "map"},
    "immo_id": {
        "help": "Set the three immobilizer-ID copies (14 ASCII characters).",
        "fn": mod_immo_id, "arg": "14 chars", "source": "map"},
    "immo_key": {
        "help": "Set the immobilizer key in all three copies (7 bytes / 14 hex characters; "
                "a trailing 8th byte is preserved if a 16-hex value is supplied).",
        "fn": mod_immo_key, "arg": "14 hex", "source": "map"},
    "part_number": {
        "help": "Set the ASCII panel/part-number field (up to 11 characters, padded with spaces).",
        "fn": mod_part_number, "arg": "text", "source": "map"},
    "coding": {
        "help": "Set the 5-digit soft coding (equipment/country/service/speed) and repeat byte.",
        "fn": mod_coding, "arg": "5 digits", "source": "map"},
    "keycount": {
        "help": "Set the low key-count nibble in the three key-count copies; the high nibble is preserved.",
        "fn": mod_keycount, "arg": "0..8", "source": "map"},
    "fuel_shift": {
        "help": "Fuel-gauge curve parallel shift register (0..255; 128 = 0 L, step 0.25 L).",
        "fn": mod_fuel_shift, "arg": "0..255", "source": "map"},
    "refuel_warning": {
        "help": "Low-fuel warning point in liters (0..29.875 L; resolution 0.125 L).",
        "fn": mod_refuel_warning, "arg": "liters", "source": "map"},
    "coolant_warn1": {
        "help": "First coolant overheat warning threshold in degrees C.",
        "fn": mod_coolant_warn1, "arg": "C", "source": "map"},
    "coolant_warn2": {
        "help": "Second coolant overheat warning threshold in degrees C.",
        "fn": mod_coolant_warn2, "arg": "C", "source": "map"},
    "speed_curve": {
        "help": "Speed calibration curve: 8 km/h points then 8 stepper positions (colon-separated).",
        "fn": mod_speed_curve, "arg": "8 km/h : 8 steps", "source": "map"},
    "rpm_curve": {
        "help": "RPM calibration curve: 4 RPM points then 4 stepper positions (colon-separated).",
        "fn": mod_rpm_curve, "arg": "4 rpm : 4 steps", "source": "map"},
    "fuel_curve": {
        "help": "Fuel-gauge curve: 8 volume points (L) then 8 stepper positions (colon-separated).",
        "fn": mod_fuel_curve, "arg": "8 L : 8 steps", "source": "map"},
    "coolant_curve": {
        "help": "Coolant-gauge curve: 6 temperatures (C) then 6 stepper positions (colon-separated).",
        "fn": mod_coolant_curve, "arg": "6 C : 6 steps", "source": "map"},
}

# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

def known_patch_label(b: bytes, fam: str, patch: dict) -> Optional[str]:
    """Return a label if the current block is a supported sweep patch."""
    if not patch.get("valid") or fam not in ("VWK501", "VWK503"):
        return None
    off = patch["offset"]
    family_label = "VW501MH" if fam == "VWK501" else "VWK503MH"
    candidates = []
    for _, table, suffix in (
            ("needle", SWEEP_STANDARD, "needle-sweep patch"),
            ("LED sweep", SWEEP_LED, "LED-sweep patch"),
            ("full", SWEEP_FULLSWEEP, "Led FullSweep patch")):
        for rom, data in table.get(fam, {}).items():
            candidates.append((f"{family_label} {rom} {suffix}", data))
    for label, data in candidates:
        if bytes(b[off:off + len(data)]) == data:
            return label
    return None


def build_overview(b: bytes, fam: str, path: str = "") -> dict:
    """Return the complete decoded overview used by the GUI."""
    panel, version = decode_panel(b, fam)
    info = decode_dump_info(b, fam)
    ids = immo_ids(b, fam)
    skcs = skc_copies(b, fam)
    v1, v2 = vins(b, fam)
    lvl, access_raw = access_level(b, fam)
    km, _ = odometer_km(b, fam)
    ks = checksum_status(b, fam)
    diag = immo_diagnosis(b, fam)
    patch = info["patch"]
    key_data = decode_key_data(b, fam)
    immo_key = decode_immo_key(b, fam)
    service = decode_service_interval(b, fam)
    display = decode_display_type(b, fam)
    vehicle_val, vehicle_name = decode_vehicle_type(b, fam)
    can_val, can_name = decode_can_source(b, fam)
    last, crawl, crev = decode_coding(b, fam)
    soft = decode_soft_coding(b, fam)
    lang_val, lang_name = decode_mfa_language(b, fam)
    flags = decode_feature_flags(b, fam)
    bclock = decode_brightness(b, fam, "clock")
    bscales = decode_brightness(b, fam, "scales")
    bneedles = decode_brightness(b, fam, "needles")
    dash = decode_dash_illum(b, fam)
    mfa = decode_mfa_brightness(b, fam)
    seat = decode_seat_belt(b, fam)
    k_off, _ = LAYOUTS[fam]["fields"]["k_value"]
    k_value = int.from_bytes(b[k_off:k_off + 2], "little")
    scaling = decode_scaling(b, fam)
    speed_curve = decode_speed_curve(b, fam)
    rpm_curve = decode_rpm_curve(b, fam)
    sounds = decode_warning_sounds(b, fam)
    fuel = decode_fuel_gauge(b, fam)
    coolant = decode_coolant_gauge(b, fam)
    mod_flags = decode_mod_flags(b, fam)
    kc = b[LAYOUTS[fam]["fields"]["keycount"][0]] & 0x0F
    service_mode = soft["service_interval"]
    service_mode_name = SERVICE_INTERVAL_MODES.get(service_mode, "unknown")
    status_low = diag["status_low"]
    if diag["adapted"]:
        diagnosis = "Key/immo data complete (adapted)"
    else:
        diagnosis = "Not fully adapted: " + "; ".join(diag["reasons"] or ["unknown"])

    def onoff(v: bool) -> str:
        return "on" if v else "off"

    def rawhex(v: int) -> str:
        return f"0x{v:02X}"

    overview = {
        "file": path,
        "family": fam,
        "dump": [
            ("Dump info", info["summary"]),
            ("Family", fam),
            ("Model", info["model"]),
            ("Software", info["subtype"]),
            ("VDO version", info["vdo"]),
            ("Panel / part number", format_part_number(panel)),
            ("Panel raw", panel or "(blank)"),
            ("Software / panel version", version or "(blank)"),
            ("Display type", f"{rawhex(display['raw'])} - {display['hi_name']}; "
                              f"clock type {display['lo']}"),
            ("Vehicle type", f"{rawhex(vehicle_val)} - {vehicle_name}"),
            ("CAN source", f"{rawhex(can_val)} - {can_name}"),
            ("ROM ID", info["rom_id"] or "not valid / unknown"),
            ("Patch", f"{'valid' if patch.get('valid') else 'invalid'} at "
                      f"0x{patch.get('offset', 0):03X}"),
            ("Checksum", f"{'OK' if ks[2] else 'MISMATCH'} "
                         f"(stored 0x{ks[0]:02X}, expected 0x{ks[1]:02X})"),
            ("Access level", f"{lvl if lvl is not None else '?'} "
                             f"(raw {access_raw.hex(' ').upper()})"),
            ("Cluster ID", b[LAYOUTS[fam]['fields']['cluster_id'][0]:
                             LAYOUTS[fam]['fields']['cluster_id'][0] + 2].hex(" ").upper()),
        ],
        "common": [
            ("Part number", format_part_number(panel)),
            ("VIN", v1),
            ("VIN 2", v2),
            ("ROM ID", info["rom_id"] or "not valid / unknown"),
            ("SKC", format_skc(skcs[0]) if skcs else "(missing)"),
            ("Odometer", f"{km:,} km"),
            ("Checksum", f"{'OK' if ks[2] else 'MISMATCH'} "
                         f"(0x{ks[0]:02X}/0x{ks[1]:02X})"),
            ("Cluster ID", b[LAYOUTS[fam]['fields']['cluster_id'][0]:
                             LAYOUTS[fam]['fields']['cluster_id'][0] + 2].hex(" ").upper()),
            ("Access level", str(lvl) if lvl is not None else "?"),
            ("Software", info["subtype"]),
            ("VDO version", info["vdo"]),
            ("Model", info["model"]),
        ],
        "immobilizer": [
            ("Immo ID", ids[0] if ids else "(missing)"),
            ("Key", format_hex_groups(immo_key["display"]) if immo_key["present"]
                    else "(missing)"),
            ("Key raw", format_hex_groups(immo_key["raw"])),
            ("Status", f"{status_low} - {STATUS_NAMES.get(status_low, 'unknown')}"),
            ("Status raw", diag["status"].hex(" ").upper()),
            ("Key-count raw", diag["keycount"].hex(" ").upper()),
            ("Adapted keys", str(key_data["adapted"])),
            ("Key IDs in banks", f"{diag['keys_bank1']} / {diag['keys_bank2']}"),
            ("SKC", format_skc(skcs[0]) if skcs else "(missing)"),
            ("VIN", v1),
            ("Access level", str(lvl) if lvl is not None else "?"),
            ("Immo key present", "yes" if diag["immo_key_present"] else "no"),
            ("Diagnosis", diagnosis),
        ],
        "key_data": {
            "adapted": key_data["adapted"],
            "slots": key_data["slots"],
            "top": [format_hex_groups(s["top"]) for s in key_data["slots"]],
            "bottom": [format_hex_groups(s["bottom"]) for s in key_data["slots"]],
        },
        "coding": [
            ("Coding", soft["text"] or "invalid/unknown"),
            ("Equipment", f"{soft['equipment']:02d}" if soft["equipment"] is not None
                          else "unknown"),
            ("Country", f"{soft['country']} {soft['country_name']}"
                        if soft["country"] is not None else "unknown"),
            ("Country details", soft["country_description"]),
            ("Service interval mode", f"{service_mode} - {service_mode_name}"),
            ("Speed pulses", str(soft["speed_pulses"])
                             if soft["speed_pulses"] is not None else "unknown"),
            ("MFA language", f"{lang_val} - {lang_name}"
                             if display["hi"] in (2, 4, 8) else "n/a (no MFA)"),
            ("Display type", f"{rawhex(display['raw'])} - {display['hi_name']}"),
            ("Vehicle type", f"{rawhex(vehicle_val)} - {vehicle_name}"),
            ("CAN source", f"{rawhex(can_val)} - {can_name}"),
            ("Coding raw", crawl.hex(" ").upper()),
        ],
        "service": [
            ("Days since last service", str(service["days_since"])),
            ("Mileage since last service", f"{service['km_since']:,} km"),
            ("Service interval in days", str(service["interval_days"])),
            ("Service interval km (min)", f"{service['min_km']:,}"
                                          if service["min_km"] else "n/a"),
            ("Service interval km (max)", f"{service['max_km']:,}"
                                          if service["max_km"] else "n/a"),
            ("Service warning threshold", f"{service['threshold_km']:,} km"
                                          if service["threshold_km"] else "n/a"),
            ("Secondary threshold", f"{service['secondary_threshold_km']:,} km"
                                    if service["secondary_threshold_km"] else "n/a"),
            ("Service due", "yes" if (
                service["km_since"] >= service["max_km"] and service["max_km"] or
                service["days_since"] >= service["interval_days"] and service["interval_days"]
            ) else "no"),
            ("Reset flag", f"0x{service['reset_flag']:02X}"),
            ("Service field +0x0C", f"0x{service['code']:02X}"),
            ("Unknown service words", " / ".join(f"0x{x:04X}" for x in service["unknown_words"])),
            ("Service raw", service["raw"].hex(" ").upper()),
        ],
        "scaling": [
            ("K-value", f"0x{k_value:04X} ({k_value})"),
            ("Speed pulses (coding)", str(soft["speed_pulses"])
                                      if soft["speed_pulses"] is not None else "unknown"),
            ("Speed scale (map-derived)",
             f"{scaling['speed_scale']} km/h"
             if scaling["speed_scale"] is not None else "unknown"),
            ("Tach scale (map-derived)",
             f"{scaling['tach_scale']} rpm"
             if scaling["tach_scale"] is not None else "unknown"),
            ("Speed curve (km/h)",
             ", ".join(f"{v:.2f}" for v in speed_curve["kmh"])),
            ("Speed stepper curve",
             ", ".join(str(v) for v in speed_curve["steps"])),
            ("RPM curve", ", ".join(str(v) for v in rpm_curve["rpm"])),
            ("RPM stepper curve", ", ".join(str(v) for v in rpm_curve["steps"])),
        ],
        "warning_sounds": [
            ("Beep frequency (0..255)", str(sounds["beep_hz"])),
            ("Chime frequency (0..255)", str(sounds["gong_hz"])),
            ("Beep volume (0..255)", str(sounds["beep_volume"])),
            ("Chime volume (0..255)", str(sounds["gong_volume"])),
            ("120 km/h warning", "on" if sounds["speed_warning"] else "off"),
            ("Forgotten-light buzzer",
             "on" if sounds["forgotten_light_warning"] else "off"),
        ],
        "fuel": [
            ("Parallel shift raw", f"{fuel['shift_raw']} "
                                   f"({fuel['shift_liters']:+.2f} L)"),
            ("Refuel warning", f"{fuel['refuel_warning_liters']:.3f} L"),
            ("Refuel warning raw", fuel["fuel_warning"].hex(" ").upper()),
            ("Volume points (L)", ", ".join(f"{v:.3f}" for v in fuel["volumes"])),
            ("Stepper positions", ", ".join(str(v) for v in fuel["positions"])),
        ],
        "coolant": [
            ("First warning", f"{coolant['first_warning']} C"),
            ("Second warning", f"{coolant['second_warning']} C"),
            ("Warning raw", coolant["warning_raw"].hex(" ").upper()),
            ("Temperature points (C)",
             ", ".join(f"{v:.3f}" for v in coolant["temperatures"])),
            ("Stepper positions", ", ".join(str(v) for v in coolant["positions"])),
        ],
        "mod_flags": [
            ("Cruise active-only", "on" if mod_flags["cruise"]["on"] else "off"),
            ("Glow-plug light", "on" if mod_flags["glow_plug"]["on"] else "off"),
            ("Auto gear display", "on" if mod_flags["auto_gear"]["on"] else "off"),
            ("Navigation via CAN", "on" if mod_flags["navi_can"]["on"] else "off"),
            ("Outside temp via CAN", "on" if mod_flags["outside_temp_can"]["on"] else "off"),
            ("120 km/h warning", "on" if mod_flags["speed_warning"]["on"] else "off"),
            ("Forgotten-light buzzer",
             "on" if mod_flags["forgotten_light_warning"]["on"] else "off"),
            ("Wheel-speed signal", "on" if mod_flags["speed_signal_can"]["on"] else "off"),
            ("Brake-pedal display",
             "on" if mod_flags["brake_pedal_display"]["on"] else "off"),
            ("Door status via CAN", "on" if mod_flags["door_status_can"]["on"] else "off"),
        ],
        "features": [
            ("Clock/odometer brightness", bclock["label"]),
            ("Gauge scale brightness", bscales["label"]),
            ("Needle brightness", bneedles["label"]),
            ("Dash illumination", dash["label"]),
            ("MFA brightness", mfa["label"]),
            ("Welcome message", "enabled" if flags["welcome"]["enabled"]
             else ("disabled" if flags["welcome"]["present"] else "not present")),
            ("Distance to empty", f"{onoff(flags['distance_to_empty']['on'])} "
                                   f"({rawhex(flags['distance_to_empty']['raw'])})"),
            ("Average fuel 15.5", f"{onoff(flags['avg_fuel_15_5']['on'])} "
                                   f"({rawhex(flags['avg_fuel_15_5']['raw'])})"),
            ("Oil sensor G266", f"{'disabled' if flags['g266']['disabled'] else 'enabled'} "
                                 f"({rawhex(flags['g266']['raw'])})"),
            ("Multi-wheel via CAN", f"{onoff(flags['multiwheel_can']['on'])} "
                                     f"({rawhex(flags['multiwheel_can']['raw'])})"),
            ("Outside-temperature byte", rawhex(flags["outside_temp"]["raw"])),
            ("Rear-door warning", f"{onoff(flags['rear_door_warning']['on'])} "
                                   f"({rawhex(flags['rear_door_warning']['raw'])})"),
            ("Cruise lamp", f"{onoff(flags['cruise_lamp']['on'])} "
                             f"({rawhex(flags['cruise_lamp']['raw'])})"),
            ("Black-ice warning", f"{'disabled' if flags['blackice_warning']['disabled'] else 'enabled'} "
                                   f"({rawhex(flags['blackice_warning']['raw'])})"),
            ("Gong manner", f"{onoff(flags['gong_manner']['on'])} "
                             f"(0x{flags['gong_manner']['a']:03X}=0x{flags['gong_manner']['raw_a']:02X}, "
                             f"0x{flags['gong_manner']['b']:03X}=0x{flags['gong_manner']['raw_b']:02X})"),
            ("Current mileage top", (
                f"{onoff(flags['current_mileage']['on'])} "
                f"({rawhex(flags['current_mileage']['raw'])})"
                if flags["current_mileage"] is not None else "n/a (VWK503 only)")),
            ("Seat belt", seat if seat is not None else "n/a (VWK503 only)"),
        ],
        "patch": [
            ("Patch status", "valid" if patch.get("valid") else "invalid"),
            ("Patch reasons", "; ".join(patch.get("reasons", [])) or "none"),
            ("ROM ID", patch.get("rom_id", "unknown")),
            ("Always flag", "yes" if patch.get("always_flag") else "no"),
            ("Code / data bytes", f"{patch.get('code_len', 0)} / {patch.get('data_len', 0)}"),
            ("Total block bytes", str(patch.get("total", 0))),
            ("ROM patches", "; ".join(f"0x{a:06X}<-0x{v:02X}"
                                      for a, v in patch.get("patches", [])) or "none"),
        ],
    }
    return overview


def overview_text(info: dict) -> str:
    """Format the Overview cards as a plain-text report."""
    lines = ["VW Cluster Tool - Overview"]
    if info.get("file"):
        lines.append(f"Source file: {info['file']}")
    if info.get("family"):
        lines.append(f"Family: {info['family']}")
    lines.append("")

    def section(title, fields):
        lines.append(f"[{title}]")
        if fields:
            for label, value in fields:
                lines.append(f"{label}: {value}")
        else:
            lines.append("(no data)")
        lines.append("")

    section("Dump info", info.get("dump", []))
    section("Common", info.get("common", []))
    section("Immobilizer", info.get("immobilizer", []))

    key_data = info.get("key_data") or {}
    lines.append("[Key data]")
    lines.append(f"Adapted keys: {key_data.get('adapted', 0)}")
    lines.append("Top 4 bytes / bottom 4 bytes:")
    slots = key_data.get("slots", [])
    if slots:
        for slot in slots:
            top = slot.get("top", b"").hex(" ").upper()
            bottom = slot.get("bottom", b"").hex(" ").upper()
            note = "" if slot.get("adapted") else " (not adapted)"
            lines.append(f"Key {slot.get('slot')}: {top}   /   {bottom}{note}")
    else:
        lines.append("(no key slots)")
    lines.append("")

    section("Coding / MFD", info.get("coding", []))
    section("Service interval", info.get("service", []))
    section("Scaling & calibration", info.get("scaling", []))
    section("Warning sounds", info.get("warning_sounds", []))
    section("Fuel gauge", info.get("fuel", []))
    section("Coolant gauge", info.get("coolant", []))
    section("Modification flags", info.get("mod_flags", []))
    features = info.get("features", [])
    section("Display & lighting", features[:5])
    section("Feature flags", features[5:])
    section("Patch block", info.get("patch", []))
    return "\n".join(lines).rstrip() + "\n"


def print_identify(path: str) -> None:
    b = load_dump(path)
    fam = detect_family(b)
    L = LAYOUTS[fam]
    v1, v2 = vins(b, fam)
    ids = immo_ids(b, fam)
    skcs = skc_copies(b, fam)
    lvl, access_raw = access_level(b, fam)
    km, words = odometer_km(b, fam)
    ks = checksum_status(b, fam)
    diag = immo_diagnosis(b, fam)
    patch = parse_patch(b, fam)
    dump_info = decode_dump_info(b, fam)

    print(f"=== {path} ===")
    print(f"Dump info: {dump_info['summary']}")
    print(f"Family: {fam}  ({len(b)}-byte 93C86 EEPROM)")
    panel, ver = decode_panel(b, fam)
    print(f"Panel number: {panel or '(blank)'}   Software/panel version: {ver or '(blank)'}")
    print(f"VIN1: {v1}   VIN2: {v2}")
    print(f"Immo ID copies: {ids}")
    print(f"SKC: {skcs[0]:05d} (0x{skcs[0]:04X}); copies: "
          f"{', '.join(f'{x:05d}' for x in skcs)}")
    print(f"Access level: {lvl}; raw: {access_raw.hex(' ').upper()}")
    can_raw, can_label = decode_can_source(b, fam)
    print(f"CAN source byte 0x65: 0x{can_raw:02X} ({can_label})")
    print(f"Odometer: {km} km (even; EEPROM stores 2 km units). Words: {words}")
    print(f"K-value/speedo checksum: stored 0x{ks[0]:02X}, expected 0x{ks[1]:02X}, "
          f"{'OK' if ks[2] else 'MISMATCH'}")
    print("")
    print("Immobilizer:")
    print(f"  keycount raw: {diag['keycount'].hex(' ').upper()} (low nibble {diag['keycount'][0] & 0x0F})")
    print(f"  immo status raw: {diag['status'].hex(' ').upper()} -> status {diag['status_low']} "
          f"({diag['status_name']})")
    if diag["message_off"]:
        print("  0x10 message/beep-disable flag: SET (hides message/beep; LED logic unchanged)")
    print(f"  key IDs in bank1/bank2: {diag['keys_bank1']} / {diag['keys_bank2']}")
    print(f"  immo key present: {diag['immo_key_present']} (first copy {diag['raw_immo_key']})")
    ik = decode_immo_key(b, fam)
    print(f"  immo key value: {format_hex_groups(ik['display']) if ik['present'] else '(missing)'} "
          f"(raw {format_hex_groups(ik['raw'])})")
    print(f"  Adapted-data heuristic: {'YES' if diag['adapted'] else 'NO'}")
    if diag["reasons"]:
        for r in diag["reasons"]:
            print(f"    - {r}")
    if diag["warnings"]:
        for w in diag["warnings"]:
            print(f"    ! {w}")
    if diag["adapted"]:
        print("  => Key/immo data appears complete. The LED should extinguish when a matching "
              "transponder key is presented and the cluster's immobilizer check succeeds.")
    else:
        print("  => Immo data is incomplete/not adapted. The LED will normally keep flashing. "
              "Clone all immo areas from a matched cluster (optionally with its key/pill), or "
              "patch firmware / remove the LED.")
    print("")
    print("Key data:")
    kd = decode_key_data(b, fam)
    print(f"  adapted keys: {kd['adapted']}")
    for slot in kd["slots"]:
        mark = "adapted" if slot["adapted"] else "empty"
        print(f"  key {slot['slot']}: {format_hex_groups(slot['full'])}  ({mark})")
    print("")
    print("Memory patch block:")
    if patch["valid"]:
        print(f"  VALID at 0x{patch['offset']:03X}; ROM ID {patch['rom_id']} "
              f"(H4=0x{patch['h4']:02X}, H5=0x{patch['h5']:02X}); "
              f"code {patch['code_len']} bytes, data {patch['data_len']} bytes, "
              f"always-flag {patch['always_flag']}")
        print("  ROM byte patches (physical address -> replacement):")
        for addr, val in patch["patches"]:
            print(f"    0x{addr:06X} <- 0x{val:02X}")
    else:
        print(f"  not a valid patch at 0x{patch['offset']:03X}: {patch['header'].hex(' ').upper()}")
        for r in patch["reasons"]:
            print(f"    - {r}")
    known = known_patch_label(b, fam, patch)
    if known:
        print(f"  Known patch: {known}")
    print("")
    print("Display / feature configuration:")
    for which in ("clock", "scales", "needles"):
        br = decode_brightness(b, fam, which)
        print(f"  brightness_{which}: {br['label']}  value={br['raw'].hex(' ').upper()} "
              f"auto={bytes(br['auto_raw']).hex(' ').upper()}")
    di = decode_dash_illum(b, fam)
    print(f"  dash_illum: {di['label']}  raw=0x{di['raw']:02X} (low nibble 0x{di['low']:X})")
    mf = decode_mfa_brightness(b, fam)
    hint = f"  [{mf['display_hint']} hint]" if mf.get("display_hint") else ""
    print(f"  mfa_brightness: {mf['label']}  raw={mf['raw'].hex(' ').upper()}{hint}")
    flags = decode_feature_flags(b, fam)
    print(f"  welcome: {'enabled' if flags['welcome']['enabled'] else ('disabled (field present)' if flags['welcome']['present'] else 'not present / 0x%02X' % flags['welcome']['raw'])}  raw=0x{flags['welcome']['raw']:02X}")
    print(f"  dte: {'on' if flags['distance_to_empty']['on'] else 'off'}  raw=0x{flags['distance_to_empty']['raw']:02X}")
    print(f"  avg_fuel_15_5: {'on' if flags['avg_fuel_15_5']['on'] else 'off'}  raw=0x{flags['avg_fuel_15_5']['raw']:02X}")
    print(f"  g266: {'disabled' if flags['g266']['disabled'] else 'enabled'}  raw=0x{flags['g266']['raw']:02X}")
    print(f"  multiwheel_can: {'on' if flags['multiwheel_can']['on'] else 'off'}  raw=0x{flags['multiwheel_can']['raw']:02X}")
    print(f"  outside_temp: raw=0x{flags['outside_temp']['raw']:02X}")
    print(f"  rear_door_warning: {'on' if flags['rear_door_warning']['on'] else 'off'}  raw=0x{flags['rear_door_warning']['raw']:02X}")
    print(f"  cruise_lamp: {'on' if flags['cruise_lamp']['on'] else 'off'}  raw=0x{flags['cruise_lamp']['raw']:02X}")
    print(f"  blackice_warning: {'disabled' if flags['blackice_warning']['disabled'] else 'enabled'}  raw=0x{flags['blackice_warning']['raw']:02X}")
    print(f"  gong_manner: {'on' if flags['gong_manner']['on'] else 'off'}  "
          f"0x{flags['gong_manner']['a']:03X}=0x{flags['gong_manner']['raw_a']:02X}, "
          f"0x{flags['gong_manner']['b']:03X}=0x{flags['gong_manner']['raw_b']:02X}")
    if flags["current_mileage"] is not None:
        print(f"  current_mileage: {'on' if flags['current_mileage']['on'] else 'off'}  raw=0x{flags['current_mileage']['raw']:02X}")
    else:
        print("  current_mileage: not enabled for VWK501 dumps")
    sb = flags["seat_belt"]["label"]
    print(f"  seat_belt: {sb if sb is not None else 'n/a (VWK503 only)'}")
    print("")
    print("Field-map fields (not all bench-verified):")
    dt_off = _need(b, fam, "display_type")
    dt = decode_display_type(b, fam)
    print(f"  display_type at 0x{dt_off:03X}: 0x{dt['raw']:02X} -> {dt['hi_name']} "
          f"(high nibble 0x{dt['hi']:X}); clock-screen type nibble 0x{dt['lo']:X}")
    vt_off = _need(b, fam, "vehicle_type")
    vt_val, vt_name = decode_vehicle_type(b, fam)
    print(f"  vehicle_type at 0x{vt_off:03X}: 0x{vt_val:02X} ({vt_name})")
    last, crawl, crev = decode_coding(b, fam)
    soft = decode_soft_coding(b, fam)
    print(f"  coding_last: 0x{last:02X}; coding raw={crawl.hex(' ').upper()} "
          f"reversed={crev.hex(' ').upper()}")
    if soft["text"]:
        print(f"  soft_coding: {soft['text']} (equipment {soft['equipment']:02d}, "
              f"country {soft['country']} {soft['country_name']}, service interval "
              f"{soft['service_interval']}, speed pulses {soft['speed_pulses']}); "
              f"repeat byte 0x{last:02X} {'OK' if soft['repeat_ok'] else 'MISMATCH'}")
        print(f"    country: {soft['country_description']}")
    else:
        print(f"  soft_coding: invalid/non-decimal (equipment={soft['equipment']}, "
              f"country={soft['country']}, service={soft['service_interval']}, "
              f"speed={soft['speed_pulses']})")
    lang, lang_name = decode_mfa_language(b, fam)
    print(f"  mfa_language: 0x{lang:02X} ({lang_name}) "
          "[standard VW adaptation-channel-4 mapping; not bench-verified on VWK501/VWK503]")
    ce_off, ce_mask = LAYOUTS[fam]["clock_enable"]
    cbit = bool(b[ce_off] & ce_mask)
    print(f"  digital-clock enable bit (0x{ce_mask:02X} at 0x{ce_off:03X}): "
          f"{'SET (clock absent/analog per field map)' if cbit else 'clear (digital clock on per field map)'}")
    print("")
    svc = decode_service_interval(b, fam)
    print("Service interval:")
    print(f"  days since last service: {svc['days_since']}")
    print(f"  mileage since last service: {svc['km_since']} km")
    print(f"  service interval in days: {svc['interval_days']}")
    print(f"  service interval in km min/max: {svc['min_km']} / {svc['max_km']}")
    print(f"  service warning threshold: {svc['threshold_km']} km")
    print(f"  secondary threshold: {svc['secondary_threshold_km']} km")
    print(f"  service reset flag: 0x{svc['reset_flag']:02X}")
    print(f"  service field +0x0C: 0x{svc['code']:02X}")
    print(f"  raw record at 0x{svc['offset']:03X}: {svc['raw'].hex(' ').upper()}")
    print("")
    k_off, _ = LAYOUTS[fam]["fields"]["k_value"]
    k_value = int.from_bytes(b[k_off:k_off + 2], "little")
    print("Scaling / calibration:")
    print(f"  K-value: 0x{k_value:04X} ({k_value})")
    print(f"  speed pulses (coding): {soft['speed_pulses']}")
    sc = decode_scaling(b, fam)
    print(f"  speed scale (map-derived): {sc['speed_scale'] if sc['speed_scale'] is not None else 'unknown'} km/h")
    print(f"  tach scale (map-derived): {sc['tach_scale'] if sc['tach_scale'] is not None else 'unknown'} rpm")
    print("  speed curve (km/h): " + ", ".join(f"{v:.2f}" for v in decode_speed_curve(b, fam)["kmh"]))
    print("  speed stepper curve: " + ", ".join(str(v) for v in sc["speed_steps"]))
    print("  rpm curve: " + ", ".join(str(v) for v in sc["rpm_curve"]))
    print("  rpm stepper curve: " + ", ".join(str(v) for v in sc["rpm_steps"]))
    print("")
    snd = decode_warning_sounds(b, fam)
    print("Warning sounds:")
    print(f"  beep frequency (0..255): {snd['beep_hz']}")
    print(f"  chime frequency (0..255): {snd['gong_hz']}")
    print(f"  beep volume (0..255): {snd['beep_volume']}")
    print(f"  chime volume (0..255): {snd['gong_volume']}")
    print(f"  120 km/h warning: {'yes' if snd['speed_warning'] else 'no'}")
    print(f"  forgotten-light buzzer: {'yes' if snd['forgotten_light_warning'] else 'no'}")
    print("")
    fuel = decode_fuel_gauge(b, fam)
    print("Fuel gauge:")
    print(f"  parallel shift: {fuel['shift_raw']} ({fuel['shift_liters']:+.2f} L)")
    print(f"  refuel warning: {fuel['refuel_warning_liters']:.3f} L")
    print("  volume points (L): " + ", ".join(f"{v:.3f}" for v in fuel["volumes"]))
    print("  stepper positions: " + ", ".join(str(v) for v in fuel["positions"]))
    print("")
    cool = decode_coolant_gauge(b, fam)
    print("Coolant gauge:")
    print(f"  first/second warning: {cool['first_warning']} / {cool['second_warning']} C")
    print("  temperature points (C): " + ", ".join(f"{v:.3f}" for v in cool["temperatures"]))
    print("  stepper positions: " + ", ".join(str(v) for v in cool["positions"]))
    print("")
    mf = decode_mod_flags(b, fam)
    print("Modification flag bytes:")
    for name in BIT_FLAG_NAMES:
        print(f"  {name}: {'on' if mf[name]['on'] else 'off'} "
              f"(0x{mf[name]['addr']:03X} mask 0x{mf[name]['mask']:02X})")
    print(f"  door_status_can: {'on' if mf['door_status_can']['on'] else 'off'} "
          f"(0x{mf['door_status_can']['addr']:03X}=0x{mf['door_status_can']['raw']:02X})")
    print("")


def mods_text(include_header: bool = True) -> str:
    lines = []
    if include_header:
        lines.append("Available mods (use: --mod name=value):")
    lines += [
        "  [verified] = byte-level effect checked by differential testing;",
        "  [map] = from the documented field map; not hardware-bench verified;",
        "  [standard] = field-map address with standard VW adaptation/channel-4 and country",
        "               tables; not bench-verified on VWK501/VWK503;",
        "  [patch] = built-in sweep patches; not bench-verified here. See REPORT.md 3.6.1-3.6.3.",
    ]
    for name, m in MODS.items():
        src = m.get("source", "verified")
        lines.append(f"  {name:<18} [{src}] {m['help']}")
    lines += [
        "",
        "Notes:",
        "  * immo_msg_off only hides the FIS warning message/beep. The immobilizer LED is",
        "    controlled by the cluster's key/adaptation state; see `clone` and REPORT.md.",
        "  * Some option labels are simplified. The field map assigns additional functions",
        "    to some of the same bytes (e.g. blackice/display type, outside temp, rear door,",
        "    multi-wheel, gong manner). Byte-level effects are verified; the human-readable",
        "    function labels need bench verification. See REPORT.md section 4.9.",
        "  * needle_sweep and full_sweep select a variant from the detected family and existing ROM ID;",
        "    led_sweep is the LED sweep variant and full_sweep_501 is a VWK501 compatibility alias.",
        "    All overwrite the factory patch block and require an existing matching factory patch plus",
        "    a Midline/Highline display. Back up the EEPROM first; see REPORT.md sections 3.6.1-3.6.4.",
    ]
    return "\n".join(lines)


def print_mods() -> None:
    print(mods_text())


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

# RAM map for VWK501MH 01.10.  The main MCU has
# 6 KB RAM plus 2 KB of registers; the first 0x1800 bytes of a 0x2000-byte
# RAM/register image are RAM and the upper 0x800 bytes are the likely U-port /
# output-latch area.  The RAM addresses differ for other software versions;
# these annotations are a guide, not a guarantee.
RAM_FIELD_RANGES = (
    (0x0100, 0x013F, "Keys"),
    (0x0140, 0x0147, "ImmoKey"),
    (0x0BFB, 0x0C02, "Odometer checksum"),
    (0x0C7F, 0x0C90, "VIN1/VIN2"),
    (0x15A6, 0x15AB, "KeyCount/ImmoStatus"),
    (0x15BE, 0x15CB, "ImmoId"),
    (0x15CC, 0x15CD, "SKC"),
    (0x15CE, 0x15CF, "GWLogin"),
)
RAM_REGISTER_START = 0x1800
RAM_REGISTER_END = 0x1FFF
RAM_EXPECTED_SIZE = 0x2000


def ram_field_label(addr: int) -> str:
    for start, end, label in RAM_FIELD_RANGES:
        if start <= addr <= end:
            return label
    if RAM_REGISTER_START <= addr <= RAM_REGISTER_END:
        return "register space"
    if addr == 0x0E7C:
        return "patch code start"
    return "other RAM"


def bit_change_note(old: int, new: int) -> str:
    diff = old ^ new
    if diff and (diff & (diff - 1)) == 0:
        bit = diff.bit_length() - 1
        return f" (bit {bit} {'set' if new & diff else 'cleared'})"
    return ""


def cmd_ramdiff(args) -> int:
    with open(args.a, "rb") as f:
        a = f.read()
    with open(args.b, "rb") as f:
        b = f.read()
    if not a or not b:
        raise ClusterError("one of the RAM dumps is empty")
    if len(a) != len(b):
        raise ClusterError(f"RAM dumps differ in length: {len(a)} vs {len(b)}")
    base = args.base
    limit = args.max
    changes = [(base + i, a[i], b[i]) for i in range(len(a)) if a[i] != b[i]]
    print(f"RAM diff: {args.a} -> {args.b}")
    print(f"  bytes: 0x{len(a):X}; base: 0x{base:X}; changed: {len(changes)}")
    if len(a) != RAM_EXPECTED_SIZE:
        print(f"  note: expected a full 0x{RAM_EXPECTED_SIZE:X}-byte RAM/register dump; "
              "diffing anyway")
    if not changes:
        print("  no differences")
        return 0
    reg = [(addr, old, new) for addr, old, new in changes
           if RAM_REGISTER_START <= addr <= RAM_REGISTER_END]
    known = []
    for start, end, label in RAM_FIELD_RANGES:
        n = sum(1 for addr, _old, _new in changes if start <= addr <= end)
        if n:
            known.append((label, start, end, n))
    print(f"  register-space changes (0x{RAM_REGISTER_START:X}-0x{RAM_REGISTER_END:X}): {len(reg)}")
    if known:
        print("  known VWK501MH 01.10 RAM-field changes:")
        for label, start, end, n in known:
            print(f"    0x{start:04X}-0x{end:04X} {label}: {n}")
    else:
        print("  known VWK501MH 01.10 RAM fields: none changed")
    if reg:
        print("  register-space changes:")
        for addr, old, new in (reg[:limit] if limit else reg):
            print(f"    0x{addr:04X}: 0x{old:02X} -> 0x{new:02X}{bit_change_note(old, new)}")
        if limit and len(reg) > limit:
            print(f"    ... {len(reg) - limit} more (use --max 0 to show all)")
    others = [(addr, old, new) for addr, old, new in changes
              if not (RAM_REGISTER_START <= addr <= RAM_REGISTER_END)]
    if others:
        print("  other changes:")
        for addr, old, new in (others[:limit] if limit else others):
            label = ram_field_label(addr)
            suffix = f"  [{label}]" if label != "other RAM" else ""
            print(f"    0x{addr:04X}: 0x{old:02X} -> 0x{new:02X}"
                  f"{bit_change_note(old, new)}{suffix}")
        if limit and len(others) > limit:
            print(f"    ... {len(others) - limit} more (use --max 0 to show all)")
    print("  note: register-space changes are candidates for the LED/output latch; "
          "single-bit changes are the most interesting. This is not proof.")
    return 0


# Physical/mapped ROM address translation for the CDC16xxF-E.
# The patch module's data block uses physical ROM addresses; the memory-dump
# addresses are mapped addresses.  The bank sequence comes from the documented
# memory-dump layout.  The table's last rows appear to contain typos/omissions;
# this is the consistent mapping.
ROM_PHYS_BANK0_START = 0x02000
ROM_PHYS_BANK0_END = 0x07FFF
ROM_PHYS_BANK_START = 0x08000
ROM_PHYS_END = 0x2FFFF
ROM_MAPPED_BANK0_START = 0x02000
ROM_MAPPED_BANK0_END = 0x07FFF
ROM_MAPPED_WINDOW_START = 0x18000
ROM_MAPPED_WINDOW_STEP = 0x10000
ROM_MAPPED_WINDOW_COUNT = 5


def phys_to_mapped(addr: int):
    if ROM_PHYS_BANK0_START <= addr <= ROM_PHYS_BANK0_END:
        return addr, 0, addr, "ROM"
    if ROM_PHYS_BANK_START <= addr <= ROM_PHYS_END:
        bank = (addr - ROM_PHYS_BANK_START) // 0x8000
        offset = (addr - ROM_PHYS_BANK_START) % 0x8000
        mapped = ROM_MAPPED_WINDOW_START + bank * ROM_MAPPED_WINDOW_STEP + offset
        return mapped, bank + 1, offset, "ROM"
    return None


def mapped_to_phys(addr: int):
    if ROM_MAPPED_BANK0_START <= addr <= ROM_MAPPED_BANK0_END:
        return addr, 0, addr, "ROM"
    window_end = (ROM_MAPPED_WINDOW_START +
                  ROM_MAPPED_WINDOW_COUNT * ROM_MAPPED_WINDOW_STEP - 1)
    if ROM_MAPPED_WINDOW_START <= addr <= window_end:
        window = (addr - ROM_MAPPED_WINDOW_START) // ROM_MAPPED_WINDOW_STEP
        offset = (addr - ROM_MAPPED_WINDOW_START) % ROM_MAPPED_WINDOW_STEP
        if offset < 0x8000:
            bank = window + 1
            phys = ROM_PHYS_BANK_START + window * 0x8000 + offset
            return phys, bank, offset, "ROM"
    return None


def cmd_romaddr(args) -> int:
    for text in args.addr:
        addr = int(text, 0)
        printed = False
        if args.mode in ("auto", "physical"):
            res = phys_to_mapped(addr)
            if res:
                mapped, bank, offset, note = res
                print(f"0x{addr:05X} as physical -> 0x{mapped:05X} "
                      f"({note}, bank {bank}, offset 0x{offset:X})")
                printed = True
            elif args.mode == "physical":
                print(f"0x{addr:05X}: not a physical ROM address "
                      "(known physical ROM: 0x02000-0x07FFF, 0x08000-0x2FFFF)")
                printed = True
        if args.mode in ("auto", "mapped"):
            res = mapped_to_phys(addr)
            if res:
                phys, bank, offset, note = res
                print(f"0x{addr:05X} as mapped -> 0x{phys:05X} "
                      f"({note}, bank {bank}, offset 0x{offset:X})")
                printed = True
            elif args.mode == "mapped":
                print(f"0x{addr:05X}: not a mapped ROM address "
                      "(known mapped ROM: 0x02000-0x07FFF, 0x18000-0x5FFFF in "
                      "0x10000 windows with 0x8000 ROM)")
                printed = True
        if not printed:
            print(f"0x{addr:05X}: not in the known ROM windows")
    return 0


ROMREF_DEFAULTS = (
    (0x0100, "Keys"),
    (0x0140, "ImmoKey"),
    (0x0BFB, "Odometer checksum"),
    (0x0C7F, "VIN1/VIN2"),
    (0x0E7C, "Patch code load"),
    (0x15A6, "KeyCount/ImmoStatus"),
    (0x15BE, "ImmoId"),
    (0x15CC, "SKC"),
    (0x15CE, "GWLogin"),
)


def rom_chunks(data: bytes):
    """Return (mapped_start, file_offset, length) chunks of a concatenated ROM.

    Concatenate the bank-0 dump (0x02000-0x07FFF, 0x6000 bytes) followed by 1-5
    bank dumps of 0x8000 bytes at mapped 0x18000 + (i-1)*0x10000.  This tool
    accepts the 6-bank (0x2E000), 5-bank (0x26000) and 4-bank (0x1E000) forms,
    plus a 3-bank (0x16000) form.
    """
    size = len(data)
    if size < 0x6000:
        raise ClusterError("ROM image is shorter than the 24 KB bank-0 chunk")
    extra = size - 0x6000
    if extra % 0x8000:
        raise ClusterError(
            "ROM image size is not 0x6000 + N*0x8000; concatenate the bank-0 "
            "0x6000 dump with whole 0x8000 bank files")
    n_extra = extra // 0x8000
    if not 2 <= n_extra <= 5:
        raise ClusterError(
            f"expected 3-6 banks (bank 0 + 2-5 extra), found {n_extra + 1}; "
            "the bank dumps produce 4-6 banks")
    chunks = [(0x02000, 0, 0x6000)]
    for i in range(n_extra):
        chunks.append((0x18000 + i * 0x10000, 0x6000 + i * 0x8000, 0x8000))
    return chunks


def rom_chunk_at(data: bytes, file_offset: int):
    """Return the mapped address and chunk metadata for a file offset."""
    for mapped_start, chunk_off, length in rom_chunks(data):
        if chunk_off <= file_offset < chunk_off + length:
            return mapped_start + (file_offset - chunk_off), mapped_start, chunk_off, length
    return None


def cmd_romrefs(args) -> int:
    with open(args.rom, "rb") as f:
        data = f.read()
    chunks = rom_chunks(data)
    print(f"ROM: {args.rom} ({len(data)} bytes, {len(chunks)} banks)")
    if len(data) >= 0x110:
        hdr = data[0x100:0x10A]
        ascii_hdr = "".join(chr(c) if 32 <= c < 127 else "." for c in hdr)
        print(f"  header at mapped 0x2100: {ascii_hdr!r} raw={hdr.hex(' ')}")
    for marker in (b"VWK501MH", b"VWK503MH", b"VWK502MH",
                   b"VWK501LL", b"VWK503LL"):
        for chunk_start, file_off, length in chunks:
            segment = data[file_off:file_off + length]
            pos = 0
            while True:
                hit = segment.find(marker, pos)
                if hit < 0:
                    break
                print(f"  marker {marker.decode()}: mapped 0x{chunk_start + hit:05X} "
                      f"(file 0x{file_off + hit:05X})")
                pos = hit + 1
    if args.addr:
        targets = []
        for text in args.addr:
            addr = int(text, 0)
            if not 0 <= addr <= 0xFFFF:
                raise ClusterError(f"RAM reference address out of 16-bit range: {text}")
            targets.append((addr, ram_field_label(addr)))
    else:
        targets = list(ROMREF_DEFAULTS)
    print("16-bit little-endian RAM-reference search:")
    for addr, label in targets:
        pattern = struct.pack("<H", addr)
        hits = []
        for chunk_start, file_off, length in chunks:
            segment = data[file_off:file_off + length]
            pos = 0
            while True:
                idx = segment.find(pattern, pos)
                if idx < 0:
                    break
                hits.append((chunk_start + idx, file_off + idx,
                             segment[max(0, idx - 4):min(len(segment), idx + 6)]))
                pos = idx + 1
        print(f"  0x{addr:04X} {label}: {len(hits)} hit(s)")
        for mapped, file_off, context in hits:
            phys_info = mapped_to_phys(mapped)
            if phys_info:
                phys, bank, offset, _note = phys_info
                where = f"physical 0x{phys:05X}, bank {bank}, offset 0x{offset:X}"
            else:
                where = "not in a known mapped ROM window"
            print(f"    mapped 0x{mapped:05X} (file 0x{file_off:05X}; {where}): "
                  f"{context.hex(' ')}")
    print("note: these are 16-bit little-endian hits in code or data; disassemble "
          "around the candidates. Use --addr to restrict the search.")
    return 0


def cmd_mods(_args) -> int:
    print_mods()
    return 0


def cmd_identify(args) -> int:
    rc = 0
    for p in args.files:
        try:
            print_identify(p)
        except Exception as e:
            print(f"ERROR {p}: {e}", file=sys.stderr)
            rc = 1
    return rc


def apply_one_mod(b: bytearray, fam: str, mod: str) -> str:
    if "=" in mod:
        name, val = mod.split("=", 1)
    else:
        name, val = mod, None
    name = name.strip().lower()
    if name not in MODS:
        raise ModError(f"unknown mod '{name}' (use `mods` to list)")
    return MODS[name]["fn"](b, fam, val)


def parse_set_byte_item(item: str, prefix: str = "set-byte") -> Tuple[int, int]:
    """Parse one ADDR=VALUE edit and validate its range."""
    if "=" not in item:
        raise ClusterError(f"{prefix} expects ADDR=VALUE, got {item}")
    a, v = item.split("=", 1)
    off = int(a, 0)
    val = int(v, 0)
    if not 0 <= off < EEPROM_SIZE:
        raise ClusterError(f"address 0x{off:X} outside 2048-byte EEPROM")
    if not 0 <= val <= 0xFF:
        raise ClusterError(f"value 0x{val:X} outside byte range")
    return off, val


def simulate_apply(b: bytes, fam: str, mods=(), set_bytes=(),
                   fix_checksum_flag: bool = False) -> dict:
    """Apply mods/set-bytes/checksum to a copy and report every changed byte.

    The order matches ``cmd_apply``: mods first, then set-byte edits, then the
    optional checksum fix.  A later operation that changes an address already
    changed by an earlier operation is recorded as a conflict.
    """
    work = bytearray(b)
    original = bytes(b)
    steps = []
    conflicts = []
    messages = []
    writers = {}

    def finish_step(kind: str, source: str, before: bytes, message: str) -> None:
        after = bytes(work)
        changes = []
        for off in range(EEPROM_SIZE):
            old = before[off]
            new = after[off]
            if old == new:
                continue
            changes.append((off, old, new))
            prior = writers.get(off)
            if prior:
                conflicts.append({
                    "address": off,
                    "earlier": prior[-1]["source"],
                    "earlier_value": prior[-1]["new"],
                    "later": source,
                    "later_value": new,
                    "before": old,
                })
            writers.setdefault(off, []).append({"source": source, "new": new})
        steps.append({
            "kind": kind,
            "source": source,
            "message": message,
            "changes": changes,
        })
        messages.append(message)

    for mod in mods or ():
        before = bytes(work)
        message = apply_one_mod(work, fam, mod)
        finish_step("mod", mod, before, message)

    for item in set_bytes or ():
        off, val = parse_set_byte_item(item, "set-byte")
        before = bytes(work)
        old = work[off]
        work[off] = val
        message = f"set-byte 0x{off:03X}: 0x{old:02X} -> 0x{val:02X}"
        finish_step("set-byte", f"set-byte {item}", before, message)

    if fix_checksum_flag:
        before = bytes(work)
        old, new = fix_checksum(work, fam)
        message = f"K-value/speedo checksum 0x{old:02X} -> 0x{new:02X}"
        finish_step("checksum", "K-value/speedo checksum", before, message)

    stored, expected, ok = checksum_status(work, fam)
    warnings = []
    if not ok:
        warnings.append(
            f"K-value/speedo checksum is invalid (stored 0x{stored:02X}, "
            f"expected 0x{expected:02X})."
        )
    final = bytes(work)
    return {
        "family": fam,
        "original": original,
        "final": final,
        "steps": steps,
        "messages": messages,
        "conflicts": conflicts,
        "warnings": warnings,
        "checksum": {"stored": stored, "expected": expected, "ok": ok},
        "changed": [(off, original[off], final[off])
                    for off in range(EEPROM_SIZE)
                    if original[off] != final[off]],
    }


def probe_mod_values(b: bytes, fam: str, name: str, values) -> dict:
    """Try candidate values for one mod on a throwaway copy.

    Stops at the first candidate that changes the image.  A successful
    candidate that does not change the image is still reported so callers can
    distinguish "cannot apply" from "already in that state".
    """
    applied = []
    errors = []
    for value in values:
        modstr = name if value is None else f"{name}={value}"
        trial = bytearray(b)
        try:
            message = apply_one_mod(trial, fam, modstr)
        except Exception as exc:
            errors.append({"value": value, "error": str(exc)})
            continue
        changed = trial != b
        applied.append({"value": value, "changed": changed, "message": message})
        if changed:
            return {
                "name": name,
                "available": True,
                "reason": "",
                "results": applied,
                "errors": errors,
                "changed": True,
            }
    if applied:
        reason = "applies but no test value changes this image"
    elif errors:
        reason = errors[0]["error"]
    else:
        reason = "no candidate value to test"
    return {
        "name": name,
        "available": False,
        "reason": reason,
        "results": applied,
        "errors": errors,
        "changed": False,
    }


def cmd_apply(args) -> int:
    b = load_dump(args.input)
    fam = detect_family(b)
    messages = []
    for mod in args.mod:
        messages.append(apply_one_mod(b, fam, mod))
    for item in args.set_byte:
        off, val = parse_set_byte_item(item, "--set-byte")
        old = b[off]
        b[off] = val
        messages.append(f"set-byte 0x{off:03X}: 0x{old:02X} -> 0x{val:02X}")
    if args.fix_checksum:
        old, new = fix_checksum(b, fam)
        messages.append(f"K-value/speedo checksum 0x{old:02X} -> 0x{new:02X}")
    stored, expected, ok = checksum_status(b, fam)
    if not ok:
        messages.append(f"WARNING: K-value/speedo checksum is invalid (stored 0x{stored:02X}, expected 0x{expected:02X}). "
                        "Use --fix-checksum if you modified that protected region.")
    save_dump(args.output, bytes(b))
    print(f"[{fam}] {args.input} -> {args.output}")
    for m in messages:
        print("  " + m)
    return 0


def cmd_apply_patch(args) -> int:
    b = load_dump(args.input)
    fam = detect_family(b)
    patch = read_hex_file(args.hex)
    info = parse_patch_bytes(patch, fam)
    if not info.get("valid"):
        raise ClusterError("patch block is invalid: " +
                           "; ".join(info.get("reasons", ["unknown"])))
    old = parse_patch(b, fam)
    if args.expect_rom:
        expected = args.expect_rom.upper()
        if len(expected) != 4 or any(ch not in "0123456789ABCDEF" for ch in expected):
            raise ClusterError("--expect-rom must be 4 hex digits, e.g. 00AE")
        if info["rom_id"] != expected:
            raise ClusterError(
                f"patch ROM ID {info['rom_id']} does not match --expect-rom {expected}")
        if old.get("valid") and old["rom_id"] != expected:
            raise ClusterError(
                f"target's existing patch ROM ID {old['rom_id']} does not match --expect-rom {expected}")
    else:
        expected = info["rom_id"]
        if not old.get("valid"):
            raise ClusterError(
                "target has no valid existing patch, so the ROM ID cannot be identified. "
                "Provide --expect-rom (from the cluster sticker) or do not proceed.")
        if old["rom_id"] != info["rom_id"]:
            raise ClusterError(
                f"patch ROM ID {info['rom_id']} does not match target's existing patch "
                f"ROM ID {old['rom_id']}")
    message = apply_patch_block(b, fam, patch, expected_rom=expected,
                                require_existing=bool(old.get("valid")),
                                check_display=False)
    stored, exp, ok = checksum_status(b, fam)
    save_dump(args.output, bytes(b))
    print(f"[{fam}] {args.input} -> {args.output}")
    if old.get("valid"):
        print(f"  replacing existing patch: ROM ID {old['rom_id']}, code {old['code_len']} bytes, "
              f"data {old['data_len']} bytes, {len(old['patches'])} ROM patches")
    else:
        print("  replacing: no existing valid patch")
    print("  " + message)
    if ok:
        print(f"  K-value/speedo checksum still OK (0x{stored:02X}).")
    else:
        print(f"  WARNING: K-value/speedo checksum is invalid "
              f"(stored 0x{stored:02X}, expected 0x{exp:02X}).")
    return 0


def cmd_clone(args) -> int:
    donor = load_dump(args.donor)
    target = load_dump(args.target)
    fam_d = detect_family(donor)
    fam_t = detect_family(target)
    if args.fields:
        fields = [f.strip() for f in args.fields.split(",") if f.strip()]
    elif args.immo_only:
        fields = list(IMMO_ONLY_FIELDS)
    else:
        fields = list(CLONE_FIELDS)
    for f in fields:
        if f not in LAYOUTS[fam_d]["fields"] or f not in LAYOUTS[fam_t]["fields"]:
            raise ClusterError(f"unknown clone field '{f}'")
    print(f"Cloning {fam_d} -> {fam_t}: {', '.join(fields)}")
    diffs = []
    for f in fields:
        doff, ln = LAYOUTS[fam_d]["fields"][f]
        toff, ln_t = LAYOUTS[fam_t]["fields"][f]
        if ln != ln_t:
            raise ClusterError(f"field {f}: donor length {ln} != target length {ln_t}")
        src = bytes(donor[doff:doff + ln])
        old = bytes(target[toff:toff + ln])
        target[toff:toff + ln] = src
        if src != old:
            diffs.append(f)
        print(f"  {f:<12} donor 0x{doff:03X} -> target 0x{toff:03X} ({ln} bytes)"
              f"{'' if src != old else '  (already identical)'}")
    stored, expected, ok = checksum_status(target, fam_t)
    if not ok:
        print(f"  WARNING: target K-value/speedo checksum is invalid (0x{stored:02X} != 0x{expected:02X}).")
        if args.fix_checksum:
            old, new = fix_checksum(target, fam_t)
            print(f"  K-value/speedo checksum fixed: 0x{old:02X} -> 0x{new:02X}")
    save_dump(args.output, bytes(target))
    print(f"Wrote {args.output}")
    print("")
    # Diagnostic of the resulting target.
    tmp = bytearray(target)
    diag = immo_diagnosis(tmp, fam_t)
    print("Target immobilizer after clone:")
    print(f"  status raw {diag['status'].hex(' ').upper()} (status {diag['status_low']}: {diag['status_name']}); "
          f"keys bank1/bank2 {diag['keys_bank1']}/{diag['keys_bank2']}; "
          f"immo key {'present' if diag['immo_key_present'] else 'MISSING'}")
    if diag["adapted"]:
        print("  => Data looks complete/adapted. Use the transponder key(s) that belong to the donor's "
              "key IDs, or a working immobilizer pill from that cluster, so the cluster recognizes a key.")
    else:
        print("  => Data is not complete/adapted; the LED will still flash. Reasons:")
        for r in diag["reasons"]:
            print("     - " + r)
    if diag["warnings"]:
        print("  Warnings (non-blocking):")
        for w in diag["warnings"]:
            print("     - " + w)
    print("  Reminder: the ECU immobilizer state is independent. With the ECU immo deleted, only the "
          "cluster's own key/immo check controls the LED.")
    return 0


def cmd_checksum(args) -> int:
    b = load_dump(args.file)
    fam = detect_family(b)
    stored, expected, ok = checksum_status(b, fam)
    print(f"{args.file}: {fam} checksum stored 0x{stored:02X}, expected 0x{expected:02X}, "
          f"{'OK' if ok else 'MISMATCH'}")
    if args.fix:
        old, new = fix_checksum(b, fam)
        save_dump(args.fix, bytes(b))
        print(f"Wrote {args.fix} (checksum 0x{old:02X} -> 0x{new:02X})")
    return 0 if ok or args.fix else 1


def cmd_patchinfo(args) -> int:
    b = load_dump(args.file)
    fam = detect_family(b)
    p = parse_patch(b, fam)
    print(f"{args.file}: {fam}")
    print(f"patch offset 0x{p['offset']:03X}, header {p['header'].hex(' ').upper()}")
    if not p["valid"]:
        print("NOT A VALID PATCH BLOCK:")
        for r in p["reasons"]:
            print("  - " + r)
        return 1
    print(f"valid: yes, ROM ID {p['rom_id']}, code {p['code_len']} bytes, data {p['data_len']} bytes, "
          f"always-install={p['always_flag']}")
    print(f"trailer {p['trailer'].hex(' ').upper()} (decoded {p['trailer_value']}); "
          f"mask covers patch count: {p['trailer_ok']} (exact: {p.get('trailer_exact')})")
    known = known_patch_label(b, fam, p)
    if known:
        print(f"KNOWN PATCH: {known}")
    print("ROM byte patches:")
    for addr, val in p["patches"]:
        print(f"  0x{addr:06X} <- 0x{val:02X}")
    print("code block (6502 bytes):")
    print("  " + p["code"].hex(" "))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="VW MK4/Passat B5 VDO VWK501/VWK503 2048-byte EEPROM tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("identify", help="decode one or more dumps")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_identify)

    p = sub.add_parser("info", help="alias for identify")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_identify)

    p = sub.add_parser("mods", help="list available EEPROM mods")
    p.set_defaults(func=cmd_mods)

    p = sub.add_parser("apply", help="apply mods / raw edits and write a new dump")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--mod", action="append", default=[], metavar="NAME[=VALUE]")
    p.add_argument("--set-byte", action="append", default=[], metavar="ADDR=VALUE")
    p.add_argument("--fix-checksum", action="store_true",
                   help="recalculate the K-value/speedo checksum byte")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser(
        "apply-patch",
        help="overwrite the EEPROM patch module with a validated hex patch block")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--hex", required=True, metavar="FILE",
                   help="file with the patch block as hex pairs and whitespace")
    p.add_argument("--expect-rom", metavar="XXXX",
                   help="expected 4-hex-digit ROM ID (needed when the target has no existing patch)")
    p.set_defaults(func=cmd_apply_patch)

    p = sub.add_parser("clone", help="clone immobilizer/identity data from a donor dump")
    p.add_argument("donor")
    p.add_argument("target")
    p.add_argument("output")
    p.add_argument("--fields", help="comma-separated fields (default: all 10 clone fields)")
    p.add_argument("--immo-only", action="store_true",
                   help="copy only keys, immo_key, keycount, immo_status, immo_id, skc, VIN1, VIN2")
    p.add_argument("--fix-checksum", action="store_true")
    p.set_defaults(func=cmd_clone)

    p = sub.add_parser("checksum", help="check or fix the K-value/speedo checksum")
    p.add_argument("file")
    p.add_argument("--fix", metavar="OUT", help="write a fixed copy to OUT")
    p.set_defaults(func=cmd_checksum)

    p = sub.add_parser("patchinfo", help="show the EEPROM memory-patch block")
    p.add_argument("file")
    p.set_defaults(func=cmd_patchinfo)

    p = sub.add_parser(
        "ramdiff",
        help="compare two RAM/register dumps (e.g. immobilizer LED on vs off)")
    p.add_argument("a", help="first RAM/register image (e.g. LED flashing)")
    p.add_argument("b", help="second RAM/register image (e.g. LED off)")
    p.add_argument("--base", type=lambda s: int(s, 0), default=0,
                   help="address of byte 0 in the dump (default 0)")
    p.add_argument("--max", type=int, default=256,
                   help="maximum changed bytes to list (0 = all; default 256)")
    p.set_defaults(func=cmd_ramdiff)

    p = sub.add_parser(
        "romaddr",
        help="translate CDC16xxF-E physical/mapped ROM addresses")
    p.add_argument("addr", nargs="+", help="hex address(es), e.g. 0x16686")
    p.add_argument("--mode", choices=["auto", "physical", "mapped"], default="auto",
                   help="interpret the address as physical, mapped, or show both")
    p.set_defaults(func=cmd_romaddr)

    p = sub.add_parser(
        "romrefs",
        help="search a concatenated ROM for 16-bit references to RAM addresses")
    p.add_argument("rom", help="concatenated cluster_rom.bin (bank-0 0x6000 + N*0x8000)")
    p.add_argument("--addr", action="append", default=[], metavar="ADDR",
                   help="RAM address to search (hex; default: known immo/cluster fields)")
    p.set_defaults(func=cmd_romrefs)
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ClusterError, OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

