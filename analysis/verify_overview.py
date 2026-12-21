import contextlib
import glob
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import importlib.util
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


p501 = glob.glob(P("3b0920", "3B0920807A*.bin"))[0]
p503 = P("analysis", "test503_passat.bin")
p300 = glob.glob(P("1J0920", "1J0920826JX*.bin"))[0]

# --- formatting ------------------------------------------------------------
check("part number formatting", vw.format_part_number("3B0920807A") == "3B0 920 807 A")
check("VDO version formatting", vw.format_vdo_version("B5V06") == "VDO V06")
check("SKC formatting", vw.format_skc(280) == "0280")

# --- key slots -------------------------------------------------------------
b, fam = load(p501)
kd = vw.decode_key_data(b, fam)
check("VWK501 adapted key count", kd["adapted"] == 3)
check("VWK501 key 1 top half", kd["slots"][0]["top"] == bytes.fromhex("558f8fb5"))
check("VWK501 key 1 bottom half", kd["slots"][0]["bottom"] == bytes.fromhex("aa70704a"))
check("VWK501 key 1 combined slot",
      kd["slots"][0]["full"] == bytes.fromhex("558f8fb5aa70704a"))
check("VWK501 key banks are split into 4-byte halves",
      b[0x20:0x24] == kd["slots"][0]["top"] and
      b[0x40:0x44] == kd["slots"][0]["bottom"])
check("VWK501 unused key slots are erased",
      all(s["full"] == b"\xff" * 8 for s in kd["slots"][3:]))
ik = vw.decode_immo_key(b, fam)
check("VWK501 immobilizer key display value",
      ik["display"] == bytes.fromhex("28ca4e27a9b2d7"))
check("VWK501 immobilizer key raw value",
      ik["raw"] == bytes.fromhex("28ca4e27a9b2d7ff"))

b503, fam503 = load(p503)
kd503 = vw.decode_key_data(b503, fam503)
check("VWK503 adapted key count", kd503["adapted"] == 3)
check("VWK503 key 1 combined slot",
      kd503["slots"][0]["full"] == bytes.fromhex("3f70ec8dc08f1372"))

# --- service interval ------------------------------------------------------
s = vw.decode_service_interval(b, fam)
check("VWK501 days since last service", s["days_since"] == 132)
check("VWK501 km since last service", s["km_since"] == 11600)
check("VWK501 service interval days", s["interval_days"] == 730)
check("VWK501 service km minimum", s["min_km"] == 15000)
check("VWK501 service km maximum", s["max_km"] == 50000)
check("VWK501 service code", s["code"] == 4)
check("VWK501 service record is 18 bytes at 0x15E",
      len(s["raw"]) == 18 and s["offset"] == 0x15E)

s503 = vw.decode_service_interval(b503, fam503)
check("VWK503 days since last service", s503["days_since"] == 85)
check("VWK503 service interval days", s503["interval_days"] == 365)
check("VWK503 service km minimum", s503["min_km"] == 15000)
check("VWK503 service km maximum", s503["max_km"] == 15000)
check("VWK503 service record offset", s503["offset"] == 0x1A0)

sb, sf = load(P("analysis", "test503_golf.bin"))
s503g = vw.decode_service_interval(sb, sf)
check("VWK503 unset service record decodes to zero",
      s503g["days_since"] == 0 and s503g["max_km"] == 0)

# --- dump identity ---------------------------------------------------------
info = vw.decode_dump_info(b, fam)
check("VWK501 dump identity", info["summary"] == "VW Passat / VWK501LL / VDO V06")
check("VWK501 dump ROM ID", info["rom_id"] == "88A6")
info503 = vw.decode_dump_info(b503, fam503)
check("VWK503 dump identity", info503["summary"] == "VW Passat / VWK503LL / VDO V03")

# --- gauge scales ----------------------------------------------------------
sc = vw.decode_scaling(b, fam)
check("VWK501 speed scale mapping", sc["speed_scale"] == 260)
check("VWK501 tach scale mapping", sc["tach_scale"] == 5500)
b300, fam300 = load(p300)
sc300 = vw.decode_scaling(b300, fam300)
check("speed scale rounds the last point to the nearest 10",
      sc300["speed_scale"] == 290 and sc300["tach_scale"] == 7500)

