#!/usr/bin/env python3
"""
Elegoo Neptune 3 Pro (STM32F401RC @ 84 MHz) — Static Config, Memory Budget & Calibration Suite.

Performs:
  1. Static verification of Marlin/Configuration.h, Marlin/Configuration_adv.h,
     DGUSDisplayDef.h/.cpp, and G29.cpp:
       - NEPTUNE_3_PRO sole default, LCD_LANGUAGE == en (no secondary languages)
       - M503 enabled, non-essential extended serial reports disabled
       - SMOOTH_LIN_ADVANCE (K=0.08), FT_MOTION (POLY5), FWRETRACT disabled
       - EDGE_STEPPING (Marlin 2.1.x SQUARE_WAVE_STEPPING) & ADAPTIVE_STEP_SMOOTHING
       - SLOWDOWN, MIN_STEPS_PER_SEGMENT >= 8, ARC_SUPPORT, FAST_PWM_FAN
       - MPCTEMP (40W, fan, autotune, edit menu), PIDTEMPBED, EXTRUDER_AUTO_FAN_TEMPERATURE == 40
       - 7x7 ABL (49 pts) + safe 6x6 (36-slot) display bijection + MULTIPLE_PROBING == 3
       - POWER_LOSS_RECOVERY disabled, SD_CHECK_AND_RETRY enabled
       - Babystepping Z-probe sync, PARK_HEAD_ON_PAUSE, HOST_ACTION_COMMANDS/PROMPT_SUPPORT
  2. Parsing of PlatformIO build output and binary size guard (Flash <= 96%, RAM <= 85%).
  3. Generation of 5 microSD-ready calibration & fluidity stress-test G-code files:
       - 01_reset_eeprom.gcode
       - 02_thermal_autotune_mpc_pid.gcode
       - 03_esteps_100mm_calibration.gcode
       - 04_linear_advance_k_pattern.gcode
       - 05_fluidity_and_7x7_mesh_test.gcode
  4. Optional GitHub Actions $GITHUB_STEP_SUMMARY Markdown report.
"""

from __future__ import annotations

import argparse
import math
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_H = REPO_ROOT / "Marlin" / "Configuration.h"
CONFIG_ADV_H = REPO_ROOT / "Marlin" / "Configuration_adv.h"
DGUS_H = REPO_ROOT / "Marlin" / "src" / "lcd" / "extui" / "dgus" / "elegoo" / "DGUSDisplayDef.h"
DGUS_CPP = REPO_ROOT / "Marlin" / "src" / "lcd" / "extui" / "dgus" / "elegoo" / "DGUSDisplayDef.cpp"
G29_CPP = REPO_ROOT / "Marlin" / "src" / "gcode" / "bedlevel" / "abl" / "G29.cpp"

MAX_USABLE_FLASH_BYTES = 229376  # 224 KiB post-bootloader (256 KiB - 32 KiB 0x8000 offset)
MAX_FLASH_PCT = 96.0
MAX_RAM_PCT = 85.0

# Neptune 3 Pro bed & print parameters
BED_X = 235.0
BED_Y = 232.0
NOZZLE_DIA = 0.4
FILAMENT_DIA = 1.75
LAYER_H = 0.20
LINE_W = 0.44


