#!/usr/bin/env python3
"""Dark-themed interactive front-end for the VW MK4 / Passat B5 VDO cluster tool.

The GUI builds the operation arguments and captures the tool output.  It never
edits an input dump in place.
"""
import io
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import vwcluster_tool as engine

# Optional editor-only variant: keep all Apply widgets alive (they share state
# with the Editor cards) but do not expose the separate Apply mods tab.
EDITOR_ONLY = False


# --- Palette -----------------------------------------------------------------
BG = "#0a0a0b"
PANEL = "#141416"
PANEL2 = "#1e1e22"
ENTRY = "#0f0f11"
BUTTON = "#232327"
BUTTON_HOVER = "#303036"
ACCENT = "#4cc9f0"
ACCENT_DARK = "#143b48"
ACCENT_HOVER = "#1d586c"
FG = "#e8e8ea"
DIM = "#9aa0a6"
BORDER = "#2c2c32"
ERROR = "#ff6b6b"
WARN = "#f0b86e"
OK = "#7ee787"
OUT_BG = "#050506"


DUMP_TYPES = [("Cluster dumps", "*.bin"), ("All files", "*.*")]
PATCH_TYPES = [("Patch files", "*.hex *.txt"), ("All files", "*.*")]
ROM_TYPES = [("ROM images", "*.bin *.rom"), ("All files", "*.*")]
OUT_TYPES = [("BIN files", "*.bin"), ("All files", "*.*")]

MOD_PALETTE = [
    ("Actions", ["immo_msg_off", "service_reset", "passat_cluster_in_golf",
                 "new_mode"]),
    ("Sweep patches", ["__SWEEPS__"]),
    ("Feature switches", [
        "welcome", "dte", "avg_fuel", "g266", "multiwheel", "rear_door",
        "cruise", "blackice", "gong_manner", "current_mileage", "seat_belt",
        "speed_warning", "forgotten_light_warning", "glow_plug",
        "auto_gear", "navi_can", "outside_temp_can", "speed_signal_can",
        "brake_pedal_display", "door_status_can",
    ]),
    ("Coding and lighting", [
        "display_type", "clock", "can_source", "mfa_language", "country",
        "vehicle_type", "outside_temp", "brightness_clock",
        "brightness_scales", "brightness_needles", "dash_illum",
        "mfa_brightness",
    ]),
    ("Service and gauges", [
        "service_interval", "warning_sounds", "fuel_shift", "refuel_warning",
        "coolant_warn1", "coolant_warn2",
    ]),
]

MOD_BUTTON_LABELS = {
    "immo_msg_off": "Immo message OFF",
    "service_reset": "Service reset",
    "passat_cluster_in_golf": "Passat cluster in Golf",
    "new_mode": "Set New mode (status 4)",
    "needle_sweep": "Needle sweep",
    "led_sweep": "LED sweep",
    "full_sweep": "LED FullSweep",
    "full_sweep_501": "VW501 FullSweep (legacy)",
    "welcome": "Welcome message",
    "dte": "Distance to empty",
    "avg_fuel": "Average fuel 15.5",
    "g266": "Oil sensor G266",
    "multiwheel": "Multi-wheel CAN",
    "rear_door": "Rear-door warning",
    "cruise": "Cruise lamp mode",
    "blackice": "Black-ice byte",
    "gong_manner": "Gong manner",
    "current_mileage": "Current mileage",
    "seat_belt": "Seat-belt style",
    "speed_warning": "120 km/h warning",
    "forgotten_light_warning": "Forgotten-light buzzer",
    "glow_plug": "Glow-plug light",
    "auto_gear": "Auto gear in MFA",
    "navi_can": "Navigation via CAN",
    "outside_temp_can": "Outside temp via CAN",
    "speed_signal_can": "Wheel-speed signal",
    "brake_pedal_display": "Brake pedal in FIS",
    "door_status_can": "Door status via CAN",
    "display_type": "Display type",
    "clock": "Clock enable",
    "can_source": "CAN source",
    "mfa_language": "MFA language",
    "country": "Country coding",
    "vehicle_type": "Vehicle type",
    "outside_temp": "Outside-temp byte",
    "brightness_clock": "Clock brightness",
    "brightness_scales": "Gauge brightness",
    "brightness_needles": "Needle brightness",
    "dash_illum": "Dash illumination",
    "mfa_brightness": "MFA brightness",
    "service_interval": "Service interval",
    "warning_sounds": "Warning sounds",
    "fuel_shift": "Fuel curve shift",
    "refuel_warning": "Refuel warning",
    "coolant_warn1": "Coolant 1st warning",
    "coolant_warn2": "Coolant 2nd warning",
}

MOD_DEFAULTS = {
    "welcome": "on", "dte": "on", "avg_fuel": "off", "g266": "on",
    "multiwheel": "on", "rear_door": "on", "cruise": "on",
    "blackice": "off", "gong_manner": "on", "current_mileage": "on",
    "seat_belt": "us", "speed_warning": "on",
    "forgotten_light_warning": "off", "glow_plug": "on",
    "auto_gear": "off", "navi_can": "on", "outside_temp_can": "on",
    "speed_signal_can": "on", "brake_pedal_display": "on",
    "door_status_can": "on", "display_type": "full", "clock": "on",
    "can_source": "0x80", "mfa_language": "2", "country": "1",
    "vehicle_type": "0x01", "outside_temp": "0x08",
    "brightness_clock": "5", "brightness_scales": "5",
    "brightness_needles": "5", "dash_illum": "7", "mfa_brightness": "5",
    "service_interval": "730:15000:50000:3000",
    "warning_sounds": "64:12:255:128", "fuel_shift": "128",
    "refuel_warning": "7.75", "coolant_warn1": "119",
    "coolant_warn2": "124",
}

ON_OFF_MODS = {
    "welcome", "dte", "avg_fuel", "g266", "multiwheel", "rear_door",
    "cruise", "blackice", "gong_manner", "current_mileage",
    "speed_warning", "forgotten_light_warning", "glow_plug",
    "auto_gear", "navi_can", "outside_temp_can", "speed_signal_can",
    "brake_pedal_display", "door_status_can",
}

ON_OFF_OPTIONS = [("On", "on"), ("Off", "off")]
BRIGHTNESS_OPTIONS = [("Auto", "auto")] + [
    (f"{100 - i * 10}%", str(i)) for i in range(10)
]

MOD_CHOICES = {
    "can_source": [
        ("Normal: speed and coolant via hardware (0x80)", "0x80"),
        ("Speed via CAN, coolant via hardware (0x81)", "0x81"),
        ("Coolant temperature via CAN, speed via hardware (0x82)", "0x82"),
        ("Speed and coolant temperature via CAN (0x83, inferred)", "0x83"),
    ],
    "display_type": [
        ("No board computer / no MFA", "none"),
        ("Board computer with clock", "clock"),
        ("Half-FIS", "half"),
        ("Full-FIS", "full"),
    ],
    "mfa_language": [
        ("Unknown / disabled (0)", "0"),
        ("German (1)", "1"),
        ("English (2)", "2"),
        ("French (3)", "3"),
        ("Italian (4)", "4"),
        ("Spanish (5)", "5"),
        ("Portuguese (6)", "6"),
        ("No text (7)", "7"),
        ("Czech (8)", "8"),
    ],
    "country": [
        ("Unknown (0)", "0"),
        ("ECE (1)", "1"),
        ("USA (2)", "2"),
        ("Canada (3)", "3"),
        ("Great Britain (4)", "4"),
        ("Japan (5)", "5"),
        ("Saudi Arabia (6)", "6"),
        ("Australia (7)", "7"),
    ],
    "vehicle_type": [
        ("VW Golf 4 / Bora (0x00)", "0x00"),
        ("VW Passat (0x01)", "0x01"),
        ("VW Passat W8 (0x0A)", "0x0A"),
        ("SEAT Alhambra (0x07)", "0x07"),
        ("VW Sharan alternate (0x29)", "0x29"),
        ("VW Transporter / T4 (0x06)", "0x06"),
        ("SEAT Leon (0x24)", "0x24"),
        ("Skoda Octavia (0x35)", "0x35"),
        ("Skoda Superb (0x3B)", "0x3B"),
        ("VW Wagon / Variant (0x42)", "0x42"),
        ("VW Pickup (0x3C)", "0x3C"),
        ("Ford Galaxy (0x48)", "0x48"),
    ],
    "outside_temp": [
        ("Value 0x01", "0x01"),
        ("Value 0x08", "0x08"),
    ],
    "seat_belt": [
        ("Basic (no intelligent warning)", "basic"),
        ("US style", "us"),
        ("Euro-NCAP", "euro"),
    ],
    "clock": ON_OFF_OPTIONS,
    "brightness_clock": BRIGHTNESS_OPTIONS,
    "brightness_scales": BRIGHTNESS_OPTIONS,
    "brightness_needles": BRIGHTNESS_OPTIONS,
    "dash_illum": [
        ("Disabled (0)", "0"),
        ("Displays (1)", "1"),
        ("Gauges (2)", "2"),
        ("Displays + gauges (3)", "3"),
        ("Needles (4)", "4"),
        ("Displays + needles (5)", "5"),
        ("Needles + gauges (6)", "6"),
        ("All (7)", "7"),
    ],
    "mfa_brightness": [
        ("No change (0)", "0"),
        ("10% increase (1)", "1"),
        ("20% increase (2)", "2"),
        ("30% increase (3)", "3"),
        ("40% increase (4)", "4"),
        ("50% increase (5)", "5"),
        ("60% increase (6)", "6"),
        ("70% increase (7)", "7"),
        ("80% increase (8)", "8"),
        ("90% increase (9)", "9"),
        ("100% increase (10)", "10"),
    ],
}

MOD_SPINS = {
    "fuel_shift": {"from_": 0, "to": 255, "increment": 1},
    "refuel_warning": {"from_": 0, "to": 29.875, "increment": 0.125},
    "coolant_warn1": {"from_": 6, "to": 254, "increment": 1},
    "coolant_warn2": {"from_": 0, "to": 255, "increment": 1},
}

MOD_MULTI = {
    "service_interval": [
        {"label": "Interval days", "kind": "spin", "from_": 0, "to": 65535, "increment": 1},
        {"label": "Minimum km", "kind": "spin", "from_": 0, "to": 255000, "increment": 1000},
        {"label": "Maximum km", "kind": "spin", "from_": 0, "to": 255000, "increment": 1000},
        {"label": "Warning threshold km", "kind": "spin", "from_": 0, "to": 25500, "increment": 100},
    ],
    "warning_sounds": [
        {"label": "Beep frequency", "kind": "spin", "from_": 0, "to": 255, "increment": 1},
        {"label": "Chime frequency", "kind": "spin", "from_": 0, "to": 255, "increment": 1},
        {"label": "Beep volume", "kind": "spin", "from_": 0, "to": 255, "increment": 1},
        {"label": "Chime volume", "kind": "spin", "from_": 0, "to": 255, "increment": 1},
    ],
}

MOD_NOTES = {
    "can_source": (
        "The 0x65 byte is a two-bit selector, not two separate inputs: bit 0 = speed via CAN, "
        "bit 1 = coolant temperature via CAN. Choose 0x83 to enable both at once. "
        "Speed via CAN may disable cruise control."
    ),
}

# Candidate values used to probe whether a palette action can change a dump.
# Choice mods use all of their dropdown values (mfa_brightness omits the
# no-op value 0); on/off mods use both states; numeric/composite mods need a
# couple of valid witnesses because the current value may already be one of
# them.
MOD_TEST_VALUES = {
    "service_interval": ["365:15000:15000:3000", "730:30000:50000:3000"],
    "warning_sounds": ["64:12:255:128", "100:50:200:100"],
    "fuel_shift": ["0", "255"],
    "refuel_warning": ["0", "29.875"],
    "coolant_warn1": ["6", "254"],
    "coolant_warn2": ["0", "255"],
}

MOD_ACTION_NAMES = {"immo_msg_off", "service_reset", "new_mode"}


class UserError(Exception):
    pass


class HexWindow(tk.Toplevel):
    """Read-only hex and ASCII view of the selected dump."""

    def __init__(self, parent, path, data):
        super().__init__(parent)
        self.path = path
        self.data = data
        self.title(f"Hex view - {os.path.basename(path)}")
        self.geometry("1020x780")
        self.minsize(760, 520)
        self.configure(bg=BG)
        try:
            self.transient(parent)
        except tk.TclError:
            pass
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        top = ttk.Frame(self, padding=(12, 10))
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        ttk.Label(top, text=f"{os.path.basename(path)}  -  {len(data)} bytes",
                  style="Field.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(top, text="Copy", command=self._copy,
                   style="Small.TButton").grid(row=0, column=1, padx=(8, 0))
        ttk.Button(top, text="Save", command=self._save,
                   style="Small.TButton").grid(row=0, column=2, padx=(6, 0))
        ttk.Label(self, text="Offset   00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F   ASCII",
                  style="Hint.TLabel").grid(row=1, column=0, sticky="w",
                                           padx=12, pady=(0, 4))

        box = ttk.Frame(self, padding=(12, 0, 12, 8))
        box.grid(row=2, column=0, sticky="nsew")
        box.grid_columnconfigure(0, weight=1)
        box.grid_rowconfigure(0, weight=1)
        self.text = tk.Text(box, wrap="none", state="disabled", bg=OUT_BG,
                            fg=FG, insertbackground=FG, relief="flat",
                            borderwidth=0, highlightthickness=0,
                            padx=10, pady=8, font=("Consolas", 10))
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(box, orient="vertical",
                               command=self.text.yview,
                               style="Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.text.configure(yscrollcommand=scroll.set)
        self.text.tag_configure("addr", foreground=ACCENT)
        self.text.tag_configure("hex", foreground=FG)
        self.text.tag_configure("ascii", foreground=DIM)
        self.text.configure(state="normal")
        for off in range(0, len(data), 16):
            chunk = data[off:off + 16]
            hexpart = " ".join(f"{x:02X}" for x in chunk)
            ascii_part = "".join(chr(x) if 32 <= x < 127 else "."
                                 for x in chunk)
            self.text.insert("end", f"{off:04X}   ", "addr")
            self.text.insert("end", f"{hexpart:<47}   ", "hex")
            self.text.insert("end", ascii_part + "\n", "ascii")
        self.text.configure(state="disabled")

        self.status = tk.Label(self, text="", bg=BG, fg=DIM, anchor="w",
                               font=("Segoe UI", 9))
        self.status.grid(row=3, column=0, sticky="w", padx=12, pady=(0, 8))

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.text.get("1.0", "end-1c"))
        self.status.configure(text="Hex view copied to clipboard.", fg=OK)

    def _save(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="Save hex view", defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.text.get("1.0", "end-1c"))
            self.status.configure(text=f"Saved: {path}", fg=OK)
        except OSError as exc:
            self.status.configure(text=f"ERROR: {exc}", fg=ERROR)


class PreviewWindow(tk.Toplevel):
    """Dark read-only window for the byte-by-byte apply preview."""

    def __init__(self, parent, title, text, conflicts=0, warnings=0):
        super().__init__(parent)
        self.title(title)
        self.geometry("940x680")
        self.minsize(720, 480)
        self.configure(bg=BG)
        try:
            self.transient(parent)
        except tk.TclError:
            pass
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        top = ttk.Frame(self, padding=(12, 10, 12, 4))
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        ttk.Label(top, text="CHANGE PREVIEW", style="Section.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Button(top, text="Copy", command=self._copy,
                   style="Small.TButton").grid(row=0, column=1, padx=(8, 0))
        ttk.Button(top, text="Close", command=self.destroy,
                   style="Small.TButton").grid(row=0, column=2, padx=(6, 0))
        summary = f"Preview only - no file written. Conflicts: {conflicts}."
        if warnings:
            summary += f" Warnings: {warnings}."
        self.summary = tk.Label(
            self, text=summary, bg=BG,
            fg=WARN if conflicts or warnings else OK, anchor="w",
            font=("Segoe UI", 9))
        self.summary.grid(row=1, column=0, sticky="w", padx=12, pady=(0, 6))
        box = ttk.Frame(self, padding=(12, 0, 12, 8))
        box.grid(row=2, column=0, sticky="nsew")
        box.grid_columnconfigure(0, weight=1)
        box.grid_rowconfigure(0, weight=1)
        self.text = tk.Text(box, wrap="word", state="disabled", bg=OUT_BG,
                            fg=FG, insertbackground=FG, relief="flat",
                            borderwidth=0, highlightthickness=0,
                            padx=10, pady=8, font=("Consolas", 10))
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(box, orient="vertical",
                               command=self.text.yview,
                               style="Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.text.configure(yscrollcommand=scroll.set)
        self.text.tag_configure("head", foreground=ACCENT)
        self.text.tag_configure("conflict", foreground=WARN)
        self.text.tag_configure("error", foreground=ERROR)
        self.text.configure(state="normal")
        self.text.insert("end", text)
        self.text.configure(state="disabled")
        self.status = tk.Label(self, text="", bg=BG, fg=OK, anchor="w",
                               font=("Segoe UI", 9))
        self.status.grid(row=3, column=0, sticky="w", padx=12, pady=(0, 8))

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.text.get("1.0", "end-1c"))
        self.status.configure(text="Preview copied to clipboard.", fg=OK)


