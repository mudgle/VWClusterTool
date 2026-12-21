import glob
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


p501 = glob.glob(P("3b0920", "3B0920807A*.bin"))[0]
p503 = glob.glob(P("3b0920", "3B0920849B*346498*.bin"))[0]
b501, f501 = load(p501)
b503, f503 = load(p503)

svc = vw.decode_service_interval(b503, f503)
check("VWK503 service days since", svc["days_since"] == 41)
check("VWK503 service distance since", svc["km_since"] == 1800)
check("VWK503 service interval days", svc["interval_days"] == 730)
check("VWK503 service minimum", svc["min_km"] == 15000)
check("VWK503 service maximum", svc["max_km"] == 35000)
check("VWK503 service warning threshold", svc["threshold_km"] == 3000)
check("VWK503 service secondary threshold", svc["secondary_threshold_km"] == 2000)
check("VWK503 service reset flag", svc["reset_flag"] == 0xFF)
check("VWK503 service field +0x0C", svc["code"] == 4)

sc = vw.decode_scaling(b503, f503)
check("VWK503 speed scale", sc["speed_scale"] == 260)
check("VWK503 tach scale", sc["tach_scale"] == 5500)

snd = vw.decode_warning_sounds(b503, f503)
check("warning sound bytes",
      (snd["beep_hz"], snd["gong_hz"], snd["beep_volume"], snd["gong_volume"])
      == (64, 12, 255, 128))
check("warning sound flags",
      snd["speed_warning"] and not snd["forgotten_light_warning"])

fuel = vw.decode_fuel_gauge(b503, f503)
check("fuel shift", fuel["shift_raw"] == 128 and fuel["shift_liters"] == 0.0)
check("fuel refuel warning", fuel["refuel_warning_liters"] == 7.75)
check("fuel curve volumes",
      fuel["volumes"][0] == 0.125 and fuel["volumes"][7] == 60.0 and
      fuel["volumes"][4] == 43.5)
check("fuel curve positions",
      fuel["positions"][0] == 51 and fuel["positions"][7] == 1510)

cool = vw.decode_coolant_gauge(b503, f503)
check("coolant thresholds",
      cool["first_warning"] == 119 and cool["second_warning"] == 124)
check("coolant curve temperatures",
      cool["temperatures"][0] == 30.0 and cool["temperatures"][5] == 130.0)
check("coolant curve positions",
      cool["positions"][0] == 48 and cool["positions"][5] == 1460)

mf = vw.decode_mod_flags(b503, f503)
check("modification flags decode",
      (mf["glow_plug"]["on"], mf["auto_gear"]["on"], mf["navi_can"]["on"],
       mf["outside_temp_can"]["on"], mf["speed_warning"]["on"],
       mf["forgotten_light_warning"]["on"], mf["speed_signal_can"]["on"],
       mf["brake_pedal_display"]["on"], mf["door_status_can"]["on"])
      == (True, False, True, True, True, False, True, False, True))

ov = vw.build_overview(b503, f503, p503)
check("overview has warning, fuel and coolant sections",
      "Beep frequency (0..255)" in dict(ov["warning_sounds"]) and
      "Parallel shift raw" in dict(ov["fuel"]) and
      "First warning" in dict(ov["coolant"]))
check("overview modification section",
      dict(ov["mod_flags"])["Door status via CAN"] == "on")
check("overview service warning threshold",
      dict(ov["service"])["Service warning threshold"] == "3,000 km")


