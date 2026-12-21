# Demonstration samples

These files were generated from the supplied dumps with `tools/vwcluster_tool.py`. The original dumps are
untouched. Each sample is a standard 2048-byte VDO VWK501/VWK503 EEPROM image.

| File | Source | Change | Notes |
|---|---|---|---|
| `1J0920846C_VWK501_immo_msg_off.bin` | `analysis/test501.bin` (VWK501, 1J0920846C VDO V08) | `immo_msg_off` | Only the FIS message/beep flag changes. LED is not affected. |
| `1J0920927A_VWK503_immo_msg_off.bin` | `analysis/test503_golf.bin` (VWK503, 1J0920927A VDO V03) | `immo_msg_off` | VWK503 equivalent (0x0C8-0x0CD). |
| `1J0920927A_from_1J0920846C_immo_clone.bin` | donor VWK501 test501 → target VWK503 test503_golf | `clone --immo-only` | Target gets the VWK501 donor's key IDs, immo key, key count, immo status, immo ID, SKC, VIN1 and VIN2. The donor's matching key/pill is still required. Odometer and radio cluster ID remain the target's. |
| `1J0920927A_VWK503_display_demo.bin` | `analysis/test503_golf.bin` | dash illumination all (`0x21F: 0x70→0x7F`), clock/scales/needles 50%, current mileage top (`0x21B` bit 0x40), MFA brightness +50% | Demonstrates the verified display/lighting configuration mods. |
| `1J0920846C_VWK501_display_language_demo.bin` | `analysis/test501.bin` (VWK501, 1J0920846C VDO V08, full-FIS) | `mfa_language=en`, `country=usa`, `vehicle_type=wagon`, `welcome=on` | Demonstrates the standard-VW MFA language/country and community-map vehicle-type mods: English MFA, miles/°F/12 h/US mpg, wagon car image, welcome enabled. The car image is full-FIS only. Not bench-verified. |
| `1J0920927A_VWK503_needle_sweep_00AE.bin` | `analysis/test503_golf.bin` (VWK503, 1J0920927A VDO V03, Midline half-FIS) | `needle_sweep` | Replaces the factory patch with the 452-byte Graeme/Bodie 00AE needle-sweep block at `0x4F6`–`0x6B9`. Requires VWK503MH/ROM ID 00AE. |
| `3B0920849C_VWK503_needle_sweep_00AE_welcome.bin` | `3b0920/3B0920849C...bin` (VWK503, 3B0920849C VDO V04, Highline full-FIS) | `needle_sweep` + `welcome=on` | Same needle-sweep patch plus welcome enabled (`0x44F` `0x02→0x6B`) to show the welcome-during-sweep behavior. |
| `1J0920927A_VWK503_full_sweep_00AE.bin` | `analysis/test503_golf.bin` (VWK503, 1J0920927A VDO V03, Midline half-FIS) | `full_sweep` | Replaces the factory patch with the 380-byte hayperek Led FullSweep block at `0x4F6`–`0x671` (5 ROM patches). Requires VWK503MH/ROM ID 00AE; LGPL v3, credit hayperek/Bodie. |
| `3B0920849C_VWK503_full_sweep_00AE.bin` | `3b0920/3B0920849C...bin` (VWK503, 3B0920849C VDO V04, Highline full-FIS) | `full_sweep` | Highline version of the same hayperek full-sweep patch. |
| `1J0920826AX_VWK501_full_sweep_10A4.bin` | `1J0920/1J0920826AX...bin` (VWK501, SW 01.10, Midline half-FIS) | `full_sweep_501` | Replaces the factory patch with the 386-byte hayperek VW501MH full-sweep block for ROM ID 10A4 at `0x4F4`–`0x675` (5 records). LGPL v3, credit hayperek/Bodie. |
| `3B0920827A_VWK501_full_sweep_92A3.bin` | `3b0920/3B0920827A...bin` (VWK501, SW 00.92, Midline half-FIS) | `full_sweep_501` | Replaces the factory patch with the 386-byte hayperek VW501MH full-sweep block for ROM ID 92A3 at `0x4F4`–`0x675` (5 records). |

Validation:

```text
python tools/vwcluster_tool.py identify samples/<file>.bin
```

The message-off files still have the cluster's original key data and adaptation state. If the target car's key
does not match that data, the LED will continue to flash. The clone sample is a data-consistency demonstration;
the matching transponder key (or an immobilizer pill from the donor cluster) must go with it.

The VWK501 display-language demo shows the MFA-language/country/vehicle-type changes. The country and vehicle-type
fields can also affect other coded functions (units, warnings, K-value family, lamp failure), and the
language/country tables are not bench-verified on VWK501/VWK503; it is a data demonstration, not a car-ready
calibration.

The two needle-sweep samples overwrite the factory patch by design. Keep the original dump. The sweep only
activates after one RPZD/sleep cycle (about 30 s after key-off), and the car-level behavior is the patch author's
claim; it has not been bench-tested here. The needle sweep is a gauge-needle function, not the immobilizer LED.

The two full-sweep samples overwrite the factory patch with the hayperek Led FullSweep block and likewise require
VWK503MH/ROM ID 00AE. The hayperek page does not state the RPZD timing; the H1 always-install bit is clear. The
hayperek patch is LGPL v3; credit hayperek and Bodie. Keep the original dump.

The two VW501MH full-sweep samples use the Hayperek `92A3` and `10A4` variants and require the matching ROM ID. The
`00A4` variant (SW 01.00) is supported by the tool but no matching base dump is in the collection. These patches use
five ROM-patch records with a `0x7F` trailer (a superset mask; DDE ships the same pattern). The blocks are LGPL v3;
credit hayperek and Bodie. A Golf4.de user reports the VW501MH LED sweep stops the middle warning lamps above the
small MFA from lighting at ignition-on; verify before use — this is a safety-relevant side effect, not an
immobilizer-LED-off feature. Keep the original dump.