class CustomModDialog(tk.Toplevel):
    """Dark single-mod text prompt for manually added mod strings."""

    def __init__(self, parent, title="Add custom mod", default=""):
        super().__init__(parent)
        self.title(title)
        self.geometry("620x240")
        self.minsize(520, 210)
        self.configure(bg=BG)
        try:
            self.transient(parent)
        except tk.TclError:
            pass
        self.result = None
        self.grid_columnconfigure(0, weight=1)
        body = ttk.Frame(self, padding=(14, 12))
        body.grid(row=0, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        ttk.Label(body, text=title, style="Field.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(
            body,
            text="Enter one mod name or name=value. Normal choices are in the "
                 "palette; this is for a non-palette mod or an explicit value. "
                 "Only one mod is accepted here.",
            style="Hint.TLabel", wraplength=580, justify="left").grid(
                row=1, column=0, sticky="w", pady=(4, 10))
        self.var = tk.StringVar(value=default)
        self.entry = ttk.Entry(body, textvariable=self.var)
        self.entry.grid(row=2, column=0, sticky="ew")
        self.status = tk.Label(body, text="", bg=BG, fg=ERROR, anchor="w",
                               font=("Segoe UI", 9))
        self.status.grid(row=3, column=0, sticky="w", pady=(6, 0))
        buttons = ttk.Frame(self, padding=(14, 0, 14, 12))
        buttons.grid(row=1, column=0, sticky="ew")
        ttk.Button(buttons, text="OK", command=self._ok,
                   style="Accent.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Cancel", command=self.destroy,
                   style="Small.TButton").pack(side="left")
        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        self.entry.focus_set()
        self.grab_set()

    def _ok(self):
        text = self.var.get().strip()
        if not text:
            self.status.configure(text="A mod string is required.")
            return
        if "," in text or "\n" in text or "\r" in text:
            self.status.configure(text="Enter one mod at a time, without commas.")
            return
        name = text.split("=", 1)[0].strip().lower()
        if name not in engine.MODS:
            self.status.configure(
                text=f"Unknown mod '{name}'. Use Identify > Show available mods.")
            return
        self.result = text
        self.destroy()


class CurveWindow(tk.Toplevel):
    """Editable two-column calibration-curve points with a simple plot."""

    def __init__(self, parent, title, x_label, y_label, x_values, y_values,
                 xfmt, yfmt, on_apply):
        super().__init__(parent)
        self.title(title)
        self.geometry("780x760")
        self.minsize(680, 620)
        self.configure(bg=BG)
        try:
            self.transient(parent)
        except tk.TclError:
            pass
        self.x_label = x_label
        self.y_label = y_label
        self.xfmt = xfmt
        self.yfmt = yfmt
        self.on_apply = on_apply
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        ttk.Label(self, text=f"{title} - edit the {len(x_values)} points below.",
                  style="Field.TLabel").grid(row=0, column=0, sticky="w",
                                             padx=12, pady=(10, 0))
        ttk.Label(self, text="The plot is a simple preview. Apply writes these "
                             "points to the working copy.",
                  style="Hint.TLabel").grid(row=1, column=0, sticky="w",
                                           padx=12, pady=(2, 6))

        body = ttk.Frame(self, padding=(12, 0, 12, 8))
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(body, bg=OUT_BG, height=280,
                                highlightthickness=0, borderwidth=0)
        self.canvas.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.canvas.bind("<Configure>", lambda _e: self._draw_chart())

        table = ttk.Frame(body)
        table.grid(row=1, column=0, sticky="ew")
        table.grid_columnconfigure(1, weight=1)
        table.grid_columnconfigure(2, weight=1)
        ttk.Label(table, text="Point", style="FieldDim.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Label(table, text=x_label, style="FieldDim.TLabel").grid(
            row=0, column=1, sticky="w", padx=(0, 8))
        ttk.Label(table, text=y_label, style="FieldDim.TLabel").grid(
            row=0, column=2, sticky="w")
        self.xvars = []
        self.yvars = []
        for i, (xv, yv) in enumerate(zip(x_values, y_values), start=1):
            ttk.Label(table, text=str(i), style="FieldDim.TLabel").grid(
                row=i, column=0, sticky="w", padx=(0, 8), pady=1)
            xvar = tk.StringVar(value=xfmt.format(xv))
            yvar = tk.StringVar(value=yfmt.format(yv))
            xent = ttk.Entry(table, textvariable=xvar, width=12)
            yent = ttk.Entry(table, textvariable=yvar, width=12)
            xent.grid(row=i, column=1, sticky="ew", padx=(0, 8), pady=1)
            yent.grid(row=i, column=2, sticky="ew", pady=1)
            xent.bind("<FocusOut>", lambda _e: self._draw_chart())
            yent.bind("<FocusOut>", lambda _e: self._draw_chart())
            xent.bind("<Return>", lambda _e: self._draw_chart())
            yent.bind("<Return>", lambda _e: self._draw_chart())
            self.xvars.append(xvar)
            self.yvars.append(yvar)

        buttons = ttk.Frame(self, padding=(12, 0, 12, 8))
        buttons.grid(row=3, column=0, sticky="ew")
        ttk.Button(buttons, text="Redraw", command=self._draw_chart,
                   style="Small.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Apply", command=self._apply,
                   style="Accent.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Close", command=self.destroy,
                   style="Small.TButton").pack(side="left")
        self.status = tk.Label(self, text="", bg=BG, fg=DIM, anchor="w",
                               font=("Segoe UI", 9))
        self.status.grid(row=4, column=0, sticky="w", padx=12, pady=(0, 8))
        self.update_idletasks()
        self._draw_chart()

    def _values(self):
        xs = [float(v.get().replace(",", ".")) for v in self.xvars]
        ys = [float(v.get().replace(",", ".")) for v in self.yvars]
        return xs, ys

    def _draw_chart(self):
        try:
            xs, ys = self._values()
        except (ValueError, tk.TclError):
            self.status.configure(text="Enter valid numbers to plot the curve.", fg=WARN)
            return
        canvas = self.canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width < 20 or height < 20:
            return
        left, right, top, bottom = 56, 20, 18, 34
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        if maxx == minx:
            maxx = minx + 1.0
        if maxy == miny:
            maxy = miny + 1.0
        xpad = (maxx - minx) * 0.05
        ypad = (maxy - miny) * 0.08
        minx -= xpad; maxx += xpad
        miny -= ypad; maxy += ypad

        def sx(value):
            return left + (value - minx) / (maxx - minx) * (width - left - right)

        def sy(value):
            return top + (maxy - value) / (maxy - miny) * (height - top - bottom)

        for i in range(5):
            yy = top + (height - top - bottom) * i / 4
            canvas.create_line(left, yy, width - right, yy, fill=BORDER)
            xx = left + (width - left - right) * i / 4
            canvas.create_line(xx, top, xx, height - bottom, fill=BORDER)
        canvas.create_line(left, height - bottom, width - right, height - bottom,
                           fill=DIM, width=2)
        canvas.create_line(left, top, left, height - bottom, fill=DIM, width=2)
        canvas.create_text(left, height - 14, text=f"{minx:.3g}", fill=DIM,
                           anchor="w", font=("Segoe UI", 8))
        canvas.create_text(width - right, height - 14, text=f"{maxx:.3g}",
                           fill=DIM, anchor="e", font=("Segoe UI", 8))
        canvas.create_text(left - 6, top, text=f"{maxy:.3g}", fill=DIM,
                           anchor="e", font=("Segoe UI", 8))
        canvas.create_text(left - 6, height - bottom, text=f"{miny:.3g}",
                           fill=DIM, anchor="e", font=("Segoe UI", 8))
        points = [(sx(x), sy(y)) for x, y in zip(xs, ys)]
        if len(points) > 1:
            canvas.create_line(*[c for p in points for c in p], fill=ACCENT, width=2)
        for x, y in points:
            canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill=ACCENT, outline=ACCENT)
        self.status.configure(text="", fg=DIM)

    def _apply(self):
        try:
            xs, ys = self._values()
            self.on_apply(xs, ys)
        except Exception as exc:
            self.status.configure(text=f"ERROR: {exc}", fg=ERROR)
            return
        self.destroy()


class ModValueDialog(tk.Toplevel):
    """Dark chooser for a mod argument.

    Single-choice mods use a dropdown, simple numeric mods use a spin box,
    and composite mods use several labelled controls.  The dialog returns the
    engine value(s), never a display label.
    """

    def __init__(self, parent, name, title, arg, help_text, default,
                 choices=None, options=None, fields=None, spin=None, note=None,
                 apply_mode=False):
        super().__init__(parent)
        self.title(f"{'Apply mod' if apply_mode else 'Mod'}: {title}")
        self.configure(bg=BG)
        try:
            self.transient(parent)
        except tk.TclError:
            pass
        self.result = None
        self.controls = []
        self._multi = bool(fields)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        top = ttk.Frame(self, padding=(14, 12))
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        ttk.Label(top, text=title, style="Field.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(top, text=f"mod name: {name}", style="Hint.TLabel").grid(
            row=1, column=0, sticky="w", pady=(2, 0))
        body = ttk.Frame(self, padding=(14, 0, 14, 8))
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_columnconfigure(1, weight=1)
        ttk.Label(body, text=help_text, style="Hint.TLabel", wraplength=540,
                  justify="left").grid(row=0, column=0, columnspan=2, sticky="w")
        row = 1
        if note:
            tk.Label(body, text=note, bg=BG, fg=WARN, wraplength=540,
                     justify="left", font=("Segoe UI", 9)).grid(
                row=row, column=0, columnspan=2, sticky="w", pady=(8, 0))
            row += 1
        if fields:
            for spec in fields:
                ttk.Label(body, text=spec.get("label", ""),
                          style="FieldDim.TLabel", wraplength=190,
                          justify="left").grid(
                    row=row, column=0, sticky="nw", padx=(0, 10), pady=4)
                self._add_control(body, row, 1, spec, spec.get("value", ""))
                row += 1
            field_count = len(fields)
        else:
            opts = options if options is not None else choices
            if opts:
                spec = {"kind": "combo", "options": opts}
                label = "Choose one:"
            elif spin:
                spec = {"kind": "spin", "from_": spin.get("from_", 0),
                        "to": spin.get("to", 100),
                        "increment": spin.get("increment", 1)}
                label = "Value:"
            else:
                spec = {"kind": "entry"}
                label = "Value:"
            ttk.Label(body, text=label, style="FieldDim.TLabel").grid(
                row=row, column=0, sticky="nw", padx=(0, 10), pady=4)
            self._add_control(body, row, 1, spec, default)
            row += 1
            field_count = 1
        self.status = tk.Label(self, text="", bg=BG, fg=ERROR, anchor="w",
                               font=("Segoe UI", 9))
        self.status.grid(row=2, column=0, sticky="w", padx=14, pady=(0, 6))
        buttons = ttk.Frame(self, padding=(14, 0, 14, 12))
        buttons.grid(row=3, column=0, sticky="ew")
        ttk.Button(buttons, text="Apply" if apply_mode else "OK",
                   command=self._ok,
                   style="Accent.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Cancel", command=self.destroy,
                   style="Small.TButton").pack(side="left")
        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        height = min(640, 300 + max(0, field_count - 1) * 36 +
                     (34 if note else 0))
        self.geometry(f"600x{height}")
        self.minsize(520, 250)
        self.update_idletasks()
        if self.controls:
            self.controls[0]["widget"].focus_set()
        self.grab_set()

    @staticmethod
    def _pairs(options):
        pairs = []
        for item in options or []:
            if isinstance(item, (tuple, list)) and len(item) == 2:
                pairs.append((str(item[0]), str(item[1])))
            else:
                pairs.append((str(item), str(item)))
        return pairs

    def _add_control(self, parent, row, col, spec, value):
        kind = spec.get("kind", "entry")
        options = spec.get("options")
        if kind == "combo" or options:
            pairs = self._pairs(options)
            labels = [label for label, _ in pairs]
            values = [val for _, val in pairs]
            value = str(value if value is not None else "")
            if value not in values:
                if value:
                    label = f"Current ({value})"
                    labels.append(label)
                    values.append(value)
                else:
                    labels = labels or ["(empty)"]
                    values = values or [""]
            selected = next((label for label, val in zip(labels, values)
                             if val == value), labels[0])
            var = tk.StringVar(value=selected)
            widget = ttk.Combobox(parent, textvariable=var, values=labels,
                                  state="readonly")
            self.controls.append({
                "var": var, "kind": "combo", "widget": widget,
                "map": dict(zip(labels, values)),
            })
        elif kind == "spin":
            var = tk.StringVar(value=str(value if value is not None else ""))
            widget = ttk.Spinbox(
                parent, textvariable=var, from_=spec.get("from_", 0),
                to=spec.get("to", 255), increment=spec.get("increment", 1))
            self.controls.append({
                "var": var, "kind": "spin", "widget": widget, "map": None,
            })
        else:
            var = tk.StringVar(value=str(value if value is not None else ""))
            widget = ttk.Entry(parent, textvariable=var)
            self.controls.append({
                "var": var, "kind": "entry", "widget": widget, "map": None,
            })
        widget.grid(row=row, column=col, sticky="ew", pady=4)

    def _ok(self):
        values = []
        for ctrl in self.controls:
            raw = ctrl["var"].get().strip()
            value = ctrl["map"].get(raw, raw) if ctrl["kind"] == "combo" else raw
            if value == "":
                self.status.configure(text="A value is required.")
                return
            values.append(value)
        self.result = ":".join(values) if self._multi else values[0]
        self.destroy()