def roundtrip(original, fam):
    b = bytearray(original)
    svc = vw.decode_service_interval(b, fam)
    snd = vw.decode_warning_sounds(b, fam)
    fuel = vw.decode_fuel_gauge(b, fam)
    cool = vw.decode_coolant_gauge(b, fam)
    speed = vw.decode_speed_curve(b, fam)
    rpm = vw.decode_rpm_curve(b, fam)
    flags = vw.decode_mod_flags(b, fam)
    keys = vw.decode_key_data(b, fam)
    key = vw.decode_immo_key(b, fam)
    soft = vw.decode_soft_coding(b, fam)
    v1, v2 = vw.vins(b, fam)
    panel, _ = vw.decode_panel(b, fam)
    vw.set_odometer(b, fam, vw.odometer_km(b, fam)[0])
    vw.set_vin1(b, fam, v1)
    vw.set_vin2(b, fam, v2)
    vw.set_skc(b, fam, vw.skc_copies(b, fam)[0])
    vw.set_immo_id(b, fam, vw.immo_ids(b, fam)[0])
    vw.set_immo_key(b, fam, key["display"].hex())
    vw.set_keycount(b, fam, keys["adapted"])
    vw.set_part_number(b, fam, panel)
    vw.set_soft_coding(b, fam, soft["text"])
    vw.set_service_interval(
        b, fam, interval_days=svc["interval_days"], min_km=svc["min_km"],
        max_km=svc["max_km"], threshold_km=svc["threshold_km"],
        days_since=svc["days_since"], km_since=svc["km_since"])
    vw.set_warning_sounds(b, fam, snd["beep_hz"], snd["gong_hz"],
                          snd["beep_volume"], snd["gong_volume"])
    vw.set_fuel_settings(b, fam, shift_raw=fuel["shift_raw"],
                         refuel_liters=fuel["refuel_warning_liters"])
    vw.set_fuel_curve(b, fam, fuel["volumes"], fuel["positions"])
    vw.set_coolant_thresholds(b, fam, first_warning=cool["first_warning"],
                              second_warning=cool["second_warning"])
    vw.set_coolant_curve(b, fam, cool["temperatures"], cool["positions"])
    vw.set_speed_curve(b, fam, speed["kmh"], speed["steps"])
    vw.set_rpm_curve(b, fam, rpm["rpm"], rpm["steps"])
    for name in vw.BIT_FLAG_NAMES:
        vw.set_mod_flag(b, fam, name, flags[name]["on"])
    vw.set_door_status_can(b, fam, flags["door_status_can"]["on"])
    return bytes(b) == bytes(original)


check("VWK501 all setters round-trip without changing bytes", roundtrip(b501, f501))
check("VWK503 all setters round-trip without changing bytes", roundtrip(b503, f503))

# Focused mutation checks.
b = bytearray(b501)
vw.set_odometer(b, f501, 100000)
check("odometer setter", vw.odometer_km(b, f501)[0] == 100000)
try:
    vw.set_odometer(b, f501, 100001)
    odd_rejected = False
except ValueError:
    odd_rejected = True
check("odometer rejects odd values", odd_rejected)

b = bytearray(b501)
vw.set_service_interval(b, f501, interval_days=365, min_km=15000,
                        max_km=15000, threshold_km=1500)
s2 = vw.decode_service_interval(b, f501)
check("service interval setter",
      s2["interval_days"] == 365 and s2["min_km"] == 15000 and
      s2["max_km"] == 15000 and s2["threshold_km"] == 1500 and
      s2["secondary_threshold_km"] == 1000)

b = bytearray(b501)
vw.set_service_interval(b, f501, interval_days=730, min_km=15000,
                        max_km=50000, threshold_km=3000, days_since=500,
                        km_since=12000)
vw.service_reset(b, f501)
s3 = vw.decode_service_interval(b, f501)
check("service reset clears counters and sets flag",
      s3["days_since"] == 0 and s3["km_since"] == 0 and s3["reset_flag"] == 0xFF and
      s3["interval_days"] == 730 and s3["max_km"] == 50000)

b = bytearray(b501)
vw.set_soft_coding(b, f501, "05115")
check("soft coding setter", vw.decode_soft_coding(b, f501)["text"] == "05115")

b = bytearray(b501)
old_high = b[vw.LAYOUTS[f501]["fields"]["keycount"][0]] & 0xF0
vw.set_keycount(b, f501, 5)
check("key-count setter preserves high nibble",
      (b[vw.LAYOUTS[f501]["fields"]["keycount"][0]] & 0xF0) == old_high and
      (b[vw.LAYOUTS[f501]["fields"]["keycount"][0]] & 0x0F) == 5)
try:
    vw.set_fuel_settings(b, f501, refuel_liters=30.0)
    bad_fuel = False
except ValueError:
    bad_fuel = True
check("fuel setter rejects out-of-range refuel warning", bad_fuel)

print()
print(f"RESULT pass={passed} fail={failed}")
raise SystemExit(1 if failed else 0)