modified = bytearray(b)
modified[0x22E:0x230] = (4800).to_bytes(2, "little")
modified[0x246:0x248] = (7000).to_bytes(2, "little")
scm = vw.decode_scaling(bytes(modified), fam)
check("scales follow the last speed/RPM calibration points",
      scm["speed_scale"] == 300 and scm["tach_scale"] == 7000)

check("exposed speed-scale choices match the dump corpus",
      vw.SPEED_SCALE_OPTIONS == (220, 260, 280, 290))
check("exposed tach-scale choices match the dump corpus",
      vw.TACH_SCALE_OPTIONS == (5500, 7000, 7500))

speed_ok = True
for target in vw.SPEED_SCALE_OPTIONS:
    scaled = bytearray(b)
    vw.set_speed_scale(scaled, fam, target)
    got = vw.decode_scaling(scaled, fam)
    if got["speed_scale"] != target or got["speed_steps"] != sc["speed_steps"]:
        speed_ok = False
check("every speed-scale choice rescales the axis and keeps stepper geometry",
      speed_ok)

tach_ok = True
for target in vw.TACH_SCALE_OPTIONS:
    scaled = bytearray(b)
    vw.set_tach_scale(scaled, fam, target)
    got = vw.decode_scaling(scaled, fam)
    if got["tach_scale"] != target or got["rpm_steps"] != sc["rpm_steps"]:
        tach_ok = False
check("every tach-scale choice rescales the axis and keeps stepper geometry",
      tach_ok)

# --- complete overview -----------------------------------------------------
ov = vw.build_overview(b, fam, p501)
dump = dict(ov["dump"])
service = dict(ov["service"])
common = dict(ov["common"])
immobilizer = dict(ov["immobilizer"])
scaling = dict(ov["scaling"])
check("overview dump identity", dump["Dump info"] == "VW Passat / VWK501LL / VDO V06")
check("overview part number", common["Part number"] == "3B0 920 807 A")
check("overview odometer", common["Odometer"] == "113,562 km")
check("overview immobilizer key", immobilizer["Key"] == "28 CA 4E 27 A9 B2 D7")
check("overview key 1 data",
      ov["key_data"]["top"][0] == "55 8F 8F B5" and
      ov["key_data"]["bottom"][0] == "AA 70 70 4A")
check("overview service values",
      service["Days since last service"] == "132" and
      service["Mileage since last service"] == "11,600 km" and
      service["Service interval in days"] == "730" and
      service["Service interval km (min)"] == "15,000" and
      service["Service interval km (max)"] == "50,000")
check("overview derived scales",
      scaling["Speed scale (map-derived)"] == "260 km/h" and
      scaling["Tach scale (map-derived)"] == "5500 rpm")

ovtext = vw.overview_text(ov)
sections = ("[Dump info]", "[Common]", "[Immobilizer]", "[Key data]",
            "[Coding / MFD]", "[Service interval]", "[Scaling & calibration]",
            "[Warning sounds]", "[Fuel gauge]", "[Coolant gauge]",
            "[Modification flags]", "[Display & lighting]", "[Feature flags]",
            "[Patch block]")
check("overview text includes source, family and every card section",
      p501 in ovtext and "Family: VWK501" in ovtext and
      all(section in ovtext for section in sections))
check("overview text includes all key slots and patch details",
      all(f"Key {i}:" in ovtext for i in range(1, 9)) and
      "Adapted keys:" in ovtext and "Patch status:" in ovtext and
      "ROM ID:" in ovtext and ovtext.endswith("\n"))

# --- identify text ---------------------------------------------------------
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    vw.print_identify(p501)
out = buf.getvalue()
check("identify text has dump identity",
      "Dump info: VW Passat / VWK501LL / VDO V06" in out)
check("identify text has key values",
      "Key data:" in out and "key 1: 55 8F 8F B5 AA 70 70 4A" in out)
check("identify text has service data",
      "Service interval:" in out and
      "service interval in km min/max: 15000 / 50000" in out)
check("identify text has derived scales",
      "Scaling / calibration:" in out and
      "speed scale (map-derived): 260 km/h" in out and
      "tach scale (map-derived): 5500 rpm" in out)

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