class VWClusterApp:
    def __init__(self, root):
        self.root = root
        self.running = False
        self.run_buttons = []
        self.vars = {}
        self.bools = {}
        self.result_queue = queue.Queue()
        self.overview_info = None
        self.overview_print_button = None
        self.overview_left = None
        self.overview_right = None
        self.overview_canvas = None
        self.overview_tab_frame = None
        self.editor_tab_frame = None
        self.editor_data = None
        self.editor_family = None
        self.editor_path = None
        self.editor_dirty = False
        self.editor_loading = False
        self.editor_initial = {}
        self.editor_canvas = None
        self.editor_left = None
        self.editor_right = None
        self.editor_mfa_combo = None
        self.editor_display_combo = None
        self.editor_vehicle_combo = None
        self.editor_can_combo = None
        self.editor_speed_scale_combo = None
        self.editor_tach_scale_combo = None
        self.palette_mod_buttons = {}
        self.sweep_buttons = {}
        self.palette_refresh_job = None
        self._setup_window()
        self._setup_style()
        self._build()
        self.root.report_callback_exception = self._report_callback_exception
        self.root.update_idletasks()
        self._apply_dark_titlebar()

    # ------------------------------------------------------------------ setup
    def _setup_window(self):
        title = "VW Cluster Tool — VWK501 / VWK503"
        if EDITOR_ONLY:
            title += " (Editor-only)"
        self.root.title(title)
        self.root.geometry("1180x880")
        self.root.minsize(1020, 740)
        self.root.configure(bg=BG)
        self.root.option_add("*TCombobox*Listbox.background", ENTRY)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_DARK)
        self.root.option_add("*TCombobox*Listbox.selectForeground", ACCENT)
        base = getattr(sys, "_MEIPASS",
                       os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        icon = os.path.join(base, "assets", "vwcluster.ico")
        if os.path.exists(icon):
            try:
                self.root.iconbitmap(default=icon)
            except tk.TclError:
                pass

    def _setup_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=FG,
                        font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=BG, foreground=ACCENT,
                        font=("Segoe UI", 20, "bold"))
        style.configure("Subtitle.TLabel", background=BG, foreground=DIM,
                        font=("Segoe UI", 9))
        style.configure("Field.TLabel", background=BG, foreground=FG,
                        font=("Segoe UI", 10))
        style.configure("FieldDim.TLabel", background=BG, foreground=DIM,
                        font=("Segoe UI", 9))
        style.configure("Value.TLabel", background=BG, foreground=FG,
                        font=("Consolas", 9))
        style.configure("ValueDim.TLabel", background=BG, foreground=DIM,
                        font=("Consolas", 9))
        style.configure("Section.TLabel", background=BG, foreground=ACCENT,
                        font=("Segoe UI", 9, "bold"))
        style.configure("Hint.TLabel", background=BG, foreground=DIM,
                        font=("Segoe UI", 9))
        style.configure("TNotebook", background=BG, borderwidth=0,
                        tabmargins=(0, 0, 0, 0), bordercolor=BG,
                        lightcolor=BG, darkcolor=BG)
        style.configure("TNotebook.Tab", background=PANEL, foreground=DIM,
                        padding=(16, 8), borderwidth=0, bordercolor=BORDER,
                        lightcolor=BG, darkcolor=BG)
        style.map("TNotebook.Tab",
                  background=[("selected", PANEL2)],
                  foreground=[("selected", ACCENT)],
                  bordercolor=[("selected", ACCENT)])
        style.configure("TEntry", fieldbackground=ENTRY, foreground=FG,
                        insertcolor=FG, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, padding=6)
        style.map("TEntry",
                  fieldbackground=[("disabled", PANEL)],
                  foreground=[("disabled", DIM)])
        style.configure("TCombobox", fieldbackground=ENTRY, background=PANEL,
                        foreground=FG, arrowcolor=ACCENT, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, padding=4)
        style.map("TCombobox",
                  fieldbackground=[("readonly", ENTRY)],
                  foreground=[("readonly", FG)])
        style.configure("TButton", background=BUTTON, foreground=FG,
                        bordercolor=BORDER, lightcolor=BORDER,
                        darkcolor=BORDER, padding=(12, 6),
                        font=("Segoe UI", 9))
        style.map("TButton",
                  background=[("active", BUTTON_HOVER), ("disabled", PANEL)],
                  foreground=[("disabled", DIM)])
        style.configure("Accent.TButton", background=ACCENT_DARK, foreground=ACCENT,
                        bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                        padding=(14, 7), font=("Segoe UI", 9, "bold"))
        style.map("Accent.TButton",
                  background=[("active", ACCENT_HOVER), ("disabled", PANEL)],
                  foreground=[("disabled", DIM)])
        style.configure("Small.TButton", padding=(8, 4))
        style.configure("TCheckbutton", background=BG, foreground=FG,
                        font=("Segoe UI", 9))
        style.map("TCheckbutton",
                  background=[("active", BG)],
                  foreground=[("active", FG), ("disabled", DIM)])
        try:
            style.configure("TCheckbutton", indicatorbackground=ENTRY,
                            indicatorforeground=ACCENT)
        except tk.TclError:
            pass
        style.configure("TLabelframe", background=BG, foreground=ACCENT,
                        bordercolor=BORDER, relief="solid")
        style.configure("TLabelframe.Label", background=BG, foreground=ACCENT,
                        font=("Segoe UI", 9, "bold"))
        style.configure("TScrollbar", background=PANEL2, troughcolor=BG,
                        bordercolor=BG, arrowcolor=DIM, lightcolor=PANEL2,
                        darkcolor=PANEL2, relief="flat")
        style.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=BG,
                        bordercolor=BG, arrowcolor=DIM, lightcolor=PANEL2,
                        darkcolor=PANEL2, relief="flat")
        style.map("TScrollbar", background=[("active", BUTTON_HOVER),
                                           ("pressed", ACCENT_DARK)])
        style.configure("Horizontal.TProgressbar", troughcolor=PANEL2,
                        background=ACCENT, bordercolor=PANEL2,
                        lightcolor=ACCENT, darkcolor=ACCENT)

    def _apply_dark_titlebar(self):
        if os.name != "nt":
            return
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            if not hwnd:
                return
            value = ctypes.c_int(1)
            for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE, older builds
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
        except Exception:
            pass

    def _var(self, name, default=""):
        if name not in self.vars:
            self.vars[name] = tk.StringVar(value=default)
        return self.vars[name]

    def _bool(self, name, default=False):
        if name not in self.bools:
            self.bools[name] = tk.BooleanVar(value=default)
        return self.bools[name]

    def _get(self, name):
        return self._var(name).get()

    def _set(self, name, value):
        self._var(name).set(value)

    # ------------------------------------------------------------------ layout
    def _build(self):
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(0, weight=1)
        main = ttk.Frame(self.root, padding=(18, 14, 18, 10))
        main.grid(row=0, column=0, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(2, weight=1)

        # Header.
        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ttk.Label(header, text="VW CLUSTER TOOL", style="Title.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(header, text="VDO VWK501 / VWK503 EEPROM workbench",
                  style="Subtitle.TLabel").grid(row=1, column=0, sticky="w",
                                               pady=(2, 0))
        badge = tk.Label(header, text="OFFLINE • LOCAL", bg=PANEL2, fg=ACCENT,
                         font=("Segoe UI", 8, "bold"), padx=10, pady=5,
                         highlightthickness=1, highlightbackground=BORDER)
        badge.grid(row=0, column=1, rowspan=2, sticky="e")

        sep = tk.Frame(main, height=1, bg=BORDER)
        sep.grid(row=1, column=0, sticky="ew", pady=(10, 10))

        # Tabbed work area.
        self.notebook = ttk.Notebook(main)
        self.notebook.grid(row=2, column=0, sticky="nsew")

        self._build_editor_tab()
        self._build_overview_tab()
        self._build_identify_tab()
        self._build_apply_tab()
        self._build_patch_tab()
        self._build_clone_tab()
        self._build_checksum_tab()
        self._build_ramdiff_tab()
        self._build_rom_tab()

        # Output panel (hidden on the Overview tab; the Text output tab shows it).
        out_frame = ttk.Frame(main)
        out_frame.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        self.output_frame = out_frame
        out_frame.grid_columnconfigure(0, weight=1)
        out_bar = ttk.Frame(out_frame)
        out_bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        out_bar.grid_columnconfigure(0, weight=1)
        tk.Label(out_bar, text="OUTPUT", bg=BG, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
        btns = ttk.Frame(out_bar)
        btns.grid(row=0, column=1, sticky="e")
        for text, cmd in (("Copy", self._copy_output),
                          ("Save", self._save_output),
                          ("Clear", self._clear_output)):
            ttk.Button(btns, text=text, command=cmd, style="Small.TButton").pack(
                side="left", padx=(6, 0))
        out_box = ttk.Frame(out_frame)
        out_box.grid(row=1, column=0, sticky="ew")
        out_box.grid_columnconfigure(0, weight=1)
        self.output = tk.Text(out_box, height=12, wrap="word", state="disabled",
                              bg=OUT_BG, fg=FG, insertbackground=FG,
                              relief="flat", borderwidth=0, highlightthickness=0,
                              padx=10, pady=8, font=("Consolas", 10))
        self.output.grid(row=0, column=0, sticky="ew")
        scroll = ttk.Scrollbar(out_box, orient="vertical",
                               command=self.output.yview,
                               style="Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.output.configure(yscrollcommand=scroll.set)
        self.output.tag_configure("normal", foreground=FG)
        self.output.tag_configure("dim", foreground=DIM)
        self.output.tag_configure("head", foreground=ACCENT)
        self.output.tag_configure("error", foreground=ERROR)
        self.output.tag_configure("warn", foreground=WARN)
        self.output.tag_configure("ok", foreground=OK)

        # Status bar.
        status_frame = ttk.Frame(main)
        status_frame.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        status_frame.grid_columnconfigure(0, weight=1)
        self.status = tk.Label(status_frame, text="Ready", bg=BG, fg=DIM,
                               anchor="w", font=("Segoe UI", 9))
        self.status.grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(status_frame, mode="indeterminate",
                                        length=150,
                                        style="Horizontal.TProgressbar")
        self.progress.grid(row=0, column=1, sticky="e")
        self.progress.grid_remove()
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self._on_tab_changed()

    def _new_tab(self, title):
        frame = ttk.Frame(self.notebook, padding=(18, 16))
        frame.grid_columnconfigure(1, weight=1)
        self.notebook.add(frame, text=title)
        return frame

    def _path_row(self, parent, row, label, var, mode="open", title="",
                  types=None, on_selected=None):
        ttk.Label(parent, text=label, style="Field.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 10), pady=5)
        entry = ttk.Entry(parent, textvariable=var)
        entry.grid(row=row, column=1, sticky="ew", pady=5)
        if mode == "open":
            def cmd(v=var, t=title, ft=types, cb=on_selected):
                path = self._browse_open(v, t, ft)
                if path and cb is not None:
                    cb()
            text = "Browse"
        else:
            cmd = lambda v=var, t=title, ft=types: self._browse_save(v, t, ft)
            text = "Save As"
        ttk.Button(parent, text=text, command=cmd, style="Small.TButton").grid(
            row=row, column=2, sticky="e", padx=(8, 0), pady=5)
        if on_selected is not None:
            entry.bind("<Return>", lambda _e: on_selected())
        parent.columnconfigure(1, weight=1)

    def _entry_row(self, parent, row, label, var, span=2, width=None):
        ttk.Label(parent, text=label, style="Field.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 10), pady=5)
        entry = ttk.Entry(parent, textvariable=var)
        if width:
            entry.configure(width=width)
            entry.grid(row=row, column=1, columnspan=span, sticky="w", pady=5)
        else:
            entry.grid(row=row, column=1, columnspan=span, sticky="ew", pady=5)
        parent.columnconfigure(1, weight=1)
        return entry

    def _hint(self, parent, row, text, column=0, columnspan=3):
        ttk.Label(parent, text=text, style="Hint.TLabel", wraplength=980,
                  justify="left").grid(row=row, column=column,
                                       columnspan=columnspan, sticky="w",
                                       pady=(0, 6))

    def _action_button(self, parent, text, command, primary=False):
        btn = ttk.Button(parent, text=text, command=command,
                         style="Accent.TButton" if primary else "TButton")
        self.run_buttons.append(btn)
        return btn

    def _button_row(self, parent, row, specs, columnspan=3):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, columnspan=columnspan, sticky="w",
                   pady=(10, 0))
        for text, command, primary in specs:
            btn = self._action_button(frame, text, command, primary)
            btn.pack(side="left", padx=(0, 8))

    def _browse_open(self, var, title, types):
        path = filedialog.askopenfilename(parent=self.root,
                                          title=title or "Select file",
                                          filetypes=types or DUMP_TYPES)
        if path:
            var.set(path)
            return path
        return None

    def _browse_save(self, var, title, types):
        path = filedialog.asksaveasfilename(parent=self.root,
                                            title=title or "Save file",
                                            defaultextension=".bin",
                                            filetypes=types or OUT_TYPES)
        if path:
            var.set(path)

    # ------------------------------------------------------------------ tabs
    def _build_overview_tab(self):
        tab = self._new_tab("Overview")
        self.overview_tab_frame = tab
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_columnconfigure(1, weight=0)
        tab.grid_rowconfigure(1, weight=1)

        top = ttk.Frame(tab)
        top.grid(row=0, column=0, sticky="ew")
        self._path_row(top, 0, "Dump file", self._var("identify_in"),
                       "open", "Select a cluster EEPROM dump", DUMP_TYPES)
        bar = ttk.Frame(top)
        bar.grid(row=1, column=0, columnspan=3, sticky="w", pady=(10, 0))
        analyze = self._action_button(bar, "Analyze", self._on_identify, True)
        analyze.pack(side="left", padx=(0, 8))
        self.overview_print_button = ttk.Button(
            bar, text="Print info to txt", command=self._on_overview_print,
            style="Small.TButton", state="disabled")
        self.overview_print_button.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Hex view", command=self._open_hex_view,
                   style="Small.TButton").pack(side="left")
        ttk.Button(bar, text="Edit dump", command=self._on_edit_current,
                   style="Small.TButton").pack(side="left", padx=(6, 0))
        ttk.Label(bar, text="All decoded fields; full text log is on Text output.",
                  style="Hint.TLabel").pack(side="left", padx=(12, 0))

        box = ttk.Frame(tab)
        box.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        box.grid_rowconfigure(0, weight=1)
        box.grid_columnconfigure(0, weight=1)
        self.overview_canvas = tk.Canvas(box, bg=BG, highlightthickness=0,
                                         borderwidth=0, bd=0)
        self.overview_canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(box, orient="vertical",
                               command=self.overview_canvas.yview,
                               style="Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.overview_canvas.configure(yscrollcommand=scroll.set)

        self.overview_inner = ttk.Frame(self.overview_canvas)
        self.overview_inner.grid_columnconfigure(0, weight=1, uniform="ov")
        self.overview_inner.grid_columnconfigure(1, weight=1, uniform="ov")
        self.overview_window = self.overview_canvas.create_window(
            (0, 0), window=self.overview_inner, anchor="nw")
        self.overview_left = ttk.Frame(self.overview_inner)
        self.overview_left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.overview_right = ttk.Frame(self.overview_inner)
        self.overview_right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.overview_inner.bind("<Configure>", self._overview_inner_configure)
        self.overview_canvas.bind("<Configure>", self._overview_canvas_configure)
        self.overview_canvas.bind("<MouseWheel>", self._overview_mousewheel)
        self._var("identify_in").trace_add("write",
                                           self._identify_path_changed)
        self._clear_overview()

    def _on_tab_changed(self, _event=None):
        try:
            title = self.notebook.tab(self.notebook.select(), "text")
        except tk.TclError:
            return
        if title in ("Editor", "Overview", "Text output"):
            self.output_frame.grid_remove()
        else:
            self.output_frame.grid()
        if title == "Apply mods":
            self._refresh_mod_palette_availability()

    def _overview_inner_configure(self, _event=None):
        if self.overview_canvas is not None:
            self.overview_canvas.configure(
                scrollregion=self.overview_canvas.bbox("all"))

    def _overview_canvas_configure(self, event):
        if self.overview_canvas is not None:
            self.overview_canvas.itemconfigure(self.overview_window,
                                               width=event.width)

    def _overview_mousewheel(self, event):
        if self.overview_canvas is not None:
            self.overview_canvas.yview_scroll(int(-event.delta / 120), "units")

    def _identify_path_changed(self, *_args):
        self._clear_overview()

    def _clear_overview(self):
        if self.overview_left is None or self.overview_right is None:
            return
        for frame in (self.overview_left, self.overview_right):
            for child in frame.winfo_children():
                child.destroy()
        self.overview_info = None
        if self.overview_print_button is not None:
            self.overview_print_button.configure(state="disabled")
        ttk.Label(self.overview_left,
                  text="Select a dump and press Analyze to show the full "
                       "decoded data.\nThe Hex view button opens the raw "
                       "2048-byte image.",
                  style="Hint.TLabel", wraplength=420, justify="left").pack(
            anchor="w", pady=(4, 0))
        self._overview_inner_configure()

    def _overview_card(self, parent, title, fields):
        card = ttk.LabelFrame(parent, text=title, padding=(10, 8))
        card.pack(fill="x", pady=(0, 10))
        card.grid_columnconfigure(1, weight=1)
        row = 0
        for label, value in fields:
            ttk.Label(card, text=label, style="FieldDim.TLabel",
                      wraplength=135, justify="left").grid(
                row=row, column=0, sticky="nw", padx=(0, 10), pady=2)
            ttk.Label(card, text=str(value), style="Value.TLabel",
                      wraplength=330, justify="left").grid(
                row=row, column=1, sticky="nw", pady=2)
            row += 1
        return card

    @staticmethod
    def _key_slot_text(slot):
        return (f"{slot['top'].hex(' ').upper()}   /   "
                f"{slot['bottom'].hex(' ').upper()}")

    def _overview_key_card(self, parent, key_data):
        card = ttk.LabelFrame(parent, text="Key data", padding=(10, 8))
        card.pack(fill="x", pady=(0, 10))
        card.grid_columnconfigure(1, weight=1)
        ttk.Label(card, text="Adapted keys", style="FieldDim.TLabel").grid(
            row=0, column=0, sticky="nw", padx=(0, 10), pady=2)
        ttk.Label(card, text=str(key_data["adapted"]),
                  style="Value.TLabel").grid(row=0, column=1, sticky="nw",
                                             pady=2)
        ttk.Label(card, text="Top 4 bytes   /   bottom 4 bytes",
                  style="Hint.TLabel").grid(row=1, column=0, columnspan=2,
                                            sticky="w", pady=(3, 4))
        for i, slot in enumerate(key_data["slots"], start=2):
            ttk.Label(card, text=f"Key {slot['slot']}",
                      style="FieldDim.TLabel").grid(
                row=i, column=0, sticky="nw", padx=(0, 10), pady=2)
            style = "Value.TLabel" if slot["adapted"] else "ValueDim.TLabel"
            ttk.Label(card, text=self._key_slot_text(slot), style=style).grid(
                row=i, column=1, sticky="nw", pady=2)
        return card

    def _populate_overview(self, info):
        if self.overview_left is None or self.overview_right is None:
            return
        for frame in (self.overview_left, self.overview_right):
            for child in frame.winfo_children():
                child.destroy()
        self.overview_info = info
        if self.overview_print_button is not None:
            self.overview_print_button.configure(state="normal")
        left, right = self.overview_left, self.overview_right
        self._overview_card(left, "Immobilizer", info["immobilizer"])
        self._overview_key_card(left, info["key_data"])
        self._overview_card(left, "Service interval", info["service"])
        self._overview_card(left, "Warning sounds", info["warning_sounds"])
        self._overview_card(left, "Display & lighting",
                            info["features"][:5])
        self._overview_card(left, "Feature flags", info["features"][5:])
        self._overview_card(right, "Dump info", info["dump"])
        self._overview_card(right, "Common", info["common"])
        self._overview_card(right, "Coding / MFD", info["coding"])
        self._overview_card(right, "Scaling & calibration", info["scaling"])
        self._overview_card(right, "Fuel gauge", info["fuel"])
        self._overview_card(right, "Coolant gauge", info["coolant"])
        self._overview_card(right, "Modification flags", info["mod_flags"])
        self._overview_card(right, "Patch block", info["patch"])
        self._bind_overview_wheel(self.overview_inner)
        self._overview_inner_configure()

    def _bind_overview_wheel(self, widget):
        widget.bind("<MouseWheel>", self._overview_mousewheel)
        for child in widget.winfo_children():
            self._bind_overview_wheel(child)

    def _open_hex_view(self):
        try:
            path = self._require_file("identify_in", "Dump file")
            with open(path, "rb") as fh:
                data = fh.read()
            HexWindow(self.root, path, data)
        except (UserError, OSError) as exc:
            self._handle_error(exc)

    def _on_edit_current(self):
        try:
            path = self._require_file("identify_in", "Dump file")
            self._set("editor_in", path)
            if getattr(self, "editor_tab_frame", None) is not None:
                self.notebook.select(self.editor_tab_frame)
            self._on_editor_load()
        except UserError as exc:
            self._handle_error(exc)

    def _on_show_overview(self):
        if getattr(self, "overview_tab_frame", None) is not None:
            self.notebook.select(self.overview_tab_frame)

    def _on_overview_print(self):
        try:
            info = self.overview_info
            if info is None:
                raise UserError("Analyze a dump first.")
            source = info.get("file") or self._get("identify_in").strip()
            if not source:
                raise UserError("No dump filename is available.")
            source = os.path.abspath(source)
            out = os.path.splitext(source)[0] + ".txt"
            if self._same_path(out, source):
                raise UserError("The overview output would overwrite the source dump.")
            if os.path.exists(out):
                if not messagebox.askyesno(
                        "Print info to txt",
                        f"{out}\n\nalready exists. Overwrite it?",
                        parent=self.root):
                    return
            with open(out, "w", encoding="utf-8-sig") as fh:
                fh.write(engine.overview_text(info))
            self._set_status(f"Overview saved: {out}", OK)
            self._append_text(f"Overview saved: {out}\n", "ok")
        except (UserError, engine.ClusterError, OSError, ValueError) as exc:
            self._handle_error(exc)

    # ------------------------------------------------------------------ editor
    def _editor_card(self, parent, title):
        card = ttk.LabelFrame(parent, text=title, padding=(10, 8))
        card.pack(fill="x", pady=(0, 10))
        card.grid_columnconfigure(1, weight=1)
        return card

    def _editor_entry(self, card, row, label, var):
        ttk.Label(card, text=label, style="FieldDim.TLabel", wraplength=155,
                  justify="left").grid(row=row, column=0, sticky="nw",
                                       padx=(0, 10), pady=2)
        ent = ttk.Entry(card, textvariable=var)
        ent.grid(row=row, column=1, sticky="ew", pady=2)
        return ent

    def _editor_readonly(self, card, row, label, var):
        ttk.Label(card, text=label, style="FieldDim.TLabel", wraplength=155,
                  justify="left").grid(row=row, column=0, sticky="nw",
                                       padx=(0, 10), pady=2)
        ttk.Label(card, textvariable=var, style="Value.TLabel",
                  wraplength=330, justify="left").grid(
            row=row, column=1, sticky="nw", pady=2)

    def _editor_check(self, card, row, label, var):
        cb = ttk.Checkbutton(card, text=label, variable=var, style="TCheckbutton")
        cb.grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
        return cb

    def _editor_combo(self, card, row, label, var, values):
        ttk.Label(card, text=label, style="FieldDim.TLabel", wraplength=155,
                  justify="left").grid(row=row, column=0, sticky="nw",
                                       padx=(0, 10), pady=2)
        combo = ttk.Combobox(card, textvariable=var, values=values,
                             state="readonly", width=28)
        combo.grid(row=row, column=1, sticky="ew", pady=2)
        return combo

    def _editor_button(self, card, row, text, command):
        btn = ttk.Button(card, text=text, command=command, style="Small.TButton")
        btn.grid(row=row, column=0, columnspan=2, sticky="w", pady=(5, 1))
        return btn

    def _editor_hint(self, card, row, text):
        ttk.Label(card, text=text, style="Hint.TLabel", wraplength=430,
                  justify="left").grid(row=row, column=0, columnspan=2,
                                       sticky="w", pady=(4, 0))

    def _build_editor_tab(self):
        tab = self._new_tab("Editor")
        self.editor_tab_frame = tab
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_columnconfigure(1, weight=0)
        tab.grid_rowconfigure(1, weight=1)

        top = ttk.Frame(tab)
        top.grid(row=0, column=0, sticky="ew")
        self._path_row(top, 0, "Source dump", self._var("editor_in"),
                       "open", "Select a cluster EEPROM dump", DUMP_TYPES,
                       on_selected=self._on_editor_load)
        bar = ttk.Frame(top)
        bar.grid(row=1, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Button(bar, text="Apply edits", command=self._on_editor_apply,
                   style="Small.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Save copy", command=self._on_editor_save,
                   style="Small.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Reload", command=self._on_editor_load,
                   style="Small.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Hex view", command=self._on_editor_hex,
                   style="Small.TButton").pack(side="left")
        ttk.Button(bar, text="Overview", command=self._on_show_overview,
                   style="Small.TButton").pack(side="left", padx=(6, 0))
        ttk.Label(bar, textvariable=self._var("editor_state",
                                             "No dump loaded. Select a dump to load it."),
                  style="Hint.TLabel").pack(side="left", padx=(12, 0))

        box = ttk.Frame(tab)
        box.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        box.grid_rowconfigure(0, weight=1)
        box.grid_columnconfigure(0, weight=1)
        self.editor_canvas = tk.Canvas(box, bg=BG, highlightthickness=0,
                                       borderwidth=0, bd=0)
        self.editor_canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(box, orient="vertical",
                               command=self.editor_canvas.yview,
                               style="Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.editor_canvas.configure(yscrollcommand=scroll.set)
        self.editor_inner = ttk.Frame(self.editor_canvas)
        self.editor_inner.grid_columnconfigure(0, weight=1, uniform="ed")
        self.editor_inner.grid_columnconfigure(1, weight=1, uniform="ed")
        self.editor_window = self.editor_canvas.create_window(
            (0, 0), window=self.editor_inner, anchor="nw")
        self.editor_left = ttk.Frame(self.editor_inner)
        self.editor_left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.editor_right = ttk.Frame(self.editor_inner)
        self.editor_right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.editor_inner.bind("<Configure>", self._editor_inner_configure)
        self.editor_canvas.bind("<Configure>", self._editor_canvas_configure)
        self.editor_canvas.bind("<MouseWheel>", self._editor_mousewheel)
        self._build_editor_cards()

    def _build_editor_cards(self):
        left, right = self.editor_left, self.editor_right

        identity = self._editor_card(left, "Identity / immobilizer")
        self._editor_entry(identity, 0, "Part number (raw)", self._var("editor_part"))
        self._editor_entry(identity, 1, "VIN 1 (17 chars)", self._var("editor_vin1"))
        self._editor_entry(identity, 2, "VIN 2 (17 chars)", self._var("editor_vin2"))
        self._editor_entry(identity, 3, "SKC (decimal)", self._var("editor_skc"))
        self._editor_entry(identity, 4, "Odometer (km, even)", self._var("editor_odometer"))
        self._editor_entry(identity, 5, "Immo ID (14 chars)", self._var("editor_immo_id"))
        self._editor_entry(identity, 6, "Immo key (14 hex)", self._var("editor_immo_key"))
        self._editor_entry(identity, 7, "Adapted keys (0..8)", self._var("editor_keycount"))
        self._editor_hint(identity, 8,
                          "Direct ID/key/VIN/SKC/odometer edits do not adapt keys. "
                          "Key-count edits change the low nibble only; the message/beep flag is preserved.")

        coding = self._editor_card(left, "Coding / MFA")
        self._editor_entry(coding, 0, "Soft coding (5 digits)", self._var("editor_coding"))
        self._editor_combo(coding, 1, "MFA language", self._var("editor_mfa_lang"),
                           self._mfa_choices())
        self.editor_display_combo = self._editor_combo(
            coding, 2, "Display type", self._var("editor_display_type"), [])
        self.editor_vehicle_combo = self._editor_combo(
            coding, 3, "Vehicle type", self._var("editor_vehicle_type"), [])
        self.editor_can_combo = self._editor_combo(
            coding, 4, "CAN source", self._var("editor_can_source"), [])
        self._editor_hint(coding, 5,
                          "Coding changes affect equipment and CAN/vehicle behaviour. "
                          "MFA language is applied only when the display has a board "
                          "computer/FIS. Speed via CAN may disable cruise control; "
                          "0x83 is inferred, not bench-verified.")
        self.editor_mfa_combo = self._find_combo(coding, self._var("editor_mfa_lang"))
        self.editor_display_combo.bind(
            "<<ComboboxSelected>>", self._on_editor_display_selected)

        service = self._editor_card(left, "Service interval")
        self._editor_combo(service, 0, "Preset", self._var("editor_service_preset"),
                           ["Fixed interval", "Gasoline (Longlife)",
                            "Diesel (Longlife)", "Individual"])
        self._editor_entry(service, 1, "Days since service", self._var("editor_service_days_since"))
        self._editor_entry(service, 2, "Mileage since service (km)", self._var("editor_service_km_since"))
        self._editor_entry(service, 3, "Interval days", self._var("editor_service_interval_days"))
        self._editor_entry(service, 4, "Minimum km", self._var("editor_service_min_km"))
        self._editor_entry(service, 5, "Maximum km", self._var("editor_service_max_km"))
        self._editor_entry(service, 6, "Warning threshold (km)", self._var("editor_service_threshold"))
        self._editor_readonly(service, 7, "Service due", self._var("editor_service_due"))
        self._editor_button(service, 8, "Reset service counters", self._on_editor_service_reset)
        self._editor_hint(service, 9,
                          "Presets fill interval days, minimum and maximum. "
                          "Threshold is the 'Service in x km' warning; the secondary "
                          "warning value is maintained by the same rule as the layout.")
        self._find_combo(service, self._var("editor_service_preset")).bind(
            "<<ComboboxSelected>>", self._on_editor_service_preset)

        sounds = self._editor_card(left, "Warning sounds")
        self._editor_entry(sounds, 0, "Beep frequency (0..255)", self._var("editor_beep_hz"))
        self._editor_entry(sounds, 1, "Chime frequency (0..255)", self._var("editor_gong_hz"))
        self._editor_entry(sounds, 2, "Beep volume (0..255)", self._var("editor_beep_vol"))
        self._editor_entry(sounds, 3, "Chime volume (0..255)", self._var("editor_gong_vol"))
        self._editor_check(sounds, 4, "Warning sound from 120 km/h", self._bool("editor_speed_warning"))
        self._editor_check(sounds, 5, "Forgotten-light buzzer", self._bool("editor_forgotten_light"))

        summary = self._editor_card(right, "Dump summary")
        self._editor_readonly(summary, 0, "Model / software / VDO", self._var("editor_summary"))
        self._editor_readonly(summary, 1, "Checksum", self._var("editor_checksum_state"))
        self._editor_readonly(summary, 2, "Immo status", self._var("editor_immo_status"))
        self._editor_readonly(summary, 3, "Key banks", self._var("editor_key_banks"))
        self._editor_readonly(summary, 4, "Loaded from", self._var("editor_loaded_from"))

        mods = self._editor_card(right, "Modifications / signal inputs")
        self._editor_check(mods, 0, "Cruise-control LED only in active state", self._bool("editor_cruise"))
        self._editor_check(mods, 1, "Glow-plug light", self._bool("editor_glow"))
        self._editor_check(mods, 2, "Wheel speed instead of gearbox speed", self._bool("editor_speed_signal"))
        self._editor_check(mods, 3, "Automatic gear selection in MFA", self._bool("editor_auto_gear"))
        self._editor_check(mods, 4, "Brake-pedal request in FIS", self._bool("editor_brake_pedal"))
        self._editor_check(mods, 5, "Outside temperature via CAN", self._bool("editor_outside_temp_can"))
        self._editor_check(mods, 6, "Door status via CAN", self._bool("editor_door_status"))
        self._editor_check(mods, 7, "Navigation via CAN", self._bool("editor_navi_can"))
        self._editor_hint(mods, 8,
                          "These use read-modify-write for bit fields. Door status writes "
                          "the whole byte (0x3E/0x00), as stored in this field layout.")

        fuel = self._editor_card(right, "Fuel gauge and coolant")
        self._editor_entry(fuel, 0, "Fuel curve shift (L)", self._var("editor_fuel_shift"))
        self._editor_entry(fuel, 1, "Refuel warning (L)", self._var("editor_refuel"))
        self._editor_entry(fuel, 2, "Coolant 1st warning (C)", self._var("editor_coolant_warn1"))
        self._editor_entry(fuel, 3, "Coolant 2nd warning (C)", self._var("editor_coolant_warn2"))
        btn_row = ttk.Frame(fuel)
        btn_row.grid(row=4, column=0, columnspan=2, sticky="w", pady=(5, 1))
        ttk.Button(btn_row, text="Fuel curve...", command=self._on_editor_curve_fuel,
                   style="Small.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(btn_row, text="Coolant curve...", command=self._on_editor_curve_coolant,
                   style="Small.TButton").pack(side="left")

        gauge = self._editor_card(right, "Gauge curves")
        self.editor_speed_scale_combo = self._editor_combo(
            gauge, 0, "Speed scale", self._var("editor_speed_scale"),
            [f"{value} km/h" for value in engine.SPEED_SCALE_OPTIONS])
        self.editor_tach_scale_combo = self._editor_combo(
            gauge, 1, "Tach scale", self._var("editor_tach_scale"),
            [f"{value} rpm" for value in engine.TACH_SCALE_OPTIONS])
        self.editor_speed_scale_combo.bind(
            "<<ComboboxSelected>>",
            lambda _e: self._on_editor_scale_selected("speed"))
        self.editor_tach_scale_combo.bind(
            "<<ComboboxSelected>>",
            lambda _e: self._on_editor_scale_selected("tach"))
        btn_row2 = ttk.Frame(gauge)
        btn_row2.grid(row=2, column=0, columnspan=2, sticky="w", pady=(5, 1))
        ttk.Button(btn_row2, text="Speed curve...", command=self._on_editor_curve_speed,
                   style="Small.TButton").pack(side="left", padx=(0, 6))
        ttk.Button(btn_row2, text="RPM curve...", command=self._on_editor_curve_rpm,
                   style="Small.TButton").pack(side="left")
        self._editor_hint(gauge, 3,
                          "Scale selections and curve dialogs update the working "
                          "copy immediately. Use Apply edits here for the scalar fields.")

        self._build_editor_quick_mods_card(right)

        self.editor_text_fields = [
            "editor_part", "editor_vin1", "editor_vin2", "editor_skc",
            "editor_odometer", "editor_immo_id", "editor_immo_key",
            "editor_keycount", "editor_coding", "editor_mfa_lang",
            "editor_display_type", "editor_vehicle_type", "editor_can_source",
            "editor_service_days_since", "editor_service_km_since",
            "editor_service_interval_days", "editor_service_min_km",
            "editor_service_max_km", "editor_service_threshold",
            "editor_beep_hz", "editor_gong_hz", "editor_beep_vol",
            "editor_gong_vol", "editor_fuel_shift", "editor_refuel",
            "editor_coolant_warn1", "editor_coolant_warn2",
        ]
        self.editor_bool_fields = [
            "editor_speed_warning", "editor_forgotten_light", "editor_cruise",
            "editor_glow", "editor_speed_signal", "editor_auto_gear",
            "editor_brake_pedal", "editor_outside_temp_can",
            "editor_door_status", "editor_navi_can",
        ]
        self._bind_editor_wheel(self.editor_inner)
        # The general editor wheel binding above reaches into the new Apply
        # cards; restore the inner palette's own scroll handler.
        self._bind_editor_palette_wheel(self.editor_palette_inner)

    def _build_editor_quick_mods_card(self, parent):
        quick = self._editor_card(parent, "Quick mods")
        ttk.Label(
            quick,
            text="Click a mod to apply it to the Editor working copy. "
                 "Unapplied field edits are applied first.",
            style="Hint.TLabel", wraplength=470, justify="left").grid(
                row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(
            quick,
            textvariable=self._var("editor_quick_detection",
                                   "Editor working copy: no dump loaded."),
            style="Hint.TLabel", wraplength=470, justify="left").grid(
                row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        tk.Label(
            quick, textvariable=self._var("editor_quick_unavailable", ""),
            bg=BG, fg=WARN, wraplength=470, justify="left", anchor="w",
            font=("Segoe UI", 9)).grid(
                row=2, column=0, columnspan=2, sticky="w", pady=(2, 0))
        palette_box = ttk.Frame(quick)
        palette_box.grid(row=3, column=0, columnspan=2, sticky="ew",
                         pady=(6, 0))
        palette_box.grid_columnconfigure(0, weight=1)
        self.editor_palette_canvas = tk.Canvas(
            palette_box, bg=BG, highlightthickness=0, borderwidth=0, bd=0,
            height=360)
        self.editor_palette_canvas.grid(row=0, column=0, sticky="nsew")
        escroll2 = ttk.Scrollbar(palette_box, orient="vertical",
                                 command=self.editor_palette_canvas.yview,
                                 style="Vertical.TScrollbar")
        escroll2.grid(row=0, column=1, sticky="ns")
        self.editor_palette_canvas.configure(yscrollcommand=escroll2.set)
        self.editor_palette_inner = ttk.Frame(self.editor_palette_canvas)
        self.editor_palette_inner.grid_columnconfigure(0, weight=1,
                                                       uniform="emp")
        self.editor_palette_inner.grid_columnconfigure(1, weight=1,
                                                       uniform="emp")
        self.editor_palette_window = self.editor_palette_canvas.create_window(
            (0, 0), window=self.editor_palette_inner, anchor="nw")
        self.editor_palette_mod_buttons = {}
        self.editor_sweep_buttons = {}
        self._populate_palette(self.editor_palette_inner,
                               self.editor_palette_mod_buttons,
                               self.editor_sweep_buttons,
                               self._on_editor_quick_mod)
        self.editor_palette_inner.bind(
            "<Configure>", self._editor_palette_inner_configure)
        self.editor_palette_canvas.bind(
            "<Configure>", self._editor_palette_canvas_configure)
        self.editor_palette_canvas.bind(
            "<MouseWheel>", self._editor_palette_mousewheel)
        self._bind_editor_palette_wheel(self.editor_palette_inner)
        self._refresh_editor_quick_availability()

    def _editor_palette_inner_configure(self, _event=None):
        if self.editor_palette_canvas is not None:
            self.editor_palette_canvas.configure(
                scrollregion=self.editor_palette_canvas.bbox("all"))

    def _editor_palette_canvas_configure(self, event):
        if self.editor_palette_canvas is not None:
            self.editor_palette_canvas.itemconfigure(
                self.editor_palette_window, width=event.width)

    def _editor_palette_mousewheel(self, event):
        if self.editor_palette_canvas is not None:
            self.editor_palette_canvas.yview_scroll(
                int(-event.delta / 120), "units")

    def _bind_editor_palette_wheel(self, widget):
        widget.bind("<MouseWheel>", self._editor_palette_mousewheel)
        for child in widget.winfo_children():
            self._bind_editor_palette_wheel(child)

    @staticmethod
    def _find_combo(parent, var):
        for child in parent.winfo_children():
            if isinstance(child, ttk.Combobox):
                try:
                    if child.cget("textvariable") == str(var):
                        return child
                except tk.TclError:
                    pass
        return None

    @staticmethod
    def _mfa_choices():
        names = {0: "unknown"}
        names.update(engine.VW_MFA_LANGUAGES)
        return [f"{k} - {names[k]}" for k in sorted(names)]

    def _editor_choice_byte(self, name, label):
        text = self._get(name).strip()
        token = text.split(" ", 1)[0]
        try:
            value = int(token, 0)
        except ValueError:
            raise UserError(f"{label} selection is invalid: {text!r}")
        if not 0 <= value <= 0xFF:
            raise UserError(f"{label} selection is out of range: {text!r}")
        return value

    @staticmethod
    def _display_type_labels(raw, name):
        lo = raw & 0x0F
        modes = ((0x1, "no board computer / no MFA"),
                 (0x2, "board computer with clock"),
                 (0x4, "half-FIS"),
                 (0x8, "full-FIS"))
        labels = [f"0x{(hi << 4) | lo:02X} - {mode}"
                  for hi, mode in modes]
        current = f"0x{raw:02X} - {name}"
        if current not in labels:
            labels.insert(0, current)
        return labels, current

    @staticmethod
    def _vehicle_type_labels(raw, name):
        labels = []
        for label, value in MOD_CHOICES.get("vehicle_type", []):
            try:
                raw_value = int(value, 0)
            except ValueError:
                continue
            clean = re.sub(r"\s*\(0x[0-9A-Fa-f]+\)\s*$", "", label)
            labels.append(f"0x{raw_value:02X} - {clean}")
        current = next(
            (label for label in labels
             if label.startswith(f"0x{raw:02X} - ")), None)
        if current is None:
            current = f"0x{raw:02X} - {name} (current)"
            labels.insert(0, current)
        return labels, current

    @staticmethod
    def _can_source_labels(raw, name):
        labels = [
            "0x80 - Normal (hardware speed/coolant)",
            "0x81 - Speed via CAN",
            "0x82 - Coolant temp via CAN",
            "0x83 - Speed + coolant via CAN (inferred)",
        ]
        current = next(
            (label for label in labels
             if label.startswith(f"0x{raw:02X} - ")), None)
        if current is None:
            current = f"0x{raw:02X} - {name}"
        return labels, current

    def _on_editor_display_selected(self, _event=None):
        if self.editor_mfa_combo is None:
            return
        try:
            raw = self._editor_choice_byte("editor_display_type", "Display type")
        except UserError:
            return
        mfa_ok = (raw >> 4) in (2, 4, 8)
        self.editor_mfa_combo.configure(state="readonly" if mfa_ok else "disabled")

    def _editor_scale_number(self, name, label):
        text = self._get(name).strip()
        match = re.match(r"^(\d+)", text)
        if not match:
            raise UserError(f"{label} selection is invalid: {text!r}")
        return int(match.group(1))

    @staticmethod
    def _set_scale_choices(combo, current, options, suffix):
        values = [f"{value} {suffix}" for value in options]
        if current and current not in values:
            values.insert(0, current)
        if combo is not None:
            combo.configure(values=values)

    def _on_editor_scale_selected(self, kind):
        var_name = ("editor_speed_scale" if kind == "speed"
                    else "editor_tach_scale")
        label = "Speed scale" if kind == "speed" else "Tach scale"
        unit = "km/h" if kind == "speed" else "rpm"
        if self.editor_data is None:
            self._handle_error(UserError("Load a dump first."))
            return
        try:
            target = self._editor_scale_number(var_name, label)
            current = engine.decode_scaling(self.editor_data, self.editor_family)
            field = "speed_scale" if kind == "speed" else "tach_scale"
            if current[field] == target:
                return
            data = bytearray(self.editor_data)
            if kind == "speed":
                message = engine.set_speed_scale(
                    data, self.editor_family, target)
            else:
                message = engine.set_tach_scale(
                    data, self.editor_family, target)
            old_cs, new_cs = engine.fix_checksum(data, self.editor_family)
            self.editor_data = data
            self.editor_dirty = True
            self._editor_refresh_summary()
            self._set_status(f"{label} set to {target} {unit}.", OK)
            self._append_text(message + "\n", "ok")
            self._append_text(
                f"K-value/speedo checksum 0x{old_cs:02X} -> 0x{new_cs:02X}\n",
                "dim")
        except (UserError, engine.ClusterError, ValueError, OSError) as exc:
            self._handle_error(exc)
            self._editor_refresh_summary()

    def _editor_inner_configure(self, _event=None):
        if self.editor_canvas is not None:
            self.editor_canvas.configure(scrollregion=self.editor_canvas.bbox("all"))

    def _editor_canvas_configure(self, event):
        if self.editor_canvas is not None:
            self.editor_canvas.itemconfigure(self.editor_window, width=event.width)

    def _editor_mousewheel(self, event):
        if self.editor_canvas is not None:
            self.editor_canvas.yview_scroll(int(-event.delta / 120), "units")

    def _bind_editor_wheel(self, widget):
        widget.bind("<MouseWheel>", self._editor_mousewheel)
        for child in widget.winfo_children():
            self._bind_editor_wheel(child)

    def _on_editor_load(self):
        try:
            path = self._require_file("editor_in", "Source dump")
            try:
                data = engine.load_dump(path)
                fam = engine.detect_family(data)
            except (engine.ClusterError, OSError, ValueError) as exc:
                self._handle_error(exc)
                return
            previous_path = self.editor_path
            self.editor_data = data
            self.editor_family = fam
            self.editor_path = path
            self.editor_dirty = False
            self._editor_populate()
            self._sync_apply_paths(path, previous_path)
            self._set_status(f"Loaded: {path}", OK)
            self._append_text(f"Loaded {path} ({fam}) into the editor.\n", "head")
        except UserError as exc:
            self._handle_error(exc)

    def _editor_populate(self):
        if self.editor_data is None:
            return
        self.editor_loading = True
        try:
            b, fam = self.editor_data, self.editor_family
            info = engine.decode_dump_info(b, fam)
            panel, version = engine.decode_panel(b, fam)
            v1, v2 = engine.vins(b, fam)
            skc = engine.skc_copies(b, fam)[0]
            km, _ = engine.odometer_km(b, fam)
            ids = engine.immo_ids(b, fam)
            ik = engine.decode_immo_key(b, fam)
            key_data = engine.decode_key_data(b, fam)
            diag = engine.immo_diagnosis(b, fam)
            soft = engine.decode_soft_coding(b, fam)
            display = engine.decode_display_type(b, fam)
            vehicle = engine.decode_vehicle_type(b, fam)
            can = engine.decode_can_source(b, fam)
            lang, lang_name = engine.decode_mfa_language(b, fam)
            service = engine.decode_service_interval(b, fam)
            sounds = engine.decode_warning_sounds(b, fam)
            fuel = engine.decode_fuel_gauge(b, fam)
            cool = engine.decode_coolant_gauge(b, fam)
            scaling = engine.decode_scaling(b, fam)
            flags = engine.decode_mod_flags(b, fam)
            ks = engine.checksum_status(b, fam)
            self._set("editor_part", panel)
            self._set("editor_vin1", v1)
            self._set("editor_vin2", v2)
            self._set("editor_skc", engine.format_skc(skc))
            self._set("editor_odometer", str(km))
            self._set("editor_immo_id", ids[0])
            self._set("editor_immo_key", engine.format_hex_groups(ik["display"][:7]))
            self._set("editor_keycount", str(key_data["adapted"]))
            self._set("editor_coding", soft["text"] or "")
            self._set("editor_mfa_lang", f"{lang} - {lang_name}")
            display_values, display_value = self._display_type_labels(
                display["raw"], display["hi_name"])
            self._set("editor_display_type", display_value)
            if self.editor_display_combo is not None:
                self.editor_display_combo.configure(values=display_values)
            vehicle_values, vehicle_value = self._vehicle_type_labels(
                vehicle[0], vehicle[1])
            self._set("editor_vehicle_type", vehicle_value)
            if self.editor_vehicle_combo is not None:
                self.editor_vehicle_combo.configure(values=vehicle_values)
            can_values, can_value = self._can_source_labels(can[0], can[1])
            self._set("editor_can_source", can_value)
            if self.editor_can_combo is not None:
                self.editor_can_combo.configure(values=can_values)
            self._set("editor_service_days_since", str(service["days_since"]))
            self._set("editor_service_km_since", str(service["km_since"]))
            self._set("editor_service_interval_days", str(service["interval_days"]))
            self._set("editor_service_min_km", str(service["min_km"]))
            self._set("editor_service_max_km", str(service["max_km"]))
            self._set("editor_service_threshold", str(service["threshold_km"]))
            preset = "Individual"
            if service["interval_days"] == 365 and service["min_km"] == 15000 and service["max_km"] == 15000:
                preset = "Fixed interval"
            elif service["interval_days"] == 730 and service["min_km"] == 15000 and service["max_km"] == 30000:
                preset = "Gasoline (Longlife)"
            elif service["interval_days"] == 730 and service["min_km"] == 15000 and service["max_km"] == 50000:
                preset = "Diesel (Longlife)"
            self._set("editor_service_preset", preset)
            self._set("editor_beep_hz", str(sounds["beep_hz"]))
            self._set("editor_gong_hz", str(sounds["gong_hz"]))
            self._set("editor_beep_vol", str(sounds["beep_volume"]))
            self._set("editor_gong_vol", str(sounds["gong_volume"]))
            self._set("editor_fuel_shift", f"{fuel['shift_liters']:.2f}")
            self._set("editor_refuel", f"{fuel['refuel_warning_liters']:.3f}")
            self._set("editor_coolant_warn1", str(cool["first_warning"]))
            self._set("editor_coolant_warn2", str(cool["second_warning"]))
            speed_scale_value = (
                f"{scaling['speed_scale']} km/h"
                if scaling["speed_scale"] is not None else "")
            tach_scale_value = (
                f"{scaling['tach_scale']} rpm"
                if scaling["tach_scale"] is not None else "")
            self._set("editor_speed_scale", speed_scale_value)
            self._set("editor_tach_scale", tach_scale_value)
            self._set_scale_choices(
                self.editor_speed_scale_combo, speed_scale_value,
                engine.SPEED_SCALE_OPTIONS, "km/h")
            self._set_scale_choices(
                self.editor_tach_scale_combo, tach_scale_value,
                engine.TACH_SCALE_OPTIONS, "rpm")
            self._set("editor_summary", info["summary"])
            self._set("editor_checksum_state",
                      f"{'OK' if ks[2] else 'MISMATCH'} (stored 0x{ks[0]:02X}, expected 0x{ks[1]:02X})")
            self._set("editor_immo_status",
                      f"{diag['status_low']} - {diag['status_name']}")
            self._set("editor_key_banks",
                      f"{diag['keys_bank1']} / {diag['keys_bank2']} non-empty")
            self._set("editor_loaded_from", os.path.basename(self.editor_path or ""))
            self._set("editor_service_due",
                      "yes" if ((service["max_km"] and service["km_since"] >= service["max_km"]) or
                                (service["interval_days"] and service["days_since"] >= service["interval_days"]))
                      else "no")
            self._bool("editor_speed_warning").set(sounds["speed_warning"])
            self._bool("editor_forgotten_light").set(sounds["forgotten_light_warning"])
            self._bool("editor_cruise").set(flags["cruise"]["on"])
            self._bool("editor_glow").set(flags["glow_plug"]["on"])
            self._bool("editor_speed_signal").set(flags["speed_signal_can"]["on"])
            self._bool("editor_auto_gear").set(flags["auto_gear"]["on"])
            self._bool("editor_brake_pedal").set(flags["brake_pedal_display"]["on"])
            self._bool("editor_outside_temp_can").set(flags["outside_temp_can"]["on"])
            self._bool("editor_door_status").set(flags["door_status_can"]["on"])
            self._bool("editor_navi_can").set(flags["navi_can"]["on"])
            if self.editor_mfa_combo is not None:
                mfa_ok = display["hi"] in (2, 4, 8)
                self.editor_mfa_combo.configure(state="readonly" if mfa_ok else "disabled")
            self.editor_initial = {name: self._get(name) for name in self.editor_text_fields}
            self.editor_initial.update({name: self._bool(name).get() for name in self.editor_bool_fields})
            self._editor_refresh_summary()
        finally:
            self.editor_loading = False

    def _editor_refresh_summary(self):
        if self.editor_data is None:
            return
        b, fam = self.editor_data, self.editor_family
        info = engine.decode_dump_info(b, fam)
        ks = engine.checksum_status(b, fam)
        scaling = engine.decode_scaling(b, fam)
        self._set("editor_summary", info["summary"])
        self._set("editor_checksum_state",
                  f"{'OK' if ks[2] else 'MISMATCH'} (stored 0x{ks[0]:02X}, expected 0x{ks[1]:02X})")
        speed_scale_value = (
            f"{scaling['speed_scale']} km/h"
            if scaling["speed_scale"] is not None else "")
        tach_scale_value = (
            f"{scaling['tach_scale']} rpm"
            if scaling["tach_scale"] is not None else "")
        self._set("editor_speed_scale", speed_scale_value)
        self._set("editor_tach_scale", tach_scale_value)
        self._set_scale_choices(
            self.editor_speed_scale_combo, speed_scale_value,
            engine.SPEED_SCALE_OPTIONS, "km/h")
        self._set_scale_choices(
            self.editor_tach_scale_combo, tach_scale_value,
            engine.TACH_SCALE_OPTIONS, "rpm")
        self._set("editor_state",
                  f"{fam} working copy{' (modified)' if self.editor_dirty else ''}")
        if hasattr(self, "editor_palette_mod_buttons"):
            self._refresh_editor_quick_availability()

    def _on_editor_service_preset(self, _event=None):
        preset = self._get("editor_service_preset")
        if preset == "Individual":
            return
        if preset == "Fixed interval":
            days, lo, hi = 365, 15000, 15000
        elif preset == "Gasoline (Longlife)":
            days, lo, hi = 730, 15000, 30000
        elif preset == "Diesel (Longlife)":
            days, lo, hi = 730, 15000, 50000
        else:
            return
        self._set("editor_service_interval_days", str(days))
        self._set("editor_service_min_km", str(lo))
        self._set("editor_service_max_km", str(hi))

    def _editor_int(self, name, label):
        raw = self._get(name).strip().replace(",", "")
        if not raw:
            raise UserError(f"{label} is required.")
        try:
            return int(raw, 16) if raw.lower().startswith("0x") else int(raw, 10)
        except ValueError:
            raise UserError(f"{label} must be a number, got {raw!r}")

    def _editor_float(self, name, label):
        raw = self._get(name).strip().replace(",", "")
        if not raw:
            raise UserError(f"{label} is required.")
        try:
            return float(raw)
        except ValueError:
            raise UserError(f"{label} must be a number, got {raw!r}")

    def _editor_apply_pending(self, quiet=False):
        if self.editor_data is None:
            raise UserError("Load a dump first.")
        data = bytearray(self.editor_data)
        fam = self.editor_family
        messages = []

        def changed(name):
            return self._get(name) != self.editor_initial.get(name)

        def bchanged(name):
            return self._bool(name).get() != self.editor_initial.get(name)

        if changed("editor_part"):
            messages.append(engine.set_part_number(
                data, fam, self._get("editor_part").strip().replace(" ", "")))
        if changed("editor_vin1"):
            messages.append(engine.set_vin1(data, fam, self._get("editor_vin1")))
        if changed("editor_vin2"):
            messages.append(engine.set_vin2(data, fam, self._get("editor_vin2")))
        if changed("editor_skc"):
            messages.append(engine.set_skc(data, fam, self._editor_int("editor_skc", "SKC")))
        if changed("editor_odometer"):
            messages.append(engine.set_odometer(
                data, fam, self._editor_int("editor_odometer", "Odometer")))
        if changed("editor_immo_id"):
            messages.append(engine.set_immo_id(data, fam, self._get("editor_immo_id")))
        if changed("editor_immo_key"):
            messages.append(engine.set_immo_key(data, fam, self._get("editor_immo_key")))
        if changed("editor_keycount"):
            messages.append(engine.set_keycount(
                data, fam, self._editor_int("editor_keycount", "Adapted-key count")))
        if changed("editor_coding"):
            messages.append(engine.set_soft_coding(data, fam, self._get("editor_coding")))
        if changed("editor_display_type"):
            messages.append(engine.mod_display_type(
                data, fam,
                f"0x{self._editor_choice_byte('editor_display_type', 'Display type'):02X}"))
        if changed("editor_mfa_lang"):
            display = engine.decode_display_type(data, fam)
            if display["hi"] in (2, 4, 8):
                raw = self._get("editor_mfa_lang").split(" ", 1)[0]
                try:
                    lang = int(raw, 10)
                except ValueError:
                    raise UserError("MFA language selection is invalid.")
                off, _ = engine.LAYOUTS[fam]["fields"]["mfa_language"]
                data[off] = lang & 0xFF
                messages.append(f"MFA language at 0x{off:03X}: {lang}")
            else:
                raise UserError("This display type does not have an MFA/FIS language.")
        if changed("editor_vehicle_type"):
            messages.append(engine.mod_vehicle_type(
                data, fam,
                f"0x{self._editor_choice_byte('editor_vehicle_type', 'Vehicle type'):02X}"))
        if changed("editor_can_source"):
            messages.append(engine.mod_can_source(
                data, fam,
                f"0x{self._editor_choice_byte('editor_can_source', 'CAN source'):02X}"))

        service_names = ("editor_service_days_since", "editor_service_km_since",
                         "editor_service_interval_days", "editor_service_min_km",
                         "editor_service_max_km", "editor_service_threshold")
        if any(changed(n) for n in service_names):
            messages.append(engine.set_service_interval(
                data, fam,
                interval_days=self._editor_int("editor_service_interval_days", "Service interval days"),
                min_km=self._editor_int("editor_service_min_km", "Service minimum"),
                max_km=self._editor_int("editor_service_max_km", "Service maximum"),
                threshold_km=self._editor_int("editor_service_threshold", "Service threshold"),
                days_since=self._editor_int("editor_service_days_since", "Days since service"),
                km_since=self._editor_int("editor_service_km_since", "Distance since service")))

        sound_names = ("editor_beep_hz", "editor_gong_hz",
                       "editor_beep_vol", "editor_gong_vol")
        if any(changed(n) for n in sound_names):
            messages.append(engine.set_warning_sounds(
                data, fam,
                self._editor_int("editor_beep_hz", "Beep frequency"),
                self._editor_int("editor_gong_hz", "Chime frequency"),
                self._editor_int("editor_beep_vol", "Beep volume"),
                self._editor_int("editor_gong_vol", "Chime volume")))
        if bchanged("editor_speed_warning"):
            messages.append(engine.set_mod_flag(
                data, fam, "speed_warning", self._bool("editor_speed_warning").get()))
        if bchanged("editor_forgotten_light"):
            messages.append(engine.set_mod_flag(
                data, fam, "forgotten_light_warning",
                self._bool("editor_forgotten_light").get()))

        if changed("editor_fuel_shift") or changed("editor_refuel"):
            shift_liters = self._editor_float("editor_fuel_shift", "Fuel curve shift")
            raw_shift = int(round(128 + shift_liters * 4.0))
            if not 0 <= raw_shift <= 255:
                raise UserError("Fuel curve shift must be within -32.00 .. +31.75 L.")
            messages.append(engine.set_fuel_settings(
                data, fam, shift_raw=raw_shift,
                refuel_liters=self._editor_float("editor_refuel", "Refuel warning")))
        if changed("editor_coolant_warn1") or changed("editor_coolant_warn2"):
            messages.append(engine.set_coolant_thresholds(
                data, fam,
                first_warning=self._editor_int("editor_coolant_warn1", "Coolant 1st warning"),
                second_warning=self._editor_int("editor_coolant_warn2", "Coolant 2nd warning")))

        flag_vars = [
            ("editor_cruise", "cruise"),
            ("editor_glow", "glow_plug"),
            ("editor_speed_signal", "speed_signal_can"),
            ("editor_auto_gear", "auto_gear"),
            ("editor_brake_pedal", "brake_pedal_display"),
            ("editor_outside_temp_can", "outside_temp_can"),
            ("editor_navi_can", "navi_can"),
        ]
        for var, flag in flag_vars:
            if bchanged(var):
                messages.append(engine.set_mod_flag(data, fam, flag, self._bool(var).get()))
        if bchanged("editor_door_status"):
            messages.append(engine.set_door_status_can(
                data, fam, self._bool("editor_door_status").get()))

        if not messages:
            if not quiet:
                self._set_status("No changes to apply.", DIM)
            return False
        old_cs, new_cs = engine.fix_checksum(data, fam)
        messages.append(f"K-value/speedo checksum 0x{old_cs:02X} -> 0x{new_cs:02X}")
        self.editor_data = data
        self.editor_dirty = True
        self._editor_populate()
        for message in messages:
            self._append_text(message + "\n", "ok")
        self._set_status(f"Applied {len(messages) - 1} change(s) to the working copy.", OK)
        return True

    def _editor_has_pending_edits(self):
        if not self.editor_initial:
            return False
        for name in getattr(self, "editor_text_fields", []):
            if self._get(name) != self.editor_initial.get(name):
                return True
        for name in getattr(self, "editor_bool_fields", []):
            if self._bool(name).get() != self.editor_initial.get(name):
                return True
        return False

    def _apply_editor_mod(self, modstr):
        if self.editor_data is None:
            raise UserError("Load a dump first.")
        fields_applied = self._editor_apply_pending(quiet=True)
        before = bytes(self.editor_data)
        family = self.editor_family
        trial = bytearray(self.editor_data)
        message = engine.apply_one_mod(trial, family, modstr)
        old_cs, new_cs = engine.fix_checksum(trial, family)
        mod_changed = trial != before
        if mod_changed:
            self.editor_data = trial
            self.editor_dirty = True
            self._editor_populate()
        if not fields_applied and not mod_changed:
            self._set_status(f"{modstr}: no change to the working copy.", DIM)
            self._append_text(f"{modstr}: {message}\n", "dim")
            return False
        if mod_changed:
            self._append_text(f"{message}\n", "ok")
            self._append_text(
                f"K-value/speedo checksum 0x{old_cs:02X} -> 0x{new_cs:02X}\n",
                "dim")
        self._set_status(f"Applied {modstr} to the working copy.", OK)
        return True

    def _on_editor_quick_mod(self, name):
        meta = engine.MODS.get(name)
        if not meta:
            return
        if self.editor_data is None:
            self._handle_error(UserError("Load a dump first."))
            return
        arg = meta.get("arg", "none")
        if arg != "none":
            modstr = self._prompt_mod(
                name, data=self.editor_data, fam=self.editor_family,
                apply_mode=True)
            if modstr is None:
                return
        else:
            modstr = name
            if name == "new_mode":
                message = ("Set this cluster to status 04 'New mode'?\n\n"
                           "This will set the odometer to 0 km and clear the stored "
                           "adaptation data: key slots/count, VIN, WFS ID/key, "
                           "immobilizer ID and SKC. It also sets mode bytes "
                           "0x000-0x01E and status 04.\n\n"
                           "This cannot be undone without a backup. Continue?")
                if self._editor_has_pending_edits():
                    message += ("\n\nUnapplied Editor field edits will be applied "
                                "first.")
                if not messagebox.askyesno(
                        "Set New mode (status 4)", message, parent=self.root,
                        icon="warning"):
                    return
            else:
                is_patch = (meta.get("source") == "patch" or
                            name in ("needle_sweep", "full_sweep", "led_sweep",
                                     "full_sweep_501"))
                message = (f"Apply this mod to the Editor working copy?\n\n"
                           f"{name}\n\n{meta.get('help', '')}")
                if self._editor_has_pending_edits():
                    message += ("\n\nUnapplied Editor field edits will be applied "
                                "first.")
                if not messagebox.askyesno(
                        "Apply mod", message, parent=self.root,
                        icon="warning" if is_patch else "question"):
                    return
        try:
            self._apply_editor_mod(modstr)
        except (UserError, engine.ClusterError, ValueError, OSError) as exc:
            self._handle_error(exc)

    def _on_editor_apply(self):
        try:
            self._editor_apply_pending()
        except (UserError, engine.ClusterError, ValueError, OSError) as exc:
            self._handle_error(exc)

    def _on_editor_save(self):
        try:
            if self.editor_data is None:
                raise UserError("Load a dump first.")
            self._editor_apply_pending(quiet=True)
            out = filedialog.asksaveasfilename(
                parent=self.root, title="Save edited EEPROM copy",
                defaultextension=".bin", filetypes=DUMP_TYPES,
                initialfile=(os.path.splitext(os.path.basename(self.editor_path or "edited"))[0]
                             + "_edited.bin"))
            if not out:
                return
            if self.editor_path and os.path.normcase(os.path.abspath(out)) == os.path.normcase(
                    os.path.abspath(self.editor_path)):
                raise UserError("Output must be different from the source dump.")
            engine.save_dump(out, bytes(self.editor_data))
            self._set_status(f"Saved edited copy: {out}", OK)
            self._append_text(f"Saved edited copy: {out}\n", "ok")
        except (UserError, engine.ClusterError, ValueError, OSError) as exc:
            self._handle_error(exc)

    def _on_editor_hex(self):
        if self.editor_data is None:
            self._handle_error(UserError("Load a dump first."))
            return
        HexWindow(self.root, self.editor_path or "working copy", bytes(self.editor_data))

    def _on_editor_service_reset(self):
        try:
            if self.editor_data is None:
                raise UserError("Load a dump first.")
            if not messagebox.askyesno("Service reset",
                                       "Clear days/km since service and the six service "
                                       "counter bytes? Interval, minimum, maximum and "
                                       "threshold are not changed."):
                return
            data = bytearray(self.editor_data)
            self._append_text(engine.service_reset(data, self.editor_family) + "\n", "ok")
            engine.fix_checksum(data, self.editor_family)
            self.editor_data = data
            self.editor_dirty = True
            self._editor_populate()
            self._set_status("Service counters reset in the working copy.", OK)
        except (UserError, engine.ClusterError, ValueError, OSError) as exc:
            self._handle_error(exc)

    def _editor_apply_curve(self, kind, xvals, yvals):
        if self.editor_data is None:
            raise UserError("Load a dump first.")
        data = bytearray(self.editor_data)
        fam = self.editor_family
        if kind == "speed":
            engine.set_speed_curve(data, fam, xvals, yvals)
        elif kind == "rpm":
            engine.set_rpm_curve(data, fam, xvals, yvals)
        elif kind == "fuel":
            engine.set_fuel_curve(data, fam, xvals, yvals)
        elif kind == "coolant":
            engine.set_coolant_curve(data, fam, xvals, yvals)
        else:
            raise UserError("Unknown curve type.")
        engine.fix_checksum(data, fam)
        self.editor_data = data
        self.editor_dirty = True
        self._editor_refresh_summary()
        self._set_status(f"Curve applied to the working copy ({kind}).", OK)

    def _editor_curve(self, kind, title, x_label, y_label, xvals, yvals, xfmt, yfmt):
        if self.editor_data is None:
            self._handle_error(UserError("Load a dump first."))
            return
        CurveWindow(self.root, title, x_label, y_label, xvals, yvals,
                    xfmt, yfmt,
                    lambda xs, ys: self._editor_apply_curve(kind, xs, ys))

    def _on_editor_curve_speed(self):
        if self.editor_data is None:
            self._handle_error(UserError("Load a dump first."))
            return
        c = engine.decode_speed_curve(self.editor_data, self.editor_family)
        self._editor_curve("speed", "Speed characteristic curve",
                           "Speed (km/h)", "Stepper position",
                           c["kmh"], c["steps"], "{:.2f}", "{:.0f}")

    def _on_editor_curve_rpm(self):
        if self.editor_data is None:
            self._handle_error(UserError("Load a dump first."))
            return
        c = engine.decode_rpm_curve(self.editor_data, self.editor_family)
        self._editor_curve("rpm", "RPM characteristic curve",
                           "RPM", "Stepper position",
                           c["rpm"], c["steps"], "{:.0f}", "{:.0f}")

    def _on_editor_curve_fuel(self):
        if self.editor_data is None:
            self._handle_error(UserError("Load a dump first."))
            return
        c = engine.decode_fuel_gauge(self.editor_data, self.editor_family)
        self._editor_curve("fuel", "Fuel gauge characteristic curve",
                           "Fuel volume (L)", "Stepper position",
                           c["volumes"], c["positions"], "{:.3f}", "{:.0f}")

    def _on_editor_curve_coolant(self):
        if self.editor_data is None:
            self._handle_error(UserError("Load a dump first."))
            return
        c = engine.decode_coolant_gauge(self.editor_data, self.editor_family)
        self._editor_curve("coolant", "Coolant characteristic curve",
                           "Temperature (C)", "Stepper position",
                           c["temperatures"], c["positions"], "{:.3f}", "{:.0f}")

    def _build_identify_tab(self):
        tab = self._new_tab("Text output")
        self._path_row(tab, 0, "Dump file", self._var("identify_in"),
                       "open", "Select a cluster EEPROM dump", DUMP_TYPES)
        self._hint(tab, 1,
                   "Decodes the EEPROM: family, immo fields, checksum, patch "
                   "block, display/immo fields and soft coding.")
        self._button_row(tab, 2, [
            ("Identify", self._on_identify, True),
            ("Show available mods", self._on_show_mods, False),
        ])
        self._hint(tab, 3,
                   "The console build accepts the same commands.")
        self.info_notebook = ttk.Notebook(tab)
        self.info_notebook.grid(row=4, column=0, columnspan=3, sticky="nsew",
                                pady=(14, 0))
        tab.grid_rowconfigure(4, weight=1)
        self.info_mods_tab = ttk.Frame(self.info_notebook, padding=(10, 8))
        self.info_notebook.add(self.info_mods_tab, text="Available mods")
        mods_bar = ttk.Frame(self.info_mods_tab)
        mods_bar.pack(fill="x", pady=(0, 6))
        ttk.Button(mods_bar, text="Copy", command=self._copy_mods_text,
                   style="Small.TButton").pack(side="right")
        mods_box = ttk.Frame(self.info_mods_tab)
        mods_box.pack(fill="both", expand=True)
        mods_box.grid_columnconfigure(0, weight=1)
        mods_box.grid_rowconfigure(0, weight=1)
        self.mods_text = tk.Text(
            mods_box, wrap="word", state="disabled", bg=OUT_BG, fg=FG,
            insertbackground=FG, relief="flat", borderwidth=0,
            highlightthickness=0, padx=10, pady=8, font=("Consolas", 10))
        self.mods_text.grid(row=0, column=0, sticky="nsew")
        mscroll = ttk.Scrollbar(mods_box, orient="vertical",
                                command=self.mods_text.yview,
                                style="Vertical.TScrollbar")
        mscroll.grid(row=0, column=1, sticky="ns")
        self.mods_text.configure(yscrollcommand=mscroll.set)
        self.info_output_tab = ttk.Frame(self.info_notebook, padding=(10, 8))
        self.info_notebook.add(self.info_output_tab, text="Output")
        out_bar = ttk.Frame(self.info_output_tab)
        out_bar.pack(fill="x", pady=(0, 6))
        out_btns = ttk.Frame(out_bar)
        out_btns.pack(side="right")
        for text, cmd in (("Copy", self._copy_output),
                          ("Save", self._save_output),
                          ("Clear", self._clear_output)):
            ttk.Button(out_btns, text=text, command=cmd,
                       style="Small.TButton").pack(side="left", padx=(6, 0))
        out_box = ttk.Frame(self.info_output_tab)
        out_box.pack(fill="both", expand=True)
        out_box.grid_columnconfigure(0, weight=1)
        out_box.grid_rowconfigure(0, weight=1)
        self.local_output = tk.Text(
            out_box, wrap="word", state="disabled", bg=OUT_BG, fg=FG,
            insertbackground=FG, relief="flat", borderwidth=0,
            highlightthickness=0, padx=10, pady=8, font=("Consolas", 10))
        self.local_output.grid(row=0, column=0, sticky="nsew")
        oscroll = ttk.Scrollbar(out_box, orient="vertical",
                                command=self.local_output.yview,
                                style="Vertical.TScrollbar")
        oscroll.grid(row=0, column=1, sticky="ns")
        self.local_output.configure(yscrollcommand=oscroll.set)
        self.local_output.tag_configure("normal", foreground=FG)
        self.local_output.tag_configure("dim", foreground=DIM)
        self.local_output.tag_configure("head", foreground=ACCENT)
        self.local_output.tag_configure("error", foreground=ERROR)
        self.local_output.tag_configure("warn", foreground=WARN)
        self.local_output.tag_configure("ok", foreground=OK)
        self.info_notebook.select(self.info_output_tab)
        self._set_mods_text(
            "Click Show available mods to list every supported mod here.")

    def _set_mods_text(self, text):
        self.mods_text.configure(state="normal")
        self.mods_text.delete("1.0", "end")
        self.mods_text.insert("end", text)
        self.mods_text.see("1.0")
        self.mods_text.configure(state="disabled")

    def _copy_mods_text(self):
        text = self.mods_text.get("1.0", "end-1c")
        if not text.strip():
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self._set_status("Available mods copied to clipboard.", OK)

    def _build_apply_tab(self):
        tab = self._new_tab("Apply mods")
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_columnconfigure(1, weight=0)
        left = ttk.Frame(tab)
        left.grid(row=0, column=0, sticky="nsew")
        left.grid_columnconfigure(1, weight=1)
        right = ttk.Frame(tab)
        right.grid(row=0, column=1, sticky="nsew", padx=(16, 0))
        self._path_row(left, 0, "Input dump", self._var("apply_in"),
                       "open", "Select the source EEPROM", DUMP_TYPES)
        self._path_row(left, 1, "Output dump", self._var("apply_out"),
                       "save", "Save the modified EEPROM", OUT_TYPES)
        ttk.Label(left, text="Selected mods", style="Field.TLabel").grid(
            row=2, column=0, sticky="nw", padx=(0, 10), pady=5)
        mod_box = ttk.Frame(left)
        mod_box.grid(row=2, column=1, columnspan=2, sticky="ew", pady=5)
        mod_box.grid_columnconfigure(0, weight=1)
        self.mod_list = tk.Listbox(
            mod_box, height=5, selectmode=tk.EXTENDED, exportselection=False,
            bg=ENTRY, fg=FG, selectbackground=ACCENT_DARK,
            selectforeground=ACCENT, highlightthickness=1,
            highlightbackground=BORDER, highlightcolor=ACCENT,
            relief="flat", borderwidth=0, activestyle="none",
            font=("Segoe UI", 10))
        self.mod_list.grid(row=0, column=0, sticky="ew")
        mscroll = ttk.Scrollbar(mod_box, orient="vertical",
                                command=self.mod_list.yview,
                                style="Vertical.TScrollbar")
        mscroll.grid(row=0, column=1, sticky="ns")
        self.mod_list.configure(yscrollcommand=mscroll.set)
        self.mod_list.bind("<Double-Button-1>", self._on_edit_selected_mod)
        mod_buttons = ttk.Frame(mod_box)
        mod_buttons.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        for text, cmd in (
                ("Edit selected", self._on_edit_selected_mod),
                ("Remove selected", self._on_remove_selected_mods),
                ("Undo last", self._on_undo_last_mod),
                ("Clear all", self._on_clear_mods),
                ("Add custom...", self._on_add_custom_mod)):
            ttk.Button(mod_buttons, text=text, command=cmd,
                       style="Small.TButton").pack(side="left", padx=(0, 6))
        self._mod_trace = self._var("apply_mods").trace_add(
            "write", self._on_apply_mods_changed)
        self._refresh_mod_list()
        self._hint(left, 3,
                   "Click a palette button on the right to add or update a mod. "
                   "Double-click a row to edit it; use Add custom for a manual "
                   "mod string.")
        self._entry_row(left, 4, "Set byte", self._var("apply_setbytes"))
        self._hint(left, 5,
                   "Optional ADDR=VALUE values, for example 0x21B=0xE8. "
                   "Separate multiple edits with commas.")
        ttk.Checkbutton(left,
                        text="Recalculate the K-value/speedo checksum after edits",
                        variable=self._bool("apply_fix", True),
                        style="TCheckbutton").grid(
            row=6, column=1, columnspan=2, sticky="w", pady=(4, 2))
        self._button_row(left, 7, [("Preview changes", self._on_preview, False),
                                   ("Apply mods", self._on_apply, True)])
        self._hint(left, 8,
                   "Preview writes nothing. Apply writes a new dump; the input "
                   "file is never modified. See Show available mods for every "
                   "option.")

        ttk.Label(right, text="Quick mods", style="Field.TLabel").pack(anchor="w")
        ttk.Label(right,
                  textvariable=self._var("palette_detection",
                                         "Detected: no input dump"),
                  style="Hint.TLabel", wraplength=340, justify="left").pack(
            anchor="w", pady=(2, 6))
        self.palette_reason_label = tk.Label(
            right, textvariable=self._var("palette_unavailable", ""),
            bg=BG, fg=WARN, wraplength=340, justify="left", anchor="w",
            font=("Segoe UI", 9))
        self.mod_palette_canvas = tk.Canvas(right, bg=BG, highlightthickness=0,
                                            borderwidth=0, bd=0, width=360,
                                            height=360)
        self.mod_palette_canvas.pack(side="left", fill="y")
        pscroll = ttk.Scrollbar(right, orient="vertical",
                                command=self.mod_palette_canvas.yview,
                                style="Vertical.TScrollbar")
        pscroll.pack(side="left", fill="y")
        self.mod_palette_canvas.configure(yscrollcommand=pscroll.set)
        self.mod_palette_inner = ttk.Frame(self.mod_palette_canvas)
        self.mod_palette_inner.grid_columnconfigure(0, weight=1, uniform="mp")
        self.mod_palette_inner.grid_columnconfigure(1, weight=1, uniform="mp")
        self.mod_palette_window = self.mod_palette_canvas.create_window(
            (0, 0), window=self.mod_palette_inner, anchor="nw")
        self.mod_palette_inner.bind("<Configure>", self._palette_inner_configure)
        self.mod_palette_canvas.bind("<Configure>", self._palette_canvas_configure)
        self.mod_palette_canvas.bind("<MouseWheel>", self._palette_mousewheel)
        self._build_mod_palette()
        self._apply_in_trace = self._var("apply_in").trace_add(
            "write", self._on_apply_in_changed)
        self._refresh_mod_palette_availability()
        if EDITOR_ONLY:
            self.notebook.forget(tab)

    def _populate_palette(self, parent, mod_buttons, sweep_buttons, on_click):
        row = 0
        for category, names in MOD_PALETTE:
            ttk.Label(parent, text=category, style="Section.TLabel").grid(
                row=row, column=0, columnspan=2, sticky="w", pady=(8, 2))
            row += 1
            if names and names[0] == "__SWEEPS__":
                row = self._populate_sweep_palette_row(
                    parent, row, sweep_buttons, on_click)
                continue
            col = 0
            for name in names:
                if name not in engine.MODS:
                    continue
                label = MOD_BUTTON_LABELS.get(
                    name, name.replace("_", " ").capitalize())
                btn = ttk.Button(parent, text=label,
                                 command=lambda n=name, cb=on_click: cb(n),
                                 style="Small.TButton")
                btn.grid(row=row, column=col, sticky="ew", padx=(0, 4), pady=1)
                mod_buttons[name] = btn
                col += 1
                if col == 2:
                    col = 0
                    row += 1
            if col:
                row += 1
        return row

    def _populate_sweep_palette_row(self, parent, row, target, on_click):
        sweeps = (("needle_sweep", "Needle sweep"),
                  ("full_sweep", "LED FullSweep"),
                  ("led_sweep", "LED sweep"))
        for index, (name, label) in enumerate(sweeps):
            btn = ttk.Button(parent, text=label,
                             command=lambda n=name, cb=on_click: cb(n),
                             style="Small.TButton")
            btn.grid(row=row + index // 2, column=index % 2,
                     sticky="ew", padx=(0, 4), pady=1)
            target[name] = btn
        return row + (len(sweeps) + 1) // 2

    def _build_mod_palette(self):
        self.palette_mod_buttons = {}
        self.sweep_buttons = {}
        self._populate_palette(
            self.mod_palette_inner, self.palette_mod_buttons, self.sweep_buttons,
            self._on_palette_mod)
        self._bind_palette_wheel(self.mod_palette_inner)

    def _palette_inner_configure(self, _event=None):
        if self.mod_palette_canvas is not None:
            self.mod_palette_canvas.configure(
                scrollregion=self.mod_palette_canvas.bbox("all"))

    def _palette_canvas_configure(self, event):
        if self.mod_palette_canvas is not None:
            self.mod_palette_canvas.itemconfigure(self.mod_palette_window,
                                                  width=event.width)

    def _palette_mousewheel(self, event):
        if self.mod_palette_canvas is not None:
            self.mod_palette_canvas.yview_scroll(int(-event.delta / 120), "units")

    def _bind_palette_wheel(self, widget):
        widget.bind("<MouseWheel>", self._palette_mousewheel)
        for child in widget.winfo_children():
            self._bind_palette_wheel(child)

    def _on_apply_in_changed(self, *_args):
        if self.palette_refresh_job is not None:
            try:
                self.root.after_cancel(self.palette_refresh_job)
            except tk.TclError:
                pass
        self.palette_refresh_job = self.root.after(
            180, self._run_palette_refresh)

    def _run_palette_refresh(self):
        self.palette_refresh_job = None
        self._refresh_mod_palette_availability()

    def _palette_status(self, data, fam):
        availability = engine.sweep_availability(data, fam)
        rom = availability.get("rom_id") or "?"
        if (availability.get("standard") or availability.get("led") or
                availability.get("fullsweep")):
            available = []
            if availability.get("standard"):
                available.append("Needle sweep")
            if availability.get("fullsweep"):
                available.append("LED FullSweep")
            if availability.get("led"):
                available.append("LED sweep")
            detection = (f"Detected: {fam} / ROM {rom} - sweep patches: " +
                         ", ".join(available))
        else:
            reason = (availability.get("standard_reason") or
                      availability.get("led_reason") or
                      availability.get("fullsweep_reason") or
                      "no matching sweep block")
            detection = f"Detected: {fam} / ROM {rom} - no sweep patch ({reason})"
        return availability, detection

    def _palette_unavailable_text(self, unavailable):
        if not unavailable:
            return ""
        parts = []
        for name, reason in unavailable[:3]:
            label = MOD_BUTTON_LABELS.get(
                name, name.replace("_", " ").capitalize())
            reason = self._short_mod_reason(name, reason)
            parts.append(f"{label} - {reason}")
        if len(unavailable) > 3:
            parts.append(f"and {len(unavailable) - 3} more")
        return "Unavailable on this dump: " + "; ".join(parts)

    def _disable_palette_maps(self, mod_maps, sweep_maps):
        for buttons in sweep_maps:
            for btn in buttons.values():
                btn.configure(state="disabled")
        for buttons in mod_maps:
            for btn in buttons.values():
                btn.configure(state="disabled")

    def _apply_palette_states(self, data, fam, mod_maps, sweep_maps,
                              availability):
        for button_map in sweep_maps:
            for name, state in (
                    ("needle_sweep", "standard"),
                    ("full_sweep", "fullsweep"),
                    ("led_sweep", "led")):
                btn = button_map.get(name)
                if btn is not None:
                    btn.configure(state="normal" if availability.get(state)
                                  else "disabled")
        all_buttons = {}
        for button_map in mod_maps:
            for name, btn in button_map.items():
                all_buttons.setdefault(name, []).append(btn)
        unavailable = []
        for name, buttons in all_buttons.items():
            if not engine.mod_family_supported(name, fam):
                reason = "VWK503 only" if fam == "VWK501" else "VWK501 only"
            else:
                meta = engine.MODS.get(name, {})
                arg = meta.get("arg", "none")
                candidates = self._mod_test_values(name, arg)
                probe = engine.probe_mod_values(data, fam, name, candidates)
                ok = bool(probe.get("available"))
                if not ok and name in MOD_ACTION_NAMES and probe.get("results"):
                    ok = True
                if ok:
                    for btn in buttons:
                        btn.configure(state="normal")
                    continue
                reason = probe.get("reason") or "not supported on this dump"
            for btn in buttons:
                btn.configure(state="disabled")
            unavailable.append((name, reason))
        return unavailable

    def _refresh_mod_palette_availability(self):
        sweep_maps = [self.sweep_buttons] if getattr(self, "sweep_buttons", None) else []
        mod_maps = [self.palette_mod_buttons] if getattr(self, "palette_mod_buttons", None) else []
        if not sweep_maps and not mod_maps:
            return
        self._disable_palette_maps(mod_maps, sweep_maps)
        self._set("palette_unavailable", "")
        self.palette_reason_label.pack_forget()
        path = self._get("apply_in").strip()
        if not path:
            self._set("palette_detection",
                      "Detected: no input dump. Palette is disabled.")
            return
        if not os.path.isfile(path):
            self._set("palette_detection",
                      "Detected: input dump not found. Palette is disabled.")
            return
        try:
            data = engine.load_dump(path)
            fam = engine.detect_family(data)
        except (OSError, engine.ClusterError, ValueError) as exc:
            self._set("palette_detection",
                      f"Detected: unreadable input ({exc}). Palette is disabled.")
            return
        availability, detection = self._palette_status(data, fam)
        self._set("palette_detection", detection)
        unavailable = self._apply_palette_states(
            data, fam, mod_maps, sweep_maps, availability)
        if unavailable:
            self._set("palette_unavailable",
                      self._palette_unavailable_text(unavailable))
            self.palette_reason_label.pack(anchor="w", pady=(0, 6),
                                           before=self.mod_palette_canvas)

    def _refresh_editor_quick_availability(self):
        mod_maps = ([self.editor_palette_mod_buttons]
                    if getattr(self, "editor_palette_mod_buttons", None) else [])
        sweep_maps = ([self.editor_sweep_buttons]
                      if getattr(self, "editor_sweep_buttons", None) else [])
        if not sweep_maps and not mod_maps:
            return
        self._disable_palette_maps(mod_maps, sweep_maps)
        self._set("editor_quick_unavailable", "")
        if self.editor_data is None:
            self._set("editor_quick_detection",
                      "Editor working copy: no dump loaded. "
                      "Select a dump to load it.")
            return
        data = self.editor_data
        fam = self.editor_family
        availability, detection = self._palette_status(data, fam)
        self._set("editor_quick_detection", detection)
        unavailable = self._apply_palette_states(
            data, fam, mod_maps, sweep_maps, availability)
        self._set("editor_quick_unavailable",
                  self._palette_unavailable_text(unavailable))

    @staticmethod
    def _short_mod_reason(name, reason):
        text = " ".join(str(reason).split())
        if name == "passat_cluster_in_golf" and "no test value changes" in text:
            return "already 0x63"
        if text in ("VWK503 only", "VWK501 only"):
            return text
        if name == "welcome":
            return "full-FIS only"
        if name == "mfa_language":
            return "needs MFA/clock, half-FIS or full-FIS"
        if name == "mfa_brightness":
            return "needs the supported MFA brightness field"
        for separator in (". ", "; "):
            if separator in text:
                text = text.split(separator, 1)[0]
                break
        if len(text) > 95:
            text = text[:92] + "..."
        return text

    def _mod_test_values(self, name, arg):
        if name in MOD_TEST_VALUES:
            return list(MOD_TEST_VALUES[name])
        if name in MOD_ACTION_NAMES or arg == "none":
            return [None]
        if arg == "on|off":
            return ["on", "off"]
        if name in MOD_CHOICES:
            values = [v for _label, v in MOD_CHOICES[name]]
            if name == "mfa_brightness":
                values = [v for v in values if v != "0"]
            return values
        return [MOD_DEFAULTS.get(name, "")]

    def _sync_apply_paths(self, path, previous_editor=None):
        current_in = self._get("apply_in").strip()
        same_previous = bool(
            previous_editor and current_in and
            os.path.normcase(os.path.abspath(current_in)) ==
            os.path.normcase(os.path.abspath(previous_editor)))
        if not current_in or same_previous:
            self._set("apply_in", path)
        current_out = self._get("apply_out").strip()
        previous_out = (os.path.splitext(previous_editor)[0] + "_edited.bin"
                        if previous_editor else None)
        same_previous_out = bool(
            previous_out and current_out and
            os.path.normcase(os.path.abspath(current_out)) ==
            os.path.normcase(os.path.abspath(previous_out)))
        if not current_out or same_previous_out:
            self._set("apply_out", os.path.splitext(path)[0] + "_edited.bin")
        self._on_apply_in_changed()

    def _mod_entries(self):
        return self._split(self._get("apply_mods"))

    def _set_mod_entries(self, entries):
        self._set("apply_mods", ", ".join(entries))

    def _format_mod_entry(self, entry):
        name, sep, value = entry.partition("=")
        name = name.strip()
        title = MOD_BUTTON_LABELS.get(
            name, name.replace("_", " ").capitalize())
        if sep:
            return f"{title}  =  {value.strip()}"
        return title

    def _mod_lists(self):
        return [widget for widget in
                (getattr(self, "mod_list", None),
                 getattr(self, "editor_mod_list", None))
                if widget is not None]

    def _refresh_mod_list(self):
        entries = self._mod_entries()
        for widget in self._mod_lists():
            try:
                widget.delete(0, tk.END)
                for entry in entries:
                    widget.insert(tk.END, self._format_mod_entry(entry))
            except tk.TclError:
                pass

    def _on_apply_mods_changed(self, *_args):
        self._refresh_mod_list()

    def _selected_mod_indexes(self, listbox=None):
        widget = listbox if listbox is not None else getattr(self, "mod_list", None)
        if widget is None:
            return []
        try:
            return list(widget.curselection())
        except tk.TclError:
            return []

    def _set_mod_text(self, modstr):
        name = modstr.split("=", 1)[0].strip().lower()
        entries = self._mod_entries()
        out = []
        placed = False
        for entry in entries:
            key = entry.split("=", 1)[0].strip().lower()
            if key == name:
                if not placed:
                    out.append(modstr)
                    placed = True
            else:
                out.append(entry)
        if not placed:
            out.append(modstr)
        self._set_mod_entries(out)

    def _select_mod_by_name(self, name):
        for widget in self._mod_lists():
            try:
                for index, entry in enumerate(self._mod_entries()):
                    key = entry.split("=", 1)[0].strip().lower()
                    if key == name.lower():
                        widget.selection_clear(0, tk.END)
                        widget.selection_set(index)
                        widget.see(index)
                        break
            except tk.TclError:
                pass

    def _announce_mod(self, modstr):
        self._set_status(f"Mod selected: {modstr}", OK)
        self._append_text(f"Mod selected: {modstr}\n", "dim")

    def _on_remove_selected_mods(self, listbox=None):
        indexes = self._selected_mod_indexes(listbox)
        if not indexes:
            self._set_status("Select one or more selected mods to remove.", WARN)
            return
        entries = self._mod_entries()
        remove = set(indexes)
        entries = [entry for i, entry in enumerate(entries) if i not in remove]
        self._set_mod_entries(entries)
        self._set_status(f"Removed {len(indexes)} selected mod(s).", OK)

    def _on_undo_last_mod(self):
        entries = self._mod_entries()
        if not entries:
            self._set_status("No selected mods to undo.", WARN)
            return
        entries.pop()
        self._set_mod_entries(entries)
        self._set_status("Removed the last selected mod.", OK)

    def _on_clear_mods(self):
        self._set_mod_entries([])
        self._set_status("All selected mods cleared.", OK)

    def _on_add_custom_mod(self):
        dlg = CustomModDialog(self.root, "Add custom mod")
        self.root.wait_window(dlg)
        if dlg.result is None:
            return
        modstr = dlg.result.strip()
        self._set_mod_text(modstr)
        self._select_mod_by_name(modstr.split("=", 1)[0].strip())
        self._announce_mod(modstr)

    def _on_edit_selected_mod(self, event=None, listbox=None):
        if listbox is None:
            listbox = getattr(event, "widget", None)
        indexes = self._selected_mod_indexes(listbox)
        if len(indexes) != 1:
            self._set_status("Select exactly one mod to edit.", WARN)
            return
        entries = self._mod_entries()
        if indexes[0] >= len(entries):
            return
        entry = entries[indexes[0]]
        name, sep, value = entry.partition("=")
        name = name.strip().lower()
        meta = engine.MODS.get(name)
        if meta is None:
            dlg = CustomModDialog(self.root, "Edit custom mod", entry)
            self.root.wait_window(dlg)
            if dlg.result is None:
                return
            modstr = dlg.result.strip()
            self._set_mod_text(modstr)
            self._select_mod_by_name(modstr.split("=", 1)[0].strip())
            self._announce_mod(modstr)
            return
        arg = meta.get("arg", "none")
        if arg == "none":
            self._set_status(
                "That action has no value to edit. Remove it and click the "
                "palette button again, or use Add custom.", WARN)
            return
        modstr = self._prompt_mod(name, default=value if sep else None)
        if modstr is None:
            return
        self._set_mod_text(modstr)
        self._select_mod_by_name(name)
        self._announce_mod(modstr)

    def _palette_default(self, name, data=None, fam=None):
        default = MOD_DEFAULTS.get(name, "")
        if data is None:
            path = self._get("apply_in").strip()
            if not path or not os.path.isfile(path):
                return default
            try:
                b = engine.load_dump(path)
            except (OSError, engine.ClusterError, ValueError):
                return default
            if fam is None:
                fam = engine.detect_family(b)
        else:
            b = data
            if fam is None:
                fam = engine.detect_family(b)
        try:
            flags = engine.decode_feature_flags(b, fam)
            mod_flags = engine.decode_mod_flags(b, fam)
            if name in ON_OFF_MODS:
                values = {
                    "welcome": flags["welcome"]["enabled"],
                    "dte": flags["distance_to_empty"]["on"],
                    "avg_fuel": flags["avg_fuel_15_5"]["on"],
                    "g266": not flags["g266"]["disabled"],
                    "multiwheel": flags["multiwheel_can"]["on"],
                    "rear_door": flags["rear_door_warning"]["on"],
                    "cruise": mod_flags["cruise"]["on"],
                    "blackice": not flags["blackice_warning"]["disabled"],
                    "gong_manner": flags["gong_manner"]["on"],
                    "current_mileage": bool(flags["current_mileage"] and
                                            flags["current_mileage"]["on"]),
                    "speed_warning": mod_flags["speed_warning"]["on"],
                    "forgotten_light_warning":
                        mod_flags["forgotten_light_warning"]["on"],
                    "glow_plug": mod_flags["glow_plug"]["on"],
                    "auto_gear": mod_flags["auto_gear"]["on"],
                    "navi_can": mod_flags["navi_can"]["on"],
                    "outside_temp_can": mod_flags["outside_temp_can"]["on"],
                    "speed_signal_can": mod_flags["speed_signal_can"]["on"],
                    "brake_pedal_display": mod_flags["brake_pedal_display"]["on"],
                    "door_status_can": mod_flags["door_status_can"]["on"],
                }
                if name == "current_mileage" and flags["current_mileage"] is None:
                    return default
                return "on" if values.get(name) else "off"
            if name == "clock":
                off, mask = engine.LAYOUTS[fam]["clock_enable"]
                return "off" if b[off] & mask else "on"
            if name == "seat_belt":
                label = engine.decode_seat_belt(b, fam)
                return {"US style": "us", "Euro-NCAP": "euro"}.get(label, "basic")
            if name == "display_type":
                raw = b[engine.LAYOUTS[fam]["fields"]["display_type"][0]]
                mode = {0x1: "none", 0x2: "clock", 0x4: "half",
                        0x8: "full"}.get(raw >> 4)
                return mode or f"0x{raw:02X}"
            if name == "can_source":
                return f"0x{engine.decode_can_source(b, fam)[0]:02X}"
            if name == "mfa_language":
                return str(engine.decode_mfa_language(b, fam)[0])
            if name == "country":
                soft = engine.decode_soft_coding(b, fam)
                return str(soft["country"]) if soft["country"] is not None else default
            if name == "vehicle_type":
                return f"0x{engine.decode_vehicle_type(b, fam)[0]:02X}"
            if name == "outside_temp":
                return f"0x{engine.decode_feature_flags(b, fam)['outside_temp']['raw']:02X}"
            if name in ("brightness_clock", "brightness_scales", "brightness_needles"):
                which = name.split("_", 1)[1]
                label = engine.decode_brightness(b, fam, which)["label"]
                if label == "Auto":
                    return "auto"
                if label.endswith("%"):
                    try:
                        return str((100 - int(label[:-1])) // 10)
                    except ValueError:
                        pass
                return default
            if name == "dash_illum":
                low = engine.decode_dash_illum(b, fam)["low"]
                if low == 0:
                    return "0"
                if low & 0x01:
                    idx = low >> 1
                    if 0 <= idx <= 7:
                        return str(idx)
                return default
            if name == "mfa_brightness":
                disp = engine.decode_mfa_brightness(b, fam)
                if (disp["raw"][0] & 0x0F) == 1 and disp["raw"][1] == 0xE6:
                    return str(disp["raw"][2])
                return default
            if name == "service_interval":
                svc = engine.decode_service_interval(b, fam)
                return (f"{svc['interval_days']}:{svc['min_km']}:"
                        f"{svc['max_km']}:{svc['threshold_km']}")
            if name == "warning_sounds":
                snd = engine.decode_warning_sounds(b, fam)
                return (f"{snd['beep_hz']}:{snd['gong_hz']}:"
                        f"{snd['beep_volume']}:{snd['gong_volume']}")
            if name == "fuel_shift":
                return str(engine.decode_fuel_gauge(b, fam)["shift_raw"])
            if name == "refuel_warning":
                return f"{engine.decode_fuel_gauge(b, fam)['refuel_warning_liters']:.3f}"
            if name == "coolant_warn1":
                return str(engine.decode_coolant_gauge(b, fam)["first_warning"])
            if name == "coolant_warn2":
                return str(engine.decode_coolant_gauge(b, fam)["second_warning"])
        except (OSError, engine.ClusterError, ValueError, IndexError):
            pass
        return default

    def _prompt_mod(self, name, default=None, data=None, fam=None,
                    apply_mode=False):
        meta = engine.MODS.get(name)
        if not meta:
            return None
        arg = meta.get("arg", "none")
        if arg == "none":
            return name
        title = MOD_BUTTON_LABELS.get(name, name.replace("_", " ").capitalize())
        if default is None:
            default = self._palette_default(name, data=data, fam=fam)
        if arg == "on|off":
            options = ON_OFF_OPTIONS
        else:
            options = MOD_CHOICES.get(name)
        if name in ("can_source", "outside_temp") and options:
            valid = [value for _label, value in options]
            if default not in valid:
                default = valid[0]
        spin = MOD_SPINS.get(name)
        field_specs = MOD_MULTI.get(name)
        note = MOD_NOTES.get(name)
        if apply_mode:
            note = ((note + "\n\n") if note else "") + (
                "Apply writes this mod immediately to the Editor working copy.")
        if field_specs:
            parts = (default or "").split(":")
            fields = []
            for i, spec in enumerate(field_specs):
                field = dict(spec)
                field["value"] = parts[i] if i < len(parts) else ""
                fields.append(field)
            dlg = ModValueDialog(self.root, name, title, arg, meta["help"],
                                 default, fields=fields, note=note,
                                 apply_mode=apply_mode)
        else:
            dlg = ModValueDialog(self.root, name, title, arg, meta["help"],
                                 default, options=options, spin=spin, note=note,
                                 apply_mode=apply_mode)
        self.root.wait_window(dlg)
        if dlg.result is None:
            return None
        return f"{name}={dlg.result}"

    def _on_palette_mod(self, name):
        modstr = self._prompt_mod(name)
        if modstr is None:
            return
        self._set_mod_text(modstr)
        self._select_mod_by_name(name)
        self._announce_mod(modstr)

    def _build_patch_tab(self):
        tab = self._new_tab("Patch")
        tab.columnconfigure(0, weight=1)
        info = ttk.LabelFrame(tab, text="Patch info", padding=(14, 10))
        info.grid(row=0, column=0, sticky="ew")
        info.columnconfigure(1, weight=1)
        self._path_row(info, 0, "Dump file", self._var("patchinfo_in"),
                       "open", "Select an EEPROM dump", DUMP_TYPES)
        self._button_row(info, 1, [("Show patch info", self._on_patchinfo, True)])

        apply = ttk.LabelFrame(tab, text="Apply validated patch", padding=(14, 10))
        apply.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        apply.columnconfigure(1, weight=1)
        self._path_row(apply, 0, "Input dump", self._var("patch_in"),
                       "open", "Select the source EEPROM", DUMP_TYPES)
        self._path_row(apply, 1, "Output dump", self._var("patch_out"),
                       "save", "Save the patched EEPROM", OUT_TYPES)
        self._path_row(apply, 2, "Patch hex", self._var("patch_hex"),
                       "open", "Select the patch hex file", PATCH_TYPES)
        self._entry_row(apply, 3, "Expected ROM", self._var("patch_rom"),
                        width=12)
        self._hint(apply, 4,
                   "Expected ROM (4 hex digits) is required when the target "
                   "has no existing patch; leave blank otherwise.")
        self._button_row(apply, 5, [("Apply patch", self._on_apply_patch, True)])
        self._hint(apply, 6,
                   "The patch block is validated before it is written. Back up "
                   "the EEPROM first.")

    def _build_clone_tab(self):
        tab = self._new_tab("Clone")
        self._path_row(tab, 0, "Donor dump", self._var("clone_donor"),
                       "open", "Select the source of the immo data", DUMP_TYPES)
        self._path_row(tab, 1, "Target dump", self._var("clone_target"),
                       "open", "Select the base EEPROM", DUMP_TYPES)
        self._path_row(tab, 2, "Output dump", self._var("clone_out"),
                       "save", "Save the cloned EEPROM", OUT_TYPES)
        ttk.Checkbutton(tab, text="Immo data only (keys, key count/status, immo ID, SKC, VINs)",
                        variable=self._bool("clone_immo"),
                        style="TCheckbutton").grid(
            row=3, column=1, columnspan=2, sticky="w", pady=6)
        self._entry_row(tab, 4, "Fields", self._var("clone_fields"))
        self._hint(tab, 5,
                   "Optional comma-separated field names; default is all ten "
                   "clone fields. Leave blank unless you need a custom subset.")
        self._button_row(tab, 6, [("Clone", self._on_clone, True)])
        self._hint(tab, 7,
                   "The target must use the donor's matching key/pill for the "
                   "immobilizer LED to go out. This is not an LED-off flag.")

    def _build_checksum_tab(self):
        tab = self._new_tab("Checksum")
        self._path_row(tab, 0, "Dump file", self._var("checksum_in"),
                       "open", "Select an EEPROM dump", DUMP_TYPES)
        self._path_row(tab, 1, "Fixed copy", self._var("checksum_out"),
                       "save", "Save the checksum-fixed copy", OUT_TYPES)
        self._button_row(tab, 2, [
            ("Check", self._on_checksum_check, True),
            ("Fix copy", self._on_checksum_fix, False),
        ])
        self._hint(tab, 3,
                   "Check only reads. Fix writes a new copy and leaves the "
                   "input unchanged.")

    def _build_ramdiff_tab(self):
        tab = self._new_tab("RAM diff")
        self._path_row(tab, 0, "Image A", self._var("ramdiff_a"),
                       "open", "Select the first RAM/register dump", DUMP_TYPES)
        self._path_row(tab, 1, "Image B", self._var("ramdiff_b"),
                       "open", "Select the second RAM/register dump", DUMP_TYPES)
        self._entry_row(tab, 2, "Base address", self._var("ramdiff_base"),
                        width=16)
        self._entry_row(tab, 3, "Max changed bytes", self._var("ramdiff_max"),
                        width=16)
        self._button_row(tab, 4, [("Compare", self._on_ramdiff, True)])
        self._hint(tab, 5,
                   "Base defaults to 0 and max to 256; set max to 0 to list every "
                   "changed byte. Use full 8 KB RAM/register images for LED "
                   "on/off or display comparisons.")

    def _build_rom_tab(self):
        tab = self._new_tab("ROM tools")
        tab.columnconfigure(0, weight=1)
        addr = ttk.LabelFrame(tab, text="Physical / mapped address", padding=(14, 10))
        addr.grid(row=0, column=0, sticky="ew")
        addr.columnconfigure(1, weight=1)
        self._entry_row(addr, 0, "Address(es)", self._var("romaddr_addr"))
        self._hint(addr, 1,
                   "Hex addresses separated by spaces or commas, for example "
                   "0x16686 0x1452A.")
        ttk.Label(addr, text="Mode", style="Field.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, 10), pady=5)
        ttk.Combobox(addr, textvariable=self._var("romaddr_mode", "auto"),
                     values=("auto", "physical", "mapped"),
                     state="readonly", width=14).grid(
            row=2, column=1, sticky="w", pady=5)
        self._button_row(addr, 3, [("Translate", self._on_romaddr, True)])

        refs = ttk.LabelFrame(tab, text="ROM reference search", padding=(14, 10))
        refs.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        refs.columnconfigure(1, weight=1)
        self._path_row(refs, 0, "ROM file", self._var("romrefs_rom"),
                       "open", "Select the concatenated main ROM", ROM_TYPES)
        self._entry_row(refs, 1, "RAM addresses", self._var("romrefs_addr"))
        self._hint(refs, 2,
                   "Optional RAM addresses separated by spaces or commas; default "
                   "searches the known immo/cluster fields.")
        self._button_row(refs, 3, [("Find references", self._on_romrefs, True)])
        self._hint(refs, 4,
                   "Expects a concatenated cluster_rom.bin: bank 0 at 0x6000 "
                   "plus N banks of 0x8000. Hits are candidates, not proof; "
                   "disassemble around them.")

    # ------------------------------------------------------------------ helpers
    def _require_file(self, name, label):
        path = self._get(name).strip()
        if not path:
            raise UserError(f"{label} is required.")
        if not os.path.isfile(path):
            raise UserError(f"{label} does not exist: {path}")
        return path

    @staticmethod
    def _same_path(a, b):
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))

    def _require_output(self, name, label, inputs):
        out = self._get(name).strip()
        if not out:
            raise UserError(f"{label} is required.")
        for inp in inputs:
            if inp and self._same_path(out, inp):
                raise UserError(f"{label} must be different from the input file.")
        parent = os.path.dirname(os.path.abspath(out))
        if not os.path.isdir(parent):
            raise UserError(f"Output folder does not exist: {parent}")
        return out

    @staticmethod
    def _split(text):
        return [x.strip() for x in re.split(r"[,\n]+", text) if x.strip()]

    def _handle_error(self, exc):
        self._append_text(f"ERROR: {exc}\n", "error")
        self._set_status(f"Error: {exc}", ERROR)

    def _report_callback_exception(self, exc, val, tb):
        details = "".join(traceback.format_exception(exc, val, tb))
        self._append_text(f"ERROR: {val}\n{details}", "error")
        self._set_status(f"Error: {val}", ERROR)

    # ------------------------------------------------------------------ actions
    def _on_identify(self):
        try:
            path = self._require_file("identify_in", "Dump file")
            try:
                data = engine.load_dump(path)
                fam = engine.detect_family(data)
                info = engine.build_overview(data, fam, path)
            except (engine.ClusterError, OSError, ValueError) as exc:
                self._handle_error(exc)
                return
            self._populate_overview(info)
            self._sync_apply_paths(path)
            try:
                self.info_notebook.select(self.info_output_tab)
            except tk.TclError:
                pass
            self._run(["identify", path], "Identify")
        except UserError as e:
            self._handle_error(e)

    def _on_show_mods(self):
        try:
            text = engine.mods_text(include_header=False)
        except Exception as exc:
            self._handle_error(exc)
            return
        self._set_mods_text(text)
        try:
            self.info_notebook.select(self.info_mods_tab)
        except tk.TclError:
            pass
        self._set_status(
            f"Available mods listed: {len(engine.MODS)} entries.", OK)

    def _simulate_current_apply(self):
        in_path = self._require_file("apply_in", "Input dump")
        mods = self._split(self._get("apply_mods"))
        setbytes = self._split(self._get("apply_setbytes"))
        fix = self._bool("apply_fix").get()
        if not mods and not setbytes and not fix:
            raise UserError("Select at least one mod, set-byte edit, or checksum fix.")
        data = engine.load_dump(in_path)
        fam = engine.detect_family(data)
        preview = engine.simulate_apply(data, fam, mods, setbytes, fix)
        return in_path, preview

    def _format_preview(self, in_path, preview):
        lines = [
            f"Input: {in_path}",
            f"Family: {preview['family']}",
            f"Final byte changes: {len(preview['changed'])}",
            f"Overlapping writes: {len(preview['conflicts'])}",
        ]
        cs = preview["checksum"]
        if cs["ok"]:
            lines.append(f"K-value/speedo checksum: OK (0x{cs['stored']:02X})")
        else:
            lines.append(
                f"K-value/speedo checksum: INVALID (stored 0x{cs['stored']:02X}, "
                f"expected 0x{cs['expected']:02X})")
        for warning in preview["warnings"]:
            lines.append(f"WARNING: {warning}")
        lines.append("")
        for index, step in enumerate(preview["steps"], 1):
            lines.append(f"[{index}] {step['source']}")
            for message_line in str(step["message"]).splitlines() or [""]:
                lines.append(f"    {message_line}")
            if step["changes"]:
                for off, old, new in step["changes"]:
                    lines.append(f"    0x{off:03X}: 0x{old:02X} -> 0x{new:02X}")
            else:
                lines.append("    (no byte changes)")
            lines.append("")
        if preview["conflicts"]:
            lines.append("CONFLICTS - later entries overwrite earlier ones:")
            for conflict in preview["conflicts"]:
                lines.append(
                    f"  0x{conflict['address']:03X}: {conflict['later']} overwrites "
                    f"{conflict['earlier']} "
                    f"(0x{conflict['earlier_value']:02X} -> "
                    f"0x{conflict['later_value']:02X})")
            lines.append("")
        if preview["changed"]:
            lines.append("Final changed bytes:")
            for off, old, new in preview["changed"]:
                lines.append(f"  0x{off:03X}: 0x{old:02X} -> 0x{new:02X}")
        else:
            lines.append("No bytes would change.")
        return "\n".join(lines)

    def _on_preview(self):
        try:
            in_path, preview = self._simulate_current_apply()
        except (UserError, OSError, engine.ClusterError, ValueError,
                IndexError) as exc:
            self._handle_error(exc)
            return
        text = self._format_preview(in_path, preview)
        conflicts = len(preview["conflicts"])
        warnings = len(preview["warnings"])
        PreviewWindow(
            self.root, f"Change preview - {os.path.basename(in_path)}",
            text, conflicts=conflicts, warnings=warnings)
        self._set_status(
            f"Preview ready: {len(preview['changed'])} byte(s) changed, "
            f"{conflicts} overlapping write(s).",
            WARN if conflicts or warnings else OK)
        self._append_text(
            f"Preview: {len(preview['changed'])} byte(s) changed; "
            f"{conflicts} overlapping write(s); "
            f"{len(preview['warnings'])} checksum warning(s).\n", "dim")

    def _on_apply(self):
        try:
            in_path = self._require_file("apply_in", "Input dump")
            out_path = self._require_output("apply_out", "Output dump", [in_path])
            mods = self._split(self._get("apply_mods"))
            setbytes = self._split(self._get("apply_setbytes"))
            fix = self._bool("apply_fix").get()
            if not mods and not setbytes and not fix:
                raise UserError("Select at least one mod, set-byte edit, or checksum fix.")
            _path, preview = self._simulate_current_apply()
            if any(m.split("=", 1)[0].strip().lower() == "new_mode"
                   for m in mods):
                if not messagebox.askyesno(
                        "Set New mode (status 4)",
                        "The selected list includes New mode (status 4). It will "
                        "set the odometer to 0 km and clear the stored adaptation "
                        "data (key slots/count, VIN, WFS ID/key, immobilizer ID, "
                        "SKC) and mode bytes. Continue?",
                        parent=self.root, icon="warning"):
                    return
            if preview["conflicts"]:
                lines = [
                    "These operations write the same EEPROM bytes; later entries "
                    "in the list win.",
                    "",
                ]
                for conflict in preview["conflicts"][:8]:
                    lines.append(
                        f"0x{conflict['address']:03X}: {conflict['later']} overwrites "
                        f"{conflict['earlier']}")
                if len(preview["conflicts"]) > 8:
                    lines.append(f"... and {len(preview['conflicts']) - 8} more")
                lines.append("")
                lines.append("Preview the changes first if you need the full byte list. "
                             "Apply anyway?")
                if not messagebox.askyesno(
                        "Mod conflicts", "\n".join(lines), parent=self.root,
                        icon="warning"):
                    self._set_status(
                        "Apply cancelled because selected operations overlap.", WARN)
                    self._append_text(
                        "Apply cancelled: overlapping writes detected.\n", "warn")
                    return
            args = ["apply", in_path, out_path]
            for m in mods:
                args += ["--mod", m]
            for sb in setbytes:
                args += ["--set-byte", sb]
            if fix:
                args.append("--fix-checksum")
            self._run(args, "Apply mods")
        except (UserError, OSError, engine.ClusterError, ValueError,
                IndexError) as e:
            self._handle_error(e)

    def _on_patchinfo(self):
        try:
            path = self._require_file("patchinfo_in", "Dump file")
            self._run(["patchinfo", path], "Patch info")
        except UserError as e:
            self._handle_error(e)

    def _on_apply_patch(self):
        try:
            in_path = self._require_file("patch_in", "Input dump")
            out_path = self._require_output("patch_out", "Output dump", [in_path])
            hex_path = self._require_file("patch_hex", "Patch hex file")
            args = ["apply-patch", in_path, out_path, "--hex", hex_path]
            rom = self._get("patch_rom").strip()
            if rom:
                args += ["--expect-rom", rom]
            self._run(args, "Apply patch")
        except UserError as e:
            self._handle_error(e)

    def _on_clone(self):
        try:
            donor = self._require_file("clone_donor", "Donor dump")
            target = self._require_file("clone_target", "Target dump")
            out_path = self._require_output("clone_out", "Output dump", [donor, target])
            immo = self._bool("clone_immo").get()
            fields = self._get("clone_fields").strip()
            if immo and fields:
                raise UserError("Use either Immo data only or custom Fields, not both.")
            args = ["clone", donor, target, out_path]
            if immo:
                args.append("--immo-only")
            if fields:
                args += ["--fields", fields]
            self._run(args, "Clone")
        except UserError as e:
            self._handle_error(e)

    def _on_checksum_check(self):
        try:
            path = self._require_file("checksum_in", "Dump file")
            self._run(["checksum", path], "Checksum")
        except UserError as e:
            self._handle_error(e)

    def _on_checksum_fix(self):
        try:
            in_path = self._require_file("checksum_in", "Dump file")
            out_path = self._require_output("checksum_out", "Fixed copy", [in_path])
            self._run(["checksum", in_path, "--fix", out_path], "Checksum fix")
        except UserError as e:
            self._handle_error(e)

    def _on_ramdiff(self):
        try:
            a = self._require_file("ramdiff_a", "Image A")
            b = self._require_file("ramdiff_b", "Image B")
            args = ["ramdiff", a, b]
            base = self._get("ramdiff_base").strip()
            maxn = self._get("ramdiff_max").strip()
            if base:
                args += ["--base", base]
            if maxn:
                args += ["--max", maxn]
            self._run(args, "RAM diff")
        except UserError as e:
            self._handle_error(e)

    def _on_romaddr(self):
        try:
            raw = self._get("romaddr_addr").replace(",", " ")
            addrs = [x for x in raw.split() if x]
            if not addrs:
                raise UserError("At least one address is required.")
            args = ["romaddr"] + addrs + ["--mode", self._get("romaddr_mode")]
            self._run(args, "ROM address")
        except UserError as e:
            self._handle_error(e)

    def _on_romrefs(self):
        try:
            rom = self._require_file("romrefs_rom", "ROM file")
            args = ["romrefs", rom]
            raw = self._get("romrefs_addr").replace(",", " ")
            for addr in [x for x in raw.split() if x]:
                args += ["--addr", addr]
            self._run(args, "ROM references")
        except UserError as e:
            self._handle_error(e)

    # ------------------------------------------------------------------ runner
    def _run(self, args, label):
        if self.running:
            self._append_text("WARNING: a job is already running.\n", "warn")
            return
        self.running = True
        self._set_buttons(False)
        self._set_status(f"Running: {label}…", ACCENT)
        self.progress.grid()
        self.progress.start(10)
        self._append_text(f"\n> {label}\n", "head")
        cmdline = "vwcluster_tool " + subprocess.list2cmdline(args)
        self._append_text(cmdline + "\n", "dim")

        def worker():
            rc, output = self._call_engine(args)
            self.result_queue.put((rc, output, label))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(50, self._poll_result)

    def _poll_result(self):
        try:
            rc, output, label = self.result_queue.get_nowait()
        except queue.Empty:
            if self.running:
                self.root.after(50, self._poll_result)
            return
        self._finish(rc, output, label)

    def _call_engine(self, args):
        buf = io.StringIO()
        old_out, old_err = sys.stdout, sys.stderr
        rc = 0
        try:
            sys.stdout = sys.stderr = buf
            try:
                rc = engine.main(args)
            except SystemExit as exc:
                rc = exc.code if isinstance(exc.code, int) else 1
            except Exception:
                traceback.print_exc(file=buf)
                rc = 1
        finally:
            sys.stdout, sys.stderr = old_out, old_err
        return rc, buf.getvalue()

    def _finish(self, rc, output, label):
        self.progress.stop()
        self.progress.grid_remove()
        self.running = False
        self._set_buttons(True)
        if output:
            self._append_text(output)
        else:
            self._append_text("(no output)\n", "dim")
        if rc == 0:
            self._set_status(f"Done: {label}", OK)
        else:
            self._set_status(f"Errors during: {label} (exit {rc})", ERROR)

    def _set_buttons(self, enabled):
        state = "normal" if enabled else "disabled"
        for btn in self.run_buttons:
            btn.configure(state=state)

    def _set_status(self, text, color):
        self.status.configure(text=text, fg=color)

    # ------------------------------------------------------------------ output
    def _append_text(self, text, tag=None):
        if not text:
            return
        if not text.endswith("\n"):
            text += "\n"
        targets = [self.output]
        local = getattr(self, "local_output", None)
        if local is not None:
            targets.append(local)
        for widget in targets:
            widget.configure(state="normal")
            for line in text.splitlines(keepends=True):
                widget.insert("end", line, tag or self._auto_tag(line))
            widget.configure(state="disabled")
            widget.see("end")

    @staticmethod
    def _auto_tag(line):
        s = line.strip()
        if s.startswith("ERROR") or "FAIL" in s or "MISMATCH" in s:
            return "error"
        if s.startswith("WARNING"):
            return "warn"
        if s.startswith("PASS") or s.startswith("OK") or s.endswith(" OK") or "fail=0" in s:
            return "ok"
        if s.startswith(">") or s.startswith("=="):
            return "head"
        if s.startswith("vwcluster_tool "):
            return "dim"
        return "normal"

    def _copy_output(self):
        text = self.output.get("1.0", "end-1c")
        if not text:
            self._set_status("No output to copy.", WARN)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._set_status("Output copied to clipboard.", OK)

    def _save_output(self):
        text = self.output.get("1.0", "end-1c")
        if not text:
            self._set_status("No output to save.", WARN)
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="Save output",
                                            defaultextension=".txt",
                                            filetypes=[("Text files", "*.txt"),
                                                       ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            self._set_status(f"Output saved: {path}", OK)
        except OSError as exc:
            self._handle_error(exc)

    def _clear_output(self):
        for widget in (self.output, getattr(self, "local_output", None)):
            if widget is None:
                continue
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.configure(state="disabled")
        self._set_status("Output cleared.", DIM)

    # ------------------------------------------------------------------ self-test
    @staticmethod
    def _widget_text(widget):
        parts = []
        try:
            value = widget.cget("text")
            if value:
                parts.append(str(value))
        except (tk.TclError, AttributeError):
            pass
        for child in widget.winfo_children():
            child_text = VWClusterApp._widget_text(child)
            if child_text:
                parts.append(child_text)
        return "\n".join(parts)

    def self_test(self, dump=None):
        # The default Editor tab should not spend space on the log panel.
        if self.output_frame.grid_info():
            return False
        tabs = [self.notebook.tab(tab, "text") for tab in self.notebook.tabs()]
        if EDITOR_ONLY:
            if "Apply mods" in tabs:
                return False
        elif "Apply mods" not in tabs:
            return False
        if not hasattr(self, "editor_palette_mod_buttons"):
            return False
        if "passat_cluster_in_golf" not in self.editor_palette_mod_buttons:
            return False
        if "passat_cluster_in_golf" not in self.palette_mod_buttons:
            return False
        if "new_mode" not in self.editor_palette_mod_buttons:
            return False
        if "new_mode" not in self.palette_mod_buttons:
            return False
        if hasattr(self, "editor_mod_list"):
            return False
        output_before = self.output.get("1.0", "end-1c")
        self._on_show_mods()
        if "immo_msg_off" not in self.mods_text.get("1.0", "end-1c"):
            return False
        if self.output.get("1.0", "end-1c") != output_before:
            return False
        checks = [
            (["mods"], "Available mods"),
            (["romaddr", "0x16686"], "0x2E686"),
        ]
        if dump:
            # Exercise the real asynchronous identify path, including the
            # worker thread, queue, output panel and status handling.
            self._set("identify_in", dump)
            self._on_identify()
            deadline = time.time() + 40
            while self.running and time.time() < deadline:
                self.root.update()
                time.sleep(0.02)
            self.root.update()
            text = self.output.get("1.0", "end-1c")
            if self.running or "VWK" not in text or "ERROR" in text:
                return False
            if self.local_output.get("1.0", "end-1c") != text:
                return False
            if self.overview_info is None:
                return False
            if (self.overview_print_button is None or
                    str(self.overview_print_button.cget("state")) != "normal"):
                return False
            cards = (self._widget_text(self.overview_left) + "\n" +
                     self._widget_text(self.overview_right))
            part = dict(self.overview_info["common"]).get("Part number", "")
            if not part or part not in cards:
                return False
            self._set("editor_in", dump)
            self._on_editor_load()
            if self.editor_data is None or self.editor_family is None:
                return False
            if not self._get("editor_summary"):
                return False
            if not self._get("editor_service_interval_days"):
                return False
            self._set("apply_in", dump)
            self._refresh_mod_palette_availability()
            try:
                data = engine.load_dump(dump)
                fam = engine.detect_family(data)
                availability = engine.sweep_availability(data, fam)
            except (engine.ClusterError, OSError, ValueError):
                return False
            expected = {
                "needle_sweep": "normal" if availability["standard"] else "disabled",
                "full_sweep": "normal" if availability["fullsweep"] else "disabled",
                "led_sweep": "normal" if availability["led"] else "disabled",
            }
            for name, expected_state in expected.items():
                if str(self.sweep_buttons[name].cget("state")) != expected_state:
                    return False
                if str(self.editor_sweep_buttons[name].cget("state")) != expected_state:
                    return False
            for name in ("current_mileage", "seat_belt"):
                expected_state = ("normal" if engine.mod_family_supported(name, fam)
                                  else "disabled")
                if str(self.palette_mod_buttons[name].cget("state")) != expected_state:
                    return False
                if str(self.editor_palette_mod_buttons[name].cget("state")) != expected_state:
                    return False
            if str(self.palette_mod_buttons["new_mode"].cget("state")) != "normal":
                return False
            if str(self.editor_palette_mod_buttons["new_mode"].cget("state")) != "normal":
                return False
            display = engine.decode_display_type(data, fam)
            expected_mfa = "disabled" if display["hi"] == 1 else "normal"
            if str(self.palette_mod_buttons["mfa_language"].cget("state")) != expected_mfa:
                return False
            if str(self.editor_palette_mod_buttons["mfa_language"].cget("state")) != expected_mfa:
                return False
            # Exercise the selected-mod list, byte preview and conflict detection.
            previous_mods = self._get("apply_mods")
            previous_setbytes = self._get("apply_setbytes")
            previous_fix = self._bool("apply_fix").get()
            try:
                self._set("apply_mods", "can_source=0x83, speed_signal_can=off")
                self._set("apply_setbytes", "")
                self._bool("apply_fix").set(False)
                if self.mod_list.size() != 2:
                    return False
                self.mod_list.selection_set(0)
                self._on_remove_selected_mods()
                if self.mod_list.size() != 1:
                    return False
                self._on_undo_last_mod()
                if self.mod_list.size() != 0:
                    return False
                # Two different set-byte values for one address guarantee an
                # overlapping write regardless of the dump's current byte.
                current = data[0x65]
                self._set(
                    "apply_setbytes",
                    f"0x65=0x{current ^ 0x01:02X}, 0x65=0x{current ^ 0x02:02X}")
                self._set("apply_mods", "")
                _path, preview = self._simulate_current_apply()
                if not preview["conflicts"]:
                    return False
                if "CONFLICTS" not in self._format_preview(_path, preview):
                    return False
            finally:
                self._set("apply_mods", previous_mods)
                self._set("apply_setbytes", previous_setbytes)
                self._bool("apply_fix").set(previous_fix)
            # Exercise the immediate Quick mods path on the Editor working copy.
            saved_editor = bytes(self.editor_data)
            saved_dirty = self.editor_dirty
            try:
                self._apply_editor_mod("can_source=0x83")
                if self.editor_data[0x65] != 0x83:
                    return False
                if not engine.checksum_status(
                        self.editor_data, self.editor_family)[2]:
                    return False
                self._apply_editor_mod("new_mode")
                diag = engine.immo_diagnosis(
                    self.editor_data, self.editor_family)
                if diag["status_low"] != 4 or engine.odometer_km(
                        self.editor_data, self.editor_family)[0] != 0:
                    return False
            except (UserError, engine.ClusterError, ValueError, OSError):
                return False
            finally:
                self.editor_data = bytearray(saved_editor)
                self.editor_dirty = saved_dirty
                self._editor_populate()
                self._refresh_editor_quick_availability()
            # Exercise the editable display type, vehicle type and CAN source fields.
            saved_editor = bytes(self.editor_data)
            saved_dirty = self.editor_dirty
            try:
                fields = (
                    ("editor_display_type", self.editor_display_combo,
                     "display_type"),
                    ("editor_vehicle_type", self.editor_vehicle_combo,
                     "vehicle_type"),
                    ("editor_can_source", self.editor_can_combo,
                     "can_source"),
                )
                expected = {}
                for var, combo, key in fields:
                    values = list(combo.cget("values"))
                    current = self._get(var)
                    target = next((v for v in values if v != current), None)
                    if target is None:
                        return False
                    self._set(var, target)
                    expected[key] = self._editor_choice_byte(var, key)
                self._editor_apply_pending()
                for var, combo, key in fields:
                    off, _ = engine.LAYOUTS[self.editor_family]["fields"][key]
                    if self.editor_data[off] != expected[key]:
                        return False
                if not engine.checksum_status(
                        self.editor_data, self.editor_family)[2]:
                    return False
            except (UserError, engine.ClusterError, ValueError, OSError):
                return False
            finally:
                self.editor_data = bytearray(saved_editor)
                self.editor_dirty = saved_dirty
                self._editor_populate()
                self._refresh_editor_quick_availability()
            # Exercise the immediate speed/tach scale selectors and verify that
            # the stepper geometry is preserved.
            saved_editor = bytes(self.editor_data)
            saved_dirty = self.editor_dirty
            try:
                before = engine.decode_scaling(
                    self.editor_data, self.editor_family)
                speed_target = next(
                    value for value in engine.SPEED_SCALE_OPTIONS
                    if value != before["speed_scale"])
                self._set("editor_speed_scale", f"{speed_target} km/h")
                self._on_editor_scale_selected("speed")
                after_speed = engine.decode_scaling(
                    self.editor_data, self.editor_family)
                if (after_speed["speed_scale"] != speed_target or
                        after_speed["speed_steps"] != before["speed_steps"]):
                    return False
                tach_target = next(
                    value for value in engine.TACH_SCALE_OPTIONS
                    if value != before["tach_scale"])
                self._set("editor_tach_scale", f"{tach_target} rpm")
                self._on_editor_scale_selected("tach")
                after_tach = engine.decode_scaling(
                    self.editor_data, self.editor_family)
                if (after_tach["tach_scale"] != tach_target or
                        after_tach["rpm_steps"] != before["rpm_steps"]):
                    return False
                if not engine.checksum_status(
                        self.editor_data, self.editor_family)[2]:
                    return False
            except (UserError, engine.ClusterError, ValueError, OSError):
                return False
            finally:
                self.editor_data = bytearray(saved_editor)
                self.editor_dirty = saved_dirty
                self._editor_populate()
                self._refresh_editor_quick_availability()
            checks.append((["checksum", dump], "checksum"))
        for args, needle in checks:
            rc, out = self._call_engine(args)
            if rc != 0 or needle not in out:
                return False
        return True


def main(argv=None):
    global EDITOR_ONLY
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--editor-only" in argv:
        EDITOR_ONLY = True
        argv.remove("--editor-only")
    self_test = "--self-test" in argv
    dump = None
    if self_test:
        idx = argv.index("--self-test")
        if idx + 1 < len(argv) and not argv[idx + 1].startswith("--"):
            dump = argv[idx + 1]
    root = tk.Tk()
    if self_test:
        root.withdraw()
    try:
        app = VWClusterApp(root)
        if self_test:
            ok = app.self_test(dump)
            root.destroy()
            if sys.stdout:
                print("SELF-TEST OK" if ok else "SELF-TEST FAILED")
            return 0 if ok else 1
        root.mainloop()
        return 0
    except Exception as exc:
        try:
            if not self_test:
                messagebox.showerror("VW Cluster Tool",
                                     f"Failed to start:\n{exc}")
            root.destroy()
        except tk.TclError:
            pass
        if self_test:
            raise
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

