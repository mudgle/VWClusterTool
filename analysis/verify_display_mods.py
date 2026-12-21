#!/usr/bin/env python3
"""Tests for the remaining display/identity EEPROM decoders and mods.

Covers:
* MFA language (VW adaptation channel 4 standard mapping)
* soft-coding decode (equipment/country/service interval/speed pulses)
* country code setter (units/clock/consumption/default language)
* vehicle_type setter (car image / vehicle family)
* Passat-cluster-in-Golf vehicle/equipment byte fix (0x1E4/0x216 = 0x63)

The country/language mappings are standard tables, not hardware-bench verified
on VWK501/VWK503.  The tests check byte effects and decoding.
"""
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "vwtool", os.path.join(ROOT, "tools", "vwcluster_tool.py"))
vw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vw)

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        print(f"PASS  {name}")
        passed += 1
    else:
        print(f"FAIL  {name}")
        failed += 1


def P(*parts):
    return os.path.join(ROOT, *parts)


def load(path):
    b = vw.load_dump(path)
    return b, vw.detect_family(b)


def raises(func, *args):
    try:
        func(*args)
        return False
    except Exception:
        return True


# --- MFA language decoding -------------------------------------------------
for name, path, expected in (
    ("test501", P("analysis", "test501.bin"), (1, "German")),
    ("test503_golf", P("analysis", "test503_golf.bin"), (2, "English")),
    ("stock Passat", P("analysis", "user_passat_b55_stock_3B0920826_B5V01.bin"), (2, "English")),
    ("test503_passat (no MFA)", P("analysis", "test503_passat.bin"), (0, "unknown")),
):
    b, fam = load(path)
    check(f"{name} MFA language decodes to {expected}",
          vw.decode_mfa_language(b, fam) == expected)

# --- soft-coding decoding --------------------------------------------------
for name, path, text, eq, country, service, speed in (
    ("test501", P("analysis", "test501.bin"), "21112", 21, 1, 1, 2),
    ("test503_golf", P("analysis", "test503_golf.bin"), "15230", 15, 2, 3, 0),
    ("test503_passat", P("analysis", "test503_passat.bin"), "05115", 5, 1, 1, 5),
    ("stock Passat", P("analysis", "user_passat_b55_stock_3B0920826_B5V01.bin"),
     "04125", 4, 1, 2, 5),
):
    b, fam = load(path)
    d = vw.decode_soft_coding(b, fam)
    check(f"{name} soft coding decodes to {text}",
          d["text"] == text and d["equipment"] == eq and d["country"] == country and
          d["service_interval"] == service and d["speed_pulses"] == speed and
          d["repeat_ok"])

# --- MFA language mods -----------------------------------------------------
b, fam = load(P("analysis", "test501.bin"))
vw.apply_one_mod(b, fam, "mfa_language=en")
check("test501 mfa_language=en writes 0x02 at 0x147", b[0x147] == 0x02)

b, fam = load(P("analysis", "test503_golf.bin"))
vw.apply_one_mod(b, fam, "mfa_language=de")
check("test503 mfa_language=de writes 0x01 at 0x189", b[0x189] == 0x01)

b, fam = load(P("analysis", "user_passat_b55_stock_3B0920826_B5V01.bin"))
vw.apply_one_mod(b, fam, "mfa_language=0x05")
check("stock mfa_language=0x05 writes raw 0x05", b[0x147] == 0x05)

b, fam = load(P("analysis", "test503_passat.bin"))
check("mfa_language is refused on a no-MFA display",
      raises(vw.apply_one_mod, b, fam, "mfa_language=en"))

b, fam = load(P("analysis", "test501.bin"))
check("an invalid mfa_language name is rejected",
      raises(vw.apply_one_mod, b, fam, "mfa_language=bogus"))

# --- country mods ----------------------------------------------------------
b, fam = load(P("analysis", "test501.bin"))
vw.apply_one_mod(b, fam, "country=usa")
check("test501 country=usa writes 0x02 and coding 21212",
      b[0x143] == 0x02 and vw.decode_soft_coding(b, fam)["text"] == "21212")