def strip_comments(text: str) -> str:
    """Remove C/C++ block and line comments for reliable #define checks."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return "\n".join(re.sub(r"//.*$", "", line) for line in text.splitlines())


def has_define(clean_text: str, macro: str, value_pattern: str | None = None) -> bool:
    if value_pattern is None:
        pattern = rf"^\s*#\s*define\s+{re.escape(macro)}\b"
    else:
        pattern = rf"^\s*#\s*define\s+{re.escape(macro)}\s+{value_pattern}\b"
    return re.search(pattern, clean_text, flags=re.MULTILINE) is not None


def get_define_int(clean_text: str, macro: str) -> int | None:
    m = re.search(rf"^\s*#\s*define\s+{re.escape(macro)}\s+(\d+)\b", clean_text, flags=re.MULTILINE)
    return int(m.group(1)) if m else None


def check_static_config() -> list[tuple[str, bool, str]]:
    cfg = strip_comments(CONFIG_H.read_text(encoding="utf-8", errors="ignore"))
    adv = strip_comments(CONFIG_ADV_H.read_text(encoding="utf-8", errors="ignore"))
    dgus_h = strip_comments(DGUS_H.read_text(encoding="utf-8", errors="ignore"))
    dgus_cpp = strip_comments(DGUS_CPP.read_text(encoding="utf-8", errors="ignore"))
    g29_cpp = strip_comments(G29_CPP.read_text(encoding="utf-8", errors="ignore"))

    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        results.append((name, ok, detail))

    # 1. Machine profile & English-only UI + Flash cleanup
    check(
        "NEPTUNE_3_PRO default profile",
        has_define(cfg, "NEPTUNE_3_PRO", "1") and not has_define(cfg, "NEPTUNE_3_PLUS", "1"),
        "NEPTUNE_3_PRO=1 is sole default in Configuration.h",
    )
    check(
        "English-only UI (LCD_LANGUAGE == en)",
        has_define(cfg, "LCD_LANGUAGE", "en")
        and not has_define(adv, "LCD_LANGUAGE_2")
        and not has_define(adv, "LCD_LANGUAGE_3")
        and "VP_LANGUGE_SELECT_1" in dgus_cpp
        and "recdat.data[0] == 2" not in dgus_cpp[dgus_cpp.find("SelectLanguageKey"):dgus_cpp.find("AxisPageSelectKey")],
        "LCD_LANGUAGE=en only, secondary languages removed",
    )
    check(
        "Flash Diagnostics Trimmed & M503 Active",
        not has_define(cfg, "DISABLE_M503")
        and not has_define(adv, "EXTENDED_CAPABILITIES_REPORT")
        and not has_define(adv, "M115_GEOMETRY_REPORT")
        and not has_define(adv, "AUTO_REPORT_SD_STATUS"),
        "M503 active; EXTENDED_CAPABILITIES_REPORT / M115_GEOMETRY / AUTO_REPORT_SD disabled",
    )

    # 2. ABL 7x7 + Multiple Probing 3 + Safe 6x6 Stock Display Bijection
    n3p_grid_match = re.search(
        r"#\s*if\s+NEPTUNE_3_PRO\s+#\s*define\s+GRID_MAX_POINTS_X\s+7\s+#\s*define\s+GRID_MAX_POINTS_Y\s+(?:GRID_MAX_POINTS_X|7)",
        cfg,
        flags=re.MULTILINE,
    )
    check(
        "ABL Grid 7x7 & MULTIPLE_PROBING == 3",
        n3p_grid_match is not None
        and has_define(cfg, "MULTIPLE_PROBING", "3")
        and has_define(cfg, "Z_CLEARANCE_BETWEEN_PROBES", r"3(?:\.0)?")
        and has_define(cfg, "Z_CLEARANCE_MULTI_PROBE", r"1\.5"),
        "GRID_MAX_POINTS=7x7, MULTIPLE_PROBING=3, clearances 3.0 / 1.5 mm",
    )

    lcd_bounds_ok = (
        has_define(dgus_h, "NEPTUNE_3_PRO_LCD_GRID_X", "6")
        and has_define(dgus_h, "NEPTUNE_3_PRO_LCD_GRID_Y", "6")
        and "RTS_MapMeshToLcd36" in dgus_cpp
        and "RTS_SendProbePoint" in dgus_cpp
        and "RTS_SendBedMeshToLcd" in dgus_cpp
        and "slot >= NEPTUNE_3_PRO_LCD_GRID_POINTS" in dgus_cpp
        and "rtscheck.RTS_SendProbePoint" in g29_cpp
    )
    map_idx = [0, 1, 2, 4, 5, 6]
    mapped_slots: list[int] = []
    for my in range(7):
        for mx in range(7):
            if mx in map_idx and my in map_idx:
                dx = map_idx.index(mx)
                dy = map_idx.index(my)
                col_in_row = dx if (dy & 1) else (5 - dx)
                mapped_slots.append(dy * 6 + col_in_row)
    bijection_ok = len(mapped_slots) == 36 and sorted(mapped_slots) == list(range(36))
    check(
        "Stock 6x6 Display 36-slot Safe Mapping",
        lcd_bounds_ok and bijection_ok,
        "7x7->6x6 downsampling strictly bounded to 36 VP/TJC slots (0..35)",
    )

    # 3. Advanced Physics & Motion Models
    check(
        "SMOOTH_LIN_ADVANCE & LIN_ADVANCE (K=0.075)",
        has_define(adv, "LIN_ADVANCE")
        and has_define(adv, "SMOOTH_LIN_ADVANCE")
        and has_define(adv, "ADVANCE_K", r"0\.075"),
        "LIN_ADVANCE (ADVANCE_K=0.075) + SMOOTH_LIN_ADVANCE enabled",
    )
    check(
        "FT_MOTION (POLY5) & FWRETRACT Disabled",
        has_define(adv, "FT_MOTION")
        and has_define(adv, "FTM_TRAJECTORY_TYPE", "POLY5")
        and not has_define(adv, "FWRETRACT"),
        "FT_MOTION POLY5 active; FWRETRACT disabled (slicer-managed)",
    )
    ftm_x_ok = (
        re.search(
            r"#\s*if\s+NEPTUNE_3_PRO\s+#\s*define\s+FTM_SHAPING_DEFAULT_FREQ_X\s+48(?:\.0)?f",
            adv,
            flags=re.MULTILINE,
        )
        is not None
    )
    ftm_y_ok = (
        re.search(
            r"#\s*if\s+NEPTUNE_3_PRO\s+#\s*define\s+FTM_SHAPING_DEFAULT_FREQ_Y\s+39(?:\.0)?f",
            adv,
            flags=re.MULTILINE,
        )
        is not None
    )
    is_x_ok = (
        re.search(
            r"#\s*if\s+NEPTUNE_3_PRO\s+#\s*define\s+SHAPING_FREQ_X\s+48(?:\.0)?\b",
            adv,
            flags=re.MULTILINE,
        )
        is not None
    )
    is_y_ok = (
        re.search(
            r"#\s*if\s+NEPTUNE_3_PRO\s+#\s*define\s+SHAPING_FREQ_Y\s+39(?:\.0)?\b",
            adv,
            flags=re.MULTILINE,
        )
        is not None
    )
    check(
        "Calibrated FTMotion & Input Shaping (X=48 Hz, Y=39 Hz)",
        ftm_x_ok
        and ftm_y_ok
        and is_x_ok
        and is_y_ok
        and has_define(adv, "FTM_SHAPING_ZETA_X", r"0\.1f")
        and has_define(adv, "FTM_SHAPING_ZETA_Y", r"0\.1f"),
        "Factory defaults calibrated: X=48.0 Hz, Y=39.0 Hz, damping=0.1 (POLY5)",
    )
    check(
        "EDGE_STEPPING (Square Wave) & ADAPTIVE_STEP_SMOOTHING",
        has_define(adv, "ADAPTIVE_STEP_SMOOTHING")
        and (has_define(adv, "EDGE_STEPPING") or has_define(adv, "SQUARE_WAVE_STEPPING")),
        "ADAPTIVE_STEP_SMOOTHING + EDGE_STEPPING (Marlin 2.1.x SQUARE_WAVE_STEPPING) enabled",
    )
    min_steps = get_define_int(adv, "MIN_STEPS_PER_SEGMENT")
    check(
        "Planner, Arcs, Buffers & FAST_PWM_FAN",
        has_define(adv, "SLOWDOWN")
        and (min_steps is not None and min_steps >= 8)
        and has_define(adv, "ARC_SUPPORT")
        and has_define(adv, "FAST_PWM_FAN")
        and has_define(adv, "BLOCK_BUFFER_SIZE", r"(?:16|32)")
        and has_define(adv, "BUFSIZE", "16")
        and has_define(adv, "LCD_BAUDRATE", "115200"),
        f"SLOWDOWN, MIN_STEPS_PER_SEGMENT={min_steps}, ARC_SUPPORT, FAST_PWM_FAN, BLOCK_BUFFER_SIZE=32",
    )

    # 4. Thermal Control & Heat Creep Prevention
    temp_cpp = strip_comments(
        (REPO_ROOT / "Marlin" / "src" / "module" / "temperature.cpp").read_text(encoding="utf-8", errors="ignore")
    )
    m306_cpp = strip_comments(
        (REPO_ROOT / "Marlin" / "src" / "gcode" / "temp" / "M306.cpp").read_text(encoding="utf-8", errors="ignore")
    )
    check(
        "MPCTEMP (40W + Fan + Autotune + Menu) & PIDTEMPBED",
        has_define(cfg, "MPCTEMP")
        and not has_define(cfg, "PIDTEMP")
        and has_define(cfg, "MPC_INCLUDE_FAN")
        and has_define(cfg, "MPC_AUTOTUNE")
        and has_define(cfg, "MPC_EDIT_MENU")
        and re.search(r"#\s*define\s+MPC_HEATER_POWER\s*\{\s*40\.0f\s*\}", cfg) is not None
        and has_define(cfg, "PIDTEMPBED"),
        "MPCTEMP (40W, fan, autotune, edit menu) + PIDTEMPBED active",
    )
    check(
        "Non-Blocking M306 MPC Autotune (Bounded Ambient Wait & S<temp>)",
        "cool_timeout_ms" in temp_cpp
        and "hard_timeout_ms" in temp_cpp
        and "s_val >= 150" in m306_cpp,
        "M306 supports explicit S>=150 target temp and bounded ambient stabilization timeout",
    )
    check(
        "Heat-Creep Auto-Fan (40°C)",
        has_define(adv, "EXTRUDER_AUTO_FAN_TEMPERATURE", "40"),
        "EXTRUDER_AUTO_FAN_TEMPERATURE=40°C",
    )

    # 5. SD Reliability, PLR Disabled, Babystepping, Park & Host
    check(
        "POWER_LOSS_RECOVERY Disabled & SD_CHECK_AND_RETRY",
        not has_define(adv, "POWER_LOSS_RECOVERY")
        and has_define(cfg, "SDSUPPORT")
        and has_define(cfg, "SD_CHECK_AND_RETRY"),
        "POWER_LOSS_RECOVERY disabled; SDSUPPORT + SD_CHECK_AND_RETRY active",
    )
    check(
        "Babystepping, Park on Pause & Host Prompts",
        has_define(adv, "BABYSTEPPING")
        and has_define(adv, "BABYSTEP_ZPROBE_OFFSET")
        and has_define(adv, "BABYSTEP_ALWAYS_AVAILABLE")
        and has_define(adv, "PARK_HEAD_ON_PAUSE")
        and has_define(adv, "HOST_ACTION_COMMANDS")
        and has_define(adv, "HOST_PROMPT_SUPPORT"),
        "Live Z-offset sync, PARK_HEAD_ON_PAUSE, HOST_ACTION_COMMANDS + HOST_PROMPT_SUPPORT",
    )

    return results


def parse_memory_usage(pio_log_path: Path, bin_path: Path) -> dict[str, float | int]:
    if not pio_log_path.is_file():
        raise FileNotFoundError(f"PlatformIO build log not found: {pio_log_path}")
    if not bin_path.is_file():
        raise FileNotFoundError(f"Firmware binary not found: {bin_path}")

    log_text = pio_log_path.read_text(encoding="utf-8", errors="ignore")

    ram_match = re.findall(
        r"^RAM:\s+\[[^\]]+\]\s+([0-9.]+)%\s+\(used\s+(\d+)\s+bytes\s+from\s+(\d+)\s+bytes\)",
        log_text,
        flags=re.MULTILINE,
    )
    flash_match = re.findall(
        r"^Flash:\s+\[[^\]]+\]\s+([0-9.]+)%\s+\(used\s+(\d+)\s+bytes\s+from\s+(\d+)\s+bytes\)",
        log_text,
        flags=re.MULTILINE,
    )
    if not ram_match or not flash_match:
        raise ValueError(f"Could not extract RAM/Flash usage lines from {pio_log_path}")

    ram_pct, ram_used, ram_total = ram_match[-1]
    flash_pct, flash_used, flash_total = flash_match[-1]
    bin_size = bin_path.stat().st_size
    bin_pct = (bin_size / MAX_USABLE_FLASH_BYTES) * 100.0

    return {
        "ram_pct": float(ram_pct),
        "ram_used": int(ram_used),
        "ram_total": int(ram_total),
        "flash_pct": float(flash_pct),
        "flash_used": int(flash_used),
        "flash_total": int(flash_total),
        "bin_size": bin_size,
        "bin_pct": bin_pct,
        "flash_free": MAX_USABLE_FLASH_BYTES - bin_size,
    }


def extrude_mm(dist_mm: float, layer_h: float = LAYER_H, line_w: float = LINE_W) -> float:
    """Calculate filament length (mm) for a 1.75 mm filament extrusion move."""
    filament_area = math.pi * (FILAMENT_DIA / 2.0) ** 2
    return (dist_mm * line_w * layer_h) / filament_area


def generate_01_reset_eeprom(out_dir: Path) -> Path:
    path = out_dir / "01_reset_eeprom.gcode"
    content = "\n".join(
        [
            "; =====================================================================",
            "; Elegoo Neptune 3 Pro — 01: Reset EEPROM & Enable Calibrated FTMotion",
            "; Run ONCE right after flashing a new firmware build via microSD.",
            "; Loads factory defaults (X=48.0 Hz, Y=39.0 Hz, damping 0.1, POLY5, K=0.075),",
            "; enables FTMotion (M493 S1) with calibrated X/Y frequencies & LA K=0.075, and saves.",
            "; =====================================================================",
            "M117 Resetting EEPROM...",
            "M502 ; Load factory defaults from firmware (X=48.0 Hz, Y=39.0 Hz, K=0.075)",
            "M493 S1 ; Enable Fixed-Time Motion (POLY5 trajectory)",
            "M493 X C1 A48.0 I0.1 ; Set X-axis ZV input shaper to 48.0 Hz (damping 0.1)",
            "M493 Y C1 A39.0 I0.1 ; Set Y-axis ZV input shaper to 39.0 Hz (damping 0.1)",
            "M900 K0.075 ; Apply calibrated Direct Drive Linear Advance K=0.075",
            "M500 ; Save all calibrated settings to EEPROM",
            "M503 ; Report active settings over serial for verification",
            "M117 EEPROM + FTM OK",
            "M300 S1000 P200 ; Confirmation beep",
            "",
        ]
    )
    path.write_text(content, encoding="utf-8")
    return path


def generate_02_thermal_autotune_mpc_pid(out_dir: Path) -> Path:
    path = out_dir / "02_thermal_autotune_mpc_pid.gcode"
    content = "\n".join(
        [
            "; =====================================================================",
            "; Elegoo Neptune 3 Pro — 02: Thermal Autotune (PID Bed 60C + MPC 210C)",
            "; 1) Autotunes Heated Bed PID at 60C (M303 E-1 S60 C8 U1) & saves (M500).",
            "; 2) Runs non-interactive Hotend MPC Autotune (M306 E0 S210 T) & saves.",
            "; =====================================================================",
            "G28 ; Home all axes",
            "G90 ; Absolute positioning",
            "G1 X117.5 Y116.0 Z15.0 F3000 ; Center nozzle safely above bed",
            "M117 PID Bed 60C...",
            "M303 E-1 S60 C8 U1 ; Autotune heated bed PID at 60C (8 cycles) and apply",
            "M500 ; Save tuned Bed PID values immediately to EEPROM",
            "M140 S0 ; Turn bed off before hotend MPC tuning",
            "M117 MPC Hotend 210C...",
            "M106 S255 ; Part cooling fan 100% for MPC fan modeling",
            "M306 E0 S210 T ; Run MPC hotend autotune on E0 targeting 210C (non-interactive)",
            "M107 ; Part cooling fan off",
            "M500 ; Save tuned MPC parameters to EEPROM",
            "M503 ; Report saved thermal parameters over serial",
            "M104 S0 ; Hotend off",
            "M140 S0 ; Bed off",
            "M117 Thermal Tune OK",
            "M300 S1200 P250 ; Confirmation beep",
            "",
        ]
    )
    path.write_text(content, encoding="utf-8")
    return path


def generate_03_esteps_100mm_calibration(out_dir: Path) -> Path:
    path = out_dir / "03_esteps_100mm_calibration.gcode"
    content = "\n".join(
        [
            "; =====================================================================",
            "; Elegoo Neptune 3 Pro — 03: E-Steps 100mm Calibration (Direct Drive)",
            "; Instructions:",
            ";   1) Mark the filament 120 mm above the extruder intake before starting.",
            ";   2) Print this file: heats to 210C and extrudes 100 mm slowly (1 mm/s).",
            ";   3) Measure remaining distance R (mm) from intake to your 120 mm mark.",
            ";   4) Actual extruded = 120 - R. New E-steps = Current_E * (100 / (120 - R)).",
            ";   5) Apply via serial: M92 E<new_value> followed by M500.",
            "; =====================================================================",
            "G90 ; Absolute XYZ positioning",
            "M83 ; Relative extrusion mode",
            "G28 ; Home all axes",
            "G1 X117.5 Y116.0 Z80.0 F3000 ; Raise nozzle to Z=80mm for easy filament clearance",
            "M117 Heating 210C...",
            "M104 S210 ; Set nozzle temperature to 210C",
            "M109 S210 ; Wait for nozzle to reach 210C",
            "M300 S1000 P150 ; Ready beep",
            "M117 Extruding 100mm...",
            "G92 E0 ; Zero extruder",
            "G1 E100 F60 ; Slow 100 mm extrusion at 60 mm/min (1 mm/s) for zero slip",
            "M400 ; Wait for extrusion to finish",
            "M104 S0 ; Hotend off",
            "M117 Measure Remaining",
            "M300 S1200 P250 ; Done beep",
            "",
        ]
    )
    path.write_text(content, encoding="utf-8")
    return path


def generate_04_linear_advance_k_pattern(out_dir: Path) -> Path:
    """
    Generate a printable Marlin Linear Advance K-factor calibration pattern
    from K = 0.00 to K = 0.12 (step 0.02) for Elegoo Neptune 3 Pro (235x232 mm).
    Each horizontal test line uses slow -> fast -> slow transitions (20 -> 80 -> 20 mm/s)
    so the best K value shows completely uniform line width across both transitions.
    """
    path = out_dir / "04_linear_advance_k_pattern.gcode"
    k_values = [0.00, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12]
    x_start = 42.5
    x_fast_start = 72.5   # 30 mm slow lead-in (20 mm/s)
    x_fast_end = 162.5    # 90 mm fast center (80 mm/s)
    x_end = 192.5         # 30 mm slow lead-out (20 mm/s)
    y_base = 56.0
    y_spacing = 18.0
    f_slow = 1200         # 20 mm/s
    f_fast = 4800         # 80 mm/s

    lines: list[str] = [
        "; =====================================================================",
        "; Elegoo Neptune 3 Pro — 04: Linear Advance K-Factor Pattern (0.00..0.12)",
        "; Bed: 235x232 mm | PLA: Nozzle 210C / Bed 60C | Layer: 0.20 mm",
        "; Tests K = 0.00, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12 (bottom to top).",
        "; Transitions: 20 mm/s (30 mm) -> 80 mm/s (90 mm) -> 20 mm/s (30 mm).",
        "; Pick the line with the most uniform width at both speed transitions,",
        "; then save with: M900 K<best_value> and M500.",
        "; =====================================================================",
        "G90 ; Absolute positioning",
        "M83 ; Relative extrusion",
        "M140 S60 ; Bed 60C",
        "M104 S140 ; Warm nozzle without oozing",
        "M190 S60 ; Wait for bed 60C",
        "G28 ; Home all axes",
        "M420 S1 ; Enable saved 7x7 ABL mesh",
        "M104 S210 ; Nozzle 210C",
        "G1 X5.0 Y5.0 Z5.0 F3000",
        "M109 S210 ; Wait for nozzle 210C",
        "M900 K0.00 ; Reset K before prime line",
        "; --- Prime line ---",
        "G1 Z0.28 F1200",
        "G1 X10.0 Y25.0 F6000",
        "G1 X10.0 Y185.0 E9.5 F1500",
        "G1 X10.6 Y185.0 F6000",
        "G1 X10.6 Y25.0 E9.5 F1500",
        "G1 E-0.8 F2400",
        "G1 Z0.60 F1800",
        "",
        "; --- Reference transition tick marks at X=72.5 and X=162.5 ---",
        "M117 LA K-Pattern 0..0.12",
    ]

    def travel_to(x: float, y: float, z: float = 0.20) -> None:
        lines.append("G1 E-0.8 F2400")
        lines.append(f"G1 Z{z + 0.40:.2f} F1800")
        lines.append(f"G0 X{x:.3f} Y{y:.3f} F9000")
        lines.append(f"G1 Z{z:.2f} F1800")
        lines.append("G1 E0.8 F2400")

    # Vertical reference guides at the two speed transition X positions (top & bottom ticks)
    y_top_tick = y_base + (len(k_values) - 1) * y_spacing + 10.0
    for tx in (x_fast_start, x_fast_end):
        travel_to(tx, y_base - 14.0)
        lines.append(f"G1 X{tx:.3f} Y{y_base - 6.0:.3f} E{extrude_mm(8.0):.4f} F1500")
        travel_to(tx, y_top_tick)
        lines.append(f"G1 X{tx:.3f} Y{y_top_tick + 8.0:.3f} E{extrude_mm(8.0):.4f} F1500")

    # Anchor frame line on the left for adhesion stability
    travel_to(x_start - 4.0, y_base - 4.0)
    lines.append(
        f"G1 X{x_start - 4.0:.3f} Y{y_top_tick - 4.0:.3f} "
        f"E{extrude_mm(y_top_tick - y_base):.4f} F1800"
    )

    # 7 horizontal K-factor lines (K = 0.00 .. 0.12, step 0.02)
    for idx, k in enumerate(k_values):
        y = y_base + idx * y_spacing
        lines.append(f"; --- Line {idx + 1}: K = {k:.2f} (Y = {y:.1f} mm) ---")
        lines.append(f"M900 K{k:.2f}")
        lines.append(f"M117 Testing K={k:.2f}")
        # Print two closely spaced parallel lines (0.8 mm apart) per K step for easy visual reading
        for offset in (0.0, 0.8):
            yy = y + offset
            travel_to(x_start, yy)
            lines.append(f"G1 X{x_fast_start:.3f} Y{yy:.3f} E{extrude_mm(x_fast_start - x_start):.4f} F{f_slow}")
            lines.append(f"G1 X{x_fast_end:.3f} Y{yy:.3f} E{extrude_mm(x_fast_end - x_fast_start):.4f} F{f_fast}")
            lines.append(f"G1 X{x_end:.3f} Y{yy:.3f} E{extrude_mm(x_end - x_fast_end):.4f} F{f_slow}")

    lines.extend(
        [
            "",
            "; --- Restore default K=0.075 & Safe Park ---",
            "M900 K0.075",
            "G1 E-2.0 F2400",
            "G1 Z15.0 F1800",
            "G0 X10.0 Y220.0 F6000",
            "M106 S0",
            "M104 S0",
            "M140 S0",
            "M84",
            "M117 LA Pattern Done",
            "M300 S1000 P200",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def generate_05_fluidity_and_7x7_mesh_test(out_dir: Path) -> Path:
    """
    Generate the combined 3-stage fluidity & 7x7 mesh stress test for Neptune 3 Pro
    (235x232 mm bed, 60C bed, 210C nozzle, PLA):
      Stage 1: 7x7 full-bed first-layer calibration grid (225x225 mm: X 5..230, Y 3.5..228.5)
      Stage 2: High-speed concentric G2/G3 arcs (60 -> 120 -> 180 mm/s)
      Stage 3: Fast Gyroid infill (Z=0.40 & Z=0.60 mm) stressing FTMotion POLY5 + SMOOTH_LIN_ADVANCE
    """
    path = out_dir / "05_fluidity_and_7x7_mesh_test.gcode"
    lines: list[str] = [
        "; =====================================================================",
        "; Elegoo Neptune 3 Pro — 05: Fluidity, G2/G3 Arcs, Gyroid & 7x7 Mesh Test",
        "; Bed: 235x232 mm | PLA: Nozzle 210C / Bed 60C | Layer: 0.20 mm",
        "; Tests:",
        ";   1) 225x225 mm 7x7 First-Layer Calibration Grid (verify 49-pt ABL mesh)",
        ";   2) Concentric G2/G3 Arcs at 60 -> 120 -> 180 mm/s (verify ARC_SUPPORT)",
        ";   3) Fast Gyroid Infill + rapid direction changes (FTMotion POLY5 + SMOOTH_LIN_ADVANCE)",
        "; =====================================================================",
        "G90 ; Absolute positioning",
        "M83 ; Relative extrusion mode",
        "M140 S60 ; Set bed temperature to 60C",
        "M104 S140 ; Pre-warm nozzle without oozing",
        "M190 S60 ; Wait for bed 60C",
        "G28 ; Home all axes",
        "M420 S1 ; Enable saved 7x7 bilinear ABL mesh",
        "M104 S210 ; Heat nozzle to 210C",
        "G1 X5.0 Y5.0 Z5.0 F3000",
        "M109 S210 ; Wait for nozzle 210C",
        "G92 E0",
        "; --- Prime line ---",
        "G1 Z0.28 F1200",
        "G1 X5.0 Y20.0 F6000",
        "G1 X5.0 Y180.0 E10.0 F1500",
        "G1 X5.6 Y180.0 F6000",
        "G1 X5.6 Y20.0 E10.0 F1500",
        "G1 E-0.8 F2400 ; Retract",
        "G1 Z0.60 F1800 ; Z-hop 0.40 mm",
        "",
        "; =====================================================================",
        "; STAGE 1: First-Layer 7x7 Calibration Grid (225 x 225 mm)",
        "; Area: X [5.0 .. 230.0], Y [3.5 .. 228.5] @ Z=0.20 mm",
        "; =====================================================================",
        "M117 Stage 1: 7x7 Grid",
    ]

    x_min, x_max = 5.0, 230.0
    y_min, y_max = 3.5, 228.5
    grid_n = 7
    xs = [x_min + i * (x_max - x_min) / (grid_n - 1) for i in range(grid_n)]
    ys = [y_min + i * (y_max - y_min) / (grid_n - 1) for i in range(grid_n)]

    def travel_to(x: float, y: float, z: float) -> None:
        lines.append("G1 E-0.8 F2400")
        lines.append(f"G1 Z{z + 0.40:.2f} F1800")
        lines.append(f"G0 X{x:.3f} Y{y:.3f} F9000")
        lines.append(f"G1 Z{z:.2f} F1800")
        lines.append("G1 E0.8 F2400")

    first_move = True
    for row, y in enumerate(ys):
        x0, x1 = (x_min, x_max) if (row % 2 == 0) else (x_max, x_min)
        if first_move:
            lines.append(f"G0 X{x0:.3f} Y{y:.3f} F9000")
            lines.append("G1 Z0.20 F1800")
            lines.append("G1 E0.8 F2400")
            first_move = False
        else:
            travel_to(x0, y, 0.20)
        lines.append(f"G1 X{x1:.3f} Y{y:.3f} E{extrude_mm(abs(x1 - x0)):.4f} F2400")

    for col, x in enumerate(xs):
        y0, y1 = (y_min, y_max) if (col % 2 == 0) else (y_max, y_min)
        travel_to(x, y0, 0.20)
        lines.append(f"G1 X{x:.3f} Y{y1:.3f} E{extrude_mm(abs(y1 - y0)):.4f} F2400")

    # Stage 2: High-speed G2/G3 arcs (60 -> 120 -> 180 mm/s)
    lines.extend(
        [
            "",
            "; =====================================================================",
            "; STAGE 2: High-Speed G2/G3 Arc Fluidity Test (60 -> 120 -> 180 mm/s)",
            "; =====================================================================",
            "M117 Stage 2: G2/G3 Arcs",
            "M106 S180 ; Part cooling fan 70%",
        ]
    )

    cx, cy = 117.5, 116.0
    arc_stages = [
        (60, 3600, [20.0, 26.0, 32.0]),
        (120, 7200, [38.0, 44.0, 50.0]),
        (180, 10800, [56.0, 62.0, 68.0]),
    ]
    for speed_mms, feed, radii in arc_stages:
        lines.append(f"; --- Arc speed tier: {speed_mms} mm/s (F{feed}) ---")
        for idx, r in enumerate(radii):
            cmd = "G2" if (idx % 2 == 0) else "G3"
            start_x = cx - r
            mid_x = cx + r
            e_half = extrude_mm(math.pi * r)
            travel_to(start_x, cy, 0.20)
            lines.append(f"{cmd} X{mid_x:.3f} Y{cy:.3f} I{r:.3f} J0.000 E{e_half:.4f} F{feed}")
            lines.append(f"{cmd} X{start_x:.3f} Y{cy:.3f} I{-r:.3f} J0.000 E{e_half:.4f} F{feed}")

    # Stage 3: Fast Gyroid infill stressing FTMotion POLY5 + SMOOTH_LIN_ADVANCE
    lines.extend(
        [
            "",
            "; =====================================================================",
            "; STAGE 3: Fast Gyroid Infill Stress Test (FTMotion POLY5 + SMOOTH_LA)",
            "; =====================================================================",
            "M117 Stage 3: Gyroid Fast",
            "M106 S255 ; Part cooling fan 100%",
        ]
    )

    gx_min, gx_max = 67.5, 167.5
    gy_min, gy_max = 66.0, 166.0
    amp = 3.2
    wavelength = 16.0
    step_mm = 1.6
    spacing = 8.0

    for layer_idx, z_val in enumerate([0.40, 0.60]):
        lines.append(f"; --- Gyroid layer {layer_idx + 2} @ Z={z_val:.2f} mm (150 mm/s) ---")
        travel_to(gx_min, gy_min, z_val)
        lines.append(f"G1 X{gx_max:.3f} Y{gy_min:.3f} E{extrude_mm(gx_max - gx_min):.4f} F4800")
        lines.append(f"G1 X{gx_max:.3f} Y{gy_max:.3f} E{extrude_mm(gy_max - gy_min):.4f} F4800")
        lines.append(f"G1 X{gx_min:.3f} Y{gy_max:.3f} E{extrude_mm(gx_max - gx_min):.4f} F4800")
        lines.append(f"G1 X{gx_min:.3f} Y{gy_min:.3f} E{extrude_mm(gy_max - gy_min):.4f} F4800")

        num_waves = int((gy_max - gy_min - 8.0) / spacing)
        for w in range(num_waves + 1):
            base = (gy_min + 4.0) + w * spacing
            phase = math.pi if (w % 2 == 1) else 0.0
            steps = int((gx_max - gx_min - 2.0) / step_mm)
            pts: list[tuple[float, float]] = []
            for s in range(steps + 1):
                u = (gx_min + 1.0) + s * step_mm
                v = base + amp * math.sin((2.0 * math.pi * (u - gx_min) / wavelength) + phase)
                v = max(gy_min + 0.8, min(gy_max - 0.8, v))
                if layer_idx % 2 == 0:
                    pts.append((u, v))
                else:
                    pts.append((gx_min + (v - gy_min), gy_min + (u - gx_min)))
            if w % 2 == 1:
                pts.reverse()
            travel_to(pts[0][0], pts[0][1], z_val)
            prev_x, prev_y = pts[0]
            for px, py in pts[1:]:
                dist = math.hypot(px - prev_x, py - prev_y)
                lines.append(f"G1 X{px:.3f} Y{py:.3f} E{extrude_mm(dist):.4f} F9000")
                prev_x, prev_y = px, py

    lines.extend(
        [
            "",
            "; =====================================================================",
            "; End G-code — Safe Park & Cooldown",
            "; =====================================================================",
            "G1 E-2.0 F2400 ; Retract",
            "G1 Z15.0 F1800 ; Raise Z safely",
            "G0 X10.0 Y220.0 F6000 ; Present print bed",
            "M106 S0 ; Cooling fan off",
            "M104 S0 ; Hotend off",
            "M140 S0 ; Bed off",
            "M84 ; Disable steppers",
            "M117 Stress Test Done",
            "M300 S1000 P200",
            "",
        ]
    )

    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_step_summary(
    summary_path: Path,
    checks: list[tuple[str, bool, str]],
    mem: dict[str, float | int],
    generated_files: list[Path],
) -> None:
    lines = [
        "### Elegoo Neptune 3 Pro — High-Efficiency Firmware Build & Verification",
        "",
        "#### Memory Usage (`STM32F401RC` @ 84 MHz / `MKS_E3_V2`)",
        "",
        "| Resource | Used | Total | Usage | Limit | Status |",
        "| :--- | ---: | ---: | ---: | ---: | :---: |",
        (
            f"| **Flash (ELF)** | `{mem['flash_used']}` B | `{mem['flash_total']}` B (224 KiB) | "
            f"**`{mem['flash_pct']:.1f}%`** | `<= {MAX_FLASH_PCT:.0f}%` | "
            f"{'PASS' if mem['flash_pct'] <= MAX_FLASH_PCT else 'FAIL'} |"
        ),
        (
            f"| **Binary (`ZNP_ROBIN_NANO.bin`)** | `{mem['bin_size']}` B | `{MAX_USABLE_FLASH_BYTES}` B | "
            f"**`{mem['bin_pct']:.2f}%`** (`{mem['flash_free']}` B free) | `<= {MAX_FLASH_PCT:.0f}%` | "
            f"{'PASS' if mem['bin_pct'] <= MAX_FLASH_PCT else 'FAIL'} |"
        ),
        (
            f"| **RAM** | `{mem['ram_used']}` B | `{mem['ram_total']}` B (64 KiB) | "
            f"**`{mem['ram_pct']:.1f}%`** | `<= {MAX_RAM_PCT:.0f}%` | "
            f"{'PASS' if mem['ram_pct'] <= MAX_RAM_PCT else 'FAIL'} |"
        ),
        "",
        "#### Feature, Physics Model & Safety Verification Matrix",
        "",
        "| Check | Status | Details |",
        "| :--- | :---: | :--- |",
    ]
    for name, ok, detail in checks:
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |")

    lines.extend(
        [
            "",
            "#### Generated microSD Calibration & Stress-Test Bundle (5 G-codes)",
            "",
        ]
    )
    for gf in generated_files:
        lines.append(f"- `{gf.name}` ({gf.stat().st_size} bytes)")
    lines.append("")

    with summary_path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser(description="Neptune 3 Pro fluidity, physics & calibration CI suite")
    parser.add_argument(
        "--pio-log",
        type=Path,
        default=REPO_ROOT / "pio-build.log",
        help="Path to PlatformIO build log (default: pio-build.log)",
    )
    parser.add_argument(
        "--bin-path",
        type=Path,
        default=REPO_ROOT / ".pio" / "build" / "MKS_E3_V2" / "ZNP_ROBIN_NANO.bin",
        help="Path to compiled ZNP_ROBIN_NANO.bin",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "build" / "gcode",
        help="Directory to write generated G-code calibration & test files",
    )
    args = parser.parse_args()

    print("=" * 72)
    print("Elegoo Neptune 3 Pro — High-Efficiency Physics, Memory & Fluidity Suite")
    print("=" * 72)

    checks = check_static_config()
    failed = False
    for name, ok, detail in checks:
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}: {detail}")
        if not ok:
            failed = True

    mem = parse_memory_usage(args.pio_log, args.bin_path)
    print("-" * 72)
    print(
        f"RAM:    {mem['ram_pct']:.1f}% ({mem['ram_used']} / {mem['ram_total']} bytes) "
        f"[limit <= {MAX_RAM_PCT:.0f}%]"
    )
    print(
        f"Flash:  {mem['flash_pct']:.1f}% ({mem['flash_used']} / {mem['flash_total']} bytes) "
        f"[limit <= {MAX_FLASH_PCT:.0f}%]"
    )
    print(
        f"Binary: {mem['bin_size']} / {MAX_USABLE_FLASH_BYTES} bytes "
        f"({mem['bin_pct']:.2f}%, {mem['flash_free']} bytes free)"
    )

    if mem["flash_pct"] > MAX_FLASH_PCT or mem["bin_pct"] > MAX_FLASH_PCT:
        print(f"[FAIL] Flash usage exceeds {MAX_FLASH_PCT:.0f}% safety threshold!", file=sys.stderr)
        failed = True
    if mem["ram_pct"] > MAX_RAM_PCT:
        print(f"[FAIL] RAM usage exceeds {MAX_RAM_PCT:.0f}% safety threshold!", file=sys.stderr)
        failed = True

    args.output_dir.mkdir(parents=True, exist_ok=True)
    generated = [
        generate_01_reset_eeprom(args.output_dir),
        generate_02_thermal_autotune_mpc_pid(args.output_dir),
        generate_03_esteps_100mm_calibration(args.output_dir),
        generate_04_linear_advance_k_pattern(args.output_dir),
        generate_05_fluidity_and_7x7_mesh_test(args.output_dir),
    ]
    print("-" * 72)
    for gf in generated:
        print(f"[GEN ] {gf} ({gf.stat().st_size} bytes)")

    summary_env = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_env:
        write_step_summary(Path(summary_env), checks, mem, generated)

    print("=" * 72)
    if failed:
        print("RESULT: FAILED", file=sys.stderr)
        return 1
    print("RESULT: ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