b, fam = load(P("analysis", "test503_golf.bin"))
vw.apply_one_mod(b, fam, "country=gb")
check("test503 country=gb writes 0x04 and coding 15430",
      b[0x185] == 0x04 and vw.decode_soft_coding(b, fam)["text"] == "15430")

b, fam = load(P("analysis", "user_passat_b55_stock_3B0920826_B5V01.bin"))
vw.apply_one_mod(b, fam, "country=saudi")
check("stock country=saudi writes 0x06 and coding 04625",
      b[0x143] == 0x06 and vw.decode_soft_coding(b, fam)["text"] == "04625")

b, fam = load(P("analysis", "test501.bin"))
vw.apply_one_mod(b, fam, "country=7")
check("country=7 selects Australia", vw.decode_soft_coding(b, fam)["country_name"] == "Australia")

b, fam = load(P("analysis", "test501.bin"))
check("country=10 is rejected (one decimal digit)",
      raises(vw.apply_one_mod, b, fam, "country=10"))

# --- vehicle type ----------------------------------------------------------
b, fam = load(P("analysis", "test501.bin"))
vw.apply_one_mod(b, fam, "vehicle_type=wagon")
check("test501 vehicle_type=wagon writes 0x42",
      b[0x1F7] == 0x42 and "wagon" in vw.decode_vehicle_type(b, fam)[1])

b, fam = load(P("analysis", "test503_golf.bin"))
vw.apply_one_mod(b, fam, "vehicle_type=passat")
check("test503 vehicle_type=passat writes 0x01", b[0x223] == 0x01)

b, fam = load(P("analysis", "user_passat_b55_stock_3B0920826_B5V01.bin"))
vw.apply_one_mod(b, fam, "vehicle_type=0x3C")
check("stock vehicle_type=0x3C writes raw 0x3C (pickup)",
      b[0x1F7] == 0x3C and "pickup" in vw.decode_vehicle_type(b, fam)[1])

b, fam = load(P("analysis", "test501.bin"))
check("an invalid vehicle type name is rejected",
      raises(vw.apply_one_mod, b, fam, "vehicle_type=bogus"))

# --- Passat cluster in Golf fit fix ---------------------------------------
b, fam = load(P("analysis", "user_passat_b55_stock_3B0920826_B5V01.bin"))
before = bytes(b)
vw.apply_one_mod(b, fam, "passat_cluster_in_golf")
check("VWK501 Passat cluster-in-Golf fix writes 0x63 at 0x1E4",
      b[0x1E4] == 0x63 and
      [i for i in range(len(b)) if b[i] != before[i]] == [0x1E4])

b, fam = load(P("analysis", "test503_passat.bin"))
before = bytes(b)
vw.apply_one_mod(b, fam, "passat_cluster_in_golf")
check("VWK503 Passat cluster-in-Golf fix writes 0x63 at 0x216",
      b[0x216] == 0x63 and
      [i for i in range(len(b)) if b[i] != before[i]] == [0x216])

b, fam = load(P("analysis", "test501.bin"))
before = bytes(b)
message = vw.apply_one_mod(b, fam, "passat_cluster_in_golf")
check("Golf cluster fit fix is idempotent",
      bytes(b) == before and "already 0x63" in message)

check("passat_cluster_in_golf is registered as a field-map action",
      vw.MODS["passat_cluster_in_golf"]["source"] == "map" and
      vw.MODS["passat_cluster_in_golf"]["arg"] == "none")

# --- MODS registration/source labels --------------------------------------
check("mfa_language is registered as standard",
      vw.MODS["mfa_language"]["source"] == "standard")
check("country is registered as standard",
      vw.MODS["country"]["source"] == "standard")
check("vehicle_type is registered as field map",
      vw.MODS["vehicle_type"]["source"] == "map")

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
